# Handoff: audit fixes (2026-12-22, cloud, branch `claude/project-thread-azrzze`, not pushed)

Nothing here is VERIFIED: gates are signed only by the loop on the Mac. All numbers are simulation results,
conditional on the model, its priors and this controller version. They say nothing about competition readiness.

## Changed
| Audit item | Change | Where |
|---|---|---|
| P0-03/04 command path, safety | one filter on every command source; sensor faults and e-stop latch; probe out means no driving; reverse only over ground just driven | `embr_twin/rl/safety.py`, `rl/env.py`, `autonomy/`, `api/server.py` |
| P0-05A start placement | support-plane placement, settling, `invalid_start` when no safe start exists | `sim/reset.py`, `checks/reset_audit.py` |
| P0-05 logs and rocks | new prior versions; PR #1 not merged; v0 unchanged | `scene/priors.py`, `scene/mjcf.py` |
| Navigation | planner on lidar and odometry only, slip-aware estimator | `autonomy/planner.py`, `rl/estimator.py` |
| P1-07 mission | search, probe, register, reject repeats, return home; blind, judged separately | `mission/`, `eval/mission.py` |
| Ch. 17 terrain | 1 m NRCan lidar DTM | `geo/build_hrdem.py`, `checks/dem_compare.py` |
| #88 | cause found and patch written, not applied to the PR | `state/proposals/upstream_pr88_*` |
| Harness defects | patch and tests written, protected files untouched | `state/proposals/checker_vacuous_passes.patch` |
| R1 | 8 tests, metrics from trajectories; unsigned check passes except the freeze step | `embr_autonomy/twin/tests/acceptance/`, `checks/r1_baseline.py` |

## Results on held-out worlds (each set used once with this code)
| Set | Rover | Before | After | Paired p |
|---|---|---|---|---|
| Drives, 5M x 50 (fresh) | upstream_default | 27 | 38 (76%, CI 63-86%) | 0.013 |
| Drives, 5M x 50 (fresh) | maxon_limited_2nm | 27 (upstream_default) | 38 | 0.003 |
| Drives, 1M x 20 | upstream_default / maxon | 10 | 12 / 18 | 0.63 / 0.008 |
| Drives, 2M x 24 | upstream_default / maxon | 7 | 13 / 17 | 0.031 / 0.002 |

"Before" is commit e9be84d with its heading controller. Rows for maxon change the drivetrain as well as the code.
Three of 50 (maxon) and four of 50 (upstream) starts were refused as `invalid_start` and are counted as failures.
Same worlds, old controller on the new code: 30/50. So most of the gain is the planner (30 to 38, p = 0.057, not conclusive alone).
Tipped: 2 before, 0 after.

| Missions (6M x 12, 3 hidden spots, `quail_ridge_dtm_v1`) | maxon_limited_2nm | upstream_default |
|---|---|---|
| All conditions met | 8/12 (67%, CI 39-86%) | 7/12 (58%, CI 32-81%) |
| Spots found | 36/36 | 32/36 |
| Spots listed twice | 2 | 1 |
| False records | 0 | 0 |
| Ended within 1 m of home | 10/12 | 10/12 |

No-hotspot missions (6.1M x 4): 4/4 return home with an empty list. **The G_mission threshold (70%) is not met.**

The audit's regression files were not uploaded, so regressions are rebuilt from its text, not the originals.
The 1M and 2M sets were also seen by the audit; 5M and 6M were fresh.

## Why missions fail
Position error. It comes from GNSS noise (0.3-2.0 m by assumption) and wheel slip the sensors cannot see. It shows up as
a spot listed twice, or stopping just over 1 m from home. The simulated GNSS noise is white, so averaging helps more than it would on a
real receiver: expect worse, not better, until the receiver is characterised (Q14).

## Reproduce (inside an installed rover checkout, venv active)
```bash
python -m pytest -q embr_twin/tests embr_autonomy/twin/tests/acceptance
python embr_harness/harness.py check R1_rover_baseline
python -m embr_twin.montecarlo --policy planner --prior quail_ridge_v0 --rover upstream_default --episodes 50 --seed-base 5000000 --out runs/nav
python -m embr_twin.eval.mission --seeds 12 --seed-base 6000000 --rover maxon_limited_2nm --out runs/missions
```

## Not done
WebSocket backend and G_api gate, mission-control dashboard, corridor route (waypoints still ESTIMATED), RL training,
three-room thermal gate, hardware calibration. G_mission's own acceptance file is not written, because its paths point at
`embr_autonomy/twin/src`, which does not exist (see the checker proposal).

## Next
1. Mac: install, run the tests, `harness freeze-tests R1_rover_baseline`, then the loop can sign R1. R0 needs the Cursor checkout.
2. Decide on the checker patch before signing any gate that uses `forbid_regex` or `metrics`.
3. Mechanical and electrical teams: Q3, Q4, Q13, Q14.
