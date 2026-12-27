# Next prompt context (rewritten at the end of every session)

_Last updated: 2026-12-26, cloud, all work combined on `claude/project-thread-tnmvma`._

## Where things stand
- The whole chain runs headless and connected: `python -m embr_twin check` (7 of 7 steps, about 2.5 minutes). Dashboard: `./run_demo.sh`.
- Defaults (`embr_twin/defaults.py`): rover `embr_estimated` (about 50 kg, from the CAD, nothing weighed), world `quail_ridge_corridor_v2`.
- Turning on slopes and the emergency stop were fixed on 2026-12-25: 58 of 72 paired drives succeed, 50 before.
- Odds for one 8-25 m drive with the slope fix. Wider area (`docs/forecasts/quail_ridge_v1_drive_pods`, 960 drives): dry day 80% (90% range 73-87), steep 70% (55% before the fix), wet 61% (53%), weak motors 1%. Pine Trail (`quail_ridge_trail_v1`, 600 drives): dry day 83% (77-89), log across the way 67%, wet 72%, poor GPS 73%.
- Mission with the 50 kg rover: 23 of 24 on unseen worlds (95% interval 80-99%), 69 of 72 hot spots found (`docs/missions/README.md`), before the obstacle detour was added. Older held-out result with the light rovers: 8/12 and 7/12.
- Whole missions by scenario (`docs/forecasts/quail_ridge_missions_v1`): dry 27 of 30, wet 26, 10 kg payload 26, poor GPS 5 (finds the spots, cannot confirm home).
- The training chain runs end to end, but practice (PPO) makes the policy worse: 30 of 88 exam goals before it, 16 and 17 after, the planner 52. Rehearsing the teaching (`rl/anchor.py`) gave 23 and 25, twice the teaching 27. Do not start the long run. A network that corrects the planner (`--recipe correct`) starts at the planner's 53 and ended at 49 and 50, so the planner stays the driver; what to try next is in the training handoff. No released policy for real terrain.
- Measured rover values go in through `python -m embr_twin rover` (HANDOFF.md section 6). No gate is signed.

- 2026-12-26 ([driver and mission](handoffs/2026-12-26_driver_and_mission.md)): poor-GPS missions 9 of 15 on unseen worlds (4 before), 88-drive exam 62 (53 before), Pine Trail end to end with 2 to 3 helps, friction, torque and drag fitted from a drive log.
- 2026-12-26, later (end of the same handoff): false claims of home fixed. Last test on unused worlds: normal GPS 14 of 15, poor GPS 13 of 15, GPS wrong for minutes 8 of 20, no false claim in 36. The fit now needs `--weighed KG`.
- 2026-12-26, evening ([winter, field and proof](handoffs/2026-12-26_winter_field_and_proof.md)): snow, battery drain and late sensors exist (`quail_ridge_winter_v1`, off elsewhere). Proof training ran in the cloud, the policy arrives in 0 of 22, the planner in 16; the Mac run is still to do.
  Three PPO and three SAC drivers pass the flat-ground exams (`embr_twin/policies/`, flat ground only); nothing learned beats the planner on real terrain.
  Exam place 3 can be done in 72 s, so it is a planner loss. For January: `python -m embr_twin field new field/embr_01`.
- 2026-12-26 ([dashboard](handoffs/2026-12-26_dashboard.md)): Pine Trail, slope and risk colouring, small map and downloads in the dashboard, route comparison (`docs/forecasts/quail_ridge_routes_v1`), and a page that plays back whole-trail drives.
- 2026-12-26, night ([trail and wedges](handoffs/2026-12-26_trail_and_wedge.md)): Pine Trail is now one trip through one world, 8 dry days need 33 helps in 9.4 km (3 of 8 days under the
  target of 3). The old speed loop needs 42 on the same days, but all of that difference is on the four days the fix was built on. Leaning on something for more than 10 s is not a clean success; a rover stuck for 300 s ends in FAULT. Seed 9810011 still wedges and now says so.
  GPS that stays wrong for minutes: only 2 of 20 on fresh worlds (8 of 20 on the set before). A longer straight start got 5 of 20 and is the next thing to test, on draws 125 and up.

## Next 3 actions
1. ROADMAP.md B4: show in a short trial that practice helps, then the long training run.
2. Trail helps: why day 2 of `docs/corridor/pine_trail_dry` needs 9 (`helps` in each day say where), then turns in place that slide into trees (A3b). B9 in wet and poor GPS is just a run.
3. On the Mac: harness loop for R0 and R1 (`state/handoffs/2026-12-25_harness_loop.md`).

## Read before touching
- `forecast/`, `rover/budget.py`, `geo/`: `state/handoffs/2026-12-24_forecast.md`
- `rl/`: `state/handoffs/2026-12-24_policy_training.md`
- `mission/`, `autonomy/`: `state/handoffs/2026-12-22_audit_fixes.md` and `state/experiments.jsonl`

## Blockers / questions for the person
`embr_harness/requirements/UNRESOLVED_QUESTIONS.md` (Q3 to Q8, Q13, Q14).
