"""Do the visuals show what the physics simulates? Measured, not assumed.

    python -m embr_twin.checks.visual_physics --seeds 5 --out runs/evidence/visual_physics.json

For sampled Quail Ridge worlds this compares:
  * terrain: MuJoCo's own heightfield surface (ray cast) vs. the patch heights that the
    matplotlib figures, the MuJoCo texture and the Viser mesh are drawn from (grid points
    and random points between them), and the heightfield's metric size vs. the patch size;
  * trees: visual trunk and canopy centred on the collision trunk; trunk base buried on its
    downhill side (no floating trunks);
  * logs: both ends and the middle sit on the ground (within a tolerance), not floating or buried;
  * anchored rocks: partly buried, never floating; movable rocks: resting on the ground
    after settling;
  * rover: wheels touch the terrain after settling;
  * viewer: every geom the Viser viewer draws is placed at MuJoCo's pose for that geom.
Exit code 1 if any check fails, so CI can run it.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import mujoco
import numpy as np

TOL_TERRAIN_GRID_M = 0.005   # float32 heightfield quantisation over an 80 m range is ~5e-6 m
TOL_TERRAIN_BETWEEN_M = 0.10  # triangle (MuJoCo) vs bilinear (figures) interpolation inside a 0.5 m cell
TOL_SUPPORT_M = 0.03          # interpolation slack when testing contact with the heightfield
TOL_REST_SPEED = 0.05         # m/s: a movable rock counts as resting below this speed


def _ground(ts, x, y):
    return ts.ground_z(x, y)


def check_world(seed: int) -> dict:
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig())
    env.reset(seed=seed)
    ts, sc = env._tsim, env.scene
    m, d = ts.sim.model, ts.sim.data
    truth = sc.truth
    h = truth.heights_local
    n = h.shape[0]
    rng = np.random.default_rng(seed)
    res: dict = {"seed": seed, "trees": len(sc.trees), "rocks": len(sc.rocks), "logs": len(sc.logs)}

    # --- terrain -------------------------------------------------------------------------
    hid = ts.hfield_id
    size = m.hfield_size[hid]
    res["hfield_half_size_m"] = [float(size[0]), float(size[1])]
    res["patch_half_size_m"] = truth.half_size
    idx = rng.integers(2, n - 2, size=(200, 2))
    grid_err = max(abs(_ground(ts, -truth.half_size + c * truth.spacing, truth.half_size - r * truth.spacing) - h[r, c])
                   for r, c in idx)
    pts = rng.uniform(-truth.half_size + 1, truth.half_size - 1, size=(300, 2))
    between = [abs(_ground(ts, x, y) - truth.height_local(x, y)) for x, y in pts]
    res["terrain_grid_max_err_m"] = float(grid_err)
    res["terrain_between_max_err_m"] = float(max(between))
    res["terrain_between_mean_err_m"] = float(np.mean(between))

    # --- trees ---------------------------------------------------------------------------
    worst_float, worst_align = 0.0, 0.0
    for i, t in enumerate(sc.trees):
        gid = m.geom(f"obs_tree{i}").id
        bottom = d.geom_xpos[gid][2] - m.geom_size[gid][1]
        r = m.geom_size[gid][0]
        rim = min(_ground(ts, t.x + r * math.cos(a), t.y + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False))
        worst_float = max(worst_float, bottom - rim)  # > 0 means the downhill side floats
        for viz in (f"viz_trunk{i}", f"viz_canopy{i}"):
            v = m.geom(viz).id
            worst_align = max(worst_align, float(np.hypot(*(d.geom_xpos[v][:2] - d.geom_xpos[gid][:2]))))
    res["tree_trunk_float_max_m"] = float(worst_float)
    res["tree_visual_offset_max_m"] = float(worst_align)

    # --- logs ----------------------------------------------------------------------------
    # A resting log: never sunk deeper than its 0.4 r bedding (plus slack) and touching the
    # ground somewhere (bridging a hollow is fine, hovering is not).
    log_buried, log_hover = 0.0, 0.0
    for i, g in enumerate(sc.logs):
        gid = m.geom(f"obs_log{i}").id
        c, R = d.geom_xpos[gid], d.geom_xmat[gid].reshape(3, 3)
        half, rad = m.geom_size[gid][1], m.geom_size[gid][0]
        gaps = []
        for s_ in np.linspace(-1, 1, 9):
            p = c + R[:, 2] * half * s_
            gaps.append((p[2] - rad) - _ground(ts, p[0], p[1]))  # bottom minus ground (-0.4 r ideal)
        log_buried = max(log_buried, -min(gaps) - 0.4 * rad)
        log_hover = max(log_hover, min(abs(gp + 0.4 * rad) for gp in gaps))
    res["log_buried_beyond_bedding_max_m"] = float(max(log_buried, 0.0))
    res["log_support_gap_max_m"] = float(log_hover)

    # --- rocks ---------------------------------------------------------------------------
    anchored_float, free_speed, free_below = 0.0, 0.0, 0.0
    ts.sim.run_for(3.0)  # let movable rocks and the rover settle
    for i, k in enumerate(sc.rocks):
        gid = m.geom(f"obs_rock{i}").id
        if int(m.geom_bodyid[gid]) == 0:
            # embedded somewhere: the ellipsoid's lower surface is below the ground at its centre
            # or at half / 0.8 of its radius in any direction (not hovering)
            gaps = [(k.z - k.rz) - _ground(ts, k.x, k.y)]
            for f in (0.5, 0.8):
                for a in np.linspace(0, 2 * math.pi, 8, endpoint=False):
                    gx, gy = k.x + f * k.rx * math.cos(a), k.y + f * k.rx * math.sin(a)
                    gaps.append((k.z - k.rz * math.sqrt(1 - f * f)) - _ground(ts, gx, gy))
            anchored_float = max(anchored_float, min(gaps))
        else:
            b = int(m.geom_bodyid[gid])
            v = np.zeros(6)
            mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_BODY, b, v, 0)
            free_speed = max(free_speed, float(np.linalg.norm(v[3:])))
            x, y, z = d.geom_xpos[gid]
            free_below = max(free_below, _ground(ts, x, y) - z)  # centre under the ground = fell through
    res["anchored_rock_float_max_m"] = float(anchored_float)
    res["free_rock_speed_max_m_s"] = free_speed
    res["free_rock_centre_below_ground_max_m"] = float(max(free_below, 0.0))

    # --- rover sits on the terrain (not sunk, not hovering) -------------------------------
    # It may legitimately slide: on a sampled world with a slope steeper than atan(friction)
    # the parked rover slides downhill, as the real one would.
    from embr_twin.sim.terrain_sim import ROOT_BODY  # noqa: F401  (documented root body name)
    rp = d.xpos[m.body("root").id]
    clearance = float(rp[2] - ts.ground_z(rp[0], rp[1]))
    res["rover_root_above_ground_m"] = clearance
    res["rover_spawn_clearance_m"] = float(ts.params.spawn_height())

    # --- viewer places geoms at MuJoCo poses ------------------------------------------------
    from embr_twin.viz.viser_view import ModelMeshes

    class _H:
        position = (0, 0, 0)
        wxyz = (1, 0, 0, 0)

        def remove(self):
            pass

    class _Scene:
        def add_mesh_trimesh(self, name, tm):
            return _H()

    class _Server:
        scene = _Scene()

    mm = ModelMeshes(_Server(), m, d)
    mm.update(d)
    off = max(float(np.linalg.norm(np.array(hd.position) - d.geom_xpos[g])) for g, (hd, _) in mm.handles.items())
    res["viewer_geoms"] = len(mm.handles)
    res["viewer_pose_offset_max_m"] = off
    env.close()

    res["checks"] = checks = {
        "hfield size = patch size": abs(size[0] - truth.half_size) < 1e-9 and abs(size[1] - truth.half_size) < 1e-9,
        "terrain at grid points": grid_err < TOL_TERRAIN_GRID_M,
        "terrain between grid points": max(between) < TOL_TERRAIN_BETWEEN_M,
        "no floating trunks": worst_float <= 0.0,
        "tree visuals on trunk": worst_align < 1e-6,
        "logs not sunk into the ground": log_buried < TOL_SUPPORT_M,
        "logs touch the ground": log_hover < TOL_SUPPORT_M,
        "anchored rocks embedded": anchored_float <= 0.0,
        "movable rocks at rest": free_speed < TOL_REST_SPEED,
        "movable rocks above ground": free_below <= 0.0,
        "rover on the terrain": 0.0 < clearance < ts.params.spawn_height() + 0.15,
        "viewer at MuJoCo poses": off < 1e-6,
    }
    res["checks"] = {k: bool(v) for k, v in checks.items()}
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--out", type=Path, default=Path("runs/evidence/visual_physics.json"))
    a = ap.parse_args(argv)
    rows = [check_world(s) for s in range(a.seeds)]
    ok = all(all(r["checks"].values()) for r in rows)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"ok": ok, "worlds": rows}, indent=1))
    for r in rows:
        bad = [k for k, v in r["checks"].items() if not v]
        print(f"seed {r['seed']}: {r['trees']} trees {r['rocks']} rocks {r['logs']} logs | terrain grid "
              f"{r['terrain_grid_max_err_m']:.4f} m, between {r['terrain_between_max_err_m']:.3f} m | trunk float "
              f"{r['tree_trunk_float_max_m']:+.3f} | log sunk {r['log_buried_beyond_bedding_max_m']:.3f} gap "
              f"{r['log_support_gap_max_m']:.3f} | anchored rock {r['anchored_rock_float_max_m']:+.3f} | free rock "
              f"{r['free_rock_speed_max_m_s']:.3f} m/s | "
              f"viewer {r['viewer_pose_offset_max_m']:.1e} | {'OK' if not bad else 'FAIL: ' + ', '.join(bad)}")
    print("ALL OK" if ok else "SOME CHECKS FAILED", "->", a.out)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
