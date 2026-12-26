"""The planner on its own, driving to one point: position tracking of the search mission plus the local planner.

The environment's own estimator (rl/estimator.py) knows neither that a turning rover slides downhill, nor that a
position error can last for minutes. The mission's Localizer does both and recognises ground it has been on.
"""
from __future__ import annotations

from embr_twin.autonomy.planner import LocalPlanner
from embr_twin.mission.localizer import Localizer


class PlannerDriver(LocalPlanner):
    def reset(self) -> None:
        super().reset()
        self.loc, self._asked_wz = Localizer(), 0.0

    def moved(self, dx: float, dy: float) -> None:
        """The map the rover is given now has its origin `dx`, `dy` further on. What it knows stays where it is."""
        super().moved(dx, dy)
        self.loc.moved(dx, dy)

    def act(self, view, goal=None) -> tuple[float, float]:
        view = self.loc.update(view, self._asked_wz * view.max_wz)
        vx, wz = super().act(view, goal)
        self._asked_wz = wz
        return vx, wz
