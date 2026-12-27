"""Recorded episodes: what was commanded at every control tick and where the rover went.

Exact replay rebuilds the world from scenario, version and seed, applies the recorded requests
through the same environment calls and lets physics move the rover again. No pose is ever written
from a recording; the recorded poses are only compared with the new ones.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from embr_twin.api.envelope import env
from embr_twin.api.models import SCHEMA_VERSION, Scenario
from embr_twin.api.scenarios import World, runs_dir, write_json

STEP_AUTO, STEP_MANUAL, STEP_HOLD, COAST_HOLD, COAST_STOP = range(5)
SOURCE = {STEP_AUTO: "auto", STEP_MANUAL: "manual", STEP_HOLD: "hold"}
KIND_NAMES = ("autonomy", "manual", "hold", "parked", "e-stop")
COLUMNS = ("t", "kind", "vx", "wz", "px", "py", "pz", "qw", "qx", "qy", "qz", "ex", "ey", "eyaw", "sigma", "speed",
           "roll", "pitch", "thermal_max", "lidar_min")
# Unit and origin of each column, for people who take a recording elsewhere.
COLUMN_INFO = {
    "t": ("s", "SIM_STATE", "simulation clock"), "kind": ("", "COMPUTED", "who had the wheel: " + ", ".join(KIND_NAMES)),
    "vx": ("m/s", "COMPUTED", "requested forward speed"), "wz": ("rad/s", "COMPUTED", "requested turn rate"),
    **{k: ("m", "SIM_STATE", f"true position, {w} of the start point of the patch") for k, w in (("px", "east"), ("py", "north"), ("pz", "above"))},
    **{k: ("1", "SIM_STATE", "true attitude, quaternion w x y z, body to east-north-up") for k in ("qw", "qx", "qy", "qz")},
    "ex": ("m", "COMPUTED", "position estimate, east"), "ey": ("m", "COMPUTED", "position estimate, north"), "eyaw": ("rad", "COMPUTED", "heading estimate, from east, counter-clockwise"),
    "sigma": ("m", "COMPUTED", "how sure the position estimate is"), "speed": ("m/s", "SENSOR", "wheel encoders"),
    "roll": ("rad", "SIM_STATE", "true roll"), "pitch": ("rad", "SIM_STATE", "true pitch"),
    "thermal_max": ("degC", "SENSOR", "hottest thermal reading"), "lidar_min": ("m", "SENSOR", "nearest lidar return; empty without a valid scan"),
}
ID = re.compile(r"^[a-z0-9][a-z0-9-]{3,80}$")


def world_sha(env_) -> str:
    """Fingerprint of the sampled world itself: ground, objects and hot spots, not just the seed."""
    h = hashlib.sha256(np.ascontiguousarray(env_._tsim.patch.heights_local, dtype=np.float64).tobytes())
    h.update(env_._tsim.objects_xml.encode())
    for s in env_._tsim.sim.thermal.sources:
        h.update(repr((s.x, s.y, s.z, s.peak_c, s.sigma, s.buried)).encode())
    h.update(repr((env_.belief.centre_E, env_.belief.centre_N, env_._spawn, env_.goal.tolist())).encode())
    return h.hexdigest()


class Recording:
    def __init__(self) -> None:
        self.rows: list[tuple] = []
        self.probe: list[tuple[int, str]] = []
        self.rearm: list[int] = []

    def add(self, kind: int, vx: float, wz: float, env_) -> None:
        gt, sens = env_._tsim.sim.snapshot()
        e = env_.estimator
        self.rows.append((gt.sim_time, kind, vx, wz, *gt.root_pos, *gt.root_quat_wxyz, e.x, e.y, e.yaw, e.sigma_m, e.v,
                          gt.roll, gt.pitch, max(sens.thermal_c, default=math.nan),
                          min(sens.lidar_ranges, default=math.nan) if sens.lidar_valid else math.nan))

    def array(self) -> np.ndarray:
        return np.array(self.rows, dtype=np.float64).reshape(len(self.rows), len(COLUMNS))


def replays_dir() -> Path:
    return runs_dir() / "replays"


def replay_path(rid: str) -> Path:
    if not ID.match(rid) or not (replays_dir() / rid / "meta.json").exists():
        raise KeyError(f"no replay {rid!r}")
    return replays_dir() / rid


def save(rec: Recording, meta: dict, heights: np.ndarray, world: dict) -> str:
    a = rec.array()
    rid = f"{meta['scenario']}-{meta['seed']}-{meta['controller']}-{time.strftime('%m%d%H%M%S')}-{hashlib.sha256(a.tobytes()).hexdigest()[:6]}"
    d = replays_dir() / rid
    d.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(d / "episode.npz", rows=a, heights=np.asarray(heights, dtype=np.float32))
    write_json(d / "world.json", world)
    write_json(d / "meta.json", {"schema_version": SCHEMA_VERSION, "id": rid, "ticks": len(a), "probe": rec.probe,
                                 "rearm": rec.rearm, "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), **meta})
    return rid


def load_meta(rid: str) -> dict:
    return json.loads((replay_path(rid) / "meta.json").read_text())


def load_rows(rid: str) -> np.ndarray:
    with np.load(replay_path(rid) / "episode.npz") as z:
        return z["rows"]


def load_heights(rid: str) -> np.ndarray:
    with np.load(replay_path(rid) / "episode.npz") as z:
        return z["heights"]


def list_meta() -> list[dict]:
    out = [json.loads(p.read_text()) for p in replays_dir().glob("*/meta.json")]
    return sorted(out, key=lambda m: m["created_utc"], reverse=True)


def reexecute(meta: dict, rows: np.ndarray, should_stop=None, on_progress=None) -> tuple[np.ndarray, str]:
    """Run the recorded requests again. Returns the new rows and the fingerprint of the rebuilt world."""
    from embr_twin.rl.env import QuailRidgeNavEnv
    from embr_twin.rl.safety import SafetyInput

    s = Scenario(**meta["scenario_record"])
    w = World.of(s)
    if w.prior_sha256 != meta["prior_sha256"]:
        raise ValueError("the scene prior changed since this episode was recorded; it cannot be replayed exactly")
    e = QuailRidgeNavEnv(w.config(meta["tick_s"]))
    e.reset(seed=meta["seed"], options=w.reset_options(e.dem, meta["seed"]))
    sha, rec = world_sha(e), Recording()
    probe = {}
    for i, c in meta["probe"]:
        probe.setdefault(i, []).append(c)
    rearm = set(meta["rearm"])
    kinds, vx, wz = rows[:, 1].astype(int), rows[:, 2], rows[:, 3]
    for i in range(len(rows)):
        if should_stop and i % 250 == 0 and should_stop():
            break
        if on_progress and i % 250 == 0:
            on_progress(i, len(rows))
        if i in rearm:
            e.supervisor.rearm(SafetyInput.from_sensors(e._sens))
        for c in probe.get(i, []):
            e.request_probe(c)
        k = int(kinds[i])
        if k in SOURCE:
            if e._over:  # the episode ended earlier than the recorded one did: not the same run
                break
            e.step((vx[i], wz[i]), source=SOURCE[k])
        else:
            e.coast()
        rec.add(k, vx[i], wz[i], e)
    e.close()
    return rec.array(), sha


def verify(rid: str, should_stop=None, on_progress=None) -> dict:
    meta, rows = load_meta(rid), load_rows(rid)
    new, sha = reexecute(meta, rows, should_stop, on_progress)
    n = len(new)
    p, q = [COLUMNS.index(c) for c in ("px", "py", "pz")], [COLUMNS.index(c) for c in ("qw", "qx", "qy", "qz")]
    pos = np.linalg.norm(new[:, p] - rows[:n][:, p], axis=1)
    res = {"replay_id": rid, "ticks_compared": n, "ticks_recorded": len(rows), "world_matches": sha == meta["world_sha256"],
           "max_position_error_m": float(pos.max()) if n else None,
           "max_quaternion_error": float(np.abs(new[:, q] - rows[:n][:, q]).max()) if n else None}
    res["exact"] = bool(n == len(rows) and n > 0 and res["world_matches"] and res["max_position_error_m"] <= 1e-9)
    write_json(replay_path(rid) / "verify.json", res)
    return res


# ---- views for the UI -----------------------------------------------------------------------------
def series(rid: str, hz: float = 10.0) -> dict:
    """Column arrays for playback. One provenance for the block, because one run produced all of it."""
    a, meta = load_rows(rid), load_meta(rid)
    step = max(1, int(round(1.0 / (hz * meta["tick_s"]))))
    idx = np.unique(np.r_[np.arange(0, len(a), step), len(a) - 1]) if len(a) else np.array([], int)
    cols = {c: [float(v) if math.isfinite(v) else None for v in a[idx, i]] for i, c in enumerate(COLUMNS)}
    cols["kind"] = [KIND_NAMES[int(v)] for v in a[idx, 1]]
    return {"replay_id": rid, "provenance": "SIM_STATE", "source": f"run:{rid}", "columns": cols}


def _csv(header: list[str], rows) -> str:
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return f.getvalue()


def export(rid: str, fmt: str) -> tuple[bytes, str]:
    """A recording for use outside the dashboard. Nothing is resampled or rounded; unknown stays empty (CSV) or null (JSON)."""
    d, meta, a = replay_path(rid), load_meta(rid), load_rows(rid)

    def plain(c, v):
        return KIND_NAMES[int(v)] if c == "kind" else float(v) if math.isfinite(v) else None

    table = [[plain(c, v) for c, v in zip(COLUMNS, row)] for row in a]
    series_csv = _csv([f"{c} ({'; '.join(q for q in COLUMN_INFO[c][:2] if q)})" for c in COLUMNS], table)
    if fmt == "csv":
        return series_csv.encode(), "text/csv; charset=utf-8"
    columns = {c: dict(zip(("unit", "provenance", "meaning"), COLUMN_INFO[c])) for c in COLUMNS}
    world = json.loads((d / "world.json").read_text())
    if fmt == "json":
        body = {"simulation_only": True, "meta": meta, "columns": columns, "rows": table, "world": world}
        return json.dumps(body, allow_nan=False, separators=(",", ":")).encode(), "application/json"
    result = meta.get("result") or {}
    metrics = result.get("metrics", {})
    head = [[k, result.get(k, ""), "", "COMPUTED", "judged on simulator truth after the end"] for k in ("outcome", "success", "assisted", "reason") if k in result]
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("series.csv", series_csv)
        z.writestr("columns.csv", _csv(["column", "unit", "provenance", "meaning"], [[c, *COLUMN_INFO[c]] for c in COLUMNS]))
        z.writestr("result.csv", _csv(["name", "value", "unit", "provenance", "source"],
                                      head + [[k, "" if e["value"] is None else e["value"], e["unit"], e["provenance"], e["source"]] for k, e in metrics.items()]))
        z.writestr("README.txt", f"EMBR recording {rid}\nSimulation only: no real rover drove this.\n\n"
                   "series.csv    one row per control tick; the header gives unit and origin\ncolumns.csv   what each column means\nresult.csv    how the run was judged\n"
                   "meta.json     scenario, seed, controller, code commit, events\nworld.json    ground position, trees, rocks, logs\nepisode.npz   the same rows and the ground heights, for exact replay\n\n"
                   "Origins: SIM_STATE is the simulator's own state, which a real rover could not know; SENSOR is a simulated sensor; COMPUTED is calculated.\n")
        for name in ("meta.json", "world.json", "episode.npz"):
            z.write(d / name, name)
    return f.getvalue(), "application/zip"


def compare(a: str, b: str, threshold_m: float = 0.25) -> dict:
    """Two episodes on one clock: are they the same world, where do they part, how did each end."""
    ma, mb, ra, rb = load_meta(a), load_meta(b), load_rows(a), load_rows(b)
    ta, tb = ra[:, 0] - ra[0, 0], rb[:, 0] - rb[0, 0]
    grid = np.arange(0.0, min(ta[-1], tb[-1]) + 1e-9, 0.1)
    xy = lambda r, t: np.stack([np.interp(grid, t, r[:, COLUMNS.index(c)]) for c in ("px", "py")], 1)  # noqa: E731
    sep = np.linalg.norm(xy(ra, ta) - xy(rb, tb), axis=1)
    apart = np.flatnonzero(sep > threshold_m)
    src = f"compare:{a}:{b}"
    same = ma["world_sha256"] == mb["world_sha256"]
    return {"a": a, "b": b, "same_world": same,
            "note": "Same world: ground, obstacles, hot spots and sensor noise streams are identical, so the difference comes "
                    "from the controllers." if same else "Different worlds: these two episodes are not a paired comparison.",
            "diverged_at": env(float(grid[apart[0]]) if len(apart) else None, "s", "COMPUTED", src),
            "divergence_threshold": env(threshold_m, "m", "COMPUTED", "display threshold (DESIGN)"),
            "max_separation": env(float(sep.max()) if len(sep) else None, "m", "COMPUTED", src),
            "separation": {"provenance": "COMPUTED", "source": src, "time_s": grid[::5].tolist(), "metres": sep[::5].tolist()}}
