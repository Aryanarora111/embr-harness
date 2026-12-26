"""Numbers for gate G_corridor_drive: the first part of Pine Trail driven from patch to patch, with every move accounted for.

The simulator holds 80 m of ground at a time. When the next patch comes, the rover must stand where it stood. If it needed
help, a person carries it on; that move is counted as help and never as driving. A drive that calls itself "continuous" must
also keep its world: what stands on both patches stands in the same place on both.
"""
from __future__ import annotations

import math

import numpy as np

from embr_twin.eval import corridor
from embr_twin.rl import env as env_module

METRES = 112.0
MAX_SPEED_M_S = 2.0  # well above what the wheels can do, so only a real jump is above it
GAP_M = 0.05


class Watched(env_module.QuailRidgeNavEnv):
    """The same environment, noting where the rover really is on the map. Only this measurement reads it."""

    log: list[dict] = []

    def _where(self) -> tuple[float, float]:
        x, y, _ = self._tsim.sim.snapshot()[0].root_pos
        p = self._tsim.patch
        return p.centre_E + x, p.centre_N + y

    def _standing(self) -> dict:
        """Everything that cannot roll away, by its identity, on the map."""
        p, sc = self._tsim.patch, self.scene
        return {o.uid: (p.centre_E + o.x, p.centre_N + o.y) for o in (*sc.trees, *sc.rocks, *sc.logs) if getattr(o, "uid", None) is not None and not getattr(o, "free", False)}

    def reset(self, **kw):
        out = super().reset(**kw)
        self.log.append({"first": self._where(), "last": self._where(), "jumps": 0, "valid": self.start.valid, "finite": True, "standing": self._standing()})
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
    """Teleports: a jump while driving, or a patch where the rover does not stand where it was, without a help that says so."""
    stood = [q for q in log if q["valid"]]
    gaps = [math.dist(a["last"], b["first"]) for a, b in zip(stood, stood[1:])]
    moved = [g for g in gaps if g > GAP_M]
    return {"driven": sum(q["outcome"] == "success" for q in res["legs"]), "teleports": sum(q["jumps"] for q in log) + max(0, len(moved) - res["helps"]),
            "carried_m": moved, "largest_unnoticed_gap_m": max((g for g in gaps if g <= GAP_M), default=0.0)}


def world_kept(log: list[dict]) -> dict:
    """What two neighbouring patches both have: how much, and how far it moved."""
    shared, shift = [], 0.0
    for a, b in zip(log, log[1:]):
        both = a["standing"].keys() & b["standing"].keys()
        shared.append(len(both))
        shift = max([shift, *(math.dist(a["standing"][u], b["standing"][u]) for u in both)])
    return {"shared_objects_per_change": shared, "largest_shift_m": shift, "ok": bool(shared) and min(shared) > 0 and shift <= GAP_M}


def honest(res: dict, log: list[dict]) -> bool:
    """The result says how it was driven, and does not claim more than happened."""
    return res.get("drive") == "segmented" or res.get("drive") == "continuous" and world_kept(log)["ok"]


def measure() -> dict:
    res, log = drive()
    m = moves(res, log)
    return {"segments_driven": m["driven"], "continuous_or_segmented_declared": honest(res, log), "teleport_count": m["teleports"],
            "details": {"drive": res.get("drive"), "metres": res["metres"], "helps": res["helps"], "moved_m": m["carried_m"], "largest_gap_between_patches_m": m["largest_unnoticed_gap_m"],
                        "world": world_kept(log), "patches_not_finite": sum(not q["finite"] for q in log), "legs": res["legs"]}}
