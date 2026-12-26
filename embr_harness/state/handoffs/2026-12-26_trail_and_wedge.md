# Trail drive, wedges and lasting GPS errors (2026-12-26, evening)

Work order items 1 to 5 of `docs/claude_software_build_2026-12-26/`. Every number here is simulation and a **cloud run** (Linux, 4 cores).
The Mac has not repeated any of them; the commands are at the end.

## Results

| Item | Before | Now |
|---|---|---|
| 1. Contact in the score | leaning for minutes counted as success | more than 10 s of leaning is not a success; `goals_met` still says whether the mission itself was done |
| 2. Wedge at a log end, seed 9810011 | done, 139 s of contact | done, @S98@ s of contact; a rover that stays in one place for 300 s while it tries to drive now ends in FAULT |
| 3. Draws 34, 37, 41 (normal GPS) | out of time after 1800 s | 34 and 37: the motors of those rovers cannot turn it in place (see below), declared after 300 to 700 s. 41 comes home |
| 5. Pine Trail, dry, 1.18 km | @OLD@ | @NEW@ |

@ITEM4@

## Why the rover got stuck
1. **One side stood still while the other spun.** The speed loop (`control/drive_loop.py`) adds up the heading error. When a rover steers while it climbs,
   the heading does not follow, the sum grows, and it ends with all push on one side: 0.1 rad/s left, 11.6 rad/s right on an 11 degree slope.
   It looked like slippery ground, so the planner lowered its friction estimate and went looking for detours. On slopes both sides now keep at
   least half of the speed asked for (`KEEP_PUSHING`). On level ground nothing changed: a skid-steered rover needs that sum to drive a curve, and a version
   without this exception failed the flat driving test.
2. **The base plate sat on an edge in the ground.** The simulated rover has about 5 cm under it (from the CAD, question Q20). At such places the ground came up
   3.4 to 4.4 cm between the wheels, 60 to 100% of the weight was on the plate, and nothing but reversing within seconds freed it. The planner now
   pays for cells where its map shows such an edge (`crest_cost`). The map shows only some of them.
3. **Motors too weak to turn in place.** Draws 34 and 37 have 7.9 and 8.7 N m per wheel at friction 0.59 and 0.58. The earlier estimate, 15 N m times the friction, asks for 8.9 and
   8.7. They drive straight but turn at 0.01 rad/s. This is a requirement on the rover (Q13), not a planner fault. Turning while rolling did not free them.
4. **Lining up for a hot spot had no way out of a stalled turn.** It has now (`LocalPlanner.face`). On 24 missions that alone made no difference.

## The trail as one trip
`eval/corridor.py` used to draw new rocks and logs every 28 m and to start the driver afresh. Now one world lasts the whole trip (`scene/rolling.py`): ground, trees, rocks and
logs shared by two patches stay, loose rocks stay where they were pushed, and the driver keeps its obstacle memory, position filter, heading error and clock.
After a help the driver starts afresh, because a person has told it where it is. Each day also stores its path, helps and nearby obstacles for the
dashboard's "Trail drive" page.

## Tried, did not work
- Backing away before a turn when something is within reach of the corners: no difference on 8 missions, dropped.
- Letting the rover reverse over all ground it has just been on, not only the last metre: did not free draw 37. The reverse rule is unchanged.
- Turning while rolling only where turning in place fails completely (`shuttle_below` 0.02): did not free draws 34 and 37.

## Still open
- Leaning on trees: in about 4 of 16 missions a turning rover slides until a trunk sits between its front and rear pods, for 11 to 22 s. The mission is still
  done but does not count as a success. Next idea: plan turns in place away from trunks, not only routes.
- The other weathers on the trail (ROADMAP.md B9), about 10 minutes per four trips on 4 cores:
  `python -m embr_twin.eval.corridor --days 6 --scenarios nominal,slippery,poor_gps --out runs/corridor`

## To repeat on the Mac
`python -m embr_twin.eval.mission --help` (seed 9810011), `python -m embr_twin.eval.corridor --days 4 --out runs/corridor_mac_dry`, `python -m pytest -q embr_twin/tests`
