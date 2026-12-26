"""Run a study on all cores, one JSON line per episode, safe to stop and start again at any time.

Results are only ever combined when everything that shaped them is the same: the manifest records the
study, the site, the terrain, its trees, the rover budget, the policy and hashes of our code and the rover's. A different setup
needs a new folder. Crashed episodes are kept as `sim_error`, never dropped silently.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import time
import traceback
from pathlib import Path
from typing import Any, Iterator

from embr_twin.forecast.study import Study

TWIN = Path(__file__).resolve().parents[1]
SITES = TWIN / "geo" / "sites"
# Parts of the code that cannot change an episode's result.
NOT_HASHED = ("tests", "viz", "api", "checks", "data", "logs")


def code_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(TWIN.rglob("*.py")):
        rel = p.relative_to(TWIN)
        if rel.parts[0] in NOT_HASHED or rel.as_posix() in ("forecast/analysis.py", "forecast/report.py", "forecast/__main__.py", "rover/endurance.py"):
            continue
        h.update(rel.as_posix().encode() + p.read_bytes())
    return h.hexdigest()


def _files_hash(files) -> str:
    h = hashlib.sha256()
    for p in sorted(files):
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


def policy_hash(spec: str) -> str | None:
    """Hash of a trained policy's files. None for the built-in controllers, which the code hash covers."""
    name = spec.removeprefix("hybrid:")
    if name in ("planner", "baseline"):
        return None
    if name.startswith("planner:"):
        return _files_hash([Path(name.split(":", 1)[1])])
    try:
        from embr_twin.rl.learned import resolve  # knows released policies by name
    except ImportError:
        resolve = Path
    path = Path(resolve(name))
    if path.is_dir():
        path = path / "model.zip"
    if not path.is_file():
        raise FileNotFoundError(f"no policy file {path}")
    return _files_hash([p for p in (path, path.parent / "config.json") if p.is_file()])


def _rover_code_hash() -> str:
    import embr_local_sim

    root = Path(embr_local_sim.__file__).parent
    return _files_hash(p for p in root.rglob("*") if p.is_file() and p.suffix != ".pyc")


def _git() -> str:
    r = subprocess.run(["git", "describe", "--always", "--dirty", "--abbrev=12"], cwd=TWIN, capture_output=True, text=True)
    return r.stdout.strip() or "UNKNOWN"


def manifest_for(study: Study, task: str, policy: str) -> dict[str, Any]:
    import mujoco

    from embr_twin.geo.dem import DATA_DIR, DEM
    from embr_twin.rover.budget import RoverBudget
    from embr_twin.scene.priors import ScenePrior

    prior = ScenePrior.load(study.spec["prior"]).spec
    objects = prior["trees"].get("inventory")
    return {"study": study.spec, "task": task, "policy": policy,
            "policy_sha256": policy_hash(policy), "site_sha256": _files_hash([SITES / f"{study.spec['site']}.json"]),
            "objects_sha256": _files_hash([DATA_DIR / f"{objects}.npz"]) if objects else None, "rover_code_sha256": _rover_code_hash(),
            "prior": prior, "rover_budget": RoverBudget.load(study.spec["rover_budget"]).spec,
            "terrain_sha256": DEM.load(name=prior["terrain"]).manifest["npz_sha256"], "code_sha256": code_hash(),
            "mujoco": mujoco.__version__}


def case_key(scenario: str, k: int, j: int) -> str:
    return f"{scenario}/{k}/{j}"


def _run_case(job: dict[str, Any]) -> dict[str, Any]:
    from embr_twin.forecast.tasks import TASKS

    t0 = time.time()
    study = Study(job["study"])
    sc, k, j = job["scenario"], job["draw"], job["episode"]
    row = {"scenario": sc, "draw": k, "episode": j, "seed": study.seed(k, j)}
    try:
        d = study.draw(sc, k)
        row["unknowns"] = d["unknowns"]
        row.update(TASKS[job["task"]]({"seed": row["seed"], "draw": d, "leg": study.leg(sc), "site": study.spec["site"],
                                       "policy": job["policy"]}))
    except Exception:  # an infrastructure failure must not hide in the odds, nor stop the campaign
        row.update(outcome="sim_error", error=traceback.format_exc(limit=4))
    row["wall_s"] = round(time.time() - t0, 1)
    return row


def read_rows(folder: Path) -> list[dict[str, Any]]:
    f, rows = Path(folder) / "episodes.jsonl", {}
    if f.exists():
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:  # a line cut off by a kill; that episode runs again
                continue
            rows[case_key(r["scenario"], r["draw"], r["episode"])] = r
    return [rows[k] for k in sorted(rows)]


def run(study: Study, out: Path, task: str = "drive", policy: str = "planner", scenarios: list[str] | None = None,
        draws: int = 60, episodes: int = 3, workers: int | None = None, stop_after_s: float | None = None) -> Iterator[dict]:
    """Run whatever is missing and yield rows as they finish. Raising `draws` or `episodes` later adds to the same folder."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    want, mf = manifest_for(study, task, policy), out / "manifest.json"
    if mf.exists():
        have = json.loads(mf.read_text())
        changed = [k for k, v in want.items() if have.get(k) != json.loads(json.dumps(v))]
        if changed:
            raise ValueError(f"{out} was made with a different {', '.join(changed)}; use a new folder")
    else:
        mf.write_text(json.dumps({**want, "git": _git(), "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}, indent=1) + "\n")
    done = {case_key(r["scenario"], r["draw"], r["episode"]) for r in read_rows(out) if r["outcome"] != "sim_error"}
    # Draw by draw, so a campaign stopped early still has every scenario on the same rovers.
    jobs = [{"study": study.spec, "task": task, "policy": policy, "scenario": sc, "draw": k, "episode": j}
            for k in range(draws) for j in range(episodes) for sc in (scenarios or study.scenarios)
            if case_key(sc, k, j) not in done]
    if not jobs:
        return
    f = out / "episodes.jsonl"
    if f.exists() and not f.read_bytes().endswith(b"\n"):
        with open(f, "a") as fh:
            fh.write("\n")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    end = time.time() + stop_after_s if stop_after_s else None
    with mp.get_context("spawn").Pool(min(workers or max(1, (mp.cpu_count() or 2) - 1), len(jobs)), maxtasksperchild=100) as pool, open(f, "a") as fh:
        for row in pool.imap_unordered(_run_case, jobs, chunksize=1):
            fh.write(json.dumps(row, default=float) + "\n")
            fh.flush()
            yield row
            if end and time.time() > end:
                pool.terminate()
                return
