# 04 — Geography, AOI and data plan

## Area of interest (DESIGN; coordinates UNKNOWN)
Route: UBC Okanagan Upper Cascades residence → Pine Trail → Quail Ridge, Kelowna, BC. The UBC off-campus housing guide (SOURCE-REPORTED) describes Quail Ridge as a "25-minute walk (Pine Trail)" from campus, i.e. roughly 2 km (INFERRED). The polygon, waypoints and route line must be digitised on the Mac from a licensed source and recorded in the AOI manifest with source and date. The build container could not reach OpenStreetMap, Overpass, LidarBC or City of Kelowna GIS hosts.

## Candidate datasets (licence and properties as SOURCE-REPORTED by the listed pages)
| Dataset | Content | Res. | CRS / datum | Licence | Status for Kelowna |
|---|---|---|---|---|---|
| NRCan HRDEM (CanElevation) | lidar DTM + DSM, GeoTIFF/COG, STAC | 1 m (some 2 m) | NAD83(CSRS) UTM; CGVD2013 heights | OGL-Canada 2.0 | coverage UNKNOWN; query STAC `collections=hrdem-lidar` with the AOI bbox |
| LidarBC | classified LAZ point clouds + derived DEM | project-dependent | project-dependent (read file metadata) | OGL-BC 2.0 | portal JS-only; coverage UNKNOWN |
| City of Kelowna 2023 contours (1 m) | contours derived from 2023 DEM | 1 m interval | read metadata | OGL-Kelowna (confirm) | metadata page read; DEM itself may need request |
| City of Kelowna orthophotos | aerial imagery 2015–2021 (ECW mosaic ≈ 4–5 GB) | sub-metre (confirm) | read metadata | City open data licence (confirm) | for G_imagery only |
| BC TRIM / CDED | DEM | 25 m | NAD83 / CGVD28 | OGL-BC | fallback; too coarse for track-scale physics |

Preference: HRDEM DTM 1 m if it covers the corridor → LidarBC LAZ ground class gridded to 0.5–1 m → City DEM → TRIM only for context outside the corridor.

## Acquisition procedure (G_geo_aoi)
1. Write the AOI manifest (polygon WGS84, projected bbox with 100 m buffer, waypoints with sources).
2. Query STAC: `curl -s "https://datacube.services.geo.ca/stac/api/search?collections=hrdem-lidar&bbox=<minlon>,<minlat>,<maxlon>,<maxlat>"`; record item ids, asset URLs, acquisition dates.
3. Download to `data/raw/<source>/` (git-ignored), record SHA-256, licence text, size. Large files go through `harness job run`.
4. Read CRS, vertical datum, resolution, NoData, extent from file metadata (rasterio/`gdalinfo -json`). Never type these from memory.
5. `data_manifests/terrain_<patch>.json` lists every input with checksum and licence; the twin refuses to build from an unlisted file.

## Licence and attribution
The UI footer and exported reports show dataset name, provider, year and licence for every visible layer. Imagery is optional and shown only when its licence permits.

## Scale caveats
A 1 m DTM cannot represent rocks, roots or logs that matter at track scale (idler radius 0.089 m). Those are scenario objects with declared distributions, not terrain truth.
