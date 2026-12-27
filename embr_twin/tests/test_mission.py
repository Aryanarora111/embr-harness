"""Search mission: coverage, target bookkeeping, blind execution, faults, independent judging."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from embr_twin.eval.mission import LEANING_S, adjudicate, run_one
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


def test_second_pass_covers_what_was_seen_from_a_doubtful_position():
    c = Coverage((-3.0, -3.0, 3.0, 3.0))
    g = np.arange(-3, 3.1, 0.3)
    c.observe(np.array([(x, y) for x in g for y in g if x < 0]), sigma=0.1)
    c.observe(np.array([(x, y) for x in g for y in g if x >= 0]), sigma=0.6)
    assert c.fraction > 0.98 and c.next_viewpoint(-3.0, 0.0, 0.0, 2.59, lambda p: True) is None
    c.second_pass()
    assert c.next_viewpoint(-3.0, 0.0, 0.0, 2.59, lambda p: True)[0] > -1.0  # only the doubtful half is left
    c.observe(np.array([(x, y) for x in g for y in g]), sigma=0.6)
    assert c.next_viewpoint(-3.0, 0.0, 0.0, 2.59, lambda p: True) is None  # and it ends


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
    assert again.match(1.5, 2.0) is not None and again.match(4.0, 2.0) is None
    with pytest.raises(ValueError):
        Registry("other", f)


def test_a_small_sigma_does_not_make_a_second_spot():
    """Half the declared spacing separates "same" from "new", however sure the filter says it is."""
    r = Registry("m1", min_spacing_m=3.5)
    r.commit(1, x=0.0, y=0.0, sigma_m=0.05, probe_c=90.0, t=5.0, evidence={})
    assert r.match(1.5, 0.0) is not None and r.match(2.0, 0.0) is None


def test_merged_records_stay_merged(tmp_path):
    f = tmp_path / "reg.json"
    r = Registry("m1", f)
    kw = dict(y=0.0, sigma_m=0.2, probe_c=90.0, evidence={})
    r.commit(1, x=0.0, t=5.0, **kw)
    r.commit(2, x=5.0, t=6.0, **kw)
    r.commit(3, x=1.2, t=7.0, **kw)
    keep, extra = r.closest_pair()
    assert (keep.key, extra.key) == ("m1:1", "m1:3")
    r.merge(keep, extra)
    assert r.closest_pair() is None and set(r.records) == {"m1:1", "m1:2"}
    again = Registry("m1", f)
    rec, new = again.commit(3, x=1.2, t=9.0, **kw)  # the same inspection replayed after a restart
    assert rec.key == "m1:1" and not new and len(again.records) == 2


def _view(t=0.0, **kw):
    from embr_twin.autonomy.view import MissionView

    d = dict(t=t, x=0.0, y=0.0, yaw=0.0, pose_sigma_m=0.1, roll=0.0, pitch=0.0, speed=0.0, yaw_rate=0.0, odom_total_m=0.0,
             odom_x=0.0, odom_y=0.0, gnss_fix=None, lidar_ranges=np.full(21, 8.0), lidar_angles=np.linspace(-2, 2, 21),
             lidar_valid=True, lidar_max_range=8.0, thermal_c=np.full(9, 20.0), thermal_angles=np.linspace(-0.78, 0.78, 9),
             thermal_range_m=np.full(9, 2.59), ambient_c=20.0, probe_state="STOWED", probe_c=20.0, probe_valid=False,
             probe_x=-0.074, prior_map=None, goal=(0.0, 0.0), safety_reason=None, safety_fault=None, max_vx=0.35, max_wz=0.8)
    return MissionView(**{**d, **kw})


def _mission(**kw):
    from embr_twin.mission.executive import MissionOrder, SearchMission

    m = SearchMission(MissionOrder("m1", (-7.0, -6.0, 7.0, 6.0), **kw))
    m.t0, m.home, m.state = 0.0, (0.0, 0.0), "HOME_CHECK"
    m.loc.start(_view())
    return m


def test_double_entry_is_found_when_positions_improve():
    """Two records of one spot, 2.4 m apart because the rover slid in between. Seeing the spot from a
    known place pulls them together, and only one is reported."""
    m, v = _mission(), _view()
    kw = dict(sigma_m=0.3, probe_c=90.0, evidence={})
    for track, x, t in ((1, 3.0, 10.0), (2, 5.4, 60.0)):
        m.loc.place(track, (x, 0.0), 0.9)
        m.registry.commit(track, x=x, y=0.0, t=t, **kw)
    m._reconcile(v)
    assert len(m.registry.records) == 2  # nothing learned yet: no guessing
    m.loc.observe(2, (3.3, 0.0), 0.2)
    m._refresh()
    m._reconcile(v)
    rep = m.report()
    assert [r["key"] for r in rep["registered"]] == ["m1:1"]
    assert rep["registered"][0]["x"] == pytest.approx(3.2, abs=0.2)
    assert rep["rejected_repeats"][0]["record"] == "m1:1" and rep["rejected_repeats"][0]["merged"] == "m1:2"


def _spot(m, v, x, y, track=None, peak=200.0):
    """A finished look at a spot `x`, `y` from the rover; for an existing candidate if `track` is given."""
    k = next((q for q in m.cands if q.track == track), None)
    if k is None:
        k = Candidate(m._next_track, v.t, last_hot_t=v.t)
        m._next_track += 1
        m.cands.append(k)
    k.samples, k.settled = [], False
    _look(k, v.t, x, y, peak=peak)
    k.last_hot_t = v.t - 2.0
    return k


def test_a_look_at_another_spot_does_not_move_the_target():
    m, v = _mission(), _view(10.0)
    k = m.active = _spot(m, v, 4.0, 0.0)
    m._sort_candidates(v)
    _spot(m, v, 0.5, 0.0, track=k.track)  # readings of a neighbour were booked on the target
    m._sort_candidates(v)
    assert m.active is k and k.map_xy[0] == pytest.approx(4.0, abs=0.1)
    assert sorted(round(q.map_xy[0], 1) for q in m.cands) == [0.5, 4.0]


def test_heat_far_from_the_target_is_another_spot():
    """The probe met a spot on the way. It is listed where it is, and the target stays open."""
    m, v = _mission(), _view(10.0)
    m.active = k = _spot(m, v, 4.0, 0.0)
    m._sort_candidates(v)
    m.state, m._reading, m._probe_odom, m._entered = "REGISTER", 120.0, (0.0, 0.0), 0.0
    m._register(_view(10.0, pose_sigma_m=1.0))  # still averaging
    assert m.state == "REGISTER"
    m._sense(_view(10.2, thermal_c=np.full(9, 60.0)))  # warm readings go on while it stands there
    m._entered = -100.0
    m._register(v)
    assert [round(q.x, 1) for q in m.registry.records.values()] == [0.0]
    assert k in m.cands and k.map_xy[0] == pytest.approx(4.0, abs=0.1) and m._is_new(k)


def test_two_candidates_for_one_spot_become_one():
    m, v = _mission(), _view(10.0)
    a, b = _spot(m, v, 3.0, 0.0), _spot(m, v, 3.8, 0.0)
    m._sort_candidates(v)
    assert m.cands == [a] and m.loc.tracks == [a.track]


def _stand(m, x, sigma, seconds, seed=0):
    """Hold the rover at true x = `x` while it averages position fixes of accuracy `sigma`."""
    from embr_twin.sensors.gnss import GnssFix

    rng, m.loc.P[0, 0], m.loc.P[1, 1] = np.random.default_rng(seed), 1.0, 1.0
    before = np.random.default_rng(99)
    for i in range(-200, 0):  # the mission has shown that this receiver's errors are new every time
        m.loc.quality.learn(GnssFix(float(i), *before.normal(0, sigma, 2), sigma), (0.0, 0.0))
    for i in range(1, int(5 * seconds)):
        t = 0.2 * i
        fix = GnssFix(float(int(t)), x + rng.normal(0, sigma), rng.normal(0, sigma), sigma) if t >= 1 else None
        out = m.act(_view(t, gnss_fix=fix))
        if m.state != "HOME_CHECK" or out != (0.0, 0.0):
            return t, out
    return None, out


def test_home_is_only_claimed_when_averaging_has_shown_it():
    t_good, _ = _stand(m := _mission(), 0.1, 0.3, 100)
    assert m.state == "COMPLETE" and t_good < 10.0
    t_poor, _ = _stand(m := _mission(), 0.1, 2.0, 240)
    assert m.state == "COMPLETE" and t_poor > 2 * t_good  # a worse receiver needs a longer stand


def test_a_confident_filter_does_not_shorten_the_stand():
    """Dead reckoning may say 0.05 m; home still needs fixes of its own (a 1.5 m receiver)."""
    from embr_twin.sensors.gnss import GnssFix

    m, t = _mission(), 0.0
    m.loc.P[0, 0] = m.loc.P[1, 1] = 0.05 ** 2
    while m.state == "HOME_CHECK":
        t += 0.2
        m.act(_view(t, gnss_fix=GnssFix(float(int(t)), 0.0, 0.0, 1.5) if t >= 1 else None))
    assert m.state == "COMPLETE" and t > 15.0


def test_a_receiver_that_stays_wrong_does_not_prove_home_by_averaging():
    """A receiver not yet known to be good: a hundred equal fixes are one piece of evidence, not a hundred."""
    from embr_twin.sensors.gnss import GnssFix

    m, t = _mission(), 0.0
    m.loc.P[0, 0] = m.loc.P[1, 1] = 1.0
    while m.state == "HOME_CHECK" and t < 60.0:
        t += 0.2
        m.act(_view(t, gnss_fix=GnssFix(float(int(t)), 0.0, 0.0, 2.0) if t >= 1 else None))
    assert m.state != "COMPLETE"


def test_fixes_that_contradict_a_sure_filter_veto_home():
    from embr_twin.sensors.gnss import GnssFix

    m, t = _mission(), 0.0
    while m.state == "HOME_CHECK" and t < 60.0:
        t += 0.2
        m.loc.s[:2], m.loc.P[0, 0], m.loc.P[1, 1] = 0.0, 0.05 ** 2, 0.05 ** 2
        m.act(_view(t, gnss_fix=GnssFix(float(int(t)), 9.0, 0.0, 1.0) if t >= 1 else None))
    assert m.state != "COMPLETE"


def test_a_miss_along_the_heading_is_closed_without_turning():
    m = _mission()
    t, out = _stand(m, -1.2, 0.5, 100)
    assert out[0] > 0 and out[1] == 0.0 and m.state == "HOME_CHECK"


def test_one_slow_leg_does_not_send_the_rover_home():
    m, v = _mission(), _view(10.0, x=10.0)
    quick = m._return_time(v)
    m._legs.append((0.0, 140.0))
    assert quick < m._return_time(v) < 3.0 * quick


@pytest.mark.parametrize("ground, found", [(0.0, True), (1.0, False)])
def test_spinning_wheels_are_noticed_with_a_coarse_receiver(ground, found):
    from embr_twin.autonomy.planner import LocalPlanner
    from embr_twin.sensors.gnss import GnssFix

    p, rng, kinds = LocalPlanner(), np.random.default_rng(3), set()
    for i in range(1, 501):  # 100 s at 0.26 m/s on the wheels
        t = 0.2 * i
        if i % 5 == 0:
            fix = GnssFix(t, ground * 0.26 * t + rng.normal(0, 1.2), rng.normal(0, 1.2), 1.2)
        kinds.add(p._stuck(_view(t, odom_total_m=0.26 * t, gnss_fix=fix if i >= 5 else None), 0.8, 0.0))
    assert ("slip" in kinds) == found


def test_a_listed_spot_is_looked_at_again_before_going_home():
    m, v = _mission(), _view()
    m.registry.commit(1, x=5.0, y=0.0, sigma_m=0.2, probe_c=90.0, t=1.0, evidence={})
    assert m._recheck(v) == (5.0, 0.0)
    m.rejected.append({"record": "m1:1"})
    assert m._recheck(v) is None
    assert _mission()._recheck(v) is None  # an empty list has nothing to check


def test_turning_goes_the_long_way_when_one_side_is_stuck():
    from embr_twin.autonomy.planner import LocalPlanner

    p, yaw, seen = LocalPlanner(), 0.0, []
    for i in range(400):
        err = math.remainder(1.0 - yaw, 2 * math.pi)
        if abs(err) < 0.15:
            break
        _, wz = p.turn(_view(0.2 * i, yaw=yaw), err)
        seen.append(math.copysign(1, wz))
        yaw += 0.2 * (0.002 if wz > 0 else -0.2)  # this slope lets the rover turn only one way
    assert abs(err) < 0.15 and sum(a != b for a, b in zip(seen, seen[1:])) == 1


def test_caught_at_one_obstacle_turns_to_an_open_lane():
    """Position noise larger than the gap: after three tries at one spot, trust the live scan and drive round."""
    from embr_twin.autonomy.planner import DETOUR_AFTER, LocalPlanner
    from embr_twin.geo.dem import Patch

    ang, p, yaw, odo = np.linspace(-1.05, 1.05, 21), LocalPlanner(), 0.0, 0.0
    flat = Patch(np.zeros((61, 61)), 0.5, 15.0, 0.0, 0.0, 0.0)

    def view(t):
        rel = np.abs(np.remainder(ang + yaw + np.pi, 2 * np.pi) - np.pi)
        return _view(t, prior_map=flat, yaw=yaw, odom_total_m=odo, lidar_angles=ang, lidar_ranges=np.where(rel < 0.5, 0.9, 8.0))

    p.act(view(0.0), (6.0, 0.0))  # lets the planner read the map
    for k in range(DETOUR_AFTER):
        p._start_recovery(view(1.0 + k), "blocked")
        assert ("detour" in p._recover) == (k == DETOUR_AFTER - 1)
    forward, t = 0.0, 5.0
    while p._recover and t < 60.0:
        cmd = p._recovery_step(view(t))
        if cmd is None:
            break
        if cmd[0] > 0:
            assert abs(yaw) > 0.5  # it left along another heading than the blocked one
            forward += 0.05
        odo += 0.05 * abs(cmd[0])
        yaw += 0.09 * np.sign(cmd[1])
        t += 0.2
    assert forward >= 1.4 and p._recover is None


def _report(**kw):
    return {"registered": [], "rejected_repeats": [], "coverage": 1.0, "state": "COMPLETE", "reason": "", **kw}


HS = [{"x": 0.0, "y": 0.0, "buried": False}, {"x": 5.0, "y": 0.0, "buried": True}, {"x": 0.0, "y": 5.0, "buried": False}]
END = {"x": 0.1, "y": 0.0, "speed": 0.0, "home_x": 0.0, "home_y": 0.0}


def _rec(key, x, y, t=1.0):
    return {"key": key, "x": x, "y": y, "t": t}


def test_judge_does_not_trust_the_report():
    recs = [_rec("a", 0.2, 0.0), _rec("b", 5.1, 0.3), _rec("c", 0.0, 4.6)]
    rep = [{"record": "a", "x": 0.3, "y": 0.1}]
    assert adjudicate(HS, _report(registered=recs, rejected_repeats=rep), END, 0, longest_contact_s=0.0)["success"]
    away = adjudicate(HS, _report(registered=recs, rejected_repeats=rep), {**END, "x": 3.0}, 0, longest_contact_s=0.0)
    assert not away["home_reached"] and not away["success"]
    twice = adjudicate(HS, _report(registered=recs + [_rec("d", 0.1, 0.1, 2.0)], rejected_repeats=rep), END, 0, longest_contact_s=0.0)
    assert twice["double_registrations"] == 1 and not twice["success"]
    ghost = adjudicate(HS, _report(registered=recs + [_rec("d", 9.0, 9.0)], rejected_repeats=rep), END, 0, longest_contact_s=0.0)
    assert ghost["false_registrations"] == 1 and not ghost["success"]
    merged = adjudicate(HS, _report(registered=recs, rejected_repeats=[{"record": "a", "x": 5.0, "y": 0.2}]), END, 0, longest_contact_s=0.0)
    assert merged["false_merges"] == 1 and merged["genuine_repeat_rejections"] == 0 and not merged["success"]


def test_a_mission_that_leaned_is_not_a_clean_success():
    recs = [_rec("a", 0.2, 0.0), _rec("b", 5.1, 0.3), _rec("c", 0.0, 4.6)]
    rep = _report(registered=recs, rejected_repeats=[{"record": "a", "x": 0.3, "y": 0.1}])
    brushed = adjudicate(HS, rep, END, 50, longest_contact_s=LEANING_S)
    leaned = adjudicate(HS, rep, END, 150, longest_contact_s=LEANING_S + 0.2)
    assert LEANING_S == 10.0
    assert brushed["success"] and brushed["goals_met"] and not brushed["leaned"]
    assert leaned["state"] == "COMPLETE" and leaned["goals_met"] and leaned["leaned"] and not leaned["success"]
    with pytest.raises(TypeError):
        adjudicate(HS, rep, END, 150)  # nobody may judge without saying how long it leaned
    nothing = _report(registered=[], rejected_repeats=[])
    assert adjudicate([], nothing, END, 0, 0, longest_contact_s=0.0)["success"]
    assert not adjudicate([], nothing, END, 0, 0, longest_contact_s=30.0)["success"]


ROVER = "maxon_limited_2nm"


@needs_sim
def test_commands_do_not_depend_on_unseen_hot_spots():
    """Same world, hot spots moved: identical commands until the thermal readings differ."""
    class Enough(Exception):
        pass

    def stop(env, t):
        if t > 100.0:
            raise Enough

    a, b = [], []
    for tr, hs in ((a, 11), (b, 12)):  # full budget: a short one sends the rover home before it finds anything
        with pytest.raises(Enough):
            run_one(3100002, rover=ROVER, hotspot_seed=hs, hook=stop, trace=tr)
    first = next(i for i, (p, q) in enumerate(zip(a, b)) if "CONFIRM" in (p[3], q[3]))
    assert first > 20
    assert a[:first] == b[:first]


@needs_sim
def test_no_hot_spots_means_no_registrations():
    # This light rover's own world. In the steeper corridor its wheels turn at home without moving it (ROADMAP.md A3b).
    r = run_one(3100002, n_hotspots=0, rover=ROVER, prior="quail_ridge_dtm_v1")
    assert r["success"] and r["report"]["registered"] == [] and r["coverage"] > 0.9


def _fault_run(break_it, seed=3100002):
    done = {}

    def hook(env, t):
        if t > 12.0 and not done:
            break_it(env)
            done["t"], done["xy"] = t, env._tsim.sim.snapshot()[0].root_pos[:2]

    tr = []
    r = run_one(seed, rover=ROVER, hook=hook, trace=tr)
    return r, tr, done


@needs_sim
def test_lost_lidar_ends_the_mission_stopped():
    r, tr, done = _fault_run(lambda e: setattr(e._tsim.sim.sensors, "lidar_dropout", True))
    assert r["state"] == "FAULT" and "lidar" in r["reason"] and not r["success"]
    assert tr[-1][0] - done["t"] < 1.0 and tr[-1][1:3] == (0.0, 0.0)


@needs_sim
def test_probe_that_does_not_retract_stops_the_rover():
    r, tr, _ = _fault_run(lambda e: setattr(e._tsim.sim.probe.config, "retract_fault", True), seed=3100006)  # its first contact is a hot spot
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


def test_a_rover_that_cannot_leave_says_so():
    """Five minutes of trying to drive in one place end in a declared fault; five minutes of standing still do not."""
    from embr_twin.mission.executive import TRAPPED_S

    def after(cmd, speed=0.0):
        m = _mission()
        for i in range(int(TRAPPED_S / 0.2) + 200):
            m._cmd = cmd
            if m._trapped(_view(0.2 * i, x=speed * 0.2 * i + 0.3 * math.sin(i))):
                return 0.2 * i
        return None

    assert after((0.0, 0.7)) == pytest.approx(TRAPPED_S, abs=1.0)
    assert after((0.0, 0.0)) is None and after((1.0, 0.0), speed=0.02) is None


def test_a_turn_that_stalls_while_lining_up_starts_a_way_out():
    from embr_twin.autonomy.planner import LocalPlanner

    p, seen = LocalPlanner(), []
    for i in range(80):
        vx, _ = p.face(_view(0.2 * i), 1.0)
        seen.append(vx)
    assert p.recoveries >= 1 and any(q != 0.0 for q in seen)
