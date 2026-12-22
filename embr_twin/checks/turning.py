"""Can the rover turn in place? Measured yaw rate against ground friction and wheel torque.

    python -m embr_twin.checks.turning --out runs/evidence/turning.json

Result on flat ground (MuJoCo 3.17.0, 4.2 kg proxy): about 0.19 rad/s when 0.8 rad/s is asked, for
friction 0.3 to 0.7 and for wheel torque limits of 0.5 and 2 N*m alike. Neither friction nor torque
explains it; the wheel-spin limit of the drive loop and the four sliding point contacts do. Only at
friction 0.9 does the 0.5 N*m limit cost more (0.14 rad/s). The real rover's yaw rate is UNKNOWN.
`scrub_torque_nm` is the rigid-body estimate mu*m*g*L*r/(4*B) per wheel, kept for reference.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from embr_twin.checks.rover_traces import ramp
from embr_twin.control.drive_loop import DriveLoop
from embr_twin.rover.config import RoverConfig
from embr_twin.sim.terrain_sim import TerrainSim


def turn_rate(preset: str, mu: float, seconds: float = 4.0, ask: float = 0.8) -> dict:
    ts = TerrainSim(ramp(0.0), rover=RoverConfig.load(preset), extra_overrides={"floor_friction": (mu, 0.005, 0.0001)})
    ts.reset()
    p, loop, sim = ts.params, DriveLoop(ts.params), ts.sim
    y0, dt = sim.snapshot()[1].wheel_odom_yaw, 1.0 / p.control_hz
    for _ in range(int(seconds / dt)):
        sim.drive(*loop.step(0.0, ask, sim.snapshot()[1], dt), source="turn-check")
        sim.step_control_tick()
    mass = float(sum(sim.model.body_mass[b] for b in ts._rover_bodies))
    need = mu * mass * 9.81 * p.wheelbase * p.wheel_radius / (4 * p.wheel_separation)
    return {"rover": preset, "friction": mu, "asked_rad_s": ask,
            "mean_yaw_rate_rad_s": (sim.snapshot()[1].wheel_odom_yaw - y0) / seconds,
            "wheel_torque_limit_nm": p.max_wheel_torque, "scrub_torque_nm": need, "mass_kg": mass}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("runs/evidence/turning.json"))
    a = ap.parse_args(argv)
    rows = [turn_rate(r, mu) for r in ("upstream_default", "maxon_limited_2nm") for mu in (0.3, 0.4, 0.5, 0.7, 0.9)]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(rows, indent=2) + "\n")
    for r in rows:
        print(f"{r['rover']:20s} mu {r['friction']:.1f}  yaw {r['mean_yaw_rate_rad_s']:+.3f} rad/s of {r['asked_rad_s']}"
              f"  torque {r['wheel_torque_limit_nm']:.2f} (needs {r['torque_needed_nm']:.2f}) N*m")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
