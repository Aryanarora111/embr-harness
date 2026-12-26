"""Finished studies and mapped trails, for display. Reads what is committed; runs nothing."""
from __future__ import annotations

import gzip
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from embr_twin.api.envelope import env

FORECASTS = Path(__file__).resolve().parents[2] / "docs" / "forecasts"


def _names() -> dict[str, str]:
    from embr_twin.forecast.report import NAMES

    return NAMES


@lru_cache(maxsize=32)
def _forecast(folder: Path, _stamp: float) -> dict:
    s, m = json.loads((folder / "summary.json").read_text()), json.loads((folder / "manifest.json").read_text())
    study, src, rows = m["study"], f"docs/forecasts/{folder.name}", []
    for name, r in s["scenarios"].items():
        lo, mid, hi = r["success"]["average_p05_p50_p95"]
        gap = s["against_nominal"].get(name)
        rows.append({"name": name, "title": study["scenarios"][name]["title"], "episodes": env(r["counted"], "count", "COMPUTED", src),
                     "success": env(mid, "1", "COMPUTED", src), "ci90": env([lo, hi], "1", "COMPUTED", src),
                     "collision": env(r["events"]["collision"]["average_p05_p50_p95"][1], "1", "COMPUTED", src),
                     "got_stuck": env(r["events"]["got_stuck"]["average_p05_p50_p95"][1], "1", "COMPUTED", src),
                     "against_nominal": env(gap["difference"] if gap else None, "1", "COMPUTED", src)})
    known = _names()
    return {"name": folder.name, "title": study["summary"], "controller": m["policy"], "rover": m["rover_budget"]["name"], "prior": m["prior"]["name"],
            "code": m["git"], "started": m["started_utc"], "task": m["task"], "scenarios": rows,
            "risk_default": _default_risk(folder), "has_routes": (folder / "routes.json").exists(),
            "drivers": [{"name": known.get(d["factor"], d["factor"]), "clear": d["clear"], "difference": env(d["difference"], "1", "COMPUTED", src),
                         "ci90": env(d["ci90_all_factors"], "1", "COMPUTED", src)} for d in s["drivers"] if d["clear"]],
            "note": f"Share of simulated {'missions' if m['task'] == 'mission' else 'drives'} that succeed over all plausible rovers and places, with a 90% range. It holds for this simulator, "
                    "its assumed ranges and this controller at this version. It is not the chance that the real rover succeeds."}


def forecasts() -> list[dict]:
    found = [p.parent for p in FORECASTS.glob("*/summary.json") if (p.parent / "manifest.json").exists()]
    out = [_forecast(f, (f / "summary.json").stat().st_mtime) for f in found]
    return sorted(out, key=lambda f: f["started"], reverse=True)


def trails(site: str = "quail_ridge") -> dict:
    from embr_twin.geo.paths import Paths

    p = Paths.load(site)
    out = []
    for n in p.routes:
        r = p.spec["routes"][n]
        out.append({"name": n, "title": r["title"], "status": r["status"], "alternative_to": r.get("alternative_to"),
                    "length": env(r["length_m"], "m", "COMPUTED", "length of the mapped line"), "xy": p.route(n, 20.0).round(2).tolist()})
    return {"site": site, "crs": p.spec["crs"], "attribution": p.spec["attribution"], "licence": p.spec["licence"], "provenance": "SOURCE",
            "source": p.spec["attribution"], "routes": out}


# ---- where the forecast drives went wrong ----------------------------------------------------------
RISK_CELL_M = 80.0  # one simulated patch of ground
ALL = "all"  # every scenario of the study, each with the same number of drives
RISK_MIN_DRIVES = 5  # DESIGN: below this a cell says "too few drives" instead of a colour


def _folder(name: str) -> Path:
    for f in FORECASTS.glob("*/summary.json"):
        if f.parent.name == name:
            return f.parent
    raise KeyError(f"no forecast {name!r}")


@lru_cache(maxsize=8)
def _rows(folder: Path) -> list[dict]:
    with gzip.open(folder / "episodes.jsonl.gz", "rt") as f:
        return [json.loads(line) for line in f]


@lru_cache(maxsize=8)
def _default_risk(folder: Path) -> str | None:
    """A dry day where that study has enough drives per square, otherwise all scenarios together."""
    if not _has_places(folder):
        return None
    if "nominal" in json.loads((folder / "manifest.json").read_text())["study"]["scenarios"]:
        c = risk(folder.name, "nominal")["cells"]
        if 2 * sum(q["share"] is not None for q in c) >= len(c):
            return "nominal"
    return ALL


@lru_cache(maxsize=8)
def _has_places(folder: Path) -> bool:
    if not (folder / "episodes.jsonl.gz").exists():
        return False
    with gzip.open(folder / "episodes.jsonl.gz", "rt") as f:
        return "centre_E" in json.loads(f.readline()).get("place", {})


@lru_cache(maxsize=64)
def risk(name: str, scenario: str) -> dict:
    """Share of failed drives by the place they started from, on a grid in the terrain's own coordinates."""
    import numpy as np

    from embr_twin.forecast import analysis

    folder = _folder(name)
    if not _has_places(folder):
        raise KeyError(f"forecast {name!r} did not store places")
    study = json.loads((folder / "manifest.json").read_text())["study"]
    if scenario != ALL and scenario not in study["scenarios"]:
        raise KeyError(f"forecast {name!r} has no scenario {scenario!r}")
    cells: dict[tuple[int, int], list[dict]] = {}
    for r in analysis.counted([q for q in _rows(folder) if scenario in (ALL, q["scenario"])]):
        p = r["place"]
        cells.setdefault((int(p["centre_E"] // RISK_CELL_M), int(p["centre_N"] // RISK_CELL_M)), []).append(r)
    out = []
    for (i, j), rs in sorted(cells.items()):
        bad = [r["outcome"] for r in rs if r["outcome"] != "success"]
        enough = len(rs) >= RISK_MIN_DRIVES
        lo_hi = None
        if enough:  # drives of one simulated rover are related, so whole rovers are counted, as in the study
            q = analysis.two_level(*analysis._per_draw(rs, lambda r: r["outcome"] != "success"), samples=4000)["average_p05_p50_p95"]
            lo_hi = [round(q[0], 3), round(q[2], 3)]
        out.append({"E": i * RISK_CELL_M, "N": j * RISK_CELL_M, "drives": len(rs), "failed": len(bad), "places": len({(r["place"]["centre_E"], r["place"]["centre_N"]) for r in rs}),
                    "share": round(len(bad) / len(rs), 3) if enough else None, "ci90": lo_hi,
                    "mostly": Counter(bad).most_common(1)[0][0] if bad else None, "slope_deg": round(float(np.mean([r["place"]["area_slope_deg"] for r in rs])), 1)})
    crs = _site_crs(study["site"])
    return {"study": name, "scenario": scenario, "title": f"All {len(study['scenarios'])} scenarios together" if scenario == ALL else study["scenarios"][scenario]["title"], "crs": crs, "provenance": "COMPUTED",
            "source": f"docs/forecasts/{name}/episodes.jsonl.gz", "cell_m": RISK_CELL_M, "min_drives": RISK_MIN_DRIVES, "cells": out,
            "note": "Share of simulated drives that failed, by the square they started in. Few drives per square, so read the range too. It holds for this simulator, "
                    "its assumed rover and ground, and this controller version. It is not the risk for the real rover."}


def _site_crs(site: str) -> str:
    from embr_twin.geo.catalog import load_entry

    return load_entry("sites", site)["crs"]


def routes(name: str) -> dict:
    """The routes of a study side by side: how long, how steep, and how the forecast legs went on each."""
    folder = _folder(name)
    f = folder / "routes.json"
    if not f.exists():
        raise KeyError(f"forecast {name!r} does not compare routes")
    src = f"docs/forecasts/{name}/routes.json"
    C = lambda v, u: env(v, u, "COMPUTED", src)  # noqa: E731
    out = []
    for r in json.loads(f.read_text()):
        w = []
        for k, v in r["weather"].items():
            s, km, d = v["success"], v["failures_per_km"], v["against_base"]
            w.append({"weather": k, "legs": C(v["legs"], "count"), "success": C(s and s[1], "1"), "ci90": C(s and [s[0], s[2]], "1"),
                      "failures_per_km": C(km and km["value"], "1/km"), "failures_ci90": C(km and km["ci90"], "1/km"),
                      "against_base": C(d and d["difference"], "1"), "against_base_ci90": C(d and d["ci90"], "1"),
                      "clear": bool(d and (d["ci90"][0] > 0 or d["ci90"][1] < 0))})
        out.append({"route": r["route"], "title": r["title"], "length": C(r["length_m"], "m"), "climb": C(r["climb_m"], "m"), "steepest": C(r["steepest_deg"], "deg"), "weather": w})
    return {"study": name, "routes": out,
            "note": "Every route was tried with the same simulated rovers and weather. Legs are drives to one point 8 to 25 m away, spread along the whole route, so the failures per km "
                    "compare routes and do not predict a trip. Rocks and logs are assumed equally common on all routes, and nobody has checked the other ways on site."}
