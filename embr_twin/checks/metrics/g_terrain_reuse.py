"""Numbers for gate G_terrain_reuse: the importer, unchanged, brings in other places than the one it was made for.

Two of them. A survey file with a ground of known shape gives the error of the whole chain, down to MuJoCo's contact surface.
A real one is read from the Copernicus server (Switzerland, another map projection), which needs the internet.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from embr_twin.checks import fixtures
from embr_twin.geo.catalog import load_entry
from embr_twin.geo.dem import DEM
from embr_twin.geo.import_terrain import build
from embr_twin.sim.terrain_sim import TerrainSim

ROOT = Path(__file__).resolve().parents[3]
SURVEY_CRS, GRID_CRS = "EPSG:25832", "EPSG:32632"  # the file and the site's grid use different (metre) systems
E0, N0 = 500_000.0, 5_300_000.0
ALPS = {"id": "gornergrat", "status": "TEST_REGION", "bbox_wgs84": [7.770, 45.978, 7.790, 45.990], "crs": "EPSG:2056",
        "waypoints_wgs84": {"summit": [7.7847, 45.9835]}}
SUMMIT_M = 3135.0  # Gornergrat, Swiss national map; the 30 m model smooths it and uses another sea level


def shape(e, n):
    """Different along every axis, so a flip, a turn or a shift shows."""
    x, y = np.asarray(e) - E0, np.asarray(n) - N0
    return 700.0 + 0.10 * x + 0.03 * y + 1e-4 * x * x - 5e-5 * x * y


def known_survey(folder: Path) -> tuple[dict, dict]:
    import rasterio

    n, px = 400, 2.0
    c = (np.arange(n) - (n - 1) / 2) * px
    tif = folder / "survey.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=n, height=n, count=1, dtype="float64", crs=SURVEY_CRS,
                       transform=rasterio.transform.from_origin(E0 + c[0] - px / 2, N0 - c[0] + px / 2, px, px)) as f:
        f.write(shape(E0 + c[None, :], N0 + c[::-1][:, None]), 1)
    from pyproj import Transformer

    back = Transformer.from_crs(SURVEY_CRS, 4326, always_xy=True)
    (w, s), (e, no) = back.transform(E0 - 150, N0 - 150), back.transform(E0 + 150, N0 + 150)
    source = {"id": "known", "name": "computed ground", "url": str(tif), "spacing_m": 1.0, "surface": "DTM", "vertical_datum": "none", "licence": "test", "attribution": "test"}
    return source, {"id": "known_hill", "status": "TEST", "bbox_wgs84": [w, s, e, no], "crs": GRID_CRS, "waypoints_wgs84": {}}


def roundtrip(points: int = 1000) -> dict:
    """Shape -> GeoTIFF -> importer -> stored grid -> patch -> MuJoCo, compared with the shape again."""
    from pyproj import Transformer

    with tempfile.TemporaryDirectory() as tmp:
        source, site = known_survey(Path(tmp))
        out = Path(tmp) / "hill.npz"
        build(source, site, out)
        dem = DEM.load(name=str(out))
    to, rng = Transformer.from_crs(GRID_CRS, SURVEY_CRS, always_xy=True), np.random.default_rng(0)
    E, N = E0 + 20.0, N0 - 30.0
    p = dem.patch(E, N)
    ts = TerrainSim(p, rover=fixtures.rover(), settle_s=0)
    x, y = rng.uniform(-39, 39, (2, points))
    at0 = shape(*to.transform(E, N))
    ground = np.array([ts.ground_z(float(a), float(b)) for a, b in zip(x, y)])
    truth = shape(*to.transform(E + x, N + y))
    grid = np.array([dem.height(E + a, N + b) for a, b in zip(x, y)])
    return {"stored_grid_max_m": float(np.abs(grid - truth).max()), "physics_ground_max_m": float(np.abs(ground - (truth - at0)).max()),
            "relief_m": float(np.ptp(truth)), "points": points}


def real_region() -> dict:
    """A piece of the Alps through the catalogue's own Copernicus source, driven on for two seconds."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "alps.npz"
        m = build(load_entry("sources", "cop30"), ALPS, out)
        dem = DEM.load(name=str(out))
    E, N = dem.waypoint_EN("summit")
    ts = TerrainSim(dem.patch(E, N), rover=fixtures.rover())
    ts.sim.run_for(2.0)
    g = dem.grid
    r, c = np.unravel_index(int(dem.heights.argmax()), dem.heights.shape)
    top = float(np.hypot(g.west_center_E + c * g.dx - E, g.north_center_N - r * g.dy - N))
    near = max(dem.height(E + a, N + b) for a in range(-60, 61, 10) for b in range(-60, 61, 10))
    return {"place": "Gornergrat, Switzerland", "crs": m["grid"]["crs"], "cells": [m["grid"]["nrow"], m["grid"]["ncol"]], "licence": m["source"]["licence"],
            "highest_within_60_m_of_the_summit_m": near, "summit_on_the_map_m": SUMMIT_M, "highest_cell_from_the_summit_m": top, "rover_state_finite": bool(ts.sim.finite()),
            "built": bool(ts.sim.finite() and abs(near - SUMMIT_M) < 60 and m["source"]["licence"])}


def importer_tests() -> dict:
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "embr_twin/tests/test_import_terrain.py"], cwd=ROOT,
                       env={**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), os.environ.get("PYTHONPATH", "")])}, capture_output=True, text=True, timeout=600)
    last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-300:]
    return {"passed": r.returncode == 0 and "skipped" not in last, "result": last}


def measure() -> dict:
    known, tests = roundtrip(), importer_tests()
    try:
        alps = real_region()
    except Exception as e:  # noqa: BLE001 - offline, or the server is gone: say so, and the gate stays open
        alps = {"built": False, "error": f"{type(e).__name__}: {e}"[:500]}
    return {"second_aoi_built": alps["built"], "roundtrip_err_m": max(known["stored_grid_max_m"], known["physics_ground_max_m"]),
            "fixture_tests_passed": tests["passed"], "details": {"known_ground": known, "real_region": alps, "importer_tests": tests}}
