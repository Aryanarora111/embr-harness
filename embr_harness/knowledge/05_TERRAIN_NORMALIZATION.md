# 05 — Terrain normalisation: DEM → shared ENU frame → MuJoCo + frontend

Reference implementation: `embr_harness/reference/terrain_hfield.py`, tests in `reference/tests/test_reference.py` (VERIFIED with MuJoCo 3.17.0 by raycasting the compiled heightfield at asymmetric landmarks: error < 2 mm at vertices, < 5 cm between vertices).

## Frames
- Projected: E, N in metres (EPSG:2955 NAD83(CSRS)/UTM 11N, confirm against source), H orthometric (CGVD2013).
- Local ENU: x = E − E0, y = N − N0, z = H − H0, with (E0, N0, H0) chosen once per world and stored in the terrain manifest. Keeps float32 precision (UTM northings ≈ 5.5 × 10⁶ m would lose cm precision in float32).
- three.js: (x, y, z)_three = (x_enu, z_enu, −y_enu). Proper rotation (det +1), so quaternions map the same way: (w, x, y, z)_enu → (x, z, −y, w) in three's xyzw order.

## Grid conventions
- Raster row 0 = north, column 0 = west; values at pixel centres (GDAL "pixel is area": centre = corner + half pixel).
- Vertices = pixel centres. Extent: width = (ncol − 1)·dx, length = (nrow − 1)·dy.

## MuJoCo heightfield (SOURCE-REPORTED from MuJoCo XML reference, VERIFIED here)
- `<hfield nrow ncol size="rx ry elevation_z base_z">`; rx = width/2, ry = length/2.
- Runtime data (`model.hfield_data`) must be normalised to [0, 1] by the user and is stored **bottom-to-top (row 0 = south)**. Writing a north-up raster without `np.flipud` mirrors the terrain north–south; the test `test_wrong_orientation_detected` proves the check catches this.
- World height of a vertex = geom_z + elevation_z · data. With geom_z = hmin − H0 and elevation_z = hmax − hmin, local height = h − H0.
- Each grid cell is split into two triangles, so heights between vertices differ from bilinear interpolation by O(curvature·dx²).
- Collisions between a heightfield and one geom are limited (mjMAXCONPAIR = 50 contacts per pair); check contact counts for the base plate on rough ground.

## Worked example (the fixture in `reference/tests/test_reference.py`)
41 × 61 vertices at 0.5 m (30 m wide, 20 m long), west centre E = 500000, north centre N = 5530020, local origin (E0, N0, H0) = (500010, 5530000, 430). Heights rise 6 m to the east and 2 m to the north, plus a 1.5 m bump near the north-west corner, so any flip or transpose is visible. Then rx = 15 m, ry = 10 m, elevation_z = relief, and raycasts down onto the compiled MuJoCo model recover the sampled vertex heights to < 2 mm (float32 normalisation). Writing the same data without `flipud` produces errors > 1 m at the landmarks, which the test asserts.

## Pipeline (DESIGN for `embr_twin/geo/`)
1. Read manifest → open rasters → reproject to the world CRS (rasterio `reproject`, bilinear for heights) → clip to patch + buffer.
2. NoData: fill small holes by inverse-distance, mask large ones; store the mask; forbid robot spawn in masked cells.
3. Optional smoothing only with a recorded kernel; never silently.
4. Slope/aspect with `slope_aspect` (central differences, dz/dN = −d(row)/dy). Store traversability layers.
5. Write the artifact: `terrain/<id>/heights.npy` (float32, north-up), `manifest.json` (frame, grid, sources, checksums, version). Physics builds the hfield from it; the frontend fetches the same file through the API.
6. Tiles for the corridor: overlapping tiles share edge vertices exactly; HRDEM projects are not edge-matched, so record seams and blend inside the overlap with a declared method.
