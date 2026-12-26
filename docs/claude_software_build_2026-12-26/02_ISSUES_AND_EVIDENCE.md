# Issues and evidence

Fix the software issues. Leave January hardware items as prepared interfaces, not guessed numbers.

## A. Software issues to fix now

### A1. Long obstacle contact can still sit inside a success

- LOCAL-RUN: seed 11 mission succeeded with `obstacle_contact_time` 29.96 s.
- LOCAL-RUN: corridor legs leaned 6.2 s, 9.4 s, 7.4 s, 12.2 s and still counted as leg success.
- Code: `embr_twin/eval/mission.py` reports `longest_contact_s` beside success. `LEANING_S = 10.0`. Success itself ignores contact.
- HISTORICAL: independent test seed 9810011 succeeded while leaning on `obs_log0` for 492 s. Later code reports contact beside success. The wedge stayed open.

Do: make a mission that leans longer than the declared limit fail, or split the result so a leaning run cannot be quoted as a clean success. Keep the judge on simulator truth, after the run.

### A2. Rover wedged at the end of a low log

- HISTORICAL: seed 9810011. Lidar plane looks over a 12 cm radius log. Autonomous reverse is limited to 1 m of ground just driven (`rl/safety.py`, `rear_unseen`). Four software recoveries failed.
- Q21 asks the team for a low sensor, bumper, or rear view. That hardware answer is January.
- Software can still: detect a long lean from contact plus no progress, stop claiming success, try a declared DESIGN bumper or low scan only if labelled ASSUMED, and keep the reverse-credit safety rule unless the person changes it.

### A3. Return home runs out of time

- ROADMAP A3b. Driver handoff: of 19 new failed missions, 14 ran out of time on the way home. Worlds 34, 37 and 41 did that with normal GPS too.
- Code: `mission/executive.py` `_return` and `_home_check`. Planner `no_route` for 30 s becomes `RETURN_FAILED`. Budget + 300 s also fails the return.
- LOCAL-RUN seed 11 did come home. That one success does not close A3b.

Do: replay the failing worlds, find whether the cause is no route, slip, a wedge, or a home check that never settles. Change one cause.

### A4. Poor GPS and lasting GPS error

- HISTORICAL last unused-world test: poor GPS 13 of 15; lasting error 8 of 20. Some rovers are home and cannot prove it.
- Independent retest once found a false home claim 1.51 m away. Later code added `REPEATS` and `HOME_ROUNDS`. Draws 50 to 104 are spent. Draws 105 and up are free.
- Do not loosen `home_radius_m` or `HOME_M`.

### A5. Corridor still needs help, and each leg is a new world

- LOCAL-RUN: 3 helps in 1180 m on one dry day.
- HISTORICAL: 2 to 3 helps per dry trip.
- `eval/corridor.py` redraws rocks and logs every 28 m, and restarts memory and the filter. A help count from that runner is not a continuous trail drive.

Do: first make the runner keep obstacles, memory, and the filter across legs if the claim is "drove the trail". Then reduce helps. Then run wet and poor GPS.

### A6. Planner still loses steep or blocked drives

- LOCAL-RUN: seed 3000001 timed out on a 33.9 deg patch against a rock, 4 recoveries.
- HISTORICAL: exam places 3 and 6 are the planner's weak places. Place 3 has a 31 deg bank the gentle way around cannot finish inside 150 s.
- `PlannerSettings.max_slope_deg` is 27. Grip avoidance changed little.

Do: watch those drives. Separate "impossible in 150 s" from "planner bug".

### A7. Live view does not draw Pine Trail

- Scenario Lab loads `/api/trails/quail_ridge` and draws the line.
- Live layers are route, tracks, coverage, estimate, lidar, thermal, objects, contours, collision. No trail layer.
- Dashboard also lacks slope/risk overlay, minimap, robot camera, and run download. GOALS_STATUS lists these.

### A8. Training pipeline runs, learned driver does not beat the planner

- LOCAL-RUN: smoke PPO and SAC work.
- HISTORICAL: practice made the policy worse. Long run waits.
- Dashboard keeps PPO, SAC, Hybrid off until their gates are verified.

### A9. Gate tests are missing

- Acceptance tests present: R1, G_api, G_frame_parity, G_frontend, G_manual_override, G_replay_compare, G_calibration_ready.
- `G_mission` points at `test_G_mission.py`, and that file is not in the acceptance folder.
- About 20 of 32 gates still need tests or metric modules. Writing them is software. Signing needs the Mac loop.

### A10. Stuck flag needs a check

- LOCAL-RUN: both short drives, including the success, recorded `stuck: true`.
- Independent test said the mission stuck flag was fixed so it no longer fires on every mission. Drive summaries still need a look.
- Code: `rl/env.py` sets `_stuck` when the rover asked to drive and moved less than 0.3 m in 10 s while still short of the goal. The flag stays true for the rest of the episode. A successful drive can still carry `stuck: true`.

## B. Software that can be added before January

These are incomplete models, not hardware measurements.

- Snow. Winter odds are too hopeful while snow is absent.
- Battery drain during a drive. Mission budget is a time stand-in.
- Late sensor readings. Late commands already exist.
- Soil beyond one friction value.
- Risk map from forecast episode places.
- Compare alternate routes.
- Continuous corridor in the dashboard.
- Track-shaped contact. The belt can be modelled. Turn-grip numbers wait for a January log. Label the model ASSUMED until then.
- Three-room thermal acceptance test and an adapter for recorded frames.

## C. January hardware, prepare only

Do not invent these.

- Weigh the rover, four scales. Calibration fit now requires `--weighed`.
- 90 s drive log on a level field, then `calibration.fit`.
- Wheel torque at the current limit. Q13.
- Drive topology, Q4 and Q17.
- E-stop and brake, Q18.
- Sensor list and mounts, Q6.
- GNSS under trees, including how long an error lasts, Q14.
- Ground clearance, Q20.
- Low sensor or bumper, Q21.

## D. Out of scope for this software pass

- Merging teammate PRs 84/88/90/92. Team decision.
- Licensed orthophoto. Q12.
- Calling any gate VERIFIED.
- Starting `--recipe quail_ridge`.
- Presenting simulator odds as field odds.
