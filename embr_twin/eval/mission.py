"""Run search missions and judge them against the truth, separately from the autonomy.

    python -m embr_twin.eval.mission --seeds 12 --seed-base 6000000 --hotspots 3 --out runs/missions

The judge matches every registered record to a true hot spot one to one within `MATCH_M`. A
COMPLETE state is not believed: home is measured on the true pose and speed. A rejected repeat
counts as genuine only if the spot it saw really is the one its record belongs to.

A run that pressed against a tree, log or fixed rock for more than `LEANING_S` at a stretch is not a success, even when all
its goals are met: on the real rover that is a stalled drive or a damaged part. `goals_met` keeps the two apart.
"""
from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
from pathlib import Path

import numpy as np

from embr_twin import defaults

MATCH_M = 1.75  # half the scenario's minimum spacing, so a record can only belong to one spot
HOME_M = 1.0
STILL_M_S = 0.05
LEANING_S = 10.0  # pressed against a tree, log or fixed rock longer than this at a stretch is no longer a brush


def adjudicate(hotspots: list[dict], report: dict, truth_end: dict, contact_steps: int, min_unique: int = 3, *,
               longest_contact_s: float) -> dict:
    recs, taken, pairs, false_pos, double = report["registered"], {}, {}, 0, 0
    for r in sorted(recs, key=lambda r: r["t"]):
        d = [math.hypot(h["x"] - r["x"], h["y"] - r["y"]) for h in hotspots]
        k = int(np.argmin(d)) if d else -1
        if k < 0 or d[k] > MATCH_M:
            false_pos += 1
        elif k in taken:
            double += 1
        else:
            taken[k] = r["key"]
            pairs[r["key"]] = (k, d[k])
    genuine = false_merge = 0
    for q in report["rejected_repeats"]:
        d = [math.hypot(h["x"] - q["x"], h["y"] - q["y"]) for h in hotspots]
        if q["record"] in pairs and d and int(np.argmin(d)) == pairs[q["record"]][0] and min(d) <= MATCH_M:
            genuine += 1
        else:
            false_merge += 1
    home = math.hypot(truth_end["x"] - truth_end["home_x"], truth_end["y"] - truth_end["home_y"])
    home_ok = report["state"] == "COMPLETE" and home <= HOME_M and abs(truth_end["speed"]) <= STILL_M_S
    goals = home_ok and len(taken) >= min_unique and genuine >= 1 and not false_pos and not double if hotspots else home_ok and not recs
    leaned = longest_contact_s > LEANING_S
    return {"hotspots": len(hotspots), "unique_hotspots": len(taken), "missed": len(hotspots) - len(taken),
            "missed_buried": sum(h["buried"] for i, h in enumerate(hotspots) if i not in taken),
            "false_registrations": false_pos, "double_registrations": double, "genuine_repeat_rejections": genuine,
            "false_merges": false_merge, "location_error_m": [round(v[1], 3) for v in pairs.values()],
            "home_reached": home_ok, "home_error_m": home, "coverage": report["coverage"],
            "state": report["state"], "reason": report["reason"], "contact_steps": contact_steps,
            "longest_contact_s": longest_contact_s, "leaned": leaned, "goals_met": bool(goals), "success": bool(goals and not leaned)}


def run_one(seed: int, n_hotspots: int = 3, rover: str = defaults.ROVER, prior: str = defaults.PRIOR,
            budget_s: float = 1500.0, hook=None, hotspot_seed: int | None = None, trace: list | None = None) -> dict:
    """One mission. `hook(env, t)` may inject faults. Judging happens after the run, from the trace."""
    from embr_twin.mission.executive import MissionOrder, SearchMission
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.scene.mission_world import MissionWorld

    env = QuailRidgeNavEnv(EnvConfig(task="mission", rover=rover, scene_prior=prior, max_episode_s=budget_s + 400.0,
                                     free_corridor_m=10.0))
    world = MissionWorld(n_hotspots=n_hotspots, hotspot_seed=hotspot_seed)
    _, info = env.reset(seed=seed, options={"mission": world, "centre": world.find_centre(env.dem, seed), "goal": (0.0, 0.0)})
    m = SearchMission(MissionOrder(mission_id=f"sim-{seed}", area=world.area, time_budget_s=budget_s))
    outcome = None
    while not m.done:
        if hook:
            hook(env, env.t)
        a = m.act(env.view())
        if m.probe_command:
            env.request_probe(m.probe_command)
        _, _, term, trunc, info2 = env.step(a)
        if trace is not None:
            g = env._tsim.sim.snapshot()[0]
            trace.append((env.t, float(a[0]), float(a[1]), m.state, *g.root_pos[:2], g.yaw))
        if term or trunc:
            outcome = info2["outcome"]
            break
    rep = m.report()
    if outcome:
        rep["state"], rep["reason"] = "ABORTED", outcome
    for _ in range(5):  # the terminal command is zero; the rover must stay put
        env.coast()
    g = env._tsim.sim.snapshot()[0]
    end = {"x": g.root_pos[0], "y": g.root_pos[1], "speed": g.actual_vx_body, "home_x": env._spawn[0], "home_y": env._spawn[1]}
    hs = [{"x": h.x, "y": h.y, "peak_c": h.peak_c, "sigma": h.sigma, "buried": h.buried} for h in env.scene.hotspots]
    res = adjudicate(hs, rep, end, env._contact_steps, n_hotspots if n_hotspots < 3 else 3,
                     longest_contact_s=round(env._contact_longest * env.cfg.action_period_s, 1))
    out = {"seed": seed, "rover": rover, "prior": prior, "time_s": round(env.t, 1), "start": env.start.to_dict(),
           "path_length_m": env._path_len, "stuck": env._stuck, "recoveries": m.recoveries,
           "contact_s": round(env._contact_steps * env.cfg.action_period_s, 1), **res,
           "scene": env.scene.summary(), "TRUTH_hotspots": hs, "report": rep}
    env.close()
    return out


def _job(kw) -> dict:
    return run_one(**kw)


def summarise(rows: list[dict]) -> dict:
    from embr_harness.reference.stats import wilson

    n, k = len(rows), sum(r["success"] for r in rows)
    good = [r for r in rows if r["success"]]
    tot = lambda key: int(sum(r[key] for r in rows))  # noqa: E731
    return {"seeds": n, "successes": k, "seed_success_rate": k / n, "ci95_wilson": list(wilson(k, n)),
            "min_unique_hotspots_in_a_success": min((r["unique_hotspots"] for r in good), default=None),
            "min_repeat_rejections_in_a_success": min((r["genuine_repeat_rejections"] for r in good), default=None),
            "home_reached": sum(r["home_reached"] for r in rows), "hotspots": tot("hotspots"),
            "found": tot("unique_hotspots"), "false_registrations": tot("false_registrations"),
            "double_registrations": tot("double_registrations"), "false_merges": tot("false_merges"),
            "median_time_s": float(np.median([r["time_s"] for r in rows])),
            "median_coverage": float(np.median([r["coverage"] for r in rows])),
            "goals_met_but_leaned_on_an_obstacle": sum(r["goals_met"] and r["leaned"] for r in rows),
            "longest_contact_s": max(r["longest_contact_s"] for r in rows),
            "worst_location_error_m": max((e for r in rows for e in r["location_error_m"]), default=None),
            "states": {s: sum(r["state"] == s for r in rows) for s in {r["state"] for r in rows}},
            "failures": [{"seed": r["seed"], "state": r["state"], "reason": r["reason"], "found": r["unique_hotspots"],
                          "repeats": r["genuine_repeat_rejections"], "missed_buried": r["missed_buried"],
                          "coverage": round(r["coverage"], 2), "goals_met": r["goals_met"], "longest_contact_s": r["longest_contact_s"]} for r in rows if not r["success"]],
            "note": "conditional on the simulator, its priors and this controller version"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=12)
    ap.add_argument("--seed-base", type=int, default=3_100_000, help="development worlds; see ROADMAP.md for the seeds already used")
    ap.add_argument("--hotspots", type=int, default=3)
    ap.add_argument("--rover", default=defaults.ROVER)
    ap.add_argument("--prior", default=defaults.PRIOR)
    ap.add_argument("--budget", type=float, default=1500.0)
    ap.add_argument("--workers", type=int, default=max(1, (mp.cpu_count() or 2) - 1))
    ap.add_argument("--out", type=Path, default=Path("runs/missions"))
    a = ap.parse_args(argv)
    jobs = [dict(seed=a.seed_base + i, n_hotspots=a.hotspots, rover=a.rover, prior=a.prior, budget_s=a.budget)
            for i in range(a.seeds)]
    a.out.mkdir(parents=True, exist_ok=True)
    rows = []
    with mp.get_context("spawn").Pool(min(a.workers, a.seeds)) as pool, open(a.out / "missions.jsonl", "w") as f:
        for r in pool.imap_unordered(_job, jobs, chunksize=1):
            rows.append(r)
            f.write(json.dumps(r, default=float) + "\n")
            f.flush()
    rows.sort(key=lambda r: r["seed"])
    s = {"rover": a.rover, "prior": a.prior, "seed_base": a.seed_base, "hotspots_per_world": a.hotspots, **summarise(rows)}
    (a.out / "summary.json").write_text(json.dumps(s, indent=2, default=float) + "\n")
    print(json.dumps(s, indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
