"""Build the 1 m bare-earth Quail Ridge grid from Natural Resources Canada's HRDEM lidar DTM.

    python -m embr_twin.geo.build_hrdem      # streams only the AOI window (seconds to a minute)

Source: CanElevation Series, HRDEM project `BC-Okanagan_2018-1m`, `-dtm.tif`, a cloud-optimised
GeoTIFF in EPSG:3979. The window is resampled (bilinear) to a 1 m EPSG:2955 grid that covers the
same extent as the Copernicus grid, so both can be compared cell for cell.

What this DTM is and is not:
  * bare earth: vegetation and buildings are removed. It does not show rocks, logs or trail tread.
  * flown in 2018: later earthworks and construction are missing.
  * heights are CGVD2013 according to the HRDEM product specification; the file itself carries no
    vertical CRS. No transform to EGM2008 is applied. Local patches are relative to their own
    centre, so a constant offset cancels there, but do not mix absolute heights with GLO-30.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import urllib.request
from pathlib import Path

import numpy as np

from embr_twin.geo import aoi
from embr_twin.geo.build_dem import DATA_DIR, sha256
from embr_twin.geo.dem import DEM, encode_cm

PROJECT = "BC-Okanagan_2018-1m"
URL = f"https://canelevation-dem.s3.ca-central-1.amazonaws.com/hrdem-lidar/{PROJECT}-dtm.tif"
OUT = DATA_DIR / "quail_ridge_hrdem1m.npz"
ATTRIBUTION = "Contains information licensed under the Open Government Licence - Canada (Natural Resources Canada, HRDEM CanElevation Series)."


def build(url: str = URL, out: Path = OUT, spacing: float = 1.0) -> dict:
    import rasterio
    from pyproj import Transformer
    from rasterio.enums import Resampling
    from rasterio.warp import reproject

    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    w, s, e, n = DEM.load().bounds_EN()
    ncol, nrow = int(round((e - w) / spacing)) + 1, int(round((n - s) / spacing)) + 1
    dst = np.full((nrow, ncol), np.nan, dtype=np.float32)
    path = f"/vsicurl/{url}" if url.startswith("http") else url
    with rasterio.open(path) as src:
        src_info = {"crs": str(src.crs), "shape": list(src.shape), "nodata": src.nodata,
                    "acquired": src.tags().get("TIFFTAG_DATETIME")}
        reproject(rasterio.band(src, 1), dst, src_nodata=src.nodata, dst_nodata=np.nan,
                  dst_transform=rasterio.transform.from_origin(w - spacing / 2, n + spacing / 2, spacing, spacing),
                  dst_crs=aoi.PROJECTED_CRS, resampling=Resampling.bilinear)
    missing = int(np.sum(~np.isfinite(dst)))
    if missing:
        raise RuntimeError(f"{missing} NoData cells in the AOI; refusing to fill them")
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, heights_cm_dd=encode_cm(dst), west_center_E=w, north_center_N=n, dx=spacing, dy=spacing)
    head = {}
    if url.startswith("http"):
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
            head = {k: r.headers.get(k) for k in ("ETag", "Last-Modified", "Content-Length")}
    tf = Transformer.from_crs("EPSG:4326", aoi.PROJECTED_CRS, always_xy=True)
    wp = {k: {"lon": lo, "lat": la, "E": float(tf.transform(lo, la)[0]), "N": float(tf.transform(lo, la)[1])}
          for k, (lo, la) in aoi.WAYPOINTS_WGS84.items()}
    m = {
        "aoi_id": aoi.AOI_ID, "aoi_status": aoi.STATUS, "bbox_wgs84": list(aoi.BBOX_WGS84),
        "source": {"name": f"NRCan HRDEM lidar DTM, project {PROJECT}", "url": url, "http": head, "file": src_info,
                   "whole_file_sha256": None, "whole_file_note": "30 GB file, only the AOI window is read; ETag identifies it",
                   "vertical_datum": "CGVD2013 (SOURCE-REPORTED, not encoded in the file)",
                   "vertical_transform": "none applied; offset to EGM2008 UNVERIFIED",
                   "surface": "DTM (bare earth)", "licence": "Open Government Licence - Canada", "attribution": ATTRIBUTION},
        "grid": {"crs": aoi.PROJECTED_CRS, "spacing_m": spacing, "nrow": nrow, "ncol": ncol, "west_center_E": w,
                 "north_center_N": n, "resampling": "bilinear", "height_quantum_m": 0.01,
                 "pixel_convention": "row 0 north, values at pixel centres = grid vertices"},
        "stats_m": {"min": float(dst.min()), "max": float(dst.max()), "mean": float(dst.mean())},
        "waypoints": wp, "waypoint_status": aoi.STATUS, "npz_sha256": sha256(out),
        "built_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "status": "REAL_1M_BARE_EARTH",
    }
    out.with_suffix(".manifest.json").write_text(json.dumps(m, indent=2) + "\n")
    return m


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=URL, help="HRDEM DTM (https URL or local file)")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    m = build(a.url, a.out)
    print(json.dumps({k: m[k] for k in ("source", "grid", "stats_m", "npz_sha256")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
