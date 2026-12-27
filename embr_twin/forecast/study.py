"""A forecast study: which unknowns, which scenarios, and how one random draw becomes a rover and a world.

A study is one JSON file (forecast/studies/). Changing the site, the terrain data, the rover or a
scenario means editing or copying that file; no code changes.

Every parameter belongs to one of two loops, because they mean different things:
  * outer draw ("which EMBR, which site"): one true value exists, nobody has measured it.
  * inner episode ("where on the trail"): differs every time the rover drives.
Draw k uses the same random numbers in every scenario, so scenarios are compared on the same rovers.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from embr_twin.distributions import draw
from embr_twin.rover.budget import RoverBudget
from embr_twin.scene.priors import ScenePrior

STUDIES = Path(__file__).resolve().parent / "studies"
EPISODES_PER_DRAW_MAX = 1000
KEYS = {"name", "status", "summary", "site", "weather", "prior", "rover_budget", "seed_base", "leg", "prior_set", "hold_per_draw", "unknowns", "scenarios"}


def set_path(tree: dict, path: str, value: Any) -> None:
    """tree["a"]["b"] = value for path "a.b". The parent must exist, so a typo is an error."""
    *parents, last = path.split(".")
    for k in parents:
        tree = tree[k]
    if last not in tree:
        raise KeyError(f"{path!r} does not name an existing parameter")
    tree[last] = value


def get_path(tree: dict, path: str) -> Any:
    for k in path.split("."):
        tree = tree[k]
    return tree


class Study:
    def __init__(self, spec: dict[str, Any]) -> None:
        if set(spec) - KEYS:  # a key nobody reads would look like a setting and do nothing
            raise ValueError(f"study {spec.get('name')!r} has unknown keys {sorted(set(spec) - KEYS)}; known: {sorted(KEYS)}")
        self.spec, self.name = spec, spec["name"]

    @classmethod
    def load(cls, name_or_path: str | Path = "quail_ridge_v1") -> "Study":
        p = Path(name_or_path)
        p = p if p.suffix else STUDIES / f"{name_or_path}.json"
        spec = json.loads(p.read_text())
        if "extends" in spec:  # another study in the same folder, with these top-level keys replaced
            base = cls.load(p.parent / f"{spec.pop('extends')}.json").spec
            spec = {**base, **spec, "leg": {**base["leg"], **spec.get("leg", {})}}
        return cls(spec)

    @property
    def scenarios(self) -> list[str]:
        return list(self.spec["scenarios"])

    def leg(self, scenario: str) -> dict[str, Any]:
        return {**self.spec["leg"], **self.spec["scenarios"][scenario].get("leg", {})}

    def seed(self, k: int, j: int) -> int:
        if j >= EPISODES_PER_DRAW_MAX:
            raise ValueError(f"at most {EPISODES_PER_DRAW_MAX} episodes per draw")
        return self.spec["seed_base"] + k * EPISODES_PER_DRAW_MAX + j

    def draw(self, scenario: str, k: int) -> dict[str, Any]:
        """Outer draw k: {"rover": RoverConfig dict, "prior": scene prior dict, "unknowns": flat numbers}."""
        s, sc = self.spec, self.spec["scenarios"][scenario]
        # One stream per parameter: a scenario that changes one of them leaves all the others alone.
        def rng(label: str) -> np.random.Generator:
            tag = int.from_bytes(hashlib.sha256(label.encode()).digest()[:8], "big")
            return np.random.default_rng(np.random.SeedSequence([s["seed_base"], k, tag]))

        prior = copy.deepcopy(ScenePrior.load(s["prior"]).spec)
        for path, v in {**s.get("prior_set", {}), **sc.get("prior_set", {})}.items():
            set_path(prior, path, copy.deepcopy(v))
        prior.pop("rover", None)  # the rover comes from the budget; scaling it again would count it twice
        unknown_specs = {p: get_path(prior, p) for p in s.get("hold_per_draw", [])}
        unknown_specs.update(s.get("unknowns", {}))
        unknown_specs.update(sc.get("unknowns", {}))
        unknowns: dict[str, float] = {}
        for path, spec in unknown_specs.items():
            v = unknowns[path] = draw(spec, rng(path))
            held = isinstance(get_path(prior, path), dict)  # a whole parameter, or one number inside it
            set_path(prior, path, {"dist": "fixed", "value": v} if held else v)
        prior["name"] = f"{prior['name']}:{self.name}:{scenario}:{k}"

        budget = copy.deepcopy(RoverBudget.load(s["rover_budget"]).spec)
        for path, v in sc.get("budget_set", {}).items():
            set_path(budget, path, copy.deepcopy(v))
        rover = RoverBudget(budget).sample(rng("rover"), f"{scenario}_{k}", extra_parts=sc.get("add_parts", ()))
        if "battery" in prior:  # the battery is a part of the rover, so its size comes from there
            wh, usable = rover.facts["battery_wh"], rover.facts["battery_usable_wh"]
            prior["battery"]["capacity_wh"] = {"dist": "fixed", "value": wh}
            prior["battery"]["usable_fraction"] = {"dist": "fixed", "value": usable / wh}
        unknowns.update({f"rover.{n}": v for n, v in rover.facts.items() if not n.startswith("part_")})
        config = rover.config.to_dict()
        scale = sc.get("body_scale")  # what if the estimate itself is off: same shape, other mass
        if scale:
            config["chassis_mass_kg"] *= scale
            config["inertial"]["inertia_kg_m2"] = [scale * v for v in config["inertial"]["inertia_kg_m2"]]
            unknowns["rover.mass_kg"] += (scale - 1.0) * rover.config.chassis_mass_kg
        return {"rover": config, "prior": prior, "unknowns": unknowns}
