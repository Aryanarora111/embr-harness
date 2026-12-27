"""Drive the simulated rover by a list of requests on an even slope, and write down what the real one could log.

The same function makes the practice logs (a rover with known values) and the predictions while fitting (fit.py).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from embr_twin.checks.rover_traces import ramp
from embr_twin.control.drive_loop import DriveLoop
from embr_twin.rover.config import RoverConfig
from embr_twin.sensors.frames import roll_pitch
from embr_twin.sim import fast_tick
from embr_twin.sim.terrain_sim import TerrainSim

HZ = 50
WHEEL_NOISE, GYRO_NOISE, ANGLE_NOISE = 0.01, 0.005, 0.003  # m/s, rad/s, rad: DESIGN, of the practice logs


@dataclass(frozen=True)
class Values:
    """What is fitted. Everything else about the rover comes from its preset, so weigh the rover first."""

    ground_friction: float
    wheel_torque_nm: float
    wheel_drag_nm: float


@dataclass(frozen=True)
class Drive:
    """`steps`: (forward m/s, turn rad/s, seconds) as shares of the top speeds. `heading_deg`: from straight up the slope."""

    name: str
    slope_deg: float
    heading_deg: float
    steps: tuple[tuple[float, float, float], ...]


# A minute and a half of driving on a level field. Gentle driving would fit any value: hard turns show the grip, quick reversals
# tell the motors' torque (which works both ways) from the drag (which only brakes). On a slope the belts let go at moments
# that a tiny change shifts, which hides small errors, so slopes serve to check the answer (CHECK_DRIVES in fit.py).
PROGRAM = (
    Drive("turns", 0.0, 0.0, ((0, 0, 1), (0, 1, 4), (0, 0, 1), (0, -1, 4), (0, 0, 1), (0, .4, 5), (0, 0, 1), (0, -.4, 5), (0, 0, 1))),
    Drive("reversals", 0.0, 0.0, ((0, 0, 1), *((1, 0, 1), (-1, 0, 1)) * 6, (0, 0, 1))),
    Drive("turn_reversals", 0.0, 0.0, ((0, 0, 1), *((0, 1, 1), (0, -1, 1)) * 5, *((0, .5, 1), (0, -.5, 1)) * 4, (0, 0, 1))),
    Drive("curves", 0.0, 0.0, ((0, 0, 1), (1, 0, 2), (1, .5, 4), (1, -.5, 4), (0, 0, 1), (-1, 0, 2), (-1, .5, 3), (0, 0, 1))),
)


def requests(drive: Drive, v_max: float, w_max: float) -> np.ndarray:
    """One row (forward, turn) per control tick."""
    return np.concatenate([np.tile((v * v_max, w * w_max), (int(round(s * HZ)), 1)) for v, w, s in drive.steps])


def simulate(rover: RoverConfig, x: Values, asked: np.ndarray, slope_deg: float, heading_deg: float, noise_seed: int | None = None) -> dict:
    """The columns of the common log format (logs/format.py), without the truth."""
    rover = replace(rover, wheel_drag_nm=x.wheel_drag_nm)
    ts = TerrainSim(ramp(slope_deg), rover=rover, extra_overrides={
        "floor_friction": (x.ground_friction, 0.005, 0.0001), "max_wheel_torque": x.wheel_torque_nm, "velocity_kp": x.wheel_torque_nm / 5.0})
    fast_tick.enable(ts.sim, thermal=False)  # same physics, no thermal readings
    ts.reset(0.0, 0.0, math.radians(heading_deg))
    loop, rows, sens = DriveLoop(ts.params), [], ts.sim.snapshot()[1]
    for i, (v, w) in enumerate(asked):
        ts.drive(*loop.step(float(v), float(w), sens, 1.0 / HZ), loop.counter)
        ts.sim.step_control_tick()
        sens = ts.sim.snapshot()[1]
        rows.append((i / HZ, v, w, loop.wheel_speed(sens), sens.imu_angvel_body[2], *roll_pitch(sens.imu_quat_wxyz)))
    out = dict(zip(("t", "request_v", "request_w", "wheel_v", "gyro_z", "roll", "pitch"), np.array(rows, float).T))
    if noise_seed is not None:
        rng = np.random.default_rng(noise_seed)
        for k, sd in (("wheel_v", WHEEL_NOISE), ("gyro_z", GYRO_NOISE), ("roll", ANGLE_NOISE), ("pitch", ANGLE_NOISE)):
            out[k] = out[k] + rng.normal(0.0, sd, len(rows))
    return out
