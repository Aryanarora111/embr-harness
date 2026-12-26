"""Risk by place, mapped ways and the comparison of routes: what the dashboard shows of finished studies."""
import gzip
import json

import pytest

from embr_twin.api import published
from embr_twin.api.envelope import numbers_without_provenance

TRAIL = "quail_ridge_trail_v1"


def _drives(scenario=None):
    with gzip.open(published.FORECASTS / TRAIL / "episodes.jsonl.gz", "rt") as f:
        return [r for r in map(json.loads, f) if r["outcome"] not in ("sim_error", "bad_start") and scenario in (None, r["scenario"])]


@pytest.mark.parametrize("scenario", ["nominal", "all"])
def test_every_drive_is_in_the_square_it_started_in(scenario):
    r = published.risk(TRAIL, scenario)
    rows = _drives(None if scenario == "all" else scenario)
    assert sum(c["drives"] for c in r["cells"]) == len(rows)
    for c in r["cells"]:
        mine = [q for q in rows if 0 <= q["place"]["centre_E"] - c["E"] < r["cell_m"] and 0 <= q["place"]["centre_N"] - c["N"] < r["cell_m"]]
        failed = sum(q["outcome"] != "success" for q in mine)
        assert (len(mine), failed) == (c["drives"], c["failed"])
        if len(mine) < r["min_drives"]:
            assert c["share"] is None and c["ci90"] is None  # too few to give a share
        else:
            assert c["share"] == pytest.approx(failed / len(mine), abs=1e-3) and c["ci90"][0] < c["ci90"][1]
    assert numbers_without_provenance(r) == [] and "not the risk for the real rover" in r["note"]


def test_unknown_studies_scenarios_and_missions_without_places_are_refused():
    for name, scenario in ((TRAIL, "snowstorm"), ("nope", "nominal"), ("../forecasts/" + TRAIL, "nominal"), ("quail_ridge_missions_v1", "nominal")):
        with pytest.raises(KeyError):
            published.risk(name, scenario)


def test_the_trail_study_lies_along_the_trail():
    """Study places, squares and the mapped trail share one coordinate system."""
    import numpy as np

    from embr_twin.geo.paths import _project

    line = np.array(next(q["xy"] for q in published.trails()["routes"] if q["name"] == "pine_trail"))
    off = [_project(line, np.array([q["place"]["centre_E"], q["place"]["centre_N"]]))[0] for q in _drives()]
    assert max(off) < 0.1


def test_trails_say_which_way_is_the_mapped_route_and_where_they_come_from():
    t = published.trails()
    main = [r for r in t["routes"] if not r["alternative_to"]]
    assert [r["name"] for r in main] == ["pine_trail"] and len(t["routes"]) >= 2
    assert "OpenStreetMap" in t["attribution"] and t["licence"].startswith("ODbL") and numbers_without_provenance(t) == []
