"""Cheaper control ticks: the same physics and the same sensor values, computed with less Python.

`enable(sim)` replaces a few methods on one Simulator instance. Every number stays bit for bit what upstream
computes (tests/test_fast_tick.py drives both and compares with ==), so results made with and without it can be mixed.
  * all physics steps of a control tick run in one MuJoCo call. The wheel controller, which needs the wheel speeds every
    millisecond, runs inside it as compiled code (sim/wheel_loop.py; without numba it runs in Python, same values)
  * the state and sensor packet is built from plain floats instead of small numpy arrays
  * the lidar fan is cast with one `mj_multiRay` call
`thermal=False` also leaves out thermal readings, contact lists and replay frames, which no driving policy reads. Never use
that for missions: a rover that searches for heat needs the readings.
"""
from __future__ import annotations

import math
import time

import mujoco
import numpy as np

from embr_local_sim.physics import GroundTruthState
from embr_local_sim.types import LEFT_WHEELS, RIGHT_WHEELS, WHEEL_JOINTS, SensorObservations

from embr_twin.sim import wheel_loop


def enable(sim, thermal: bool = False) -> bool:
    """Switch one simulator to cheap ticks. Returns False if this rover body is not supported."""
    if sim._podded or sim.params.morphology == "tracks":
        return False
    sim._apply_control = _wheel_control(sim)
    sim.sensors.lidar.scan = _lidar_scan(sim.sensors.lidar)
    if not thermal:
        sim._contacts = lambda: []
        sim._record_replay = lambda gt, obs: None
        sim.thermal.step_lumps = lambda *a, **k: None
        sensors = sim.sensors
        sensors._thermal_bins = lambda gt, field, scan: (
            [field.ambient_c if field is not None else 20.0] * len(sensors.thermal_angles),
            [float(a) for a in sensors.thermal_angles])
    sim._publish = _publish(sim)
    sim.step_physics = _burst(sim)
    return True


def _wants(sim) -> tuple[float, ...]:
    """Wheel speed each wheel should reach (rad/s), constant during one control tick."""
    p, ctl = sim.params, sim.controller
    vx = max(-p.max_vx, min(p.max_vx, ctl.target_vx))
    wz = max(-p.max_wz, min(p.max_wz, ctl.target_wz))
    half, scale = p.wheel_separation * 0.5, p.hinge_from_ground_speed / p.wheel_radius
    left, right = getattr(ctl, "counter", (0.0, 0.0)) if ctl.target_wz != 0.0 else (0.0, 0.0)  # control/pods.py
    out = []
    for name in WHEEL_JOINTS:
        front = 1.0 if "front" in name else -1.0
        out.append((vx - wz * half + front * left if name in LEFT_WHEELS else vx + wz * half + front * right) * scale)
    return tuple(out)


def _plain(sim, probe) -> bool:
    """Nothing unusual going on that only the upstream controller handles."""
    ctl = sim.controller
    return (probe is sim.probe and probe.state == "STOWED" and not probe.config.stuck
            and math.isfinite(ctl.target_vx) and math.isfinite(ctl.target_wz))


def _wheel_control(sim):
    full = type(sim)._apply_control
    p, m, d, ctl, probe = sim.params, sim.model, sim.data, sim.controller, sim.probe
    dof = [sim._joint_dof[n] for n in WHEEL_JOINTS]
    act = [sim._act_id[n] for n in WHEEL_JOINTS]
    qadr, pact = sim._probe_qpos, sim._probe_act

    def control(dt: float, wall_now: float) -> dict[str, float]:
        if sim.data is not d or sim.model is not m or sim.controller is not ctl or not _plain(sim, probe):
            return full(sim, dt, wall_now)
        ctl.expire_if_stale(wall_now=wall_now, sim_time=d.time)
        step, limit, kp = p.max_wheel_accel * dt, p.max_wheel_torque, p.velocity_kp
        qvel, slewed, tau = d.qvel, ctl.slewed_wheel, {}
        for name, i, a, want in zip(WHEEL_JOINTS, dof, act, _wants(sim)):
            now = slewed[name]
            delta = want - now
            now = now + step if delta > step else now - step if delta < -step else want
            slewed[name] = now
            t = max(-limit, min(limit, kp * (now - float(qvel[i]))))
            tau[name] = d.ctrl[a] = t
        d.ctrl[pact] = probe.tick(sim_time=d.time, angle=float(d.qpos[qadr]))
        return tau

    return control


def _burst(sim):
    """`step_physics` with the whole tick in one MuJoCo call, wherever the wheel loop is all there is to do."""
    slow = type(sim).step_physics
    p, m, d, ctl, probe = sim.params, sim.model, sim.data, sim.controller, sim.probe
    loop = wheel_loop.load()
    if loop is None:
        return sim.step_physics
    dof = [sim._joint_dof[n] for n in WHEEL_JOINTS]
    act = [sim._act_id[n] for n in WHEEL_JOINTS]
    qadr, pact, dt = sim._probe_qpos, sim._probe_act, float(m.opt.timestep)

    def step_physics(n: int = 1) -> GroundTruthState:
        wall_now = time.time()
        sim._drain_requests(wall_now)
        if (sim._paused or sim._single_step or sim.gate.mode == "mission" or n < 1 or sim.data is not d
                or sim.model is not m or sim.controller is not ctl or not _plain(sim, probe)):
            return slow(sim, n)
        ctl.expire_if_stale(wall_now=wall_now, sim_time=d.time)
        t0 = time.perf_counter()
        d.ctrl[pact] = probe.tick(sim_time=d.time, angle=float(d.qpos[qadr]))  # stowed: the same target every step
        slewed = ctl.slewed_wheel
        with sim._state_lock:
            speeds, torques = loop.run(m, d, n, dof, act, _wants(sim), [slewed[k] for k in WHEEL_JOINTS],
                                       p.max_wheel_accel * dt, p.max_wheel_torque, p.velocity_kp)
            sim._steps += n
        slewed.update(zip(WHEEL_JOINTS, speeds))
        now = time.perf_counter()
        sim._step_latency = now - t0
        sim._rtf = float(d.time) / max(now - sim._sim_wall_anchor, 1e-9)
        return sim._publish(dict(zip(WHEEL_JOINTS, torques)))

    return step_physics


def _rotate(w, x, y, z, a, b, c) -> tuple[float, float, float]:
    """Vector (a, b, c) turned by the quaternion, in the same order of operations as upstream's np.cross version."""
    u0, u1, u2 = y * c - z * b, z * a - x * c, x * b - y * a
    v0, v1, v2 = y * u2 - z * u1, z * u0 - x * u2, x * u1 - y * u0
    return a + 2.0 * (w * u0 + v0), b + 2.0 * (w * u1 + v1), c + 2.0 * (w * u2 + v2)


def _publish(sim):
    p, m, d, s = sim.params, sim.model, sim.data, sim.sensors
    qa, va = sim._root_qposadr, sim._root_dofadr
    jq = [sim._joint_adr[n] for n in sim._joint_adr]
    jv = [sim._joint_dof[n] for n in sim._joint_dof]
    names, tick = list(sim._joint_adr), 2.0 * math.pi / p.encoder_ticks
    probe_site = int(m.site("probe").id)
    limit = 0.98 * p.max_wheel_torque
    full = type(sim)._publish

    def publish(tau=None, *, integrate_thermal: bool = True) -> GroundTruthState:
        if sim.data is not d or sim.model is not m or sim.sensors is not s:
            return full(sim, tau, integrate_thermal=integrate_thermal)
        qpos, qvel, ctl, t = d.qpos.tolist(), d.qvel.tolist(), sim.controller, float(d.time)
        w, x, y, z = quat = tuple(qpos[qa + 3: qa + 7])
        lin, ang = tuple(qvel[va: va + 3]), tuple(qvel[va + 3: va + 6])
        body = _rotate(w, -x, -y, -z, *lin)
        mujoco.mj_energyPos(m, d)
        mujoco.mj_energyVel(m, d)
        applied = tau or {n: float(d.ctrl[sim._act_id[n]]) for n in WHEEL_JOINTS}
        angle, speed = {n: qpos[a] for n, a in zip(names, jq)}, {n: qvel[a] for n, a in zip(names, jv)}
        wall = time.time()
        gt = GroundTruthState(
            sim_time=t, wall_time=wall, root_pos=tuple(qpos[qa: qa + 3]), root_quat_wxyz=quat,
            root_linvel_world=lin, root_angvel_body=ang,
            yaw=math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)),
            joint_pos=angle, joint_vel=speed, commanded_wheel_vel=dict(ctl.slewed_wheel), applied_torque=applied,
            contacts=sim._contacts(), ncon=int(d.ncon), kinetic_energy=float(d.energy[1]), potential_energy=float(d.energy[0]),
            watchdog_active=ctl.watchdog_tripped, watchdog_age_wall=ctl.watchdog_age(wall), paused=sim._paused,
            target_vx=ctl.target_vx, target_wz=ctl.target_wz, actual_vx_body=body[0], actual_wz=ang[2],
            real_time_factor=sim._rtf, physics_step_latency_s=sim._step_latency,
            saturated=any(abs(v) >= limit for v in applied.values()),
            command_source=ctl.last_command.source if ctl.last_command else "none",
            roll=math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y)),
            pitch=math.asin(max(-1.0, min(1.0, 2.0 * (w * y - z * x)))),
            supervisor_mode=sim.supervisor.mode, supervisor_reason=sim.supervisor.reason, art_angles={})
        if integrate_thermal:
            sim.thermal.step_lumps(gt.root_pos, t, dt=float(m.opt.timestep))
        obs = observe(gt)
        obs.probe_kind = "hinge_boom_local_proposal"
        obs.probe_state, obs.probe_valid = sim.probe.state, sim.probe.state != "FAULT"
        obs.probe_angle = qpos[sim._probe_qpos]
        sim._record_replay(gt, obs)
        with sim._state_lock:
            sim._latest, sim._latest_obs = gt, obs
        return gt

    def observe(gt: GroundTruthState) -> SensorObservations:
        """Upstream `SensorModel.observe`: same formulas, same order of random draws."""
        rng, t, pos = s.rng, gt.sim_time, gt.joint_pos
        noise = rng.normal(0.0, s.encoder_noise_std, size=len(WHEEL_JOINTS)).tolist()
        enc = {n: round((pos[n] + e) / tick) * tick for n, e in zip(WHEEL_JOINTS, noise)}
        last = s._last_enc
        if last is not None and s._last_time is not None and t - s._last_time > 0:
            scale = p.hinge_from_ground_speed * p.wheel_radius
            left = scale * 0.5 * sum(enc[n] - last[n] for n in LEFT_WHEELS)
            right = scale * 0.5 * sum(enc[n] - last[n] for n in RIGHT_WHEELS)
            ds, dyaw = 0.5 * (left + right), gt.root_angvel_body[2] * (t - s._last_time)
            mid = s._odom_yaw + 0.5 * dyaw
            s._odom_x += ds * math.cos(mid)
            s._odom_y += ds * math.sin(mid)
            s._odom_yaw += dyaw
        s._last_enc, s._last_time = dict(enc), t
        w, x, y, z = gt.root_quat_wxyz
        up = _rotate(w, -x, -y, -z, 0.0, 0.0, p.gravity)
        acc = rng.normal(0.0, s.imu_acc_noise_std, size=3).tolist()
        gyro = rng.normal(0.0, s.imu_gyro_noise_std, size=3).tolist()
        scan, valid = s.lidar.scan(m, d), True
        if s.lidar_dropout or (s.lidar_dropout_after is not None and t >= s.lidar_dropout_after):
            valid = False
            if s._lidar_frozen_stamp is None:
                s._lidar_frozen_stamp = t
            scan = {**scan, "ranges": [], "angles": [], "hit_x": [], "hit_y": [], "hit_z": [], "stamp_sim": s._lidar_frozen_stamp}
        heat = sim.thermal
        bins, bin_angles = s._thermal_bins(gt, heat, scan)
        probe_c = heat.temperature_c(tuple(d.site_xpos[probe_site].tolist()), t)
        return SensorObservations(
            sim_time=t, stamp_wall=gt.wall_time, encoder_rad=enc, encoder_vel={n: gt.joint_vel[n] for n in WHEEL_JOINTS},
            imu_quat_wxyz=gt.root_quat_wxyz, imu_angvel_body=tuple(a + b for a, b in zip(gt.root_angvel_body, gyro)),
            imu_specific_force_body=tuple(a + b for a, b in zip(up, acc)),
            wheel_odom_x=s._odom_x, wheel_odom_y=s._odom_y, wheel_odom_yaw=s._odom_yaw, lidar_frame=scan["frame"],
            lidar_ranges=scan["ranges"], lidar_angles=scan["angles"], lidar_hit_x=scan["hit_x"], lidar_hit_y=scan["hit_y"],
            lidar_hit_z=scan["hit_z"], lidar_max_range=scan["max_range"], lidar_stamp_sim=scan["stamp_sim"],
            thermal_frame="thermal", thermal_c=bins, thermal_angles=bin_angles, probe_c=probe_c, probe_stamp_sim=t,
            probe_frame="probe", probe_kind="hinge_boom_local_proposal", lidar_valid=valid, ambient_c=heat.ambient_c,
            lump_c={k: float(v.temperature_c) for k, v in heat.lumps.items()},
            lump_rating_c={k: str(v.rating_c) for k, v in heat.lumps.items()})

    return publish


def _lidar_scan(fan):
    n = fan.n_rays
    angles = [float(a) for a in fan.angles]
    local = np.array([[math.cos(a), math.sin(a), 0.0] for a in angles])
    columns = local[:, :, None]
    group = np.array([1, 0, 0, 0, 0, 0], dtype=np.uint8)
    geomid, dist = np.zeros(n, dtype=np.int32), np.zeros(n)
    sites: dict[int, int] = {}

    def scan(model, data) -> dict:
        sid = sites.get(id(model))
        if sid is None:
            sites.clear()
            sid = sites[id(model)] = int(model.site(fan.site_name).id)
        pnt = np.array(data.site_xpos[sid])
        dirs = np.matmul(data.site_xmat[sid].reshape(3, 3), columns)[:, :, 0]  # one matrix-vector product per ray, as upstream
        mujoco.mj_multiRay(model, data, pnt, dirs.ravel(), group, 1, -1, geomid, dist, None, n, mujoco.mjMAXVAL)
        r = np.where(np.isfinite(dist) & (dist >= 0), np.minimum(fan.max_range, np.maximum(fan.min_range, dist)), fan.max_range)
        hit = pnt + dirs * r[:, None]
        return {"frame": "lidar", "ranges": r.tolist(), "angles": list(angles), "hit_x": hit[:, 0].tolist(),
                "hit_y": hit[:, 1].tolist(), "hit_z": hit[:, 2].tolist(), "max_range": fan.max_range,
                "stamp_sim": float(data.time)}

    return scan
