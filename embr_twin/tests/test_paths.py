"""Mapped trails: route finding, cutting at junctions, and the shipped Quail Ridge file."""
import json

import numpy as np
import pytest

from embr_twin.geo.catalog import load_entry
from embr_twin.geo.paths import Paths, densify, find_route, length


def piece(a, b, xy, cls="path"):
    return {"nodes": [a, b], "class": cls, "xy": np.array(xy, dtype=float)}


def test_route_prefers_the_trail_joins_mid_piece_and_never_takes_stairs():
    trail = piece("a", "b", [[0, 0], [50, 40], [100, 0]])
    road, stairs = piece("a", "b", [[0, 0], [100, 0]], "secondary"), piece("a", "b", [[0, 0], [100, 0]], "steps")
    out = piece("b", "c", [[100, 0], [200, 0]])
    line, used = find_route([trail, road, stairs, out], (0, -5), (150, 5))
    assert used == [0, 3] and tuple(line[0]) == (0, 0) and tuple(line[-1]) == (150, 0)
    assert length(line) == pytest.approx(length(trail["xy"]) + 50)


@pytest.mark.parametrize("start,end", [((20, 1), (80, 1)), ((80, 1), (20, 1)), ((55, 0), (95, 0))])
def test_route_within_one_piece(start, end):
    line, _ = find_route([piece("a", "b", [[0, 0], [50, 0], [100, 0]])], start, end)
    assert length(line) == pytest.approx(abs(end[0] - start[0])) and line[0][0] == start[0] and line[-1][0] == end[0]


def test_unconnected_paths_are_an_error():
    with pytest.raises(ValueError, match="connect"):
        find_route([piece("a", "b", [[0, 0], [10, 0]]), piece("c", "d", [[0, 50], [10, 50]])], (0, 0), (0, 50))


def test_densify_keeps_the_line():
    xy = np.array([[0, 0], [12, 0], [12, 3]], dtype=float)
    d = densify(xy, 5.0)
    assert length(d) == pytest.approx(15) and np.linalg.norm(np.diff(d, axis=0), axis=1).max() <= 5.0


def test_a_geojson_track_becomes_a_route(tmp_path):
    pytest.importorskip("pyproj")
    from embr_twin.geo.import_paths import main

    line = [[-119.400, 49.943], [-119.400, 49.945], [-119.399, 49.946]]
    side = [[-119.400, 49.945], [-119.401, 49.945]]
    f = tmp_path / "walk.geojson"
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": n}, "geometry": {"type": "LineString", "coordinates": c}} for n, c in (("Walk", line), ("Side", side))]}))
    site = {**load_entry("sites", "quail_ridge"), "id": "t", "routes": {"r": {"from_wgs84": line[0], "to_wgs84": line[-1]}}}
    (tmp_path / "s.json").write_text(json.dumps(site))
    with pytest.raises(SystemExit):
        main(["--site", str(tmp_path / "s.json"), "--file", str(f)])  # where is it from?
    main(["--site", str(tmp_path / "s.json"), "--file", str(f), "--licence", "test", "--out", str(tmp_path / "o.json")])
    p = Paths.load(tmp_path / "o.json")
    assert p.spec["licence"] == "test" and length(p.route("r")) == pytest.approx(222.5 + 132.4, abs=2.0)  # degrees to metres at 49.94 N


def test_split_cuts_at_junctions():
    from embr_twin.geo.import_paths import split

    parts = split(np.array([[0, 0], [10, 0], [20, 0]], dtype=float), [("m", 0.25), ("e", 1.0)], "x")
    assert [n for n, _ in parts] == [["x:start", "m"], ["m", "e"]] and [length(p) for _, p in parts] == pytest.approx([5, 15])


def test_shipped_route_lies_on_the_terrain_and_uses_pine_trail():
    from embr_twin.geo.dem import DEM

    p, dem = Paths.load("quail_ridge"), DEM.load(name="hrdem1m")
    r = p.spec["routes"]["pine_trail"]
    assert "Pine Trail" in r["along"] and "OpenStreetMap" in p.spec["attribution"] and p.spec["licence"]
    xy = p.route("pine_trail", step=2.0)
    z = np.array([dem.height(e, n) for e, n in xy])
    assert np.isfinite(z).all() and 900 < length(xy) < 1600
    assert p.nearest(*xy[len(xy) // 2])[0] < 0.1


def test_alternatives_join_the_same_ends_and_lie_elsewhere():
    from embr_twin.geo.alternatives import APART_SHARE, LONGER, alternatives, apart

    p = Paths.load()
    base, found = p.route("pine_trail"), alternatives(p, "pine_trail")
    assert found
    for r in found:
        xy = np.array(r["xy"])
        assert np.linalg.norm(xy[0] - base[0]) < 0.1 and np.linalg.norm(xy[-1] - base[-1]) < 0.1
        assert apart(xy, base) >= APART_SHARE and length(xy) <= LONGER * length(base)
    # the shipped file holds what the method finds, and says it is derived
    shipped = [r for r in p.spec["routes"].values() if r.get("alternative_to") == "pine_trail"]
    assert [r["xy"] for r in shipped] == [r["xy"] for r in found] and all(r["status"] == "COMPUTED" for r in shipped)


def test_route_study_tries_every_route_on_the_same_rovers():
    from embr_twin.forecast.study import Study

    s = Study.load("quail_ridge_routes_v1")
    assert {s.leg(k)["route"] for k in s.scenarios} == set(Paths.load().routes)
    a, b = (s.draw(f"{r}.dry", 3)["unknowns"] for r in ("pine_trail", "pine_trail_alternative_1"))
    assert a == b
