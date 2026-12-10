"""Area of interest: UBC Okanagan Upper Cascades -> Pine Trail -> Quail Ridge, Kelowna BC.

STATUS: ESTIMATED. These coordinates were not digitised from a licensed map. They are
best-effort estimates made without access to OpenStreetMap or City of Kelowna GIS (both
blocked from the build container). The bounding box is deliberately generous so that the
true route lies inside it. Gate G_geo_aoi stays open until the waypoints are digitised on
the Mac from a cited source and this file is updated (keep `status` honest).
"""
from __future__ import annotations

AOI_ID = "upper_cascades_quail_ridge"
STATUS = "ESTIMATED"

# lon_min, lat_min, lon_max, lat_max (EPSG:4326)
BBOX_WGS84 = (-119.410, 49.928, -119.355, 49.957)

# name -> (lon, lat). Uncertainty is roughly +-300 m.
WAYPOINTS_WGS84 = {
    "ubco_campus_centre": (-119.3956, 49.9398),
    "upper_cascades_residence_est": (-119.3925, 49.9408),
    "quail_ridge_est": (-119.3720, 49.9460),
}

# NAD83(CSRS) / UTM zone 11N is the project CRS (knowledge/05_TERRAIN_NORMALIZATION.md).
PROJECTED_CRS = "EPSG:2955"
