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
    assert learned.load_driver("policy:p").observer.size == 128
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
    from embr_twin.rl.env import EnvConfig
    from embr_twin.rl.practice import PracticeWorlds
    from embr_twin.rl.worlds import make

    env = PracticeWorlds(make("rover_readiness_v1", 200_000_000, EnvConfig(fast_ticks=True, max_episode_s=0.4)), repeat_failed=1.0)
    first = env.reset(seed=0)[1]
    while not env.step((0.0, 0.0))[3]:
        pass
    again = env.reset()[1]
    assert again["goal"] == first["goal"] and again["scenario"] == first["scenario"] and again["rover"] == first["rover"]


def test_practice_and_exam_never_share_a_world():
    from embr_twin.forecast.study import Study
    from embr_twin.rl import imitate, practice, worlds

    span = worlds.N_WORLDS * 1000
    ranges = sorted([(imitate.TRAIN_SEED_BASE, imitate.TRAIN_SEED_BASE + span),
                     (practice.PRACTICE_SEED_BASE, practice.PRACTICE_SEED_BASE + span)])
    assert ranges[0][1] <= ranges[1][0]
    assert Study.load("rover_readiness_v1").spec["seed_base"] + 1_000_000 < ranges[0][0]


def test_command_delay_reaches_the_wheels_late():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.scene.priors import ScenePrior

    spec, first = ScenePrior.load("quail_ridge_readiness_v1").spec, []
    for delay in (0.0, 0.3):
        spec["sensors"]["command_delay_s"] = {"dist": "fixed", "value": delay}
        env = QuailRidgeNavEnv(EnvConfig(rover=BUDGET, scene_prior="quail_ridge_readiness_v1", fast_ticks=True, safety=False))
        env.reset(seed=9_500_001, options={"prior": ScenePrior(spec)})
        seen = []
        env.on_tick.append(lambda sens, gt, asked, allowed, fix: seen.append(allowed[0]))
        for _ in range(3):
            env.step((1.0, 0.0))
        first.append(next(i for i, v in enumerate(seen) if v > 0))
    assert first == [0, 15]  # 0.3 s at 50 ticks per second


def test_judge_needs_enough_drives_and_compares_pairs():
    from embr_twin.rl.exam import gain, judge

    row = lambda s, d, o: {"scenario": s, "draw": d, "episode": 0, "outcome": o}
    mine = [row("nominal", d, "success") for d in range(40)] + [row("nominal", 40, "sim_error")]
    ref = [row("nominal", d, "success" if d % 2 else "timeout") for d in range(41)]
    assert gain(mine, ref)["value"] == pytest.approx(0.5) and gain(mine, ref)["pairs"] == 40
    t = {"name": "t", "status": "", "min_episodes": 30, "targets": [
        {"id": "a", "scenarios": ["nominal"], "metric": "success", "min": 0.9},
        {"id": "b", "scenarios": ["steep"], "metric": "success", "min": 0.1},
        {"id": "c", "scenarios": "*", "metric": "tipped", "max": 0.01}]}
    assert [r["state"] for r in judge(mine, ref, t)["results"]] == ["met", "not enough drives", "met"]
    assert judge(mine[:10], ref, t)["results"][0]["state"] == "not enough drives"


def test_request_inputs_are_the_ones_named_in_memory():
    """Imitation hides these from the network; if the layout moves, it would copy its own last request again."""
    from types import SimpleNamespace

    from embr_twin.rl.memory import REQUEST_INPUTS, DrivingMemory

    def last(request):
        m = DrivingMemory()
        for k in range(20):
            v = SimpleNamespace(t=0.2 * k, x=0.0, y=0.0, yaw=0.0, odom_total_m=0.1 * k, pose_sigma_m=0.1, lidar_valid=False, safety_reason=None)
            out = m.update(v, request)
        return out
    assert tuple(np.flatnonzero(last((0.0, 0.0)) != last((0.7, -0.4)))) == REQUEST_INPUTS


def test_practice_is_pulled_back_to_the_recordings(first, tmp_path):
    """The reminder after a PPO update must lower the distance to the teacher, and train.py must use it."""
    import torch as th

    from embr_twin.rl.anchor import KeepTaught, imitation_loss
    from embr_twin.rl.learned import load_model

    model, _ = load_model(first[0])
    n = model.observation_space.shape[0]
    rng = np.random.default_rng(0)
    obs = rng.normal(size=(2000, n)).astype(np.float32)
    act = np.clip(np.stack([obs[:, 0], -obs[:, 1]], 1), -1, 1).astype(np.float32)
    np.savez(tmp_path / "round0.npz", obs=obs, act=act)
    x, y = th.as_tensor(obs), th.as_tensor(act)
    before = imitation_loss(model.policy, x, y, x).item()
    reminder = KeepTaught(tmp_path, steps=60, learning_rate=1e-3)
    from stable_baselines3.common.logger import configure

    model.set_logger(configure(None, []))
    reminder.init_callback(model)
    reminder._on_rollout_start()
    assert imitation_loss(model.policy, x, y, x).item() == pytest.approx(before), "nothing to repair before the first update"
    reminder._on_rollout_start()
    assert imitation_loss(model.policy, x, y, x).item() < 0.7 * before
    with pytest.raises(FileNotFoundError):
        KeepTaught(tmp_path / "none", 1, 1e-3)


def test_no_correction_is_exactly_the_planner(tmp_path):
    """Env and driver add the correction with the same code; a new correcting policy changes nothing."""
    from embr_twin.rl import imitate
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.evaluate import load_policy
    from embr_twin.rl.learned import load_model

    assert imitate.main(["--correct", "--episodes", "2", "--epochs", "1", "--workers", "1", "--max-episode-s", "10",
                         "--out", str(tmp_path / "c")]) == 0
    model = load_model(tmp_path / "c")[0]
    assert model.policy.action_net.weight.abs().max() == 0

    def drive(obs_version, choose):
        env = QuailRidgeNavEnv(EnvConfig(rover=BUDGET, scene_prior="quail_ridge_dtm_v1", obs=obs_version, fast_ticks=True))
        obs, way = env.reset(seed=3_000_001)[0], []
        for _ in range(60):
            obs = env.step(choose(env, obs))[0]
            way.append((*env._request, *env.estimator.pose))
        return np.array(way), env

    planner, learned = load_policy("planner"), load_policy(str(tmp_path / "c"))
    a = drive("v1", lambda env, obs: np.float32(planner.act(env.view())))[0]
    b = drive("v1", lambda env, obs: np.float32(learned.act(env.view())))[0]
    c = drive("correct", lambda env, obs: model.predict(obs, deterministic=True)[0])[0]
    assert np.abs(a[:, :2]).max() > 0.1
    np.testing.assert_array_equal(a, b)
    np.testing.assert_array_equal(a, c)
    d, env = drive("correct", lambda env, obs: (-1.0, 1.0))
    base = env.observer._base
    assert env.observer.request((-1.0, 1.0)) == pytest.approx((max(base[0] - 0.5, -1), min(base[1] + 0.5, 1)))
    assert not np.array_equal(a, d)
