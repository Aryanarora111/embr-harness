"""Which way is the better one? Puts the forecast legs of each route next to its length and climb.

    python -m embr_twin.forecast run --study quail_ridge_routes_v1 --out runs/forecast/routes --draws 40
    python -m embr_twin.forecast report --out runs/forecast/routes
    python -m embr_twin.forecast.routes --out runs/forecast/routes      # adds routes.json

Works for any study whose scenarios are called "<route>.<weather>" and name their route under "leg". Every route
is tried with the same rovers and weather, so differences between routes are paired by rover.

The failures per km compare routes; they do not predict a trip. A leg here is a drive to one point 8 to 25 m
away, while a trip along the trail (eval/corridor.py) is led from point to point and needs far fewer helps.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from embr_twin.forecast import analysis
from embr_twin.forecast.runner import read_rows
from embr_twin.geo.dem import DEM
from embr_twin.geo.paths import Paths, densify, length

STEP_M = 5.0  # climb and steepness are read from the lidar ground every 5 m


def shape(xy: np.ndarray, dem: DEM) -> dict[str, float]:
    q = densify(xy, STEP_M)
    h, s = np.array([dem.height(*p) for p in q]), np.linalg.norm(np.diff(q, axis=0), axis=1)
    use = s > 1.0
    return {"length_m": length(xy), "climb_m": float(np.maximum(np.diff(h), 0).sum()),
            "steepest_deg": float(np.degrees(np.arctan(np.abs(np.diff(h))[use] / s[use])).max())}


def compare_routes(rows: list[dict], study: dict[str, Any], base: str = "pine_trail") -> list[dict[str, Any]]:
    paths, out = Paths.load(study["site"]), []
    dem = DEM.load(name=study.get("prior_set", {}).get("terrain", "hrdem1m"))
    weathers = list(dict.fromkeys(k.partition(".")[2] for k in study["scenarios"]))
    for r in dict.fromkeys(s["leg"]["route"] for s in study["scenarios"].values()):
        item = {"route": r, "title": paths.spec["routes"][r]["title"], **shape(paths.route(r), dem), "weather": {}}
        for w in weathers:
            mine = [q for q in rows if q["scenario"] == f"{r}.{w}"]
            o = analysis.odds(mine)
            item["weather"][w] = {"legs": o["counted"], "draws": o["draws"], "void": sum(o["void"].values()), "success": o["success"] and o["success"]["average_p05_p50_p95"],
                                  "failures_per_km": o.get("failures_per_km"),
                                  "against_base": analysis.compare(rows, f"{r}.{w}", f"{base}.{w}") if r != base else None}
        out.append(item)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    m = json.loads((a.out / "manifest.json").read_text())
    r = compare_routes(read_rows(a.out), m["study"])
    (a.out / "routes.json").write_text(json.dumps(r, indent=1) + "\n")
    for q in r:
        for w, v in q["weather"].items():
            print(f"{q['title']}, {w}: {q['length_m']:.0f} m, success {v['success'][1]:.0%} ({v['success'][0]:.0%}-{v['success'][2]:.0%}), against base {v['against_base']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
