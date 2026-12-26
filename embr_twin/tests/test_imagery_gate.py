"""The gate for an aerial photo, tried on a made-up one."""
import json

import pytest

from embr_twin.checks.metrics import g_imagery as g
from embr_twin.geo.dem import file_sha256


def _photo(folder, shift=0.0, licence="Open Government Licence", marks=((0, 0), (1000, 0), (400, 900))):
    img = folder / "x_ortho.png"
    img.write_bytes(b"not really a picture")
    (folder / "x_ortho.manifest.json").write_text(json.dumps({
        "kind": "orthophoto", "image_sha256": file_sha256(img), "source": {"name": "x", "url": "https://example.org/x", "licence": licence},
        "grid": {"crs": "EPSG:2955", "west_E": 1000.0, "north_N": 2000.0, "pixel_m": 0.2},
        "landmarks": [{"name": f"{r},{c}", "pixel": [r, c], "EN": [1000.1 + 0.2 * c + shift, 1999.9 - 0.2 * r], "EN_from": "test"} for r, c in marks]}))


def test_a_photo_in_place_passes_and_a_shifted_one_does_not(tmp_path):
    assert g.measure(tmp_path)["ortho_landmark_err_m"] is None
    _photo(tmp_path)
    assert g.measure(tmp_path)["ortho_landmark_err_m"] < 1e-6 and g.measure(tmp_path)["license_recorded"]
    _photo(tmp_path, shift=1.5, licence="unknown")
    assert g.measure(tmp_path)["ortho_landmark_err_m"] == pytest.approx(1.5) and not g.measure(tmp_path)["license_recorded"]


def test_too_little_to_judge_by_is_refused(tmp_path):
    _photo(tmp_path, marks=((0, 0), (1, 1), (2, 2)))
    with pytest.raises(ValueError, match="each other"):
        g.measure(tmp_path)
    _photo(tmp_path)
    (tmp_path / "x_ortho.png").write_bytes(b"another picture")
    with pytest.raises(ValueError, match="not the one"):
        g.measure(tmp_path)
