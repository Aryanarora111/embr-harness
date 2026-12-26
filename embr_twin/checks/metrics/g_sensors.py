"""Numbers for gate G_sensors: each sensor model against a scene whose answer follows from geometry."""
from __future__ import annotations

import math

import numpy as np

from embr_twin.checks import fixtures
from embr_twin.checks.rover_traces import ramp
from embr_twin.sim.terrain_sim import TerrainSim

TRUNKS = [(3.0, 0.0, 0.4), (2.5, 1.8, 0.3), (4.0, -2.2, 0.6), (5.5, 2.5, 0.5)]
GRAVITY = 9.81


def trunk_distance(origin, direction, trunks, max_range: float) -> float:
    """First hit of a ray with upright cylinders, by the quadratic formula. Knows nothing of MuJoCo."""
    best = max_range
    a = direction[0] ** 2 + direction[1] ** 2
    for x, y, d in trunks:
        ox, oy = origin[0] - x, origin[1] - y
        b, c = 2 * (ox * direction[0] + oy * direction[1]), ox * ox + oy * oy - (d / 2) ** 2
        disc = b * b - 4 * a * c
        if disc >= 0 and (t := (-b - math.sqrt(disc)) / (2 * a)) > 0:
            best = min(best, t)
    return best


def lidar_error() -> dict:
    errors, hits = [], 0
    for yaw in (0.0, 0.3, -0.4):
        ts = fixtures.trunk_world(ramp(0.0), TRUNKS)
        ts.reset(0.0, 0.0, yaw)
        q, d, site = ts.sim.snapshot()[1], ts.sim.data, int(ts.sim.model.site("lidar").id)
        origin, turn = d.site_xpos[site].copy(), d.site_xmat[site].reshape(3, 3)
        for r, a in zip(q.lidar_ranges, q.lidar_angles):
            want = trunk_distance(origin, turn @ np.array([math.cos(a), math.sin(a), 0.0]), TRUNKS, q.lidar_max_range)
            errors.append(abs(r - want))
            hits += want < q.lidar_max_range
    return {"max_m": max(errors), "rays": len(errors), "rays_on_a_trunk": int(hits)}


def thermal_occlusion() -> dict:
    """A hot spot in the open, then the same one behind a trunk. A trunk is opaque to a thermal camera."""
    heat = [{"x": 2.5, "y": 0.0, "z": 0.05, "peak_c": 300.0, "sigma": 0.4, "kind": "smolder"}]
    out = {}
    for name, trunks in (("open", []), ("behind_a_trunk", [(1.4, 0.0, 0.9)])):
        ts = fixtures.trunk_world(ramp(0.0), trunks, heat=heat)
        ts.reset(0.0, 0.0, 0.0)
        ts.sim.run_for(0.2)
        q = ts.sim.snapshot()[1]
        out[name] = max(q.thermal_c) - q.ambient_c
    return out


def imu_at_rest() -> float:
    """Specific force of a rover standing still, against gravity turned into its true attitude (from MuJoCo's own matrix)."""
    worst = 0.0
    for deg, yaw in ((0.0, 0.0), (10.0, 0.0), (10.0, math.pi / 2), (20.0, 0.7)):
        ts = TerrainSim(ramp(deg), rover=fixtures.rover())
        ts.reset(0.0, 0.0, yaw)
        q = ts.sim.snapshot()[1]
        body = ts.sim.data.xmat[int(ts.sim.model.body("root").id)].reshape(3, 3)
        worst = max(worst, float(np.linalg.norm(np.array(q.imu_specific_force_body) - body.T @ np.array([0.0, 0.0, GRAVITY]))))
    return worst


def dead_reckoning(seconds: float = 30.0) -> dict:
    """Without position fixes the estimate drifts. The rover must say so: its own uncertainty grows and covers the error."""
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(gnss=False, scene_objects=False))
    env.reset(seed=9_901_000, options={"goal": (30.0, 0.0), "yaw": 0.0})
    rows = []
    while env.t < seconds and not env.over:
        info = env.step((1.0, 0.25 * math.sin(env.t / 3)))[-1]
        v = env.view()
        rows.append((v.odom_total_m, v.pose_sigma_m, info["odometry_error_m"]))
    env.close()
    r = np.array(rows)
    return {"driven_m": float(r[-1, 0]), "sigma_start_m": float(r[0, 1]), "sigma_end_m": float(r[-1, 1]), "error_end_m": float(r[-1, 2]),
            "sigma_never_shrinks": bool((np.diff(r[:, 1]) >= 0).all()), "error_within_3_sigma": bool((r[:, 2] <= 3 * r[:, 1]).all())}


def dropout() -> dict:
    """The lidar goes silent: the view must say so and hold no ranges that could pass for free space."""
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig())
    env.reset(seed=9_901_001)
    before = env.view()
    env._tsim.sim.sensors.lidar_dropout = True
    env.step((1.0, 0.0))
    after, fault = env.view(), env.supervisor.fault
    env.close()
    return {"valid_before": before.lidar_valid, "rays_before": len(before.lidar_ranges), "valid_after": after.lidar_valid,
            "rays_after": len(after.lidar_ranges), "fault": fault}


def measure() -> dict:
    lidar, heat, drift, drop = lidar_error(), thermal_occlusion(), dead_reckoning(), dropout()
    return {"lidar_range_err_m": lidar["max_m"], "thermal_occlusion_ok": heat["open"] > 20.0 and heat["behind_a_trunk"] < 1.0,
            "imu_gravity_err_m_s2": imu_at_rest(),
            "odom_drift_reported": drift["sigma_never_shrinks"] and drift["error_within_3_sigma"] and drift["sigma_end_m"] > 2 * drift["sigma_start_m"],
            "dropout_flagged": drop["valid_before"] and not drop["valid_after"] and drop["rays_after"] == 0 and drop["fault"] == "lidar_dropout",
            "details": {"lidar": lidar, "degrees_above_ambient": heat, "dead_reckoning": drift, "dropout": drop,
                        "limits": ["the simulated IMU reports gravity only: it leaves out the rover's own acceleration",
                                   "the thermal sensor is blocked by whatever blocks the flat lidar beam in that direction, so also by a log that a real camera would see over"]}}
