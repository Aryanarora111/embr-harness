"""Find the real trees and buildings of a site from two lidar surfaces (first returns minus bare earth).

    python -m embr_twin.geo.import_terrain --source hrdem1m_dsm --out data/raw/dsm.npz
    python -m embr_twin.geo.canopy --dsm data/raw/dsm.npz --dtm hrdem1m --out embr_twin/data/<site>_objects.npz

Trees are local height maxima of rough canopy; buildings are raised areas with smooth roofs. This is an
estimate, not a survey: small trees under big crowns are missed, some shrubs, poles and roof edges are
counted, and nothing after the flight is known (the summer 2023 wildfires, logging, new houses). Scene
priors carry these errors as distributions. Needs scipy.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from embr_twin.defaults import SITE
from embr_twin.geo.dem import DATA_DIR, DEM, dataset_path, file_sha256

MIN_TREE_M, MAX_TREE_M = 3.0, 45.0
MIN_BUILDING_M, MIN_ROOF_CORE_M2 = 2.2, 25
# Bend of the surface inside 5 x 5 cells, metres (50th, 80th percentile). On this site roofs measured about
# 0.07 and 0.17 in the middle, dense forest canopy 0.12 and 0.28, so a cell below both limits is roof.
ROOF_CORE_M, ROOF_EDGE_M = (0.10, 0.25), 0.175


def detect(dsm: DEM, dtm: DEM) -> dict[str, np.ndarray]:
    """Tree tops (E, N, height) and a building mask on the grid of `dtm`."""
    from scipy import ndimage as nd

    if dsm.heights.shape != dtm.heights.shape or not np.allclose(dsm.bounds_EN(), dtm.bounds_EN()):
        raise ValueError("the two surfaces must share one grid; import both with the same site and spacing")
    g = dtm.grid
    chm = np.clip(dsm.heights - dtm.heights, 0.0, None)
    # How far each cell departs from the average of its opposite neighbours: about 0 on any flat or pitched roof.
    p = np.pad(chm, 1, mode="edge")
    bend = np.minimum(np.abs(p[:-2, 1:-1] + p[2:, 1:-1] - 2 * chm), np.abs(p[1:-1, :-2] + p[1:-1, 2:] - 2 * chm)) / 2
    mid, upper = nd.median_filter(bend, 5), nd.percentile_filter(bend, 80, 5)
    tall = chm > MIN_BUILDING_M
    core = nd.binary_opening(tall & (mid < ROOF_CORE_M[0]) & (upper < ROOF_CORE_M[1]), np.ones((3, 3)))
    lab, n = nd.label(core)
    keep = nd.sum_labels(np.ones_like(chm), lab, np.arange(n + 1)) * g.dx * g.dy >= MIN_ROOF_CORE_M2
    keep[0] = False
    grown = nd.binary_dilation(keep[lab], np.ones((3, 3)), iterations=4, mask=tall & (mid < ROOF_EDGE_M))
    buildings = nd.binary_dilation(grown, np.ones((3, 3))) & (chm > 1.0)

    soft = nd.gaussian_filter(chm, 0.6 / g.dx)
    tops = np.zeros(chm.shape, dtype=bool)
    for size, lo, hi in ((3, MIN_TREE_M, 8.0), (5, 8.0, 18.0), (7, 18.0, MAX_TREE_M)):  # taller trees, wider crowns
        tops |= (soft == nd.maximum_filter(soft, size)) & (chm >= lo) & (chm < hi)
    tops &= ~nd.binary_dilation(buildings, iterations=1)
    r, c = np.nonzero(tops)
    return {"tree_E": g.west_center_E + c * g.dx, "tree_N": g.north_center_N - r * g.dy, "tree_h": chm[r, c],
            "buildings": buildings}


@dataclass
class SiteObjects:
    """Trees and buildings of one site, with where they came from."""

    tree_E: np.ndarray
    tree_N: np.ndarray
    tree_h: np.ndarray
    buildings: np.ndarray  # bool, same convention as the terrain grid: row 0 north
    west: float
    north: float
    spacing: float
    manifest: dict

    @classmethod
    def load(cls, name: str | Path) -> "SiteObjects":
        path = dataset_path(name)
        m = json.loads(path.with_suffix(".manifest.json").read_text())
        if file_sha256(path) != m["npz_sha256"]:
            raise ValueError(f"{path.name} does not match its manifest hash")
        z = np.load(path)
        shape = tuple(int(v) for v in z["shape"])
        b = np.unpackbits(z["buildings_packed"], count=shape[0] * shape[1]).reshape(shape).astype(bool)
        return cls(z["tree_E"].astype(float), z["tree_N"].astype(float), z["tree_h_dm"] / 10.0, b,
                   float(z["west"]), float(z["north"]), float(z["spacing"]), m)

    def trees_near(self, E: float, N: float, half: float) -> np.ndarray:
        """(n, 3): x east, y north relative to (E, N), and height, inside a square of half-width `half`."""
        k = (np.abs(self.tree_E - E) <= half) & (np.abs(self.tree_N - N) <= half)
        return np.column_stack([self.tree_E[k] - E, self.tree_N[k] - N, self.tree_h[k]])

    def building_near(self, E: float, N: float, half: float) -> bool:
        c, r = (E - self.west) / self.spacing, (self.north - N) / self.spacing
        k = half / self.spacing
        box = self.buildings[max(int(r - k), 0): int(r + k) + 2, max(int(c - k), 0): int(c + k) + 2]
        return bool(box.any())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsm", required=True)
    ap.add_argument("--dtm", default="hrdem1m")
    ap.add_argument("--out", type=Path, default=DATA_DIR / f"{SITE}_objects2018.npz")
    a = ap.parse_args(argv)
    dsm, dtm = DEM.load(name=a.dsm), DEM.load(name=a.dtm)
    d, g = detect(dsm, dtm), dtm.grid
    np.savez_compressed(a.out, tree_E=d["tree_E"].astype(np.float32), tree_N=d["tree_N"].astype(np.float64),
                        tree_h_dm=np.round(d["tree_h"] * 10).astype(np.uint16), shape=np.array(d["buildings"].shape),
                        buildings_packed=np.packbits(d["buildings"]), west=g.west_center_E, north=g.north_center_N, spacing=g.dx)
    m = {"kind": "trees and buildings detected from lidar surfaces", "status": "ESTIMATED",
         "method": "embr_twin/geo/canopy.py detect()", "trees": int(d["tree_h"].size),
         "building_area_ha": float(d["buildings"].sum() * g.dx * g.dy / 1e4), "crs": dtm.manifest["grid"]["crs"],
         "surfaces": {k: {"source": s.manifest["source"], "npz_sha256": s.manifest["npz_sha256"]} for k, s in (("dsm", dsm), ("dtm", dtm))},
         "not_validated": "no field count was available; error rates in the scene prior come from published studies",
         "npz_sha256": file_sha256(a.out), "built_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    a.out.with_suffix(".manifest.json").write_text(json.dumps(m, indent=2) + "\n")
    print(json.dumps({k: m[k] for k in ("trees", "building_area_ha", "npz_sha256")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
