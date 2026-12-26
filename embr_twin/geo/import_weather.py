"""How often it is dry, wet or snowy at the site, by month, from the nearest weather station's daily records.

    python -m embr_twin.geo.import_weather --site <site>

The station and the rain limit are in geo/sites/<site>.json under "weather". Output: geo/weather/<site>.json.
Forecasts use it to turn "chance on wet ground" and "chance on dry ground" into a chance per month.
Needs nothing beyond the standard library.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import statistics
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

from embr_twin.defaults import SITE
from embr_twin.geo.catalog import HERE, load_entry

WEATHER = HERE / "weather"


def monthly(text: str, wet_mm: float) -> dict[str, Any]:
    """GHCN by-station CSV to shares of days per month. Values that failed NOAA's quality checks are left out."""
    rain, snow = defaultdict(list), defaultdict(list)
    days = set()
    for r in csv.DictReader(io.StringIO(text)):
        if r["Q_FLAG"]:
            continue
        month = int(r["DATE"][4:6])
        if r["ELEMENT"] == "PRCP":  # tenths of a millimetre
            rain[month].append(float(r["DATA_VALUE"]) / 10 >= wet_mm)
            days.add(r["DATE"])
        elif r["ELEMENT"] == "SNWD":  # millimetres
            snow[month].append(float(r["DATA_VALUE"]) / 1000)
    if not days:
        raise ValueError("no usable rain records")

    def share(v: list[bool]) -> float | None:
        return round(sum(v) / len(v), 4) if v else None

    def spread(v: list[float]) -> list[float] | None:
        """Depth on days with snow. Below 20 readings a spread says little."""
        return [round(statistics.quantiles(v, n=20, method="inclusive")[i], 3) for i in (0, 9, 18)] if len(v) >= 20 else None
    return {"first_day": min(days), "last_day": max(days),
            "months": {str(m): {"wet_share": share(rain[m]), "days": len(rain[m]), "snow_on_ground_share": share([d > 0 for d in snow[m]]),
                                "snow_readings": len(snow[m]), "snow_depth_m_p05_p50_p95": spread([d for d in snow[m] if d > 0])} for m in range(1, 13)}}


def load(site: str) -> dict[str, Any]:
    return json.loads((WEATHER / f"{site}.json").read_text(encoding="utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", default=SITE)
    ap.add_argument("--source", default="ghcn_daily")
    a = ap.parse_args(argv)
    site, s = load_entry("sites", a.site), load_entry("map_sources", a.source)
    w = site["weather"]
    with urllib.request.urlopen(s["url"].format(station=w["station"]), timeout=120) as f:
        text = f.read().decode()
    out = WEATHER / f"{site['id']}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"site": site["id"], "source": s["id"], **{k: s[k] for k in ("licence", "attribution", "limits")}, **w,
                               "imported_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                               **monthly(text, w["wet_mm"])}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
