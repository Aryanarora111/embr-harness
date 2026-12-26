"""Drive a whole mapped route, Upper Cascades to Quail Ridge, and count how often a person would have to help.

    python -m embr_twin.eval.corridor --days 4 --out runs/corridor
    python -m embr_twin.eval.corridor --days 4 --scenarios nominal,slippery --metres 300

A "day" is one draw of a forecast study: one rover build, one weather, one set of sensor errors, one world for the whole
way. The simulator holds one 80 m patch of ground at a time. Before the rover gets near its edge the patch moves on under
it: ground, trees, rocks and logs that both patches share stay (scene/rolling.py), and the driver keeps its route memory,
its position filter with the error it had, and its clock. Tipping over, or no metre of progress along the trail in
`PATIENCE_S`, counts as one help: the rover is put on the trail `CARRY_M` or a little more past the point where it gave up,
is told where it is and starts afresh.

What this leaves out: the battery is not modelled, the rover stands still for a moment when the patch moves on, and a
driver that cannot carry its memory over (a learned one) starts afresh there; its rows say `"drive": "segmented"`.

Each line of `days.jsonl` is a day: `legs` are the stretches from one help to the next, `helps` counts, `help_places` says where, `track` has a row every `EVERY_S` (TRACK), and
`obstacles` lists what came within `NEAR_M` of the rover. Positions are EPSG:2955 metres.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from embr_twin.eval.mission import LEANING_S

CARRY_M = 3.0  # along the trail
AHEAD_M = 7.0  # the rover is sent to a point this far ahead on the trail
MOVE_M, MOVE_LATEST_M = 20.0, 30.0  # the patch moves on when the rover is this far from its middle; the second even if it leans on something
PATIENCE_S = 120.0
NEAR_M = 10.0
EVERY_S = 2.0
TRACK = ["t", "E", "N", "yaw", "E_believed", "N_believed", "leg"]  # leg: which world, for the dashboard; one drive has one
TERRAIN = "hrdem1m"  # the whole 1 m model: the smaller cut that the studies use ends beside the first 220 m of the trail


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


class _Day:
    """One rover, one world, one clock, over many patches."""

    def __init__(self, scenario: str, k: int, study: str, xy: np.ndarray, policy: str, folder: str) -> None:
        from embr_twin.forecast.study import Study
        from embr_twin.forecast.tasks import _dem, _files
        from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
        from embr_twin.rl.evaluate import load_policy
        from embr_twin.scene.rolling import RollingWorld

        st = Study.load(study)
        self.seed, self.xy, self.s = st.seed(k, 0), xy, _along(xy)
        rover, prior = _files(folder, {"draw": st.draw(scenario, k)})
        self.env = QuailRidgeNavEnv(EnvConfig(rover=rover, scene_prior=prior, max_episode_s=math.inf), dem=_dem(TERRAIN))
        self.world = self.env.prior = RollingWorld(self.env.prior, xy, seed=self.seed)
        self.driver, self.origin, self.middle = load_policy(policy), xy[0].copy(), xy[0].copy()
        self.drive = "continuous" if hasattr(self.driver, "moved") else "segmented"
        self.t0 = self.path_m = self.leaned = 0.0
        self.patches, self.near = 0, {}
        self._leg, self._booked = (0.0, 0.0), True

    # ---- patches ---------------------------------------------------------------------------
    def _patch(self, pos: np.ndarray, yaw: float) -> bool:
        from embr_twin.scene.rolling import GRID_M

        self.middle = self.origin + GRID_M * np.round((pos - self.origin) / GRID_M)
        goal = _at(self.xy, self.s, _nearest(self.xy, self.s, pos, 0.0, self.s[-1]) + 28.0) - self.middle
        self.env.reset(seed=self.seed + self.patches, options={"centre": tuple(self.middle), "goal": tuple(goal), "yaw": yaw, "spawn": tuple(pos - self.middle)})
        self.env.goal = np.array([1e3, 1e3])  # the environment ends an episode at the true goal, which the rover cannot know
        self._booked = False
        self.patches, self.zero = self.patches + 1, self.env._sens.sim_time  # settling takes no time of the day
        return self.env.start.valid

    def _close(self) -> None:
        """Book what this patch adds to the day, and leave the loose rocks where they are now."""
        if self._booked:
            return
        env = self.env
        self.t0, self.path_m, self._booked = self.t, self.path_m + env._path_len, True
        self.leaned = max(self.leaned, env._contact_longest * env.cfg.action_period_s)
        d, loose = env._tsim.sim.data, {}
        for i in range(len(self.world.scene.rocks)):
            if env._tsim.is_free(f"obs_rock{i}"):
                loose[i] = tuple(map(float, d.body(f"obs_rock{i}").xpos[:2]))
        self.world.rocks_moved(loose)

    def leg_facts(self) -> tuple[float, float, float]:
        """Time, metres driven and longest lean since the last call."""
        self._close()
        t, path, lean = self.t0 - self._leg[0], self.path_m - self._leg[1], self.leaned
        self._leg, self.leaned = (self.t0, self.path_m), 0.0
        return t, path, lean

    def put(self, at: float) -> float:
        """A person sets the rover on the trail, there or as little further on as it can stand, and tells it where it is."""
        from embr_twin.autonomy.view import start_episode

        self._close()
        for at in np.arange(at, at + 10.0, 1.0):
            here, ahead = _at(self.xy, self.s, at), _at(self.xy, self.s, at + 1.0) - _at(self.xy, self.s, at - 1.0)
            if self._patch(here, math.atan2(ahead[1], ahead[0])):
                break
        start_episode(self.driver)
        return float(at)

    def _move_on(self) -> bool:
        """The next patch, with the rover standing where it is and knowing what it knew. False: it cannot stand there."""
        from embr_twin.autonomy.view import start_episode

        env, old, g, fix = self.env, self.middle, self.truth, self.view().gnss_fix
        self._close()
        est, gnss, odo, credit = env.estimator, env.gnss, env._odom_total, env.supervisor.reverse_credit_m
        ok = self._patch(old + g.root_pos[:2], g.yaw)
        d = self.middle - old
        for name in ("yaw", "var", "odom_x", "odom_y"):
            setattr(env.estimator, name, getattr(est, name))
        env.estimator.x, env.estimator.y = est.x - d[0], est.y - d[1]
        env._odom_total, env.supervisor.reverse_credit_m, env.gnss = odo, credit, gnss
        gnss.start(env._sens.sim_time)
        env._fix = None if fix is None else dataclasses.replace(fix, t=fix.t - self.t0 + self.zero, x=fix.x - d[0], y=fix.y - d[1])
        if self.drive == "continuous":
            self.driver.moved(*d)
        else:
            start_episode(self.driver)
        return ok

    # ---- state -----------------------------------------------------------------------------
    @property
    def truth(self):
        return self.env._tsim.sim.snapshot()[0]

    @property
    def t(self) -> float:
        return self.t0 if self._booked else self.t0 + self.env.t

    @property
    def position(self) -> np.ndarray:
        return self.middle + self.truth.root_pos[:2]

    def believed(self, v) -> np.ndarray:
        loc = getattr(self.driver, "loc", None)
        return self.middle + (loc.s[:2] if loc is not None and loc.started else (v.x, v.y))

    def view(self):
        v = self.env.view()
        late = self.t0 - self.zero
        fix = v.gnss_fix and dataclasses.replace(v.gnss_fix, t=v.gnss_fix.t + late)
        return dataclasses.replace(v, t=v.t + late, gnss_fix=fix)

    def step(self, aim: np.ndarray) -> str | None:
        """One command towards `aim`. Says how it ended, if it did."""
        from embr_twin.sim.reset import MAX_BELLY_SHARE, belly_share

        v = self.view()
        *_, info = self.env.step(np.asarray(self.driver.act(v, goal=tuple(aim - self.middle)), dtype=np.float32))
        if info["outcome"]:
            return info["outcome"]
        far = float(np.abs(self.truth.root_pos[:2]).max())
        free = far > MOVE_M and not info["obstacle_contacts"] and belly_share(self.env._tsim) <= MAX_BELLY_SHARE
        if (free or far > MOVE_LATEST_M) and not self._move_on():
            return "bad_start"
        return None

    def look(self) -> None:
        """Note the obstacles near the rover, for the record only."""
        x, y = self.truth.root_pos[:2]
        for kind, o in self.world.objects():
            if o.uid not in self.near and math.hypot(o.x - x, o.y - y) < NEAR_M + (0.5 * o.length if kind == "log" else 0.0):
                size = {"tree": lambda: {"size": o.dbh}, "rock": lambda: {"size": o.rx + o.ry, "loose": o.free},
                        "log": lambda: {"size": 2 * o.radius, "length": o.length, "yaw": o.yaw}}[kind]()
                self.near[o.uid] = {"kind": kind, "E": o.x + self.middle[0], "N": o.y + self.middle[1], "leg": 0, **size}


def _commit() -> str | None:
    try:
        q = subprocess.run(["git", "describe", "--always", "--dirty", "--abbrev=12"], capture_output=True, text=True, cwd=Path(__file__).parent, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return q.stdout.strip()


def run_day(scenario: str, k: int, study: str = "quail_ridge_trail_v1", route: str = "pine_trail", metres: float | None = None,
            policy: str = "planner") -> dict:
    from embr_twin.geo.paths import Paths

    xy = np.asarray(Paths.load("quail_ridge").route(route), float)
    s = _along(xy)
    end = min(s[-1], metres or math.inf)
    helps, legs, track, off = [], [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        day = _Day(scenario, k, study, xy, policy, tmp)
        done = far = start = day.put(0.0)

        def finish(how: str) -> None:
            t, path, lean = day.leg_facts()
            legs.append({"from_m": round(start, 1), "outcome": how, "time_s": round(t, 1), "path_m": round(path, 1),
                         "off_trail_m": round(off[-1], 2), "longest_contact_s": round(lean, 1)})

        since, outcome = 0.0, None if day.env.start.valid else "bad_start"
        while len(helps) < 200:
            if outcome is None:
                mine = day.believed(day.env.view())
                done = max(done, _nearest(xy, s, mine, done - 2.0, done + 4.0))
                if done > far + 1.0:
                    far, since = done, day.t
                if float(np.linalg.norm(_at(xy, s, end) - mine)) < 1.0:
                    finish("success")
                    break
                outcome = day.step(_at(xy, s, min(end, done + AHEAD_M)))
                if day.t - since > PATIENCE_S:
                    outcome = outcome or "no_progress"
            if len(track) * EVERY_S <= day.t or outcome:
                (e, n), (eb, nb) = day.position, day.believed(day.env.view())
                track.append([round(float(q), 2) for q in (day.t, e, n, day.truth.yaw, eb, nb)] + [0])
                off.append(float(np.linalg.norm(_at(xy, s, _nearest(xy, s, (e, n), done - 15.0, done + 15.0)) - (e, n))))
                day.look()
            if outcome:
                e, n = day.position
                along = _nearest(xy, s, (e, n), done - 15.0, min(end, done + 5.0))
                helps.append({"t": round(day.t, 1), "E": round(float(e), 2), "N": round(float(n), 2), "along_m": round(along, 1), "outcome": outcome})
                finish(outcome)
                if along + CARRY_M > end - 1.0:
                    break
                done = far = start = day.put(along + CARRY_M)
                since, outcome = day.t, None if day.env.start.valid else "bad_start"
        day.env.close()
    return {"scenario": scenario, "day": k, "seed": day.seed, "study": study, "route": route, "terrain": TERRAIN, "controller": policy,
            "code": _commit(), "drive": day.drive, "metres": round(end, 1), "helps": len(helps),
            "helps_per_km": round(1000.0 * len(helps) / end, 2), "hours": round(day.t0 / 3600.0, 2), "path_m": round(day.path_m, 1),
            "patches": day.patches, "median_off_trail_m": round(float(np.median(off)), 2),
            "legs_leaning_on_an_obstacle": sum(q["longest_contact_s"] > LEANING_S for q in legs), "legs": legs, "help_places": helps, "track_columns": TRACK, "track": track,
            "obstacles": [{q: round(float(w), 2) if isinstance(w, float) else w for q, w in o.items()} for o in day.near.values()]}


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
