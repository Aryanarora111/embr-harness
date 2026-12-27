"""Gate G_sensors: every sensor against geometry, and an autonomy that gets nothing else."""
import dataclasses

import numpy as np
import pytest

pytest.importorskip("embr_local_sim")

from embr_twin.autonomy.view import MissionView  # noqa: E402
from embr_twin.checks.metrics import g_sensors as g  # noqa: E402
from embr_twin.checks.sensor_only import Recorder, oracle_reads  # noqa: E402
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv  # noqa: E402
from embr_twin.rl.evaluate import load_policy  # noqa: E402


def test_lidar_ranges_are_the_distances_of_geometry():
    r = g.lidar_error()
    assert r["max_m"] <= 0.01 and r["rays_on_a_trunk"] >= 8, r


def test_heat_does_not_shine_through_a_trunk():
    t = g.thermal_occlusion()
    assert t["open"] > 20.0 and t["behind_a_trunk"] < 1.0, t


def test_accelerometer_reads_gravity_in_the_body_frame():
    assert g.imu_at_rest() <= 0.05


def test_dead_reckoning_admits_its_drift():
    d = g.dead_reckoning()
    assert d["driven_m"] > 5 and d["error_end_m"] > 0.05  # there is a drift to report
    assert d["sigma_never_shrinks"] and d["error_within_3_sigma"] and d["sigma_end_m"] > 2 * d["sigma_start_m"], d


def test_a_silent_lidar_is_flagged_and_never_looks_like_free_space():
    d = g.dropout()
    assert d["valid_before"] and d["rays_before"] == 21
    assert not d["valid_after"] and d["rays_after"] == 0 and d["fault"] == "lidar_dropout", d


@pytest.fixture(scope="module")
def drive():
    """20 s of the planner in a sampled world: the environment, and what the planner saw and asked for."""
    env = QuailRidgeNavEnv(EnvConfig())
    env.reset(seed=9_901_002)
    p = Recorder(load_policy("planner"))
    p.reset()
    while env.t < 20 and not env.over:
        env.step(p.act(env.view()))
    yield env, p
    env.close()


def test_the_view_holds_estimates_not_the_true_pose(drive):
    env, p = drive
    v, g_ = env.view(), env._tsim.sim.snapshot()[0]
    assert {f.name for f in dataclasses.fields(MissionView)}.isdisjoint({"truth", "scene", "sim", "env"})
    assert (v.x, v.y) == env.estimator.pose[:2] and (v.x, v.y) != tuple(g_.root_pos[:2])
    assert v.prior_map is env.belief and not np.array_equal(v.prior_map.heights_local, env.scene.truth.heights_local)
    with pytest.raises(dataclasses.FrozenInstanceError):
        v.x = 0.0


def test_the_planner_decides_from_the_views_alone_and_a_cheat_is_caught(drive):
    env, p = drive
    assert oracle_reads(p.tape(), lambda: load_policy("planner")) == 0

    class Cheat:
        """Looks at the simulator while there is one."""

        def __init__(self, env=None):
            self.env = env

        def reset(self):
            pass

        def act(self, view):
            return (1.0, 0.0) if self.env is None else (float(self.env._tsim.sim.snapshot()[0].root_pos[0]), 0.0)

    c = Recorder(Cheat(env))
    for _ in range(3):
        c.act(env.view())
    assert oracle_reads(c.tape(), Cheat) == 3
