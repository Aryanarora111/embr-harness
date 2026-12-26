"""Numbers for gate G_registry: is every rover parameter sourced, in SI units, physical, and honest about what nobody knows?"""
from __future__ import annotations

import json
import math
import re
from fractions import Fraction
from pathlib import Path

import numpy as np

from embr_harness.reference.mechanics import inertia_valid

from embr_twin.rover.budget import RoverBudget
from embr_twin.rover.config import RoverConfig

REGISTRY = Path(__file__).resolve().parents[3] / "embr_harness" / "spec" / "parameter_registry.seed.json"
SI = {"m", "kg", "s", "rad", "rad/s", "N", "N*m", "kg*m^2", "V", "A", "ohm", "W", "K", "Hz", "N*m/A", "rad/s/V", "1", "px", "m,rad"}
OTHER_UNITS = {"Wh": "J is the SI unit, but battery capacity is quoted in Wh everywhere, so the registry keeps it"}
TO_SI = {"in": 0.0254, "mN*m": 1e-3, "mN*m/A": 1e-3, "rpm": 2 * math.pi / 60, "rpm/V": 2 * math.pi / 60, "g": 1e-3, "g*cm^2": 1e-7,
         "deg": math.pi / 180}
SHIFT = {"degC": 273.15}
DRAWS = 200


def numbers(v) -> list[float]:
    """Every number inside a value, however nested."""
    if isinstance(v, str) and re.fullmatch(r"\d+/\d+", v):  # a gear ratio as the maker gives it
        return [float(Fraction(v))]
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return []
    if isinstance(v, (int, float)):
        return [float(v)]
    return [x for q in (v.values() if isinstance(v, dict) else v) for x in numbers(q)]


def known(p: dict) -> bool:
    v = p["value_si"]
    return v is not None and not (isinstance(v, str) and v.upper().startswith("UNKNOWN"))


def lacks_provenance(p: dict) -> bool:
    """What kind of source, a note, and the source itself. For an UNKNOWN there is no source to name; the note says what to do about it."""
    return not (p.get("source_kind") and p.get("provenance_note") and p.get("calibration_status") and (p.get("source_ref") or p["source_kind"] == "UNKNOWN"))


def breaks_units(p: dict) -> bool:
    """A unit that is not SI, or a value that is not its original number converted."""
    unit, orig = p["unit_si"], p["unit_original"]
    if unit not in SI and unit not in OTHER_UNITS:
        return True
    a, b = numbers(p["value_si"]), numbers(p["value_original"])
    if orig in SHIFT:
        b = [x + SHIFT[orig] for x in b]
    elif orig in TO_SI:
        b = [x * TO_SI[orig] for x in b]
    elif orig != unit:
        return True
    return len(a) != len(b) or any(not math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-12) for x, y in zip(a, b))


def pretends_to_know(p: dict) -> bool:
    """A value where the source is UNKNOWN, no value where a source is named, or a measurement nobody made."""
    claims = p["source_kind"] != "UNKNOWN"
    measured = p["calibration_status"] == "MEASURED" and p["source_kind"] != "PHYSICAL_MEASUREMENT"
    return known(p) != claims or measured or (not claims and p["confidence"] != "none")


def tensors() -> dict[str, tuple[float, np.ndarray]]:
    """Mass and inertia of every rover the twin can build: the presets and many draws of the mass budget."""
    full = lambda c: np.array([[c[0], c[3], c[4]], [c[3], c[1], c[5]], [c[4], c[5], c[2]]])  # noqa: E731
    rovers = [RoverConfig.load(n) for n in RoverConfig.presets()]
    budget = RoverBudget.load()
    rovers += [budget.sample(np.random.default_rng(i), str(i)).config for i in range(DRAWS)]
    return {r.name: (r.chassis_mass_kg, full(r.inertial["inertia_kg_m2"])) for r in rovers if r.inertial}


def bad_tensors(found: dict) -> list[str]:
    return [n for n, (m, t) in found.items() if not (m > 0 and inertia_valid(t)[0])]


def measure() -> dict:
    params = json.loads(REGISTRY.read_text())["parameters"]
    found = tensors()
    each = {"params_missing_provenance": lacks_provenance, "si_unit_violations": breaks_units, "unknown_marked_as_known": pretends_to_know}
    hits = {k: [p["id"] for p in params if f(p)] for k, f in each.items()}
    if len({p["id"] for p in params}) != len(params):
        raise ValueError("the registry holds a parameter twice")
    return {"params_total": len(params), **{k: len(v) for k, v in hits.items()}, "invalid_inertia": len(bad_tensors(found)),
            "details": {**hits, "tensors_checked": len(found), "unknown": [p["id"] for p in params if not known(p)], "units_kept_on_purpose": OTHER_UNITS}}
