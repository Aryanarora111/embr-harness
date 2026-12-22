"""Real terrain data: integrity, georeferencing and patch cutting. No simulator needed."""
import numpy as np
import pytest

from embr_harness.reference.terrain_hfield import sample_bilinear
from embr_twin.geo import aoi
from embr_twin.geo.dem import DATA, DEM, decode_cm, encode_cm

# easting, northing (EPSG:2955), height: nearest source cell, read with rasterio on 2026-12-22
SOURCE_POINTS = [(327800.0, 5534300.0, 477.36), (328900.0, 5535800.0, 413.57), (330100.0, 5534100.0, 429.88), (330600.0, 5536200.0, 437.21)]


@pytest.fixture(scope="module")
def dem():
    return DEM.load()


def test_manifest_matches_data_and_is_honest(dem):
    m = dem.manifest
    assert m["aoi_status"] == aoi.STATUS == "ESTIMATED"
    assert m["source"]["surface"].startswith("DSM")
    assert "Copernicus" in m["source"]["attribution"]
    assert m["grid"]["crs"] == aoi.PROJECTED_CRS
    assert (dem.grid.nrow, dem.grid.ncol) == (m["grid"]["nrow"], m["grid"]["ncol"])


def test_hash_check_rejects_tampering(tmp_path, dem):
    bad = tmp_path / DATA.name
    raw = bytearray(DATA.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    bad.write_bytes(bytes(raw))
    (tmp_path / DATA.with_suffix(".manifest.json").name).write_text(DATA.with_suffix(".manifest.json").read_text())
    with pytest.raises(ValueError, match="hash"):
        DEM.load(bad)


def test_heights_are_plausible_for_kelowna(dem):
    h = dem.heights
    assert np.all(np.isfinite(h))
    # Okanagan Lake is ~342 m; UBCO and Quail Ridge sit roughly 400-600 m.
    assert 350 < h.min() < h.max() < 700
    for name in dem.manifest["waypoints"]:
        assert 380 < dem.height(*dem.waypoint_EN(name)) < 600


def test_aoi_covers_waypoints(dem):
    w, s, e, n = dem.bounds_EN()
    for name in dem.manifest["waypoints"]:
        E, N = dem.waypoint_EN(name)
        assert w + 100 < E < e - 100 and s + 100 < N < n - 100


def test_patch_is_centred_and_matches_dem(dem):
    E, N = dem.waypoint_EN("quail_ridge_est")
    p = dem.patch(E, N, half_size=40.0, spacing=0.5)
    assert p.heights_local.shape == (161, 161)
    assert abs(p.height_local(0, 0)) < 1e-9
    for dx, dy in [(20.0, -10.0), (-35.0, 30.0), (0.0, 39.0)]:
        ref = sample_bilinear(dem.heights, dem.grid, E + dx, N + dy) - p.H0
        assert abs(p.height_local(dx, dy) - ref) < 0.02
    # row 0 is north
    assert abs(p.heights_local[0, 80] - (dem.height(E, N + 40) - p.H0)) < 1e-6


def test_patch_outside_dem_is_refused(dem):
    w, s, _, _ = dem.bounds_EN()
    with pytest.raises(ValueError):
        dem.patch(w + 5, s + 5)


def test_synthetic_roughness_is_opt_in_and_scaled(dem):
    E, N = dem.waypoint_EN("quail_ridge_est")
    smooth = dem.patch(E, N)
    rough = dem.patch(E, N, roughness_m=0.03, rng=np.random.default_rng(1))
    diff = rough.heights_local - smooth.heights_local
    assert abs(diff.std() - 0.03) < 0.003
    assert smooth.roughness_m == 0.0


# --- 1 m bare-earth grid (NRCan HRDEM) ---------------------------------------------------------
@pytest.fixture(scope="module")
def lidar():
    return DEM.load(name="hrdem1m")


def test_lidar_manifest_says_what_is_known_and_what_is_not(lidar):
    s, g = lidar.manifest["source"], lidar.manifest["grid"]
    assert s["surface"].startswith("DTM") and s["file"]["crs"] == "EPSG:3979" and g["crs"] == aoi.PROJECTED_CRS
    assert "Open Government Licence" in s["licence"] and s["http"]["ETag"]
    assert "UNVERIFIED" in s["vertical_transform"] and s["whole_file_sha256"] is None  # never a made-up hash
    assert lidar.manifest["waypoint_status"] == "ESTIMATED"


def test_lidar_grid_is_registered_on_the_copernicus_grid(lidar, dem):
    """Same corners, and the two surfaces agree best at zero shift: no swapped axes, no flipped rows."""
    assert np.allclose(lidar.bounds_EN(), dem.bounds_EN()) and np.isfinite(lidar.heights).all()
    fine, coarse = lidar.heights[::10, ::10], dem.heights
    assert fine.shape == coarse.shape
    core = np.s_[20:-20, 20:-20]
    spread = {(i, j): np.std(np.roll(fine, (i, j), (0, 1))[core] - coarse[core])
              for i in (-6, -3, 0, 3, 6) for j in (-6, -3, 0, 3, 6)}
    assert min(spread, key=spread.get) == (0, 0)
    for wrong in (fine[::-1], fine[:, ::-1]):
        assert np.std(wrong[core] - coarse[core]) > 5 * spread[(0, 0)]


def test_lidar_heights_against_points_read_from_the_source_file(lidar):
    """Independent check: values read straight from the 30 GB source (EPSG:3979) at four places."""
    for E, N, z in SOURCE_POINTS:
        assert lidar.height(E, N) == pytest.approx(z, abs=0.15)


def test_centimetre_coding_is_lossless_to_half_a_centimetre():
    h = np.random.default_rng(0).uniform(400, 600, (40, 30))
    assert np.abs(decode_cm(encode_cm(h)) - h).max() <= 0.005 + 1e-9
