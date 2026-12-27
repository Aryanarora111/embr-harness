"""The four difficulty levels a learned driver has to climb, easy to hard, as ready environments.

    from embr_twin.rl import levels
    env = levels.make("flat", obs="v2")          # also: "slope", "real_ground", "real_world"

The first two are computed grounds, the last two are the real one, first bare and then with everything the default scene
prior puts on it. The gates that judge learned drivers (checks/learned.py) use these same levels, on seeds kept for them.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from embr_harness.reference.terrain_hfield import GridSpec

from embr_twin import defaults
from embr_twin.geo.dem import DEM
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

LEVELS = ("flat", "slope", "real_ground", "real_world")
SLOPE = 0.18  # 10 degrees, about what the ground along the route has


def _computed(slope: float, half: float = 80.0, spacing: float = 1.0) -> DEM:
    n = int(2 * half / spacing) + 1
    east = np.linspace(-half, half, n)
    return DEM(np.broadcast_to(slope * east, (n, n)).copy(), GridSpec(-half, half, spacing, spacing, n, n), {"source": {"name": f"computed ground, slope {slope}"}})


def make(level: str, obs: str = "v2", cfg: EnvConfig | None = None, **options) -> QuailRidgeNavEnv:
    cfg = replace(cfg or EnvConfig(), obs=obs, **options)
    if level in ("flat", "slope"):
        return QuailRidgeNavEnv(replace(cfg, scene_prior=None), dem=_computed(SLOPE if level == "slope" else 0.0))
    if level == "real_ground":
        from embr_twin.scene.priors import ScenePrior

        terrain = ScenePrior.load(defaults.PRIOR).spec["terrain"]
        return QuailRidgeNavEnv(replace(cfg, scene_prior=None, terrain=terrain))
    if level == "real_world":
        return QuailRidgeNavEnv(replace(cfg, scene_prior=defaults.PRIOR))
    raise ValueError(f"unknown level {level!r}, expected one of {LEVELS}")
