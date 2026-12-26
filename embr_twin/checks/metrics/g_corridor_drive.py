"""Numbers for gate G_corridor_drive: the first part of Pine Trail driven leg after leg, with every move accounted for.

eval/corridor.py builds a new 80 m world for each leg, so the drive is segmented and says so. A leg must begin where the last
one ended. If a leg failed, a person carries the rover on; that move is counted as help and never as driving.
"""
from __future__ import annotations

import math

import numpy as np

from embr_twin.eval import corridor
from embr_twin.rl import env as env_module

METRES = 112.0  # four legs
MAX_SPEED_M_S = 2.0  # well above what the wheels can do, so only a real jump is above it
GAP_M = 0.05


class Watched(env_module.QuailRidgeNavEnv):
    """The same environment, noting where the rover really is on the map. Only this measurement reads it."""

    log: list[dict] = []

    def _where(self) -> tuple[float, float]:
        x, y, _ = self._tsim.sim.snapshot()[0].root_pos
        p = self._tsim.patch
        return p.centre_E + x, p.centre_N + y

    def reset(self, **kw):
        out = super().reset(**kw)
        self.log.append({"first": self._where(), "last": self._where(), "jumps": 0, "valid": self.start.valid, "finite": True})
        return out

    def step(self, action):
        t = self.t
        out = super().step(action)
        leg, now = self.log[-1], self._where()
        if math.dist(now, leg["last"]) > MAX_SPEED_M_S * max(self.t - t, 1e-9) + 0.02:
            leg["jumps"] += 1
        leg["last"], leg["finite"] = now, leg["finite"] and bool(np.isfinite(now).all())
        return out


def drive(metres: float = METRES, day: int = 0) -> tuple[dict, list[dict]]:
    Watched.log = []
    real, env_module.QuailRidgeNavEnv = env_module.QuailRidgeNavEnv, Watched
    try:
        res = corridor.run_day("nominal", day, metres=metres)
    finally:
        env_module.QuailRidgeNavEnv = real
    return res, Watched.log


def moves(res: dict, log: list[dict]) -> dict:
    """Teleports: a jump within a leg, or a leg that does not begin where the driven one before it ended."""
    gaps = [math.dist(a["last"], b["first"]) for a, b in zip(log, log[1:])]
    driven = [q["outcome"] == "success" for q in res["legs"]]
    hidden = sum(g > GAP_M for g, ok in zip(gaps, driven) if ok)
    carried = [g for g, ok in zip(gaps, driven) if not ok]
    return {"driven": sum(driven), "teleports": sum(q["jumps"] for q in log) + hidden, "gaps_m": gaps, "carried_m": carried}


def measure() -> dict:
    res, log = drive()
    m = moves(res, log)
    declared = res.get("drive") in ("continuous", "segmented") and (res["drive"] == "segmented") == (len(res["legs"]) > 1)
    return {"segments_driven": m["driven"], "continuous_or_segmented_declared": declared, "teleport_count": m["teleports"],
            "details": {"drive": res.get("drive"), "metres": res["metres"], "helps": res["helps"], "carried_by_a_person_m": m["carried_m"],
                        "largest_gap_after_a_driven_leg_m": max((g for g, q in zip(m["gaps_m"], res["legs"]) if q["outcome"] == "success"), default=0.0),
                        "nonfinite_legs": sum(not q["finite"] for q in log), "legs": res["legs"]}}
