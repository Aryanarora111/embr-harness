"""Numbers for gate G_montecarlo: one real campaign, its bookkeeping recomputed by other means, and its failure paths.

The odds themselves are not judged here. The gate asks whether the engine counts, repeats, stops and reports honestly.
"""
from __future__ import annotations

import collections
import json
import multiprocessing as mp
import tempfile
import time
from pathlib import Path
from statistics import NormalDist

import numpy as np

from embr_twin import montecarlo
from embr_twin.forecast import runner
from embr_twin.forecast.analysis import odds
from embr_twin.forecast.study import Study

STUDY, DRAWS = "quail_ridge_v1", 13  # times 8 scenarios: 104 drives
REPEATED = 8  # cases run a second time in new processes


def wilson_by_roots(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """The Wilson interval from its definition: the p at which the observed share is exactly z standard errors away."""
    z2, q = NormalDist().inv_cdf(0.5 + level / 2) ** 2 / n, k / n
    lo, hi = sorted(np.roots([1 + z2, -(2 * q + z2), q * q]).real)
    return max(0.0, float(lo)), min(1.0, float(hi))


def wilson_error(rows: list[dict]) -> float:
    """Largest gap between the intervals the engine reports and the ones from the definition: every scenario, and the extremes."""
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r["scenario"]].append(r)
    fixed = [[{"outcome": "success" if i < k else "timeout"} for i in range(n)] for k, n in ((0, 7), (7, 7), (1, 200), (83, 100), (999, 1000))]
    worst = 0.0
    for g in [*groups.values(), rows, *fixed]:
        s = montecarlo.summarise(g)
        for k, ci in [(s["success"], s["success_ci95_wilson"]), *((e["count"], e["ci95_wilson"]) for e in s["event_probability"].values())]:
            worst = max(worst, *np.abs(np.subtract(ci, wilson_by_roots(k, len(g)))))
    return float(worst)


def unsupported_numbers(file: Path, rows: list[dict]) -> int:
    """Reported counts and shares that the raw episode file does not back up, plus episodes that appear twice."""
    raw = [json.loads(line) for line in file.read_text().splitlines()]
    wrong = len(raw) - len({(r["scenario"], r["draw"], r["episode"]) for r in raw})
    wrong += len(raw) != len(rows)
    for sc in sorted({r["scenario"] for r in raw}):
        mine = [r for r in raw if r["scenario"] == sc and r["outcome"] not in ("sim_error", "bad_start")]
        o = odds([r for r in rows if r["scenario"] == sc])
        ends = collections.Counter(r["outcome"] for r in mine)
        wrong += o["counted"] != len(mine)
        wrong += o["success_count"] != ends["success"]
        wrong += sum(abs(share - ends[e] / len(mine)) > 1e-12 for e, share in o["ends"].items()) + (set(o["ends"]) != set(ends))
        wrong += sum(o["events"][e]["count"] != sum(bool(r[e]) for r in mine) for e in o["events"])
    return int(wrong)


def _again(job: dict) -> dict:
    return runner._run_case(job)


def differences_on_rerun(rows: list[dict], study: Study) -> int:
    """Run some cases again in new processes; every field except the wall clock must be bit for bit the same."""
    pick = rows[:: max(1, len(rows) // REPEATED)][:REPEATED]
    jobs = [{"study": study.spec, "task": "drive", "policy": "planner", "scenario": r["scenario"], "draw": r["draw"], "episode": r["episode"]} for r in pick]
    with mp.get_context("spawn").Pool(min(len(jobs), mp.cpu_count() or 1), maxtasksperchild=1) as pool:
        new = pool.map(_again, jobs, chunksize=1)
    plain = lambda r: {k: v for k, v in json.loads(json.dumps(r, default=float)).items() if k != "wall_s"}  # noqa: E731
    return sum(plain(a) != plain(b) for a, b in zip(pick, new))


def broken_episode(study: Study) -> dict:
    """One episode whose simulator cannot start, among good ones: it must show up as what it is and stay out of the odds."""
    job = {"study": study.spec, "task": "drive", "policy": "no_such_policy_file", "scenario": study.scenarios[0], "draw": 0, "episode": 0}
    row = runner._run_case(job)
    good = [{**row, "outcome": "success", "error": None, "episode": i + 1, "time_s": 10.0} for i in range(3)]
    o = odds([row, *good])
    return {"outcome": row["outcome"], "says_why": "no_such_policy_file" in row.get("error", ""), "void": o["void"]["sim_error"],
            "counted": o["counted"], "success_count": o["success_count"]}


def cancel(wait_s: float = 240.0) -> dict:
    """Stop a dashboard campaign after its first results, through the same HTTP calls the page uses."""
    from embr_twin.checks.app_server import AppServer

    with AppServer() as srv:
        jid = srv.post("/api/campaigns", {"scenario": "quail-drive", "controllers": ["baseline"], "n": 50, "seed_base": 3_000_000})["id"]
        end = time.monotonic() + wait_s
        see = lambda: srv.get(f"/api/campaigns/{jid}")  # noqa: E731
        while see()["results"][0]["finished"]["value"] < 1 and time.monotonic() < end:
            time.sleep(0.2)
        t0 = time.monotonic()
        srv.post(f"/api/campaigns/{jid}/cancel")
        while see()["state"] not in ("cancelled", "done", "failed", "interrupted") and time.monotonic() < end:
            time.sleep(0.1)
        took = time.monotonic() - t0
        at_stop = see()["results"][0]
        time.sleep(3.0)
        later = see()
        kept = later["results"][0]
        return {"state": later["state"], "requested": kept["requested"]["value"], "finished": kept["finished"]["value"], "stopped_after_s": took,
                "went_on_after": kept["finished"]["value"] != at_stop["finished"]["value"],
                "rate_uses_finished_only": sum(o["count"]["value"] for o in kept["outcomes"]) == kept["finished"]["value"] == len(kept["seeds"])}


def measure() -> dict:
    study = Study.load(STUDY)
    with tempfile.TemporaryDirectory() as tmp:
        for _ in runner.run(study, Path(tmp), draws=DRAWS, episodes=1, workers=mp.cpu_count()):
            pass
        rows = runner.read_rows(Path(tmp))
        fake = unsupported_numbers(Path(tmp) / "episodes.jsonl", rows)
    done = [r for r in rows if r["outcome"] != "sim_error"]
    broken, stopped, differ = broken_episode(study), cancel(), differences_on_rerun(rows, study)
    return {"completed_runs": len(done), "deterministic_rerun": differ == 0, "wilson_abs_err_vs_reference": wilson_error(done),
            "infrastructure_failures_reported": broken["outcome"] == "sim_error" and broken["says_why"] and (broken["void"], broken["counted"], broken["success_count"]) == (1, 3, 3),
            "cancel_ok": stopped["state"] == "cancelled" and 1 <= stopped["finished"] < stopped["requested"] and not stopped["went_on_after"] and stopped["rate_uses_finished_only"],
            "fake_metric_count": fake,
            "details": {"study": STUDY, "scenarios": study.scenarios, "simulator_errors": len(rows) - len(done), "repeated_cases": REPEATED, "repeated_cases_that_differ": differ,
                        "outcomes": dict(collections.Counter(r["outcome"] for r in rows)), "broken_episode": broken, "cancel": stopped}}
