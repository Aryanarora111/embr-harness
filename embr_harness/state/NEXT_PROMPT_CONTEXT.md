# Next prompt context (rewritten at the end of every session)

_Last updated: 2026-12-22, cloud, audit fixes (not the Mac)._

## Where things stand
- Harness, loop and how to continue on another account: `embr_harness/state/handoffs/2026-12-25_harness_loop.md`.
- Details, results and commands: `embr_harness/state/handoffs/2026-12-22_audit_fixes.md`. No gate is signed.
- 2026-12-24: scenario forecasts and a rover estimate from the CAD (about 50 kg). Read `embr_harness/state/handoffs/2026-12-24_forecast.md` before touching `forecast/`, `rover/budget.py` or `geo/`.
- Policy training is ready to start, the long run is not done: `embr_harness/state/handoffs/2026-12-24_policy_training.md`.
- The rover starts on its wheels, drives with a sensor-only planner, and runs a blind three-hotspot search mission.
- Held-out drives 38/50 (was 27/50). Held-out missions 8/12 (maxon_limited_2nm) and 7/12 (upstream_default), below the 70% gate; position error is the cause.
- Terrain: 1 m NRCan lidar DTM (`hrdem1m`) and Copernicus (`cop30`). Current prior: `quail_ridge_dtm_v1`; v0 is kept for old comparisons.
- Upstream main is still `b5c751fd…`; PRs 84/88/90/92 are ahead of it by 1/3/4/16 commits. None is merged here.
- Held-out seeds 5,000,000+ and 6,000,000+ are spent. Tune on 3,000,000+ / 3,100,000+ and take a new range for the next claim.

## Next 3 actions
1. On the Mac: install, run tests, freeze R1's tests, let the loop sign R1. R0 has its audit file (GitHub is the source, by Aryan on 2026-12-25) and needs an independent verifier.
2. Write the missing gate generators (`embr_twin/checks/metrics/<gate>.py`) and acceptance tests; without them a gate fails. The checker fix is applied (2026-12-25).
3. Get real mass/COM, drive topology, wheel torque limit, GNSS model and the route; then retune the mission on dev seeds.

## Blockers / questions for the person
See `embr_harness/requirements/UNRESOLVED_QUESTIONS.md` (Q1, Q3, Q4, Q8, Q9, Q13-Q16).
