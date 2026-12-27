"""The drive along the whole trail: legs join up, and only a rover that stops getting ahead counts as needing help."""
import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim


def test_position_along_a_trail():
    from embr_twin.eval.corridor import _along, _at, _nearest

    xy = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]])
    s = _along(xy)
    assert s[-1] == 20.0 and _at(xy, s, 15.0) == pytest.approx([10.0, 5.0]) and _at(xy, s, 99.0) == pytest.approx([10.0, 10.0])
    assert _nearest(xy, s, np.array([12.0, 4.0]), 0.0, 20.0) == pytest.approx(14.0)
    assert _nearest(xy, s, np.array([12.0, 4.0]), 0.0, 6.0) == pytest.approx(6.0)  # never past the part looked at


@needs_sim
def test_the_drive_goes_on_over_the_edge_of_a_patch():
    from embr_twin.eval.corridor import run_day

    r = run_day("nominal", 0, metres=45.0)
    assert r["helps"] == len(r["help_places"]) and len(r["legs"]) >= 2 + r["helps"] and r["drive"] == "continuous"
    t = np.array(r["track"])
    assert (np.diff(t[:, 0]) > 0).all() and np.abs(np.diff(t[:, 0])).max() < 2.5
    if not r["helps"]:  # neither the rover nor what it believes jumps when the patch moves on
        assert np.hypot(*np.diff(t[:, 1:3], axis=0).T).max() < 1.3
        assert np.hypot(*(t[:, 4:6] - t[:, 1:3]).T).max() < 5.0
    assert r["obstacles"] and {"kind", "E", "N", "size"} <= set(r["obstacles"][0])


def _worlds():
    from embr_twin.geo.dem import DEM
    from embr_twin.scene.priors import ScenePrior
    from embr_twin.scene.rolling import RollingWorld

    w, dem = RollingWorld(ScenePrior.load("quail_ridge_v1")), DEM.load(name="cop30")
    west, s, e, n = dem.bounds_EN()
    a = w.sample(dem.patch(0.5 * (west + e), 0.5 * (s + n), 40.0, 0.5), np.random.default_rng(1))
    b = w.sample(dem.patch(0.5 * (west + e) + 20.0, 0.5 * (s + n) - 6.0, 40.0, 0.5), np.random.default_rng(2))
    return w, a, b


def test_the_world_stays_when_the_patch_moves_on():
    w, a, b = _worlds()
    for x, y in ((0.0, 0.0), (12.0, 7.5), (-14.0, 30.0)):  # shared by both, away from the old edge
        assert b.truth.height_local(x, y) + b.truth.H0 == pytest.approx(a.truth.height_local(x + 20.0, y - 6.0) + a.truth.H0, abs=1e-6)
    now = {o.uid: o for _, o in w.objects()}
    was = {o.uid: o for q in (a.trees, a.rocks, a.logs) for o in q}
    stay = [u for u, o in was.items() if max(abs(o.x - 20.0), abs(o.y + 6.0)) < 39.0]
    assert len(stay) > 20 and all((now[u].x, now[u].y) == pytest.approx((was[u].x - 20.0, was[u].y + 6.0)) for u in stay)
    new = [o for u, o in now.items() if u not in was]
    assert new and all(max(abs(o.x + 20.0), abs(o.y - 6.0)) > 39.0 for o in new)
    r = next(o for o in b.rocks if o.uid in was)
    gap = r.z - b.truth.height_local(r.x, r.y)
    assert gap == pytest.approx(was[r.uid].z - a.truth.height_local(was[r.uid].x, was[r.uid].y), abs=1e-6)  # not floating


def test_the_driver_takes_its_memory_along():
    from embr_twin.autonomy.planner import CELL, LocalPlanner

    w, a, b = _worlds()
    p = LocalPlanner()
    p._setup(type("V", (), {"prior_map": a.belief}))
    p.hits[p._ij(24.0, -4.0)] = 1.0
    p.blocked = [(22.0, -5.0, 0.35)]
    p.moved(20.0, -6.0)
    p._setup(type("V", (), {"prior_map": b.belief}))
    assert np.argwhere(p.hits > 0.5).tolist() == [list(p._ij(4.0, 2.0))] and p.blocked == [(2.0, 1.0, 0.35)] and CELL * 5 == pytest.approx(2.0)
