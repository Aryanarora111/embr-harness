"""Versioned scenarios: validate, store, and turn into the world the simulator runs.

A scenario never changes after it is saved: saving again under the same id makes the next version.
Overridden distributions become a scene prior file of their own, so a live session, a recorded
episode and a Monte Carlo campaign all sample from exactly the same distributions.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
import math
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from embr_twin.api.models import SCHEMA_VERSION, Scenario, ScenarioSpec
from embr_twin.geo.dem import DEM, available
from embr_twin.rover.config import RoverConfig
from embr_twin.scene.mission_world import MissionWorld
from embr_twin.scene.priors import Hotspot, Log, Rock, ScenePrior, Tree, _bilinear, _rest_line

BUILT_IN = Path(__file__).resolve().parent / "scenario_files"
PATCH_HALF = 40.0  # EnvConfig default; checked against the environment in tests
EDGE_M = 45.0
ROCK_FLATNESS = 0.7  # DESIGN: height / diameter of a placed rock
START_CLEAR_M, HOTSPOT_GAP_M = 1.6, 3.5
SIGNED = {"trees.north_aspect_gain", "rocks.slope_gain_per_10deg"}
UPPER = {"probability": 1.0, "embedment": 1.0, "flatness": 1.0, "friction": 2.0, "trees.density_per_ha": 1500.0,
         "rocks.density_per_100m2": 25.0, "logs.density_per_ha": 300.0, "terrain_error.sigma_m": 3.0,
         "terrain_error.micro_roughness_m": 0.3, "hotspots.count_mean": 10.0, "hotspots.peak_c": 1000.0,
         "rover.torque_scale": 2.0, "rover.mass_scale": 3.0, "sensors.gnss_sigma_m": 20.0}


class ScenarioError(ValueError):
    """The scenario cannot be used. The message is meant for the person editing it."""


def runs_dir() -> Path:
    root = Path(os.environ.get("EMBR_RUNS_DIR") or Path(__file__).resolve().parents[2] / "runs" / "mission_control")
    root.mkdir(parents=True, exist_ok=True)
    return root


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".tmp{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps(obj, indent=1, allow_nan=False) + "\n")
    os.replace(tmp, path)


_dems: dict[str, DEM] = {}
_dem_lock = threading.Lock()


@functools.lru_cache(maxsize=1)
def terrain_ids() -> tuple[str, ...]:
    """Every imported grid, and every zone of one that a scene prior is set in."""
    grids = available()
    zones = {ScenePrior.load(n).spec.get("terrain", "cop30") for n in ScenePrior.names()}
    return (*grids, *sorted(z for z in zones - set(grids) if z.partition("@")[0] in grids))


def dem(terrain_id: str) -> DEM:
    if terrain_id not in terrain_ids():
        raise ScenarioError(f"unknown terrain {terrain_id!r}; available: {', '.join(terrain_ids())}")
    with _dem_lock:
        if terrain_id not in _dems:
            _dems[terrain_id] = DEM.load(name=terrain_id)
        return _dems[terrain_id]


def prior_parameters(spec: dict, prefix: str = "") -> dict[str, dict]:
    """Every distribution of a scene prior by dotted name."""
    out = {}
    for k, v in spec.items():
        if isinstance(v, dict):
            out.update({prefix + k: v} if "dist" in v else prior_parameters(v, f"{prefix}{k}."))
    return out


def derived_prior(s: Scenario) -> dict:
    spec = copy.deepcopy(ScenePrior.load(s.prior).spec)
    if not s.random_parameters and spec.get("terrain", "cop30") == s.terrain_id:
        return spec
    params = prior_parameters(spec)
    for r in s.random_parameters:
        d = params[r.name]
        new = {"uniform": {"dist": "uniform", "low": r.low, "high": r.high},
               "normal": {"dist": "normal", "mean": r.mean, "sd": r.sd}, "fixed": {"dist": "fixed", "value": r.value}}
        new = new[r.distribution]
        if r.distribution == "normal":
            new.update({k: v for k, v in (("min", r.low), ("max", r.high)) if v is not None})
        d.clear()
        d.update(new, basis=r.source)
    spec["terrain"] = s.terrain_id
    spec["name"] = f"{s.prior}+{s.id}-v{s.version}"
    return spec


def validate(s: ScenarioSpec) -> None:
    """Everything a field type cannot check. Raises ScenarioError with the first problem."""
    d = dem(s.terrain_id)
    if s.prior not in ScenePrior.names():
        raise ScenarioError(f"unknown scene prior {s.prior!r}")
    if s.rover not in RoverConfig.presets():
        raise ScenarioError(f"unknown rover preset {s.rover!r}")
    spec = ScenePrior.load(s.prior).spec
    params = prior_parameters(spec)
    names = [r.name for r in s.random_parameters]
    if len(set(names)) != len(names):
        raise ScenarioError("a random parameter is listed twice")
    for r in s.random_parameters:
        if r.name not in params:
            raise ScenarioError(f"{r.name!r} is not a parameter of prior {s.prior}")
        if params[r.name]["dist"] == "allometric":
            raise ScenarioError(f"{r.name} is a height law, not a distribution, and cannot be overridden")
        lo = {"uniform": r.low, "fixed": r.value, "normal": r.low}[r.distribution]
        hi = {"uniform": r.high, "fixed": r.value, "normal": r.high}[r.distribution]
        if r.name not in SIGNED:
            if lo is None or lo < 0:
                raise ScenarioError(f"{r.name} cannot be negative; give a lower bound of 0 or more")
        top = next((v for k, v in UPPER.items() if r.name == k or r.name.endswith(k)), None)
        if top is not None and (hi is None or hi > top):
            raise ScenarioError(f"{r.name} needs an upper bound of at most {top:g}")
    if s.start.mode == "fixed":
        w, so, e, n = d.bounds_EN()
        if not (w + EDGE_M <= s.start.E <= e - EDGE_M and so + EDGE_M <= s.start.N <= n - EDGE_M):
            raise ScenarioError(f"the start is outside terrain {s.terrain_id} (keep {EDGE_M:g} m from its edge)")
    lim = PATCH_HALF - 2.0
    if s.task == "drive":
        if s.goal.mode == "none":
            raise ScenarioError("a drive needs a goal")
        if s.hotspot_count is not None or s.search_area is not None:
            raise ScenarioError("hotspot_count and search_area belong to a search")
        if s.goal.mode == "fixed":
            if max(abs(s.goal.x), abs(s.goal.y)) > lim:
                raise ScenarioError(f"the goal must be within {lim:g} m of the start in x and y")
            if math.hypot(s.goal.x, s.goal.y) < 2.0:
                raise ScenarioError("the goal is closer than 2 m to the start")
    else:
        if s.goal.mode != "none":
            raise ScenarioError("a search has no goal point")
        if s.search_area is None:
            raise ScenarioError("a search needs a search area")
        x0, y0, x1, y1 = s.search_area
        if x1 - x0 < 4 or y1 - y0 < 4 or max(abs(v) for v in s.search_area) > PATCH_HALF - 6:
            raise ScenarioError(f"the search area must be at least 4 m wide and stay within {PATCH_HALF - 6:g} m of the start")
        if (s.hotspot_count is None) == (not s.hotspots):
            raise ScenarioError("give either hotspot_count (sampled) or a list of placed hotspots")
        for h in s.hotspots:
            if not (x0 <= h.x <= x1 and y0 <= h.y <= y1):
                raise ScenarioError(f"hot spot at {h.x:g}, {h.y:g} is outside the search area")
    for i, h in enumerate(s.hotspots):
        if max(abs(h.x), abs(h.y)) > lim or math.hypot(h.x, h.y) < START_CLEAR_M:
            raise ScenarioError(f"hot spot at {h.x:g}, {h.y:g} is off the patch or on the start")
        if any(math.hypot(h.x - o.x, h.y - o.y) < HOTSPOT_GAP_M for o in s.hotspots[:i]):
            raise ScenarioError(f"hot spots closer than {HOTSPOT_GAP_M:g} m cannot be told apart with a metre-class position fix")
    for o in s.obstacles:
        reach = (o.length_m or 0) / 2 if o.kind == "log" else o.size_m / 2
        if max(abs(o.x), abs(o.y)) > lim:
            raise ScenarioError(f"{o.kind} at {o.x:g}, {o.y:g} is off the patch")
        if _gap(o, 0.0, 0.0) < START_CLEAR_M - 0.6:
            raise ScenarioError(f"{o.kind} at {o.x:g}, {o.y:g} blocks the start")
        if s.goal.mode == "fixed" and _gap(o, s.goal.x, s.goal.y) < 1.0:
            raise ScenarioError(f"{o.kind} at {o.x:g}, {o.y:g} covers the goal")
        if o.kind == "log" and reach > lim:
            raise ScenarioError("log is longer than the patch")


def _gap(o, x: float, y: float) -> float:
    """Distance from a point to the surface of a placed obstacle, seen from above."""
    dx, dy, half = x - o.x, y - o.y, 0.0
    if o.kind == "log":
        c, s = math.cos(math.radians(o.yaw_deg)), math.sin(math.radians(o.yaw_deg))
        along = dx * c + dy * s
        half = max(-o.length_m / 2, min(o.length_m / 2, along))
        dx, dy = dx - half * c, dy - half * s
    return math.hypot(dx, dy) - o.size_m / 2


class ScenarioStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or runs_dir()) / "scenarios"
        self.lock = threading.Lock()
        self.built_in = {}
        for p in sorted(BUILT_IN.glob("*.json")):
            s = Scenario(**json.loads(p.read_text()), version=1, schema_version=SCHEMA_VERSION, status="ASSUMED", origin="built_in")
            validate(s)
            self.built_in[s.id] = s

    def versions(self, sid: str) -> list[int]:
        if sid in self.built_in:
            return [1]
        return sorted(int(p.stem[1:]) for p in (self.root / sid).glob("v*.json") if p.stem[1:].isdigit())

    def get(self, sid: str, version: int | None = None) -> Scenario:
        if sid in self.built_in:
            if version not in (None, 1):
                raise KeyError(f"{sid} has only version 1")
            return self.built_in[sid]
        have = self.versions(sid) if _safe(sid) else []
        v = version if version is not None else (have[-1] if have else None)
        if v not in have:
            raise KeyError(f"no scenario {sid!r}" + (f" version {version}" if version else ""))
        return Scenario(**json.loads((self.root / sid / f"v{v}.json").read_text()))

    def list(self) -> list[Scenario]:
        ids = sorted(p.name for p in self.root.glob("*") if p.is_dir()) if self.root.exists() else []
        return [*self.built_in.values(), *(self.get(i) for i in ids if self.versions(i))]

    def create(self, spec: ScenarioSpec) -> Scenario:
        validate(spec)
        with self.lock:
            if spec.id in self.built_in:
                raise ScenarioError(f"{spec.id} is a built-in scenario; save under another id")
            v = (self.versions(spec.id) or [0])[-1] + 1
            s = Scenario(**spec.model_dump(), version=v, schema_version=SCHEMA_VERSION, status="ASSUMED", origin="user",
                         created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            write_json(self.root / s.id / f"v{v}.json", s.model_dump())
            return s


def _safe(sid: str) -> bool:
    return bool(sid) and all(c.isascii() and (c.isalnum() or c == "-") for c in sid)


# ---- scenario -> world --------------------------------------------------------------------------
@dataclass(frozen=True)
class PlacedWorld(MissionWorld):
    """MissionWorld plus objects a person placed. Runs after sampling and before the model is built."""

    scenario: Scenario | None = None

    def place(self, scene, rng) -> None:
        s, truth = self.scenario, scene.truth
        if s.task == "drive" and s.goal.mode == "fixed":  # sampled objects must not sit on the goal
            gx, gy = s.goal.x, s.goal.y
            scene.trees = [t for t in scene.trees if math.hypot(t.x - gx, t.y - gy) > 1.5 + t.dbh / 2]
            scene.rocks = [r for r in scene.rocks if math.hypot(r.x - gx, r.y - gy) > 1.2 + r.rx]
            scene.logs = [g for g in scene.logs if math.hypot(g.x - gx, g.y - gy) > 1.5 + g.length / 2]
        for o in s.obstacles:
            z = _bilinear(truth.heights_local, truth, o.x, o.y)
            yaw, r = math.radians(o.yaw_deg), o.size_m / 2
            if o.kind == "rock":
                rz = r * ROCK_FLATNESS
                scene.rocks.append(Rock(o.x, o.y, z + 0.4 * rz, r, r, rz, yaw, False, 0.0, 0.7))
            elif o.kind == "tree":
                scene.trees.append(Tree(o.x, o.y, z, o.size_m, o.length_m))
            else:
                z0, z1 = _rest_line(truth, o.x, o.y, yaw, o.length_m, 0.6 * r)
                scene.logs.append(Log(o.x, o.y, 0.5 * (z0 + z1), o.length_m, r, yaw, z0, z1))
        if s.hotspots:
            scene.hotspots = [Hotspot(h.x, h.y, _bilinear(truth.heights_local, truth, h.x, h.y), h.peak_c, h.sigma_m, h.buried)
                              for h in s.hotspots]
        elif s.task == "search":
            super().place(scene, rng)


@dataclass
class World:
    """How to build the environment for one scenario. The seed picks the sample."""

    scenario: Scenario
    prior: str  # preset name, or path of the derived prior file
    prior_name: str
    prior_sha256: str

    @classmethod
    def of(cls, s: Scenario, root: Path | None = None) -> "World":
        spec = derived_prior(s)
        text = json.dumps(spec, sort_keys=True)
        sha = hashlib.sha256(text.encode()).hexdigest()
        if spec["name"] == s.prior:
            return cls(s, s.prior, s.prior, sha)
        path = (root or runs_dir()) / "priors" / f"{s.id}-v{s.version}-{sha[:10]}.json"
        if not path.exists():
            write_json(path, spec)
        return cls(s, str(path), spec["name"], sha)

    @property
    def sampled_only(self) -> bool:
        """True when nothing is placed or fixed, so `embr_twin.montecarlo` runs the very same episodes."""
        s = self.scenario
        return (s.task == "drive" and s.start.mode == "sampled" and s.goal.mode == "sampled" and not s.obstacles
                and not s.hotspots and not s.sensor_degradation.get("gnss_outage") and s.start.yaw_deg is None
                and s.time_budget_s == 150.0)

    def config(self, tick_s: float):
        from embr_twin.rl.env import EnvConfig

        s = self.scenario
        kw = dict(rover=s.rover, scene_prior=self.prior, action_period_s=tick_s, gnss=not s.sensor_degradation.get("gnss_outage", False))
        if s.task == "search":
            return EnvConfig(task="mission", max_episode_s=s.time_budget_s + 400.0, free_corridor_m=10.0, **kw)
        return EnvConfig(max_episode_s=s.time_budget_s, **kw)

    def reset_options(self, env_dem: DEM, seed: int) -> dict:
        s, o = self.scenario, {}
        world = None
        if s.task == "search":
            world = PlacedWorld(n_hotspots=s.hotspot_count or 0, area=tuple(s.search_area), scenario=s)
            o["goal"] = (0.0, 0.0)
            if s.start.mode == "sampled":
                o["centre"] = world.find_centre(env_dem, seed)
        elif s.obstacles or s.hotspots:
            world = PlacedWorld(scenario=s)
        if world is not None:
            o["mission"] = world
        if s.start.mode == "fixed":
            o["centre"] = (s.start.E, s.start.N)
        if s.start.yaw_deg is not None:
            o["yaw"] = math.radians(s.start.yaw_deg)
        if s.goal.mode == "fixed":
            o["goal"] = (s.goal.x, s.goal.y)
        return o
