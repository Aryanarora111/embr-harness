"""The path for the physical rover: empty sheets, logs marked as real, and no trust before a fit on real drives."""
import csv
import json
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("embr_local_sim")
pytest.importorskip("pyarrow")
from embr_twin.rover import field  # noqa: E402

DOCS = Path(__file__).resolve().parents[2] / "docs" / "january"


def _csv(path, seconds=21, **more):
    t = np.arange(int(seconds * 50)) * 0.02
    cols = {"t": t, "request_v": t * 0, "request_w": t * 0 + 0.2, "wheel_v": t * 0, "gyro_z": t * 0 + 0.2, **more}
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(zip(*cols.values()))
    return path


def test_new_sheets_hold_no_measurement_and_are_never_overwritten(tmp_path):
    field.new(tmp_path / "a")
    m = json.loads((tmp_path / "a" / "measurements.json").read_text())
    entries = [e for g in ("rover", "drive", "world", "shape", "parts") for e in m[g].values()]
    assert len(entries) > 20 and all(e["measured"] is None and e["uncertainty"] is None for e in entries)
    with pytest.raises(ValueError, match="not empty"):
        field.new(tmp_path / "a")


def test_printed_pages_are_the_ones_the_code_writes():
    for name, page in field.PAGES.items():
        assert (DOCS / name).read_text(encoding="utf-8") == page(), f"run: python -m embr_twin field pages ({name})"


def test_the_sheet_asks_for_everything_the_team_owes_us_and_gives_no_estimate():
    text = field.sheet() + field.how_to()
    questions = (DOCS.parents[1] / "embr_harness" / "requirements" / "UNRESOLVED_QUESTIONS.md").read_text(encoding="utf-8")
    for q in (q for row, _ in field.ASK for q in row.split(", ")):
        assert f"| {q} |" in questions
    for value in field.measure.template()["rover"].values():
        middle = value["estimate_p05_p50_p95"]
        assert str(middle[1] if isinstance(middle, list) else middle) not in text


def test_a_drive_becomes_a_robot_log_the_fit_can_read(tmp_path):
    from embr_twin.calibration.fit import load

    field.new(tmp_path / "a")
    gap = [1.5 if i % 50 == 0 else "" for i in range(21 * 50)]
    p = field.log(_csv(tmp_path / "x.csv", gnss_e=gap), tmp_path / "a", "turns", "embr_01", slope_deg=0.5)
    got = load(p)
    assert (got["source"], got["slope_deg"], got["heading_deg"]) == ("robot", 0.5, 0.0)
    cols, meta = field.fmt.read(p)
    assert np.isnan(cols["gnss_e"]).sum() == 21 * 49 and meta["rover"] == "embr_01" and "WARNING" not in meta["notes"]
    with pytest.raises(ValueError, match="exists already"):
        field.log(_csv(tmp_path / "x.csv"), tmp_path / "a", "turns", "embr_01")
    short = field.log(_csv(tmp_path / "y.csv", seconds=3), tmp_path / "a", "curves", "embr_01")
    assert "WARNING" in field.fmt.read(short)[1]["notes"]


def test_a_broken_table_is_refused_with_its_place(tmp_path):
    field.new(tmp_path / "a")
    with pytest.raises(ValueError, match="row 3, gyro_z: 'fast' is not a number"):
        field.log(_csv(tmp_path / "x.csv", gyro_z=["0", "fast"] + ["0"] * 1048), tmp_path / "a", "turns", "r")
    with pytest.raises(ValueError, match="unknown column speed"):
        field.log(_csv(tmp_path / "y.csv", speed=[0] * 1050), tmp_path / "a", "turns", "r")


def test_status_walks_through_the_steps_and_never_trusts_a_practice_run(tmp_path):
    a = tmp_path / "a"
    field.new(a)
    s = field.status(a)
    assert "weigh" in s["next"] and s["measured"] == [] and s["odds_are"] == "simulator odds"
    m = json.loads((a / "measurements.json").read_text())
    m["rover"]["mass_kg"].update(measured=48.0, uncertainty=0.5)
    (a / "measurements.json").write_text(json.dumps(m))
    assert "rover build" in field.status(a)["next"]
    for name in field.drives():
        field.log(_csv(tmp_path / f"{name}.csv"), a, name, "embr_01")
    s = field.status(a)
    assert s["missing_drives"] == [] and "calibration.fit" in s["next"] and s["next"].count(".parquet") == 6
    for trust, source, odds in (("yes", ["simulation"], "simulator odds"), ("no: x", ["robot"], "simulator odds"), ("yes", ["robot"], "checked against real drives")):
        (a / "fit.json").write_text(json.dumps({"trust": trust, "source": source}))
        assert field.status(a)["odds_are"] == odds
