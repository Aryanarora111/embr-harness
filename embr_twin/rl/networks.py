"""Network and algorithm settings for the learned driving policies, in one place."""
from __future__ import annotations

import torch as th
from stable_baselines3 import PPO, SAC
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor

GAMMA = 0.998  # at 5 requests per second the value looks about 100 s ahead; drives take 30-150 s


class NormalizedObs(BaseFeaturesExtractor):
    """Fixed input scaling, saved inside the model so that a policy is one file."""

    def __init__(self, observation_space) -> None:
        n = observation_space.shape[0]
        super().__init__(observation_space, n)
        self.register_buffer("mean", th.zeros(n))
        self.register_buffer("std", th.ones(n))

    def forward(self, obs: th.Tensor) -> th.Tensor:
        return th.clamp((obs - self.mean) / self.std, -5.0, 5.0)


def set_scaling(model, obs) -> None:
    """Take input mean and spread from recorded observations (array, rows are steps)."""
    x = th.as_tensor(obs, dtype=th.float32)
    for m in model.policy.modules():
        if isinstance(m, NormalizedObs):
            m.mean.copy_(x.mean(0))
            m.std.copy_(x.std(0).clamp_min(0.05))


def build(algo: str, env, seed: int = 0, smoke: bool = False, **overrides):
    if algo == "ppo":
        n_steps = 64 if smoke else 1024
        kw = dict(n_steps=n_steps, batch_size=min(512, n_steps * env.num_envs), n_epochs=10, gamma=GAMMA,
                  gae_lambda=0.95, ent_coef=0.0, learning_rate=3e-4, target_kl=0.03,
                  policy_kwargs={"net_arch": [256, 256], "activation_fn": th.nn.ELU,
                                 "features_extractor_class": NormalizedObs, "log_std_init": -0.7})
        return PPO("MlpPolicy", env, seed=seed, device="cpu", verbose=1, **{**kw, **overrides})
    kw = dict(buffer_size=300_000, batch_size=256, gamma=GAMMA, learning_starts=100 if smoke else 5_000,
              policy_kwargs={"net_arch": [256, 256], "features_extractor_class": NormalizedObs})
    return SAC("MlpPolicy", env, seed=seed, device="cpu", verbose=1, **{**kw, **overrides})
