"""Training pipeline: env contract, baseline, and an end-to-end smoke run."""
import json

import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim


def test_env_contract():
    from gymnasium.utils.env_checker import check_env

    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(max_episode_s=4.0))
    check_env(env, skip_render_check=True)
    o1, i1 = env.reset(seed=7)
    o2, i2 = env.reset(seed=7)
    assert i1["goal"] == i2["goal"] and i1["patch_centre_EN"] == i2["patch_centre_EN"]
    assert o1.shape == env.observation_space.shape and np.all(np.isfinite(o1))


def test_baseline_reaches_short_goal_on_quail_ridge():
    from embr_twin.geo.dem import DEM
    from embr_twin.rl.baseline import HeadingController
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    dem = DEM.load()
    env = QuailRidgeNavEnv(EnvConfig(max_episode_s=40.0, scene_prior=None), dem)
    obs, _ = env.reset(seed=0, options={"centre": dem.waypoint_EN("quail_ridge_est"), "goal": (6.0, 3.0),
                                        "yaw": 0.0, "roughness": 0.0})
    pol, done, info = HeadingController(), False, {}
    while not done:
        obs, _, term, trunc, info = env.step(pol.predict(obs)[0])
        done = term or trunc
    assert info["outcome"] == "success"


@pytest.mark.parametrize("algo", ["ppo", "sac"])
def test_training_smoke_writes_artifacts(tmp_path, algo):
    pytest.importorskip("stable_baselines3")
    from embr_twin.rl import train

    out = tmp_path / algo
    assert train.main(["--smoke", "--algo", algo, "--rover", "upstream_default", "--out", str(out)]) == 0
    for f in ("model.zip", "config.json", "eval.json"):
        assert (out / f).exists()
    cfg = json.loads((out / "config.json").read_text())
    assert cfg["smoke"] and cfg["algo"] == algo and cfg["rover"]["name"] == "upstream_default"
    ev = json.loads((out / "eval.json").read_text())
    assert ev["policy"]["episodes"] == ev["baseline"]["episodes"] == 2
