"""Classical baseline: steer toward the goal with a proportional heading controller.

It ignores terrain on purpose. RL has to beat it on the same seeds (gate G_rl_curriculum /
G_hybrid in spec/gates.json); otherwise the learned policy is not adding anything.
"""
from __future__ import annotations

import math

import numpy as np


class HeadingController:
    def __init__(self, k_turn: float = 2.0, slow_angle: float = 0.6) -> None:
        self.k_turn, self.slow_angle = k_turn, slow_angle

    def predict(self, obs: np.ndarray, deterministic: bool = True):
        gx, gy = float(obs[0]), float(obs[1])
        bearing = math.atan2(gy, gx)
        wz = float(np.clip(self.k_turn * bearing, -1.0, 1.0))
        vx = float(np.clip(math.cos(bearing), 0.0, 1.0)) if abs(bearing) < self.slow_angle else 0.0
        return np.array([vx, wz], dtype=np.float32), None
