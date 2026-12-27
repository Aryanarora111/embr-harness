"""Hot spots as the rover knows them: raw readings -> candidate -> registered inspection.

Wheels slip, so positions from two different looks at the same spot do not line up to a decimetre.
A candidate therefore fits its centre to the readings of its latest look only (a "burst", in the
odometry frame) and remembers where that was on the map. A registered record stores the map
position with its uncertainty. Nothing here holds a simulator source id or the number of targets.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

JOIN_M = 1.2  # readings this close to a candidate's hottest reading belong to it
REJOIN_M = 1.6  # same, on the map, when the candidate comes back into view
BURST_GAP_S = 4.0
CORE_C = 40.0  # above ambient: hotter readings come from the middle of a spot, not from its edge


@dataclass
class Candidate:
    track: int
    t0: float
    samples: list[tuple[float, float, float]] = field(default_factory=list)  # odom x, y, degC above ambient
    last_hot_t: float = 0.0
    tries: int = 0
    map_xy: tuple[float, float] = (0.0, 0.0)  # centre on the map when it was last in view
    max_c: float = 0.0  # hottest reading of all looks, above ambient
    second_pass: bool = False
    headings: list[float] = field(default_factory=list)  # approach directions already used
    settled: bool = False  # the latest look has been measured and handed to the position filter
    odom_var: float = 0.0  # dead-reckoning variance at the latest reading, and at the first of this look
    odom_var0: float = 0.0

    def add(self, t: float, x: float, y: float, e: float, offset: tuple[float, float], warm: bool) -> None:
        """One reading in the odometry frame; `offset` is map minus odometry right now."""
        if warm:
            if t - self.last_hot_t > BURST_GAP_S:
                self.samples = []
            self.last_hot_t = t
        self.samples.append((x, y, e))
        self.max_c = max(self.max_c, e)
        if warm:
            cx, cy = self.centre()
            self.map_xy = (cx + offset[0], cy + offset[1])

    @property
    def peak(self) -> tuple[float, float, float]:
        return max(self.samples, key=lambda s: s[2])

    def centre(self) -> tuple[float, float]:
        return self.look()[:2]

    def look(self) -> tuple[float, float, bool]:
        """Centre of the latest look, and whether it is a fit (True) or only an average of the readings.
        Fit a round Gaussian (log of the reading is quadratic in position) to the hot readings;
        fall back to the weighted mean when the geometry does not support a fit."""
        a = np.array(self.samples)
        px, py, pe = self.peak
        hot = a[(a[:, 2] > min(pe - 1e-9, max(4.0, 0.15 * pe))) & (np.hypot(a[:, 0] - px, a[:, 1] - py) < JOIN_M)]
        w = hot[:, 2] ** 2
        mean = (float(np.average(hot[:, 0], weights=w)), float(np.average(hot[:, 1], weights=w)))
        if len(hot) >= 6:
            X, Y = hot[:, 0] - px, hot[:, 1] - py
            M = np.column_stack([np.ones_like(X), X, Y, X ** 2 + Y ** 2])
            sw = np.sqrt(hot[:, 2] / pe)[:, None]
            k, _, rank, _ = np.linalg.lstsq(M * sw, np.log(hot[:, 2]) * sw[:, 0], rcond=1e-4)
            if rank == 4 and k[3] < -0.2:
                cx, cy = -k[1] / (2 * k[3]), -k[2] / (2 * k[3])
                if math.hypot(cx, cy) < 0.8:
                    return px + float(cx), py + float(cy), True
        return *mean, False


    def look_sigma(self) -> float:
        """Accuracy of `look` per axis, from recorded development runs: 0.2 m for a fit that saw the hot
        core, 0.7 m when only a warm edge was seen, plus the slip while the look was collected."""
        x, y, fitted = self.look()
        base = 0.2 if fitted and self.peak[2] >= CORE_C else 0.7
        return math.sqrt(base ** 2 + 0.5 * max(0.0, self.odom_var - self.odom_var0))


@dataclass
class Record:
    key: str
    x: float
    y: float
    sigma_m: float
    probe_c: float
    t: float
    evidence: dict
    last_seen_t: float
    sightings: int = 1

    @property
    def track(self) -> int:
        return int(self.key.rsplit(":", 1)[1])


class Registry:
    """Registered hot spots. `commit` is idempotent on the key; an optional file survives a restart."""

    def __init__(self, mission_id: str, path: Path | None = None, min_spacing_m: float = 3.5) -> None:
        self.min_spacing_m = min_spacing_m
        self.mission_id, self.path = mission_id, Path(path) if path else None
        self.records: dict[str, Record] = {}
        self.merged: dict[str, str] = {}  # key taken off the list -> the record it turned out to be
        if self.path and self.path.exists():
            d = json.loads(self.path.read_text())
            if d["mission_id"] != mission_id:
                raise ValueError(f"{self.path} belongs to mission {d['mission_id']}")
            self.records = {r["key"]: Record(**r) for r in d["records"]}
            self.merged = d.get("merged", {})

    @property
    def gate_m(self) -> float:
        """Two positions closer than this are the same spot. Different spots are at least the declared
        spacing apart, so half of it is where both explanations need the same position error. The limit
        does not shrink with the reported sigma: a small sigma does not make a 1.5 m gap a new spot."""
        return 0.5 * self.min_spacing_m

    def match(self, x: float, y: float) -> Record | None:
        """The nearest record, if this position is the same spot."""
        best = min(self.records.values(), key=lambda r: math.hypot(r.x - x, r.y - y), default=None)
        return best if best and math.hypot(best.x - x, best.y - y) < self.gate_m else None

    def closest_pair(self) -> tuple[Record, Record] | None:
        """The two records, earlier first, that are closest together, if they are the same spot."""
        r = sorted(self.records.values(), key=lambda q: q.t)
        d, i, j = min(((math.hypot(r[i].x - r[j].x, r[i].y - r[j].y), i, j)
                       for i in range(len(r)) for j in range(i + 1, len(r))), default=(math.inf, 0, 0))
        return (r[i], r[j]) if d < self.gate_m else None

    def merge(self, keep: Record, extra: Record) -> None:
        self.merged[extra.key] = keep.key
        del self.records[extra.key]
        keep.sightings += extra.sightings
        keep.last_seen_t = max(keep.last_seen_t, extra.last_seen_t)
        self.save()

    def commit(self, track: int, **kw) -> tuple[Record, bool]:
        key = f"{self.mission_id}:{track}"
        key = self.merged.get(key, key)
        if key in self.records:
            return self.records[key], False
        self.records[key] = r = Record(key=key, last_seen_t=kw["t"], **kw)
        self.save()
        return r, True

    def save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"mission_id": self.mission_id, "merged": self.merged,
                                       "records": [asdict(r) for r in self.records.values()]}))
            os.replace(tmp, self.path)
