---
name: embr-rl-diagnose
description: Train or debug PPO/SAC policies on the EMBR twin with a fixed experiment protocol. Use for G_ppo_flat, G_sac, G_rl_curriculum, G_hybrid.
when_to_use: Any RL training run, reward change, or learning failure.
allowed-tools: Read, Bash, Write, Edit
---
Load `embr_harness/knowledge/10_RL.md`.
1. Before training: env passes `gymnasium.utils.env_checker.check_env`; observation is MissionView only (oracle probe test passes); random-policy and scripted baselines recorded.
2. Smoke run ≤ 10 minutes via `harness job run --timeout 900`. Only then a longer run, one at a time.
3. Record each run: `harness exp add` with config hash, seed, commit, reward version, result path. Check `harness exp check` before re-running a config.
4. Diagnose in order: env bugs (reward sign, termination vs truncation, reset seeding) → observation scaling (VecNormalize stats saved with the model) → reward shaping → hyperparameters. Change one variable per experiment.
5. Evaluate on a separate eval env and held-out seeds; report success with Wilson intervals over ≥ 3 training seeds.
