"""Numbers for gate G_rl_curriculum: the last policy of the curriculum on all four levels, and what it forgot on the way."""
from __future__ import annotations

from embr_twin.checks import learned
from embr_twin.rl.levels import LEVELS

PREFIX, PASS, FORGOT = "curriculum_", 0.8, 0.10


def judge(last: dict[str, float], stages: list[dict]) -> dict:
    """`last`: success per level of the last policy. `stages`: how each stage's own policy did on the level it was made for.
    An easier level is forgotten when the last policy does more than ten points worse on it than the policy made for it."""
    forgotten = [s["level"] for s in stages if last[s["level"]] < s["success_rate"] - FORGOT]
    return {"min_level_success": min(last.values()), "real_patch_level_passed": min(last["real_ground"], last["real_world"]) >= PASS,
            "regression_on_easier_levels": len(forgotten), "forgotten": forgotten}


def measure(episodes: int = learned.EPISODES) -> dict:
    ps = learned.released(PREFIX)
    if not ps:
        return learned.nothing(PREFIX, "min_level_success", "real_patch_level_passed", "regression_on_easier_levels")
    rows = learned.examine([(str(ps[-1]), lv) for lv in LEVELS] + [(str(p), LEVELS[int(p.name.removeprefix(PREFIX)) - 1]) for p in ps[:-1]], episodes)
    j = judge({r["level"]: r["success_rate"] for r in rows[:4]}, rows[4:])
    return {k: j[k] for k in ("min_level_success", "real_patch_level_passed", "regression_on_easier_levels")} | {
        "details": {"judged": ps[-1].name, "forgotten": j["forgotten"], "results": rows}}
