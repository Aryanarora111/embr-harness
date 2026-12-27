"""The rover as the simulator has it: geoms, sizes and mounting read from the compiled MuJoCo model."""
from __future__ import annotations

import functools

import mujoco
import numpy as np

from embr_twin.geo.dem import Patch
from embr_twin.rover.config import RoverConfig

TYPES = {mujoco.mjtGeom.mjGEOM_SPHERE: "sphere", mujoco.mjtGeom.mjGEOM_CAPSULE: "capsule", mujoco.mjtGeom.mjGEOM_ELLIPSOID: "ellipsoid",
         mujoco.mjtGeom.mjGEOM_CYLINDER: "cylinder", mujoco.mjtGeom.mjGEOM_BOX: "box", mujoco.mjtGeom.mjGEOM_MESH: "mesh"}


@functools.lru_cache(maxsize=8)
def _model(preset: str):
    if preset not in RoverConfig.presets():
        raise KeyError(f"no rover preset {preset!r}")
    from embr_twin.sim.terrain_sim import TerrainSim

    n = 9
    return TerrainSim(Patch(np.zeros((n, n)), 1.0, (n - 1) / 2, 0.0, 0.0, 0.0), rover=RoverConfig.load(preset))


def describe(preset: str) -> dict:
    ts = _model(preset)
    m, cfg = ts.sim.model, RoverConfig.load(preset)
    geoms = []
    for g in range(m.ngeom):
        b = int(m.geom_bodyid[g])
        if b not in ts._rover_bodies:
            continue
        name = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g)
        geoms.append({"name": name, "body": m.body(b).name, "type": TYPES[mujoco.mjtGeom(int(m.geom_type[g]))],
                      "size": m.geom_size[g].tolist(), "pos": m.geom_pos[g].tolist(), "quat_wxyz": m.geom_quat[g].tolist(),
                      "rgba": m.geom_rgba[g].tolist(), "collides": bool(m.geom_contype[g]),
                      "mesh": f"/api/rovers/{preset}/mesh" if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH else None})
    bodies = [{"name": m.body(b).name, "parent": m.body(int(m.body_parentid[b])).name, "pos": m.body_pos[b].tolist(),
               "quat_wxyz": m.body_quat[b].tolist()} for b in sorted(ts._rover_bodies)]
    bodies[0]["pos"], bodies[0]["quat_wxyz"] = [0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]  # the stream places the root
    sites = {m.site(i).name: m.site_pos[i].tolist() for i in range(m.nsite) if int(m.site_bodyid[i]) == int(m.body("root").id)}
    return {"preset": preset, "provenance": "SOURCE", "source": "compiled MuJoCo model of embr_local_sim (CAD geometry)", "notes": cfg.notes,
            "bodies": bodies, "geoms": geoms, "sites": sites}


@functools.lru_cache(maxsize=4)
def mesh_bytes(preset: str, cell_m: float = 0.0) -> bytes:
    """uint32 vertex count, uint32 triangle count, float32 xyz, uint32 indices, in the geom frame.
    `cell_m` > 0 merges vertices on a grid of that size for slow renderers: shape error below one cell."""
    m = _model(preset).sim.model
    if m.nmesh != 1:
        raise KeyError("this rover has no visual mesh")
    v, f = m.mesh_vert.astype(np.float32), m.mesh_face.astype(np.uint32)
    if cell_m > 0:
        _, first, inv = np.unique(np.round(v / cell_m).astype(np.int64), axis=0, return_index=True, return_inverse=True)
        f = inv.ravel()[f]
        f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
        _, keep = np.unique(np.sort(f, axis=1), axis=0, return_index=True)
        v, f = v[first], f[np.sort(keep)].astype(np.uint32)
    return np.array([len(v), len(f)], np.uint32).tobytes() + v.tobytes() + f.tobytes()
