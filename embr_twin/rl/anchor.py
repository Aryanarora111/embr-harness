"""Keep practice close to what was taught.

PPO sees only a few drives between two updates. Without a reminder each update moves the policy a little
away from the planner's behaviour, in directions the few drives cannot justify, and after 100,000 steps the
policy was worse than before practice (2026-12-25). `KeepTaught` therefore repeats some imitation steps on the
teaching recordings after every PPO update. PPO still changes whatever its rewards clearly support.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import torch as th
from stable_baselines3.common.callbacks import BaseCallback

from embr_twin.rl.memory import REQUEST_INPUTS, SIZE as MEMORY_SIZE

BATCH = 1024


def imitation_loss(policy, obs: th.Tensor, wanted: th.Tensor, others: th.Tensor) -> th.Tensor:
    """Distance between the policy's mean action and the teacher's, with the policy's own requests hidden.

    The teacher mostly repeats its last request, so a network that sees that request learns to copy it
    instead of looking at the ground: 0.03 action error on recordings, 0 of 22 goals when driving
    (2026-12-25). While imitating, these inputs therefore come from another random step (`others`). PPO gets
    the real ones and can learn to use them.
    """
    hide = [obs.shape[1] - MEMORY_SIZE + k for k in REQUEST_INPUTS]
    seen = obs.clone()
    seen[:, hide] = others[:, hide]
    return th.nn.functional.smooth_l1_loss(policy.get_distribution(seen).distribution.mean, wanted, beta=0.2)


class KeepTaught(BaseCallback):
    """`steps` imitation batches after every PPO update, on the recordings in `data` (round*.npz of rl/imitate.py)."""

    def __init__(self, data: Path, steps: int, learning_rate: float, seed: int = 0) -> None:
        super().__init__()
        files = sorted(Path(data).glob("round*.npz"))
        if not files:
            raise FileNotFoundError(f"no teaching recordings in {data}")
        rounds = [np.load(f) for f in files]
        self.obs = th.as_tensor(np.concatenate([r["obs"] for r in rounds]))
        self.act = th.as_tensor(np.concatenate([r["act"] for r in rounds]))
        self.steps, self.learning_rate = steps, learning_rate
        self.random = th.Generator().manual_seed(seed)

    def _init_callback(self) -> None:
        if self.obs.shape[1] != self.model.observation_space.shape[0]:
            raise ValueError("the recordings were made with another observation version")
        self.optimizer = th.optim.Adam(self.model.policy.parameters(), lr=self.learning_rate)
        self.updated = False

    def _on_step(self) -> bool:
        return True

    def _on_rollout_start(self) -> None:
        if self.updated:  # not before the first PPO update
            self._remind()
        self.updated = True

    def _on_training_end(self) -> None:
        self._remind()

    def _remind(self) -> None:
        policy, n = self.model.policy, len(self.obs)
        policy.set_training_mode(True)
        for _ in range(self.steps):
            i, j = (th.randint(n, (BATCH,), generator=self.random) for _ in range(2))
            loss = imitation_loss(policy, self.obs[i], self.act[i], self.obs[j])
            self.optimizer.zero_grad()
            loss.backward()
            th.nn.utils.clip_grad_norm_(policy.parameters(), 0.5)
            self.optimizer.step()
        policy.set_training_mode(False)
        self.logger.record("train/imitation_loss", float(loss.detach()))
