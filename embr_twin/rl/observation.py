"""Observation vectors for learned driving policies, built from a MissionView only.

The training environment and a trained policy that drives use this same code, so a policy sees at
run time exactly what it was trained on. Version "v1" is the 77 values described in rl/env.py,
"v2" appends the 48 values of rl/memory.py.
"""
from __future__ import annotations

import math

import numpy as np

from embr_twin.rl.memory import SIZE as MEMORY_SIZE, DrivingMemory

VERSIONS = ("v1", "v2")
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
        self.memory = DrivingMemory() if version == "v2" else None
        if self.memory is not None:
            self.layout["memory"] = slice(self.size, self.size + MEMORY_SIZE)
            self.size += MEMORY_SIZE

    def reset(self) -> None:
        if self.memory is not None:
            self.memory.reset()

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
        if self.memory is not None:
            parts.append(self.memory.update(v, request))
        return np.clip(np.concatenate(parts), -10, 10).astype(np.float32)
