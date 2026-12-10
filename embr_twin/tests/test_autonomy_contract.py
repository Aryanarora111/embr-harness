"""Sensors-only observations, safety supervisor, hybrid control, paired comparison, any-region import."""
import json
import math

import numpy as np
import pytest

from embr_twin.rl.safety import SafetySupervisor
from embr_twin.tests.conftest import needs_sim


def test_supervisor_only_makes_commands_safer():
    s = SafetySupervisor()
    ang = np.linspace(-1.05, 1.05, 21)
    clear = np.full(21, 8.0)
    assert s.filter(0.3, 0.1, 0.0, 0.0, clear, ang) == (0.3, 0.1)
    blocked = clear.copy()
    blocked[10] = 0.4
    assert s.filter(0.3, 0.1, 0.0, 0.0, blocked, ang)[0] == 0.0
    assert s.filter(-0.2, 0.0, 0.0, 0.0, blocked, ang)[0] == -0.2  # backing away is allowed
    assert s.filter(0.3, 0.0, 0.5, 0.0, clear, ang)[0] == pytest.approx(0.12)
    assert s.filter(0.3, 0.5, 0.0, 0.8, clear, ang) == (0.0, 0.5)
    assert s.interventions == 3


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
    from embr_twin.geo.build_dem import tile_for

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
    obs2 = env._obs(sim._publish(integrate_thermal=False))
    assert obs2[0] == pytest.approx(obs[0], abs=1e-3)
    assert env._odom_error(sim.snapshot()[0]) == pytest.approx(2.0, abs=0.05)


@needs_sim
def test_gnss_pulls_estimate_back_toward_truth():
    from embr_twin.rl.estimator import PoseEstimator

    class S:  # odometry that claims no motion
        wheel_odom_x = wheel_odom_y = wheel_odom_yaw = 0.0

    est = PoseEstimator(gnss_sigma_m=0.1, rate_hz=1.0, gain=0.5, rng=np.random.default_rng(0))
    est.reset((0.0, 0.0, 0.0))
    for _ in range(20):
        x, y, _ = est.update(S(), 1.0, (5.0, 0.0))
    assert x == pytest.approx(5.0, abs=0.2) and est.fixes == 20


@needs_sim
def test_scenarios_reach_the_simulator():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(max_episode_s=2.0))
    seen_block = False
    for seed in range(12):
        _, info = env.reset(seed=seed)
        sc = env.scene
        assert env._tsim.params.floor_friction[0] == pytest.approx(sc.ground_friction)
        assert len(env._tsim.sim.thermal.sources) == len(sc.hotspots)
        seen_block |= sc.blocked_trail
    assert seen_block  # 15% per episode; 12 draws make a miss unlikely (p ~ 0.14) but seeds are fixed
