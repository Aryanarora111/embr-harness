# Forecast quail_ridge_v1: one autonomous 8-25 m leg

**Interim: 821 of 1440 drives. The ranges will narrow a little.**

Controller `planner`, code `f7f7eed9f4f0` (checkout `74d112f015fe`), rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 85% (78-91) | 88% (57-100) | 16% (10-23) | 35% (28-44) |  | 89/103 |
| Log across the direct line | 73% (65-80) | 74% (49-92) | 29% (22-37) | 46% (37-54) | -13 pts (-18 to -8) | 76/103 |
| Many fallen logs | 82% (74-89) | 87% (46-100) | 19% (13-27) | 37% (28-46) | -3 pts (-8 to +2) | 86/103 |
| 10 kg carried on top | 73% (63-81) | 79% (20-100) | 14% (9-21) | 46% (36-56) | -14 pts (-21 to -7) | 75/102 |
| Poor GPS under trees | 71% (60-79) | 77% (16-100) | 21% (14-29) | 46% (37-55) | -16 pts (-25 to -7) | 73/102 |
| Wet or loose ground | 53% (44-62) | 54% (23-83) | 24% (17-32) | 40% (32-49) | -33 pts (-42 to -24) | 55/103 |
| Steep stretch | 58% (49-66) | 58% (34-80) | 24% (18-32) | 52% (43-60) | -28 pts (-36 to -21) | 60/103 |
| Weak drive (hot motors, low battery) | 2% (0-7) | 0% (0-15) | 4% (2-10) | 99% (95-100) | -86 pts (-91 to -80) | 1/102 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 13 ran out of time without getting closer, 1 slid before it could start |
| Log across the direct line | 26 ran out of time without getting closer, 1 slid before it could start |
| Many fallen logs | 16 ran out of time without getting closer, 1 slid before it could start |
| 10 kg carried on top | 22 ran out of time without getting closer, 4 never got 1 m away, 1 slid before it could start |
| Poor GPS under trees | 25 ran out of time without getting closer, 3 ran out of time on the way, 1 slid before it could start |
| Wet or loose ground | 32 ran out of time without getting closer, 10 slid before it could start, 5 left the simulated area, 1 stopped on a sensor fault |
| Steep stretch | 40 ran out of time without getting closer, 2 slid before it could start, 1 tipped over |
| Weak drive (hot motors, low battery) | 51 never got 1 m away, 49 ran out of time without getting closer, 1 tipped over |

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Climb to the goal | 71% | 52% | -19 pts (-34 to -4) |
| Slope of the area | 72% | 56% | -17 pts (-32 to -1) |
| Wheel torque (not clear) | 55% | 69% | +14 pts (-4 to +31) |
| Rock size (not clear) | 68% | 56% | -12 pts (-30 to +5) |
| Rocks nearby (not clear) | 69% | 57% | -12 pts (-27 to +4) |
| rover.ixx_kg_m2 (not clear) | 66% | 55% | -11 pts (-29 to +7) |
| rover.izz_kg_m2 (not clear) | 66% | 55% | -10 pts (-28 to +7) |
| Logs nearby (not clear) | 56% | 66% | +10 pts (-5 to +25) |
| How many logs (not clear) | 57% | 67% | +10 pts (-8 to +28) |
| rover.iyy_kg_m2 (not clear) | 67% | 57% | -9 pts (-27 to +9) |
| Balance point, front-back (not clear) | 68% | 59% | -9 pts (-25 to +8) |
| Rover mass (not clear) | 64% | 55% | -9 pts (-26 to +9) |
