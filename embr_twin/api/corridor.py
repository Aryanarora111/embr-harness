"""Drives along the whole trail (eval/corridor.py), for display. Reads result files; runs nothing.

A folder with a days.jsonl (or days.jsonl.gz) is one set of trips. Committed sets are in docs/corridor/, new ones
appear from runs/<name>/ as soon as a day is finished. Coordinates are map coordinates (E, N) of the terrain.
A day may hold what the rover did second by second ("track"); older results only know where each leg began, and
then the page shows that and says so.
"""
from __future__ import annotations

import gzip
import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np

from embr_twin.api.envelope import env

ROOT = Path(__file__).resolve().parents[2]
TRACK = ("t", "E", "N", "yaw", "E_believed", "N_believed", "leg")


def places() -> tuple[Path, ...]:
    return ROOT / "docs" / "corridor", Path(os.environ.get("EMBR_RUNS_DIR", ROOT / "runs"))


def _sets() -> dict[str, Path]:
    """Name of each set of trips and its file. A committed set wins over a local one of the same name."""
    found = {}
    for place in reversed(places()):
        for f in (*sorted(place.glob("*/days.jsonl.gz")), *sorted(place.glob("*/days.jsonl"))):
            found[f.parent.name] = f
    return found


@lru_cache(maxsize=16)
def _read(f: Path, _stamp: float) -> list[dict]:
    raw = gzip.decompress(f.read_bytes()).decode() if f.suffix == ".gz" else f.read_text()
    out = []
    for line in raw.splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:  # a day that is being written right now
            continue
        if "legs" in d and "metres" in d:
            out.append(d)
    return out


def _days(name: str) -> tuple[list[dict], str]:
    f = _sets().get(name)
    if f is None:
        raise KeyError(f"no trail drives called {name!r}")
    return _read(f, f.stat().st_mtime), str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else f.name


def _brief(name: str, d: dict, src: str) -> dict:
    C = lambda v, u: env(v, u, "COMPUTED", src)  # noqa: E731
    return {"set": name, "scenario": d["scenario"], "day": d["day"], "seed": d["seed"], "code": d.get("code"), "controller": d.get("controller"),
            "distance": C(d["metres"], "m"), "helps": C(len(_helps(d)), "count"), "helps_per_km": C(1000.0 * len(_helps(d)) / d["metres"], "1/km"),
            "duration": C(3600.0 * d["hours"], "s"), "off_trail": C(d.get("median_off_trail_m"), "m"),
            "leaning_legs": C(d.get("legs_leaning_on_an_obstacle"), "count"), "has_track": bool(d.get("track"))}


def _helps(d: dict) -> list[dict]:
    return [q for q in d["legs"] if q["outcome"] != "success"]


def listing() -> list[dict]:
    out = []
    for name in sorted(_sets()):
        days, src = _days(name)
        out += [_brief(name, d, src) for d in sorted(days, key=lambda q: (q["scenario"], q["day"]))]
    return out


def day(name: str, scenario: str, k: int) -> dict:
    from embr_twin.geo.paths import Paths

    days, src = _days(name)
    d = next((q for q in days if q["scenario"] == scenario and q["day"] == k), None)
    if d is None:
        raise KeyError(f"{name} has no day {k} of {scenario!r}")
    paths = Paths.load("quail_ridge")
    xy = paths.route(d.get("route", "pine_trail"), 1.0)
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    at = lambda m: [round(float(np.interp(m, s, xy[:, i])), 2) for i in (0, 1)]  # noqa: E731
    t, legs, helps = 0.0, [], []
    for q in d["legs"]:
        legs.append({"t": round(t, 1), "from_m": q["from_m"], "at": at(q["from_m"]), "outcome": q["outcome"], "duration_s": q["time_s"],
                     "path_m": q["path_m"], "off_trail_m": q.get("off_trail_m"), "longest_contact_s": q.get("longest_contact_s")})
        t += q["time_s"]
        if q["outcome"] != "success":
            helps.append({"t": round(t, 1), "at": at(q["from_m"]), "exact": False, "outcome": q["outcome"], "along_m": q["from_m"]})
    if "help_places" in d:  # the exact places, when the run stored them
        helps = [{"t": h["t"], "at": [h["E"], h["N"]], "exact": True, "outcome": h["outcome"], "along_m": h["along_m"]} for h in d["help_places"]]
    track = d.get("track") or []
    return {**_brief(name, d, src), "crs": paths.spec["crs"], "provenance": "COMPUTED", "source": src, "legs": legs, "help_places": helps,
            "track": {c: [row[i] for row in track] for i, c in enumerate(TRACK)} if track else None, "obstacles": d.get("obstacles") or [],
            "continuous": d.get("drive") == "continuous",
            "note": ("Rocks, logs, the remembered obstacles and the position filter carry on from start to end." if d.get("drive") == "continuous"
                     else "Driven in joined pieces: rocks and logs are drawn anew for each piece, and the rover starts each with an empty memory.")
                    + " Simulation with assumed rover and ground; a help is a person putting the rover back on the trail."}
