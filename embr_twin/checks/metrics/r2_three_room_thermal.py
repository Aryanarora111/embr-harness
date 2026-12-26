"""Numbers for gate R2_three_room_thermal: the rover team's three hot rooms still end at the hot spot. See checks/rooms.py for the setup.

The rooms are fixed and their sensors have no noise, so the seed changes nothing: this is one run per room, not a success rate.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from embr_twin.checks import rooms

ROOMS, SEEDS = (1, 2, 3), (1, 2)
FOUND_C, NEAR_M = 70.0, 2.0  # the rooms' own limits: the probe's stop temperature, and the distance their tests ask for
TESTED = "96b38fe4913d18dd22230235c2d23bda9758ed5d"


def source() -> Path | None:
    """The simulator source that has the rooms, or None."""
    given = os.environ.get("EMBR_ROOMS_SRC")
    if given:
        if not (Path(given) / "embr_local_sim" / "two_rooms.py").exists():
            raise FileNotFoundError(f"EMBR_ROOMS_SRC={given} has no embr_local_sim/two_rooms.py")
        return Path(given).resolve()
    here = importlib.util.find_spec("embr_local_sim")
    root = Path(here.origin).parents[1] if here and here.origin else None
    return root if root and (root / "embr_local_sim" / "two_rooms.py").exists() else None


def run(room: int, seed: int) -> dict:
    src = source()
    if src is None:
        raise RuntimeError(f"no simulator with the three rooms here.\n{rooms.__doc__}")
    r = subprocess.run([sys.executable, rooms.__file__, str(room), str(seed)], env={**os.environ, "PYTHONPATH": str(src), "OMP_NUM_THREADS": "1"},
                       capture_output=True, text=True, timeout=1500)
    if r.returncode:
        raise RuntimeError(r.stderr[-3000:])
    return json.loads(r.stdout.splitlines()[-1])


def run_all(cases) -> list[dict]:
    with ThreadPoolExecutor(os.cpu_count() or 1) as pool:
        return list(pool.map(lambda c: run(*c), cases))


def found(r: dict) -> bool:
    return r["state"] == "COMPLETE" and r["probe_max_c"] >= FOUND_C and r["distance_at_probe_max_m"] <= NEAR_M and r["spots_recorded"] >= 1


def commit() -> str | None:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=source(), capture_output=True, text=True)
    return r.stdout.strip() or None


def measure() -> dict:
    rows = run_all([(room, seed) for room in ROOMS for seed in SEEDS])
    by = {room: [r for r in rows if r["room"] == room] for room in ROOMS}
    different = {tuple(v for k, v in sorted(r.items()) if k not in ("seed", "end")) for r in rows}
    return {"rooms_reproduced": sum(all(map(found, by[room])) for room in ROOMS), "nonfinite_count": sum(r["ticks_not_finite"] for r in rows),
            "oracle_reads": sum(r["oracle_reads"] for r in rows),
            "details": {"runs_that_found_the_spot": sum(map(found, rows)), "runs": len(rows), "runs_that_differ": len(different), "success_rate": None,
                        "rooms_commit": commit(), "commit_tested_before": TESTED,
                        "rooms_told_where_the_spot_is": [room for room in ROOMS if by[room][0]["told_where_the_spot_is"]], "per_run": rows}}
