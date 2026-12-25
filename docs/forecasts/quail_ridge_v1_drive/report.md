# Forecast quail_ridge_v1: one autonomous 8-25 m leg

**Interim: 761 of 1440 drives. The ranges will narrow a little.**

Controller `planner`, code `74d112f015fe`, rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 87% (80-92) | 89% (64-100) | 17% (11-24) | 35% (27-43) |  | 85/96 |
| Log across the direct line | 76% (68-83) | 77% (55-93) | 30% (23-39) | 44% (36-53) | -12 pts (-17 to -6) | 73/95 |
| Many fallen logs | 84% (77-90) | 86% (59-99) | 21% (14-29) | 36% (27-46) | -3 pts (-8 to +2) | 82/96 |
| 10 kg carried on top | 75% (65-83) | 81% (27-100) | 14% (9-21) | 45% (34-56) | -14 pts (-22 to -6) | 71/94 |
| Poor GPS under trees | 69% (59-78) | 77% (12-100) | 22% (15-31) | 46% (37-55) | -18 pts (-28 to -8) | 67/95 |
| Wet or loose ground | 52% (43-61) | 52% (23-81) | 26% (19-34) | 42% (34-51) | -36 pts (-46 to -27) | 50/96 |
| Steep stretch | 58% (49-66) | 58% (35-80) | 25% (18-33) | 51% (42-59) | -31 pts (-39 to -22) | 55/95 |
| Weak drive (hot motors, low battery) | 3% (1-8) | 0% (0-15) | 5% (2-11) | 99% (94-100) | -88 pts (-93 to -83) | 1/94 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 11 ran out of time without getting closer |
| Log across the direct line | 22 ran out of time without getting closer |
| Many fallen logs | 14 ran out of time without getting closer |
| 10 kg carried on top | 20 ran out of time without getting closer, 3 never got 1 m away |
| Poor GPS under trees | 25 ran out of time without getting closer, 3 ran out of time on the way |
| Wet or loose ground | 31 ran out of time without getting closer, 9 slid before it could start, 5 left the simulated area, 1 stopped on a sensor fault |
| Steep stretch | 37 ran out of time without getting closer, 2 slid before it could start, 1 tipped over |
| Weak drive (hot motors, low battery) | 47 ran out of time without getting closer, 45 never got 1 m away, 1 tipped over |

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Slope of the area | 73% | 55% | -18 pts (-30 to -7) |
| Climb to the goal | 70% | 54% | -16 pts (-28 to -5) |
| Rock size | 71% | 55% | -16 pts (-31 to -2) |
| Rocks nearby (not clear) | 68% | 56% | -11 pts (-25 to +3) |
| How many logs (not clear) | 56% | 66% | +9 pts (-6 to +25) |
| Wheel torque (not clear) | 58% | 67% | +9 pts (-8 to +26) |
| Logs nearby (not clear) | 58% | 67% | +8 pts (-5 to +21) |
| Rover mass (not clear) | 65% | 57% | -8 pts (-25 to +10) |
| Balance point, front-back (not clear) | 70% | 63% | -7 pts (-19 to +4) |
| rover.iyy_kg_m2 (not clear) | 67% | 60% | -7 pts (-25 to +10) |
| Trees the lidar found (not clear) | 67% | 60% | -7 pts (-27 to +12) |
| rover.izz_kg_m2 (not clear) | 65% | 58% | -7 pts (-25 to +11) |
