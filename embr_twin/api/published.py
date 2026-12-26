"""Finished studies and mapped trails, for display. Reads what is committed; runs nothing."""
from __future__ import annotations

import json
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
    return {"site": site, "crs": p.spec["crs"], "attribution": p.spec["attribution"], "licence": p.spec["licence"], "provenance": "SOURCE",
            "source": p.spec["attribution"], "routes": [{"name": n, "xy": p.route(n, 20.0).round(1).tolist()} for n in p.routes]}
