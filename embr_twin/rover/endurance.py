"""How far one battery charge goes, on the real slopes of the site.

    python -m embr_twin.rover.endurance --route pine_trail

Energy = resistance and climbing (through motor and gearbox losses) + electronics while the clock runs.
Going downhill saves nothing except the resistance it offsets: no energy goes back into the battery.
Every input is a range (rover/budgets/), so the answer is one too.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from embr_twin.distributions import draw
from embr_twin.geo.dem import DEM
from embr_twin.geo.paths import Paths
from embr_twin.rover.budget import BUDGETS, RoverBudget

G = 9.80665


def profile(dem: DEM, xy: np.ndarray, step: float = 10.0) -> tuple[np.ndarray, float]:
    """Slope of each `step` along a line, and its length. Shorter bumps are left out."""
    along = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    at = np.linspace(0, along[-1], max(2, int(round(along[-1] / step)) + 1))
    z = np.array([dem.height(np.interp(s, along, xy[:, 0]), np.interp(s, along, xy[:, 1])) for s in at])
    return np.diff(z) / np.diff(at), float(along[-1])


def wh_per_m(grades: np.ndarray, mass: float, speed: float, gear_eff: float, resistance: float, e: dict[str, float]) -> float:
    """Average battery energy per metre of path over the given grades."""
    force = mass * G * (resistance * e["turning_factor"] + grades)
    drive = np.clip(force, 0.0, None).mean() / (gear_eff * e["motor_and_controller_efficiency"])
    return float((drive + e["electronics_w"] / (speed * e["moving_share"])) / 3600)


def estimate(budget: RoverBudget, energy: dict, dem: DEM, xy: np.ndarray, detour: tuple[float, float], draws: int = 4000, seed: int = 0) -> dict:
    grades, one_way = profile(dem, xy)
    rng, km, trips, need = np.random.default_rng(seed), [], [], []
    for _ in range(draws):
        r = budget.sample(rng)
        e = {k: draw(v, rng) for k, v in energy.items() if isinstance(v, dict)}
        stretch = rng.uniform(*detour)  # weaving around things: the same climb over a longer way
        both_ways = np.concatenate([grades, -grades[::-1]]) / stretch
        w = wh_per_m(both_ways, r.facts["mass_kg"], r.config.max_speed_cap_m_s, r.config.drivetrain.gear_efficiency,
                     r.facts["motion_resistance"], e)
        path = 2 * one_way * stretch
        km.append(r.facts["battery_usable_wh"] / w / 1000)
        need.append(w * path)
        trips.append(r.facts["battery_usable_wh"] / (w * path))
    q = [0.05, 0.5, 0.95]
    return {"status": "ESTIMATED", "range_km_p05_p50_p95": np.quantile(km, q).tolist(),
            "round_trip_wh_p05_p50_p95": np.quantile(need, q).tolist(),
            "chance_one_charge_covers_the_round_trip": float(np.mean(np.array(trips) >= 1)),
            "route": {"one_way_m": one_way, "net_climb_m": float(grades.sum() * one_way / len(grades)),
                      "total_climb_m": float(np.clip(grades, 0, None).sum() * one_way / len(grades)), "detour_factor": list(detour)},
            "note": "conditional on the assumed ranges in rover/budgets/energy_v1.json; no probing, no driving in circles"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget", default="embr_cad_v1")
    ap.add_argument("--energy", type=Path, default=BUDGETS / "energy_v1.json")
    ap.add_argument("--terrain", default="hrdem1m")
    ap.add_argument("--detour", type=float, nargs=2, default=(1.0, 1.25), help="driven length / mapped length, low and high (ASSUMED)")
    ap.add_argument("--site", default="quail_ridge")
    ap.add_argument("--route", default="pine_trail", help="a route in geo/routes/<site>.json")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    res = estimate(RoverBudget.load(a.budget), json.loads(a.energy.read_text()), DEM.load(name=a.terrain),
                   Paths.load(a.site).route(a.route), tuple(a.detour))
    print(json.dumps(res, indent=2))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
