"""Monte Carlo over sampled worlds: how often does a policy reach the goal, and what hurts it?

    python -m embr_twin.montecarlo --policy baseline --episodes 200 --workers 8
    python -m embr_twin.montecarlo --policy runs/rl/ppo_seed0/model.zip --out runs/mc_ppo
    python -m embr_twin.montecarlo compare runs/montecarlo runs/mc_ppo    # paired, same worlds

Each episode draws a new world from the scene prior (terrain error, trees, rocks, logs) with
a seed from a fixed held-out range, so two policies are compared on identical worlds.
Writes episodes.jsonl (one row per episode with its sampled parameters) and summary.json
(success with 95% Wilson interval, outcome counts, and success by tercile of each sampled
parameter, which is a first sensitivity check).
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
from collections import Counter
from pathlib import Path

import numpy as np

from embr_harness.reference.stats import wilson

from embr_twin import defaults

SEED_BASE = 2_000_000


def _run_chunk(args, on_row=None, should_stop=None) -> list[dict]:
    """`on_row(row)` is called after every episode; `should_stop()` is asked before every episode."""
    policy_spec, prior, rover, seeds, options = args
    from embr_twin.autonomy.view import choose_action, start_episode
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.evaluate import load_policy

    env = QuailRidgeNavEnv(EnvConfig(**{**options, "rover": rover, "scene_prior": prior}))
    policy = load_policy(policy_spec)
    rows = []
    for seed in seeds:
        if should_stop and should_stop():
            break
        obs, info = env.reset(seed=int(seed))
        start_episode(policy)
        done, ret, contacts = False, 0.0, set()
        while not done:
            act = choose_action(policy, env, obs)
            obs, r, term, trunc, step = env.step(act)
            ret += r
            contacts.update(step["obstacle_contacts"])
            done = term or trunc
        rows.append({"seed": int(seed), "outcome": step["outcome"], "sim_time_s": step["sim_time"],
                     "final_distance_m": step["distance"], "return": ret,
                     "goal_distance_m": float(np.hypot(*info["goal"])),
                     "max_patch_slope_deg": info["max_patch_slope_deg"],
                     "contact_steps": step["contact_steps"], "obstacles_touched": sorted(contacts),
                     "max_tilt_rad": step["max_tilt_rad"], "path_length_m": step["path_length_m"],
                     "stuck": step["stuck"], "start": info["start"], "rover": info["rover"], "safety_fault": step["safety_fault"],
                     "odometry_error_m": step["odometry_error_m"],
                     "recoveries": getattr(policy, "recoveries", None),
                     "planner_status": getattr(policy, "status", None), "safety_interventions": step["safety_interventions"],
                     **(info["scene"] or {})})
        if on_row:
            on_row(rows[-1])
    return rows


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    k = sum(r["outcome"] == "success" for r in rows)
    out = {"episodes": n, "success": k, "success_rate": k / n if n else 0.0,
           "success_ci95_wilson": list(wilson(k, n)) if n else None,
           "outcomes": dict(Counter(r["outcome"] for r in rows)), "by_tercile": {}}
    # Conditional event probabilities (conditional on the prior, rover model and controller version;
    # sampling uncertainty only, as 95% Wilson intervals). Definitions in rl/env.py.
    from embr_twin.rl.safety import UNSAFE_TILT_RAD
    events = {
        "collision": lambda r: r.get("contact_steps", 0) > 0,
        "stuck": lambda r: bool(r.get("stuck")),
        "unsafe_tilt": lambda r: r["outcome"] == "tipped" or r.get("max_tilt_rad", 0.0) > UNSAFE_TILT_RAD,
        "tipped": lambda r: r["outcome"] == "tipped",
        "timeout": lambda r: r["outcome"] == "timeout",
    }
    out["event_probability"] = {}
    for name, fn in events.items():
        ke = sum(1 for r in rows if fn(r))
        out["event_probability"][name] = {"count": ke, "rate": ke / n if n else 0.0,
                                          "ci95_wilson": list(wilson(ke, n)) if n else None}
    ok = [r for r in rows if r["outcome"] == "success"]
    for key, label in (("sim_time_s", "travel_time_s_success"), ("path_length_m", "path_length_m_success")):
        vals = np.array([r[key] for r in ok if key in r], dtype=float)
        out[label] = ({"n": int(vals.size), "mean": float(vals.mean()),
                       "p10_p50_p90": [float(v) for v in np.quantile(vals, [0.1, 0.5, 0.9])]}
                      if vals.size else None)
    for key in ("tree_density_per_ha", "rock_density_per_100m2", "terrain_sigma_m", "max_patch_slope_deg",
                "goal_distance_m", "n_trees", "n_rocks"):
        vals = np.array([r.get(key, np.nan) for r in rows], dtype=float)
        if n < 9 or np.all(np.isnan(vals)):
            continue
        q1, q2 = np.nanquantile(vals, [1 / 3, 2 / 3])
        bands = {}
        for name, mask in (("low", vals <= q1), ("mid", (vals > q1) & (vals <= q2)), ("high", vals > q2)):
            sel = [r for r, m in zip(rows, mask) if m]
            ks = sum(r["outcome"] == "success" for r in sel)
            bands[name] = {"n": len(sel), "success_rate": ks / len(sel) if sel else None,
                           "ci95": list(wilson(ks, len(sel))) if sel else None,
                           "range": [float(np.nanmin(vals[mask])), float(np.nanmax(vals[mask]))] if sel else None}
        out["by_tercile"][key] = bands
    return out


def run(policy: str, episodes: int, prior: str, rover: str, workers: int, seed_base: int = SEED_BASE,
        on_row=None, should_stop=None, env_options: dict | None = None) -> list[dict]:
    """The hooks (progress and cancel) work in-process, so they need `workers=1`. `env_options`:
    further EnvConfig fields, for callers that need other than the defaults."""
    if (on_row or should_stop) and workers != 1:
        raise ValueError("progress and cancel hooks need workers=1")
    seeds = list(range(seed_base, seed_base + episodes))
    workers = max(1, min(workers, episodes))
    chunks = [(policy, prior, rover, seeds[i::workers], env_options or {}) for i in range(workers)]
    if workers == 1:
        rows = _run_chunk(chunks[0], on_row, should_stop)
    else:
        with mp.get_context("spawn").Pool(workers) as pool:
            rows = [r for part in pool.map(_run_chunk, chunks) for r in part]
    return sorted(rows, key=lambda r: r["seed"])


def compare(run_a: Path, run_b: Path) -> dict:
    """Paired comparison of two saved runs on the same seeds (requirement P14)."""
    load = lambda d: [json.loads(l) for l in open(Path(d) / "episodes.jsonl")]
    return paired(load(run_a), load(run_b))


def paired(rows_a: list[dict], rows_b: list[dict]) -> dict:
    """Exact McNemar test on the worlds where only one run succeeded, and a Newcombe interval for
    the difference in success rate."""
    from embr_harness.reference.stats import mcnemar_exact, newcombe_diff

    a, b = {r["seed"]: r for r in rows_a}, {r["seed"]: r for r in rows_b}
    seeds = sorted(set(a) & set(b))
    if not seeds:
        raise ValueError("no common seeds; run both with the same --episodes and seed base")
    sa = [a[s]["outcome"] == "success" for s in seeds]
    sb = [b[s]["outcome"] == "success" for s in seeds]
    only_a = sum(x and not y for x, y in zip(sa, sb))
    only_b = sum(y and not x for x, y in zip(sa, sb))
    diff, lo, hi = newcombe_diff(sum(sa), len(seeds), sum(sb), len(seeds))
    return {"paired_episodes": len(seeds), "success_a": sum(sa), "success_b": sum(sb),
            "only_a_succeeded": only_a, "only_b_succeeded": only_b,
            "mcnemar_exact_p": mcnemar_exact(only_a, only_b),
            "rate_diff_a_minus_b": diff, "rate_diff_ci95_newcombe_independent": [lo, hi],
            "note": "McNemar is the paired test; the Newcombe interval treats runs as independent (conservative)"}


def main(argv=None) -> int:
    import sys

    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "compare":
        res = compare(Path(argv[1]), Path(argv[2]))
        print(json.dumps(res, indent=2))
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--policy", default="baseline")
    ap.add_argument("--episodes", type=int, default=100)
    ap.add_argument("--prior", default=defaults.PRIOR)
    ap.add_argument("--rover", default=defaults.ROVER)
    ap.add_argument("--seed-base", type=int, default=SEED_BASE)
    ap.add_argument("--workers", type=int, default=max(1, (mp.cpu_count() or 2) - 1))
    ap.add_argument("--out", type=Path, default=Path("runs/montecarlo"))
    a = ap.parse_args(argv)
    rows = run(a.policy, a.episodes, a.prior, a.rover, a.workers, a.seed_base)
    a.out.mkdir(parents=True, exist_ok=True)
    with open(a.out / "episodes.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    summary = {"policy": a.policy, "prior": a.prior, "rover": a.rover, "seed_base": a.seed_base, **summarise(rows)}
    (a.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    lo, hi = summary["success_ci95_wilson"]
    print(f"[embr-mc] {a.policy}: {summary['success']}/{summary['episodes']} success "
          f"(95% CI {lo:.2f}-{hi:.2f}); outcomes {summary['outcomes']} -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
