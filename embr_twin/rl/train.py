"""Train a driving policy for the EMBR rover on real Quail Ridge terrain, or continue training one.

    python -m embr_twin.rl.train --smoke                                        # does it run (1 min)
    python -m embr_twin.rl.imitate --out runs/rl/imitation                       # learn from the planner first
    python -m embr_twin.rl.train --resume runs/rl/imitation --timesteps 1000000 --out runs/rl/ppo_a
    python -m embr_twin.rl.train --resume runs/rl/ppo_a --timesteps 1000000 --out runs/rl/ppo_b   # keep going
    python -m embr_twin.rl.train --resume policy:quail_ridge_ppo_v1 --study my_area_v1 --timesteps 500000

Rovers, worlds and places come from a study (forecast/studies/*.json). `--rover` or `--prior` select one
fixed setup instead. A run that was stopped continues from its last checkpoint when started again
with the same command. `embr_twin.rl.pipeline` runs all of this, several seeds at once.

`--resume` takes a run folder, a model.zip, a checkpoint or a released `policy:<name>`. The network,
optimizer and step count carry on; the old policy is never changed. config.json lists every
ancestor by hash. Settings that define the network's input (`--obs`) come from the resumed policy.

Outputs in --out (git-ignored): model.zip, config.json, checkpoints/, monitor CSVs, eval.json. The
evaluation runs the new policy, the policy it came from, and both classical controllers on the same
development worlds. Nothing here is VERIFIED: gates only count when the harness re-runs them.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import time
from dataclasses import asdict, replace
from pathlib import Path

from embr_twin import defaults
from embr_twin.rl import levels
from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
from embr_twin.rl.practice import PRACTICE_SEED_BASE, PracticeWorlds
from embr_twin.rl.worlds import make

DEV_SEED_BASE = 3_000_000  # development worlds: fine for choosing, not for the final claim


def _git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def _rover_summary(cfg: EnvConfig) -> dict:
    env = QuailRidgeNavEnv.__new__(QuailRidgeNavEnv)
    env.cfg = cfg
    return env.rover_config().summary()


def run_record(algo: str, cfg: EnvConfig, seed: int) -> dict:
    """What has to be known to repeat a run."""
    return {"algo": algo, "seed": seed, "env": asdict(cfg), "rover": _rover_summary(cfg), "git_sha": _git_sha(),
            "python": platform.python_version(), "machine": platform.machine(), "system": platform.system()}


def build_vec_env(n_envs: int, study: str | None, cfg: EnvConfig, seed: int, out: Path, repeat_failed: float = 0.5,
                  level: str | None = None):
    from stable_baselines3.common.env_util import make_vec_env
    from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv

    vec_cls = SubprocVecEnv if n_envs > 1 else DummyVecEnv
    return make_vec_env(lambda: PracticeWorlds(make(study, PRACTICE_SEED_BASE, replace(cfg), level), repeat_failed), n_envs=n_envs, seed=seed,
                        monitor_dir=str(out / "monitor"), vec_env_cls=vec_cls)


def resume(spec: str, env, learning_rate: float | None, seed: int, rollout: int = 1024):
    """Load a saved policy with its optimizer and step count, ready to train on `env`."""
    from embr_twin.rl.learned import load_model, resolve

    custom = {} if learning_rate is None else {"learning_rate": learning_rate, "lr_schedule": lambda _: learning_rate}
    n_steps = {"n_steps": rollout} if env.num_envs > 1 or rollout != 1024 else {}
    model, cfg = load_model(spec, env=env, custom_objects={**custom, **n_steps})
    model.set_random_seed(seed)
    buffer = resolve(spec).parent / "replay_buffer.pkl"
    if cfg.get("algo") == "sac" and buffer.exists():
        model.load_replay_buffer(buffer)
    return model, cfg


def latest_checkpoint(out: Path) -> Path | None:
    f = sorted((out / "checkpoints").glob("*_steps.zip"), key=lambda p: int(p.stem.split("_")[-2]))
    return f[-1] if f else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--algo", choices=["ppo", "sac"], default="ppo", help="ignored with --resume")
    ap.add_argument("--resume", help="continue from this policy (folder, model.zip or policy:<name>)")
    ap.add_argument("--timesteps", type=int, default=1_000_000, help="steps to add in this run")
    ap.add_argument("--learning-rate", type=float)
    ap.add_argument("--n-envs", type=int, default=8)
    ap.add_argument("--rollout", type=int, default=1024, help="with --resume: steps per env between two PPO updates")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--repeat-failed", type=float, default=0.5, help="share of practice on worlds that failed before")
    ap.add_argument("--teacher-data", type=Path, help="teaching recordings (data/ of an imitation run) to keep practising on")
    ap.add_argument("--teacher-steps", type=int, default=40, help="imitation batches after every PPO update, with --teacher-data")
    ap.add_argument("--roughness", type=float, default=0.0, help="max extra SYNTHETIC roughness (m)")
    ap.add_argument("--study", default="rover_readiness_v1", help="rovers, worlds and places to practise on")
    ap.add_argument("--level", choices=levels.LEVELS, help="practise on one difficulty level (rl/levels.py) instead of a study")
    ap.add_argument("--rover",
                    help="preset in embr_twin/rover/presets (e.g. maxon_ec_i52_gpx52_21) or a JSON path")
    ap.add_argument("--gear-ratio", type=float, help="override the preset drivetrain gear ratio")
    ap.add_argument("--motor-torque", type=float, help="override continuous motor torque (N*m)")
    ap.add_argument("--motor-speed", type=float, help="override motor speed at that torque (rad/s)")
    ap.add_argument("--chassis-mass", type=float, help="override chassis mass (kg)")
    ap.add_argument("--prior",
                    help="scene prior (embr_twin/scene/priors) or 'none' for the exact DEM with no objects")
    ap.add_argument("--obs", choices=["v1", "v2", "correct"], default="v2", help="observation version (rl/observation.py)")
    ap.add_argument("--eval-episodes", type=int, default=100, help="0: no evaluation here (the pipeline runs exams)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--smoke", action="store_true", help="tiny run for CI: proves the pipeline, not the policy")
    a = ap.parse_args(argv)

    from stable_baselines3.common.callbacks import CheckpointCallback

    from embr_twin.rl import networks
    from embr_twin.rl.learned import config_of, parent_record, resolve

    parent = config_of(resolve(a.resume)) if a.resume else {}
    if parent:
        a.algo, a.obs = parent["algo"], parent["env"].get("obs", "v1")
    dt = {k: v for k, v in {"gear_ratio": a.gear_ratio, "motor_torque_nm": a.motor_torque,
                             "motor_speed_rad_s": a.motor_speed}.items() if v is not None}
    single = a.rover or a.prior or dt or a.chassis_mass or a.level
    study = None if single else a.study
    cfg = EnvConfig(roughness_max_m=a.roughness, rover=a.rover or defaults.ROVER, rover_overrides=dt or None,
                    chassis_mass_kg=a.chassis_mass, scene_prior=None if a.prior == "none" else a.prior or defaults.PRIOR,
                    obs=a.obs, fast_ticks=True)
    if study:
        make(study, PRACTICE_SEED_BASE, cfg)  # fills in the rover and world the study names
    if a.smoke:
        a.timesteps, a.n_envs, a.eval_episodes = 512, 1, 2
        cfg.max_episode_s, cfg.goal_min, cfg.goal_max = 10.0, 3.0, 6.0
    out = a.out or Path("runs/rl") / f"{a.algo}_seed{a.seed}{'_smoke' if a.smoke else ''}"
    if a.teacher_data and a.algo != "ppo":
        ap.error("--teacher-data works with PPO only")
    if a.resume and resolve(a.resume).parent.resolve() == out.resolve():
        ap.error("--out must differ from the resumed run, so the old policy stays as it is")
    out.mkdir(parents=True, exist_ok=True)
    env = build_vec_env(a.n_envs, study, cfg, a.seed, out, a.repeat_failed, a.level)
    last = latest_checkpoint(out)
    if last:  # this run was stopped: carry on with it
        model, _ = resume(str(last), env, a.learning_rate, a.seed + 1, a.rollout)
    elif a.resume:
        model, _ = resume(a.resume, env, a.learning_rate, a.seed, a.rollout)
    else:
        model = networks.build(a.algo, env, a.seed, a.smoke,
                               **({} if a.learning_rate is None else {"learning_rate": a.learning_rate}))
        parent = {}
    start = parent.get("num_timesteps", 0) if a.resume else 0  # the optimizer's own step counter
    before = parent.get("total_steps", 0)
    parents = parent.get("parents", []) + ([parent_record(a.resume)] if a.resume else [])

    def write_config(done: int, finished: bool = False) -> None:
        (out / "config.json").write_text(json.dumps(
            {**run_record(a.algo, cfg, a.seed), "stage": "practice", "study": study, "level": a.level, "smoke": a.smoke, "n_envs": a.n_envs, "rollout": a.rollout,
             "repeat_failed": a.repeat_failed,
             "teacher_data": str(a.teacher_data) if a.teacher_data else None, "teacher_steps": a.teacher_steps if a.teacher_data else 0, "timesteps": done, "total_steps": before + done,
             "num_timesteps": start + done, "finished": finished, "learning_rate": float(model.lr_schedule(1.0)),
             "parents": parents}, indent=2) + "\n")

    done = model.num_timesteps - start
    write_config(done)
    t0 = time.time()
    ckpt = CheckpointCallback(save_freq=max(1, 10_000 // a.n_envs), save_path=str(out / "checkpoints"),
                              name_prefix=a.algo)
    callbacks = [ckpt]
    if a.teacher_data and a.teacher_steps:
        from embr_twin.rl.anchor import KeepTaught

        callbacks.append(KeepTaught(a.teacher_data, a.teacher_steps, float(model.lr_schedule(1.0)), a.seed))
    if done < a.timesteps:
        model.learn(total_timesteps=a.timesteps - done, callback=callbacks, progress_bar=False,
                    reset_num_timesteps=not (a.resume or last))
    model.save(out / "model.zip")
    if a.algo == "sac":
        model.save_replay_buffer(out / "replay_buffer.pkl")
    env.close()
    write_config(model.num_timesteps - start, finished=True)
    train_s = time.time() - t0
    if not a.eval_episodes:
        print(f"[embr-train] {out} ({train_s / 60:.1f} min)")
        return 0
    res = {"train_wall_s": train_s, **score(out, a.resume, cfg, a.eval_episodes)}
    (out / "eval.json").write_text(json.dumps(res, indent=2) + "\n")
    print(f"[embr-train] {out} ({train_s / 60:.1f} min): "
          + ", ".join(f"{k} {v['success']}/{v['episodes']}" for k, v in res.items() if isinstance(v, dict) and "success" in v))
    return 0


def score(out: Path, parent: str | None, cfg: EnvConfig, episodes: int) -> dict:
    """New policy, its parent and the classical controllers on the same development worlds."""
    from embr_twin.montecarlo import paired, run, summarise

    who = {"policy": str(out), **({"parent": parent} if parent else {}), "baseline": "baseline", "planner": "planner"}
    # Drivers build their own input; in a "correct" env their requests would be read as corrections.
    rows = {k: run(spec, episodes, cfg.scene_prior, cfg.rover, os.cpu_count() or 1, DEV_SEED_BASE,
                   env_options={**asdict(cfg), "roughness_max_m": 0.0, "obs": "v1"}) for k, spec in who.items()}
    res = {k: {x: s[x] for x in ("episodes", "success", "success_rate", "success_ci95_wilson", "outcomes")}
           for k, s in ((k, summarise(r)) for k, r in rows.items())}
    return {"seed_base": DEV_SEED_BASE, **res,
            "paired": {f"policy_vs_{k}": paired(rows["policy"], rows[k]) for k in rows if k != "policy"}}


if __name__ == "__main__":
    raise SystemExit(main())
