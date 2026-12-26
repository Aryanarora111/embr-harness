"""Probabilistic scene model: the rover never knows the exact terrain.

A ScenePrior (JSON in embr_twin/scene/priors/) holds distributions for
  * terrain error: the true ground = known DEM + correlated error field + micro-roughness
  * trees, rocks and logs: inhomogeneous Poisson placement driven by slope and aspect,
    with size distributions
Each parameter records its basis and how to estimate it from data. Sampling is fully
determined by the seed, so every Monte Carlo run is reproducible.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from embr_twin import defaults
from embr_twin.distributions import draw
from embr_twin.geo.dem import Patch
from embr_twin.scene import snow

PRIORS = Path(__file__).resolve().parent / "priors"


@dataclass
class Tree:
    x: float
    y: float
    z: float
    dbh: float
    height: float


@dataclass
class Rock:
    x: float
    y: float
    z: float  # centre height
    rx: float
    ry: float
    rz: float
    yaw: float
    free: bool
    mass: float
    friction: float
    z_drop: float | None = None  # support model: centre height when compiled as a loose body (z is the anchored height)
    rolling: float = 0.0  # effective rolling resistance (length / radius), support model only


@dataclass
class Log:
    x: float
    y: float
    z: float
    length: float
    radius: float
    yaw: float
    z0: float | None = None  # centre height at each end when the log follows the ground
    z1: float | None = None


@dataclass
class Hotspot:
    x: float
    y: float
    z: float
    peak_c: float
    sigma: float
    buried: bool


@dataclass
class SceneSample:
    """What the world really is (truth) next to what the rover was told (belief)."""

    belief: Patch
    truth: Patch
    trees: list[Tree] = field(default_factory=list)
    rocks: list[Rock] = field(default_factory=list)
    logs: list[Log] = field(default_factory=list)
    hotspots: list[Hotspot] = field(default_factory=list)
    ground_friction: float | None = None
    sensor_noise: dict[str, float] = field(default_factory=dict)
    rover_scale: dict[str, float] = field(default_factory=dict)  # torque_scale, mass_scale
    extra_resistance: float = 0.0  # snow: more rolling resistance, as a share of the weight
    battery: dict[str, float] = field(default_factory=dict)  # arguments of rover/battery.py; empty: no battery model
    blocked_trail: bool = False
    params: dict[str, float] = field(default_factory=dict)  # the per-scene draws, for analysis
    hotspot_spec: dict = field(default_factory=dict)  # the prior's hot spot distributions, for mission worlds
    reclassified: list[dict] = field(default_factory=list)  # small rocks anchored because of the local slope

    def summary(self) -> dict[str, Any]:
        return {**self.params, "n_trees": len(self.trees), "n_rocks": len(self.rocks),
                "n_free_rocks": sum(r.free for r in self.rocks), "n_reclassified_rocks": len(self.reclassified), "n_logs": len(self.logs),
                "n_hotspots": len(self.hotspots), "blocked_trail": self.blocked_trail,
                "terrain_error_rms_m": float(np.std(self.truth.heights_local - self.belief.heights_local))}


def correlated_field(shape, spacing: float, sigma: float, corr_len: float, rng: np.random.Generator) -> np.ndarray:
    """Zero-mean Gaussian random field with a Gaussian covariance of length corr_len, std sigma."""
    n_r, n_c = shape
    noise = rng.standard_normal((n_r, n_c))
    ky = np.fft.fftfreq(n_r, d=spacing)[:, None]
    kx = np.fft.fftfreq(n_c, d=spacing)[None, :]
    filt = np.exp(-0.5 * (2 * np.pi) ** 2 * (kx ** 2 + ky ** 2) * (corr_len / 2) ** 2)
    f = np.real(np.fft.ifft2(np.fft.fft2(noise) * filt))
    return f * (sigma / max(f.std(), 1e-12))


class ScenePrior:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec
        self.name = spec["name"]
        self._objects = None  # mapped trees, loaded on first use

    @classmethod
    def load(cls, name_or_path: str | Path = defaults.PRIOR) -> "ScenePrior":
        p = Path(name_or_path)
        if not p.suffix:
            p = PRIORS / f"{name_or_path}.json"
        spec = json.loads(p.read_text())
        if "extends" in spec:  # another prior in the same folder; a group given here adds to or replaces its entries
            base = cls.load(p.parent / f"{spec.pop('extends')}.json").spec
            spec = {**base, **{k: {**base[k], **v} if isinstance(v, dict) and isinstance(base.get(k), dict) else v
                               for k, v in spec.items()}}
        return cls(spec)

    @staticmethod
    def names() -> list[str]:
        return sorted(p.stem for p in PRIORS.glob("*.json"))

    # ------------------------------------------------------------------------------------
    def sample(self, belief: Patch, rng: np.random.Generator, keep_clear: list[tuple[float, float]] = (),
               objects: bool = True, terrain_error: bool = True) -> SceneSample:
        s, params = self.spec, {}
        h = belief.heights_local.copy()
        if terrain_error:
            te = s["terrain_error"]
            sig, corr = draw(te["sigma_m"], rng), draw(te["corr_length_m"], rng)
            rough = draw(te["micro_roughness_m"], rng)
            params.update(terrain_sigma_m=sig, terrain_corr_m=corr, micro_roughness_m=rough)
            h = h + correlated_field(h.shape, belief.spacing, sig, corr, rng)
            if rough > 0:
                from embr_twin.geo.dem import synthetic_roughness

                h = h + synthetic_roughness(h.shape, belief.spacing, rough, rng)
            h = h - _bilinear(h, belief, 0.0, 0.0)  # keep z = 0 under the start
        truth = Patch(h, belief.spacing, belief.half_size, belief.centre_E, belief.centre_N, belief.H0,
                      belief.roughness_m)
        scene = SceneSample(belief=belief, truth=truth, params=params, hotspot_spec=s.get("hotspots", {}))
        if objects:
            slope, aspect = _slope_aspect(belief)
            area_ha = (2 * belief.half_size) ** 2 / 1e4
            clear = list(keep_clear) + [(0.0, 0.0)]
            self._trees(scene, slope, aspect, area_ha, clear, rng)
            self._rocks(scene, slope, area_ha, clear, rng)
            self._logs(scene, area_ha, clear, rng)
            self._blocked_trail(scene, keep_clear, rng)
            self._hotspots(scene, clear, rng)
        g = s.get("ground")
        if g:
            scene.ground_friction = float(draw(g["friction"], rng))
            scene.params["ground_friction"] = scene.ground_friction
        sn = s.get("sensors")
        if sn:
            scene.sensor_noise = {k: float(draw(v, rng)) for k, v in sn.items()}
        rv = s.get("rover")
        if rv:
            scene.rover_scale = {k: float(draw(v, rng)) for k, v in rv.items()}
            scene.params.update(scene.rover_scale)
        if "battery" in s:
            scene.battery = {k: float(draw(v, rng)) for k, v in s["battery"].items()}
        if "snow" in s:  # last, so that the world under it is the same with and without
            snow.cover(scene, s["snow"], rng)
        return scene

    def _blocked_trail(self, scene, keep_clear, rng) -> None:
        sc = self.spec.get("scenarios")
        if not sc or not keep_clear or rng.uniform() > draw(sc["blocked_trail_probability"], rng):
            return
        gx, gy = keep_clear[0]
        f = rng.uniform(0.35, 0.65)
        x, y = f * gx, f * gy
        across = math.atan2(gy, gx) + math.pi / 2 + rng.normal(0, 0.2)
        d = draw(self.spec["logs"]["diameter_m"], rng) if "logs" in self.spec else 0.3
        length = float(draw(sc["blocked_log_length_m"], rng))
        scene.logs.append(self._log(scene.truth, float(x), float(y), length, float(d / 2), float(across)))
        scene.blocked_trail = True

    def _log(self, truth, x, y, length, radius, yaw) -> Log:
        lift = 0.6 * radius
        if "support" not in self.spec:  # v0: horizontal at the height under its centre
            return Log(x, y, _bilinear(truth.heights_local, truth, x, y) + lift, length, radius, yaw)
        z0, z1 = _rest_line(truth, x, y, yaw, length, lift)
        return Log(x, y, 0.5 * (z0 + z1), length, radius, yaw, z0, z1)

    def _hotspots(self, scene, clear, rng) -> None:
        h = self.spec.get("hotspots")
        if not h:
            return
        lim = scene.belief.half_size - 3.0
        for _ in range(rng.poisson(draw(h["count_mean"], rng))):
            x, y = rng.uniform(-lim, lim, 2)
            scene.hotspots.append(Hotspot(float(x), float(y), _bilinear(scene.truth.heights_local, scene.truth, x, y),
                                          float(draw(h["peak_c"], rng)), float(draw(h["sigma_m"], rng)),
                                          bool(rng.uniform() < draw(h["buried_probability"], rng))))

    # ------------------------------------------------------------------------------------
    def _candidates(self, n_max_mean: float, belief: Patch, rng) -> np.ndarray:
        n = rng.poisson(n_max_mean)
        lim = belief.half_size - 1.0
        return rng.uniform(-lim, lim, size=(n, 2))

    def _trees(self, scene, slope, aspect, area_ha, clear, rng) -> None:
        t = self.spec["trees"]
        if "inventory" in t:
            return self._mapped_trees(scene, area_ha, clear, rng)
        dens = draw(t["density_per_ha"], rng)
        gain = draw(t["north_aspect_gain"], rng)
        scene.params["tree_density_per_ha"] = dens
        lam_max = dens * math.exp(abs(gain)) * area_ha
        spacing, clear_r = draw(t["min_spacing_m"], rng), draw(t["clear_radius_m"], rng)
        placed: list[Tree] = []
        for x, y in self._candidates(lam_max, scene.belief, rng):
            a = _sample_grid(aspect, scene.belief, x, y)
            accept = math.exp(gain * math.cos(a)) / math.exp(abs(gain))
            if rng.uniform() > accept or _near(x, y, clear, clear_r):
                continue
            if any((p.x - x) ** 2 + (p.y - y) ** 2 < spacing ** 2 for p in placed):
                continue
            dbh = draw(t["trunk_dbh_m"], rng)
            hm = t["height_m"]
            height = hm["a"] * dbh ** hm["b"] * math.exp(hm["noise_sigma"] * rng.standard_normal())
            placed.append(Tree(float(x), float(y), _bilinear(scene.truth.heights_local, scene.truth, x, y),
                               float(dbh), float(height)))
        scene.trees = placed

    def _mapped_trees(self, scene, area_ha, clear, rng) -> None:
        """Trees where the lidar saw them, with its errors: some are not trees, some trees were missed."""
        t, b = self.spec["trees"], scene.belief
        if self._objects is None:
            from embr_twin.geo.canopy import SiteObjects

            self._objects = SiteObjects.load(t["inventory"])
        found = self._objects.trees_near(b.centre_E, b.centre_N, b.half_size - 1.0)
        recall, precision = draw(t["recall"], rng), draw(t["precision"], rng)
        real = found[rng.uniform(size=len(found)) < precision]
        n_missed = rng.poisson(len(real) * (1 - recall) / recall)
        lim = b.half_size - 1.0
        # Missed trees are mostly small ones under taller neighbours: heights from the lower half of the stand.
        low = np.sort(found[:, 2])[: max(len(found) // 2, 1)] if len(found) else np.array([5.0])
        missed = np.column_stack([rng.uniform(-lim, lim, (n_missed, 2)), rng.choice(low, n_missed)])
        hm, jitter, clear_r = t["height_m"], draw(t["position_sd_m"], rng), draw(t["clear_radius_m"], rng)
        for x, y, height in np.vstack([real, missed]):
            x, y = x + rng.normal(0, jitter), y + rng.normal(0, jitter)
            if _near(x, y, clear, clear_r) or max(abs(x), abs(y)) > lim:
                continue
            dbh = (height / hm["a"]) ** (1 / hm["b"]) * math.exp(hm["noise_sigma"] / hm["b"] * rng.standard_normal())
            scene.trees.append(Tree(float(x), float(y), _bilinear(scene.truth.heights_local, scene.truth, x, y),
                                    float(np.clip(dbh, 0.04, 1.2)), float(height)))
        scene.params["tree_density_per_ha"] = len(scene.trees) / area_ha

    def _rocks(self, scene, slope, area_ha, clear, rng) -> None:
        r = self.spec["rocks"]
        dens = draw(r["density_per_100m2"], rng)
        gain = draw(r["slope_gain_per_10deg"], rng)
        scene.params["rock_density_per_100m2"] = dens
        smax = float(np.degrees(slope).max())
        lam_max = dens * (area_ha * 100) * math.exp(gain * smax / 10)
        lam_max = min(lam_max, 3000)
        free_below, rho = draw(r["free_below_m"], rng), draw(r["density_kg_m3"], rng)
        out, sup = [], self.spec.get("support")
        for x, y in self._candidates(lam_max, scene.belief, rng):
            sdeg = math.degrees(_sample_grid(slope, scene.belief, x, y))
            if rng.uniform() > math.exp(gain * (sdeg - smax) / 10):
                continue
            d = draw(r["diameter_m"], rng)
            if _near(x, y, clear, 1.2 + d / 2):
                continue
            flat, emb = draw(r["flatness"], rng), draw(r["embedment"], rng)
            rx, ry, rz = d / 2, d / 2 * rng.uniform(0.6, 1.0), d / 2 * flat
            free, roll = d < free_below, 0.0
            ground = _bilinear(scene.truth.heights_local, scene.truth, x, y)
            if sup:
                roll = sup["rolling_coeff"]["value"]
                true_deg = _true_slope_deg(scene.truth, x, y)
                if free and true_deg >= sup["free_max_slope_deg"]["value"]:
                    free = False
                    scene.reclassified.append({"rock": len(out), "slope_deg": true_deg, "diameter_m": float(d)})
            z = ground + rz * (1.0 if free else (1 - 2 * emb)) + (0.01 if free else 0.0)
            z_drop = None
            if sup:  # anchored height: sunk by the slope drop across the rock, so the downhill side never floats
                z_drop = ground + rz + 0.01 if free else None
                z = ground + rz * (1 - 2 * emb) - max(rx, ry) * math.tan(math.radians(sdeg)) - sup["anchor_sink_m"]["value"]
            mass = rho * 4 / 3 * math.pi * rx * ry * rz
            out.append(Rock(float(x), float(y), float(z), rx, ry, rz, float(rng.uniform(0, math.pi)), free,
                            float(mass), float(draw(r["friction"], rng)), z_drop, roll if free else 0.0))
        scene.rocks = out

    def _logs(self, scene, area_ha, clear, rng) -> None:
        lg = self.spec.get("logs")
        if not lg:
            return
        dens = draw(lg["density_per_ha"], rng)
        scene.params["log_density_per_ha"] = dens
        out = []
        for x, y in self._candidates(dens * area_ha, scene.belief, rng):
            length, d = draw(lg["length_m"], rng), draw(lg["diameter_m"], rng)
            if _near(x, y, clear, 1.5 + length / 2):
                continue
            out.append(self._log(scene.truth, float(x), float(y), float(length), float(d / 2),
                                 float(rng.uniform(0, math.pi))))
        scene.logs = out


def _true_slope_deg(truth: Patch, x: float, y: float, e: float = 0.5) -> float:
    """Local slope of the true ground over +-e metres."""
    h = truth.height_local
    return math.degrees(math.atan(math.hypot((h(x + e, y) - h(x - e, y)) / (2 * e), (h(x, y + e) - h(x, y - e)) / (2 * e))))


def _rest_line(truth: Patch, x, y, yaw, length, lift, k: int = 9) -> tuple[float, float]:
    """End heights of a straight log resting on the ground: the lowest line on or above the ground
    (+ lift) at k points along it, so it lies on two supports and bridges the hollows between."""
    s = np.linspace(-0.5, 0.5, k)
    sup = np.array([truth.height_local(x + t * length * math.cos(yaw), y + t * length * math.sin(yaw)) for t in s]) + lift
    lines = [sup[i] + (sup[j] - sup[i]) / (s[j] - s[i]) * (s - s[i]) for i in range(k) for j in range(i + 1, k)]
    best = min((q for q in lines if np.all(q >= sup - 1e-9)), key=lambda q: float(q.mean()))
    return float(best[0]), float(best[-1])


def _near(x, y, pts, r) -> bool:
    return any((x - a) ** 2 + (y - b) ** 2 < r * r for a, b in pts)


def _bilinear(h: np.ndarray, p: Patch, x: float, y: float) -> float:
    return Patch(h, p.spacing, p.half_size, 0, 0, 0).height_local(x, y)


def _sample_grid(grid: np.ndarray, p: Patch, x: float, y: float) -> float:
    n = grid.shape[0]
    c = int(round((x + p.half_size) / p.spacing))
    r = int(round((p.half_size - y) / p.spacing))
    return float(grid[min(max(r, 0), n - 1), min(max(c, 0), n - 1)])


def _slope_aspect(p: Patch):
    from embr_harness.reference.terrain_hfield import slope_aspect

    return slope_aspect(p.heights_local, p.spacing, p.spacing)
