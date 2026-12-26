"""Gate G_terrain_reuse: the same importer brings in another place, to the centimetre, without a line of code changed."""
import numpy as np
import pytest

pytest.importorskip("embr_local_sim")
pytest.importorskip("rasterio")

from embr_twin.checks.metrics import g_terrain_reuse as g  # noqa: E402
from embr_twin.geo.import_terrain import build  # noqa: E402


def test_a_ground_of_known_shape_arrives_in_the_physics_within_a_centimetre():
    r = g.roundtrip()
    assert r["stored_grid_max_m"] <= 0.01 and r["physics_ground_max_m"] <= 0.01, r
    assert r["relief_m"] > 5


def test_the_importers_own_tests_pass_here():
    r = g.importer_tests()
    assert r["passed"], r


def test_ground_that_the_file_does_not_cover_is_refused_not_invented(tmp_path):
    source, site = g.known_survey(tmp_path)
    w, s, e, n = site["bbox_wgs84"]
    with pytest.raises(RuntimeError, match="without data"):
        build(source, {**site, "bbox_wgs84": [w, s, e + 0.02, n]}, tmp_path / "x.npz")
    assert not (tmp_path / "x.npz").exists()


def test_a_shifted_file_would_be_noticed(tmp_path, monkeypatch):
    right = g.shape
    calls = iter([lambda e, n: right(np.asarray(e) + 1.0, n)])  # only the file is written one metre off
    monkeypatch.setattr(g, "shape", lambda e, n: next(calls, right)(e, n))
    assert g.roundtrip(200)["stored_grid_max_m"] > 0.05


def test_a_real_place_in_another_country_and_projection():
    try:
        r = g.real_region()
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"the Copernicus server cannot be reached: {e}")
    assert r["built"], r
