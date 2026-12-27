"""Gate G_imagery: the aerial photo lies where the ground is, and its licence is on record. Without a photo nothing here passes."""
import json

import pytest

from embr_twin.checks.metrics import g_imagery as g
from embr_twin.geo.dem import DATA_DIR

if g.photo(DATA_DIR) is None:
    pytest.skip("there is no aerial photo yet", allow_module_level=True)


def test_landmarks_are_within_a_metre():
    assert g.measure()["ortho_landmark_err_m"] <= 1.0


def test_the_licence_and_the_source_are_recorded():
    assert g.measure()["license_recorded"]


def test_the_photo_has_the_coordinates_of_the_terrain():
    from embr_twin import defaults
    from embr_twin.geo.dem import DEM

    m = json.loads(g.photo(DATA_DIR).read_text())
    assert m["grid"]["crs"] == DEM.load(name=defaults.TERRAINS["hrdem1m"]).manifest["grid"]["crs"]
