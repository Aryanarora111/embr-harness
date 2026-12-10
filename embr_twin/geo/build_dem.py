"""Build the Quail Ridge terrain grid from the Copernicus GLO-30 DEM.

    python -m embr_twin.geo.build_dem            # downloads the 1x1 degree tile (~40 MB) once
    python -m embr_twin.geo.build_dem --tile path/to/Copernicus_DSM_COG_10_N49_00_W120_00_DEM.tif

Output: embr_twin/data/quail_ridge_cop30.npz plus a .manifest.json with hashes, CRS,
resolution and licence. Needs rasterio and pyproj (embr_twin/requirements-geo.txt).

What this DEM is and is not:
  * Copernicus GLO-30 is a 1 arc-second (~30 m) DIGITAL SURFACE MODEL. It includes
    buildings and tree canopy, so it is not bare earth and it cannot show trails, rocks or
    curbs. It is the coarse, real base layer for corridor-scale slopes only.
  * Heights are EGM2008 geoid heights, not CGVD2013. The offset near Kelowna is small but
    unmeasured here; record it before mixing this with LidarBC / NRCan HRDEM.
  * Replace or fuse with 1 m LidarBC DTM on the Mac (G_terrain_patch).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np

from embr_twin.geo import aoi

TILE_NAME = "Copernicus_DSM_COG_10_N49_00_W120_00_DEM"
TILE_URL = f"https://copernicus-dem-30m.s3.amazonaws.com/{TILE_NAME}/{TILE_NAME}.tif"
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
OUT_NPZ = DATA_DIR / "quail_ridge_cop30.npz"
ATTRIBUTION = (
    "Contains Copernicus DEM GLO-30 data. Produced using Copernicus WorldDEM-30 "
    "(c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018 provided under "
    "COPERNICUS by the European Union and ESA; all rights reserved."
)
GRID_SPACING_M = 10.0


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(tile: Path, out: Path = OUT_NPZ, spacing: float = GRID_SPACING_M) -> dict:
    import rasterio
    from pyproj import Transformer
    from rasterio.enums import Resampling
    from rasterio.warp import reproject

    lon0, lat0, lon1, lat1 = aoi.BBOX_WGS84
    tf = Transformer.from_crs("EPSG:4326", aoi.PROJECTED_CRS, always_xy=True)
    xs, ys = tf.transform([lon0, lon1, lon0, lon1], [lat0, lat0, lat1, lat1])
    e0 = np.floor(min(xs) / spacing) * spacing
    e1 = np.ceil(max(xs) / spacing) * spacing
    n0 = np.floor(min(ys) / spacing) * spacing
    n1 = np.ceil(max(ys) / spacing) * spacing
    ncol = int(round((e1 - e0) / spacing)) + 1
    nrow = int(round((n1 - n0) / spacing)) + 1
    # Pixel centres sit on the grid vertices (reference/terrain_hfield.py convention).
    dst_transform = rasterio.transform.from_origin(e0 - spacing / 2, n1 + spacing / 2, spacing, spacing)
    dst = np.full((nrow, ncol), np.nan, dtype=np.float32)
    with rasterio.open(tile) as src:
        reproject(
            source=rasterio.band(src, 1),
            destination=dst,
            dst_transform=dst_transform,
            dst_crs=aoi.PROJECTED_CRS,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        src_crs = str(src.crs)
    if not np.all(np.isfinite(dst)):
        raise RuntimeError(f"{int(np.sum(~np.isfinite(dst)))} NoData cells in AOI")
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out,
        heights=dst,
        west_center_E=np.float64(e0),
        north_center_N=np.float64(n1),
        dx=np.float64(spacing),
        dy=np.float64(spacing),
    )
    manifest = {
        "aoi_id": aoi.AOI_ID,
        "aoi_status": aoi.STATUS,
        "bbox_wgs84": list(aoi.BBOX_WGS84),
        "source": {
            "name": "Copernicus DEM GLO-30 (DSM)",
            "url": TILE_URL,
            "tile": TILE_NAME,
            "tile_sha256": sha256(tile),
            "src_crs": src_crs,
            "vertical_datum": "EGM2008",
            "surface": "DSM (includes buildings and canopy)",
            "licence": "Copernicus DEM licence (free, attribution required)",
            "attribution": ATTRIBUTION,
        },
        "grid": {
            "crs": aoi.PROJECTED_CRS,
            "spacing_m": spacing,
            "nrow": nrow,
            "ncol": ncol,
            "west_center_E": e0,
            "north_center_N": n1,
            "resampling": "bilinear",
            "pixel_convention": "row 0 north, values at pixel centres = grid vertices",
        },
        "stats_m": {
            "min": float(dst.min()),
            "max": float(dst.max()),
            "mean": float(dst.mean()),
        },
        "waypoints": {
            name: {"lon": lon, "lat": lat, "E": float(tf.transform(lon, lat)[0]), "N": float(tf.transform(lon, lat)[1])}
            for name, (lon, lat) in aoi.WAYPOINTS_WGS84.items()
        },
        "waypoint_status": aoi.STATUS,
        "npz_sha256": sha256(out),
        "built_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "status": "REAL_COARSE",
    }
    out.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tile", type=Path, help="local copy of the Copernicus tile (else downloaded)")
    ap.add_argument("--cache", type=Path, default=Path("data/raw"), help="download folder (git-ignored)")
    ap.add_argument("--out", type=Path, default=OUT_NPZ)
    ap.add_argument("--spacing", type=float, default=GRID_SPACING_M)
    a = ap.parse_args(argv)
    tile = a.tile
    if tile is None:
        tile = a.cache / f"{TILE_NAME}.tif"
        if not tile.exists():
            tile.parent.mkdir(parents=True, exist_ok=True)
            print(f"downloading {TILE_URL}")
            urllib.request.urlretrieve(TILE_URL, tile)
    m = build(tile, a.out, a.spacing)
    print(json.dumps({k: m[k] for k in ("grid", "stats_m", "npz_sha256")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
