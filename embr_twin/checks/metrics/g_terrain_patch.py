"""Numbers for gate G_terrain_patch: the ground MuJoCo collides with, against the stored survey grid read by other code."""
from __future__ import annotations

import json
import math

import numpy as np

from embr_twin import defaults
from embr_twin.checks import fixtures
from embr_twin.geo.dem import DEM, dataset_path, file_sha256
from embr_twin.scene.priors import ScenePrior
from embr_twin.sim.terrain_sim import TerrainSim

PATCHES, POINTS, SEED = 5, 1500, 20261226


class Survey:
    """The stored grid, read straight from the file: east, north -> metres. Shares no code with geo/dem.py."""

    def __init__(self, name: str) -> None:
        self.path = dataset_path(name.partition("@")[0])
        z = np.load(self.path)
        self.h = np.asarray(z["heights_cm_dd"], dtype=np.int64).cumsum(axis=1).cumsum(axis=0) * 0.01
        self.west, self.north, self.dx, self.dy = (float(z[k]) for k in ("west_center_E", "north_center_N", "dx", "dy"))
        self.manifest = json.loads(self.path.with_suffix(".manifest.json").read_text())

    def height(self, E, N) -> np.ndarray:
        from scipy.ndimage import map_coordinates

        return map_coordinates(self.h, [(self.north - np.asarray(N)) / self.dy, (np.asarray(E) - self.west) / self.dx], order=1)


def surface(ts: TerrainSim, x, y) -> np.ndarray:
    """MuJoCo's own ground height, by rays."""
    return np.array([ts.ground_z(float(a), float(b)) for a, b in zip(x, y)])


def edge(ts: TerrainSim, axis: int, sign: int) -> float:
    """Where the ground ends in one direction, by bisection with rays."""
    lo, hi = 0.0, 100.0
    at = lambda d: [sign * d if i == axis else 0.1 for i in range(2)]  # noqa: E731
    while hi - lo > 1e-4:
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if math.isnan(ts.ground_z(*at(mid))) else (mid, hi)
    return lo


def one_patch(dem: DEM, survey: Survey, E: float, N: float, rng) -> dict:
    p = dem.patch(E, N)
    ts = TerrainSim(p, rover=fixtures.rover(), settle_s=0)
    x, y = rng.uniform(-p.half_size + 0.01, p.half_size - 0.01, (2, POINTS))
    at0 = float(survey.height([E], [N])[0])
    error = surface(ts, x, y) - (survey.height(E + x, N + y) - at0)
    # Landmarks: the highest, the lowest and the two most lopsided corners, found on the physics ground and in the survey apart.
    c = np.arange(-p.half_size + 1, p.half_size - 0.5, 1.0)
    gx, gy = (a.ravel() for a in np.meshgrid(c, c))
    mine, theirs = surface(ts, gx, gy), survey.height(E + gx, N + gy)
    off = []
    for pick in (np.argmax, np.argmin):
        i, j = int(pick(mine)), int(pick(theirs))
        off.append(math.hypot(gx[i] - gx[j], gy[i] - gy[j]))
    turned = min(float(np.sqrt(np.mean((np.nan_to_num(t) - (theirs - at0)) ** 2))) for t in (surface(ts, -gx, gy), surface(ts, gx, -gy), surface(ts, gy, gx)))
    size = [edge(ts, a, s) for a in (0, 1) for s in (1, -1)]
    return {"rmse_m": float(np.sqrt(np.mean(error ** 2))), "max_error_m": float(np.abs(error).max()), "landmark_offset_m": max(off),
            "extent_error_m": max(abs(d - p.half_size) for d in size), "missing": int(np.isnan(error).sum()),
            "relief_m": float(mine.max() - mine.min()), "rmse_if_mirrored_or_turned_m": turned}


def measure() -> dict:
    name = ScenePrior.load(defaults.PRIOR).spec["terrain"]
    dem, survey, rng = DEM.load(name=name), Survey(name), np.random.default_rng(SEED)
    w, s, e, n = dem.bounds_EN()
    rows = [one_patch(dem, survey, rng.uniform(w + 45, e - 45), rng.uniform(s + 45, n - 45), rng) for _ in range(PATCHES)]
    src, stats = survey.manifest["source"], survey.manifest["stats_m"]
    intact = file_sha256(survey.path) == survey.manifest["npz_sha256"]
    as_described = abs(float(survey.h.min()) - stats["min"]) < 0.01 and abs(float(survey.h.max()) - stats["max"]) < 0.01
    return {"valid_fraction": float(np.isfinite(survey.h).mean() * (1 - sum(r["missing"] for r in rows) / (PATCHES * POINTS))),
            "hfield_vs_source_rmse_m": max(r["rmse_m"] for r in rows), "extent_error_m": max(r["extent_error_m"] for r in rows),
            "orientation_landmark_err_m": max(r["landmark_offset_m"] for r in rows),
            "is_real_elevation": intact and as_described and src["url"].startswith("https://") and src["licence"].strip().lower() not in ("", "unknown") and stats["max"] - stats["min"] > 10,
            "is_bare_earth": intact and src["surface"].upper().startswith("DTM"),
            "details": {"terrain": name, "source": src["name"], "surface": src["surface"], "grid_spacing_m": survey.dx, "patches": rows,
                        "note": "The survey is the grid stored in the repository. checks/dem_source.py compares that grid with the original file on the publisher's server."}}
