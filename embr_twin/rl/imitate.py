"""Teach a policy to drive like the classical planner (DAgger), as a starting point for PPO.

    python -m embr_twin.rl.imitate --rounds 4 --episodes 160 --out runs/rl/imitation

Round 0 records the planner driving. In every later round the current policy drives part of the
time and the planner says what it would have done, so the policy also learns to get out of the
situations its own mistakes lead to. All rounds are kept and the network is refitted on all of
them. The value network is fitted on the returns of the last recordings, so that PPO does not
start with a random critic and destroy the policy.

The teacher uses sensors only, like the student. Outputs: model.zip, config.json, data/*.npz.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv
from embr_twin.rl.worlds import make

TRAIN_SEED_BASE = 100_000_000  # recordings; far away from every practice, exam and forecast range


def _record(args) -> dict:
    """Drive some worlds. `mix` is the share of 3 s blocks in which the teacher has the wheel."""
    student, mix, study, cfg, numbers, gamma = args
    import torch

    torch.set_num_threads(1)
    from embr_twin.rl.evaluate import load_policy

    worlds, teacher = make(study, TRAIN_SEED_BASE, EnvConfig(**cfg)), load_policy("planner")
    correct = cfg["obs"] == "correct"  # the planner drives inside the env; the lesson is "change nothing"
    env = worlds.env
    model = None
    if student:
        from embr_twin.rl.learned import load_model
        model = load_model(student)[0]
    rows = {k: [] for k in ("obs", "act", "ret", "won")}
    for number in numbers:
        rng = np.random.default_rng(number)
        obs, _ = worlds.start(worlds.pick(rng))
        if not env.start.valid:
            continue
        teacher.reset()
        O, A, R, done, k, teach = [], [], [], False, 0, True
        while not done:
            want = np.zeros(2, np.float32) if correct else np.clip(np.asarray(teacher.act(env.view()), np.float32), -1, 1)
            if k % 15 == 0:
                teach = model is None or rng.uniform() < mix
            do = want if teach else np.clip(model.predict(obs, deterministic=True)[0], -1, 1)
            O.append(obs)
            A.append(want)
            obs, r, term, trunc, info = env.step(do)
            R.append(r)
            done, k = term or trunc, k + 1
        ret, acc = np.zeros(len(R), np.float32), 0.0
        for i in reversed(range(len(R))):
            ret[i] = acc = R[i] + gamma * acc
        rows["obs"].append(np.array(O))
        rows["act"].append(np.array(A))
        rows["ret"].append(ret)
        rows["won"].append(np.full(len(R), info["outcome"] == "success"))
    return {k: np.concatenate(v) for k, v in rows.items() if v} | {"episodes": len(rows["won"]),
                                                                   "wins": sum(bool(w[0]) for w in rows["won"])}


def record(student: str | None, mix: float, study: str | None, cfg: EnvConfig, numbers: list[int], workers: int,
           gamma: float) -> dict:
    jobs = [(student, mix, study, asdict(cfg), numbers[i:i + 5], gamma) for i in range(0, len(numbers), 5)]
    if workers == 1:
        parts = [_record(j) for j in jobs]
    else:
        with mp.get_context("spawn").Pool(workers) as pool:
            parts = []
            for p in pool.imap_unordered(_record, jobs):
                parts.append(p)
                print(f"[embr-imitate] {len(parts)}/{len(jobs)} batches", flush=True)
    parts = [p for p in parts if p["episodes"]]
    out = {k: np.concatenate([p[k] for p in parts]) for k in ("obs", "act", "ret", "won")}
    return out | {k: sum(p[k] for p in parts) for k in ("episodes", "wins")}


def fit(model, data: list[dict], epochs: int, seed: int = 0) -> dict:
    """Fit the action mean to the teacher and the value network to the returns."""
    import torch as th

    from embr_twin.rl.anchor import imitation_loss

    obs = np.concatenate([d["obs"] for d in data])
    act = np.concatenate([d["act"] for d in data])
    new = data[-1]
    rng = np.random.default_rng(seed)
    test = rng.uniform(size=len(obs)) < 0.05
    pol = model.policy
    pol.train()
    opt = th.optim.AdamW(pol.parameters(), lr=1e-3, weight_decay=1e-5)
    x, y = th.as_tensor(obs[~test]), th.as_tensor(act[~test])
    vx, vy = th.as_tensor(new["obs"]), th.as_tensor(new["ret"])
    n, batch = len(x), 1024
    steps = max(1, epochs * n // batch)
    sched = th.optim.lr_scheduler.OneCycleLR(opt, 1e-3, total_steps=steps)
    for _ in range(steps):
        i, j = th.randint(n, (batch,)), th.randint(len(vx), (batch,))
        loss = imitation_loss(pol, x[i], y[i], x[th.randint(n, (batch,))]) \
            + 0.01 * th.nn.functional.mse_loss(pol.predict_values(vx[j]).squeeze(-1), vy[j])
        opt.zero_grad()
        loss.backward()
        th.nn.utils.clip_grad_norm_(pol.parameters(), 1.0)
        opt.step()
        sched.step()
    pol.eval()
    with th.no_grad():
        err = (pol.get_distribution(th.as_tensor(obs[test])).distribution.mean - th.as_tensor(act[test])).abs().mean(0)
        v = pol.predict_values(vx).squeeze(-1).numpy()
    return {"action_error": [float(e) for e in err],
            "value_explained": float(1 - np.var(new["ret"] - v) / max(np.var(new["ret"]), 1e-9))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--episodes", type=int, default=160, help="worlds per round")
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--workers", type=int, default=max(1, mp.cpu_count() or 1))
    ap.add_argument("--study", default="rover_readiness_v1", help="rovers, worlds and places to learn on (forecast/studies)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-episode-s", type=float, default=150.0)
    ap.add_argument("--log-std", type=float, help="exploration left in the policy for PPO; default -1.2, with --correct -1.6")
    ap.add_argument("--correct", action="store_true", help="make a starting policy that corrects the planner and "
                    "changes nothing yet: one round, input scaling and value network only")
    ap.add_argument("--out", type=Path, default=Path("runs/rl/imitation"))
    a = ap.parse_args(argv)

    from stable_baselines3.common.vec_env import DummyVecEnv

    from embr_twin.rl import networks
    from embr_twin.rl.train import run_record

    if a.correct:
        a.rounds = 1
    if a.log_std is None:  # steering all the time makes the rover slide downhill, so disturb the planner less
        a.log_std = -1.6 if a.correct else -1.2
    cfg = EnvConfig(obs="correct" if a.correct else "v2", fast_ticks=True, max_episode_s=a.max_episode_s)
    make(a.study, TRAIN_SEED_BASE, cfg)  # fills in the rover and world the study names
    model = networks.build("ppo", DummyVecEnv([lambda: QuailRidgeNavEnv(cfg)]), seed=a.seed)
    if a.correct:  # fit() then finds nothing to change in the action network
        model.policy.action_net.weight.data.zero_()
        model.policy.action_net.bias.data.zero_()
    (a.out / "data").mkdir(parents=True, exist_ok=True)
    data, log, steps = [], [], 0
    for k in range(a.rounds):
        t, base = time.time(), a.seed * 1_000_000 + k * 10_000
        saved = a.out / "data" / f"round{k}.npz"
        if saved.exists():  # a stopped run continues where it was
            d = {n: v if v.ndim else v.item() for n, v in np.load(saved).items()}
        else:
            student = None if k == 0 else str(a.out / "model.zip")
            d = record(student, 0.5 ** k, a.study, cfg, list(range(base, base + a.episodes)), a.workers, networks.GAMMA)
            np.savez_compressed(saved, **d)
        data.append(d)
        steps += len(d["obs"])
        if k == 0:
            networks.set_scaling(model, d["obs"])
        res = fit(model, data, a.epochs, a.seed + k)
        model.policy.log_std.data.fill_(a.log_std)
        model.save(a.out / "model.zip")
        log.append({"round": k, "teacher_share": 0.5 ** k, "episodes": d["episodes"], "reached_goal": d["wins"],
                    "steps": len(d["obs"]), "wall_s": time.time() - t, **res})
        print("[embr-imitate]", json.dumps(log[-1]), flush=True)
        (a.out / "config.json").write_text(json.dumps(
            {**run_record("ppo", cfg, a.seed), "stage": "imitation", "teacher": "none, corrects the planner" if a.correct else "planner", "study": a.study, "total_steps": steps,
             "parents": [], "rounds": log}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
