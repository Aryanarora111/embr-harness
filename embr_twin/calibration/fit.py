"""Find ground friction, wheel torque limit and wheel drag from drive logs, then test them on logs the fit never saw.

    python -m embr_twin.calibration.fit --practice                      # known values, simulated logs: does the method work?
    python -m embr_twin.calibration.fit --program                       # what to drive with the real rover, and how
    python -m embr_twin.calibration.fit --rover embr_01 --weighed KG --fit runs/a.parquet runs/b.parquet --check runs/c.parquet

Logs use the common format (logs/format.py). Each needs `slope_deg` and `heading_deg` (from straight up the slope, left is
positive) in its description, and starts with the rover standing still. Only wheel speed and turn rate are compared: both
are measured on board and do not drift.

The answer is only as good as the simulated contact between belt and ground. That the held-out drives fit too is the
evidence for it, and `--check` is therefore required. A practice run proves the method, not the rover.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, astuple
from pathlib import Path

import numpy as np

from embr_twin.calibration.drive import GYRO_NOISE, HZ, PROGRAM, WHEEL_NOISE, Drive, Values, requests, simulate
from embr_twin.checks.rover_traces import ramp
from embr_twin.rover.config import RoverConfig
from embr_twin.sim.terrain_sim import TerrainSim

BLOCK = 25  # ticks averaged into one number
SIGMA = {"wheel_v": 0.02, "gyro_z": 0.02}  # m/s, rad/s: how closely the simulator is expected to follow such a mean
START = Values(ground_friction=0.6, wheel_torque_nm=12.0, wheel_drag_nm=1.5)
LIMITS = Values(0.1, 1.0, 0.05), Values(1.3, 80.0, 15.0)
RADIUS, SMALLEST, SHRINK, ROUNDS, TRIES = 0.45, 0.12, 0.6, 10, 12  # relative size of the region searched, first and last, per round; most rounds; points a round
FINE = (0.15,)  # size of the last region, covered by FINE_TRIES points
FINE_TRIES = 24
MASS_TOLERANCE = 0.03  # of the mass; torque and drag come out wrong by about as much


def _means(x: np.ndarray) -> np.ndarray:
    n = len(x) // BLOCK * BLOCK
    return np.asarray(x[:n], float).reshape(-1, BLOCK).mean(axis=1)


def load(path: str | Path) -> dict:
    """A log as the fit wants it: 50 rows a second, with where it was driven."""
    from embr_twin.logs import format as fmt

    c, meta = fmt.read(Path(path))
    for k in ("slope_deg", "heading_deg"):
        if not isinstance(meta.get(k), (int, float)):
            raise ValueError(f"{path}: the description needs {k}")
    t = np.arange(c["t"][0], c["t"][-1], 1.0 / HZ)
    held = np.clip(np.searchsorted(c["t"], t + 1e-9, side="right") - 1, 0, None)  # a request holds until the next one
    ask = [c.get("allowed_v", c["request_v"]), c.get("allowed_w", c["request_w"])]  # what reached the drives
    return {"name": Path(path).name, "source": meta["source"], "slope_deg": meta["slope_deg"], "heading_deg": meta["heading_deg"],
            "asked": np.nan_to_num(np.column_stack([a[held] for a in ask])),
            **{k: np.interp(t, c["t"][np.isfinite(c[k])], c[k][np.isfinite(c[k])]) for k in SIGMA}}


def _print(log: dict) -> str:
    return hashlib.sha256(b"".join(np.round(log[k], 5).tobytes() for k in ("asked", *SIGMA))).hexdigest()


def preset_mass(rover: RoverConfig) -> float:
    ts = TerrainSim(ramp(0.0), rover=rover)
    return float(sum(ts.sim.model.body_mass[b] for b in ts._rover_bodies))


def weight_problem(preset_kg: float, weighed_kg: float) -> str | None:
    """The drives cannot show a wrong mass: a rover 15% heavier than its preset gives a torque and a drag 10% too low, and
    explains the held-out drives just as well. So the mass must come from a scale."""
    if abs(weighed_kg / preset_kg - 1.0) <= MASS_TOLERANCE:
        return None
    return f"the rover weighs {weighed_kg:g} kg and its preset {preset_kg:.1f} kg: put the weight into its measurement file and build the preset again"


def _miss(job) -> np.ndarray:
    rover, x, log = job
    sim = simulate(rover, Values(*x), log["asked"], log["slope_deg"], log["heading_deg"])
    return np.concatenate([(_means(sim[k]) - _means(log[k])) / s for k, s in SIGMA.items()])


def _terms(d: np.ndarray) -> np.ndarray:
    """1, the three offsets, and their six products: a curved model of any quantity around a point."""
    i, j = np.triu_indices(3)
    return np.column_stack([np.ones(len(d)), d, d[:, i] * d[:, j]])


def misfit(rover: RoverConfig, x: Values, logs: list[dict], run=map) -> float:
    """Root mean square miss in units of SIGMA: near or below 1 is as good as the simulator is expected to be."""
    r = np.concatenate(list(run(_miss, [(rover, astuple(x), q) for q in logs])))
    return float(np.sqrt(np.mean(r * r)))


def fit(rover: RoverConfig, logs: list[dict], check: list[dict], start: Values = START, workers: int | None = None) -> dict:
    """Search a region of the three values (as logarithms) that shrinks around the best point.

    Belt contacts make the misfit rough on a small scale, so slopes from tiny steps mislead. Each round instead lays a
    straight model through the misses of a dozen points spread over the region, and tries where that model is smallest.
    The last round uses more points and a curved model, and its minimum is the answer, not the luckiest single point.
    """
    if not logs or not check:
        raise ValueError("give logs to fit and other logs to check with")
    if {_print(q) for q in logs} & {_print(q) for q in check}:
        raise ValueError("a log is used both to fit and to check")
    lo, hi = (np.log(astuple(q)) for q in LIMITS)
    with ProcessPoolExecutor(workers) as pool:
        def miss(points: list[np.ndarray]) -> list[np.ndarray]:
            got = list(pool.map(_miss, [(rover, tuple(np.exp(p)), q) for p in points for q in logs]))
            return [np.concatenate(got[i * len(logs):(i + 1) * len(logs)]) for i in range(len(points))]

        rng, radius = np.random.default_rng(0), RADIUS
        z = np.log(astuple(start))
        seen = list(zip([z], miss([z])))
        for _ in range(ROUNDS):
            centre = z
            new = [np.clip(z + radius * q, lo, hi) for q in rng.uniform(-1.0, 1.0, (TRIES, 3))]
            seen += zip(new, miss(new))
            for _ in range(2):  # the second time with the first answer in hand
                near = sorted(seen, key=lambda q: np.abs(q[0] - z).max())[:TRIES + 4]
                X = np.column_stack([np.ones(len(near)), [q[0] - z for q in near]])
                J = np.linalg.lstsq(X, np.array([q[1] for q in near]), rcond=None)[0]
                step = np.linalg.lstsq(J[1:].T, -J[0], rcond=None)[0]
                p = np.clip(z + np.clip(step, -radius, radius), lo, hi)
                seen += zip([p], miss([p]))
                z, r = min(seen, key=lambda q: q[1] @ q[1])
            if np.abs(z - centre).max() < 0.5 * radius:  # else the answer may lie outside: look around the new point first
                radius *= SHRINK
            if radius < SMALLEST:
                break
        for radius in FINE:
            P = [np.clip(z + radius * q, lo, hi) for q in rng.uniform(-1.0, 1.0, (FINE_TRIES, 3))]
            model = np.linalg.lstsq(_terms(np.array(P) - z), np.array(miss(P)), rcond=None)[0]
            d = np.zeros(3)
            for _ in range(20):
                here = (_terms(d[None]) @ model)[0]
                J = np.array([(_terms((d + 1e-4 * e)[None]) @ model)[0] - here for e in np.eye(3)]) / 1e-4
                d = np.clip(d + np.linalg.lstsq(J.T, -here, rcond=None)[0], -1.2 * radius, 1.2 * radius)
            z = np.clip(z + d, lo, hi)
        A, r = J @ J.T, miss([z])[0]
        x = Values(*map(float, np.exp(z)))
        spread = np.sqrt(np.diag(np.linalg.inv(A + 1e-9 * np.eye(3)))) * max(1.0, math.sqrt(r @ r / len(r)))
        out = {"values": asdict(x), "uncertainty": {k: round(float(v * max(0.03, 2.0 * s)), 4) for (k, v), s in zip(asdict(x).items(), spread)},
               "fit_logs": [q["name"] for q in logs], "check_logs": [q["name"] for q in check],
               "misfit_on_fit_logs": round(misfit(rover, x, logs, pool.map), 3), "misfit_on_check_logs": round(misfit(rover, x, check, pool.map), 3),
               "misfit_on_check_logs_before": round(misfit(rover, start, check, pool.map), 3),
               "source": sorted({q["source"] for q in (*logs, *check)})}
    at_limit = [k for k, v, a, b in zip(asdict(x), np.log(astuple(x)), lo, hi) if min(v - a, b - v) < 0.01]
    out["trust"] = ("no: at the edge of what is possible: " + ", ".join(at_limit) if at_limit else
                    "no: the held-out drives are not explained" if out["misfit_on_check_logs"] > 2.0 else "yes")
    return out


CHECK_DRIVES = (  # other drives than the ones fitted
    Drive("check_level", 0.0, 0.0, ((0, 0, 1), (1, 0, 2), (0, .7, 5), (1, -.8, 4), (0, 0, 2))),
    Drive("check_slope", 8.0, -60.0, ((0, 0, 1), (1, .3, 5), (0, -.8, 5), (0, 0, 2))),
)


def practice(truth: Values, rover_name: str = "embr_estimated", seed: int = 0, workers: int | None = None) -> dict:
    """Hide known values in simulated logs with sensor noise and look for them."""
    rover = RoverConfig.load(rover_name)
    top = rover.param_overrides()

    def logs(drives, first):
        out = []
        for i, d in enumerate(drives):
            asked = requests(d, top["max_vx"], top["max_wz"])
            q = simulate(rover, truth, asked, d.slope_deg, d.heading_deg, noise_seed=first + i)
            out.append({"name": d.name, "source": "simulation", "slope_deg": d.slope_deg, "heading_deg": d.heading_deg, "asked": asked, **{k: q[k] for k in SIGMA}})
        return out

    res = fit(rover, logs(PROGRAM, 100 * seed), logs(CHECK_DRIVES, 100 * seed + 50), workers=workers)
    res["truth"] = asdict(truth)
    res["relative_error"] = {k: round(abs(res["values"][k] / v - 1.0), 4) for k, v in asdict(truth).items()}
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--practice", action="store_true")
    ap.add_argument("--program", action="store_true")
    ap.add_argument("--rover", default="embr_estimated", help="preset name; build it from the measured mass first")
    ap.add_argument("--weighed", type=float, metavar="KG", help="what the assembled rover weighed on a scale; required with logs")
    ap.add_argument("--fit", nargs="+", default=[])
    ap.add_argument("--check", nargs="+", default=[])
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if a.program:
        for d in (*PROGRAM, *CHECK_DRIVES):
            print(f"{d.name}: slope {d.slope_deg:g} deg, heading {d.heading_deg:g} deg from straight up")
            for v, w, s in d.steps:
                print(f"    {s:g} s  forward {100 * v:+.0f}%  turn {100 * w:+.0f}%")
        return 0
    if a.practice:
        res = practice(Values(0.48, 15.0, 2.2))
    else:
        if not a.fit or not a.check:
            ap.error("--fit and --check both need logs")
        if not a.weighed or a.weighed <= 0:
            ap.error("--weighed KG is needed: the drives cannot show a wrong mass, so weigh the rover first")
        rover = RoverConfig.load(a.rover)
        if problem := weight_problem(preset_mass(rover), a.weighed):
            ap.error(problem)
        res = fit(rover, [load(p) for p in a.fit], [load(p) for p in a.check])
    print(json.dumps(res, indent=1))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(res, indent=1) + "\n")
    return 0 if res["trust"] == "yes" else 1


if __name__ == "__main__":
    raise SystemExit(main())
