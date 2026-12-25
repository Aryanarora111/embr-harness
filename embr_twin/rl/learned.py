"""Run and store learned driving policies.

`LearnedDriver` turns a saved network into a normal controller: it reads a MissionView and returns a
request, like the classical planner, so it can drive in the env, the API or a mission unchanged.

Every saved policy is a folder: model.zip (network and optimizer, enough to continue training) and
config.json (algorithm, observation version, worlds, rover, seeds, code version and `parents`, the
hash and step count of each policy it was trained from). Released policies are copied to
embr_twin/policies/<name>/, and `policy:<name>` loads them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np

from embr_twin.rl.observation import ObservationBuilder

RELEASED = Path(__file__).resolve().parents[1] / "policies"


class LearnedDriver:
    name = "learned"

    def __init__(self, model, obs_version: str) -> None:
        self.model, self.observer = model, ObservationBuilder(obs_version)
        if self.observer.size != model.observation_space.shape[0]:
            raise ValueError(f"the network expects {model.observation_space.shape[0]} values, observation "
                             f"{obs_version!r} has {self.observer.size}")
        self.reset()

    def reset(self) -> None:
        self.observer.reset()
        self.request, self.status = (0.0, 0.0), "driving"

    def act(self, view) -> tuple[float, float]:
        obs = self.observer.build(view, self.request)
        a = np.clip(self.model.predict(obs, deterministic=True)[0], -1.0, 1.0)
        self.request = (float(a[0]), float(a[1]))
        return self.request


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def resolve(spec: str | Path) -> Path:
    """Path of the model file for 'policy:<name>', a policy folder or a model.zip."""
    spec = str(spec)
    path = RELEASED / spec.split(":", 1)[1] if spec.startswith("policy:") else Path(spec)
    path = path / "model.zip" if path.is_dir() else path
    if not path.exists():
        raise FileNotFoundError(f"no saved policy at {path}")
    return path


def config_of(model_path: Path) -> dict:
    f = Path(model_path).parent / "config.json"
    if not f.exists():
        f = Path(model_path).parent.parent / "config.json"  # checkpoints/ inside a run folder
    return json.loads(f.read_text()) if f.exists() else {}


def load_model(spec: str | Path, **kwargs):
    """(SB3 model, its config). kwargs go to SB3 `load` (env, custom_objects, ...)."""
    from stable_baselines3 import PPO, SAC

    path = resolve(spec)
    cfg = config_of(path)
    return (SAC if cfg.get("algo") == "sac" else PPO).load(path, device="cpu", **kwargs), cfg


def load_driver(spec: str | Path) -> LearnedDriver:
    model, cfg = load_model(spec)
    return LearnedDriver(model, cfg.get("env", {}).get("obs", "v1"))


def parent_record(spec: str | Path) -> dict:
    path = resolve(spec)
    cfg = config_of(path)
    return {"path": str(spec), "sha256": sha256(path), "algo": cfg.get("algo"),
            "total_steps": cfg.get("total_steps"), "git_sha": cfg.get("git_sha")}


def release(run: Path, name: str, note: str, results: list[Path]) -> Path:
    """Copy a trained policy into the repo with the evaluation summaries that describe it."""
    src, out = resolve(run), RELEASED / name
    if out.exists():
        raise FileExistsError(f"{out} exists; released policies are never overwritten, use a new name")
    out.mkdir(parents=True)
    shutil.copy2(src, out / "model.zip")
    cfg = {**config_of(src), "name": name, "note": note, "model_sha256": sha256(src),
           "status": "SIMULATION ONLY, not VERIFIED by the harness"}
    (out / "config.json").write_text(json.dumps(cfg, indent=2) + "\n")
    for r in results:
        shutil.copy2(r, out / f"{r.parent.name}_{r.name}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Release a trained policy into embr_twin/policies")
    ap.add_argument("run", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--note", default="")
    ap.add_argument("--results", type=Path, nargs="*", default=[], help="summary JSON files to store beside it")
    a = ap.parse_args(argv)
    print(release(a.run, a.name, a.note, a.results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
