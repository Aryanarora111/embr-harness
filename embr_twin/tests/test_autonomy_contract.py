"""Sensors-only observations, safety supervisor, hybrid control, paired comparison, any-region import."""
import json
import math

import numpy as np
import pytest

from embr_twin.rl.safety import SafetyInput, SafetySupervisor
from embr_twin.tests.conftest import needs_sim


ANG = np.linspace(-1.05, 1.05, 21)


def _in(t=1.0, roll=0.0, pitch=0.0, r=None, a=ANG, stamp=None, valid=True, fwd=0.0, yaw=0.0):
    r = np.full(21, 8.0) if r is None else r
    return SafetyInput(t, roll, pitch, tuple(r), tuple(a), t if stamp is None else stamp, valid, 8.0, fwd, yaw)


def test_supervisor_only_makes_commands_safer():
    s = SafetySupervisor()
    blocked = np.full(21, 8.0)
    blocked[10] = 0.4
    assert s.filter(0.3, 0.1, _in()) == (0.3, 0.1)
    assert s.filter(0.3, 0.1, _in(r=blocked)) == (0.0, 0.1) and s.reason == "obstacle_ahead"
    assert s.filter(0.3, 0.0, _in(roll=0.5))[0] == pytest.approx(0.12)
    assert s.filter(-0.3, 0.0, _in(roll=0.5), manual=True)[0] == pytest.approx(-0.3 * 0.4 * 0.4)  # both directions
    side = np.full(21, 8.0)
    side[0] = 0.7  # 60 deg off: 0.61 m to the side, outside the body corridor
    assert s.filter(0.3, 0.0, _in(r=side))[0] == 0.3
    assert s.filter(math.nan, 0.0, _in()) == (0.0, 0.0)
    assert s.fault is None


def test_reverse_is_blind():
    s = SafetySupervisor()
    assert s.filter(-0.3, 0.0, _in())[0] == 0.0 and s.reason == "rear_unseen"
    assert s.filter(-0.3, 0.0, _in(), manual=True)[0] == pytest.approx(-0.12)  # operator watches, slower
    s.filter(0.3, 0.0, _in(fwd=0.5))
    assert s.filter(-0.3, 0.0, _in())[0] == -0.3  # over ground just driven
    s.filter(-0.3, 0.0, _in(fwd=-0.5))
    assert s.filter(-0.3, 0.0, _in())[0] == 0.0  # used up
    s.filter(0.3, 0.0, _in(fwd=0.5))
    assert s.filter(-0.3, 0.0, _in(yaw=1.0))[0] == 0.0  # turned away from it


_nan, _neg, _far = np.full(21, 8.0), np.full(21, 8.0), np.full(21, 8.0)
_nan[3], _neg[3], _far[3] = math.nan, -1.0, 99.0


@pytest.mark.parametrize("kw,why", [
    (dict(valid=False), "lidar_dropout"), (dict(r=(), a=()), "lidar_missing_rays"),
    (dict(r=np.full(5, 8.0), a=ANG[:5]), "lidar_missing_rays"), (dict(r=_nan), "lidar_invalid_values"),
    (dict(r=_neg), "lidar_invalid_values"), (dict(r=_far), "lidar_invalid_values"),
    (dict(a=ANG[::-1]), "lidar_ray_order"), (dict(stamp=0.7), "lidar_stale"), (dict(stamp=1.2), "lidar_time_order"),
    (dict(roll=math.nan), "imu_invalid"), (dict(pitch=0.8), "tilt"), (dict(roll=-0.8), "tilt")])
def test_faults_latch_in_both_directions(kw, why):
    s = SafetySupervisor()
    for v in (0.3, -0.3):
        assert s.filter(v, 0.2, _in(**kw)) == (0.0, 0.0)
    assert s.fault == why
    assert s.filter(0.3, 0.2, _in(t=2.0)) == (0.0, 0.0)  # good data again, still latched
    assert not s.rearm(_in(**kw))
    assert s.rearm(_in(t=2.0)) and s.filter(0.3, 0.0, _in(t=2.1))[0] == 0.3


def test_scan_older_than_the_last_one_is_a_fault():
    s = SafetySupervisor()
    s.filter(0.3, 0.0, _in(t=1.0))
    s.filter(0.3, 0.0, _in(t=1.02, stamp=0.98))
    assert s.fault == "lidar_time_order"


def test_hybrid_switches_to_classical_near_obstacles():
    from embr_twin.rl.hybrid import HybridPolicy

    class Learned:
        def predict(self, obs, deterministic=True):
            return np.array([1.0, 1.0], dtype=np.float32), None

    h = HybridPolicy(Learned())
    obs = np.ones(77, dtype=np.float32)
    obs[0], obs[1], obs[2] = 0.8, 0.0, 0.8
    assert np.allclose(h.predict(obs)[0], [1.0, 1.0])
    obs[56 + 10] = 0.05
    assert not np.allclose(h.predict(obs)[0], [1.0, 1.0]) and h.classical_steps == 1


def test_tile_naming():
    from embr_twin.geo.import_terrain import copernicus_tile as tile_for

    assert tile_for(-119.37, 49.94) == "Copernicus_DSM_COG_10_N49_00_W120_00_DEM"
    assert tile_for(10.5, -0.5) == "Copernicus_DSM_COG_10_S01_00_E010_00_DEM"


def test_paired_compare(tmp_path):
    from embr_twin.montecarlo import compare, summarise

    rows_a = [{"seed": i, "outcome": "success" if i % 2 else "timeout"} for i in range(20)]
    rows_b = [{"seed": i, "outcome": "success"} for i in range(20)]
    for name, rows in (("a", rows_a), ("b", rows_b)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "episodes.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    res = compare(tmp_path / "a", tmp_path / "b")
    assert (res["only_a_succeeded"], res["only_b_succeeded"]) == (0, 10)
    assert res["mcnemar_exact_p"] < 0.01
    assert summarise(rows_a)["success"] == 10


def test_event_probabilities():
    from embr_twin.montecarlo import summarise

    rows = [{"seed": i, "outcome": "success" if i < 6 else ("tipped" if i == 6 else "timeout"),
             "sim_time_s": 10.0 + i, "path_length_m": 5.0 + i, "contact_steps": 3 if i in (1, 7) else 0,
             "stuck": i >= 7, "max_tilt_rad": 0.5 if i == 2 else 0.1} for i in range(10)]
    ev = summarise(rows)["event_probability"]
    assert ev["collision"]["count"] == 2 and ev["stuck"]["count"] == 3
    assert ev["unsafe_tilt"]["count"] == 2 and ev["tipped"]["count"] == 1   # i=2 (tilt) and i=6 (tipped)
    lo, hi = ev["collision"]["ci95_wilson"]
    assert lo < 0.2 < hi
    assert summarise(rows)["travel_time_s_success"]["n"] == 6


@needs_sim
def test_observation_uses_odometry_not_truth():
    """Shift the true body without the wheels turning: the goal vector in the observation must
    not change, because the rover cannot know it moved."""
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(scene_prior=None, max_episode_s=5.0, gnss=False))
    obs, _ = env.reset(seed=1, options={"goal": (10.0, 0.0), "yaw": 0.0})
    sim = env._tsim.sim
    adr = sim._root_qposadr
    sim.data.qpos[adr] += 2.0  # move the truth 2 m east behind the rover's back
    import mujoco

    mujoco.mj_forward(sim.model, sim.data)
    obs2 = env.coast()
    assert obs2[0] == pytest.approx(obs[0], abs=2e-3)
    assert env._odom_error(sim.snapshot()[0]) == pytest.approx(2.0, abs=0.1)


class _Odo:  # odometry that claims no motion
    wheel_odom_x = wheel_odom_y = wheel_odom_yaw = 0.0
    imu_quat_wxyz, imu_angvel_body = (1.0, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0)

    def __init__(self, t):
        self.sim_time = t


def test_gnss_pulls_estimate_back_toward_truth():
    from embr_twin.rl.estimator import PoseEstimator
    from embr_twin.sensors.gnss import GnssReceiver

    est, rx = PoseEstimator(), GnssReceiver(0.1, rng=np.random.default_rng(0))
    for k in range(1, 2001):
        est.predict(_Odo(k * 0.02))
        est.correct(rx.sample(k * 0.02, (5.0, 0.0)))
    assert est.x == pytest.approx(5.0, abs=0.2) and est.fixes >= 30


def test_one_wild_fix_is_rejected_and_an_outage_grows_uncertainty():
    from embr_twin.rl.estimator import PoseEstimator
    from embr_twin.sensors.gnss import GnssFix, GnssReceiver

    est = PoseEstimator()
    est.correct(GnssFix(1.0, 40.0, 0.0, 1.0))
    assert est.x == 0.0 and est.rejected == 1
    rx = GnssReceiver(1.0)
    rx.outage = True
    assert all(rx.sample(0.02 * k, (0.0, 0.0)) is None for k in range(200))
    s0, o = est.sigma_m, _Odo(1.0)
    o.wheel_odom_x = 10.0
    est.predict(o)
    assert est.x == pytest.approx(10.0) and est.sigma_m > s0 + 0.2


@needs_sim
def test_reported_position_error_is_for_the_same_instant():
    """The old code compared the previous estimate with the current truth."""
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(scene_prior=None, gnss=False))
    env.reset(seed=1, options={"goal": (15.0, 0.0), "yaw": 0.0})
    for _ in range(15):
        info = env.step([1.0, 0.0])[4]
    gt = env._tsim.sim.snapshot()[0]
    assert info["odometry_error_m"] == pytest.approx(
        math.hypot(env.estimator.x - gt.root_pos[0], env.estimator.y - gt.root_pos[1]), abs=1e-12)


@needs_sim
def test_view_has_no_way_back_to_the_truth():
    """A01: the same public inputs give the same commands, whatever the hidden world is."""
    import dataclasses

    from embr_twin.autonomy.planner import LocalPlanner
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig())
    env.reset(seed=3)
    v = env.view()
    allowed = (int, float, str, bool, type(None), np.ndarray, tuple)
    for f in dataclasses.fields(v):
        x = getattr(v, f.name)
        assert isinstance(x, allowed) or f.name in ("gnss_fix", "prior_map"), f.name
    assert v.prior_map is env.belief and v.prior_map is not env.scene.truth
    a, b = LocalPlanner(), LocalPlanner()
    first = a.act(v)
    env.scene.truth.heights_local += 5.0
    env.scene.hotspots.clear()
    assert b.act(v) == first


@needs_sim
def test_scenarios_reach_the_simulator():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(max_episode_s=2.0, scene_prior="quail_ridge_v0"))
    seen_block = False
    for seed in range(12):
        _, info = env.reset(seed=seed)
        sc = env.scene
        assert env._tsim.params.floor_friction[0] == pytest.approx(sc.ground_friction)
        assert len(env._tsim.sim.thermal.sources) == len(sc.hotspots)
        seen_block |= sc.blocked_trail
    assert seen_block  # 15% per episode; 12 draws make a miss unlikely (p ~ 0.14) but seeds are fixed


def test_the_planner_goes_round_a_sharp_edge_in_the_ground():
    """A low ridge across the direct way, open at one end: too low to be steep, high enough to hold the base plate."""
    from types import SimpleNamespace

    from embr_twin.autonomy.planner import CLEARANCE_M, LocalPlanner, PlannerSettings, _crest
    from embr_twin.geo.dem import Patch

    n = 161
    y, x = np.meshgrid(20.0 - 0.25 * np.arange(n), -20.0 + 0.25 * np.arange(n), indexing="ij")
    patch = Patch(0.12 * np.clip(1.0 - np.abs(x) / 0.4, 0.0, 1.0) * (y < 2.0), 0.25, 20.0, 0.0, 0.0, 0.0)
    c = np.linspace(-20.0, 20.0, 101)
    assert _crest(patch, c)[50, 50] > CLEARANCE_M and _crest(patch, c)[50, 20] < 1e-6
    view = SimpleNamespace(prior_map=patch, lidar_valid=False)
    ways = {}
    for cost in (0.0, 8.0):
        p = LocalPlanner(settings=PlannerSettings(crest_cost=cost))
        ways[cost] = p._route((-4.0, 0.0), (4.0, 0.0), p.cost_map(view))
    over = {k: next(q[1] for q in w if q[0] >= -0.2) for k, w in ways.items()}
    assert over[0.0] < 1.0 and over[8.0] > 2.0
