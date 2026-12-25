"""Observation vectors for learned driving policies, built from a MissionView only.

The training environment and a trained policy that drives use this same code, so a policy sees at
run time exactly what it was trained on. Version "v1" is the 77 values described in rl/env.py,
"v2" appends the 51 values of rl/memory.py.

With "correct" the policy does not drive alone: the classical planner drives and the network corrects it.
The observation is v2 with 3 values between v1 and the memory: the planner's request (forward, turn) and
whether it is recovering from a stall. The network's output is then a change of that request, at most
CORRECTION either way, and `request()` adds the two. A network that answers zero is exactly the planner.
"""
from __future__ import annotations

import math

import numpy as np

from embr_twin.rl.memory import SIZE as MEMORY_SIZE, DrivingMemory

VERSIONS = ("v1", "v2", "correct")
CORRECTION = 0.5  # largest change of the planner's request; DESIGN: enough to cancel a turn, not to reverse full speed
UNKNOWN_RANGE = -1.0  # a lidar ray without a valid measurement (never "clear")
GOAL_SCALE_M = 25.0


class ObservationBuilder:
    def __init__(self, version: str = "v2", hmap_n: int = 7, hmap_spacing: float = 1.0, n_lidar: int = 21,
                 goal_scale_m: float = GOAL_SCALE_M) -> None:
        if version not in VERSIONS:
            raise ValueError(f"unknown observation version {version!r}, expected one of {VERSIONS}")
        self.version, self.n_lidar, self.goal_scale = version, n_lidar, goal_scale_m
        g = (np.arange(hmap_n) - (hmap_n - 1) / 2) * hmap_spacing
        self._hx, self._hy = [a.ravel() for a in np.meshgrid(g, g)]
        end = 7 + hmap_n ** 2
        self.layout = {"goal": slice(0, 3), "attitude": slice(3, 5), "motion": slice(5, 7),
                       "heightmap": slice(7, end), "lidar": slice(end, end + n_lidar)}
        self.size = end + n_lidar
        self.planner = None
        if version == "correct":
            from embr_twin.autonomy.planner import LocalPlanner

            self.planner, self._base = LocalPlanner(), (0.0, 0.0)
            self.layout["planner"] = slice(self.size, self.size + 3)
            self.size += 3
        self.memory = None if version == "v1" else DrivingMemory()
        if self.memory is not None:
            self.layout["memory"] = slice(self.size, self.size + MEMORY_SIZE)
            self.size += MEMORY_SIZE

    def reset(self) -> None:
        if self.memory is not None:
            self.memory.reset()
        if self.planner is not None:
            self.planner.reset()
            self._base = (0.0, 0.0)

    def request(self, action) -> tuple[float, float]:
        """What to ask of the rover when the network answers `action` to the last observation."""
        a = np.clip(np.asarray(action, float), -1.0, 1.0)
        if self.planner is not None:
            a = np.clip(np.asarray(self._base) + CORRECTION * a, -1.0, 1.0)
        a = a.astype(np.float32)  # as every controller's request, so that no correction means no difference at all
        return float(a[0]), float(a[1])

    def build(self, v, request: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
        """`request` is the last command (forward, turn), each in [-1, 1]."""
        c, s = math.cos(v.yaw), math.sin(v.yaw)
        dx, dy = v.goal[0] - v.x, v.goal[1] - v.y
        k = self.goal_scale
        head = [(c * dx + s * dy) / k, (-s * dx + c * dy) / k, math.hypot(dx, dy) / k, v.roll, v.pitch, v.speed,
                v.yaw_rate]
        wx = v.x + c * self._hx - s * self._hy
        wy = v.y + s * self._hx + c * self._hy
        b = v.prior_map  # what the rover was told, not the true ground
        hm = np.array([b.height_local(p, q) for p, q in zip(wx, wy)]) - b.height_local(v.x, v.y)
        lid = (v.lidar_ranges / max(v.lidar_max_range, 1e-6) if v.lidar_valid
               else np.full(self.n_lidar, UNKNOWN_RANGE))
        parts = [head, hm, lid]
        if self.planner is not None:  # decides once per observation, as it would when driving
            p = np.clip(np.asarray(self.planner.act(v), float), -1.0, 1.0)
            self._base = (float(p[0]), float(p[1]))
            parts.append([*self._base, float(self.planner.status.startswith("recover"))])
        if self.memory is not None:
            parts.append(self.memory.update(v, request))
        return np.clip(np.concatenate(parts), -10, 10).astype(np.float32)
