# Quail Ridge integration — how the rover meets the Kelowna terrain

1. **AOI manifest** (`embr_autonomy/twin/data_manifests/aoi_upper_cascades_quail_ridge.json`): corridor polygon (EPSG:4326 + projected EPSG:2955 to confirm), named waypoints (Upper Cascades residence, Pine Trail start/end, Quail Ridge target area), each with source and date. Coordinates are UNKNOWN today: the build container could not reach OSM or BC/City portals. First Mac task for G_geo_aoi is to digitise them from a licensed source and cite it.
2. **Calibration patch first:** a ≈ 200 × 200 m bare-earth DTM patch on Pine Trail (G_terrain_patch). Then the full corridor (≈ 2 km walking route by the UBC "25-minute walk" description; length UNVERIFIED) as tiles (G_corridor_visual).
3. **Same robot:** the twin's robot definition is dropped onto the heightfield at a reset pose computed from the terrain height under the footprint plus clearance; physics settles it.
4. **Same frame in UI:** frontend loads the terrain manifest and height array; positions stream in ENU; conversion `enu_to_three(x,y,z) = (x, z, -y)`.
5. **Hotspots:** scenario hotspots are placed in ENU from the scenario file (never from the AOI code); thermal sensor renders them; mission uses only MissionView.
6. **Honesty:** the UI marks terrain source, resolution, acquisition year and licence; vegetation, rocks and logs are scenario objects (DESIGN), not survey data, unless a source is cited.
