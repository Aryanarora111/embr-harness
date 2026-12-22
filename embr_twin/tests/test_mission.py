"""Search mission: coverage, target bookkeeping, blind execution, faults, independent judging."""
import math

import numpy as np
import pytest

from embr_twin.eval.mission import adjudicate, run_one
from embr_twin.mission.coverage import Coverage
from embr_twin.mission.targets import Candidate, Registry
from embr_twin.tests.conftest import needs_sim


def test_coverage_needs_looks_not_distance():
    c = Coverage((-3.0, -3.0, 3.0, 3.0))
    c.observe(np.empty((0, 2)))
    assert c.fraction == 0.0
    c.observe(np.array([[50.0, 50.0]]))
    assert c.fraction == 0.0
    g = np.arange(-3, 3.1, 0.3)
    c.observe(np.array([(x, y) for x in g for y in g if x < 0]))
    assert 0.45 < c.fraction < 0.56
    x, _ = c.next_viewpoint(-3.0, 0.0, 0.0, 2.59, lambda p: True)
    assert x > -1.0  # heads for the unseen half
    assert c.next_viewpoint(-3.0, 0.0, 0.0, 2.59, lambda p: False) is None
    with pytest.raises(ValueError):
        Coverage((0.0, 0.0, 0.0, 5.0))


def _look(k, t, cx, cy, off=(0.0, 0.0), peak=200.0, sig=0.4):
    for x in np.arange(-1.0, 1.01, 0.25):
        for y in (-0.4, 0.1, 0.6):
            e = peak * math.exp(-(x * x + y * y) / (2 * sig ** 2))
            if e >= 8:
                k.add(t, cx + x, cy + y, e, off, True)


def test_candidate_centre_comes_from_its_latest_look():
    k = Candidate(1, 0.0)
    _look(k, 0.0, 2.0, 1.0)
    assert np.allclose(k.centre(), (2.0, 1.0), atol=0.05)
    _look(k, 30.0, 2.7, 1.0, off=(-0.7, 0.0))  # the wheels slipped 0.7 m in between
    assert np.allclose(k.centre(), (2.7, 1.0), atol=0.05) and np.allclose(k.map_xy, (2.0, 1.0), atol=0.05)


def test_registry_is_idempotent_and_survives_a_restart(tmp_path):
    f = tmp_path / "reg.json"
    r = Registry("m1", f)
    kw = dict(x=1.0, y=2.0, sigma_m=0.2, probe_c=90.0, t=5.0, evidence={})
    assert r.commit(3, **kw)[1] and not r.commit(3, **{**kw, "x": 9.0})[1]
    again = Registry("m1", f)
    assert len(again.records) == 1 and again.records["m1:3"].x == 1.0
    assert again.match(1.5, 2.0, 0.2, 100.0) is not None and again.match(4.0, 2.0, 0.2, 100.0) is None
    with pytest.raises(ValueError):
        Registry("other", f)


def _report(**kw):
    return {"registered": [], "rejected_repeats": [], "coverage": 1.0, "state": "COMPLETE", "reason": "", **kw}


HS = [{"x": 0.0, "y": 0.0, "buried": False}, {"x": 5.0, "y": 0.0, "buried": True}, {"x": 0.0, "y": 5.0, "buried": False}]
END = {"x": 0.1, "y": 0.0, "speed": 0.0, "home_x": 0.0, "home_y": 0.0}


def _rec(key, x, y, t=1.0):
    return {"key": key, "x": x, "y": y, "t": t}


def test_judge_does_not_trust_the_report():
    recs = [_rec("a", 0.2, 0.0), _rec("b", 5.1, 0.3), _rec("c", 0.0, 4.6)]
    rep = [{"record": "a", "x": 0.3, "y": 0.1}]
    assert adjudicate(HS, _report(registered=recs, rejected_repeats=rep), END, 0)["success"]
    away = adjudicate(HS, _report(registered=recs, rejected_repeats=rep), {**END, "x": 3.0}, 0)
    assert not away["home_reached"] and not away["success"]
    twice = adjudicate(HS, _report(registered=recs + [_rec("d", 0.1, 0.1, 2.0)], rejected_repeats=rep), END, 0)
    assert twice["double_registrations"] == 1 and not twice["success"]
    ghost = adjudicate(HS, _report(registered=recs + [_rec("d", 9.0, 9.0)], rejected_repeats=rep), END, 0)
    assert ghost["false_registrations"] == 1 and not ghost["success"]
    merged = adjudicate(HS, _report(registered=recs, rejected_repeats=[{"record": "a", "x": 5.0, "y": 0.2}]), END, 0)
    assert merged["false_merges"] == 1 and merged["genuine_repeat_rejections"] == 0 and not merged["success"]


ROVER = "maxon_limited_2nm"


@needs_sim
def test_commands_do_not_depend_on_unseen_hot_spots():
    """Same world, hot spots moved: identical commands until the thermal readings differ."""
    a, b = [], []
    for tr, hs in ((a, 11), (b, 12)):
        run_one(3100002, rover=ROVER, budget_s=100.0, hotspot_seed=hs, trace=tr)
    first = next(i for i, (p, q) in enumerate(zip(a, b)) if "CONFIRM" in (p[3], q[3]))
    assert first > 20
    assert a[:first] == b[:first]


@needs_sim
def test_no_hot_spots_means_no_registrations():
    r = run_one(3100002, n_hotspots=0, rover=ROVER)
    assert r["success"] and r["report"]["registered"] == [] and r["coverage"] > 0.9


def _fault_run(break_it, budget=300.0):
    done = {}

    def hook(env, t):
        if t > 12.0 and not done:
            break_it(env)
            done["t"], done["xy"] = t, env._tsim.sim.snapshot()[0].root_pos[:2]

    tr = []
    r = run_one(3100002, rover=ROVER, budget_s=budget, hook=hook, trace=tr)
    return r, tr, done


@needs_sim
def test_lost_lidar_ends_the_mission_stopped():
    r, tr, done = _fault_run(lambda e: setattr(e._tsim.sim.sensors, "lidar_dropout", True))
    assert r["state"] == "FAULT" and "lidar" in r["reason"] and not r["success"]
    assert tr[-1][0] - done["t"] < 1.0 and tr[-1][1:3] == (0.0, 0.0)


@needs_sim
def test_probe_that_does_not_retract_stops_the_rover():
    r, tr, _ = _fault_run(lambda e: setattr(e._tsim.sim.probe.config, "retract_fault", True))
    assert r["state"] == "FAULT" and "probe" in r["reason"]
    assert len(r["report"]["registered"]) == 1  # the confirmed sample is kept
    assert tr[-1][1:3] == (0.0, 0.0)


@needs_sim
def test_probe_mount_and_motion_interlock():
    from embr_twin.rl.env import PROBE_X_M, EnvConfig, QuailRidgeNavEnv

    e = QuailRidgeNavEnv(EnvConfig(scene_prior=None, task="mission"))
    e.reset(seed=3000001, options={"roughness": 0})
    e.request_probe("deploy")
    for _ in range(4):
        e.coast()
    s = e._tsim.sim
    g, tip = s.snapshot()[0], s.data.site_xpos[s.model.site("probe").id]
    fwd = (tip[0] - g.root_pos[0]) * math.cos(g.yaw) + (tip[1] - g.root_pos[1]) * math.sin(g.yaw)
    assert fwd == pytest.approx(PROBE_X_M, abs=0.02) and e.view().probe_state == "SAMPLING"
    def pose():
        q = s.snapshot()[0]
        return np.array([q.root_pos[0], q.root_pos[1], q.yaw])

    for src in ("auto", "manual"):
        at = pose()
        for _ in range(5):
            e.step((1.0, 0.5), source=src)
        # The speed loop may push to hold the rover on the slope, so check motion, not its output.
        assert e.supervisor.reason == "probe_out" and np.abs(pose() - at).max() < 0.01, src
    e.request_probe("stow")
    for _ in range(4):
        e.coast()
    at = pose()
    for _ in range(5):
        e.step((1.0, 0.0))
    assert e.supervisor.reason != "probe_out" and np.hypot(*(pose() - at)[:2]) > 0.1
    e.close()
