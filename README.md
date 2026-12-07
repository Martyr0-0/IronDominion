# Iron Dominion

**A Roblox war game on a real map of the Earth.**

![Roblox](https://img.shields.io/badge/Roblox-Luau-00A2FF?logo=roblox&logoColor=white)
![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![Natural Earth](https://img.shields.io/badge/data-Natural%20Earth-6A994E)

Countries fight for territory one map tile at a time. Every real country in the Americas is a nation at its
real capital, with villages at real cities, fast travel, upgrades and a war map. The game itself lives in a
Roblox Studio place; this repository holds the map generator that turns real geography into the game board.

## What's here

| Path | What it does |
|------|--------------|
| `tools/build_earth_map.py` | rasterises Natural Earth land, countries and cities into a 1° grid |
| `generated/EarthMap.luau` | the generated board module, pasted into the place as `ReplicatedStorage.Dominion.EarthMap` |
| `generated/preview.txt` | a text preview of the board |
| `generated/*.2deg.*` | the earlier 2° board |
| `data/naturalearth/` | the Natural Earth source data |

## Generating the map

```bash
python tools/build_earth_map.py
```

Add a continent by adding an entry to `CONTINENTS` in the script and running it again.

## Credits

Map data from [Natural Earth](https://www.naturalearthdata.com), which is in the public domain.
