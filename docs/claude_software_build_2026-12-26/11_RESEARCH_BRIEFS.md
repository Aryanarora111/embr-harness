# Research briefs

Research is bounded. One question, the files named here, at most two outside sources, then a recommendation. Do not start a literature survey. Do not change code from a research pass. Hand the recommendation to the builder.

Existing citations already in the repo come first. `mission/ground.py` already cites Dean et al. 2008 and Wheel-SLAM, arXiv 2211.03174. `quail_ridge_gps_v1.json` already cites a canopy GNSS paper.

## R1. Long contact inside a success

Question: should a mission that leans longer than `LEANING_S` fail, or stay a success with a required leaning count?

Look at:

- `embr_twin/eval/mission.py` `adjudicate` and `summarise`
- `embr_twin/forecast/tasks.py` mission outcome
- independent test seed 9810011, 492 s on `obs_log0`
- LOCAL-RUN seed 11, 29.96 s contact, success true
- published claim: 13 of 23 successes had contact, 6 of them 10 s or more

Outside sources: none required. This is a scoring rule.

Recommendation to bring back: one rule, written so a dashboard COMPLETE cannot hide it.

## R2. Log-end wedge

Question: can software detect and stop a log-end wedge without a new sensor?

Look at:

- `rl/safety.py` reverse credit, `max_reverse_credit_m = 1.0`
- `autonomy/planner.py` stall, slip, detour
- Q21
- seed 9810011
- four failed recoveries in the driver handoff

Outside sources, only if needed: one paper or note on detecting a pinned tracked rover from IMU plus no progress. Do not invent a bumper.

Recommendation: a detection and declared-failure rule first. A DESIGN bumper only after the person accepts Q21 as an assumption.

## R3. Return-home timeouts

Question: for draws 34, 37 and 41 of `quail_ridge_gps_v1`, is the failure no route, slip, wedge, home check, or time budget?

Look at:

- `mission/executive.py` `_return` and `_home_check`
- `no_route` for 30 s
- budget + 300 s
- ROADMAP A3b
- driver handoff: 14 of 19 new failures ran out of time on the way home

These draws used normal GPS as well, so the cause is driving.

No outside source until the traces are watched.

## R4. Lasting GPS error and home proof

Question: does a longer or crossing departure give the ground memory enough home slope to prove home, without a false claim?

Look at:

- `mission/ground.py` `DEPART_M = 4.0` in the executive
- `mission/localizer.py` `REPEATS = 0.6`
- `HOME_ROUNDS = 5` in current code. The handoff sentence said six. Read the code.
- last unused-world scores: lasting error 8 of 20, no false claim in 36
- filter too sure: up to 8 m error at reported 0.9 m

Outside: Wheel-SLAM is already cited. One more source only if the crossing-departure idea needs it.

Tune on draws 0 to 11. Claim on draws 105 and up.

## R5. Corridor continuity

Question: what has to stay alive across a 28 m leg so a help count describes one trail drive?

Look at:

- `eval/corridor.py` docstring: rocks and logs redrawn, memory and filter restart, position error carried
- `LEG_M = 28`, patch 80 m
- LOCAL-RUN 3 helps in 1180 m

No outside source. This is a runner design.

## R6. Exam places 3 and 6

Question: are draws 3 and 6 planner bugs, or places the 150 s exam cannot finish?

Look at:

- training handoff: planner 0 of 10 at place 3 and 1 of 10 at place 6, without `weak_drive`
- ROADMAP A2d: place 3 gentle way is about 85 m, too long for 150 s; place 6 belly reset
- `2026-12-26_speed_and_tuning.md`

Watch the drives before reading more papers.

## R7. Snow layer

Question: what labelled snow model can use `geo/weather/quail_ridge.json` without inventing a depth?

Look at the weather file: January `snow_on_ground_share` 0.9527. Depth is not in the file every day. A share is not a depth.

Outside: one public note on snow and tracked-rover friction, only if a friction change is proposed. Label ASSUMED.

## R8. Track contact

Question: can a belt-shaped contact be modelled now, with turn grip left ASSUMED until a January log?

Look at ROADMAP A4 and `knowledge/06_MECHANICAL_AND_PHYSICS.md`. Q4 drive topology is still open.

Do not claim the current four-idler model is the real track.

## How to report

```text
Question:
Files read:
Sources, at most two:
What the code does today:
Recommendation:
What would falsify it:
What stays UNKNOWN:
```
