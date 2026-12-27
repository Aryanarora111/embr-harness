"""One file format for drives, simulated or real: a Parquet table with units and origin inside.

Parquet because every data tool reads it (pandas, polars, DuckDB, LeRobot's dataset format is Parquet
too), it is small, and it carries its own description. One row is one control tick (50 per second).
Real rover logs (for example a ROS 2 bag) are converted to the same columns; a column the rover
does not have stays empty, it is never filled in. `truth_*` columns exist only in simulation, apart from
a surveyed or RTK reference, which may be stored as truth with its accuracy in the notes.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

FORMAT = "embr_drive_v1"
SOURCES = ("simulation", "robot")
# name: (unit, meaning, required)
COLUMNS: dict[str, tuple[str, str, bool]] = {
    "t": ("s", "time since the log began, strictly increasing", True),
    "request_v": ("m/s", "forward speed asked for by the driver, planner or policy", True),
    "request_w": ("rad/s", "turn rate asked for, left is positive", True),
    "allowed_v": ("m/s", "forward speed after the safety supervisor", False),
    "allowed_w": ("rad/s", "turn rate after the safety supervisor", False),
    "wheel_v": ("m/s", "forward ground speed from the wheel encoders, mean of both sides", True),
    "gyro_x": ("rad/s", "roll rate, body frame (x forward, y left, z up)", False),
    "gyro_y": ("rad/s", "pitch rate, body frame", False),
    "gyro_z": ("rad/s", "yaw rate, body frame", True),
    "roll": ("rad", "from the IMU", False),
    "pitch": ("rad", "from the IMU, nose down is positive", False),
    "gnss_e": ("m", "GNSS fix, east of the start; empty between fixes", False),
    "gnss_n": ("m", "GNSS fix, north of the start; empty between fixes", False),
    "gnss_sigma": ("m", "accuracy the receiver reports for that fix", False),
    "truth_e": ("m", "true position, east of the start", False),
    "truth_n": ("m", "true position, north of the start", False),
    "truth_yaw": ("rad", "true heading, counter-clockwise from east", False),
    "truth_v": ("m/s", "true forward speed of the body", False),
}
REQUIRED = [c for c, v in COLUMNS.items() if v[2]]


def check(columns: dict[str, np.ndarray], meta: dict[str, Any]) -> None:
    """Raise ValueError with everything that is wrong, so a converter can be fixed in one go."""
    bad = [f"missing column {c}" for c in REQUIRED if c not in columns]
    bad += [f"unknown column {c}" for c in columns if c not in COLUMNS]
    if meta.get("source") not in SOURCES:
        bad.append(f"source must be one of {SOURCES}")
    if len({len(v) for v in columns.values()}) > 1:
        bad.append("columns differ in length")
    if "t" in columns:
        t = np.asarray(columns["t"], float)
        if len(t) < 2 or not np.isfinite(t).all() or np.any(np.diff(t) <= 0):
            bad.append("t must be finite and strictly increasing")
    for c in REQUIRED:
        if c in columns and np.isnan(np.asarray(columns[c], float)).all():
            bad.append(f"{c} is empty")
    if bad:
        raise ValueError("; ".join(bad))


def write(path: Path, columns: dict[str, np.ndarray], meta: dict[str, Any]) -> Path:
    """`meta` needs `source`; add rover, place, driver, code version and notes."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    check(columns, meta)
    fields = [pa.field(c, pa.float64() if c == "t" else pa.float32(), metadata={"unit": COLUMNS[c][0], "meaning": COLUMNS[c][1]})
              for c in COLUMNS if c in columns]
    head = {b"embr": json.dumps({"format": FORMAT, **meta}, default=float).encode()}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({f.name: pa.array(np.asarray(columns[f.name], float), f.type) for f in fields},
                            schema=pa.schema(fields, metadata=head)), path, compression="zstd")
    return path


def read(path: Path) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    import pyarrow.parquet as pq

    tab = pq.read_table(path)
    meta = json.loads((tab.schema.metadata or {}).get(b"embr", b"{}"))
    if meta.get("format") != FORMAT:
        raise ValueError(f"{path} is not an {FORMAT} log")
    cols = {c: tab[c].to_numpy().astype(float) for c in tab.column_names}
    check(cols, meta)
    return cols, meta
