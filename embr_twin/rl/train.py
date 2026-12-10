"""Train a navigation policy for the EMBR rover on real Quail Ridge terrain.

    # quick check that everything runs (about a minute)
    python -m embr_twin.rl.train --smoke
    # real run on the Mac mini M2 (8 cores): PPO, 8 parallel envs, ~1-2 h per million steps
    caffeinate -i python -m embr_twin.rl.train --algo ppo --timesteps 1000000 --n-envs 8 --seed 0

Outputs go to runs/rl/<algo>_seed<seed>/ (git-ignored): model.zip, config.json,
checkpoints/, monitor CSVs, eval.json (policy vs. the classical baseline on the same
held-out seeds). A result only counts toward a gate when the harness re-runs it
(`harness.py verify`); this script never marks anything VERIFIED.
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv


def _git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def _rover_summary(cfg: EnvConfig) -> dict:
    env = QuailRidgeNavEnv.__new__(QuailRidgeNavEnv)
    env.cfg = cfg
    return env.rover_config().summary()


def build_vec_env(n_envs: int, cfg: EnvConfig, seed: int, out: Path):
    from stable_baselines3.common.env_util import make_vec_env
    from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv

    vec_cls = SubprocVecEnv if n_envs > 1 else DummyVecEnv
    return make_vec_env(lambda: QuailRidgeNavEnv(cfg), n_envs=n_envs, seed=seed,
                        monitor_dir=str(out / "monitor"), vec_env_cls=vec_cls)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--algo", choices=["ppo", "sac"], default="ppo")
    ap.add_argument("--timesteps", type=int, default=1_000_000)
    ap.add_argument("--n-envs", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--roughness", type=float, default=0.03, help="max SYNTHETIC roughness (m) for training")
    ap.add_argument("--rover", default="upstream_default",
                    help="preset in embr_twin/rover/presets (e.g. maxon_ec_i52_gpx52_21) or a JSON path")
    ap.add_argument("--gear-ratio", type=float, help="override the preset drivetrain gear ratio")
    ap.add_argument("--motor-torque", type=float, help="override continuous motor torque (N*m)")
    ap.add_argument("--motor-speed", type=float, help="override motor speed at that torque (rad/s)")
    ap.add_argument("--chassis-mass", type=float, help="override chassis mass (kg)")
    ap.add_argument("--prior", default="quail_ridge_v0",
                    help="scene prior (embr_twin/scene/priors) or 'none' for the exact DEM with no objects")
    ap.add_argument("--eval-episodes", type=int, default=50)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--smoke", action="store_true", help="tiny run for CI: proves the pipeline, not the policy")
    a = ap.parse_args(argv)

    from stable_baselines3 import PPO, SAC
    from stable_baselines3.common.callbacks import CheckpointCallback

    from embr_twin.rl.baseline import HeadingController
    from embr_twin.rl.evaluate import evaluate

    dt = {k: v for k, v in {"gear_ratio": a.gear_ratio, "motor_torque_nm": a.motor_torque,
                             "motor_speed_rad_s": a.motor_speed}.items() if v is not None}
    cfg = EnvConfig(roughness_max_m=a.roughness, rover=a.rover, rover_overrides=dt or None,
                    chassis_mass_kg=a.chassis_mass, scene_prior=None if a.prior == "none" else a.prior)
    if a.smoke:
        a.timesteps, a.n_envs, a.eval_episodes = 512, 1, 2
        cfg.max_episode_s, cfg.goal_min, cfg.goal_max = 10.0, 3.0, 6.0
    out = a.out or Path("runs/rl") / f"{a.algo}_seed{a.seed}{'_smoke' if a.smoke else ''}"
    out.mkdir(parents=True, exist_ok=True)
    env = build_vec_env(a.n_envs, cfg, a.seed, out)

    if a.algo == "ppo":
        n_steps = 64 if a.smoke else 1024
        model = PPO("MlpPolicy", env, n_steps=n_steps, batch_size=min(256, n_steps * a.n_envs),
                    gamma=0.995, gae_lambda=0.95, ent_coef=0.0, learning_rate=3e-4,
                    policy_kwargs={"net_arch": [256, 256]}, seed=a.seed, device="cpu", verbose=1)
    else:
        model = SAC("MlpPolicy", env, buffer_size=300_000, batch_size=256, gamma=0.995,
                    learning_starts=100 if a.smoke else 5_000, policy_kwargs={"net_arch": [256, 256]},
                    seed=a.seed, device="cpu", verbose=1)

    config = {
        "algo": a.algo, "timesteps": a.timesteps, "n_envs": a.n_envs, "seed": a.seed, "smoke": a.smoke,
        "env": asdict(cfg), "rover": _rover_summary(cfg), "git_sha": _git_sha(), "python": platform.python_version(),
        "machine": platform.machine(), "system": platform.system(),
        "terrain": "belief: Copernicus GLO-30 DSM (~30 m); truth: belief + sampled error field, roughness, "
                   "trees/rocks/logs from the scene prior (see env.scene_prior)",
    }
    (out / "config.json").write_text(json.dumps(config, indent=2) + "\n")

    t0 = time.time()
    ckpt = CheckpointCallback(save_freq=max(1, 100_000 // a.n_envs), save_path=str(out / "checkpoints"),
                              name_prefix=a.algo)
    model.learn(total_timesteps=a.timesteps, callback=ckpt, progress_bar=False)
    model.save(out / "model.zip")
    env.close()
    train_s = time.time() - t0

    eval_cfg = EnvConfig(**{**asdict(cfg), "roughness_max_m": 0.0})  # report on real terrain only
    res = {
        "train_wall_s": train_s,
        "policy": evaluate(model, a.eval_episodes, eval_cfg),
        "baseline": evaluate(HeadingController(), a.eval_episodes, eval_cfg),
    }
    (out / "eval.json").write_text(json.dumps(res, indent=2) + "\n")
    p, b = res["policy"], res["baseline"]
    print(f"[embr-train] {out}: policy {p['success']}/{p['episodes']} vs baseline {b['success']}/{b['episodes']} "
          f"(train {train_s / 60:.1f} min)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
