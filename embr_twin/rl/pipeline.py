"""One headless command that makes the driving policy better, and can be stopped at any time.

    python -m embr_twin.rl.pipeline --recipe proof                        # does the chain work
    caffeinate -i python -m embr_twin.rl.pipeline --recipe quail_ridge     # the long run (Mac; no caffeinate on Linux)
    python -m embr_twin.rl.pipeline --recipe quail_ridge --start policy:quail_ridge_ppo_v1   # from a released policy

    teach      imitate the classical planner (skipped with --start)
    practise   PPO from the current best, several seeds as parallel processes
    examine    every candidate on the same unseen rovers and places (rl/exam.py)
    keep       the best candidate replaces the current best only if it does better on those

Everything is in runs/pipeline/<name>/: state.json (what is done), leaderboard.md, one folder per
stage. The same command after a stop continues: finished stages are kept, PPO goes on from its last
checkpoint, exams from their last drive. The current best is chosen on development worlds, so its score
there is flattering: check it once on fresh ones (`exam --seed-base`) before releasing it.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from embr_twin.rl.exam import examine, gain

RECIPES = Path(__file__).resolve().parent / "recipes"


def load_recipe(name_or_path: str | Path) -> dict[str, Any]:
    p = Path(name_or_path)
    return json.loads((p if p.suffix else RECIPES / f"{name_or_path}.json").read_text())


class Pipeline:
    def __init__(self, recipe: dict[str, Any], out: Path, start: str | None = None, workers: int | None = None) -> None:
        self.r, self.out, self.workers = recipe, out, workers or mp.cpu_count() or 1
        out.mkdir(parents=True, exist_ok=True)
        self.file = out / "state.json"
        self.state = json.loads(self.file.read_text()) if self.file.exists() else {
            "recipe": recipe, "start": start, "best": None, "exams": {}, "cycles_done": 0}
        old = self.state
        if (old["recipe"], old["start"]) != (recipe, start):
            changed = {k for k in recipe if recipe[k] != old["recipe"].get(k)} - {"cycles", "summary"}
            if changed or old["start"] != start:
                raise ValueError(f"{out} was started with another {', '.join(sorted(changed)) or 'start policy'}; use --out")
            old["recipe"] = recipe  # more cycles may be added to a finished run
        self._save()

    def _save(self) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=1) + "\n")
        tmp.replace(self.file)  # never a half-written state

    # ---- stages ------------------------------------------------------------------------------
    def _call(self, jobs: dict[str, list[str]]) -> dict[str, int]:
        """Run Python modules side by side, one log file each, one math thread each."""
        env, procs = {**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}, {}
        try:
            for name, args in jobs.items():
                log = open(self.out / f"{name}.log", "a")
                procs[name] = subprocess.Popen([sys.executable, "-m", *args], stdout=log, stderr=subprocess.STDOUT, env=env)
            return {n: p.wait() for n, p in procs.items()}
        finally:
            for p in procs.values():
                if p.poll() is None:
                    p.terminate()

    def teach(self) -> str:
        t, out = self.r["teach"], self.out / "teach"
        cfg = out / "config.json"
        if not cfg.exists() or len(json.loads(cfg.read_text())["rounds"]) < t["rounds"]:
            print("[embr-pipeline] teach", flush=True)
            code = self._call({"teach": ["embr_twin.rl.imitate", "--study", self.r["study"], "--rounds", str(t["rounds"]), "--episodes",
                                         str(t["episodes"]), "--workers", str(self.workers), "--out", str(out),
                                         *(["--correct"] if t.get("correct") else [])]})
            if code["teach"]:
                raise RuntimeError(f"teaching failed, see {self.out / 'teach.log'}")
        return str(out)

    def practise(self, cycle: int, best: str) -> list[str]:
        p, jobs, outs = self.r["practice"], {}, []
        for s in range(p["seeds"]):
            name = f"cycle{cycle}_seed{s}"
            out = self.out / name
            outs.append(str(out))
            cfg = out / "config.json"
            if cfg.exists() and json.loads(cfg.read_text()).get("finished"):
                continue
            jobs[name] = ["embr_twin.rl.train", "--resume", best, "--study", self.r["study"], "--timesteps", str(p["timesteps"]),
                          "--n-envs", str(p["n_envs"]), "--learning-rate", str(p["learning_rate"]), "--seed", str(100 * cycle + s),
                          "--eval-episodes", "0", "--rollout", str(p.get("rollout", 1024)), "--out", str(out)]
            data = self.out / "teach" / "data"
            if p.get("teacher_steps") and data.exists():  # none when the run started from a released policy
                jobs[name] += ["--teacher-data", str(data), "--teacher-steps", str(p["teacher_steps"])]
        if jobs:
            print(f"[embr-pipeline] cycle {cycle}: {len(jobs)} seeds practise from {best}", flush=True)
        failed = [n for n, c in self._call(jobs).items() if c]
        if failed:
            print(f"[embr-pipeline] FAILED: {', '.join(failed)} (see the .log files)", flush=True)
        ok = [o for o in outs if Path(o).name not in failed]
        if not ok:
            raise RuntimeError("no seed finished its practice")
        return ok

    def exam(self, policy: str) -> list[dict]:
        from embr_twin.forecast.runner import code_hash

        code = code_hash()[:10]  # results of different code never mix
        name = Path(policy).name if not policy.startswith("policy:") else policy[7:]
        res, rows = examine(policy, self.out / "exams" / code / name, self.r["targets"], self.r["exam_draws"], self.workers,
                            planner_out=self.out / "exams" / code / "planner")
        self.state["exams"][policy] = {k: res[k] for k in ("success_all", "drives", "all_met", "code_sha256")} | {
            "gain_over_planner": next((r["value"] for r in res["results"] if r["metric"] == "gain_over_planner"), None),
            "met": [r["id"] for r in res["results"] if r["state"] == "met"]}
        self._save()
        self._board()
        return rows

    def _board(self) -> None:
        pct = lambda v: "-" if v is None else f"{100 * v:.1f}%"
        rows = sorted(self.state["exams"].items(), key=lambda kv: -(kv[1]["success_all"] or 0))
        (self.out / "leaderboard.md").write_text(
            f"# {self.r['name']}\n\nDevelopment worlds, simulation only. Current best: `{self.state['best']}`\n\n"
            "| Policy | Reached the goal | Against the planner | Drives | Targets met |\n|---|---|---|---|---|\n"
            + "".join(f"| {k} | {pct(v['success_all'])} | {pct(v['gain_over_planner'])} | {v['drives']} | {', '.join(v['met']) or 'none'} |\n"
                      for k, v in rows))

    # ---- everything ----------------------------------------------------------------------------
    def run(self) -> str:
        if self.state["best"] is None:
            self.state["best"] = self.state["start"] or self.teach()
            self._save()
        best_rows = self.exam(self.state["best"])
        e = self.state["exams"][self.state["best"]]
        if e["gain_over_planner"] is not None and e["gain_over_planner"] < -0.3:
            print(f"[embr-pipeline] WARNING: the starting policy is {-100 * e['gain_over_planner']:.0f} points below the planner. "
                  "PPO rarely repairs that; teach longer first.", flush=True)
        while self.state["cycles_done"] < self.r["cycles"]:
            c, t0 = self.state["cycles_done"], time.time()
            scored = [(gain(rows, best_rows), cand, rows) for cand in self.practise(c, self.state["best"])
                      for rows in [self.exam(cand)]]
            g, cand, rows = max(scored, key=lambda x: x[0]["value"] if x[0]["value"] is not None else -9)
            better = g["value"] is not None and g["value"] > 0
            self.state.setdefault("history", []).append({"cycle": c, "from": self.state["best"], "candidate": cand, "gain": g, "kept": better,
                                                         "wall_s": round(time.time() - t0)})
            if better:
                self.state["best"], best_rows = cand, rows
            self.state["cycles_done"] = c + 1
            self._save()
            self._board()
            print(f"[embr-pipeline] cycle {c}: {cand} {g['value']:+.3f} against the best so far: {'kept' if better else 'not kept'}", flush=True)
        return self.state["best"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recipe", default="quail_ridge", help="name in rl/recipes or a JSON path")
    ap.add_argument("--start", help="start from this policy instead of teaching a new one")
    ap.add_argument("--cycles", type=int, help="more (or fewer) cycles than the recipe says")
    ap.add_argument("--workers", type=int)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    r = load_recipe(a.recipe)
    if a.cycles is not None:
        r["cycles"] = a.cycles
    p = Pipeline(r, a.out or Path("runs/pipeline") / r["name"], a.start, a.workers)
    best = p.run()
    print(f"[embr-pipeline] best: {best}\n" + (p.out / "leaderboard.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
