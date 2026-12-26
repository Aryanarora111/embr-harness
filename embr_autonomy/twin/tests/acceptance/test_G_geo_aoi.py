"""Gate G_geo_aoi: the area, the route and the right to use every file are written down and checked."""
import copy

import pytest

from embr_twin.checks.metrics import g_geo_aoi as g
from embr_twin.defaults import SITE
from embr_twin.geo.catalog import load_entry
from embr_twin.geo.paths import Paths


def test_both_ends_of_every_route_are_in_the_area_and_on_the_terrain():
    site, paths = load_entry("sites", SITE), Paths.load(SITE)
    for r in g.route_record(site, paths).values():
        assert r["ends_in_box"] and r["line_on_terrain"]
    moved = copy.deepcopy(site)
    next(iter(moved["routes"].values()))["to_wgs84"][1] += 1.0  # 111 km north
    assert not all(r["ends_in_box"] for r in g.route_record(moved, paths).values())


def test_the_route_runs_between_the_two_places_it_names():
    pytest.importorskip("pyproj")
    from pyproj import Transformer

    site, paths = load_entry("sites", SITE), Paths.load(SITE)
    to = Transformer.from_crs(4326, site["crs"], always_xy=True)
    for name, r in site["routes"].items():
        line = paths.route(name)
        for end, at in ((r["from_wgs84"], line[0]), (r["to_wgs84"], line[-1])):
            assert abs(complex(*at) - complex(*to.transform(*end))) < 30.0  # the nearest mapped path to the named place


def test_no_file_is_used_without_a_licence(tmp_path):
    files = g.files_in_use()
    assert len(files) >= 5 and all(f and all(map(g.usable, f.values())) for f in files.values()), files
    (tmp_path / "found_somewhere.npz").write_bytes(b"")
    assert g.files_in_use(tmp_path)["found_somewhere.npz"] == {} and not g.usable("UNKNOWN")


def test_the_route_says_where_it_comes_from():
    site, paths = load_entry("sites", SITE), Paths.load(SITE)
    assert all(r["documented"] for r in g.route_record(site, paths).values())
    silent = copy.deepcopy(site)
    next(iter(silent["routes"].values()))["to_basis"] = ""
    assert not all(r["documented"] for r in g.route_record(silent, paths).values())
