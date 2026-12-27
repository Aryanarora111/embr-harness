"""Numbers for gate G_classical: the local planner on unseen sampled worlds of the default place, sensors only.

The worlds are fixed, so a later version of the code is examined on the same ones. Do not tune on them.
"""
from __future__ import annotations

import functools
import math
import multiprocessing as mp
import os

from embr_twin import defaults, montecarlo
from embr_twin.checks.sensor_only import Recorder, oracle_reads

POLICY = "planner"
SEED_BASE, EPISODES = 9_900_000, 100  # chosen before the first run, 2026-12-26
TAPED = (9_900_000, 9_900_001, 9_900_002, 9_900_003)


def taped_episode(seed: int) -> dict:
    """One drive with everything the controller saw kept, then its decisions repeated from that alone."""
    from embr_twin.autonomy.view import choose_action, start_episode
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.evaluate import load_policy

    env = QuailRidgeNavEnv(EnvConfig(rover=defaults.ROVER, scene_prior=defaults.PRIOR))
    obs, _ = env.reset(seed=seed)
    policy, over = Recorder(load_policy(POLICY)), False
    start_episode(policy)
    while not over:
        obs, _, term, trunc, info = env.step(choose_action(policy, env, obs))
        over = term or trunc
    env.close()
    return {"seed": seed, "outcome": info["outcome"], "decisions": len(policy.views),
            "oracle_reads": oracle_reads(policy.tape(), functools.partial(load_policy, POLICY))}


def not_finite(rows: list[dict]) -> int:
    """Episodes that broke the physics or report a number that is not finite."""
    bad = lambda v: isinstance(v, float) and not math.isfinite(v)  # noqa: E731
    return sum(r["outcome"] == "nonfinite" or any(map(bad, r.values())) for r in rows)


def measure() -> dict:
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    workers = mp.cpu_count() or 1
    rows = montecarlo.run(POLICY, EPISODES, defaults.PRIOR, defaults.ROVER, workers, SEED_BASE)
    with mp.get_context("spawn").Pool(min(workers, len(TAPED))) as pool:
        taped = pool.map(taped_episode, TAPED, chunksize=1)
    s = montecarlo.summarise(rows)
    return {"validation_episodes": s["episodes"], "success_rate": s["success_rate"], "success_wilson_low": s["success_ci95_wilson"][0],
            "oracle_reads": sum(t["oracle_reads"] for t in taped), "nonfinite_count": not_finite(rows),
            "details": {"policy": POLICY, "rover": defaults.ROVER, "prior": defaults.PRIOR, "seed_base": SEED_BASE,
                        "success_ci95": s["success_ci95_wilson"], "outcomes": s["outcomes"], "taped": taped,
                        "not_reached": [{"seed": r["seed"], "outcome": r["outcome"], "left_m": round(r["final_distance_m"], 1)}
                                        for r in rows if r["outcome"] != "success"],
                        "note": "conditional on the simulator, its assumed distributions and this controller version"}}
