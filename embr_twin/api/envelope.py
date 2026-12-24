"""Value envelopes: every number the UI may show carries its unit, provenance and source.

`null` is the only way to say "not known": an envelope whose provenance is UNKNOWN or UNAVAILABLE
never holds a number, and a non-finite number never leaves the backend.
"""
from __future__ import annotations

import math
from typing import Any

PROVENANCE = ("SIM_STATE", "SENSOR", "MEASURED", "SOURCE", "COMPUTED", "ILLUSTRATIVE", "UNKNOWN", "UNAVAILABLE")


def env(value: Any, unit: str, provenance: str, source: str, t: float | None = None) -> dict:
    if provenance not in PROVENANCE:
        raise ValueError(f"unknown provenance {provenance!r}")
    if provenance in ("UNKNOWN", "UNAVAILABLE"):
        value = None
    elif value is None:
        provenance = "UNAVAILABLE"
    elif isinstance(value, (list, tuple)):
        value = [float(v) if math.isfinite(v) else None for v in value]
    else:
        value = float(value)
        if not math.isfinite(value):
            value, provenance = None, "UNAVAILABLE"
    return {"value": value, "unit": unit, "provenance": provenance, "source": source, "t": t}


def unknown(unit: str, source: str) -> dict:
    return env(None, unit, "UNKNOWN", source)


# Protocol bookkeeping, not quantities. Every other number needs an envelope or a labelled block.
PROTOCOL_KEYS = frozenset({"schema_version", "scenario_version", "seq", "tick", "generation", "version", "t", "ref", "status", "nx", "ny",
                           "last_teleop_seq", "id", "seed", "seed_base", "index"})


def numbers_without_provenance(o: Any, path: str = "$", covered: bool = False) -> list[str]:
    """Paths of numbers that neither sit in an object with a `provenance` label nor are protocol fields."""
    if isinstance(o, dict):
        covered = covered or o.get("provenance") in PROVENANCE
        return [p for k, v in o.items() if not (k in PROTOCOL_KEYS and isinstance(v, (int, float)))
                for p in numbers_without_provenance(v, f"{path}.{k}", covered)]
    if isinstance(o, (list, tuple)):
        return [p for i, v in enumerate(o) for p in numbers_without_provenance(v, f"{path}[{i}]", covered)]
    return [path] if isinstance(o, (int, float)) and not isinstance(o, bool) and not covered else []
