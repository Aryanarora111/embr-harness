"""Bottom-up estimate of what nobody has weighed: mass, balance point, inertia, torque, battery.

    python -m embr_twin.rover.budget                  # ranges for the current CAD
    python -m embr_twin.rover.budget --nominal > my_rover.json   # one RoverConfig at mid-range

A budget (embr_twin/rover/budgets/*.json) lists the parts found in the CAD with their place, and a
range for each unknown mass, density or thickness. One draw gives one *consistent* rover: total mass,
COM and inertia come from the same parts, so no impossible combination can appear. When a part is
weighed, replace its entry and rerun; nothing else changes.
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from embr_harness.reference.mechanics import box_inertia, combine, inertia_valid
from embr_twin.distributions import draw
from embr_twin.rover.config import DrivetrainSpec, RoverConfig

BUDGETS = Path(__file__).resolve().parent / "budgets"
FRICTION_IMPRATIO = 10.0  # numerical, not a rover property: parked creep barely falls above this


@dataclass(frozen=True)
class RoverDraw:
    """One possible EMBR, consistent in every number."""

    config: RoverConfig
    facts: dict[str, float]  # flat numbers for tables and sensitivity analysis


def _midpoint(spec: dict) -> float:
    kind = spec["dist"]
    if kind == "fixed":
        return float(spec["value"])
    if kind == "choice":
        w = np.asarray(spec.get("weights", [1.0] * len(spec["options"])), dtype=float)
        return float(sum(a * _midpoint(o) for a, o in zip(w / w.sum(), spec["options"])))
    if kind == "uniform":
        return 0.5 * (spec["low"] + spec["high"])
    raise ValueError(f"no midpoint for {kind}")


def _shape_inertia(shape: str, m: float, size) -> np.ndarray:
    if shape == "box":
        return box_inertia(m, *size)
    if shape == "cyl_y":  # solid cylinder with its axis along y
        r, w = 0.5 * size[0], size[1]
        side = m * (3 * r * r + w * w) / 12
        return np.diag([side, 0.5 * m * r * r, side])
    raise ValueError(f"unknown shape {shape!r}")


class RoverBudget:
    def __init__(self, spec: dict) -> None:
        self.spec, self.name = spec, spec["name"]

    @classmethod
    def load(cls, name_or_path: str | Path = "embr_cad_v1") -> "RoverBudget":
        p = Path(name_or_path)
        return cls(json.loads((p if p.suffix else BUDGETS / f"{name_or_path}.json").read_text()))

    def nominal(self) -> RoverDraw:
        """Middle of every range, parts exactly where the CAD puts them."""
        return self._build(_midpoint, lambda part, n: np.zeros((n, 3)), f"{self.name}_nominal")

    def sample(self, rng: np.random.Generator, label: str = "draw", extra_parts=()) -> RoverDraw:
        """One random rover. `extra_parts` (payload) come last, so they do not change the rest of the draw."""
        # The offset is shared by equal parts: a wrong mounting place is wrong on both sides.
        def shift(part, n):
            d = np.tile(rng.normal(0.0, part["position_sd_m"], 3), (n, 1))
            if n > 1:
                d[:, 1] = 0.0  # mirrored parts stay mirrored
            return d
        return self._build(lambda s: draw(s, rng), shift, f"{self.name}_{label}", extra_parts)

    def _build(self, value, shift, name: str, extra_parts=()) -> RoverDraw:
        s, roller = self.spec, self.spec["rollers"]["part"]
        chassis, rollers, roller_mass, part_mass = [], [], 0.0, {}

        def add(part: dict) -> None:
            nonlocal roller_mass
            at = np.asarray(part["at_m"], dtype=float)
            if "mass_kg" in part:
                m = value(part["mass_kg"])
            else:
                m = value(part["density_kg_m3"]) * value(part["volume_m3"])
            items = [(m, c, _shape_inertia(part["shape"], m, part["size_m"])) for c in at + shift(part, len(at))]
            part_mass[part["name"]] = m * len(at)
            if part["name"] == roller:
                roller_mass = m
                rollers.extend(items)
            else:
                chassis.extend(items)

        for part in s["parts"]:
            add(part)
        d, b = s["drivetrain"], s["battery"]
        eff, derate = value(d["gear_efficiency"]), value(d["torque_derating"])
        capacity, usable, speed = value(b["cell_capacity_ah"]), value(b["usable_fraction"]), value(s["max_speed_cap_m_s"])
        resistance = value(s["motion_resistance"])
        if "whole" in s:
            chassis = [self._to_scales(s["whole"], value, chassis, rollers, name)]
        for part in extra_parts:
            add(part)
        mass, com, tensor = combine(chassis)
        ok, why = inertia_valid(tensor)
        if not ok:
            raise ValueError(f"{name}: {why}")
        total, com_all, _ = combine(chassis + rollers)
        dt = DrivetrainSpec(d["motor_torque_nm"] * derate, d["motor_speed_rad_s"], d["gear_ratio"], eff,
                            d["gear_torque_limit_nm"], source=f"budget {self.name}")
        # What turns with a simulated roller: both pod wheels, the belt, and the rotor through the gear.
        r = next(p for p in s["parts"] if p["name"] == roller)["size_m"][0] / 2
        n = {p["name"]: len(p["at_m"]) for p in s["parts"]}
        spin = (0.5 * roller_mass * r * r + 0.5 * part_mass["track_wheels_inner"] / n["track_wheels_inner"] * r * r
                + part_mass["track_belts"] / n["track_belts"] * r * r
                + d["rotor_inertia_kg_m2"] * d["gear_ratio"] ** 2)
        energy = b["cells"] * b["cell_voltage_v"] * capacity
        ixx, iyy, izz = np.diag(tensor)
        weighed = "partly measured, see its file" if "measured" in s else "nothing was weighed"
        cfg = RoverConfig(
            name=name, drivetrain=dt, chassis_mass_kg=round(mass, 6), max_speed_cap_m_s=speed,
            inertial={"com_m": [float(v) for v in com],
                      "inertia_kg_m2": [float(v) for v in (ixx, iyy, izz, tensor[0, 1], tensor[0, 2], tensor[1, 2])]},
            wheel_drag_nm=float(resistance * total * 9.80665 * r / 4),
            friction_impratio=FRICTION_IMPRATIO, independent_pods=bool(d.get("independent_pods", {}).get("value", False)),
            extra_overrides={"wheel_mass": float(roller_mass),
                             "rotor_inertia_scale": float(spin / (0.5 * roller_mass * r * r))},
            notes=f"ESTIMATED from budget {self.name}; {weighed}.")
        half_w, half_l = 0.876046 / 2, 1.192186 / 2  # registry geom.track.separation / wheelbase
        height = float(com_all[2]) + r  # above the ground, on the simulated rollers
        facts = {"mass_kg": float(total), "com_x_m": float(com_all[0]), "com_y_m": float(com_all[1]),
                 "com_height_m": height, "ixx_kg_m2": float(ixx), "iyy_kg_m2": float(iyy), "izz_kg_m2": float(izz),
                 "wheel_torque_nm": dt.wheel_torque_nm(), "motion_resistance": resistance, "battery_wh": energy,
                 "battery_usable_wh": energy * usable,
                 "static_tip_side_deg": math.degrees(math.atan2(half_w - abs(com_all[1]), height)),
                 "static_tip_front_deg": math.degrees(math.atan2(half_l - abs(com_all[0]), height))}
        facts.update({f"part_{k}_kg": float(v) for k, v in part_mass.items()})
        return RoverDraw(cfg, facts)


    @staticmethod
    def _to_scales(whole: dict, value, chassis: list, rollers: list, name: str) -> tuple[float, np.ndarray, np.ndarray]:
        """Make the parts agree with the assembled rover on the scales: the body between the rollers is scaled to the
        weighed mass, keeping its shape, and moved so that the whole rover balances where it was found to balance."""
        m, c, tensor = combine(chassis)
        mr, cr, _ = combine(rollers)
        if "mass_kg" in whole:
            left = value(whole["mass_kg"]) - mr
            if left <= 0:
                raise ValueError(f"{name}: the rollers alone weigh more than the measured rover")
            m, tensor = left, tensor * (left / m)
        now = (m * c + mr * cr) / (m + mr)
        want = np.array([value(whole["com_m"][k]) if k in whole.get("com_m", {}) else now[i] for i, k in enumerate("xyz")])
        return float(m), c + (want - now) * (m + mr) / m, tensor


def ranges(budget: RoverBudget, n: int = 5000, seed: int = 0) -> dict:
    """5th, 50th and 95th percentile of every number, and which parts drive the mass uncertainty."""
    rng = np.random.default_rng(seed)
    rows = [budget.sample(rng).facts for _ in range(n)]
    tab = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    out = {k: [float(q) for q in np.quantile(v, [0.05, 0.5, 0.95])] for k, v in tab.items()}
    var = {k[5:-3]: float(np.cov(v, tab["mass_kg"])[0, 1]) for k, v in tab.items() if k.startswith("part_")}
    share = {k: v / sum(var.values()) for k, v in sorted(var.items(), key=lambda kv: -kv[1])}
    return {"budget": budget.name, "status": budget.spec["status"], "draws": n, "p05_p50_p95": out,
            "share_of_mass_variance": share, "nominal": budget.nominal().facts}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget", default="embr_cad_v1")
    ap.add_argument("--draws", type=int, default=5000)
    ap.add_argument("--nominal", action="store_true", help="print one RoverConfig JSON at mid-range")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    b = RoverBudget.load(a.budget)
    res = b.nominal().config.to_dict() if a.nominal else ranges(b, a.draws)
    text = json.dumps(res, indent=2)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
