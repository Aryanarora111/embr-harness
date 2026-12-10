# Teammate change reconciliation (gate R3)

Open PRs touching the simulator overlap: #88 (rooms, motor twin, heat track), #90 (drivetrain, polarity, live feedback), #92 (thermal stream, docker). #84 is a separate `thermal-bench/` package.

## Overlap to check before relying on any of them
| Area | PRs | Risk |
|---|---|---|
| `embr_local_sim` motor / drive model | 88, 90 | two motor twins; choose one interface |
| thermal sensing | 88 (heat track), 92 (Lepton stream), 84 (bench) | three representations of a 160×120 frame |
| docker / CI | 82, 87, 92 | not relevant to the twin; ignore unless build breaks |
| ROS 2 `embr_drivetrain`, `embr_capstan` | 90, 77 | hardware side; adapters stay disabled in the twin |

## Procedure (DESIGN)
1. For each PR, in its own worktree, run the suite with `PYTHONPATH=$PWD/src` and record counts in `embr_harness/evidence/R3_teammate_changes/decisions.json`.
2. For each overlap, record a decision: adopt (after the team merges), adapt (twin wraps the interface), or ignore, with reason. Unmerged PR code is not copied into the twin; the twin depends on main plus explicitly merged work.
3. `no_regression` check: upstream suite count on the work branch ≥ main's 141.
4. Ask the person (UNRESOLVED_QUESTIONS) which PRs the team expects to merge, before building on them.
