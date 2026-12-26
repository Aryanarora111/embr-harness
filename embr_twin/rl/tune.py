"""Let the simulator tune the planner's own settings, instead of training a network beside it.

    python -m embr_twin.rl.tune --out runs/tune/a --pairs 300            # try changes, propose settings
    python -m embr_twin.rl.tune --out runs/tune/a --check 300            # planner against proposal on fresh worlds
    python -m embr_twin.rl.exam --policy planner:runs/tune/a/proposal.json --draws 8    # the usual exam

How it learns (the "evolution strategies" estimate with mirrored samples): every pair of drives uses one world and one random
direction in the space of settings, once forwards and once backwards. The difference between the two drives belongs to the
settings, because rover, ground and noise seeds are the same. A regression over all pairs gives the effect of each setting
with its uncertainty, so each drive informs every setting. Effects that are not clearly more than noise stay at the
hand-set value. Settings steer an ordinary planner, so the result is a dozen readable numbers that run anywhere.

Stopped runs continue with the same command. `check` is what counts: the search itself always looks good on its own drives.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from embr_harness.reference.stats import wilson
from embr_twin.autonomy.planner import PlannerSettings
from embr_twin.forecast import runner
from embr_twin.forecast.study import Study

SEARCH_SEEDS, CHECK_SEEDS = 210_000_000, 220_000_000  # inside the practice range, never used by an exam
# One step of each setting: large enough to matter, small enough to stay sensible. DESIGN.
STEP = {"clearance_m": 0.06, "wide_berth_m": 0.3, "berth_cost": 2.5, "max_slope_deg": 4.0, "slope_cost": 2.5, "turn_rate": 0.15,
        "slow_turn_rate": 0.6, "turn_above": 0.25, "trim_above": 0.1, "trim_gain": 0.4, "back_off_m": 0.25, "keep_route": 0.15,
        "grip": 0.08, "grip_cost": 10.0, "crest_cost": 3.0}
LIMITS = {"clearance_m": (0.5, 0.8), "wide_berth_m": (0.8, 2.5), "berth_cost": (0.0, 15.0), "max_slope_deg": (18.0, 35.0),
          "slope_cost": (0.0, 15.0), "turn_rate": (0.2, 1.2), "slow_turn_rate": (0.8, 3.5), "turn_above": (0.3, 1.4),
          "trim_above": (0.07, 0.6), "trim_gain": (0.4, 3.0), "back_off_m": (0.2, 1.5), "keep_route": (1.0, 2.0),
          "grip": (0.3, 0.9), "grip_cost": (0.0, 60.0), "crest_cost": (0.0, 30.0)}
NAMES = list(STEP)  # `shuttle_below` switches a behaviour on, so it is compared with `--check`, not stepped
SKIP = ("weak_drive",)  # no driver has ever arrived with these motors, so it cannot tell settings apart


def moved(base: PlannerSettings, steps) -> PlannerSettings:
    """`base` changed by so many steps in each of NAMES, kept inside LIMITS."""
    new = {n: float(np.clip(getattr(base, n) + STEP[n] * z, *LIMITS[n])) for n, z in zip(NAMES, steps)}
    return PlannerSettings(**{**asdict(base), **new})


def score(row: dict[str, Any]) -> float:
    """1 for arriving, a little less when slow; without arriving, a small credit for the way covered."""
    if row["outcome"] == "success":
        return 1.0 - 0.2 * row["time_s"] / 150.0
    return 0.3 * max(0.0, 1.0 - row["left_m"] / row["place"]["leg_m"]) if row.get("place") else 0.0


def _drive(job: dict[str, Any]) -> dict[str, Any]:
    study = Study(job["study"])
    row = runner._run_case({**job, "task": "drive", "episode": 0})
    return {**row, "key": job["key"], "steps": job["steps"], "seed_base": study.spec["seed_base"]}


def _save(path: Path, settings: PlannerSettings, **more: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"settings": asdict(settings), **more}, indent=1) + "\n")
    return f"planner:{path}"


def _run(jobs: list[dict], log: Path, workers: int | None) -> Iterator[dict]:
    """Drive what is missing in `log`, then yield every row that was asked for."""
    rows = {r["key"]: r for r in map(json.loads, log.read_text().splitlines())} if log.exists() else {}
    todo = [j for j in jobs if j["key"] not in rows]
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    if todo:
        t0 = time.time()
        with mp.get_context("spawn").Pool(min(workers or max(1, (mp.cpu_count() or 2) - 1), len(todo))) as pool, open(log, "a") as fh:
            for n, row in enumerate(pool.imap_unordered(_drive, todo, chunksize=1), 1):
                rows[row["key"]] = row
                fh.write(json.dumps(row, default=float) + "\n")
                fh.flush()
                if n % 50 == 0:
                    print(f"[embr-tune] {n} of {len(todo)} drives, {(time.time() - t0) / 60:.0f} min", flush=True)
    yield from (rows[j["key"]] for j in jobs)


def _manifest(out: Path, study: Study, name: str = "manifest.json") -> None:
    """One folder, one version of code, study and starting point."""
    want = {"study": study.spec, "code_sha256": runner.code_hash(), "from": asdict(PlannerSettings()), "step": STEP}
    f = out / name
    out.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_text(json.dumps(want, indent=1) + "\n")
    elif json.loads(f.read_text()) != json.loads(json.dumps(want)):
        raise ValueError(f"{out} was made with other code or another study; use a new folder")


def _study(name: str, seed_base: int) -> tuple[Study, list[str]]:
    study = Study({**Study.load(name).spec, "seed_base": seed_base})
    return study, [s for s in study.scenarios if s not in SKIP]


def effects(diff: np.ndarray, steps: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Score gained per step of each setting, and its standard error. diff = score(+z) - score(-z) = 2 z.effect + noise."""
    x = 2.0 * steps
    inverse = np.linalg.inv(x.T @ x)
    b = inverse @ x.T @ diff
    rest = diff - x @ b
    return b, np.sqrt(np.diag(inverse) * float(rest @ rest) / max(1, len(diff) - x.shape[1]))


def search(out: Path, study_name: str, pairs: int, workers: int | None, sure: float = 1.0) -> dict[str, Any]:
    study, scenarios = _study(study_name, SEARCH_SEEDS)
    _manifest(out, study)
    base, jobs, z = PlannerSettings(), [], []
    for k in range(pairs):
        # Every direction moves every setting by plus or minus one step, so no drive is spent near the start.
        z.append(np.random.default_rng([7, k]).choice([-1.0, 1.0], len(NAMES)))
        for sign in (1, -1):
            f = out / "tried" / f"{k}{'+' if sign > 0 else '-'}.json"
            jobs.append({"study": study.spec, "scenario": scenarios[k % len(scenarios)], "draw": k, "key": f.stem,
                         "steps": (sign * z[-1]).tolist(), "policy": _save(f, moved(base, sign * z[-1]))})
    rows = list(_run(jobs, out / "search.jsonl", workers))
    good = [i for i in range(pairs) if "sim_error" not in (rows[2 * i]["outcome"], rows[2 * i + 1]["outcome"])]
    diff = np.array([score(rows[2 * i]) - score(rows[2 * i + 1]) for i in good])
    gain, se = effects(diff, np.array([z[i] for i in good]))
    # Go one step along each effect that stands out of the noise, two where it is very clear.
    t = gain / se
    go = np.where(np.abs(t) >= sure, np.sign(t) * np.where(np.abs(t) >= 2.5, 2.0, 1.0), 0.0)
    new = moved(base, go)
    res = {"pairs": len(good), "arrived": sum(r["outcome"] == "success" for r in rows), "drives": len(rows),
           "sim_errors": sum(r["outcome"] == "sim_error" for r in rows),
           "effects": {n: {"gain_per_step": float(g), "se": float(s), "go": float(d)} for n, g, s, d in zip(NAMES, gain, se, go)}}
    _save(out / "proposal.json", new, status="PROPOSED by rl/tune.py from simulated drives, not checked", search=res)
    return res


def check(out: Path, study_name: str, pairs: int, workers: int | None, settings: list[Path] | None = None,
          seeds: int = CHECK_SEEDS) -> dict[str, Any]:
    """The hand-set planner and one or more changed ones, all on the same fresh worlds."""
    study, scenarios = _study(study_name, seeds)
    _manifest(out, study, "check_manifest.json")
    drivers = {"planner": "planner", **{runner._files_hash([f])[:8]: f"planner:{f}" for f in settings or [out / "proposal.json"]}}
    jobs = [{"study": study.spec, "scenario": scenarios[k % len(scenarios)], "draw": k, "key": f"{who}/{k}", "steps": None, "policy": p}
            for k in range(pairs) for who, p in drivers.items()]
    rows = list(_run(jobs, out / "check.jsonl", workers))
    good = [k for k in range(pairs) if all(r["outcome"] != "sim_error" for r in rows[k * len(drivers): (k + 1) * len(drivers)])]
    arrived = {who: [rows[k * len(drivers) + i]["outcome"] == "success" for k in good] for i, who in enumerate(drivers)}
    return {"worlds": len(good), "sim_errors": pairs - len(good),
            "results": {p: compare(arrived["planner"], arrived[who]) for who, p in drivers.items() if who != "planner"}}


def compare(a: list[bool], b: list[bool], seed: int = 0) -> dict[str, Any]:
    """Arrivals of the planner (a) and the tuned planner (b), one pair per world, with a bootstrap interval of the difference."""
    d = np.array(b, float) - np.array(a, float)
    boot = np.random.default_rng(seed).choice(d, (4000, len(d))).mean(1)
    return {"pairs": len(d), "planner": sum(a), "tuned": sum(b), "won": int((d > 0).sum()), "lost": int((d < 0).sum()),
            "gain": float(d.mean()), "ci90": [float(q) for q in np.quantile(boot, [0.05, 0.95])],
            "tuned_ci95": [float(v) for v in wilson(sum(b), len(b))]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("runs/tune/a"))
    ap.add_argument("--study", default="rover_readiness_v1")
    ap.add_argument("--pairs", type=int, help="search with this many pairs of drives")
    ap.add_argument("--check", type=int, help="compare on this many fresh worlds")
    ap.add_argument("--settings", type=Path, nargs="+", help="check these settings files instead of the proposal")
    ap.add_argument("--check-seeds", type=int, default=CHECK_SEEDS, help="first world of the check; take a range nobody has used")
    ap.add_argument("--sure", type=float, default=1.0, help="effect / standard error needed to change a setting")
    ap.add_argument("--workers", type=int)
    a = ap.parse_args(argv)
    if not (a.pairs or a.check):
        ap.error("give --pairs, --check or both")
    if a.pairs:
        print(json.dumps(search(a.out, a.study, a.pairs, a.workers, a.sure), indent=1))
    if a.check:
        res = check(a.out, a.study, a.check, a.workers, a.settings, a.check_seeds)
        (a.out / "check.json").write_text(json.dumps(res, indent=1) + "\n")
        print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
