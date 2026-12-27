"""Truth side of a search mission: choose a drivable patch, hide hot spots in the search area.

The autonomy gets only `area`. Count, position, strength and burial stay in the scene.

Declared operating envelope of this scenario (DESIGN, not a field limit): prior-map slope inside the
area at most `max_slope_deg`; hot spots at least `min_gap_m` apart, 2.5 m from home and 1.1 m clear
of trees, anchored rocks and logs, so that a rover that has to stand over them can.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from embr_twin.scene.priors import Hotspot, SceneSample, draw


@dataclass(frozen=True)
class MissionWorld:
    n_hotspots: int = 3
    area: tuple[float, float, float, float] = (-7.0, -6.0, 7.0, 6.0)
    max_slope_deg: float = 10.0
    min_gap_m: float = 3.5
    hotspot_seed: int | None = None  # set to move only the hot spots and keep the rest of the world

    def find_centre(self, dem, seed: int, tries: int = 400) -> tuple[float, float]:
        rng = np.random.default_rng([seed, 77])
        w, s, e, n = dem.bounds_EN()
        for _ in range(tries):
            E, N = rng.uniform(w + 45, e - 45), rng.uniform(s + 45, n - 45)
            if dem.patch(E, N, max(map(abs, self.area)) + 2.0, 0.5).max_slope_deg() <= self.max_slope_deg:
                return float(E), float(N)
        raise RuntimeError("no patch inside the operating envelope")

    def place(self, scene: SceneSample, rng: np.random.Generator) -> None:
        if self.hotspot_seed is not None:
            rng = np.random.default_rng(self.hotspot_seed)
        spec = scene_spec(scene)
        solid = ([(t.x, t.y, t.dbh / 2) for t in scene.trees] + [(r.x, r.y, r.rx) for r in scene.rocks if not r.free]
                 + [(g.x + f * g.length * math.cos(g.yaw), g.y + f * g.length * math.sin(g.yaw), g.radius)
                    for g in scene.logs for f in np.linspace(-0.5, 0.5, 17)])
        x0, y0, x1, y1 = self.area
        out: list[Hotspot] = []
        for _ in range(5000):
            if len(out) == self.n_hotspots:
                break
            x, y = rng.uniform(x0 + 0.5, x1 - 0.5), rng.uniform(y0 + 0.5, y1 - 0.5)
            if (math.hypot(x, y) < 2.5 or any(math.hypot(x - h.x, y - h.y) < self.min_gap_m for h in out)
                    or any(math.hypot(x - a, y - b) < 1.1 + r for a, b, r in solid)):
                continue
            out.append(Hotspot(float(x), float(y), scene.truth.height_local(x, y), float(draw(spec["peak_c"], rng)),
                               float(draw(spec["sigma_m"], rng)), bool(rng.uniform() < draw(spec["buried_probability"], rng))))
        if len(out) < self.n_hotspots:
            raise RuntimeError("the sampled world has no room for that many hot spots")
        scene.hotspots = out


def scene_spec(scene: SceneSample) -> dict:
    if not scene.hotspot_spec:
        raise ValueError("the scene prior has no hotspot distributions")
    return scene.hotspot_spec
