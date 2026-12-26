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


def test_trail_drives_with_and_without_a_stored_path(tmp_path, monkeypatch):
    import json

    from embr_twin.api import corridor

    legs = [{"from_m": 0.0, "outcome": "success", "time_s": 60.0, "path_m": 30.0, "off_trail_m": 0.4, "longest_contact_s": 0.0},
            {"from_m": 28.0, "outcome": "no_progress", "time_s": 200.0, "path_m": 20.0, "off_trail_m": 0.6, "longest_contact_s": 12.0}]
    old = {"scenario": "nominal", "day": 0, "seed": 1, "metres": 56.0, "helps": 1, "hours": 0.07, "median_off_trail_m": 0.5, "legs_leaning_on_an_obstacle": 1, "legs": legs}
    place = {"t": 200.0, "E": 323000.0, "N": 5535000.0, "along_m": 41.0, "outcome": "no_progress"}
    new = {**old, "day": 1, "drive": "continuous", "track": [[0.0, 1.0, 2.0, 0.1, 1.1, 2.1, 0]], "help_places": [place], "obstacles": []}
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "days.jsonl").write_text("\n".join(json.dumps(q) for q in (old, new)) + '\n{"scenario": "nomi')  # a day being written
    monkeypatch.setattr(corridor, "places", lambda: (tmp_path,))
    assert [(q["day"], q["helps"]["value"], q["has_track"]) for q in corridor.listing()] == [(0, 1, False), (1, 1, True)]
    a, b = corridor.day("a", "nominal", 0), corridor.day("a", "nominal", 1)
    assert a["track"] is None and not a["continuous"] and a["help_places"][0]["along_m"] == 28.0 and not a["help_places"][0]["exact"]
    assert b["continuous"] and b["track"]["E"] == [1.0] and b["help_places"][0]["at"] == [323000.0, 5535000.0]
