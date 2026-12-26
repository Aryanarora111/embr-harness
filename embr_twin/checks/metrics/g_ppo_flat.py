"""Numbers for gate G_ppo_flat: PPO trained from several seeds, each driving to points on flat ground. Policies: checks/learned.py."""
from __future__ import annotations

from embr_twin.checks import learned

PREFIX = "ppo_flat_seed"


def measure(episodes: int = learned.EPISODES) -> dict:
    r = learned.flat_seeds(PREFIX, "ppo", episodes)
    if not r["results"]:
        return {"training_seeds": 0, **learned.nothing(PREFIX, "min_seed_success", "validation_episodes_per_seed", "nonfinite_count", "oracle_obs_fields")}
    return {"training_seeds": r["training_seeds"], "min_seed_success": min(q["success_rate"] for q in r["results"]), "validation_episodes_per_seed": episodes,
            "nonfinite_count": sum(q["nonfinite"] for q in r["results"]), "oracle_obs_fields": sum(q["oracle_reads"] for q in r["results"]),
            "details": {"results": r["results"], "oracle_obs_fields": "decisions of the first drive that sensor views alone do not reproduce"}}
