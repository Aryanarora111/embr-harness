"""Reference mechanics: unit conversion, inertia validity, parallel axis, drivetrain and
static stability estimates. Every function returns SI. Worked examples in
knowledge/06_MECHANICAL_AND_PHYSICS.md are produced by worked_examples() so the
numbers in the docs are computed, not hand-typed.
"""
from __future__ import annotations

import math

import numpy as np

UNIT_TO_SI = {
    "m": 1.0, "mm": 1e-3, "cm": 1e-2, "in": 0.0254,
    "kg": 1.0, "g": 1e-3, "lb": 0.45359237,
    "N*m": 1.0, "mN*m": 1e-3, "N*mm": 1e-3,
    "rad/s": 1.0, "rpm": 2 * math.pi / 60,
    "rad": 1.0, "deg": math.pi / 180,
    "kg*m^2": 1.0, "g*cm^2": 1e-7, "kg*mm^2": 1e-6,
    "s": 1.0, "ms": 1e-3,
    "A": 1.0, "V": 1.0, "W": 1.0, "1": 1.0,
    "mN*m/A": 1e-3, "N*m/A": 1.0,
}


def to_si(value: float, unit: str) -> float:
    if unit not in UNIT_TO_SI:
        raise KeyError(f"unknown unit {unit}; add it with a documented factor")
    return value * UNIT_TO_SI[unit]


def inertia_valid(I: np.ndarray, tol: float = 1e-12) -> tuple[bool, str]:
    I = np.asarray(I, dtype=float)
    if I.shape != (3, 3) or not np.allclose(I, I.T, atol=tol):
        return False, "inertia must be symmetric 3x3"
    ev = np.linalg.eigvalsh(I)
    if np.any(ev <= 0):
        return False, f"non-positive principal moment {ev}"
    a, b, c = sorted(ev)
    if a + b < c * (1 - 1e-9):
        return False, f"triangle inequality violated: {a}+{b}<{c}"
    return True, "ok"


def parallel_axis(I_com: np.ndarray, mass: float, d: np.ndarray) -> np.ndarray:
    """Inertia about a point displaced by d from the COM: I_O = I_C + m (|d|^2 E - d d^T)."""
    d = np.asarray(d, dtype=float)
    return np.asarray(I_com, dtype=float) + mass * (d @ d * np.eye(3) - np.outer(d, d))


def rotate_inertia(I: np.ndarray, R: np.ndarray) -> np.ndarray:
    return R @ np.asarray(I, dtype=float) @ R.T


def box_inertia(m: float, sx: float, sy: float, sz: float) -> np.ndarray:
    return m / 12 * np.diag([sy * sy + sz * sz, sx * sx + sz * sz, sx * sx + sy * sy])


def combine(parts: list[tuple[float, np.ndarray, np.ndarray]]) -> tuple[float, np.ndarray, np.ndarray]:
    """parts: (mass, com_xyz, I_about_own_com) in a common frame -> total mass, COM, inertia about COM."""
    M = sum(m for m, _, _ in parts)
    com = sum(m * np.asarray(c, float) for m, c, _ in parts) / M
    I = sum(parallel_axis(Ic, m, np.asarray(c, float) - com) for m, c, Ic in parts)
    return M, com, I


def drivetrain(motor_nominal_torque: float, motor_nominal_speed_rad_s: float, motor_stall_torque: float,
               gear_ratio: float, gear_efficiency: float, gear_cont_torque_limit: float,
               gear_int_torque_limit: float, sprocket_radius: float, n_motors: int,
               current_limit_A: float | None = None, torque_constant: float | None = None) -> dict:
    """Ideal steady-state drivetrain envelope (no slip, no thermal derating)."""
    out_cont = min(motor_nominal_torque * gear_ratio * gear_efficiency, gear_cont_torque_limit)
    peak_motor = motor_stall_torque
    if current_limit_A and torque_constant:
        peak_motor = min(peak_motor, current_limit_A * torque_constant)
    out_peak = min(peak_motor * gear_ratio * gear_efficiency, gear_int_torque_limit)
    w_out = motor_nominal_speed_rad_s / gear_ratio
    return {
        "output_torque_cont_Nm": out_cont, "output_torque_peak_Nm": out_peak,
        "output_speed_nominal_rad_s": w_out, "track_speed_nominal_m_s": w_out * sprocket_radius,
        "tractive_force_cont_total_N": n_motors * out_cont / sprocket_radius,
        "tractive_force_peak_total_N": n_motors * out_peak / sprocket_radius,
    }


def max_grade_motor_limited(force_total: float, mass: float, crr: float = 0.0, g: float = 9.80665) -> float:
    """Largest slope (rad) where available force covers m g (sin th + Crr cos th). Solved numerically."""
    lo, hi = 0.0, math.pi / 2
    if force_total < mass * g * crr:
        return 0.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if mass * g * (math.sin(mid) + crr * math.cos(mid)) <= force_total:
            lo = mid
        else:
            hi = mid
    return lo


def max_grade_traction_limited(mu: float, crr: float = 0.0) -> float:
    """Uniform rigid slope, Coulomb friction: tan(th) <= mu - Crr (small-Crr approximation)."""
    return math.atan(max(mu - crr, 0.0))


def static_tip_angle(half_support: float, com_height: float, com_offset: float = 0.0) -> float:
    """Static rollover angle about one support edge for a rigid body on a rigid plane:
    atan((half_support - offset_toward_edge) / com_height). Not a safe operating limit."""
    return math.atan2(half_support - com_offset, com_height)


def worked_examples() -> dict:
    """Numbers quoted in the knowledge base. Inputs with provenance are in the parameter registry;
    the mass and COM height below are ILLUSTRATIVE because EMBR's are unknown."""
    rpm = UNIT_TO_SI["rpm"]
    dt = drivetrain(motor_nominal_torque=0.972, motor_nominal_speed_rad_s=3800 * rpm, motor_stall_torque=4.56,
                    gear_ratio=20700 / 988, gear_efficiency=0.92, gear_cont_torque_limit=22.5, gear_int_torque_limit=34.5,
                    sprocket_radius=0.08899787650217117, n_motors=4, current_limit_A=30.0, torque_constant=0.0467)
    ex = {"drivetrain": dt}
    ex["nominal_output_power_per_motor_W"] = dt["output_torque_cont_Nm"] * dt["output_speed_nominal_rad_s"]
    ex["gearhead_cont_power_limit_W"] = 300.0
    ex["gearhead_power_exceeded_at_nominal_point"] = ex["nominal_output_power_per_motor_W"] > 300.0
    ex["cont_tractive_force_at_1mps_power_limited_N"] = min(dt["tractive_force_cont_total_N"], 4 * 300.0 / 1.0)
    for mass in (40.0, 80.0, 120.0, 160.0):
        ex[f"motor_limited_grade_deg_m{int(mass)}"] = math.degrees(max_grade_motor_limited(dt["tractive_force_cont_total_N"], mass, crr=0.05))
    ex["traction_limited_grade_deg_mu0.6"] = math.degrees(max_grade_traction_limited(0.6, 0.05))
    ex["traction_limited_grade_deg_mu0.4"] = math.degrees(max_grade_traction_limited(0.4, 0.05))
    half_lat = 0.8760460913181305 / 2
    half_lon = 1.1921862363815308 / 2
    for h in (0.20, 0.30, 0.40):
        ex[f"static_tip_lateral_deg_h{h:.2f}"] = math.degrees(static_tip_angle(half_lat, h))
        ex[f"static_tip_longitudinal_deg_h{h:.2f}"] = math.degrees(static_tip_angle(half_lon, h))
    return ex


if __name__ == "__main__":
    import json

    print(json.dumps(worked_examples(), indent=2))
