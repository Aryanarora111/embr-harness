"""Choose where a leg starts and ends: places a person would pick, on the real ground of the site."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

import embr_twin.geo as geo
from embr_twin.geo.canopy import SiteObjects
from embr_twin.geo.dem import DEM

EDGE_M = 45.0  # half a simulated patch plus slack


class LegSampler:
    def __init__(self, dem: DEM, site: str, rule: dict[str, Any]) -> None:
        self.dem, self.rule = dem, rule
        spec = json.loads((Path(geo.__file__).resolve().parent / "sites" / f"{site}.json").read_text())
        self.objects = SiteObjects.load(spec["objects"]) if spec.get("objects") else None

    def _slope_deg(self, E: float, N: float, reach: float) -> float:
        h = self.dem.height
        return math.degrees(math.atan(math.hypot(h(E + reach, N) - h(E - reach, N), h(E, N + reach) - h(E, N - reach)) / (2 * reach)))

    def _area_slope_deg(self, E: float, N: float, radius: float = 20.0) -> float:
        a = np.linspace(-radius, radius, 9)
        return float(np.mean([self._slope_deg(E + x, N + y, 2.0) for x in a for y in a]))

    def sample(self, rng: np.random.Generator) -> dict[str, Any]:
        r = self.rule
        w, s, e, n = self.dem.bounds_EN()
        for _ in range(5000):
            E, N = rng.uniform(w + EDGE_M, e - EDGE_M), rng.uniform(s + EDGE_M, n - EDGE_M)
            if self._slope_deg(E, N, 1.0) > r["max_start_slope_deg"]:
                continue
            if self.objects is not None and self.objects.building_near(E, N, r["building_clearance_m"]):
                continue
            area = self._area_slope_deg(E, N)
            if not r.get("min_area_slope_deg", 0.0) <= area <= r.get("max_area_slope_deg", 90.0):
                continue
            for _ in range(20):
                d, b = rng.uniform(r["min_m"], r["max_m"]), rng.uniform(-math.pi, math.pi)
                x, y = d * math.cos(b), d * math.sin(b)
                if self._slope_deg(E + x, N + y, 1.0) <= r["max_goal_slope_deg"]:
                    return {"centre": (float(E), float(N)), "goal": (float(x), float(y)), "area_slope_deg": area,
                            "leg_m": float(d), "climb_m": float(self.dem.height(E + x, N + y) - self.dem.height(E, N))}
        raise RuntimeError("no place in this zone satisfies the leg rule")
