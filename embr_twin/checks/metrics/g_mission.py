"""Numbers for gate G_mission: whole search missions on fixed unseen worlds, judged on the truth after each run.

The rule for success is the one in eval/mission.py: all three hot spots registered once, a repeat rejected, home within
1 m and standing still, and never pressed against an obstacle for longer than LEANING_S. Do not tune on these worlds.
"""
from __future__ import annotations

import multiprocessing as mp
import os

from embr_twin.eval import mission

SEED_BASE, SEEDS = 9_902_000, 12  # chosen before the first run, 2026-12-26


def gate_numbers(rows: list[dict]) -> dict:
    """`home_reached`: every rover that reported a completed mission really stood at home, and at least one did."""
    good = [r for r in rows if r["success"]]
    claims = [r for r in rows if r["state"] == "COMPLETE"]
    return {"unique_hotspots": min((r["unique_hotspots"] for r in good), default=0),
            "duplicate_rejections": min((r["genuine_repeat_rejections"] for r in good), default=0),
            "home_reached": bool(claims) and all(r["home_reached"] for r in claims),
            "seed_success_rate": len(good) / len(rows), "seeds": len(rows)}


def measure() -> dict:
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    jobs = [{"seed": SEED_BASE + i} for i in range(SEEDS)]
    with mp.get_context("spawn").Pool(min(mp.cpu_count() or 1, SEEDS)) as pool:
        rows = pool.map(mission._job, jobs, chunksize=1)
    s = mission.summarise(rows)
    return {**gate_numbers(rows), "details": {"seed_base": SEED_BASE, "contact_limit_s": mission.LEANING_S, "home_limit_m": mission.HOME_M,
                                              "per_seed": [{k: r[k] for k in ("seed", "state", "success", "goals_met", "leaned", "unique_hotspots", "genuine_repeat_rejections",
                                                                              "home_error_m", "longest_contact_s", "time_s")} for r in rows], **s}}
