"""Learned policies: same input at run time as in training, resumable, never overwritten."""
import json

import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim
pytest.importorskip("stable_baselines3")

BUDGET = "budget:embr_cad_v1"


def _train(out, *args):
    from embr_twin.rl import train
    assert train.main(["--smoke", "--out", str(out), *args]) == 0
    return json.loads((out / "config.json").read_text())


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    out = tmp_path_factory.mktemp("rl") / "a"
    return out, _train(out, "--rover", BUDGET)


def test_driver_gets_the_training_observation(first):
    """The env's observation and the one the driver builds from the MissionView must be equal."""
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.learned import load_driver

    drv, seen = load_driver(first[0]), []
    net = drv.model.predict
    drv.model.predict = lambda o, **k: (seen.append(o), net(o, **k))[1]
    env = QuailRidgeNavEnv(EnvConfig(rover=BUDGET, scene_prior="quail_ridge_dtm_v1", obs="v2", fast_ticks=True))
    obs = [env.reset(seed=3_000_001)[0]]
    drv.reset()
    for _ in range(25):
        obs.append(env.step(np.asarray(drv.act(env.view()), np.float32))[0])
    np.testing.assert_allclose(np.array(seen), np.array(obs[:-1]), atol=1e-5)


def test_resume_continues_and_keeps_the_old_policy(first, tmp_path):
    from embr_twin.rl.learned import load_model, sha256

    a, cfg_a = first
    before = sha256(a / "model.zip")
    cfg_b = _train(tmp_path / "b", "--resume", str(a), "--rover", BUDGET, "--learning-rate", "1e-4")
    assert sha256(a / "model.zip") == before
    assert cfg_b["parents"][0]["sha256"] == before
    assert cfg_b["total_steps"] == cfg_a["total_steps"] + cfg_b["timesteps"]
    old, new = load_model(a)[0], load_model(tmp_path / "b")[0]
    assert new.num_timesteps == cfg_b["total_steps"] and new.lr_schedule(1.0) == 1e-4
    w = [m.policy.action_net.weight.detach().numpy() for m in (old, new)]
    assert 0 < np.abs(w[0] - w[1]).max() < 0.1  # moved, and started from the old weights
    ev = json.loads((tmp_path / "b" / "eval.json").read_text())
    assert ev["paired"]["policy_vs_parent"]["paired_episodes"] == 2


def test_resume_refuses_to_overwrite(first):
    from embr_twin.rl import train
    with pytest.raises(SystemExit):
        train.main(["--smoke", "--resume", str(first[0]), "--out", str(first[0])])


def test_release_never_overwrites(first, tmp_path, monkeypatch):
    from embr_twin.rl import learned
    monkeypatch.setattr(learned, "RELEASED", tmp_path)
    learned.release(first[0], "p", "test", [])
    assert learned.load_driver("policy:p").observer.size == 125
    with pytest.raises(FileExistsError):
        learned.release(first[0], "p", "test", [])


def test_memory_remembers_what_left_the_view():
    from types import SimpleNamespace

    from embr_twin.rl.memory import N_OBSTACLE, DrivingMemory

    def view(t, yaw, ranges):
        return SimpleNamespace(t=t, x=0.0, y=0.0, yaw=yaw, odom_total_m=0.0, gnss_fix=None, pose_sigma_m=0.1,
                               lidar_valid=True, lidar_ranges=np.array(ranges), lidar_max_range=8.0,
                               lidar_angles=np.linspace(-1.047, 1.047, 21), safety_reason=None)
    m, clear = DrivingMemory(), [8.0] * 21
    ahead = [*clear[:10], 3.0, *clear[11:]]
    assert m.update(view(0.0, 0.0, ahead), (0, 0))[[0, N_OBSTACLE - 1]].min() < 0.5
    turned = m.update(view(1.0, np.pi, clear), (0, 0))[:N_OBSTACLE]  # the tree is now behind
    assert turned[[N_OBSTACLE // 2 - 1, N_OBSTACLE // 2]].min() < 0.5 and turned[0] == 1.0
    assert m.update(view(2.0, 0.0, clear), (0, 0))[:N_OBSTACLE].min() == 1.0  # looked again: gone


def test_rover_budget_gives_a_new_body_each_episode():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(rover=BUDGET, scene_prior="quail_ridge_dtm_v1", fast_ticks=True))
    mass = [env.reset(seed=s)[1]["rover"]["mass_kg"] for s in (3_000_001, 3_000_002, 3_000_001)]
    assert mass[0] == mass[2] != mass[1] and all(35 < m < 70 for m in mass)


def test_hybrid_hands_over_near_obstacles():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.evaluate import load_policy
    from embr_twin.rl.hybrid import HybridDriver

    class Forward:
        request = (1.0, 0.0)

        def reset(self):
            pass

        def act(self, view):
            return 1.0, 0.0

    env = QuailRidgeNavEnv(EnvConfig(rover=BUDGET, scene_prior="quail_ridge_dtm_v1", fast_ticks=True))
    env.reset(seed=3_000_001)
    h = HybridDriver(Forward(), load_policy("planner"), near_m=0.0, final_approach_m=0.0)
    assert h.act(env.view()) == (1.0, 0.0) and h.status == "learned"
    h.near_m = 100.0
    h.act(env.view())
    assert h.status == "planner" and h.classical_steps == 1


def test_practice_repeats_failed_worlds():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.practice import PracticeWorlds

    env = PracticeWorlds(QuailRidgeNavEnv(EnvConfig(rover=BUDGET, scene_prior="quail_ridge_dtm_v1", fast_ticks=True,
                                                    max_episode_s=0.4)), repeat_failed=1.0)
    first = env.reset(seed=0)[1]["goal"]
    while not env.step((0.0, 0.0))[3]:
        pass
    assert env.reset()[1]["goal"] == first
