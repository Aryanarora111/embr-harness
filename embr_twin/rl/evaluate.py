"""Evaluate a policy on fixed seeds and report success with a 95% Wilson interval.

    python -m embr_twin.rl.evaluate --policy baseline --episodes 50
    python -m embr_twin.rl.evaluate --policy runs/rl/ppo_seed0/model.zip --episodes 50
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from embr_harness.reference.stats import wilson

from embr_twin import defaults
from embr_twin.autonomy.view import choose_action, start_episode
from embr_twin.rl.baseline import HeadingController
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

EVAL_SEED_BASE = 1_000_000  # never used for training resets


def load_policy(spec: str):
    """'baseline', 'planner', 'planner:<settings.json>' (from rl/tune.py), a run folder or model.zip, 'policy:<released name>', or 'hybrid:<any of these>'."""
    if spec == "baseline":
        return HeadingController()
    if spec == "planner" or spec.startswith("planner:"):
        from embr_twin.autonomy.driver import PlannerDriver
        from embr_twin.autonomy.planner import PlannerSettings

        return PlannerDriver(settings=PlannerSettings.load(spec.split(":", 1)[1]) if ":" in spec else None)
    if spec.startswith("hybrid:"):
        from embr_twin.rl.hybrid import HybridDriver

        return HybridDriver(load_policy(spec.split(":", 1)[1]), load_policy("planner"))
    from embr_twin.rl.learned import load_driver

    return load_driver(spec)


def evaluate(policy, episodes: int, config: EnvConfig | None = None, seed_base: int = EVAL_SEED_BASE) -> dict:
    env = QuailRidgeNavEnv(config)
    outcomes, times, returns = Counter(), [], []
    for i in range(episodes):
        obs, info = env.reset(seed=seed_base + i)
        start_episode(policy)
        done, ret = False, 0.0
        while not done:
            act = choose_action(policy, env, obs)
            obs, r, term, trunc, info = env.step(act)
            ret += r
            done = term or trunc
        outcomes[info["outcome"]] += 1
        returns.append(ret)
        if info["outcome"] == "success":
            times.append(info["sim_time"])
    k = outcomes["success"]
    lo, hi = wilson(k, episodes)
    return {
        "episodes": episodes,
        "seed_base": seed_base,
        "success": k,
        "success_rate": k / episodes,
        "success_ci95_wilson": [lo, hi],
        "outcomes": dict(outcomes),
        "mean_return": float(np.mean(returns)),
        "mean_time_to_goal_s": float(np.mean(times)) if times else None,
        "env": env.config_dict(),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default="baseline")
    ap.add_argument("--episodes", type=int, default=50)
    ap.add_argument("--rover", default=defaults.ROVER)
    ap.add_argument("--prior", default=defaults.PRIOR, help="scene prior or 'none'")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    res = evaluate(load_policy(a.policy), a.episodes, EnvConfig(rover=a.rover, scene_prior=None if a.prior == "none" else a.prior))
    res["policy"] = a.policy
    text = json.dumps(res, indent=2)
    print(text)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
