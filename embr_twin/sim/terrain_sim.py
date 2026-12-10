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

from embr_twin.geo.dem import Patch
from embr_twin.rover.config import RoverConfig
from embr_twin.sim.upstream_adapter import (ELEVATION_RANGE_M, HFIELD_NAME, TERRAIN_TEXTURE, TEXTURE_PX,
                                           param_overrides)


class TerrainSim:
    def __init__(self, patch: Patch, rover: RoverConfig | None = None, seed: int = 0, settle_s: float = 0.6) -> None:
        self.rover = rover or RoverConfig()
        self.n = patch.heights_local.shape[0]
        self.half = patch.half_size
        world = WorldSpec(kind="flat", seed=seed,
                          extras={"hfield": {"n": self.n, "half_size": self.half}, "floor_half": self.half})
        with param_overrides(self.rover.param_overrides()):
            self.sim = Simulator(RobotParams(morphology=self.rover.morphology), world, seed=seed)
        self.params = self.sim.params
        self.settle_s = settle_s
        self._hid = mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_HFIELD, HFIELD_NAME)
        self._gid = mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
        self._tid = mujoco.mj_name2id(self.sim.model, mujoco.mjtObj.mjOBJ_TEXTURE, TERRAIN_TEXTURE)
        self.patch: Patch | None = None
        self.on_patch_change = []  # callbacks (e.g. renderers re-uploading the heightfield)
        self.set_patch(patch)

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

    def reset(self, x: float = 0.0, y: float = 0.0, yaw: float = 0.0) -> None:
        assert self.patch is not None
        z = self.patch.height_local(x, y) + self.params.spawn_height() + 0.05
        self.sim.reset({"x": x, "y": y, "z": z, "yaw": yaw})
        if self.settle_s > 0:
            self.sim.run_for(self.settle_s)

    def ground_z(self, x: float, y: float) -> float:
        """MuJoCo's own surface height under (x, y), by a ray against the heightfield only."""
        pnt = np.array([x, y, ELEVATION_RANGE_M + 100.0])
        dist = mujoco.mj_rayHfield(self.sim.model, self.sim.data, self._gid, pnt, np.array([0.0, 0.0, -1.0]))
        return math.nan if dist < 0 else float(pnt[2] - dist)

    @property
    def hfield_id(self) -> int:
        return self._hid
