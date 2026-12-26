"""Bring mapped trails and roads into the terrain's coordinates, and work out the site's named routes.

    python -m embr_twin.geo.import_paths --site <site>                    # Overture Maps / OpenStreetMap
    python -m embr_twin.geo.import_paths --site <site> --file walk.geojson --licence "own GPS track"

Which map: geo/map_sources/<id>.json with "kind": "overture". Which routes: "routes" in geo/sites/<site>.json
(from, to, and why those points). Output: geo/routes/<site>.json, read with geo/paths.py.
To support another map service, write one function that returns features (see READERS); nothing else changes.

Needs pyproj, pyarrow and shapely (embr_twin/requirements-geo.txt). Reading the result needs none of them.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any, Callable

import numpy as np

from embr_twin.defaults import SITE
from embr_twin.geo.catalog import load_entry
from embr_twin.geo.paths import ROUTES, find_route, length

# A feature: {"id", "name", "class", "surface", "lonlat": [[lon, lat], ...], "nodes": [(id, fraction of length), ...]}
Feature = dict[str, Any]


def read_overture(source: dict[str, Any], bbox: tuple[float, float, float, float]) -> list[Feature]:
    import pyarrow.dataset as ds
    import pyarrow.fs as fs
    import shapely

    folder = source["url"].format(release=source["release"]).removeprefix("s3://")
    data = ds.dataset(folder, filesystem=fs.S3FileSystem(anonymous=True, region=source["region"]), format="parquet")
    west, south, east, north = bbox

    def edge(k):
        return ds.field("bbox", k)
    table = data.to_table(columns=["id", "names", "subtype", "class", "road_surface", "connectors", "geometry"],
                          filter=(edge("xmin") < east) & (edge("xmax") > west) & (edge("ymin") < north) & (edge("ymax") > south))
    out = []
    for r in table.to_pylist():
        if r["subtype"] != "road":
            continue
        surfaces = {s["value"] for s in r["road_surface"] or []}
        out.append({"id": r["id"], "name": (r["names"] or {}).get("primary"), "class": r["class"] or "unknown",
                    "surface": surfaces.pop() if len(surfaces) == 1 else "mixed" if surfaces else None,
                    "lonlat": [list(p[:2]) for p in shapely.from_wkb(r["geometry"]).coords],
                    "nodes": sorted(((c["connector_id"], c["at"]) for c in r["connectors"] or []), key=lambda c: c[1])})
    return sorted(out, key=lambda f: f["id"])


def read_geojson(path: Path) -> list[Feature]:
    """LineStrings from any GeoJSON file in WGS84. Lines are connected where they share an end point."""
    out = []
    for i, f in enumerate(json.loads(Path(path).read_text(encoding="utf-8"))["features"]):
        if f["geometry"]["type"] != "LineString":
            continue
        line, prop = [p[:2] for p in f["geometry"]["coordinates"]], f.get("properties") or {}
        out.append({"id": str(f.get("id", i)), "name": prop.get("name"), "class": prop.get("class", prop.get("highway", "path")),
                    "surface": prop.get("surface"), "lonlat": line,
                    "nodes": [(f"{p[0]:.7f},{p[1]:.7f}", at) for p, at in ((line[0], 0.0), (line[-1], 1.0))]})
    return out


READERS: dict[str, Callable[[dict[str, Any], tuple], list[Feature]]] = {"overture": read_overture}


def split(xy: np.ndarray, nodes: list[tuple[str, float]], label: str) -> list[tuple[list[str], np.ndarray]]:
    """Cut a line at its junctions, so every piece runs from one junction to the next."""
    along = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    total = along[-1]
    cuts = [(n, float(np.clip(at, 0, 1)) * total) for n, at in nodes]
    if not cuts or cuts[0][1] > 0.01:
        cuts.insert(0, (f"{label}:start", 0.0))
    if cuts[-1][1] < total - 0.01:
        cuts.append((f"{label}:end", total))
    out = []
    for (a, s0), (b, s1) in zip(cuts[:-1], cuts[1:]):
        if s1 - s0 < 1e-6:
            continue
        inside = xy[(along > s0 + 1e-6) & (along < s1 - 1e-6)]
        ends = [[np.interp(s, along, xy[:, 0]), np.interp(s, along, xy[:, 1])] for s in (s0, s1)]
        out.append(([a, b], np.vstack([ends[0], *inside, ends[1]])))
    return out


def build(site: dict[str, Any], features: list[Feature], origin: dict[str, Any]) -> dict[str, Any]:
    from pyproj import Transformer

    to_local = Transformer.from_crs(4326, site["crs"], always_xy=True)
    pieces = []
    for f in features:
        xy = np.column_stack(to_local.transform(*np.array(f["lonlat"], dtype=float).T))
        for nodes, part in split(xy, f["nodes"], f["id"]):
            pieces.append({"id": f["id"], "name": f["name"], "class": f["class"], "surface": f["surface"], "nodes": nodes, "xy": part})
    routes = {}
    for name, r in site.get("routes", {}).items():
        line, used = find_route(pieces, to_local.transform(*r["from_wgs84"]), to_local.transform(*r["to_wgs84"]))
        share: dict[str, float] = {}
        for i in dict.fromkeys(used):
            share[pieces[i]["name"] or f"unnamed {pieces[i]['class']}"] = 0.0
        for i in used:
            share[pieces[i]["name"] or f"unnamed {pieces[i]['class']}"] += length(pieces[i]["xy"])
        routes[name] = {**{k: v for k, v in r.items() if k != "source"}, "status": "SOURCE-REPORTED", "length_m": round(length(line), 1),
                        "along": [k for k, _ in sorted(share.items(), key=lambda kv: -kv[1])], "xy": np.round(line, 2).tolist()}
    names = sorted({n for p in pieces for n in p["nodes"]})
    short = {n: i for i, n in enumerate(names)}
    return {"site": site["id"], "crs": site["crs"], **origin,
            "imported_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "routes": routes,
            "paths": [{**p, "nodes": [short[n] for n in p["nodes"]], "xy": np.round(p["xy"], 2).tolist()} for p in pieces]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", default=SITE)
    ap.add_argument("--source", default="overture_paths")
    ap.add_argument("--file", type=Path, help="a GeoJSON file of lines instead of an online source")
    ap.add_argument("--licence", help="required with --file")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    site = load_entry("sites", a.site)
    if a.file:
        if not a.licence:
            ap.error("--file needs --licence: say where the file is from")
        features, origin = read_geojson(a.file), {"source": a.file.name, "licence": a.licence, "attribution": a.licence}
    else:
        s = load_entry("map_sources", a.source)
        features = READERS[s["kind"]](s, tuple(site["bbox_wgs84"]))
        origin = {k: s[k] for k in ("release", "licence", "attribution", "limits") if k in s}
        origin["source"] = s["id"]
    d = build(site, features, origin)
    out = a.out or ROUTES / f"{site['id']}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    head = json.dumps({k: v for k, v in d.items() if k != "paths"}, indent=1, ensure_ascii=False)
    rows = ",\n".join("  " + json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in d["paths"])
    out.write_text(head[:-2] + ',\n "paths": [\n' + rows + "\n ]\n}\n", encoding="utf-8")
    for k, r in d["routes"].items():
        print(f"{k}: {r['length_m']} m along {', '.join(r['along'])}")
    print(f"{len(d['paths'])} pieces -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
