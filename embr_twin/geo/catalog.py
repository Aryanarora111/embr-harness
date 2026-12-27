"""The data files that say where open data comes from: elevation sources, map sources and sites.

Adding a source or a place means adding one JSON file here; the importers read them by name or by path.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REQUIRED = {"sources": ("id", "name", "url", "spacing_m", "surface", "vertical_datum", "licence", "attribution"),
            "map_sources": ("id", "kind", "name", "url", "licence", "attribution"),
            "sites": ("id", "status", "bbox_wgs84", "crs", "waypoints_wgs84")}


def load_entry(kind: str, name_or_path: str | Path) -> dict[str, Any]:
    """Read an entry by name (geo/<kind>/<name>.json) or from any JSON path, and check it."""
    p = Path(name_or_path)
    p = p if p.suffix else HERE / kind / f"{name_or_path}.json"
    if not p.exists():
        raise FileNotFoundError(f"no {kind[:-1]} {name_or_path!r}; known: {names(kind)}")
    d = json.loads(p.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED[kind] if k not in d]
    if missing:
        raise ValueError(f"{p.name} lacks {missing}")
    return d


def names(kind: str) -> list[str]:
    return sorted(p.stem for p in (HERE / kind).glob("*.json"))
