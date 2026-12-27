"""Gate G_terrain_patch: the ground the wheels touch is the surveyed ground, the right way round and at the right scale."""
import numpy as np
import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.checks import fixtures  # noqa: E402
from embr_twin.checks.metrics import g_terrain_patch as g  # noqa: E402
from embr_twin.geo.dem import DEM, dataset_path  # noqa: E402
from embr_twin.sim.terrain_sim import TerrainSim  # noqa: E402


@pytest.fixture(scope="module")
def m():
    return g.measure()


def test_heights_match_the_survey_between_the_grid_points_too(m):
    assert m["hfield_vs_source_rmse_m"] <= 0.02 and m["valid_fraction"] >= 0.99
    assert all(p["relief_m"] > 2 for p in m["details"]["patches"])  # there is something to get wrong


def test_the_patch_ends_where_it_should(m):
    assert m["extent_error_m"] <= 0.01


def test_hilltops_and_hollows_are_in_their_places(m):
    assert m["orientation_landmark_err_m"] <= 0.5
    # A mirrored or turned patch would be metres off, so the small error above says something.
    assert all(p["rmse_if_mirrored_or_turned_m"] > 20 * p["rmse_m"] for p in m["details"]["patches"])


def test_the_default_world_stands_on_a_licensed_bare_earth_survey(m):
    assert m["is_real_elevation"] and m["is_bare_earth"]
    assert not DEM.load(name="cop30").manifest["source"]["surface"].upper().startswith("DTM")  # the 30 m model has trees in it


def test_east_and_north_are_not_swapped_on_a_ground_with_a_known_answer():
    p = fixtures.dem_of(lambda x, y: 0.05 * x + 0.2 * y).patch(0.0, 0.0)
    ts = TerrainSim(p, rover=fixtures.rover(), settle_s=0)
    assert ts.ground_z(10.0, 0.0) == pytest.approx(0.5, abs=0.002) and ts.ground_z(0.0, 10.0) == pytest.approx(2.0, abs=0.002)
    assert ts.ground_z(-10.0, 5.0) == pytest.approx(0.5, abs=0.002)


def test_a_damaged_grid_file_is_refused(tmp_path):
    src = dataset_path("cop30")
    for q in (src, src.with_suffix(".manifest.json")):
        (tmp_path / q.name).write_bytes(q.read_bytes())
    data = bytearray((tmp_path / src.name).read_bytes())
    data[len(data) // 2] ^= 1
    (tmp_path / src.name).write_bytes(bytes(data))
    with pytest.raises(ValueError, match="hash"):
        DEM.load(path=tmp_path / src.name)


def test_a_patch_over_the_edge_is_refused_not_filled_in():
    d = DEM.load(name="cop30")
    w, s, *_ = d.bounds_EN()
    with pytest.raises(ValueError, match="outside"):
        d.patch(w + 10.0, s + 100.0)
    assert np.isfinite(d.heights).all()
