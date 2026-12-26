# Software work order

Work from the top. One item at a time. After each item: tests that cover the change, a short handoff, and an update to `embr_harness/state/NEXT_PROMPT_CONTEXT.md`.

Physical rover work stays in January. This list is software only.

## 0. Confirm the machine

```bash
python -m embr_twin check
python -m pytest -q embr_twin/tests/test_mission.py embr_twin/tests/test_corridor.py embr_twin/tests/test_authority.py
```

If `check` fails, fix that before new features.

## 1. Honest mission success

Read `04_MISSION_HOME_AND_CONTACT.md`.

- Replay seed 11 and seed 9810011.
- Decide the contact rule with the person if the 10 s leaning line should become a fail line. Until then, keep 10 s as the declared line and stop counting a leaning run as a clean success.
- Add or extend the mission judge and a test that fails if a leaning COMPLETE is scored as clean success.
- Keep contact measurement on truth, in the judge, after the run. The mission itself still may not read truth.

Good result: seed 11's 30 s contact can no longer be quoted as a clean success. Seed 9810011 is either freed or scored as a contact failure.

## 2. Log-end wedge

Read `05_PLANNER_LOG_WEDGE_AND_CORRIDOR.md`.

- Reproduce seed 9810011.
- Check lidar height, reverse credit, and recovery.
- Software-only recovery first: earlier lean detection, stop, replan, declared failure if still pinned.
- A simulated bumper or low scan is allowed only as a labelled DESIGN/ASSUMED sensor, and only after the person accepts that assumption. Q21 is still open.

Good result: longest contact on that seed under 10 s, or a declared failure with no false success.

## 3. Return home in time

Read `04_MISSION_HOME_AND_CONTACT.md`.

- Replay the A3b worlds named in the driver handoff, including 34, 37 and 41 if those seeds are still reconstructable from the study.
- Classify each failure: no route, slip, wedge, home check, time budget.
- Change one class.

Good result: the development missions still succeed at least as often as now, and the named return failures come home. Do not spend a new claim range until the development set is stable.

## 4. Poor GPS and lasting GPS error

Read `06_GPS_AND_LOCALIZATION.md`.

- Tune only on draws 0 to 11 of `quail_ridge_gps_v1`.
- A new claim uses draws 105 and up.
- Try a longer or crossing departure so more home ground is remembered.
- Keep the false-home rule.

Good result: lasting-error success above 8 of 20 on unused draws, and no false home claim.

## 5. Corridor continuity, then fewer helps

Read `05_PLANNER_LOG_WEDGE_AND_CORRIDOR.md`.

- Make one dry day keep obstacles, memory, and the filter across legs, or document why a leg reset remains.
- Re-run one dry day on this Mac.
- Then run B9: `python -m embr_twin.eval.corridor --days 6 --scenarios nominal,slippery,poor_gps --out runs/corridor`

Good result: help counts that describe one continuous trip, then fewer than 3 helps on a dry day if the planner change is real.

## 6. Dashboard the operator can use

Read `07_DASHBOARD_WORLD_AND_GAPS.md`.

- Draw Pine Trail on the live view.
- Add slope overlay and a minimap.
- Add run download.
- Leave robot camera as unavailable until a camera exists. Say so in the UI.

Good result: live view shows the trail on the same ENU frame as the physics. Browser tests cover the new layers.

## 7. Gate tests, no signatures

Read `09_GATES_TESTS_AND_EVIDENCE.md`.

- Write the missing acceptance tests, starting with G_mission, G_classical, G_safety, G_sensors, G_physics_terrain, G_montecarlo.
- Add metric modules where the gate asks for them.
- Run `harness check` for feedback. Do not sign.

## 8. Training chain on this Mac, then planner diagnosis

Read `08_TRAINING_GUIDE.md`.

- `python -m embr_twin train --recipe proof`
- Watch planner exam draws 3 and 6.
- One short learned-driver trial only after the planner diagnosis.
- Long run only if that trial beats the planner on the same worlds.

## 9. World completeness that does not need the rover

- Snow as a labelled weather layer, using the existing weather file.
- Battery drain, once a capacity assumption is labelled. Q11 is still a range.
- Late sensor readings.
- Risk map from stored forecast places.
- Alternate route compare.

## 10. January prep

Read `13_JANUARY_PREP_SOFTWARE.md`. Keep the measurement sheet, drive program, and log format ready. Do not fill measured fields with CAD guesses.

## Stop conditions

Stop and write a handoff if:

- a change needs a hardware answer from `UNRESOLVED_QUESTIONS.md`
- three attempts on one hypothesis fail
- a claim would need a spent seed range
- the Mac is already running a heavy job
