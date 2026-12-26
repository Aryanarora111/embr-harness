"""Does every part of the chain work together on this machine? Runs each once, small, without a screen.

    python -m embr_twin check [--only drive,train] [--jobs 2]

Each step is a command a person could type. The report (runs/check/<time>/report.json) names the command and the
log of every step, so whoever fixes a failure, a person or an assistant, can start from there. A pass means the
parts fit together. It says nothing about how good the driving is; that is what the forecast and the exam measure.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TIMEOUT_S = 900
# A measured rover, made up for this check, that differs from the estimate in what matters.
_SHEET = """
import json, sys
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
from embr_twin.rover.budget import RoverBudget
from embr_twin.rover.config import RoverConfig
from embr_twin.rover.measure import build, template
sheet = template()
sheet["rover"]["mass_kg"].update(measured=60.0, uncertainty=0.5)
sheet["rover"]["wheel_torque_nm"].update(measured=9.0, uncertainty=1.0)
made = build(sheet, "check_only")
preset = next(v for p, v in made["files"].items() if p.parent.name == "presets")
path = sys.argv[1] + "/rover.json"
open(path, "w").write(json.dumps(preset))
env = QuailRidgeNavEnv(EnvConfig(rover=path, scene_prior=None, max_episode_s=2.0))
env.reset(seed=3000000)
sim = env._tsim
mass = float(sum(sim.sim.model.body_mass[b] for b in sim._rover_bodies))
assert abs(mass - 60.0) < 0.6, mass
print("simulated rover weighs", round(mass, 2), "kg")
"""


def steps(out: Path) -> dict[str, tuple[str, list[str]]]:
    """name: (what it shows, command)"""
    py = [sys.executable, "-m"]
    return {
        "rover": ("measured values reach the physics", [sys.executable, "-c", _SHEET, str(out)]),
        "drive": ("terrain, rover, sensors and planner drive together",
                  [*py, "embr_twin", "drives", "--episodes", "2", "--workers", "1", "--policy", "planner", "--seed-base", "3000000",
                   "--out", str(out / "drives")]),
        "mission": ("the search mission runs and is judged (success is not needed here)",
                    [*py, "embr_twin", "mission", "--seeds", "1", "--hotspots", "1", "--budget", "400", "--workers", "1", "--out", str(out / "mission")]),
        "forecast": ("scenario odds are computed and reported",
                     [*py, "embr_twin", "forecast", "run", "--scenarios", "nominal", "--draws", "2", "--episodes", "1", "--out", str(out / "forecast")]),
        "train": ("a policy trains, is saved and loads again",
                  [*py, "embr_twin.rl.train", "--smoke", "--algo", "ppo", "--out", str(out / "policy")]),
        "dashboard": ("the dashboard's server answers with a live rover",
                      [*py, "pytest", "-q", "embr_twin/tests/test_api_app.py", "-p", "no:cacheprovider"]),
        "harness": ("goals, agents and skills are consistent", [sys.executable, "embr_harness/harness.py", "validate"]),
    }


def run_step(name: str, what: str, cmd: list[str], out: Path) -> dict:
    log, t0 = out / f"{name}.log", time.monotonic()
    env = {**os.environ, "OMP_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")]))}
    with open(log, "w") as f:
        try:
            code = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=TIMEOUT_S).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    row = {"step": name, "shows": what, "ok": code == 0, "exit": code, "seconds": round(time.monotonic() - t0, 1), "command": cmd, "log": str(log)}
    print(f"{'ok  ' if row['ok'] else 'FAIL'} {name:10s} {row['seconds']:6.1f} s  {what}", flush=True)
    result = out / name / "summary.json"
    if row["ok"] and name == "mission" and result.is_file():
        row["result"] = {k: v for k, v in json.loads(result.read_text()).items() if k in ("successes", "seeds", "states", "found", "hotspots")}
        print(f"     not a score, but for the record: {row['result']}", flush=True)
    if not row["ok"]:
        print("     " + "\n     ".join(log.read_text().splitlines()[-12:]), flush=True)
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="embr_twin check", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma-separated step names")
    ap.add_argument("--jobs", type=int, default=min(3, max(1, (os.cpu_count() or 2) - 1)))
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "check" / time.strftime("%Y%m%d-%H%M%S"))
    a = ap.parse_args(argv)
    a.out = a.out.resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    todo = steps(a.out)
    if a.only:
        unknown = set(a.only.split(",")) - set(todo)
        if unknown:
            ap.error(f"unknown steps {sorted(unknown)}; choose from {', '.join(todo)}")
        todo = {k: todo[k] for k in a.only.split(",")}
    t0 = time.monotonic()
    with ThreadPoolExecutor(a.jobs) as pool:
        rows = list(pool.map(lambda kv: run_step(kv[0], *kv[1], a.out), todo.items()))
    ok = all(r["ok"] for r in rows)
    (a.out / "report.json").write_text(json.dumps({"ok": ok, "steps": rows}, indent=1) + "\n")
    print(f"{'every part runs' if ok else 'something is broken'}; {time.monotonic() - t0:.0f} s; report: {a.out / 'report.json'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
