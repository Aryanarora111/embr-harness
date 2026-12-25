"""Bring any open elevation data into the simulator: one importer, sources and sites are data files.

    python -m embr_twin.geo.import_terrain --source hrdem1m --site quail_ridge     # 1 m lidar, Quail Ridge
    python -m embr_twin.geo.import_terrain --source cop30 --bbox LON0 LAT0 LON1 LAT1 --crs EPSG:32611 --name my_hill
    python -m embr_twin.geo.import_terrain --source my_source.json --site my_site.json
    python -m embr_twin.geo.import_terrain --file survey.tif --licence "own survey" --name my_hill --bbox ... --crs ...
    python -m embr_twin.geo.import_terrain --list

The result is embr_twin/data/<site>_<source>.npz plus a manifest (hashes, licence, datum). Use it
anywhere a terrain name is accepted: `"terrain": "<site>_<source>"` in a scene prior, or a path.

A source file (geo/sources/*.json) needs: id, name, url (may hold {tile} or {z}/{x}/{y}), spacing_m,
surface, vertical_datum, licence, attribution. A site file (geo/sites/*.json) needs: id, status,
bbox_wgs84, crs, waypoints_wgs84. Only the part of the raster inside the site is read, so a 30 GB
cloud-optimised GeoTIFF is fine. Heights are kept in the source's own vertical datum; local patches
are relative to their centre, so a constant offset cancels, but do not mix absolute heights.

Needs rasterio and pyproj (embr_twin/requirements-geo.txt). Loading needs neither.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

from embr_twin.geo.dem import DATA_DIR, encode_cm, file_sha256

HERE = Path(__file__).resolve().parent
REQUIRED = {"sources": ("id", "name", "url", "spacing_m", "surface", "vertical_datum", "licence", "attribution"),
            "sites": ("id", "status", "bbox_wgs84", "crs", "waypoints_wgs84")}


def load_entry(kind: str, name_or_path: str | Path) -> dict[str, Any]:
    """Read a source or site by name (geo/<kind>/<name>.json) or from any JSON path, and check it."""
    p = Path(name_or_path)
    p = p if p.suffix else HERE / kind / f"{name_or_path}.json"
    if not p.exists():
        raise FileNotFoundError(f"no {kind[:-1]} {name_or_path!r}; known: {names(kind)}")
    d = json.loads(p.read_text())
    missing = [k for k in REQUIRED[kind] if k not in d]
    if missing:
        raise ValueError(f"{p.name} lacks {missing}")
    return d


def names(kind: str) -> list[str]:
    return sorted(p.stem for p in (HERE / kind).glob("*.json"))


def copernicus_tile(lon: float, lat: float) -> str:
    """Copernicus GLO-30 tile name covering a point (1 x 1 degree, named by its SW corner)."""
    la, lo = math.floor(lat), math.floor(lon)
    return (f"Copernicus_DSM_COG_10_{'N' if la >= 0 else 'S'}{abs(la):02d}_00_"
            f"{'E' if lo >= 0 else 'W'}{abs(lo):03d}_00_DEM")


def _xyz(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    return (int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n))


def urls_for(source: dict[str, Any], bbox) -> list[str]:
    """Every file of the source that touches the box."""
    lon0, lat0, lon1, lat1 = bbox
    scheme, url = source.get("tiles"), str(source["url"])
    if scheme is None:
        return [url]
    if scheme == "copernicus_1deg":
        return [url.format(tile=copernicus_tile(lo, la)) for la in range(math.floor(lat0), math.floor(lat1) + 1)
                for lo in range(math.floor(lon0), math.floor(lon1) + 1)]
    if scheme == "xyz":
        z = int(source["zoom"])
        (x0, y1), (x1, y0) = _xyz(lon0, lat0, z), _xyz(lon1, lat1, z)
        return [url.format(z=z, x=x, y=y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
    raise ValueError(f"unknown tile scheme {scheme!r}")


def grid_for(site: dict[str, Any], spacing: float, snap: float = 10.0) -> tuple[float, float, int, int]:
    """West and north vertex, rows and columns covering the box. Corners snap to `snap` metres, so
    grids of different spacing over one site share their corners and can be compared cell for cell."""
    from pyproj import Transformer

    lon0, lat0, lon1, lat1 = site["bbox_wgs84"]
    xs, ys = Transformer.from_crs("EPSG:4326", site["crs"], always_xy=True).transform(
        [lon0, lon1, lon0, lon1], [lat0, lat0, lat1, lat1])
    snap = max(snap, spacing)
    w, e = math.floor(min(xs) / snap) * snap, math.ceil(max(xs) / snap) * snap
    s, n = math.floor(min(ys) / snap) * snap, math.ceil(max(ys) / snap) * snap
    return w, n, int(round((n - s) / spacing)) + 1, int(round((e - w) / spacing)) + 1


def _head(url: str) -> dict[str, str | None]:
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
        return {k: r.headers.get(k) for k in ("ETag", "Last-Modified", "Content-Length")}


def build(source: dict[str, Any], site: dict[str, Any], out: Path | None = None, spacing: float | None = None) -> dict:
    """Resample the source onto the site's grid, write the .npz and its manifest, return the manifest."""
    import rasterio
    from pyproj import Transformer
    from rasterio.enums import Resampling
    from rasterio.warp import reproject

    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    out = Path(out or DATA_DIR / f"{site['id']}_{source['id']}.npz")
    spacing = float(spacing or source["spacing_m"])
    w, n, nrow, ncol = grid_for(site, spacing)
    how = source.get("resampling", "bilinear")
    dst = np.full((nrow, ncol), np.nan, dtype=np.float32)
    files = []
    for url in urls_for(source, site["bbox_wgs84"]):
        remote = url.startswith("http")
        part = np.full_like(dst, np.nan)
        with rasterio.open(f"/vsicurl/{url}" if remote else url) as src:
            # Pixel centres sit on the grid vertices (reference/terrain_hfield.py convention).
            reproject(rasterio.band(src, 1), part, src_nodata=src.nodata, dst_nodata=np.nan, dst_crs=site["crs"],
                      dst_transform=rasterio.transform.from_origin(w - spacing / 2, n + spacing / 2, spacing, spacing),
                      resampling=Resampling[how])
            files.append({"url": url if remote else Path(url).name, "crs": str(src.crs), "shape": list(src.shape),
                          "nodata": src.nodata, "acquired": src.tags().get("TIFFTAG_DATETIME"),
                          **({"http": _head(url)} if remote else {"sha256": file_sha256(Path(url))})})
        dst = np.where(np.isfinite(dst), dst, part)
    missing = int(np.sum(~np.isfinite(dst)))
    if missing:
        raise RuntimeError(f"{missing} cells without data inside the site; refusing to fill them")
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, heights_cm_dd=encode_cm(dst), west_center_E=w, north_center_N=n, dx=spacing, dy=spacing)
    tf = Transformer.from_crs("EPSG:4326", site["crs"], always_xy=True)
    points = {k: dict(zip(("lon", "lat", "E", "N"), (lo, la, *map(float, tf.transform(lo, la)))))
              for k, (lo, la) in site["waypoints_wgs84"].items()}
    manifest = {
        "aoi_id": site.get("aoi_id", site["id"]), "aoi_status": site["status"], "bbox_wgs84": list(site["bbox_wgs84"]),
        "source": {k: source.get(k) for k in ("id", "name", "url", "surface", "vertical_datum", "licence",
                                              "attribution", "limits")} | {
            "vertical_transform": "none applied; offset to other datums UNVERIFIED", "files": files},
        "grid": {"crs": site["crs"], "spacing_m": spacing, "nrow": nrow, "ncol": ncol, "west_center_E": w,
                 "north_center_N": n, "resampling": how, "height_quantum_m": 0.01,
                 "pixel_convention": "row 0 north, values at pixel centres = grid vertices"},
        "stats_m": {"min": float(dst.min()), "max": float(dst.max()), "mean": float(dst.mean())},
        "waypoints": points, "waypoint_status": site["status"], "npz_sha256": file_sha256(out),
        "built_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    out.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default="hrdem1m", help="name in geo/sources or a JSON file")
    ap.add_argument("--file", help="a local GeoTIFF instead of a catalogued source")
    ap.add_argument("--licence", default="UNKNOWN", help="with --file")
    ap.add_argument("--surface", default="UNKNOWN", help="with --file: DTM (bare earth) or DSM")
    ap.add_argument("--site", default="quail_ridge", help="name in geo/sites or a JSON file")
    ap.add_argument("--bbox", type=float, nargs=4, metavar=("LON0", "LAT0", "LON1", "LAT1"), help="any other place")
    ap.add_argument("--crs", help="with --bbox: a metric CRS, e.g. EPSG:2955 for the BC interior")
    ap.add_argument("--name", help="with --bbox: site id")
    ap.add_argument("--spacing", type=float)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--list", action="store_true", help="show known sources and sites")
    a = ap.parse_args(argv)
    if a.list:
        for kind in ("sources", "sites"):
            for n in names(kind):
                d = load_entry(kind, n)
                print(f"{kind[:-1]:7s} {n:16s} {d.get('name', d.get('aoi_id', ''))}")
        return 0
    if a.bbox:
        if not (a.crs and a.name):
            ap.error("--bbox needs --crs and --name")
        site = {"id": a.name, "status": "USER_BBOX", "bbox_wgs84": a.bbox, "crs": a.crs, "waypoints_wgs84": {}}
    else:
        site = load_entry("sites", a.site)
    if a.file:
        if not a.spacing:
            ap.error("--file needs --spacing")
        source = {"id": Path(a.file).stem, "name": Path(a.file).name, "url": a.file, "spacing_m": a.spacing,
                  "surface": a.surface, "vertical_datum": "UNKNOWN", "licence": a.licence, "attribution": a.licence}
    else:
        source = load_entry("sources", a.source)
    m = build(source, site, a.out, a.spacing)
    print(json.dumps({k: m[k] for k in ("source", "grid", "stats_m", "npz_sha256")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
