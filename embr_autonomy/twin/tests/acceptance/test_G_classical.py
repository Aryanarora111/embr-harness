"""Gate G_classical: the local planner reaches its goals on real ground with obstacles, from sensors only.

The success rate over 100 worlds is measured by checks/metrics/g_classical.py. Here: what that number rests on.
"""
import functools
import math

import numpy as np
import pytest

pytest.importorskip("embr_local_sim")

from embr_twin import defaults, montecarlo  # noqa: E402
from embr_twin.checks import fixtures  # noqa: E402
from embr_twin.checks.metrics import g_classical as g  # noqa: E402
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv  # noqa: E402
from embr_twin.rl.evaluate import load_policy  # noqa: E402
from embr_twin.scene.priors import SceneSample, ScenePrior, Tree  # noqa: E402

DEVELOPMENT = 3_000_100  # not the worlds of the gate


@pytest.fixture(scope="module")
def drives():
    return montecarlo.run(g.POLICY, 8, defaults.PRIOR, defaults.ROVER, 4, DEVELOPMENT)


def test_most_drives_reach_the_goal_and_success_means_being_there(drives):
    good = [r for r in drives if r["outcome"] == "success"]
    assert len(good) >= 5, [r["outcome"] for r in drives]  # below this, 80% is not credible (p < 0.01)
    assert all(r["final_distance_m"] < 1.0 and r["path_length_m"] > r["goal_distance_m"] - 1.5 for r in good)
    assert any(r["n_trees"] > 10 for r in drives) and g.not_finite(drives) == 0


def test_the_same_world_and_controller_give_the_same_drive(drives):
    again = montecarlo.run(g.POLICY, 1, defaults.PRIOR, defaults.ROVER, 1, DEVELOPMENT)[0]
    assert again == drives[0]


def test_the_planner_decides_from_sensor_views_alone():
    t = g.taped_episode(DEVELOPMENT + 1)
    assert t["decisions"] > 20 and t["oracle_reads"] == 0, t


class Wall(ScenePrior):
    """A row of trunks across the way with room to go around: straight ahead is blocked."""

    def sample(self, belief, rng, **kw):
        trees = [Tree(6.0, float(y), 0.0, 0.3, 10.0) for y in np.arange(-2.5, 2.6, 0.5)]
        return SceneSample(belief=belief, truth=belief, trees=trees)


def _around(policy) -> tuple[str, int]:
    env = QuailRidgeNavEnv(EnvConfig(scene_prior=None), dem=fixtures.dem_of(lambda x, y: 0.0 * x))
    env.reset(seed=0, options={"centre": (0.0, 0.0), "goal": (12.0, 0.0), "yaw": 0.0, "prior": Wall({"name": "wall"})})
    policy.reset() if hasattr(policy, "reset") else None
    act = functools.partial(policy.act) if hasattr(policy, "act") else None
    over, obs = False, env._obs()
    while not over:
        obs, _, term, trunc, info = env.step(act(env.view()) if act else policy.predict(obs, deterministic=True)[0])
        over = term or trunc
    env.close()
    return info["outcome"], info["contact_steps"]


def test_it_drives_around_a_wall_that_blocks_the_straight_way():
    outcome, touching = _around(load_policy("planner"))
    assert outcome == "success" and touching == 0


def test_a_number_that_is_not_finite_is_counted():
    ok = {"outcome": "success", "return": 1.0}
    assert g.not_finite([ok, {**ok, "return": math.nan}, {**ok, "outcome": "nonfinite"}]) == 2
