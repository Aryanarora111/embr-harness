# Gates, tests, and evidence

## What to look at

| File | Why |
|---|---|
| `embr_harness/spec/gates.json` | Protected. Read thresholds. Do not edit |
| `embr_harness/CONSTITUTION.md` | VERIFIED needs a signed loop run |
| `embr_twin/checks/gate_metrics.py` | Loads `checks/metrics/<gate>.py` |
| `embr_twin/checks/metrics/` | Present: api, frontend, frame_parity, manual_override, replay_compare, calibration_ready |
| `embr_autonomy/twin/tests/acceptance/` | Present tests listed below |
| `embr_harness/state/handoffs/2026-12-25_harness_loop.md` | How signing works on the Mac |
| `embr_harness/state/proposals/R0_source_recovery.md` | Old glob paths that once checked nothing |
| `CLAUDE.md` | You may run `harness check`. You may not sign |

## Present acceptance tests

- `test_R1_rover_baseline.py`
- `test_G_api.py`
- `test_G_frame_parity.py`
- `test_G_frontend.py`
- `test_G_manual_override.py`
- `test_G_replay_compare.py`
- `test_G_calibration_ready.py`

`G_mission` in `gates.json` points at `embr_autonomy/twin/tests/acceptance/test_G_mission.py`. That file is absent. The metrics command also needs `embr_twin/checks/metrics/g_mission.py`.

## Write these next

Behaviour is already built. Start with:

1. `G_mission` — at least 4 tests. Thresholds: `unique_hotspots` min 3, `duplicate_rejections` min 1, `home_reached` true, `seed_success_rate` min 0.7, `seeds` min 10. If contact becomes part of success, the metric must measure the new rule. Do not lower 0.7.
2. `G_classical`
3. `G_safety`
4. `G_sensors`
5. `G_physics_terrain`
6. `G_montecarlo`

Then the rest named in GOALS_STATUS: about 20 of 32 gates still lack a test. Six already have a metric module.

A metric module must call `measure()` and compute the values the gate names. Never return constants or copy an earlier `metrics.json`.

## How to run a check

```bash
python3 embr_harness/harness.py status --brief
python3 embr_harness/harness.py check G_mission
python -m embr_twin.checks.gate_metrics G_mission
python -m pytest -q embr_autonomy/twin/tests/acceptance/test_G_mission.py
```

`harness check` is feedback. A green check is not VERIFIED. Nomination goes in `embr_harness/state/nominations.json`. The loop re-executes and signs. This software pass writes tests and modules. It does not sign.

## Protected files

Do not edit:

- `embr_harness/spec/`
- `embr_harness/harnesslib/`
- `embr_harness/harness.py`
- `.claude/settings.json`
- `.claude/hooks/`

If a gate path is wrong, write a proposal under `embr_harness/state/proposals/`.

## Evidence classes

Use these words in every handoff:

- **LOCAL-RUN**: re-executed on this Mac, with command, commit, and output path.
- **HISTORICAL**: a PR or handoff number that was not re-run.
- **SOURCE-REPORTED**: a repo document or data file says it.

A claim needs unused seeds, a command, and a result file. Spent ranges are in `ROADMAP.md`.

## Stuck flag

`rl/env.py` sets `_stuck` when the rover asked to drive and moved less than 0.3 m in 10 s, while still short of the goal. The flag stays true for the rest of the episode. LOCAL-RUN seed 3000000 succeeded and still recorded `stuck: true`. Treat `stuck` as "paused or crawled at some point", then check recoveries and outcome. Do not count it as a failure by itself.

Independent retest said the mission stuck flag no longer fires on every mission. Drive summaries still need this check.

## Contact in the judge

`eval/mission.py` already computes `longest_contact_s` and `successes_leaning_on_an_obstacle`. Success ignores both. A G_mission test should fail if a leaning COMPLETE can be quoted as a clean success, once the person accepts that rule. Until then, the test can require the leaning count to be reported.

## What good looks like

- Missing acceptance files exist and run.
- Metric modules measure, they do not recite.
- `harness check` output is saved under the run folder.
- No gate is called VERIFIED.
- Thresholds stay as written in `gates.json`.
