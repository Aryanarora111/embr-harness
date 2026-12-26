"""The existing EMBR rover simulator on a real-terrain heightfield patch.

Rover body and drivetrain come from a RoverConfig (embr_twin/rover), terrain from a
Patch (embr_twin/geo). Patches swap on the compiled model without recompiling, so training
resets stay cheap. All coupling to upstream internals lives in upstream_adapter.py.
"""
from __future__ import annotations

import math

import mujoco
import numpy as np

from embr_local_sim.model import RobotParams, WorldSpec
from embr_local_sim.physics import Simulator
from embr_local_sim.types import ROOT_BODY, WHEEL_JOINTS

from embr_twin.control.drive_loop import DriveLoop
from embr_twin.control.pods import PodController
from embr_twin.geo.dem import Patch
from embr_twin.rover.config import RoverConfig
from embr_twin.sim.reset import StartReport, place, settle
from embr_twin.sim.upstream_adapter import (ELEVATION_RANGE_M, HFIELD_NAME, TERRAIN_TEXTURE, TEXTURE_PX,
                                           param_overrides, rover_body)


class TerrainSim:
    def __init__(self, patch: Patch, rover: RoverConfig | None = None, seed: int = 0, settle_s: float = 0.6,
                 objects_xml: str = "", heat: list[dict] | None = None,
                 extra_overrides: dict | None = None, placement: str = "support",
                 drive_loop: bool = True) -> None:
        """objects_xml: MJCF for obstacles (embr_twin.scene.mjcf.scene_xml). Objects are compiled
        into the model, so a new obstacle layout needs a new TerrainSim (about 0.1 s)."""
        self.rover = rover or RoverConfig()
        self.n = patch.heights_local.shape[0]
        self.half = patch.half_size
        self.objects_xml = objects_xml
        world = WorldSpec(kind="flat", seed=seed, heat=list(heat or []),
                          extras={"hfield": {"n": self.n, "half_size": self.half}, "floor_half": self.half,
                                  "objects_xml": objects_xml})
        with param_overrides({**self.rover.param_overrides(), **(extra_overrides or {})}), \
                rover_body(self.rover.chassis_mass_kg, self.rover.inertial, self.rover.wheel_drag_nm,
                        self.rover.friction_impratio):
            self.sim = Simulator(RobotParams(morphology=self.rover.morphology), world, seed=seed)
        self.params = self.sim.params
        if self.rover.independent_pods:
            self.sim.controller = PodController(params=self.sim.controller.params)
        # Requests are limited to the rover's rated speed. The speed loop needs room above that in
        # the inner (upstream) loop to build torque; the wheel torque limit is unchanged.
        self.request_max_vx, self.request_max_wz = self.params.max_vx, self.params.max_wz
        self.drive_loop = drive_loop
        if drive_loop:
            loop = DriveLoop(self.params)
            self.params.max_vx = self.request_max_vx + loop.max_iv
            self.params.max_wz = self.request_max_wz + loop.max_iw
        self.settle_s, self.placement = settle_s, placement
        self.start_report: StartReport | None = None
        self._hid = mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_HFIELD, HFIELD_NAME)
        self._gid = mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
        self._tid = mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_TEXTURE, TERRAIN_TEXTURE)
        self._rover_bodies = _subtree(self.sim.model, int(self.sim.model.body(ROOT_BODY).id))
        m = self.sim.model
        self._rover_geoms = {g for g in range(m.ngeom) if int(m.geom_bodyid[g]) in self._rover_bodies}
        names = {g: mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or "" for g in range(m.ngeom)}
        self._obstacle_geoms = {g: name for g, name in names.items() if name.startswith("obs_")}
        self.patch: Patch | None = None
        self.on_patch_change = []  # callbacks (e.g. renderers re-uploading the heightfield)
        self.set_patch(patch)

    def drive(self, vx: float, wz: float, counter: tuple[float, float] = (0.0, 0.0), source: str = "auto") -> None:
        """One request to the wheels. `counter` (control/pods.py) needs a rover with independent pods."""
        if self.rover.independent_pods:
            self.sim.controller.counter = counter
        self.sim.drive(vx, wz, source=source)

    def set_patch(self, patch: Patch) -> None:
        h = patch.heights_local
        if h.shape != (self.n, self.n) or patch.half_size != self.half:
            raise ValueError("patch shape differs from the compiled heightfield")
        half_range = ELEVATION_RANGE_M / 2
        if float(np.abs(h).max()) > half_range:
            raise ValueError(f"patch heights exceed +-{half_range} m around its centre")
        m = self.sim.model
        # Value v in [0, 1] maps to z = v * range - range/2; MuJoCo stores rows south-first.
        data = np.flipud((h + half_range) / ELEVATION_RANGE_M).astype(np.float32)
        adr = int(m.hfield_adr[self._hid])
        m.hfield_data[adr: adr + self.n * self.n] = data.ravel()
        self._paint(patch)
        self.patch = patch
        for cb in self.on_patch_change:
            cb(self)

    def _paint(self, patch: Patch) -> None:
        """Visual only: elevation colours + hillshade + 10 m grid lines, draped on the heightfield."""
        from embr_twin.viz.colors import terrain_rgb

        img = terrain_rgb(patch.heights_local, patch.spacing, TEXTURE_PX)  # (px, px, 3), row 0 north
        m = self.sim.model
        adr = int(m.tex_adr[self._tid])
        # Checked by render (tests/test_visuals.py): on a heightfield, texture row 0 is the north (+y) edge.
        m.tex_data[adr: adr + img.size] = img.ravel()

    @property
    def texture_id(self) -> int:
        return self._tid

    def reset(self, x: float = 0.0, y: float = 0.0, yaw: float = 0.0, on_tick=None) -> None:
        assert self.patch is not None
        rep = place(self, x, y, yaw, self.placement)
        if self.settle_s > 0:
            # legacy: the old fixed wait. support: wait until still, with a timeout.
            settle(self, rep, self.settle_s if self.placement == "legacy" else max(3.0, self.settle_s),
                   on_tick=on_tick)
        self.start_report = rep

    def add_resistance(self, share_of_weight: float) -> None:
        """More rolling resistance, spread over the driven wheels the way rover/budget.py does it."""
        m = self.sim.model
        weight = float(sum(m.body_mass[b] for b in self._rover_bodies)) * self.params.gravity
        for name in WHEEL_JOINTS:
            m.dof_frictionloss[self.sim._joint_dof[name]] += share_of_weight * weight * self.params.wheel_radius / len(WHEEL_JOINTS)

    def ground_z(self, x: float, y: float) -> float:
        """MuJoCo's own surface height under (x, y), by a ray against the heightfield only."""
        pnt = np.array([x, y, ELEVATION_RANGE_M + 100.0])
        dist = mujoco.mj_rayHfield(self.sim.model, self.sim.data, self._gid, pnt, np.array([0.0, 0.0, -1.0]))
        return math.nan if dist < 0 else float(pnt[2] - dist)

    @property
    def hfield_id(self) -> int:
        return self._hid

    def is_free(self, geom_name: str) -> bool:
        """True for obstacles on their own free body (movable rocks)."""
        gid = mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_GEOM, geom_name)
        return gid >= 0 and int(self.sim.model.geom_bodyid[gid]) != 0

    def obstacle_contacts(self) -> list[str]:
        """Names of obstacles the rover body is touching right now."""
        hits = set()
        for a, b in self.sim.data.contact.geom.tolist():
            for obstacle, other in ((a, b), (b, a)):
                if other in self._rover_geoms and obstacle in self._obstacle_geoms:
                    hits.add(self._obstacle_geoms[obstacle])
        return sorted(hits)


def _subtree(model, root: int) -> set[int]:
    out = {root}
    for b in range(model.nbody):
        p = b
        while p > 0:
            if p == root:
                out.add(b)
                break
            p = int(model.body_parentid[p])
    return out
