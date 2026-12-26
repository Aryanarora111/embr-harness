"""Where a policy learns: which rover, world, start and goal each episode gets.

`StudyWorlds` takes them from a forecast study (forecast/studies/*.json), the same description that
is used to examine a policy. Whatever the exam can ask, practice covers, on other seeds. To train
for another site, data set or rover, write another study. `SingleWorlds` uses one EnvConfig as it is.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from embr_twin.forecast.site import LegSampler
from embr_twin.forecast.study import Study
from embr_twin.geo.dem import DEM
from embr_twin.rl import levels
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
from embr_twin.rover.config import RoverConfig
from embr_twin.scene.priors import ScenePrior

N_WORLDS = 90_000  # per scenario and purpose


class StudyWorlds:
    def __init__(self, study: str, seed_base: int, cfg: EnvConfig) -> None:
        spec = Study.load(study).spec
        self.study = Study({**spec, "seed_base": seed_base})
        prior = ScenePrior.load(spec["prior"])
        cfg.rover, cfg.scene_prior = f"budget:{spec['rover_budget']}", spec["prior"]
        self.dem = DEM.load(name=cfg.terrain or prior.spec["terrain"])
        self.env = QuailRidgeNavEnv(cfg, dem=self.dem)
        self.legs = {s: LegSampler(self.dem, spec["site"], self.study.leg(s)) for s in self.study.scenarios}
        self._mapped = None  # mapped trees are the same in every draw; read them once

    def pick(self, rng: np.random.Generator) -> tuple[str, int]:
        names = self.study.scenarios
        return names[int(rng.integers(len(names)))], int(rng.integers(N_WORLDS))

    def start(self, key: tuple[str, int]) -> tuple[np.ndarray, dict[str, Any]]:
        scenario, k = key
        d, seed = self.study.draw(scenario, k), self.study.seed(k, 0)
        leg = self.legs[scenario].sample(np.random.default_rng(seed))
        prior = ScenePrior(d["prior"])
        prior._objects = self._mapped
        obs, info = self.env.reset(seed=seed, options={"centre": leg["centre"], "goal": leg["goal"], "prior": prior,
                                                       "rover": RoverConfig.from_dict(d["rover"])})
        self._mapped = prior._objects
        return obs, {**info, "scenario": scenario, "draw": k, "rover": d["unknowns"]}


class SingleWorlds:
    def __init__(self, seed_base: int, cfg: EnvConfig, level: str | None = None) -> None:
        self.seed_base, self.env = seed_base, levels.make(level, obs=cfg.obs, cfg=cfg) if level else QuailRidgeNavEnv(cfg)

    def pick(self, rng: np.random.Generator) -> tuple[str, int]:
        return "single", int(rng.integers(N_WORLDS * 1000))

    def start(self, key: tuple[str, int]) -> tuple[np.ndarray, dict[str, Any]]:
        obs, info = self.env.reset(seed=self.seed_base + key[1])
        return obs, {**info, "scenario": key[0], "draw": key[1]}


def make(study: str | None, seed_base: int, cfg: EnvConfig, level: str | None = None):
    """`level` is one of rl/levels.py and excludes a study."""
    return StudyWorlds(study, seed_base, cfg) if study else SingleWorlds(seed_base, cfg, level)
