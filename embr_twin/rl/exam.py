"""Examine a driving controller on rovers and places it has not seen, and compare with fixed targets.

    python -m embr_twin.rl.exam --policy runs/rl/ppo_a --out runs/exam/ppo_a          # with the planner beside it
    python -m embr_twin.rl.exam --policy planner --draws 30
    python -m embr_twin.rl.exam --policy policy:quail_ridge_ppo_v1 --seed-base 8200000 --draws 40   # a final claim

The targets file (rl/targets/*.json) names the study and what counts as good enough, scenario group by
scenario group. A stopped exam continues when it is started again. A target is `met` only with
enough episodes; the interval beside each number shows how sure it is. Exit code 1 with --strict when
a target is not met. Not a gate: only the harness can mark anything VERIFIED.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from embr_harness.reference.stats import wilson
from embr_twin.forecast import runner
from embr_twin.forecast.analysis import counted
from embr_twin.forecast.study import Study

TARGETS = Path(__file__).resolve().parent / "targets"


def load_targets(name_or_path: str | Path) -> dict[str, Any]:
    p = Path(name_or_path)
    return json.loads((p if p.suffix else TARGETS / f"{name_or_path}.json").read_text())


def drive_all(policy: str, study: Study, out: Path, draws: int, workers: int | None = None) -> list[dict]:
    """One drive per draw and scenario. Finished rows in `out` are reused."""
    from embr_twin.rl.learned import resolve

    spec = policy if policy in ("planner", "baseline") or policy.startswith(("hybrid:", "planner:")) else str(resolve(policy))
    for n, _ in enumerate(runner.run(study, out, policy=spec, draws=draws, episodes=1, workers=workers), 1):
        if n % 20 == 0:
            print(f"[embr-exam] {out.name}: {n} drives", flush=True)
    return [r for r in runner.read_rows(out) if r["draw"] < draws]


def _rate(rows: list[dict], outcome: str) -> tuple[float, list[float]]:
    k = sum(r["outcome"] == outcome for r in rows)
    return k / len(rows), [float(v) for v in wilson(k, len(rows))]


def gain(rows: list[dict], reference: list[dict], seed: int = 0) -> dict[str, Any]:
    """Difference in success on the same rover and place, 90% interval from resampling whole rovers."""
    ref = {(r["scenario"], r["draw"], r["episode"]): r for r in counted(reference)}
    by: dict[int, list[int]] = {}
    for r in counted(rows):
        o = ref.get((r["scenario"], r["draw"], r["episode"]))
        if o is not None:
            by.setdefault(r["draw"], []).append((r["outcome"] == "success") - (o["outcome"] == "success"))
    if not by:
        return {"pairs": 0, "value": None, "ci90": None}
    keys, rng = sorted(by), np.random.default_rng(seed)
    d, n = np.array([sum(by[k]) for k in keys]), np.array([len(by[k]) for k in keys])
    pick = rng.integers(0, len(keys), (4000, len(keys)))
    boot = d[pick].sum(1) / n[pick].sum(1)
    return {"pairs": int(n.sum()), "value": float(d.sum() / n.sum()), "ci90": [float(q) for q in np.quantile(boot, [0.05, 0.95])]}


def judge(rows: list[dict], planner: list[dict] | None, targets: dict[str, Any]) -> dict[str, Any]:
    good, res = counted(rows), []
    names = sorted({r["scenario"] for r in rows})
    for t in targets["targets"]:
        want = names if t["scenarios"] == "*" else t["scenarios"]
        sel = [r for r in good if r["scenario"] in want]
        out = {"id": t["id"], "scenarios": t["scenarios"], "metric": t["metric"], **{k: t[k] for k in ("min", "max") if k in t}}
        if t["metric"] == "gain_over_planner":
            g = gain(sel, planner) if planner else {"pairs": 0, "value": None, "ci90": None}
            out.update(n=g["pairs"], value=g["value"], ci=g["ci90"])
        else:
            out.update(n=len(sel), value=None, ci=None)
            if sel:
                out["value"], out["ci"] = _rate(sel, t["metric"])
        missing = [s for s in want if s not in names]
        if out["value"] is None or missing or out["n"] < targets["min_episodes"]:
            out["state"] = "not enough drives"
        else:
            out["state"] = "met" if t.get("min", -9) <= out["value"] <= t.get("max", 9) else "not met"
        res.append(out)
    table = {s: {"n": len(x), "success": _rate(x, "success")[0], "ci95": _rate(x, "success")[1]}
             for s in names if (x := [r for r in good if r["scenario"] == s])}
    return {"targets": targets["name"], "status": targets["status"], "drives": len(good),
            "success_all": _rate(good, "success")[0] if good else None,
            "sim_errors": sum(r["outcome"] == "sim_error" for r in rows), "results": res, "scenarios": table,
            "all_met": all(r["state"] == "met" for r in res)}


def table(res: dict[str, Any]) -> str:
    pct = lambda v: "-" if v is None else f"{100 * v:.0f}%"
    span = lambda c: "" if not c else f" ({100 * c[0]:.0f} to {100 * c[1]:.0f})"
    a = ["| Target | Needs | Got | Drives | State |", "|---|---|---|---|---|"]
    a += [f"| {r['id']} | {'at least ' + pct(r['min']) if 'min' in r else 'at most ' + pct(r['max'])} | {pct(r['value'])}{span(r['ci'])} "
          f"| {r['n']} | {r['state']} |" for r in res["results"]]
    a += ["", "| Scenario | Reached the goal | Drives |", "|---|---|---|"]
    a += [f"| {s} | {pct(v['success'])}{span(v['ci95'])} | {v['n']} |" for s, v in res["scenarios"].items()]
    return "\n".join(a) + "\n"


def examine(policy: str, out: Path, targets: str = "rover_readiness_v1", draws: int = 20, workers: int | None = None,
            seed_base: int | None = None, planner_out: Path | None = None) -> tuple[dict[str, Any], list[dict]]:
    t = load_targets(targets)
    spec = Study.load(t["study"]).spec
    study = Study({**spec, "seed_base": seed_base or spec["seed_base"]})
    planner = drive_all("planner", study, planner_out or out.parent / f"{out.name}_planner", draws, workers) if policy != "planner" else None
    rows = drive_all(policy, study, out, draws, workers)
    res = {"policy": policy, "draws": draws, "seed_base": study.spec["seed_base"], "code_sha256": runner.code_hash(),
           **judge(rows, planner, t)}
    (out / "exam.json").write_text(json.dumps(res, indent=1) + "\n")
    (out / "exam.md").write_text(f"# Exam of `{policy}`\n\n{t['status']}\n\n{table(res)}")
    return res, rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--policy", required=True)
    ap.add_argument("--targets", default="rover_readiness_v1")
    ap.add_argument("--draws", type=int, default=20, help="different rovers and places per scenario")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--seed-base", type=int, help="default: the study's own (development) range")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--planner-out", type=Path, help="share one planner run between exams")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    out = a.out or Path("runs/exam") / a.policy.replace("/", "_").replace(":", "_")
    res, _ = examine(a.policy, out, a.targets, a.draws, a.workers, a.seed_base, a.planner_out)
    print(table(res))
    return int(a.strict and not res["all_met"])


if __name__ == "__main__":
    raise SystemExit(main())
