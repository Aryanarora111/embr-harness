"""Small worlds with a known answer, shared by the gate measurements and their acceptance tests."""
from __future__ import annotations

import numpy as np

from embr_harness.reference.terrain_hfield import GridSpec

from embr_twin import defaults
from embr_twin.geo.dem import DEM, Patch
from embr_twin.rover.config import RoverConfig
from embr_twin.scene.mjcf import scene_xml
from embr_twin.scene.priors import SceneSample, Tree
from embr_twin.sim.terrain_sim import TerrainSim


def rover() -> RoverConfig:
    return RoverConfig.load(defaults.ROVER)


def dem_of(height, half: float = 60.0, spacing: float = 0.5) -> DEM:
    """A terrain grid from height(x east, y north), centred on (0, 0). For tests only: not a real place."""
    n = int(round(2 * half / spacing)) + 1
    c = np.linspace(-half, half, n)
    h = np.broadcast_to(np.asarray(height(c[None, :], c[::-1][:, None]), dtype=float), (n, n)).copy()
    return DEM(h, GridSpec(-half, half, spacing, spacing, n, n), {"source": {"name": "analytic fixture"}})


def trunk_world(patch: Patch, trunks: list[tuple[float, float, float]], heat: list[dict] | None = None, **kw) -> TerrainSim:
    """The rover on `patch` with tree trunks (x, y, diameter), made by the same code as every sampled scene."""
    trees = [Tree(x, y, patch.height_local(x, y), d, 12.0) for x, y, d in trunks]
    return TerrainSim(patch, rover=rover(), heat=heat, objects_xml=scene_xml(SceneSample(belief=patch, truth=patch, trees=trees)), **kw)
