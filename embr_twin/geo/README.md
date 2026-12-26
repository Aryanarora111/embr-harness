# Open data: what we use, why, and how to swap it

Every dataset is described by one JSON file and read by one importer. The importers write files into the
repository, with source, licence and date. The simulator reads only those files, so it runs offline and
does not know which service the data came from.

| What | Used now | Importer | Result | Read with |
|---|---|---|---|---|
| Ground height | NRCan HRDEM lidar, 1 m, flown 2018 (Open Government Licence - Canada) | `import_terrain.py` | `embr_twin/data/*.npz` | `dem.DEM.load(name=...)` |
| Trees, buildings | Height difference between HRDEM surface and ground models | `canopy.py` | `embr_twin/data/*_objects2018.npz` | `canopy.SiteObjects` |
| Trails, roads, routes | Overture Maps, from OpenStreetMap (ODbL 1.0) | `import_paths.py` | `routes/<site>.json` | `paths.Paths.load(site).route(name)` |
| Rain and snow days | NOAA GHCN-Daily, station on the UBCO campus, since 2013 | `import_weather.py` | `weather/<site>.json` | `import_weather.load(site)` |

Other mapped ways between the same two places come from `python -m embr_twin.geo.alternatives --site quail_ridge`,
which needs no network. Run it again after `import_paths.py`.

`routes/quail_ridge.json` is derived from OpenStreetMap: keep the attribution, and share changes to that
file under ODbL. The code is not affected.

## Why these

- **HRDEM** is the only 1 m bare-earth source found that covers the site and can be read in pieces without an
  account. The 2018 flight is the only Okanagan project in NRCan's public bucket (checked 2026-12-24).
  Copernicus 30 m (`cop30`) and Terrain Tiles (`terrain_tiles`) work anywhere on Earth but hide steep banks.
- **Overture** has the same trails as OpenStreetMap, as files that can be filtered by area, with junctions
  marked. OpenStreetMap's own servers are for light use and are blocked in the cloud environment.
- **GHCN-Daily** has the campus station itself, with quality flags.

## Looked at, not used

| Source | Why not (yet) |
|---|---|
| ESA WorldCover 10 m land cover | Reachable, but one cell is larger than the trail, and we have no friction value per class. Useful once friction is measured on several kinds of ground. |
| Sentinel-2 images, 10 m | Reachable. Good for a map background, too coarse for logs, rocks or the trail itself. |
| City of Kelowna aerial photos | Better for the dashboard, but the host is blocked here and the licence needs a look. |
| Rock and log counts | No open data found. Count them on a walk; every range in the forecast study says how. |

## Change something

| To | Do |
|---|---|
| Use another elevation source | Add `sources/<id>.json` (copy one), then `python -m embr_twin.geo.import_terrain --source <id> --site quail_ridge` |
| Use your own GeoTIFF | `python -m embr_twin.geo.import_terrain --file survey.tif --licence "own survey" --name my_hill --bbox ... --crs ...` |
| Use your own GPS track as the trail | Save it as GeoJSON, then `python -m embr_twin.geo.import_paths --site quail_ridge --file walk.geojson --licence "own track"` |
| Add a route | Add it under `routes` in `sites/<site>.json` (from, to, why), then run `import_paths` |
| Refresh the map | Set `release` in `map_sources/overture_paths.json` (Overture drops old releases), then run `import_paths` |
| Move to another place | Add `sites/<site>.json`, run the importers, then copy a study in `forecast/studies/` and change `site` and `prior` |
| Support another map service | Write one function that returns features and list it in `READERS` in `import_paths.py` |

Then point a scene prior's `terrain` at the new grid, and run `python -m pytest embr_twin/tests -k "terrain or paths or weather or canopy"`.
Install `embr_twin/requirements-geo.txt` for importing. Reading the results needs only NumPy.
