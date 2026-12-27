"""Gate R1/R5 evidence: physical forward / reverse / turn / brake traces of the existing rover,
on flat ground and on real Quail Ridge terrain, plus climb, descent and cross-slope runs.

    python -m embr_twin.checks.rover_traces --out runs/evidence/rover_traces.json

Every manoeuvre is driven through the upstream velocity controller; the only pose write is
the labelled reset at the start of each run (no runtime teleport). The JSON records commands,
sim times and measured motion so a verifier can re-run and compare.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
from pathlib import Path

import numpy as np

from embr_local_sim.types import DriveCommand

from embr_twin import defaults
from embr_twin.geo.dem import DEM, Patch
from embr_twin.rover.config import RoverConfig
from embr_twin.sim.terrain_sim import TerrainSim


def ramp(slope_deg: float, axis: str = "x", n: int = 161, half: float = 40.0) -> Patch:
    c = np.linspace(-half, half, n)
    g = math.tan(math.radians(slope_deg))
    h = np.tile((g * c)[None, :], (n, 1)) if axis == "x" else np.tile((g * c[::-1])[:, None], (1, n))
    return Patch(h, 2 * half / (n - 1), half, 0.0, 0.0, 0.0)


def _run(ts: TerrainSim, yaw: float, steps: list[tuple[float, float, float]]) -> dict:
    ts.reset(0.0, 0.0, yaw)
    g0 = ts.sim.snapshot()[0]
    trace = []
    for vx, wz, dur in steps:
        g = ts.sim.run_for(dur, DriveCommand(vx, wz, 0.0, "trace"))
        trace.append({"cmd_vx": vx, "cmd_wz": wz, "duration_s": dur, "t": g.sim_time,
                      "pos": [round(v, 4) for v in g.root_pos], "yaw": round(g.yaw, 4),
                      "roll": round(g.roll, 4), "pitch": round(g.pitch, 4), "vx_body": round(g.actual_vx_body, 4)})
    g = ts.sim.snapshot()[0]
    c, s = math.cos(yaw), math.sin(yaw)
    dx, dy = g.root_pos[0] - g0.root_pos[0], g.root_pos[1] - g0.root_pos[1]
    return {"forward_m": round(c * dx + s * dy, 3), "lateral_m": round(-s * dx + c * dy, 3),
            "dyaw_rad": round((g.yaw - g0.yaw + math.pi) % (2 * math.pi) - math.pi, 3),
            "max_tilt_rad": round(max(max(abs(t["roll"]), abs(t["pitch"])) for t in trace), 3),
            "finite": ts.sim.finite(), "trace": trace}


def collect(rover: RoverConfig) -> dict:
    v, w = None, None
    flat = ramp(0.0)
    ts = TerrainSim(flat, rover=rover)
    v, w = ts.params.max_vx, ts.params.max_wz
    out = {"rover": rover.summary(), "python": platform.python_version(), "runs": {}}
    R = out["runs"]
    R["flat_forward"] = _run(ts, 0.0, [(v, 0.0, 6.0)])
    R["flat_reverse"] = _run(ts, 0.0, [(-v, 0.0, 6.0)])
    R["flat_turn_left"] = _run(ts, 0.0, [(0.0, 0.5 * w, 3.0)])
    R["flat_turn_right"] = _run(ts, 0.0, [(0.0, -0.5 * w, 3.0)])
    R["flat_brake"] = _run(ts, 0.0, [(v, 0.0, 4.0), (0.0, 0.0, 2.0)])
    up = TerrainSim(ramp(10.0, "x"), rover=rover)
    R["climb_10deg"] = _run(up, 0.0, [(v, 0.0, 10.0)])
    R["descend_10deg"] = _run(up, math.pi, [(v, 0.0, 10.0)])
    R["cross_slope_10deg"] = _run(up, math.pi / 2, [(v, 0.0, 10.0)])
    slick = TerrainSim(ramp(10.0, "x"), rover=rover, extra_overrides={"floor_friction": (0.12, 0.005, 0.0001)})
    R["climb_10deg_low_traction"] = _run(slick, 0.0, [(v, 0.0, 4.0)])  # longer, and it slides off the end of the ramp
    d = DEM.load()
    qr = TerrainSim(d.patch(*d.waypoint_EN("quail_ridge_est")), rover=rover)
    R["quail_ridge_forward"] = _run(qr, 0.0, [(v, 0.0, 10.0)])
    R["quail_ridge_square"] = _run(qr, 0.0, [(v, 0.0, 5.0), (0.0, 0.5 * w, 3.0)] * 4)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rover", default=defaults.ROVER)
    ap.add_argument("--out", type=Path, default=Path("runs/evidence/rover_traces.json"))
    a = ap.parse_args(argv)
    res = collect(RoverConfig.load(a.rover))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, indent=2) + "\n")
    for k, r in res["runs"].items():
        print(f"{k:28s} forward {r['forward_m']:+7.2f} m  lateral {r['lateral_m']:+6.2f} m  "
              f"dyaw {r['dyaw_rad']:+6.2f} rad  max tilt {r['max_tilt_rad']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
