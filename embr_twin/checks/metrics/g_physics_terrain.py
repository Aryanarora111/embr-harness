"""Numbers for gate G_physics_terrain: the rover on ramps with a known angle, and on the real 1 m ground.

Everything runs the default rover through the upstream velocity controller. Truth is read here to judge the
physics; no controller sees it.
"""
from __future__ import annotations

import math

import numpy as np

from embr_local_sim.types import DriveCommand

from embr_twin import defaults
from embr_twin.checks import fixtures
from embr_twin.checks.rover_traces import ramp
from embr_twin.geo.dem import DEM
from embr_twin.scene.priors import ScenePrior
from embr_twin.sim.reset import fit_support_plane
from embr_twin.sim.terrain_sim import TerrainSim

SLOPES_DEG = (5.0, 10.0, 15.0, 20.0)
REAL_SEED, REAL_SPOTS = 20261226, 8
MANOEUVRE = ((1.0, 0.0, 4.0), (0.0, 0.8, 3.0), (0.0, 0.0, 1.0))  # share of top speed, rad/s, seconds


def drive(ts: TerrainSim, steps, on_tick=None) -> int:
    """Drive (vx share, wz rad/s, s) steps; returns how many ticks had a state that is not finite."""
    bad, dt = 0, 1.0 / ts.params.control_hz
    for v, w, seconds in steps:
        for _ in range(int(round(seconds / dt))):
            g = ts.sim.run_for(dt, DriveCommand(v * ts.request_max_vx, w, 0.0, "gate"))
            bad += not ts.sim.finite()
            if on_tick:
                on_tick(g)
    return bad


def tilt_on_ramps() -> dict:
    """Attitude at rest: nose up when facing uphill, left side up when the hill rises to the left (ENU, right-handed)."""
    pitch, roll, pen = [], [], []
    for deg in SLOPES_DEG:
        ts = TerrainSim(ramp(deg, "x"), rover=fixtures.rover())
        for yaw, want_pitch, want_roll in ((0.0, -deg, 0.0), (math.pi, deg, 0.0), (math.pi / 2, 0.0, -deg), (-math.pi / 2, 0.0, deg)):
            ts.reset(0.0, 0.0, yaw)
            g = ts.sim.snapshot()[0]
            pitch.append(abs(math.degrees(g.pitch) - want_pitch))
            roll.append(abs(math.degrees(g.roll) - want_roll))
            pen.append(ts.start_report.settled_penetration_m)
    return {"pitch": max(pitch), "roll": max(roll), "penetration": max(pen)}


def real_ground() -> dict:
    """Starts and 10 s drives on the real 1 m ground: overlap at rest, and tilt against the ground under the rover."""
    dem = DEM.load(name=ScenePrior.load(defaults.PRIOR).spec["terrain"])
    rng, (w, s, e, n) = np.random.default_rng(REAL_SEED), dem.bounds_EN()
    pen, errors, climbs, bad, spots = [], [], [], 0, 0
    while spots < REAL_SPOTS:
        patch = dem.patch(rng.uniform(w + 45, e - 45), rng.uniform(s + 45, n - 45))
        ts, yaw = TerrainSim(patch, rover=fixtures.rover()), rng.uniform(-math.pi, math.pi)
        ts.reset(0.0, 0.0, yaw)
        if not ts.start_report.valid:  # too steep to stand on: not a start
            continue
        spots += 1
        pen.append(ts.start_report.settled_penetration_m)
        z0 = ts.sim.snapshot()[0].root_pos[2]

        def compare(g):
            _, gx, gy = fit_support_plane(patch, *g.root_pos[:2], g.yaw)
            c, q = math.cos(g.yaw), math.sin(g.yaw)
            ahead, left = c * gx + q * gy, -q * gx + c * gy
            roll = math.atan(left / math.sqrt(1 + ahead * ahead))
            errors.append((abs(math.degrees(g.pitch + math.atan(ahead))), abs(math.degrees(g.roll - roll))))

        bad += drive(ts, ((1.0, 0.0, 10.0),), compare)
        climbs.append(ts.sim.snapshot()[0].root_pos[2] - z0)
    err = np.array(errors)
    return {"penetration": max(pen), "nonfinite": bad, "starts": spots, "climb_m": [round(float(c), 2) for c in climbs],
            "median_pitch_error_deg": float(np.median(err[:, 0])), "median_roll_error_deg": float(np.median(err[:, 1]))}


def half_step() -> dict:
    """The same manoeuvre with the physics step halved: where it ends, relative to the distance driven, and the turn."""
    rows, bad = [], 0
    for deg, axis in ((0.0, "x"), (10.0, "x"), (10.0, "y"), (15.0, "x")):
        ends = []
        for dt in (0.001, 0.0005):
            ts = TerrainSim(ramp(deg, axis), rover=fixtures.rover(), extra_overrides={"physics_dt": dt})
            if abs(ts.sim.model.opt.timestep - dt) > 1e-12:
                raise RuntimeError("the time step did not reach MuJoCo")
            ts.reset(0.0, 0.0, 0.0)
            start = np.array(ts.sim.snapshot()[0].root_pos)
            bad += drive(ts, MANOEUVRE)
            g = ts.sim.snapshot()[0]
            ends.append((np.array(g.root_pos) - start, g.yaw))
        (p, a), (q, b) = ends
        rows.append({"slope_deg": deg, "axis": axis, "end_rel_diff": float(np.linalg.norm(p - q) / np.linalg.norm(q)),
                     "turn_rad": [a, b], "turn_rel_diff": abs(a - b) / max(abs(b), 0.1)})
    return {"rows": rows, "nonfinite": bad}


def friction() -> dict:
    """10 degrees uphill: firm ground is climbed, ground with less grip than the slope needs is not."""
    out = {}
    for mu in (0.6, 0.12):
        ts = TerrainSim(ramp(10.0), rover=fixtures.rover(), extra_overrides={"floor_friction": (mu, 0.005, 0.0001)})
        ts.reset(0.0, 0.0, 0.0)
        x0 = ts.sim.snapshot()[0].root_pos[0]
        drive(ts, ((1.0, 0.0, 4.0),))
        out[mu] = ts.sim.snapshot()[0].root_pos[0] - x0
    return out


def obstacle(trunk: float = 0.4, at: float = 2.5) -> dict:
    """Full speed at a tree trunk for 15 s: it must touch it and stay on this side."""
    ts = fixtures.trunk_world(ramp(0.0), [(at, 0.0, trunk)])
    ts.reset(0.0, 0.0, 0.0)
    drive(ts, ((1.0, 0.0, 15.0),))
    g = ts.sim.snapshot()[0]
    return {"x": g.root_pos[0], "surface_x": at - trunk / 2, "touching": ts.obstacle_contacts()}


def measure() -> dict:
    t, r, h, f, o = tilt_on_ramps(), real_ground(), half_step(), friction(), obstacle()
    return {"settle_penetration_m": max(t["penetration"], r["penetration"]), "pitch_vs_slope_err_deg": t["pitch"],
            "roll_vs_cross_slope_err_deg": t["roll"], "dt_halving_rel_diff": max(max(q["end_rel_diff"], q["turn_rel_diff"]) for q in h["rows"]),
            "nonfinite_count": r["nonfinite"] + h["nonfinite"], "friction_effect_detected": f[0.6] > 0.5 and f[0.12] < 0.0,
            "obstacle_contact_stops": bool(o["touching"]) and o["x"] < o["surface_x"],
            "details": {"slopes_deg": SLOPES_DEG, "real_ground": r, "half_step": h["rows"], "metres_uphill_by_friction": f, "obstacle": o}}
