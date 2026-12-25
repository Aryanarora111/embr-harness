"""Forecast the odds of each scenario, with what we do not know included.

    python -m embr_twin.forecast run    --out runs/forecast/qr1                 # stop any time, run again to continue
    python -m embr_twin.forecast run    --out runs/forecast/qr1 --draws 120     # add more to the same folder
    python -m embr_twin.forecast run    --out runs/forecast/rl --policy runs/rl/ppo_seed0/model.zip
    python -m embr_twin.forecast run    --out runs/forecast/missions --task mission --scenarios nominal --episodes 1
    python -m embr_twin.forecast report --out runs/forecast/qr1
    python -m embr_twin.forecast compare runs/forecast/qr1 runs/forecast/rl     # two controllers, same rovers and places

After the simulator, planner or mission code changes, run again into a new folder: old and new results
are never mixed (the manifest holds a hash of the code). Other site, terrain, rover or scenarios: copy
forecast/studies/quail_ridge_v1.json, edit it, pass it with --study.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from embr_twin.forecast import analysis, report
from embr_twin.forecast.runner import read_rows, run
from embr_twin.forecast.study import Study
from embr_twin.geo import import_weather

WHAT = {"drive": "one autonomous 8-25 m leg", "mission": "a search mission"}


def write_report(out: Path) -> dict:
    m = json.loads((out / "manifest.json").read_text())
    titles = {k: v.get("title", k) for k, v in m["study"]["scenarios"].items()}
    rows = read_rows(out)
    s = analysis.summarise(rows)
    if "weather" in m["study"]:
        s["by_month"] = analysis.by_month(rows, import_weather.load(m["study"]["site"]), **m["study"]["weather"])
    (out / "summary.json").write_text(json.dumps(s, indent=1) + "\n")
    head = (f"# Forecast {m['study']['name']}: {WHAT.get(m['task'], m['task'])}\n\nController `{m['policy']}`, code `{m['code_sha256'][:12]}` (checkout `{m['git']}`), "
            f"rover budget `{m['rover_budget']['name']}`, world `{m['prior']['name']}`.\n\n")
    (out / "report.md").write_text(head + report.markdown(s, titles))
    report.figures(s, titles, out, WHAT.get(m["task"], m["task"]))
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="embr_twin.forecast", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--study", default="quail_ridge_v1")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--task", choices=sorted(WHAT), default="drive")
    r.add_argument("--policy", default="planner")
    r.add_argument("--scenarios", nargs="+")
    r.add_argument("--draws", type=int, default=60, help="different possible rovers and sites")
    r.add_argument("--episodes", type=int, default=3, help="places tried per draw and scenario")
    r.add_argument("--workers", type=int)
    r.add_argument("--minutes", type=float, help="stop after this long; run again to continue")
    p = sub.add_parser("report")
    p.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("compare")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "compare":
        ra, rb = read_rows(a.a), read_rows(a.b)
        for sc in sorted({x["scenario"] for x in ra} & {x["scenario"] for x in rb}):
            both = [{**x, "scenario": tag} for tag, rs in (("a", ra), ("b", rb)) for x in rs if x["scenario"] == sc]
            print(sc, json.dumps(analysis.compare(both, "a", "b")))
        return 0
    if a.cmd == "run":
        t0, n = time.time(), 0
        for n, row in enumerate(run(Study.load(a.study), a.out, a.task, a.policy, a.scenarios, a.draws, a.episodes, a.workers,
                                    a.minutes * 60 if a.minutes else None), 1):
            if n % 50 == 0:
                print(f"{n} episodes, {n / (time.time() - t0) * 60:.0f} per minute", flush=True)
        print(f"{n} new episodes in {a.out}")
    s = write_report(a.out)
    for name, o in s["scenarios"].items():
        print(f"{name:16s} {report.pct(o['success']['average_p05_p50_p95']) if o['success'] else 'no data'}  void {o['void']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
