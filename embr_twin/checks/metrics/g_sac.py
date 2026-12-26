"""Numbers for gate G_sac: the same exam as G_ppo_flat for SAC, and the same task for both. Policies: checks/learned.py."""
from __future__ import annotations

from embr_twin.checks import learned
from embr_twin.checks.metrics.g_ppo_flat import PREFIX as PPO

PREFIX = "sac_flat_seed"


def same_task() -> bool:
    versions = [learned.env_version(p) for prefix in (PREFIX, PPO) for p in learned.released(prefix)]
    return bool(learned.released(PREFIX) and learned.released(PPO)) and all(v and v == versions[0] for v in versions)


def measure(episodes: int = learned.EPISODES) -> dict:
    r = learned.flat_seeds(PREFIX, "sac", episodes)
    if not r["results"]:
        return {"training_seeds": 0, **learned.nothing(PREFIX, "min_seed_success", "validation_episodes_per_seed", "same_env_version_as_ppo")}
    return {"training_seeds": r["training_seeds"], "min_seed_success": min(q["success_rate"] for q in r["results"]), "validation_episodes_per_seed": episodes,
            "same_env_version_as_ppo": same_task(), "details": {"results": r["results"]}}
