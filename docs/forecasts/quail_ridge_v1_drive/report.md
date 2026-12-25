# Forecast quail_ridge_v1: one autonomous 8-25 m leg

**Interim: 1058 of 1440 drives. The ranges will narrow a little.**

Controller `planner`, code `f7f7eed9f4f0` (checkout `74d112f015fe`), rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 79% (70-86) | 92% (16-100) | 14% (10-21) | 38% (30-46) |  | 106/133 |
| Log across the direct line | 67% (58-74) | 70% (22-98) | 30% (24-37) | 49% (41-57) | -12 pts (-17 to -8) | 89/132 |
| Many fallen logs | 79% (71-85) | 83% (40-100) | 18% (13-25) | 40% (31-49) | +0 pts (-5 to +5) | 105/132 |
| 10 kg carried on top | 66% (57-74) | 73% (9-100) | 13% (8-20) | 50% (41-59) | -13 pts (-19 to -7) | 88/132 |
| Poor GPS under trees | 64% (55-73) | 71% (7-100) | 19% (13-26) | 50% (42-58) | -14 pts (-22 to -7) | 86/132 |
| Wet or loose ground | 55% (47-63) | 56% (22-86) | 23% (17-30) | 42% (34-49) | -24 pts (-35 to -14) | 73/132 |
| Steep stretch | 56% (49-64) | 57% (28-83) | 22% (16-28) | 53% (45-60) | -23 pts (-31 to -16) | 75/133 |
| Weak drive (hot motors, low battery) | 3% (1-7) | 0% (0-15) | 4% (2-9) | 98% (94-100) | -78 pts (-86 to -70) | 2/132 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 24 ran out of time without getting closer, 2 never got 1 m away, 1 slid before it could start |
| Log across the direct line | 41 ran out of time without getting closer, 1 slid before it could start, 1 never got 1 m away |
| Many fallen logs | 23 ran out of time without getting closer, 3 never got 1 m away, 1 slid before it could start |
| 10 kg carried on top | 33 ran out of time without getting closer, 10 never got 1 m away, 1 slid before it could start |
| Poor GPS under trees | 40 ran out of time without getting closer, 3 ran out of time on the way, 2 never got 1 m away, 1 slid before it could start |
| Wet or loose ground | 42 ran out of time without getting closer, 11 slid before it could start, 5 left the simulated area, 1 stopped on a sensor fault |
| Steep stretch | 53 ran out of time without getting closer, 3 slid before it could start, 1 tipped over, 1 never got 1 m away |
| Weak drive (hot motors, low battery) | 68 never got 1 m away, 61 ran out of time without getting closer, 1 tipped over |

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Wheel torque | 44% | 70% | +27 pts (+5 to +49) |
| Climb to the goal | 68% | 47% | -20 pts (-35 to -5) |
| Slope of the area | 71% | 51% | -20 pts (-37 to -3) |
| How many rocks (not clear) | 65% | 50% | -15 pts (-37 to +6) |
| Resistance to rolling over (not clear) | 63% | 48% | -15 pts (-37 to +6) |
| Rover mass (not clear) | 63% | 48% | -15 pts (-37 to +7) |
| Resistance to spinning (not clear) | 63% | 49% | -14 pts (-36 to +7) |
| Rocks nearby (not clear) | 66% | 53% | -13 pts (-30 to +4) |
| Trees the lidar found (not clear) | 69% | 56% | -13 pts (-35 to +9) |
| Gyro noise (not clear) | 50% | 63% | +12 pts (-10 to +34) |
| Map error patch size (not clear) | 55% | 67% | +12 pts (-9 to +33) |
| Resistance to pitching (not clear) | 65% | 54% | -11 pts (-33 to +11) |
