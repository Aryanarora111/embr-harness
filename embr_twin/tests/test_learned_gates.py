"""The gates for learned drivers can be passed and can be failed. Stand-in networks, not trained ones, prove both."""
import json

import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim
pytest.importorskip("stable_baselines3")


def _network(folder, algo: str, seed: int, steer: float, forward: float, **env):
    """A network of one layer: forward at a fixed rate, turn towards the goal. Written as a released policy."""
    import gymnasium as gym
    from stable_baselines3 import PPO, SAC

    from embr_twin.rl.observation import ObservationBuilder

    size = ObservationBuilder("v1").size
    e = gym.Env()
    e.observation_space = gym.spaces.Box(-np.inf, np.inf, (size,), np.float32)
    e.action_space = gym.spaces.Box(-1.0, 1.0, (2,), np.float32)
    model = {"ppo": PPO, "sac": SAC}[algo]("MlpPolicy", e, policy_kwargs={"net_arch": []}, device="cpu", **({"buffer_size": 10} if algo == "sac" else {}))
    layer = model.policy.action_net if algo == "ppo" else model.policy.actor.mu
    layer.weight.data.zero_()
    layer.bias.data.zero_()
    layer.weight.data[1, 1], layer.bias.data[0] = steer, forward  # observation 1 is how far the goal lies to the left
    folder.mkdir(parents=True)
    model.save(folder / "model.zip")
    (folder / "config.json").write_text(json.dumps({"algo": algo, "seed": seed, "env": {"obs": "v1", "task": "goal", **env}}))


@pytest.fixture
def released(tmp_path, monkeypatch):
    from embr_twin.rl import learned

    monkeypatch.setattr(learned, "RELEASED", tmp_path)
    return tmp_path


def test_without_a_policy_the_numbers_are_unknown_not_zero(released):
    from embr_twin.checks.metrics import g_ppo_flat, g_rl_curriculum, g_sac

    assert g_ppo_flat.measure()["min_seed_success"] is None and g_ppo_flat.measure()["training_seeds"] == 0
    assert g_sac.measure()["same_env_version_as_ppo"] is None and g_rl_curriculum.measure()["min_level_success"] is None


def test_the_flat_exam_tells_a_driver_from_a_network_that_does_nothing(released, monkeypatch):
    from embr_twin.checks.metrics import g_ppo_flat

    _network(released / "ppo_flat_seed0", "ppo", 0, 12.0, 0.6)
    good = g_ppo_flat.measure(2)
    assert good["min_seed_success"] == 1.0 and good["oracle_obs_fields"] == good["nonfinite_count"] == 0
    _network(released / "ppo_flat_seed1", "ppo", 0, 0.0, 0.0)
    both = g_ppo_flat.measure(2)
    assert both["min_seed_success"] == 0.0 and both["training_seeds"] == 1  # the same seed twice is one training
    _network(released / "ppo_flat_seed2", "sac", 2, 12.0, 0.6)
    assert len(g_ppo_flat.measure(1)["details"]["results"]) == 2  # a SAC network under a PPO name is not counted


def test_a_comparison_on_another_task_is_not_fair(released):
    from embr_twin.checks.metrics import g_sac

    _network(released / "sac_flat_seed0", "sac", 0, 12.0, 0.6, action_period_s=0.2)
    assert not g_sac.same_task()  # nothing to compare with
    _network(released / "ppo_flat_seed0", "ppo", 0, 12.0, 0.6, action_period_s=0.2, fast_ticks=True)
    assert g_sac.same_task()
    _network(released / "ppo_flat_seed1", "ppo", 1, 12.0, 0.6, action_period_s=0.4)
    assert not g_sac.same_task()


def test_forgetting_an_easier_level_counts():
    from embr_twin.checks.metrics.g_rl_curriculum import judge

    last = {"flat": 0.85, "slope": 0.9, "real_ground": 0.8, "real_world": 0.8}
    j = judge(last, [{"level": "flat", "success_rate": 1.0}, {"level": "slope", "success_rate": 0.9}])
    assert j["regression_on_easier_levels"] == 1 and j["forgotten"] == ["flat"] and j["real_patch_level_passed"] and j["min_level_success"] == 0.8


def test_the_hybrid_writes_down_when_the_planner_took_over(released):
    from embr_twin.checks import learned

    _network(released / "curriculum_1", "ppo", 0, 12.0, 0.6)
    row = learned.episode((f"hybrid:{released / 'curriculum_1'}", "flat", 1, False))
    assert row["outcome"] == "success" and row["takeovers"] >= 1 and row["planner_steps"] >= 1  # at least for the final approach
