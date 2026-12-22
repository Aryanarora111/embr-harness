"""Reset-only placement of the rover on the ground, and settling under gravity (audit P0-05A).

This is the only file in embr_twin that writes the rover pose, and it does so once per episode,
before the first observation. The old reset put a level rover 5 cm above the height under its
origin, so on a slope the uphill wheels started inside the hill and were thrown out by the
contact solver. Here the rover starts parallel to the ground under its footprint, just touching it.

After placement the rover runs with zero demand until it is still, or a timeout. Nothing is
corrected afterwards: a rover that cannot hold the slope is reported as `sliding`, not frozen.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import mujoco
import numpy as np

from embr_twin.control.drive_loop import DriveLoop

FOOTPRINT_HALF = (0.70, 0.47)  # half length / width incl. wheels of the CAD proxy (m)
MAX_START_TILT_RAD = 0.6
MAX_PLACEMENT_PEN_M = 0.001
MAX_SETTLED_PEN_M = 0.01  # same ceiling as gate G_physics_terrain


@dataclass
class StartReport:
    """How an episode began. Evaluation and logs only; no controller reads this."""

    placement: str
    status: str = "unknown"  # settled | sliding | tipped | obstructed | penetrating | too_steep | nonfinite
    initial_penetration_m: float = 0.0
    settled_penetration_m: float = 0.0
    settle_time_s: float = 0.0
    displacement_m: float = 0.0
    forward_speed_m_s: float = 0.0
    tilt_rad: float = 0.0

    @property
    def valid(self) -> bool:
        """A rover that cannot stand still where it was put down must not be launched."""
        return self.status == "settled" or (self.placement == "legacy" and self.status == "sliding")

    def to_dict(self) -> dict:
        return {**asdict(self), "valid": self.valid}


def fit_support_plane(patch, x: float, y: float, yaw: float) -> tuple[float, float, float]:
    """Least-squares z = z0 + gx*dx + gy*dy under the footprint (world axes)."""
    c, s = math.cos(yaw), math.sin(yaw)
    fx, fy = np.meshgrid(np.linspace(-FOOTPRINT_HALF[0], FOOTPRINT_HALF[0], 7),
                         np.linspace(-FOOTPRINT_HALF[1], FOOTPRINT_HALF[1], 5))
    dx, dy = (c * fx - s * fy).ravel(), (s * fx + c * fy).ravel()
    z = np.array([patch.height_local(x + a, y + b) for a, b in zip(dx, dy)])
    (z0, gx, gy), *_ = np.linalg.lstsq(np.stack([np.ones_like(dx), dx, dy], 1), z, rcond=None)
    return float(z0), float(gx), float(gy)


def _slope_quat(yaw: float, gx: float, gy: float) -> np.ndarray:
    n = np.array([-gx, -gy, 1.0]) / math.sqrt(1 + gx * gx + gy * gy)
    h = np.array([math.cos(yaw), math.sin(yaw), 0.0])
    bx = h - (h @ n) / n[2] * np.array([0.0, 0.0, 1.0])  # keep the horizontal heading exactly
    bx /= np.linalg.norm(bx)
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.stack([bx, np.cross(n, bx), n], axis=1).ravel())
    return q


def rover_contacts(tsim) -> tuple[float, int, list[str]]:
    """(deepest rover-ground overlap in m, rover-ground contact count, obstacles touching the rover)."""
    m, d = tsim.sim.model, tsim.sim.data
    pen, n = 0.0, 0
    for i in range(d.ncon):
        c = d.contact[i]
        pair = {int(c.geom1), int(c.geom2)}
        if tsim._gid in pair:
            other = (pair - {tsim._gid}).pop()
            if int(m.geom_bodyid[other]) in tsim._rover_bodies:
                pen, n = max(pen, -float(c.dist)), n + 1
    return pen, n, tsim.obstacle_contacts()


def place(tsim, x: float, y: float, yaw: float, mode: str = "support") -> StartReport:
    """Set the start pose. `legacy` reproduces the pre-audit reset, for regression comparison only."""
    sim, patch, rep = tsim.sim, tsim.patch, StartReport(placement=mode)
    if mode == "legacy":
        sim.reset({"x": x, "y": y, "z": patch.height_local(x, y) + tsim.params.spawn_height() + 0.05, "yaw": yaw})
        rep.initial_penetration_m = rover_contacts(tsim)[0]
        return rep
    if mode != "support":
        raise ValueError(f"unknown placement {mode!r}")
    z0, gx, gy = fit_support_plane(patch, x, y, yaw)
    if math.atan(math.hypot(gx, gy)) > MAX_START_TILT_RAD:
        rep.status = "too_steep"
    z = z0 + tsim.params.spawn_height() * math.sqrt(1 + gx * gx + gy * gy)
    sim.reset({"x": x, "y": y, "z": z, "yaw": yaw})
    adr, d = sim._root_qposadr, sim.data
    d.qpos[adr + 3: adr + 7] = _slope_quat(yaw, gx, gy)

    def overlap(height: float) -> float:
        d.qpos[adr + 2] = height
        mujoco.mj_forward(sim.model, d)
        return rover_contacts(tsim)[0]

    # Raise until nothing overlaps, then lower to the first touch (bisection), all before time starts.
    lo, hi = z, z
    while overlap(hi) > 0 and hi < z + 1.0:
        lo, hi = hi, hi + 0.02
    if hi == z:
        while overlap(lo) == 0 and lo > z - 1.0:
            hi, lo = lo, lo - 0.02
    for _ in range(12):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if overlap(mid) > MAX_PLACEMENT_PEN_M / 2 else (lo, mid)
    rep.initial_penetration_m = overlap(hi)
    if rover_contacts(tsim)[2]:
        rep.status = "obstructed"
    sim._publish(integrate_thermal=False)
    return rep


def _hold(tsim, loop, seconds: float, on_tick):
    """Zero demand, with the speed loop (if any) active: the parked state of the rover."""
    sim, dt = tsim.sim, 1.0 / tsim.params.control_hz
    for _ in range(int(round(seconds / dt))):
        if loop:
            sim.drive(*loop.step(0.0, 0.0, sim.snapshot()[1], dt), source="settle")
        gt = sim.step_control_tick()
        if on_tick:
            on_tick(sim.snapshot()[1])
    return gt


def settle(tsim, rep: StartReport, max_s: float = 3.0, still_s: float = 0.4,
           on_tick=None) -> StartReport:
    """Run with zero demand until the body is still for `still_s`, or `max_s`. `on_tick` gets every
    sensor packet, so a pose estimator can follow motion that happens before the first command."""
    sim = tsim.sim
    start = np.array(sim.snapshot()[0].root_pos)
    quiet, prev, window = 0.0, start, 0.1
    fixed = rep.placement == "legacy"
    loop = DriveLoop(tsim.params) if tsim.drive_loop else None
    while rep.settle_time_s < max_s - 1e-9 and (fixed or quiet < still_s - 1e-9):
        gt = _hold(tsim, loop, window, on_tick)
        rep.settle_time_s += window
        pos = np.array(gt.root_pos)
        quiet = quiet + window if np.linalg.norm(pos - prev) < 0.02 * window and sim.finite() else 0.0
        prev = pos
    gt = sim.snapshot()[0]
    rep.settle_time_s = round(rep.settle_time_s, 6)
    rep.settled_penetration_m = rover_contacts(tsim)[0]
    rep.displacement_m = float(np.linalg.norm(np.array(gt.root_pos)[:2] - start[:2]))
    rep.forward_speed_m_s, rep.tilt_rad = float(gt.actual_vx_body), float(max(abs(gt.roll), abs(gt.pitch)))
    if not sim.finite():
        rep.status = "nonfinite"
    elif rep.status in ("too_steep", "obstructed"):
        pass
    elif rep.tilt_rad > 0.9:
        rep.status = "tipped"
    elif rep.settled_penetration_m > MAX_SETTLED_PEN_M:
        rep.status = "penetrating"
    else:
        rep.status = "settled" if quiet >= still_s - 1e-9 else "sliding"
    return rep
