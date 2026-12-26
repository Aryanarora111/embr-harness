"""Numbers for gate G_geo_aoi: is the place written down, are both ends of the route in it, and may we use every file?"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from embr_twin.defaults import SITE
from embr_twin.geo.catalog import HERE, load_entry
from embr_twin.geo.dem import DATA_DIR, DATASETS, file_sha256
from embr_twin.geo.paths import Paths

NO_LICENCE = {"", "unknown", "none", "n/a", "tbd"}


def licences(node, where: str = "") -> dict[str, str]:
    """Every licence named anywhere in a description."""
    if isinstance(node, dict):
        out = {where or "file": str(node["licence"])} if "licence" in node else {}
        return out | {k: v for key, sub in node.items() for k, v in licences(sub, f"{where}.{key}".strip(".")).items()}
    return {}


def usable(text: str) -> bool:
    return text.strip().lower() not in NO_LICENCE


def files_in_use(data: Path = DATA_DIR) -> dict[str, dict[str, str]]:
    """Every data file the twin ships, with the licences its own description names."""
    out = {p.name: licences(json.loads(p.with_suffix(".manifest.json").read_text())) if p.with_suffix(".manifest.json").exists() else {}
           for p in sorted(data.glob("*.npz"))}
    for kind in ("routes", "weather"):
        out |= {f"{kind}/{p.name}": licences(json.loads(p.read_text())) for p in sorted((HERE / kind).glob("*.json"))}
    return out


def inside(bbox, lonlat) -> bool:
    return bbox[0] <= lonlat[0] <= bbox[2] and bbox[1] <= lonlat[1] <= bbox[3]


def route_record(site: dict, paths: Paths) -> dict[str, dict]:
    """For each named route: both ends in the box and on the terrain, and where every part of it comes from."""
    grid = np.load(DATASETS["hrdem1m"])
    west, north = float(grid["west_center_E"]), float(grid["north_center_N"])
    rows, cols = grid["heights_cm_dd"].shape
    out = {}
    for name, r in site["routes"].items():
        xy = np.asarray(paths.spec["routes"][name]["xy"], dtype=float)
        source = load_entry("map_sources", r["source"])
        out[name] = {"ends_in_box": inside(site["bbox_wgs84"], r["from_wgs84"]) and inside(site["bbox_wgs84"], r["to_wgs84"]),
                     "line_on_terrain": bool((xy[:, 0] >= west).all() and (xy[:, 0] <= west + (cols - 1) * float(grid["dx"])).all()
                                             and (xy[:, 1] <= north).all() and (xy[:, 1] >= north - (rows - 1) * float(grid["dy"])).all()),
                     "documented": all((r.get("from_basis"), r.get("to_basis"), source["url"], usable(source["licence"]), source["attribution"],
                                        paths.spec.get("release"), paths.spec.get("source") == r["source"])),
                     "length_m": paths.spec["routes"][name]["length_m"]}
    return out


def measure() -> dict:
    site, paths, files = load_entry("sites", SITE), Paths.load(SITE), files_in_use()
    routes = route_record(site, paths)
    changed = [p.name for p in DATASETS.values() if json.loads(p.with_suffix(".manifest.json").read_text())["npz_sha256"] != file_sha256(p)]
    if changed:
        raise RuntimeError(f"{changed} differ from the file their description was written for")
    return {"endpoints_inside_aoi": bool(routes) and all(r["ends_in_box"] and r["line_on_terrain"] for r in routes.values()),
            "sources_with_license": len({v for f in files.values() for v in f.values() if usable(v)}),
            "unlicensed_sources_used": sum(not f or not all(map(usable, f.values())) for f in files.values()),
            "route_source_documented": bool(routes) and all(r["documented"] for r in routes.values()),
            "details": {"routes": routes, "files": files, "box_status": site["status"]}}
