"""Replay episode resets and record how each one starts (audit P0-05A, rebuilt from the audit text).

    python -m embr_twin.checks.reset_audit --out runs/evidence/reset_audit.jsonl

Covers the two seed sets the audit used (1,000,000-1,000,019 and 2,000,000-2,000,023) with the
old and the new placement. Every attempted seed is kept, valid or not.
"""
from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
from pathlib import Path

SEEDS = list(range(1_000_000, 1_000_020)) + list(range(2_000_000, 2_000_024))


def one(args) -> dict:
    seed, placement = args
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(placement=placement, rover="upstream_default", scene_prior="quail_ridge_v0"))
    env.reset(seed=seed)
    gt, rep = env._tsim.sim.snapshot()[0], env._tsim.start_report
    ex, ey, _ = env.estimated_pose()
    return {"seed": seed, **rep.to_dict(), "roll": gt.roll, "pitch": gt.pitch,
            "estimate_error_m": math.hypot(ex - gt.root_pos[0], ey - gt.root_pos[1])}


def summarise(rows: list[dict]) -> dict:
    n = lambda f: sum(1 for r in rows if f(r))  # noqa: E731
    return {"resets": len(rows), "initial_overlap_gt_1cm": n(lambda r: r["initial_penetration_m"] > 0.01),
            "settled_overlap_gt_1cm": n(lambda r: r["settled_penetration_m"] > 0.01),
            "moving_gt_0.1_m_s": n(lambda r: abs(r["forward_speed_m_s"]) > 0.1),
            "moved_gt_0.1_m": n(lambda r: r["displacement_m"] > 0.1),
            "tilt_gt_0.9_rad": n(lambda r: r["tilt_rad"] > 0.9),
            "max_estimate_error_m": max(r["estimate_error_m"] for r in rows),
            "invalid": n(lambda r: not r["valid"])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("runs/evidence/reset_audit.jsonl"))
    ap.add_argument("--workers", type=int, default=max(1, (mp.cpu_count() or 2) - 1))
    a = ap.parse_args(argv)
    jobs = [(s, p) for p in ("legacy", "support") for s in SEEDS]
    with mp.get_context("spawn").Pool(a.workers) as pool:
        rows = pool.map(one, jobs, chunksize=4)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    summ = {p: summarise([r for r in rows if r["placement"] == p]) for p in ("legacy", "support")}
    a.out.with_suffix(".summary.json").write_text(json.dumps(summ, indent=2) + "\n")
    print(json.dumps(summ, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
