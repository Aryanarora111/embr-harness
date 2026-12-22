"""Gate R1 metrics, measured from fresh trajectories of the unmodified upstream rover.

    python -m embr_twin.checks.r1_baseline --out embr_harness/evidence/R1_rover_baseline/metrics.json

Flat ground, `cad` morphology, upstream `Simulator` and velocity controller only: nothing from
embr_twin takes part. The file records the simulator source hash and versions, so a stale or
hand-written file can be told apart from a run of the code that is checked out.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import platform
from pathlib import Path

import mujoco
import numpy as np

import embr_local_sim
from embr_local_sim import physics
from embr_local_sim.model import RobotParams
from embr_local_sim.types import DriveCommand

ROOT_DOF = 7


def source_hash() -> str:
    """One hash over every Python file and bundled model of the installed simulator."""
    root, h = Path(embr_local_sim.__file__).parent, hashlib.sha256()
    for p in sorted(q for q in root.rglob("*") if q.is_file() and "__pycache__" not in q.parts):
        h.update(str(p.relative_to(root)).encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


class PoseWatch:
    """Counts root pose or velocity changes that did not come from mj_step."""

    def __init__(self, sim) -> None:
        self.sim, self.writes, self._last, self._real = sim, 0, None, mujoco.mj_step

    def _root(self) -> np.ndarray:
        d, a, v = self.sim.data, self.sim._root_qposadr, self.sim._root_dofadr
        return np.concatenate([d.qpos[a:a + ROOT_DOF], d.qvel[v:v + 6]])

    def __enter__(self) -> "PoseWatch":
        def step(m, d, *a):
            if d is self.sim.data and self._last is not None and not np.array_equal(self._last, self._root()):
                self.writes += 1
            self._real(m, d, *a)
            if d is self.sim.data:
                self._last = self._root()

        physics.mujoco.mj_step = step
        return self

    def __exit__(self, *exc) -> None:
        physics.mujoco.mj_step = self._real


def trajectory(steps: list[tuple[float, float, float]], seed: int = 0) -> dict:
    """Drive (vx share, wz share, seconds) steps from rest and record the whole path."""
    sim = physics.Simulator(RobotParams(morphology="cad"), seed=seed)
    sim.run_for(0.5)
    rows, bad = [], 0
    with PoseWatch(sim) as w:
        for vx, wz, dur in steps:
            for _ in range(int(round(dur * sim.params.control_hz))):
                sim.drive(vx * sim.params.max_vx, wz * sim.params.max_wz, source="r1")
                g = sim.step_control_tick()
                row = (g.sim_time, *g.root_pos, g.yaw, g.actual_vx_body, g.actual_wz)
                bad += not (all(map(math.isfinite, row)) and sim.finite())
                rows.append(row)
    a = np.array(rows)
    return {"rows": a, "yaw": np.unwrap(a[:, 4]), "nonfinite": bad, "pose_writes": w.writes}


def measure() -> tuple[dict, dict]:
    """Gate metrics and the trajectories they were computed from."""
    T = {"forward": trajectory([(1, 0, 4)]), "reverse": trajectory([(-1, 0, 4)]),
         "turn": trajectory([(0, 1, 4)]), "brake": trajectory([(1, 0, 4), (0, 0, 2)])}
    dx = lambda t: float(t["rows"][-1, 1] - t["rows"][0, 1])  # noqa: E731
    m = {"cad_forward_dx_m_4s": dx(T["forward"]), "cad_reverse_dx_m_4s": dx(T["reverse"]),
         "cad_turn_abs_dyaw_rad_4s": float(abs(T["turn"]["yaw"][-1] - T["turn"]["yaw"][0])),
         "cad_brake_speed_after_2s_m_s": float(abs(T["brake"]["rows"][-1, 5])),
         "nonfinite_count": sum(t["nonfinite"] for t in T.values()),
         "root_pose_writes_while_driving": sum(t["pose_writes"] for t in T.values())}
    return m, T


def provenance(T: dict) -> dict:
    h = hashlib.sha256()
    for k in sorted(T):
        h.update(k.encode() + np.round(T[k]["rows"], 9).tobytes())
    return {"generated_by": "embr_twin.checks.r1_baseline", "simulator_source_sha256": source_hash(),
            "trajectory_sha256": h.hexdigest(), "trajectory_samples": {k: len(t["rows"]) for k, t in T.items()},
            "mujoco": mujoco.__version__, "numpy": np.__version__, "python": platform.python_version(),
            "platform": platform.platform(), "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "note": "simulated CAD proxy with assumed mass and torque; not a measurement of the physical rover"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("embr_harness/evidence/R1_rover_baseline/metrics.json"))
    a = ap.parse_args(argv)
    m, T = measure()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({**m, "provenance": provenance(T)}, indent=2) + "\n")
    print(json.dumps(m, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
