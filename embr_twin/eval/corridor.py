"""Drive a whole mapped route, Upper Cascades to Quail Ridge, and count how often a person would have to help.

    python -m embr_twin.eval.corridor --days 4 --out runs/corridor
    python -m embr_twin.eval.corridor --days 4 --scenarios nominal,slippery --metres 300

A "day" is one draw of a forecast study: one rover build, one ground and weather, one set of sensor errors for the whole
way. The simulator holds one 80 m patch of ground at a time, so the way is cut into legs of `LEG_M`. Each leg starts where
the last one ended, with the same heading, and the rover goes on with the position error it had. A leg ends where the rover
believes it does. Tipping over, or no metre of progress along the trail in `PATIENCE_S`, counts as one help: the rover is
put on the trail `CARRY_M` past the point where it gave up.

What this leaves out: rocks and logs are drawn anew for each leg, the battery is not modelled, and the remembered
obstacles and the position filter start afresh at each leg (the position error itself is carried over).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from pathlib import Path

import numpy as np

from embr_twin.eval.mission import LEANING_S
from embr_twin.eval.trip import Trip

LEG_M, CARRY_M = 28.0, 3.0  # along the trail
AHEAD_M = 7.0  # the rover is sent to a point this far ahead on the trail
PATIENCE_S, LEG_TIME_S = 120.0, 1200.0
TERRAIN = "hrdem1m"  # the whole 1 m model: the smaller cut that the studies use ends beside the first 220 m of the trail
SEED_STEP = 1000  # the seeds of a day follow the study's own seed of that draw


def _along(xy: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])


def _at(xy, s, d) -> np.ndarray:
    d = min(max(d, 0.0), s[-1])
    return np.array([np.interp(d, s, xy[:, 0]), np.interp(d, s, xy[:, 1])])


def _nearest(xy, s, p, lo: float, hi: float) -> float:
    """How far along the trail the point p is, looking only between `lo` and `hi`."""
    d = np.arange(max(0.0, lo), min(s[-1], hi) + 0.25, 0.5)
    q = np.column_stack([np.interp(d, s, xy[:, 0]), np.interp(d, s, xy[:, 1])])
    return float(d[np.linalg.norm(q - p, axis=1).argmin()])


def run_day(scenario: str, k: int, study: str = "quail_ridge_trail_v1", route: str = "pine_trail", metres: float | None = None,
            policy: str = "planner") -> dict:
    from embr_twin.autonomy.view import start_episode
    from embr_twin.forecast.study import Study
    from embr_twin.forecast.tasks import _dem, _files
    from embr_twin.geo.paths import Paths
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
    from embr_twin.rl.evaluate import load_policy

    st = Study.load(study)
    draw, base = st.draw(scenario, k), st.seed(k, 0)
    xy = Paths.load("quail_ridge").route(route)
    s = _along(xy)
    end = min(s[-1], metres or math.inf)
    here, at, err = _at(xy, s, 0.0), 0.0, np.zeros(2)
    ahead = _at(xy, s, 2.0) - here
    yaw = math.atan2(ahead[1], ahead[0])
    legs, trip = [], Trip()
    with tempfile.TemporaryDirectory() as tmp:
        rover, prior = _files(tmp, {"draw": draw})
        env = QuailRidgeNavEnv(EnvConfig(rover=rover, scene_prior=prior, max_episode_s=LEG_TIME_S), dem=_dem(TERRAIN))
        driver = load_policy(policy)
        while end - at > 1.5 and len(legs) < 400:
            stop = min(end, at + LEG_M)
            env.reset(seed=base + len(legs) % SEED_STEP, options={"centre": tuple(here), "goal": tuple(_at(xy, s, stop) - here), "yaw": yaw})
            env.goal = np.array([1e3, 1e3])  # the environment ends an episode at the true goal, which the rover cannot know
            start_episode(driver)
            trip.surroundings(env.scene, here)
            done, over, outcome = at, False, "bad_start"
            far, since = at, 0.0
            while not over and env.start.valid:
                v = env.view()
                # Where the rover believes it is: this leg's estimate plus the error it came with.
                p = getattr(driver, "loc", None)
                mine = np.array(p.s[:2]) if p is not None and p.started else np.array([v.x, v.y])
                done = max(done, _nearest(xy, s, here + mine + err, done - 2.0, done + 4.0))
                aim = _at(xy, s, min(stop, done + AHEAD_M)) - here - err
                *_, term, trunc, info = env.step(np.asarray(driver.act(v, goal=tuple(aim)), dtype=np.float32))
                over, outcome = term or trunc, info["outcome"]
                trip.step(env, here, here + mine + err)
                if done > far + 1.0:
                    far, since = done, env.t
                if float(np.linalg.norm(_at(xy, s, stop) - here - err - mine)) < 1.0 and not over:
                    over, outcome = True, "success"
                elif env.t - since > PATIENCE_S and not over:
                    over, outcome = True, "no_progress"
            g = env._tsim.sim.snapshot()[0]
            pos = here + np.array(g.root_pos[:2])
            q = _at(xy, s, _nearest(xy, s, pos, at - 5.0, stop + 5.0))
            legs.append({"from_m": round(at, 1), "outcome": outcome, "time_s": round(env.t, 1), "path_m": round(env._path_len, 1),
                         "off_trail_m": round(float(np.linalg.norm(pos - q)), 2),
                         "longest_contact_s": round(env._contact_longest * env.cfg.action_period_s, 1)})
            if outcome == "success":
                p = getattr(driver, "loc", None)
                mine = np.array(p.s[:2]) if p is not None else np.array([v.x, v.y])
                err = err + mine - np.array(g.root_pos[:2])
                err *= min(1.0, 3.0 / max(1e-9, float(np.linalg.norm(err))))
                at, here, yaw = max(at + 1.0, _nearest(xy, s, pos, at, stop + 1.0)), pos, g.yaw
            else:  # a person carries it on and tells it where it is
                trip.help(pos, _nearest(xy, s, pos, at - 2.0, stop + 1.0), outcome)
                at = min(end, max(at, _nearest(xy, s, pos, at - 2.0, stop + 1.0)) + CARRY_M)
                here, err = _at(xy, s, at), np.zeros(2)
                ahead = _at(xy, s, at + 2.0) - here
                yaw = math.atan2(ahead[1], ahead[0])
        env.close()
    helps = [q for q in legs if q["outcome"] != "success"]
    return {"scenario": scenario, "day": k, "seed": base, "metres": round(end, 1), "helps": len(helps),
            "helps_per_km": round(1000.0 * len(helps) / end, 2), "hours": round(sum(q["time_s"] for q in legs) / 3600.0, 2),
            "median_off_trail_m": float(np.median([q["off_trail_m"] for q in legs])),
            "legs_leaning_on_an_obstacle": sum(q["longest_contact_s"] > LEANING_S for q in legs), "drive": "segmented", "route": route, "legs": legs,
            **trip.result()}


def _job(kw) -> dict:
    return run_day(**kw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--study", default="quail_ridge_trail_v1")
    ap.add_argument("--scenarios", default="nominal")
    ap.add_argument("--days", type=int, default=4)
    ap.add_argument("--first-day", type=int, default=0)
    ap.add_argument("--metres", type=float, help="only the first part of the route")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--out", default="runs/corridor")
    a = ap.parse_args(argv)
    from multiprocessing import get_context

    os.environ.setdefault("OMP_NUM_THREADS", "1")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    days = [dict(scenario=sc, k=k, study=a.study, metres=a.metres) for k in range(a.first_day, a.first_day + a.days) for sc in a.scenarios.split(",")]
    rows = []
    with get_context("spawn").Pool(min(a.jobs, len(days))) as pool, open(out / "days.jsonl", "w") as f:
        for r in pool.imap_unordered(_job, days, chunksize=1):
            rows.append(r)
            f.write(json.dumps(r) + "\n")
            f.flush()
            print(f"{r['scenario']} day {r['day']}: {r['helps']} helps in {r['metres']:.0f} m, {r['hours']} h", flush=True)
    total = {"note": "simulation only; conditional on the study's assumptions and this controller version"}
    for sc in a.scenarios.split(","):
        q = [r for r in rows if r["scenario"] == sc]
        total[sc] = {"days": len(q), "helps_per_km": round(1000.0 * sum(r["helps"] for r in q) / sum(r["metres"] for r in q), 2),
                     "days_without_help": sum(r["helps"] == 0 for r in q)}
    (out / "summary.json").write_text(json.dumps(total, indent=1) + "\n")
    print(json.dumps(total))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
