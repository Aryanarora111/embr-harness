"""Shared by the gates for learned drivers: which released policy belongs to which gate, and how it is examined.

A policy counts for a gate by its folder name in embr_twin/policies (`python -m embr_twin.rl.learned <run> --name <name>`):

    G_ppo_flat        ppo_flat_seed0, ppo_flat_seed1, ppo_flat_seed2       one training each, PPO, flat level
    G_sac             sac_flat_seed0, ...                                  the same with SAC
    G_rl_curriculum   curriculum_1, curriculum_2, ...                      one per level reached; the last one is judged
    G_hybrid          the last curriculum policy, together with the planner

As long as nothing is released, the numbers are null and the gate stays open. Nothing is trained here.
"""
from __future__ import annotations

import functools
import math
import multiprocessing as mp
import os
import re
from pathlib import Path

from embr_harness.reference.stats import wilson

from embr_twin.checks.sensor_only import Recorder, oracle_reads
from embr_twin.rl import learned, levels

SEEDS = {name: 9_904_000 + 100 * i for i, name in enumerate(levels.LEVELS)}  # kept for these gates; do not train or tune on them
EPISODES = 20


def released(prefix: str) -> list[Path]:
    """Released policies `<prefix><number>`, in the order of their numbers."""
    found = [(int(m[1]), p.parent) for p in learned.RELEASED.glob("*/model.zip") if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", p.parent.name))]
    return [p for _, p in sorted(found)]


def nothing(prefix: str, *names: str) -> dict:
    return {**{n: None for n in names}, "details": {"status": "UNAVAILABLE", "why": f"no policy {prefix}<number> in embr_twin/policies"}}


def algo(p: Path) -> str | None:
    return learned.config_of(p / "model.zip").get("algo")


def env_version(p: Path) -> dict:
    """What decides whether two policies faced the same task."""
    env = dict(learned.config_of(p / "model.zip").get("env", {}))
    for k in ("fast_ticks", "upstream_ticks"):  # same physics, bit for bit
        env.pop(k, None)
    return env


def episode(job: tuple[str, str, int, bool]) -> dict:
    """One drive of a policy ('policy folder', 'planner' or 'hybrid:<folder>') on a level."""
    from embr_twin.autonomy.view import choose_action, start_episode
    from embr_twin.rl.evaluate import load_policy

    spec, level, seed, taped = job
    driver = load_policy(spec)
    env = levels.make(level, obs="v1", fast_ticks=True)  # the driver builds its own observation from the view
    obs, _ = env.reset(seed=seed)
    who, over, bad = Recorder(driver) if taped else driver, False, 0
    start_episode(who)
    while not over:
        obs, reward, term, trunc, info = env.step(choose_action(who, env, obs))
        bad += not (math.isfinite(reward) and math.isfinite(info["distance"]))
        over = term or trunc
    env.close()
    return {"seed": seed, "outcome": info["outcome"], "bad_steps": bad + (info["outcome"] == "nonfinite"),
            "takeovers": len(getattr(driver, "takeovers", ())), "planner_steps": getattr(driver, "classical_steps", 0),
            "oracle_reads": oracle_reads(who.tape(), functools.partial(load_policy, spec)) if taped else None}


def examine(jobs: list[tuple[str, str]], episodes: int = EPISODES) -> list[dict]:
    """Every (policy, level) on the level's own seeds, the first drive of each checked for looking at the simulator."""
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    flat = [(spec, level, SEEDS[level] + k, k == 0) for spec, level in jobs for k in range(episodes)]
    with mp.get_context("spawn").Pool(min(len(flat), mp.cpu_count() or 1)) as pool:
        rows = pool.map(episode, flat, chunksize=1)
    out = []
    for i, (spec, level) in enumerate(jobs):
        r = rows[i * episodes: (i + 1) * episodes]
        k = sum(q["outcome"] == "success" for q in r)
        out.append({"policy": Path(spec).name if "/" in spec else spec, "level": level, "episodes": episodes, "success_rate": k / episodes, "ci95": list(wilson(k, episodes)),
                    "nonfinite": sum(q["bad_steps"] for q in r), "oracle_reads": r[0]["oracle_reads"], "rows": r})
    return out


def flat_seeds(prefix: str, kind: str, episodes: int = EPISODES) -> dict:
    """Each training of one algorithm on the flat level."""
    ps = [p for p in released(prefix) if algo(p) == kind]
    if not ps:
        return {"results": [], "training_seeds": 0}
    seeds = {learned.config_of(p / "model.zip").get("seed") for p in ps}
    return {"results": examine([(str(p), "flat") for p in ps], episodes), "training_seeds": len(seeds)}
