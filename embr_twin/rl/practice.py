"""Which worlds a policy practises on: mostly new ones, plus repeats of those it failed.

Most sampled worlds are easy after imitation, so plain sampling spends its steps on what already
works. Repeating failed worlds shifts practice towards the slopes, rocks and blocked trails that
still stop the rover, without anybody having to define what "hard" is.
"""
from __future__ import annotations

import collections

import gymnasium as gym
import numpy as np

PRACTICE_SEED_BASE = 200_000_000  # away from recordings, development and evaluation worlds


class PracticeWorlds(gym.Wrapper):
    def __init__(self, env, repeat_failed: float = 0.5, keep: int = 64) -> None:
        super().__init__(env)
        self.repeat_failed, self.failed = repeat_failed, collections.deque(maxlen=keep)
        self.rng, self.world = np.random.default_rng(), 0

    def reset(self, *, seed=None, options=None):
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        while True:
            if self.failed and self.rng.uniform() < self.repeat_failed:
                k = int(self.rng.integers(len(self.failed)))
                self.world = self.failed[k]
                del self.failed[k]  # it comes back if it fails again
            else:
                self.world = PRACTICE_SEED_BASE + int(self.rng.integers(100_000_000))
            obs, info = self.env.reset(seed=self.world, options=options)
            if self.env.unwrapped.start.valid:  # a refused start teaches nothing
                return obs, info

    def step(self, action):
        obs, r, term, trunc, info = self.env.step(action)
        if (term or trunc) and info["outcome"] != "success":
            self.failed.append(self.world)
        if term or trunc:
            info["is_success"] = info["outcome"] == "success"
        return obs, r, term, trunc, info
