---
name: embr-terrain-import
description: Import a DEM (NRCan HRDEM, LidarBC, City of Kelowna) into a versioned terrain artifact and a MuJoCo heightfield sharing one ENU frame with the frontend. Use for G_geo_aoi, G_terrain_patch, G_terrain_reuse, G_physics_terrain.
when_to_use: Any terrain, AOI, heightfield or frame-conversion work.
allowed-tools: Read, Bash, Write, Edit
---
Load `embr_harness/knowledge/05_TERRAIN_NORMALIZATION.md` and `04_GEOGRAPHY_AND_DATA.md`.
1. AOI comes from a manifest (`embr_autonomy/twin/data_manifests/aoi_<name>.json`): polygon in EPSG:4326 plus projected CRS, source, date. Never hardcode coordinates in code.
2. Download with checksums into `data/raw/<source>/`, keep licence text, record CRS, vertical datum, resolution, NoData, acquisition date from the file metadata (`gdalinfo -json` or rasterio), not from memory.
3. Reproject to one projected CRS (default EPSG:2955 NAD83(CSRS)/UTM 11N; confirm), clip with a buffer, fill or mask NoData and record the mask.
4. Build the heightfield with `embr_harness/reference/terrain_hfield.py` (`build_hfield` flips north-up rows to MuJoCo's south-first order and normalises to [0, 1]). Keep its raycast tests passing.
5. The frontend uses the same artifact (`terrain_manifest.json` + height array) and `enu_to_three`. Frame parity test: identical landmarks in both.
6. MuJoCo limits hfield contacts to 50 per geom pair; check contact count on rough patches.
