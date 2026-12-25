"""Cheaper control ticks for training: same physics and driving sensors, no thermal readings.

`enable(sim)` replaces a few methods on one Simulator instance:
  * the wheel controller runs as one flat function instead of rebuilding dicts every millisecond
  * the lidar fan is cast with one `mj_multiRay` call
  * thermal bins stay at ambient and contact lists stay empty (no driving policy reads them)
tests/test_fast_tick.py drives both versions and requires equal states and lidar ranges. Never
use it for missions: a rover that searches for heat needs the thermal readings.
"""
from __future__ import annotations

import math

import mujoco
import numpy as np

from embr_local_sim.types import LEFT_WHEELS, WHEEL_JOINTS


def enable(sim) -> bool:
    """Switch one simulator to cheap ticks. Returns False if this rover body is not supported."""
    if sim._podded or sim.params.morphology == "tracks":
        return False
    sim._apply_control = _wheel_control(sim)
    sim._contacts = lambda: []
    sim.sensors.lidar.scan = _lidar_scan(sim.sensors.lidar)
    sim.thermal.step_lumps = lambda *a, **k: None
    sensors = sim.sensors
    sensors._thermal_bins = lambda gt, thermal, scan: (
        [thermal.ambient_c if thermal is not None else 20.0] * len(sensors.thermal_angles),
        [float(a) for a in sensors.thermal_angles])
    return True


def _wheel_control(sim):
    full = type(sim)._apply_control
    p, m, d, ctl, probe = sim.params, sim.model, sim.data, sim.controller, sim.probe
    dof = [sim._joint_dof[n] for n in WHEEL_JOINTS]
    act = [sim._act_id[n] for n in WHEEL_JOINTS]
    side = [-1.0 if n in LEFT_WHEELS else 1.0 for n in WHEEL_JOINTS]
    scale = p.hinge_from_ground_speed / p.wheel_radius
    front = [1.0 if "front" in n else -1.0 for n in WHEEL_JOINTS]
    qadr, pact = sim._probe_qpos, sim._probe_act

    def control(dt: float, wall_now: float) -> dict[str, float]:
        if sim.data is not d or sim.model is not m or probe is not sim.probe or probe.state != "STOWED" \
                or probe.config.stuck or not (math.isfinite(ctl.target_vx) and math.isfinite(ctl.target_wz)):
            return full(sim, dt, wall_now)
        ctl.expire_if_stale(wall_now=wall_now, sim_time=d.time)
        vx = max(-p.max_vx, min(p.max_vx, ctl.target_vx))
        wz = max(-p.max_wz, min(p.max_wz, ctl.target_wz))
        half, step, limit, kp = p.wheel_separation * 0.5, p.max_wheel_accel * dt, p.max_wheel_torque, p.velocity_kp
        qvel, slewed, tau = d.qvel, ctl.slewed_wheel, {}
        left, right = getattr(ctl, "counter", (0.0, 0.0)) if ctl.target_wz != 0.0 else (0.0, 0.0)  # control/pods.py
        for name, i, a, s, f in zip(WHEEL_JOINTS, dof, act, side, front):
            want = (vx - wz * half + f * left if s < 0 else vx + wz * half + f * right) * scale
            now = slewed[name]
            delta = want - now
            now = now + step if delta > step else now - step if delta < -step else want
            slewed[name] = now
            t = max(-limit, min(limit, kp * (now - float(qvel[i]))))
            tau[name] = d.ctrl[a] = t
        d.ctrl[pact] = probe.tick(sim_time=d.time, angle=float(d.qpos[qadr]))
        return tau

    return control


def _lidar_scan(fan):
    n = fan.n_rays
    local = np.stack([np.cos(fan.angles), np.sin(fan.angles), np.zeros(n)], axis=1)
    group = np.array([1, 0, 0, 0, 0, 0], dtype=np.uint8)
    angles = [float(a) for a in fan.angles]
    geomid, dist = np.zeros(n, dtype=np.int32), np.zeros(n)

    def scan(model, data) -> dict:
        sid = int(model.site(fan.site_name).id)
        pnt = np.array(data.site_xpos[sid])
        dirs = local @ np.array(data.site_xmat[sid]).reshape(3, 3).T
        mujoco.mj_multiRay(model, data, pnt, dirs.ravel(), group, 1, -1, geomid, dist, None, n, mujoco.mjMAXVAL)
        r = np.where(np.isfinite(dist) & (dist >= 0), np.clip(dist, fan.min_range, fan.max_range), fan.max_range)
        hit = pnt + dirs * r[:, None]
        return {"frame": "lidar", "ranges": r.tolist(), "angles": list(angles), "hit_x": hit[:, 0].tolist(),
                "hit_y": hit[:, 1].tolist(), "hit_z": hit[:, 2].tolist(), "max_range": fan.max_range,
                "stamp_sim": float(data.time)}

    return scan
