"""Battery drain while driving: work at the wheels through the losses, plus the electronics while the clock runs.

ESTIMATED, like rover/endurance.py, which asks the same question for a whole route without driving it. Not modelled, so
the drain is on the low side: current that only holds the rover still on a slope, and cold cells. A sagging voltage
is not modelled either; the scenario `weak_drive` covers weak motors. Downhill puts nothing back.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

PARTS = ("capacity_wh", "usable_fraction", "start_charge", "motor_and_controller_efficiency", "electronics_w")


@dataclass
class Battery:
    capacity_wh: float
    usable_fraction: float
    start_charge: float  # share of the usable part that is there at the start
    motor_and_controller_efficiency: float
    electronics_w: float
    gear_efficiency: float = 1.0
    used_wh: float = 0.0

    def __post_init__(self) -> None:
        if not (self.capacity_wh > 0 and self.electronics_w >= 0 and 0 <= self.start_charge <= 1
                and all(0 < e <= 1 for e in (self.usable_fraction, self.motor_and_controller_efficiency, self.gear_efficiency))):
            raise ValueError("battery: capacity above zero, shares and efficiencies up to 1")

    @property
    def usable_wh(self) -> float:
        return self.capacity_wh * self.usable_fraction

    @property
    def left(self) -> float:
        """Share of the usable energy that is left."""
        return max(0.0, self.start_charge - self.used_wh / self.usable_wh)

    @property
    def empty(self) -> bool:
        return self.left <= 0.0

    def drain(self, wheels: Iterable[tuple[float, float]], dt: float) -> None:
        """`wheels`: torque (N m) and speed (rad/s) of each driven wheel. A braking wheel costs and returns nothing."""
        work = sum(max(0.0, torque * speed) for torque, speed in wheels)
        self.used_wh += (work / (self.gear_efficiency * self.motor_and_controller_efficiency) + self.electronics_w) * dt / 3600
