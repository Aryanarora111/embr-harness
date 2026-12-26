"""Compare the stored survey grid with the original file on the publisher's server. Needs the network and requirements-geo.txt.

    python -m embr_twin.checks.dem_source --terrain hrdem1m --points 400
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from embr_twin.checks.metrics.g_terrain_patch import Survey


def compare(terrain: str, points: int, seed: int = 0) -> dict:
    """Random windows of the original raster, sampled at its own cell centres, against the stored grid there."""
    import rasterio
    from pyproj import Transformer
    from rasterio.windows import Window

    s, rng, d, windows = Survey(terrain), np.random.default_rng(seed), [], max(1, points // 25)
    rows, cols = s.h.shape
    crs = s.manifest["grid"]["crs"]
    with rasterio.open(f"/vsicurl/{s.manifest['source']['url']}") as src:
        there, back = (Transformer.from_crs(a, b, always_xy=True) for a, b in ((crs, src.crs), (src.crs, crs)))
        for _ in range(windows):
            E, N = s.west + rng.uniform(20, (cols - 21) * s.dx), s.north - rng.uniform(20, (rows - 21) * s.dy)
            r, c = src.index(*there.transform(E, N))
            h = src.read(1, window=Window(c - 2, r - 2, 5, 5)).astype(float)
            rr, cc = np.mgrid[r - 2: r + 3, c - 2: c + 3]
            xs, ys = src.xy(rr.ravel(), cc.ravel())
            mine = s.height(*back.transform(np.asarray(xs), np.asarray(ys)))
            d.extend(mine - h.ravel())
    e = np.array(d)
    return {"terrain": terrain, "points": len(e), "median_m": float(np.median(e)), "rmse_m": float(np.sqrt(np.mean(e ** 2))),
            "p95_abs_m": float(np.quantile(np.abs(e), 0.95)), "max_abs_m": float(np.abs(e).max()), "source": s.manifest["source"]["url"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--terrain", default="hrdem1m")
    ap.add_argument("--points", type=int, default=400)
    a = ap.parse_args(argv)
    print(json.dumps(compare(a.terrain, a.points), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
