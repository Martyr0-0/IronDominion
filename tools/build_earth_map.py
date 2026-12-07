import argparse
import json
import math
from collections import Counter, deque
from pathlib import Path

CELL_DEGREES = 1
LEFT_LONGITUDE = -180
TOP_LATITUDE = 84
WIDTH = 360 // CELL_DEGREES
HEIGHT = (TOP_LATITUDE + 60) // CELL_DEGREES
SAMPLES_PER_SIDE = 3
SAMPLE_DEGREES = CELL_DEGREES / SAMPLES_PER_SIDE
MIN_LAND_SAMPLES = 4
WATER = 0
MAX_CAPITAL_SNAP_CELLS = 4 // CELL_DEGREES
MAX_CITIES = 180
MAX_CITY_SNAP_CELLS = 2 // CELL_DEGREES
SEA_REACHES_TO_REPORT = (0, 1, 2, 3, 4, 5)

CONTINENTS = {
    "Americas": {"members": {"North America", "South America"}, "overseas": {"FRA"}, "inside": lambda lon, lat: lon < -25 and lat > -60},
}

REGION_NAME_OVERRIDES = {
    ("USA", "Americas"): "United States",
    ("FRA", "Americas"): "French Guiana",
}

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "naturalearth"
OUTPUT = ROOT / "generated"


def load_features(name):
    with open(DATA / name, encoding="utf-8") as handle:
        return json.load(handle)["features"]


def polygons_of(geometry):
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiPolygon":
        return geometry["coordinates"]
    return []


def ring_centroid(ring):
    lons = [point[0] for point in ring]
    lats = [point[1] for point in ring]
    return sum(lons) / len(lons), sum(lats) / len(lats)


def continent_of(polygon, properties, enabled):
    lon, lat = ring_centroid(polygon[0])
    for name in enabled:
        rule = CONTINENTS[name]
        belongs = properties["CONTINENT"] in rule["members"] or properties["ADM0_A3"] in rule["overseas"]
        if belongs and rule["inside"](lon, lat):
            return name
    return None


def sample_latitude(row):
    return TOP_LATITUDE - (row + 0.5) * SAMPLE_DEGREES


def sample_column(lon):
    return (lon - LEFT_LONGITUDE) / SAMPLE_DEGREES - 0.5


def rasterize_polygon(polygon, region_id, samples):
    lats = [point[1] for ring in polygon for point in ring]
    first_row = max(0, math.ceil((TOP_LATITUDE - max(lats)) / SAMPLE_DEGREES - 0.5))
    last_row = min(HEIGHT * SAMPLES_PER_SIDE - 1, math.floor((TOP_LATITUDE - min(lats)) / SAMPLE_DEGREES - 0.5))
    for row in range(first_row, last_row + 1):
        lat = sample_latitude(row)
        crossings = []
        for ring in polygon:
            for (lon_a, lat_a), (lon_b, lat_b) in zip(ring, ring[1:] + ring[:1]):
                if (lat_a > lat) != (lat_b > lat):
                    crossings.append(lon_a + (lat - lat_a) * (lon_b - lon_a) / (lat_b - lat_a))
        crossings.sort()
        for start, end in zip(crossings[0::2], crossings[1::2]):
            first_column = max(0, math.ceil(sample_column(start)))
            last_column = min(WIDTH * SAMPLES_PER_SIDE - 1, math.floor(sample_column(end)))
            for column in range(first_column, last_column + 1):
                samples[(row, column)] = region_id


def build_regions(countries, enabled):
    regions = []
    region_ids = {}
    samples = {}
    for feature in countries:
        properties = feature["properties"]
        code = properties["ADM0_A3"]
        for polygon in polygons_of(feature["geometry"]):
            continent = continent_of(polygon, properties, enabled)
            if not continent:
                continue
            key = (code, continent)
            if key not in region_ids:
                name = REGION_NAME_OVERRIDES.get(key, properties["NAME_EN"] or properties["NAME"])
                regions.append({"code": code, "name": name, "continent": continent})
                region_ids[key] = len(regions)
            rasterize_polygon(polygon, region_ids[key], samples)
    return regions, samples


def classify_cells(samples):
    cells = [[WATER] * WIDTH for _ in range(HEIGHT)]
    for y in range(HEIGHT):
        for x in range(WIDTH):
            votes = Counter()
            for sy in range(SAMPLES_PER_SIDE):
                for sx in range(SAMPLES_PER_SIDE):
                    region = samples.get((y * SAMPLES_PER_SIDE + sy, x * SAMPLES_PER_SIDE + sx))
                    if region:
                        votes[region] += 1
            center = samples.get((y * SAMPLES_PER_SIDE + 1, x * SAMPLES_PER_SIDE + 1))
            if sum(votes.values()) >= MIN_LAND_SAMPLES or center:
                cells[y][x] = votes.most_common(1)[0][0]
    return cells


def cell_of(lon, lat):
    x = int((lon - LEFT_LONGITUDE) // CELL_DEGREES)
    y = int((TOP_LATITUDE - lat) // CELL_DEGREES)
    if 0 <= x < WIDTH and 0 <= y < HEIGHT:
        return x, y
    return None


def nearest_cell(cells, origin, accept):
    best, best_distance = None, math.inf
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if accept(cells[y][x]):
                distance = (x - origin[0]) ** 2 + (y - origin[1]) ** 2
                if distance < best_distance:
                    best, best_distance = (x, y), distance
    return best


def nearest_land_within(cells, origin, max_distance):
    cell = nearest_cell(cells, origin, lambda value: value != WATER)
    if cell and math.dist(cell, origin) <= max_distance:
        return cell
    return None


def clean_name(name):
    return " ".join(name.split())


def region_centroid(cells, region_id):
    points = [(x, y) for y in range(HEIGHT) for x in range(WIDTH) if cells[y][x] == region_id]
    return sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)


def pick_capitals(cells, regions, places, counts):
    by_code = {}
    for place in places:
        properties = place["properties"]
        if properties.get("ADM0CAP") != 1:
            continue
        current = by_code.get(properties["ADM0_A3"])
        if not current or properties["POP_MAX"] > current["POP_MAX"]:
            by_code[properties["ADM0_A3"]] = properties
    capitals = []
    for region_id, region in enumerate(regions, start=1):
        if counts[region_id] == 0:
            continue
        in_region = lambda value, rid=region_id: value == rid
        place = by_code.get(region["code"])
        place_cell = place and cell_of(place["LONGITUDE"], place["LATITUDE"])
        cell = place_cell and nearest_cell(cells, place_cell, in_region)
        city = place and clean_name(place["NAME"])
        if not cell or math.dist(cell, place_cell) > MAX_CAPITAL_SNAP_CELLS:
            cell = nearest_cell(cells, region_centroid(cells, region_id), in_region)
            city = region["name"]
        capitals.append({"region": region_id, "city": city, "x": cell[0] + 1, "y": cell[1] + 1})
    return capitals


def pick_cities(cells, places, capitals):
    taken = {(capital["x"], capital["y"]) for capital in capitals}
    cities = []
    ranked = sorted((place["properties"] for place in places), key=lambda p: -p["POP_MAX"])
    for properties in ranked:
        if properties.get("ADM0CAP") == 1:
            continue
        cell = cell_of(properties["LONGITUDE"], properties["LATITUDE"])
        if cell and cells[cell[1]][cell[0]] == WATER:
            cell = nearest_land_within(cells, cell, MAX_CITY_SNAP_CELLS)
        if not cell:
            continue
        key = (cell[0] + 1, cell[1] + 1)
        if key in taken:
            continue
        taken.add(key)
        cities.append({"name": clean_name(properties["NAME"]), "x": key[0], "y": key[1]})
        if len(cities) >= MAX_CITIES:
            break
    return cities


def encode_row(row):
    tokens = []
    run_value, run_length = row[0], 0
    for value in row:
        if value == run_value:
            run_length += 1
        else:
            tokens.append(f"{run_length}:{run_value}")
            run_value, run_length = value, 1
    tokens.append(f"{run_length}:{run_value}")
    return ",".join(tokens)


def luau_string(text):
    return json.dumps(text, ensure_ascii=False)


def render_module(enabled, regions, cells, capitals, cities):
    lines = ["local EarthMap = {}", ""]
    lines.append(f"EarthMap.Width = {WIDTH}")
    lines.append(f"EarthMap.Height = {HEIGHT}")
    lines.append(f"EarthMap.CellDegrees = {CELL_DEGREES}")
    lines.append(f"EarthMap.LeftLongitude = {LEFT_LONGITUDE}")
    lines.append(f"EarthMap.TopLatitude = {TOP_LATITUDE}")
    lines.append("EarthMap.Continents = { " + ", ".join(luau_string(name) for name in enabled) + " }")
    lines.append("")
    lines.append("EarthMap.Regions = {")
    for region in regions:
        lines.append(f"\t{{ Code = {luau_string(region['code'])}, Name = {luau_string(region['name'])}, Continent = {luau_string(region['continent'])} }},")
    lines.append("}")
    lines.append("")
    lines.append("EarthMap.Rows = {")
    for row in cells:
        lines.append(f"\t{luau_string(encode_row(row))},")
    lines.append("}")
    lines.append("")
    lines.append("EarthMap.Capitals = {")
    for capital in capitals:
        lines.append(f"\t{{ Region = {capital['region']}, City = {luau_string(capital['city'])}, X = {capital['x']}, Y = {capital['y']} }},")
    lines.append("}")
    lines.append("")
    lines.append("EarthMap.Cities = {")
    for city in cities:
        lines.append(f"\t{{ Name = {luau_string(city['name'])}, X = {city['x']}, Y = {city['y']} }},")
    lines.append("}")
    lines.append("")
    lines.append("return EarthMap")
    return "\n".join(lines) + "\n"


def reachable_land(cells, start, sea_reach):
    seen = {start: 0}
    queue = deque([start])
    land = set()
    while queue:
        x, y = queue.popleft()
        water_steps = seen[(x, y)]
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < WIDTH and 0 <= ny < HEIGHT):
                continue
            is_water = cells[ny][nx] == WATER
            steps = water_steps + 1 if is_water else 0
            if steps > sea_reach or seen.get((nx, ny), math.inf) <= steps:
                continue
            seen[(nx, ny)] = steps
            if not is_water:
                land.add((nx, ny))
            queue.append((nx, ny))
    return land


def land_components(cells, sea_reach):
    remaining = {(x, y) for y in range(HEIGHT) for x in range(WIDTH) if cells[y][x] != WATER}
    sizes = []
    while remaining:
        start = next(iter(remaining))
        component = reachable_land(cells, start, sea_reach) | {start}
        remaining -= component
        sizes.append(len(component))
    return sorted(sizes, reverse=True)


def compact_regions(cells, regions, counts):
    kept = [region_id for region_id in range(1, len(regions) + 1) if counts[region_id] > 0]
    renumber = {old: new for new, old in enumerate(kept, start=1)}
    renumber[WATER] = WATER
    compacted_cells = [[renumber[value] for value in row] for row in cells]
    compacted_regions = [regions[old - 1] for old in kept]
    compacted_counts = Counter({renumber[old]: counts[old] for old in kept})
    return compacted_cells, compacted_regions, compacted_counts

def ascii_preview(cells, regions):
    symbols = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    used = [x for row in cells for x, value in enumerate(row) if value != WATER]
    left, right = min(used), max(used)
    lines = []
    for row in cells:
        lines.append("".join("." if value == WATER else symbols[(value - 1) % len(symbols)] for value in row[left : right + 1]))
    legend = [f"{symbols[(i - 1) % len(symbols)]} {region['name']}" for i, region in enumerate(regions, start=1)]
    return "\n".join(lines) + "\n\n" + "\n".join(legend) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--continents", nargs="+", default=list(CONTINENTS))
    args = parser.parse_args()
    enabled = [name for name in args.continents if name in CONTINENTS]
    if not enabled:
        raise SystemExit(f"No known continent in {args.continents}; known: {list(CONTINENTS)}")
    countries = load_features("ne_50m_admin_0_countries.geojson")
    places = load_features("ne_50m_populated_places.geojson")
    regions, samples = build_regions(countries, enabled)
    cells = classify_cells(samples)
    cells, regions, counts = compact_regions(cells, regions, Counter(value for row in cells for value in row))
    capitals = pick_capitals(cells, regions, places, counts)
    cities = pick_cities(cells, places, capitals)
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "EarthMap.luau").write_text(render_module(enabled, regions, cells, capitals, cities), encoding="utf-8", newline="\n")
    (OUTPUT / "preview.txt").write_text(ascii_preview(cells, regions), encoding="utf-8")
    land = sum(counts.values())
    print(f"grid {WIDTH}x{HEIGHT}, land cells {land}, regions {len(regions)}, capitals {len(capitals)}, cities {len(cities)}")
    for region_id, region in enumerate(regions, start=1):
        print(f"  {region['code']} {region['name']}: {counts[region_id]}")
    for sea_reach in SEA_REACHES_TO_REPORT:
        print(f"land components with sea reach {sea_reach}:", land_components(cells, sea_reach))


if __name__ == "__main__":
    main()
