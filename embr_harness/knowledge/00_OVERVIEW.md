# 00 — Overview: what EMBR V5 is and is not

**EMBR** is HEAT Robotics' (UBC Okanagan) tracked ground rover for finding and sampling wildfire hotspots (residual heat after a burn). The repository `HEATRobotics/EMBR-AutoBot` already contains a MuJoCo developer simulator, `embr_local_sim`, at `embr_autonomy/simulation/mujoco` (merged to main in PR #60; 141 tests passed on Linux on 2026-12-04).

**The goal of V5** is an engineering harness that lets Claude Code, run in bounded sessions on a Mac mini M2, grow that simulator into a digital twin: the same rover on real Kelowna terrain (Upper Cascades residence at UBCO → Pine Trail → Quail Ridge), with sensors that do not cheat, classical and learned controllers, randomised scenarios with honest conditional probabilities, a mission-control web UI, and a path to calibrate against the physical robot.

**What V5 delivers now (VERIFIED in the build container):** the harness (gates, signed verification, task ledger, experiment memory, job runner, bounded loop, audit, validators, installer, schemas; 37 tests), reference implementations for terrain-to-heightfield, statistics and mechanics (8 tests), agent/skill/rule definitions that pass the validator, the knowledge base, requirements and roadmaps.

**What V5 does not deliver:** the digital twin itself. No `embr_twin` package, terrain artifact, RL policy, backend or frontend has been built. Every product gate starts UNKNOWN. Terrain data for Kelowna was not downloaded (hosts blocked from the build container); exact AOI coordinates are not yet determined.

## Layout after installation into the EMBR repository
```
CLAUDE.md                       short always-loaded instructions (+ constitution import)
.claude/agents/                 embr-chief + 5 specialists
.claude/skills/ .claude/rules/  procedures and path-scoped rules
.claude/settings.json           permissions, sandbox, hooks (protected)
.claude/hooks/                  guard + session digest (protected)
embr_harness/harness.py         CLI (protected)  ·  harnesslib/ (protected)
embr_harness/spec/gates.json    acceptance gates (protected)
embr_harness/state/             ledger, experiments, verifications, handoffs, NEXT_PROMPT_CONTEXT
embr_harness/knowledge/         this knowledge base   ·  research/ sources + snapshots
embr_harness/reference/         verified reference code to copy into the twin
embr_harness/requirements/ audit/ roadmap/
embr_autonomy/twin/             (to be built) src/embr_twin, registry, data_manifests, tests, web
```

## Fact classes used everywhere
VERIFIED (re-executed) · SOURCE-REPORTED (a cited document says) · HISTORICAL (earlier chat/PR claim, not re-run) · DESIGN (proposal) · INFERRED · ASSUMED · UNKNOWN.
