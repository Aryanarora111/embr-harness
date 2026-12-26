"""Numbers for gate G_corridor_visual: the whole route lies on surveyed ground, and the 80 m patches along it fit together."""
from __future__ import annotations

import numpy as np

from embr_twin import defaults
from embr_twin.eval.corridor import TERRAIN
from embr_twin.geo.dem import DEM
from embr_twin.geo.paths import Paths, densify, length

ROUTE = "pine_trail"
HALF, SPACING = 40.0, 0.5  # the patches the rover drives on (rl/env.py)
STEP_M = 28.0  # from one patch to the next, a leg of eval/corridor.py


def route() -> np.ndarray:
    return densify(Paths.load(defaults.SITE).route(ROUTE), 1.0)


def covered(xy: np.ndarray, dem: DEM) -> np.ndarray:
    """Per point: is there surveyed ground under a whole patch around it."""
    w, s, e, n = dem.bounds_EN()
    inside = (xy[:, 0] - HALF >= w) & (xy[:, 0] + HALF <= e) & (xy[:, 1] - HALF >= s) & (xy[:, 1] + HALF <= n)
    ok = inside.copy()
    for i in np.flatnonzero(inside):
        ok[i] = np.isfinite(dem.height(*xy[i]))
    return ok


def patches(xy: np.ndarray, dem: DEM) -> list:
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
    at = np.arange(0.0, s[-1], STEP_M)
    # Centred on whole metres, as eval/corridor.py does it. Off the survey's grid the patches differ by up to 0.053 m at their edges.
    return [dem.patch(float(round(np.interp(d, s, xy[:, 0]))), float(round(np.interp(d, s, xy[:, 1]))), HALF, SPACING) for d in at]


def seam(a, b) -> float:
    """Largest height difference between two patches on the edge of either, where the other one covers it too."""
    worst = 0.0
    c = np.linspace(-HALF, HALF, int(2 * HALF / SPACING) + 1)
    for p, q in ((a, b), (b, a)):
        x = np.concatenate([c, c, np.full_like(c, -HALF), np.full_like(c, HALF)]) + p.centre_E
        y = np.concatenate([np.full_like(c, -HALF), np.full_like(c, HALF), c, c]) + p.centre_N
        both = (np.abs(x - q.centre_E) <= HALF) & (np.abs(y - q.centre_N) <= HALF)
        if not both.any():
            return float("inf")  # they do not even touch
        x, y = x[both], y[both]
        d = p.H0 + p.heights_at(x - p.centre_E, y - p.centre_N) - q.H0 - q.heights_at(x - q.centre_E, y - q.centre_N)
        worst = max(worst, float(np.abs(d).max()))
    return worst


def measure() -> dict:
    xy, dem = route(), DEM.load(name=TERRAIN)
    ok = covered(xy, dem)
    ps = patches(xy[ok], dem)
    seams = [seam(a, b) for a, b in zip(ps, ps[1:])]
    end = xy[-1] - xy[0]
    return {"route_length_m": length(xy), "coverage_fraction": float(ok.mean()), "tile_seam_max_step_m": max(seams),
            "details": {"route": ROUTE, "terrain": TERRAIN, "patches": len(ps), "median_seam_step_m": float(np.median(seams)),
                        "straight_line_m": float(np.hypot(*end)), "climb_m": float(np.ptp([dem.height(*q) for q in xy[ok]])),
                        "note": "Numbers of the ground. What the browser draws is compared with the physics ground in G_frame_parity."}}
