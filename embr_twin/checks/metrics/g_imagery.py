"""Numbers for gate G_imagery: is the aerial photo in the right place, and may it be used.

There is no photo yet: the open servers that hold one could not be reached from the machines this was built on. When there is
one, put it in embr_twin/data as <site>_ortho.jpg (or .png) with <site>_ortho.manifest.json beside it:

    {"kind": "orthophoto", "image_sha256": "...", "source": {"name": "...", "url": "https://...", "licence": "..."},
     "grid": {"crs": "EPSG:2955", "west_E": 0.0, "north_N": 0.0, "pixel_m": 0.2},
     "landmarks": [{"name": "gate post", "pixel": [row, column], "EN": [east, north], "EN_from": "where that position comes from"}]}

`pixel` is where the landmark is seen in the photo and `EN` where it is by another source, such as the lidar survey or the map.
At least three landmarks, not all in one corner.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from embr_twin.geo.dem import DATA_DIR, file_sha256

NAMES = ("ortho_landmark_err_m", "license_recorded")


def photo(folder: Path) -> Path | None:
    found = [p for p in sorted(folder.glob("*.manifest.json")) if json.loads(p.read_text()).get("kind") == "orthophoto"]
    return found[0] if found else None


def check(manifest: Path) -> dict:
    m = json.loads(manifest.read_text())
    stem = manifest.name.removesuffix(".manifest.json")
    image = next((p for p in manifest.parent.glob(stem + ".*") if p.suffix in (".jpg", ".png", ".tif")), None)
    if image is None or file_sha256(image) != m["image_sha256"]:
        raise ValueError(f"the image of {manifest.name} is missing or not the one described")
    g, marks = m["grid"], m["landmarks"]
    if len(marks) < 3 or not all(q.get("EN_from") for q in marks):
        raise ValueError("at least three landmarks are needed, each with the source of its position")
    spread = max(math.dist(a["EN"], b["EN"]) for a in marks for b in marks)
    if spread < 100:
        raise ValueError(f"the landmarks lie within {spread:.0f} m of each other; that says nothing about the rest of the photo")
    off = {q["name"]: math.dist((g["west_E"] + (q["pixel"][1] + 0.5) * g["pixel_m"], g["north_N"] - (q["pixel"][0] + 0.5) * g["pixel_m"]), q["EN"]) for q in marks}
    src = m["source"]
    return {"ortho_landmark_err_m": max(off.values()), "details": {"photo": image.name, "source": src, "error_per_landmark_m": off},
            "license_recorded": src.get("licence", "").strip().lower() not in ("", "unknown", "tbd") and src.get("url", "").startswith("https://")}


def measure(folder: Path = DATA_DIR) -> dict:
    found = photo(folder)
    if found is None:
        return {**{n: None for n in NAMES}, "details": {"status": "UNAVAILABLE", "why": "no aerial photo in embr_twin/data; what is needed is described in " + __name__}}
    return check(found)
