"""The default area of interest, read from its file in sites/ (the one place that defines it).

STATUS: ESTIMATED. The coordinates were not digitised from a licensed map; see the file's status_note.
"""
from __future__ import annotations

import json
from pathlib import Path

from embr_twin.defaults import SITE

_SITE = json.loads((Path(__file__).resolve().parent / "sites" / f"{SITE}.json").read_text())

AOI_ID = _SITE["aoi_id"]
STATUS = _SITE["status"]
BBOX_WGS84 = tuple(_SITE["bbox_wgs84"])  # lon_min, lat_min, lon_max, lat_max (EPSG:4326)
WAYPOINTS_WGS84 = {k: tuple(v) for k, v in _SITE["waypoints_wgs84"].items()}  # name -> (lon, lat)
PROJECTED_CRS = _SITE["crs"]
