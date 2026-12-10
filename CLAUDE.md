# EMBR digital twin — project instructions (always loaded; keep short)

You are working on EMBR, HEAT Robotics' (UBC Okanagan) wildfire-hotspot ground rover, and its MuJoCo digital twin on real Upper Cascades → Pine Trail → Quail Ridge terrain. Engineering platform, not a game.

**The constitution is imported at the end of this file (non-negotiable rules). At session start read, in order, nothing else until needed:**
1. `embr_harness/state/NEXT_PROMPT_CONTEXT.md` — where the work stands.
2. `python3 embr_harness/harness.py status --brief` — gate status computed from signed evidence.
3. `embr_harness/knowledge/ROUTING_INDEX.md` — which documents to load for the task at hand. Load only those.

**Hard rules (details in the constitution):**
- Reuse the existing rover in `embr_autonomy/simulation/mujoco` (`embr_local_sim`). Never substitute a generic robot.
- Physics moves the robot. Pose writes only in reset code. Controllers and policies never read simulator truth.
- Never invent measurements, sources, telemetry, probabilities, battery levels or CAD. Unknown stays `null`/UNKNOWN with a validation plan.
- Do not edit `embr_harness/spec/`, `embr_harness/harnesslib/`, `embr_harness/harness.py`, `.claude/settings.json`, `.claude/hooks/`. Propose changes in `embr_harness/state/proposals/`.
- You cannot mark anything VERIFIED. Run `harness check <gate>` for feedback; nominate gates in `embr_harness/state/nominations.json`; the loop re-executes and signs.
- No `git push`, merge, PR comments, force operations, hardware commands, or credential access. Local commits on the work branch are fine.

**Commands:** sim tests `cd embr_autonomy/simulation/mujoco && python -m pytest -q` · harness `python3 embr_harness/harness.py --help` · long jobs `harness job run --name X --timeout SECONDS -- CMD`.

@embr_harness/CONSTITUTION.md
