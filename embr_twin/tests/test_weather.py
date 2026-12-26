"""Weather records to shares of days, and those shares to a chance per month."""
import pytest

from embr_twin.forecast.analysis import by_month
from embr_twin.geo.import_weather import load, monthly

HEAD = "ID,DATE,ELEMENT,DATA_VALUE,M_FLAG,Q_FLAG,S_FLAG,OBS_TIME\n"


def test_rain_is_in_tenths_and_flagged_values_are_dropped():
    rows = [("20200601", "PRCP", 10, ""), ("20200602", "PRCP", 9, ""), ("20200603", "PRCP", 500, "X"), ("20200101", "SNWD", 20, ""), ("20200102", "SNWD", 0, "")]
    m = monthly(HEAD + "".join(f"S,{d},{e},{v},,{q},C,\n" for d, e, v, q in rows), wet_mm=1.0)["months"]
    assert m["6"] == {"wet_share": 0.5, "days": 2, "snow_on_ground_share": None, "snow_readings": 0, "snow_depth_m_p05_p50_p95": None}
    assert m["1"]["snow_on_ground_share"] == 0.5 and m["1"]["wet_share"] is None


def test_month_chance_is_the_weighted_mean():
    rows = [{"scenario": s, "draw": k, "episode": 0, "outcome": "success" if ok(k) else "no_progress"}
            for s, ok in (("dry", lambda k: True), ("wet", lambda k: k % 2 == 0)) for k in range(20)]
    w = {"months": {"6": {"wet_share": 0.2, "snow_on_ground_share": None}, "7": {"wet_share": None, "snow_on_ground_share": None}}}
    out = by_month(rows, w, "dry", "wet")
    assert [m["month"] for m in out] == [6] and out[0]["success"] == pytest.approx(0.9)
    assert out[0]["ci90"][0] <= 0.9 <= out[0]["ci90"][1]


def test_shipped_records_cover_every_month():
    w = load("quail_ridge")
    assert w["attribution"] and all(m["days"] > 250 for m in w["months"].values())


def test_snow_depth_counts_only_days_with_snow():
    text = HEAD + "S,20200101,PRCP,0,,,C,\n" + "".join(f"S,202001{i + 1:02d},SNWD,{v},,,C,\n" for i, v in enumerate([0] * 5 + [100] * 25))
    assert monthly(text, wet_mm=1.0)["months"]["1"]["snow_depth_m_p05_p50_p95"] == [0.1, 0.1, 0.1]
