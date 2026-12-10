"""Hybrid controller: the learned policy drives; the classical controller takes over near
obstacles and for the final approach (requirement P6, gate G_hybrid)."""
from __future__ import annotations

import numpy as np

from embr_twin.rl.baseline import HeadingController


class HybridPolicy:
    def __init__(self, learned, lidar: slice = slice(56, 77), takeover_frac: float = 0.2,
                 final_approach_m: float = 3.0) -> None:
        self.learned, self.classical = learned, HeadingController(lidar=lidar)
        self.lidar, self.takeover_frac, self.final_m = lidar, takeover_frac, final_approach_m
        self.classical_steps = 0

    def predict(self, obs: np.ndarray, deterministic: bool = True):
        near = float(np.min(obs[self.lidar])) < self.takeover_frac
        close = float(obs[2]) * 25.0 < self.final_m
        if near or close:
            self.classical_steps += 1
            return self.classical.predict(obs, deterministic)
        return self.learned.predict(obs, deterministic=deterministic)
