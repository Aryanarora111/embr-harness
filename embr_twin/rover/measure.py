"""From measurements of the physical rover to a simulated one.

    python -m embr_twin rover template > embr_twin/rover/measurements/embr_01.json
    python -m embr_twin rover build embr_twin/rover/measurements/embr_01.json --name embr_01 [--write]

Fill in `measured` and `uncertainty` (plus or minus, same unit) for what you have. What stays null keeps its
estimated range, so one weighing is already useful. `build` compares each value with the estimate and with what
the policy practised on. With --write it saves, all under the new name:

    rover/budgets    the ranges that are left        rover/presets   the middle of them, one rover
    scene/priors     the default world, with the measured ground, receiver and rover spread
    forecast/studies the forecast and the training exam for this rover       rl/recipes  the training run

Nothing that exists is changed. To use the rover everywhere, put its names in embr_twin/defaults.py.
"""
from __future__ import annotations

import argparse
import copy
import functools
import json
import math
from pathlib import Path

import numpy as np

from embr_twin import defaults
from embr_twin.rover.budget import BUDGETS, RoverBudget, _midpoint
from embr_twin.rover.config import PRESETS

FORMAT = "embr_measurements_v1"
READINESS, FORECAST = "rover_readiness_v1", "quail_ridge_v1"
# name: (unit, the number of a drawn rover it compares with, how to measure it)
ROVER = {
    "mass_kg": ("kg", "rover.mass_kg", "Weigh the assembled rover with battery and probe: one scale under each of the four pods, add them up."),
    "com_x_m": ("m", "rover.com_x_m", "From the four scales on level ground: 1.192 m x (front share - 0.5). Forward of the middle is positive."),
    "com_y_m": ("m", "rover.com_y_m", "From the four scales: 0.876 m x (left share - 0.5). Left of the middle is positive."),
    "com_height_m": ("m", "rover.com_height_m",
                     "Above the ground. Raise the front by a known angle, weigh again: height = pod wheel radius + 1.192 x (rise of the rear share) / tan(angle)."),
    "wheel_torque_nm": ("N m", "rover.wheel_torque_nm",
                        "Largest torque at one pod drive wheel: hold the wheel with a lever on a luggage scale at the current limit. Newtons x lever length."),
    "motion_resistance": ("fraction of weight", "rover.motion_resistance",
                          "Tow it slowly on level trail with the drives open: newtons on the scale / (mass x 9.81)."),
    "battery_wh": ("Wh", "rover.battery_wh", "Full charge to cut-off through a watt-hour meter, or cell label capacity x cells x 3.6 V."),
    "speed_cap_m_s": ("m/s", None, "The top speed the team allows in the field."),
}
DRIVE = {
    "gear_ratio": ("1", "Motor turns per wheel turn, with every belt and gear stage. Changes with the gearbox."),
    "motor_torque_nm": ("N m", "Continuous torque from the motor datasheet. Changes with the motor."),
    "motor_speed_rad_s": ("rad/s", "Loaded speed from the motor datasheet at the battery voltage."),
}
WORLD = {
    "ground_friction": ("1", "ground.friction.mean", "Pull the braked rover on the trail until it slides: newtons / (mass x 9.81). Average of several places."),
    "gnss_sigma_m": ("m", "sensors.gnss_sigma_m", "Leave the receiver still under the trees for 10 minutes: standard deviation of the fixes, one axis."),
}
# Shape comes from the CAD body in the rover simulator and cannot be set here, only checked.
SHAPE = {"track_separation_m": 0.876046, "wheelbase_m": 1.192186, "pod_wheel_diameter_m": None}

# What a rover with this body can have at all. Wide on purpose: it catches a wrong unit or a slipped digit, not a surprise.
POSSIBLE = {
    "mass_kg": (1.0, 300.0), "com_x_m": (-0.596, 0.596), "com_y_m": (-0.438, 0.438), "com_height_m": (0.02, 0.8),
    "wheel_torque_nm": (0.1, 200.0), "motion_resistance": (0.005, 1.0), "battery_wh": (20.0, 5000.0), "speed_cap_m_s": (0.05, 3.0),
    "gear_ratio": (1.0, 500.0), "motor_torque_nm": (0.01, 20.0), "motor_speed_rad_s": (10.0, 5000.0),
    "ground_friction": (0.05, 1.5), "gnss_sigma_m": (0.005, 30.0),
}
PART_FACTOR = 4.0  # a weighed part this many times above its highest estimate is taken for a wrong unit or a wrong part
SINGLE = {*DRIVE, "speed_cap_m_s"}  # used as one number; a range for them is not modelled


@functools.lru_cache(maxsize=1)
def practised(draws: int = 40) -> dict[str, tuple[float, float]]:
    """Smallest and largest value of everything the training scenarios vary."""
    from embr_twin.forecast.study import Study

    study, seen = Study.load(READINESS), {}
    for sc in study.scenarios:
        for k in range(draws):
            for name, v in study.draw(sc, k)["unknowns"].items():
                seen.setdefault(name, []).append(v)
    return {k: (float(min(v)), float(max(v))) for k, v in seen.items()}


def _estimates(budget: RoverBudget, n: int = 2000) -> dict[str, list[float]]:
    rng = np.random.default_rng(0)
    rows = [budget.sample(rng).facts for _ in range(n)]
    return {k: [float(q) for q in np.quantile([r[k] for r in rows], [0.05, 0.5, 0.95])] for k in rows[0]}


def _blank(unit: str, how: str, estimate) -> dict:
    return {"measured": None, "uncertainty": None, "unit": unit, "estimate_p05_p50_p95": estimate, "how": how}


def template(budget_name: str = "embr_cad_v1") -> dict:
    b = RoverBudget.load(budget_name)
    est, spec = _estimates(b), b.spec
    r3 = lambda q: [round(v, 4) for v in q]  # noqa: E731
    out = {"format": FORMAT, "budget": budget_name, "measured_on": None, "measured_by": None, "notes": "",
           "rover": {k: _blank(u, how, r3(est[f.split(".", 1)[1]]) if f else spec["max_speed_cap_m_s"]["value"])
                     for k, (u, f, how) in ROVER.items()},
           "drive": {k: _blank(u, how, spec["drivetrain"][k]) for k, (u, how) in DRIVE.items()},
           "world": {k: _blank(u, how, None) for k, (u, _, how) in WORLD.items()},
           "shape": {k: _blank("m", "Tape measure. Only compared with the CAD body.", v if v else _roller(spec)) for k, v in SHAPE.items()},
           "parts": {}}
    for p in spec["parts"]:
        n = len(p["at_m"])
        out["parts"][p["name"]] = _blank("kg", f"Weigh one of the {n}" if n > 1 else "Weigh it",
                                         [round(v / n, 4) for v in est[f"part_{p['name']}_kg"]])
    return out


def _roller(spec: dict) -> float:
    return next(p for p in spec["parts"] if p["name"] == spec["rollers"]["part"])["size_m"][0]


def _number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _given(m: dict) -> list[tuple[str, str, float, float]]:
    """Every filled-in value as (group, name, value, uncertainty). Refuses half-filled, unknown and impossible entries."""
    known = {"rover": ROVER, "drive": DRIVE, "world": WORLD, "shape": SHAPE, "parts": None}
    if not isinstance(m, dict) or m.get("format") != FORMAT:
        raise ValueError(f"not a {FORMAT} file; start from `python -m embr_twin rover template`")
    out, bad = [], [f"{k} is not a known group" for k in m if k not in {*known, "format", "budget", "measured_on", "measured_by", "notes"}]
    for group, names in known.items():
        entries = m.get(group, {})
        if not isinstance(entries, dict) or not all(isinstance(e, dict) for e in entries.values()):
            bad.append(f"{group} must hold entries like the ones in the template")
            continue
        for k, e in entries.items():
            if names is not None and k not in names:
                bad.append(f"{group}.{k} is not a known measurement")
                continue
            v, u = e.get("measured"), e.get("uncertainty")
            if v is None:
                continue
            lo, hi = POSSIBLE.get(k, (0.0, math.inf))
            if u is None:
                bad.append(f"{group}.{k} needs an uncertainty (plus or minus, {e.get('unit')})")
            elif not (_number(v) and _number(u) and u >= 0):
                bad.append(f"{group}.{k} must be a finite number, without quotes, with an uncertainty of zero or more")
            elif not k.startswith("com_") and v - u <= 0:
                bad.append(f"{group}.{k} must stay above zero")
            elif not lo <= v - u <= v + u <= hi:
                bad.append(f"{group}.{k} = {v} +- {u} is not possible for this rover ({lo:g} to {hi:g} {e.get('unit') or ''}): check the unit".replace(" )", ")"))
            else:
                out.append((group, k, float(v), float(u)))
    if bad:
        raise ValueError("; ".join(bad))
    return out


def _dist(v: float, u: float, basis: str) -> dict:
    return {"dist": "uniform", "low": v - u, "high": v + u, "basis": basis} if u else {"dist": "fixed", "value": v, "basis": basis}


def build(m: dict, name: str) -> dict:
    """{"files": {path: content}, "report": rows, "missing": names}. Writes nothing."""
    given = _given(m)
    if not any(g != "shape" for g, *_ in given):
        raise ValueError("nothing is measured yet: fill in `measured` and `uncertainty` for at least one value")
    basis = f"MEASURED {m.get('measured_on') or '(date missing)'} by {m.get('measured_by') or '(name missing)'}"
    if not isinstance(m.get("budget"), str) or not (BUDGETS / f"{m['budget']}.json").is_file():
        raise ValueError(f"unknown budget {m.get('budget')!r}; choose from {', '.join(sorted(p.stem for p in BUDGETS.glob('*.json')))}")
    old = RoverBudget.load(m["budget"])
    spec = copy.deepcopy(old.spec)
    spec.update(name=name, measured={f"{g}.{k}": [v, u] for g, k, v, u in given},
                summary=f"{old.name} with the measured values of the physical rover put in; the rest is still estimated.",
                status="PARTLY MEASURED")
    got = {k: (v, u) for g, k, v, u in given if g != "parts"}
    parts, was = {p["name"]: p for p in spec["parts"]}, _estimates(old)
    for g, k, v, u in given:
        if g == "parts":
            if k not in parts:
                raise ValueError(f"no part {k!r} in budget {old.name}")
            parts[k].pop("density_kg_m3", None), parts[k].pop("volume_m3", None)
            parts[k].update(mass_kg=_dist(v, u, basis), basis=basis)
    if "mass_kg" in got:
        weighed = sum((v - u) * len(parts[k]["at_m"]) for g, k, v, u in given if g == "parts")
        if weighed > sum(got["mass_kg"]):
            raise ValueError(f"the weighed parts alone are {weighed:.3g} kg, more than the whole rover ({got['mass_kg'][0]:g} kg)")
    for g, k, v, _ in given:
        top = was[f"part_{k}_kg"][2] / len(parts[k]["at_m"]) if g == "parts" else math.inf
        if v > PART_FACTOR * top + 1.0:
            raise ValueError(f"one {k} of {v:g} kg is far above its estimate (at most {top:.2g} kg): check the unit and the part")
    d = spec["drivetrain"]
    for k in DRIVE:
        if k in got:
            d[k] = got[k][0]
    whole, r = {}, _roller(spec) / 2
    if "mass_kg" in got:
        whole["mass_kg"] = _dist(*got["mass_kg"], basis)
    com = {a: _dist(got[k][0] - z, got[k][1], basis) for a, k, z in
           (("x", "com_x_m", 0.0), ("y", "com_y_m", 0.0), ("z", "com_height_m", r)) if k in got}
    if com:
        whole["com_m"] = com
    if whole:
        spec["whole"] = whole
    if "wheel_torque_nm" in got:
        v, u = got["wheel_torque_nm"]
        if v + u > (d["gear_torque_limit_nm"] or math.inf):
            raise ValueError(f"wheel torque {v} N m is above the gearbox rating {d['gear_torque_limit_nm']}: check the lever arm, or the gearbox entry")
        eff = _midpoint(d["gear_efficiency"])
        full = d["motor_torque_nm"] * d["gear_ratio"] * eff
        d["gear_efficiency"] = {"dist": "fixed", "value": eff, "basis": "inside the measured wheel torque"}
        d["torque_derating"] = _dist(v / full, u / full, basis)
    if "motion_resistance" in got:
        spec["motion_resistance"] = _dist(*got["motion_resistance"], basis)
    if "battery_wh" in got:
        b = spec["battery"]
        k = b["cells"] * b["cell_voltage_v"]
        b["cell_capacity_ah"] = _dist(got["battery_wh"][0] / k, got["battery_wh"][1] / k, basis)
    if "speed_cap_m_s" in got:
        spec["max_speed_cap_m_s"] = {"dist": "fixed", "value": got["speed_cap_m_s"][0], "basis": basis}

    new = RoverBudget(spec)
    preset = new.nominal().config.to_dict() | {"name": name}
    root = Path(__file__).resolve().parents[1]
    files = {BUDGETS / f"{name}.json": spec, PRESETS / f"{name}.json": preset}
    after = _estimates(new)
    files.update(_followers(root, name, after, got, basis))
    return {"files": files, "report": _report(given, was, practised(), spec), "after": after,
            "missing": [f"rover.{k}" for k in ROVER if k not in got] + [f"world.{k}" for k in WORLD if k not in got]}


def _followers(root: Path, name: str, est: dict, got: dict, basis: str) -> dict:
    """World, studies and training recipe for this rover, derived from the current ones."""
    from embr_twin.scene.priors import ScenePrior

    base = ScenePrior.load(defaults.PRIOR).spec.get("derived_from", defaults.PRIOR)  # not another rover's measurements
    prior = copy.deepcopy(ScenePrior.load(base).spec)
    prior["name"] = f"{prior['name']}_{name}"
    prior["derived_from"] = base
    for key, fact in (("mass_scale", "mass_kg"), ("torque_scale", "wheel_torque_nm")):  # spread left around the preset
        lo, mid, hi = est[fact]
        prior["rover"][key] = {"dist": "uniform", "low": lo / mid, "high": hi / mid, "basis": f"5 to 95% range of budget {name}"}
    if "ground_friction" in got:
        v, u = got["ground_friction"]
        prior["ground"]["friction"] = {"dist": "normal", "mean": v, "sd": max(0.06, u), "min": 0.1, "max": 1.1,
                                       "basis": f"{basis}; at least 0.06 ASSUMED spread between places"}
    if "gnss_sigma_m" in got:
        prior["sensors"]["gnss_sigma_m"] = _dist(*got["gnss_sigma_m"], basis)
    files = {root / "scene" / "priors" / f"{prior['name']}.json": prior}
    folder = root / "forecast" / "studies"
    for study in (FORECAST, READINESS):
        s = {"extends": study, "name": f"{study}_{name}", "status": "PARTLY MEASURED", "rover_budget": name}
        unknowns = json.loads((folder / f"{study}.json").read_text()).get("unknowns", {})
        for k, (_, path, _how) in WORLD.items():
            if k in got:
                unknowns[path] = _dist(*got[k], basis)
        files[folder / f"{s['name']}.json"] = s | {"unknowns": unknowns}
    recipe = json.loads((root / "rl" / "recipes" / "quail_ridge.json").read_text())
    files[root / "rl" / "recipes" / f"{name}.json"] = recipe | {"name": name, "study": f"{READINESS}_{name}",
                                                                "summary": f"The long run for the measured rover {name}. Start it from the released policy."}
    return files


def _taken(k: str, u: float) -> str:
    return "taken over; used as one number, its uncertainty is NOT used" if u and k in SINGLE else "taken over"


def _report(given, est, trained, spec) -> list[dict]:
    rows = []
    for g, k, v, u in given:
        fact = {"rover": ROVER, "world": WORLD}.get(g, {}).get(k, (None, None))[1]
        row = {"value": f"{g}.{k}", "measured": v, "uncertainty": u, "estimated": None, "practised": None}
        if g == "shape":
            cad = SHAPE[k] or _roller(spec)
            row["estimated"] = [cad]
            row["verdict"] = "matches the CAD body" if abs(v - cad) <= max(u, 0.02 * cad) else \
                "DIFFERS from the CAD body: the simulated shape has to be changed in the rover simulator"
        elif g == "drive":
            row["verdict"] = _taken(k, u)
        elif g == "parts":
            n = len(next(p for p in spec["parts"] if p["name"] == k)["at_m"])
            lo, _, hi = (q / n for q in est[f"part_{k}_kg"])
            row["estimated"] = [lo, hi]
            row["verdict"] = "as estimated" if lo <= v <= hi else "outside the estimate; its range is replaced"
        else:
            if fact and fact.startswith("rover."):
                q = est[fact[6:]]
                row["estimated"] = [q[0], q[2]]
            if fact in trained:
                lo, hi = trained[fact]
                row["practised"] = [lo, hi]
                row["verdict"] = "inside what training covers" if lo <= v - u and v + u <= hi else \
                    "OUTSIDE what training covers: examine the policy for this rover, then train on"
            else:
                row["verdict"] = _taken(k, u)
        rows.append(row)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="embr_twin rover", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    t = sub.add_parser("template", help="print an empty measurement sheet")
    t.add_argument("--budget", default="embr_cad_v1")
    b = sub.add_parser("build", help="compare a filled-in sheet with the estimate, and with --write save the rover")
    b.add_argument("sheet", type=Path)
    b.add_argument("--name", required=True)
    b.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    if a.do == "template":
        print(json.dumps(template(a.budget), indent=1))
        return 0
    if not a.name.isidentifier():
        ap.error("--name may hold letters, digits and _ only")
    try:
        res = build(json.loads(a.sheet.read_text()), a.name)
    except (OSError, ValueError) as e:  # a broken JSON file is a ValueError too
        ap.exit(1, f"{e}\n")
    span = lambda q: "" if not q else " to ".join(f"{v:.3g}" for v in q)  # noqa: E731
    print(f"{'value':28s} {'measured':>18s} {'estimated':>18s} {'practised':>18s}  verdict")
    for r in res["report"]:
        print(f"{r['value']:28s} {r['measured']:>9.3g} +- {r['uncertainty']:<5.2g} {span(r['estimated']):>18s} {span(r['practised']):>18s}  {r['verdict']}")
    print("still estimated:", ", ".join(res["missing"]) or "nothing")
    if not a.write:
        print("nothing written; add --write to save this rover")
        return 0
    there = [str(p) for p in res["files"] if p.exists()]
    if there:
        ap.exit(1, "these exist already, choose another name: " + ", ".join(there) + "\n")
    for p, content in res["files"].items():
        p.write_text(json.dumps(content, indent=1) + "\n")
        print("wrote", p)
    prior = next(p.stem for p in res["files"] if p.parent.name == "priors")
    print(f'use it everywhere: ROVER = "{a.name}" and PRIOR = "{prior}" in embr_twin/defaults.py')
    print(f"odds: python -m embr_twin forecast run --study {FORECAST}_{a.name} --out runs/forecast/{a.name}")
    print(f"training: python -m embr_twin train --recipe {a.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
