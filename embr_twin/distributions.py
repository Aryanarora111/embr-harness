"""Named probability distributions written as JSON, shared by every module that samples something.

A spec is {"dist": <kind>, ...numbers..., "basis": <where the numbers come from>}. Kinds: fixed,
uniform, triangular, normal, lognormal, choice. Optional "min"/"max" clip the result.
"""
from __future__ import annotations

from typing import Any

import numpy as np


def draw(spec: dict[str, Any], rng: np.random.Generator, size=None):
    kind = spec["dist"]
    if kind == "fixed":
        v = spec["value"]
        return v if size is None else np.full(size, v, dtype=float)
    if kind == "uniform":
        v = rng.uniform(spec["low"], spec["high"], size)
    elif kind == "triangular":
        v = rng.triangular(spec["low"], spec["mode"], spec["high"], size)
    elif kind == "lognormal":
        v = spec["median"] * np.exp(spec["sigma"] * rng.standard_normal(size))
    elif kind == "normal":
        v = rng.normal(spec["mean"], spec["sd"], size)
    elif kind == "choice":  # one of several specs, e.g. a part that is either aluminium or plastic
        if size is not None:
            raise ValueError("choice draws one value at a time")
        w = np.asarray(spec.get("weights", [1.0] * len(spec["options"])), dtype=float)
        return draw(spec["options"][int(rng.choice(len(w), p=w / w.sum()))], rng)
    else:
        raise ValueError(f"unknown dist {kind}")
    if "min" in spec or "max" in spec:
        v = np.clip(v, spec.get("min", -np.inf), spec.get("max", np.inf))
    return float(v) if size is None else v
