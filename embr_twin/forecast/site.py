"""Choose where a leg starts and ends: places a person would pick, on the real ground of the site."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from embr_twin.geo.canopy import SiteObjects
from embr_twin.geo.catalog import load_entry
from embr_twin.geo.dem import DEM
from embr_twin.geo.paths import Paths

EDGE_M = 45.0  # half a simulated patch plus slack


class LegSampler:
    """Legs anywhere in the zone, or between two points of a mapped route when the rule names one ("route")."""

    def __init__(self, dem: DEM, site: str, rule: dict[str, Any]) -> None:
        self.dem, self.rule = dem, rule
        spec = load_entry("sites", site)
        self.objects = SiteObjects.load(spec["objects"]) if spec.get("objects") else None
        self.trail = None
        if rule.get("route"):
            w, s, e, n = dem.bounds_EN()
            xy = Paths.load(site).route(rule["route"], step=1.0)
            ok = (xy[:, 0] > w + EDGE_M) & (xy[:, 0] < e - EDGE_M) & (xy[:, 1] > s + EDGE_M) & (xy[:, 1] < n - EDGE_M)
            self.trail = xy[ok]
            if len(self.trail) < 2:
                raise ValueError(f"route {rule['route']!r} lies outside this terrain")

    def _start(self, rng: np.random.Generator) -> tuple[float, float]:
        if self.trail is not None:
            return tuple(self.trail[rng.integers(len(self.trail))])
        w, s, e, n = self.dem.bounds_EN()
        return rng.uniform(w + EDGE_M, e - EDGE_M), rng.uniform(s + EDGE_M, n - EDGE_M)

    def _offset(self, rng: np.random.Generator, E: float, N: float) -> tuple[float, float]:
        """From the start to the goal."""
        lo, hi = self.rule["min_m"], self.rule["max_m"]
        if self.trail is not None:
            to = self.trail - (E, N)
            far = np.linalg.norm(to, axis=1)
            return tuple(to[rng.choice(np.flatnonzero((far >= lo) & (far <= hi)))])
        d, b = rng.uniform(lo, hi), rng.uniform(-math.pi, math.pi)
        return d * math.cos(b), d * math.sin(b)

    def _slope_deg(self, E: float, N: float, reach: float) -> float:
        h = self.dem.height
        return math.degrees(math.atan(math.hypot(h(E + reach, N) - h(E - reach, N), h(E, N + reach) - h(E, N - reach)) / (2 * reach)))

    def _area_slope_deg(self, E: float, N: float, radius: float = 20.0) -> float:
        a = np.linspace(-radius, radius, 9)
        return float(np.mean([self._slope_deg(E + x, N + y, 2.0) for x in a for y in a]))

    def sample(self, rng: np.random.Generator) -> dict[str, Any]:
        r = self.rule
        for _ in range(5000):
            E, N = self._start(rng)
            if self._slope_deg(E, N, 1.0) > r["max_start_slope_deg"]:
                continue
            if self.objects is not None and self.objects.building_near(E, N, r["building_clearance_m"]):
                continue
            area = self._area_slope_deg(E, N)
            if not r.get("min_area_slope_deg", 0.0) <= area <= r.get("max_area_slope_deg", 90.0):
                continue
            for _ in range(20):
                x, y = self._offset(rng, E, N)
                if self._slope_deg(E + x, N + y, 1.0) <= r["max_goal_slope_deg"]:
                    return {"centre": (float(E), float(N)), "goal": (float(x), float(y)), "area_slope_deg": area,
                            "leg_m": math.hypot(x, y), "climb_m": float(self.dem.height(E + x, N + y) - self.dem.height(E, N))}
        raise RuntimeError("no place in this zone satisfies the leg rule")
