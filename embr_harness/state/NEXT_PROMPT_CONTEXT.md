# Next prompt context (rewritten by embr-chief at the end of every session)

_Last updated: 2026-12-04, V5 package build (cloud container, not the Mac)._

## Where things stand
- V5 harness installed (this file exists). All product gates UNKNOWN; nothing in the twin is built.
- Cloud audit (HISTORICAL for the Mac until re-run): upstream main `b5c751fd…` has the MuJoCo baseline at `embr_autonomy/simulation/mujoco`; 141 tests passed on Linux. PRs 90 (201 pass) and 92 (210 pass, 2 skip) clean with `PYTHONPATH=$PWD/src`; PR 88 has one marginal failure (69.891 vs 70.0). Seed evidence in `embr_harness/evidence/R0_source_recovery/`.
- Registry seed: 62 parameters, 17 null (mass, COM, inertia, drive topology, friction, sensors). 4 kg chassis mass rejected as implausible.
- Terrain: no DEM downloaded; AOI coordinates UNKNOWN.

## Next 3 actions
1. R0 on the Mac: run `R0-mac-source-audit-1` (skill `embr-repo-recovery`), including the Cursor checkout if the person gives its path; write `pr_source_audit.json` + `baseline_pytest.log`.
2. R1: `R1-acceptance-tests-1` (tester) → freeze → metrics script for cad forward/reverse/turn/brake.
3. In parallel, research `G_geo_aoi-sources-1`: STAC HRDEM coverage query for the corridor; AOI waypoints from a licensed source.

## Blockers / questions for the person
See `embr_harness/requirements/UNRESOLVED_QUESTIONS.md` (Q1 Cursor checkout path, Q3 mass/COM, Q4 drive topology, Q8 which PRs will merge, Q9 exact route).
