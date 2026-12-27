"""Rover configuration: body + drivetrain, swappable without touching simulator code.

A drivetrain is motor torque/speed, gear ratio and efficiency. From those we derive the two
numbers the upstream controller uses: the per-wheel torque limit and the top speed.

    RoverConfig.load("maxon_ec_i52_gpx52_21")                 # preset by name
    RoverConfig.load("my_rover.json")                          # or a file
    cfg.with_drivetrain(gear_ratio=35.0, motor_torque_nm=1.2)  # swap one part

Presets live in embr_twin/rover/presets/*.json. "upstream_default" changes nothing and is
what the existing simulator uses today.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

PRESETS = Path(__file__).resolve().parent / "presets"


@dataclass(frozen=True)
class DrivetrainSpec:
    motor_torque_nm: float          # continuous (nominal) motor torque
    motor_speed_rad_s: float        # speed at that torque
    gear_ratio: float               # motor turns per wheel turn
    gear_efficiency: float = 0.9
    gear_torque_limit_nm: float | None = None  # gearhead continuous output limit
    source: str = "UNSPECIFIED"

    def __post_init__(self) -> None:
        for k in ("motor_torque_nm", "motor_speed_rad_s", "gear_ratio"):
            if not getattr(self, k) > 0:
                raise ValueError(f"{k} must be > 0")
        if not 0 < self.gear_efficiency <= 1:
            raise ValueError("gear_efficiency must be in (0, 1]")

    def wheel_torque_nm(self) -> float:
        t = self.motor_torque_nm * self.gear_ratio * self.gear_efficiency
        return min(t, self.gear_torque_limit_nm) if self.gear_torque_limit_nm else t

    def wheel_speed_rad_s(self) -> float:
        return self.motor_speed_rad_s / self.gear_ratio


@dataclass(frozen=True)
class RoverConfig:
    name: str = "upstream_default"
    morphology: str = "cad"
    drivetrain: DrivetrainSpec | None = None  # None: keep the body's bundled torque/speed
    chassis_mass_kg: float | None = None      # None: keep the body's bundled mass
    max_speed_cap_m_s: float | None = None    # operational cap below the drivetrain limit
    software_torque_limit_nm: float | None = None  # controller current limit per wheel, below the hardware
    inertial: dict[str, Any] | None = None    # {"com_m": [x, y, z], "inertia_kg_m2": [xx, yy, zz, xy, xz, yz]} of the
    #                                           chassis (everything but the rollers) about its COM, body frame.
    #                                           None: upstream's box at the body origin. Needs chassis_mass_kg.
    wheel_drag_nm: float | None = None        # dry friction on each wheel axle: belt, bearings, gearbox, soft ground
    friction_impratio: float | None = None    # firmer simulated grip (elliptic cone); None = upstream's contacts
    independent_pods: bool = False            # each pod's motor takes its own speed (control/pods.py); False: as upstream
    notes: str = ""
    extra_overrides: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.inertial is not None and self.chassis_mass_kg is None:
            raise ValueError("inertial needs chassis_mass_kg: a tensor means nothing without its mass")

    # ---- construction -------------------------------------------------------------------
    @classmethod
    def load(cls, name_or_path: str | Path) -> "RoverConfig":
        p = Path(name_or_path)
        if not p.suffix:
            p = PRESETS / f"{name_or_path}.json"
        return cls.from_dict(json.loads(p.read_text()))

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RoverConfig":
        d = dict(d)
        dt = d.pop("drivetrain", None)
        return cls(drivetrain=DrivetrainSpec(**dt) if dt else None, **d)

    @staticmethod
    def presets() -> list[str]:
        return sorted(p.stem for p in PRESETS.glob("*.json"))

    def with_drivetrain(self, **changes: Any) -> "RoverConfig":
        if self.drivetrain is None:
            raise ValueError("this config has no drivetrain to modify; load a drivetrain preset first")
        return replace(self, drivetrain=replace(self.drivetrain, **changes),
                       name=f"{self.name}+" + ",".join(f"{k}={v}" for k, v in changes.items()))

    def to_dict(self) -> dict:
        return asdict(self)

    # ---- mapping onto upstream RobotParams --------------------------------------------------
    def param_overrides(self) -> dict[str, Any]:
        """Overrides for upstream RobotParams, applied after the body's own defaults."""
        from embr_local_sim.body import apply_body
        from embr_local_sim.model import RobotParams

        base = apply_body(RobotParams(morphology=self.morphology))
        ov: dict[str, Any] = {}
        if self.drivetrain is not None:
            torque = self.drivetrain.wheel_torque_nm()
            if self.software_torque_limit_nm is not None:
                torque = min(torque, self.software_torque_limit_nm)
            vmax = self.drivetrain.wheel_speed_rad_s() * base.wheel_radius
            ov["max_wheel_torque"] = torque
            ov["max_vx"] = vmax
            # Keep the upstream tuning rule: torque saturates near a 5 rad/s speed error.
            ov["velocity_kp"] = torque / 5.0
        if self.max_speed_cap_m_s is not None:
            ov["max_vx"] = min(ov.get("max_vx", base.max_vx), self.max_speed_cap_m_s)
        if self.drivetrain is not None:
            # Spin in place with both sides at the linear limit.
            ov["max_wz"] = 2.0 * ov["max_vx"] / max(base.wheel_separation, 1e-6)
        if self.chassis_mass_kg is not None:
            ov["chassis_mass"] = self.chassis_mass_kg
        ov.update(self.extra_overrides)
        return ov

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "morphology": self.morphology}
        if self.drivetrain:
            out["wheel_torque_nm"] = round(self.drivetrain.wheel_torque_nm(), 3)
            out["wheel_speed_rad_s"] = round(self.drivetrain.wheel_speed_rad_s(), 3)
            out["wheel_speed_rpm"] = round(self.drivetrain.wheel_speed_rad_s() * 60 / (2 * math.pi), 1)
        out.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in self.param_overrides().items()})
        return out
