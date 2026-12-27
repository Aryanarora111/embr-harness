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


class HybridDriver:
    """The same idea for view-based drivers: the learned driver drives, the planner takes over close
    to obstacles, on the final approach and for a while after the wheels stopped under a request.

    Both see every step, so the planner's obstacle memory is up to date when it takes over.
    """

    name = "hybrid"

    def __init__(self, learned, planner, near_m: float = 1.2, final_approach_m: float = 3.0,
                 stall_s: float = 4.0, planner_s: float = 15.0) -> None:
        self.learned, self.planner = learned, planner
        self.near_m, self.final_m, self.stall_s, self.planner_s = near_m, final_approach_m, stall_s, planner_s
        self.reset()

    def reset(self) -> None:
        self.learned.reset()
        self.planner.reset()
        self.status, self.classical_steps = "learned", 0
        self.takeovers: list[dict] = []  # every time the planner took the wheel: when and why
        self._moved_at, self._odom, self._until = None, 0.0, -1.0

    def act(self, view) -> tuple[float, float]:
        ours, theirs = self.learned.act(view), self.planner.act(view)
        if self._moved_at is None or view.odom_total_m - self._odom > 0.15:
            self._moved_at, self._odom = view.t, view.odom_total_m
        if view.t - self._moved_at > self.stall_s:
            self._until, self._moved_at = view.t + self.planner_s, view.t
        near = view.lidar_valid and float(np.min(view.lidar_ranges)) < self.near_m
        close = np.hypot(view.goal[0] - view.x, view.goal[1] - view.y) < self.final_m
        if near or close or view.t < self._until:
            if self.status == "learned":
                self.takeovers.append({"t": float(view.t), "why": "obstacle" if near else "final_approach" if close else "stalled"})
            self.classical_steps += 1
            self.status = "planner"
            self.learned.request = theirs  # what was really asked for, so its memory stays right
            return theirs
        self.status = "learned"
        return ours
