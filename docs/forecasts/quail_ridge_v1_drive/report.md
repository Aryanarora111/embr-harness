# Forecast quail_ridge_v1: one autonomous 8-25 m leg

Controller `planner`, code `f7f7eed9f4f0` (checkout `74d112f015fe`), rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 79% (72-85) | 91% (19-100) | 14% (10-19) | 36% (30-42) |  | 144/180 |
| Log across the direct line | 66% (59-72) | 68% (26-95) | 29% (23-35) | 48% (41-54) | -14 pts (-18 to -10) | 119/180 |
| Many fallen logs | 80% (74-85) | 84% (41-100) | 17% (13-23) | 37% (30-44) | +1 pts (-4 to +5) | 145/180 |
| 10 kg carried on top | 65% (58-72) | 71% (13-99) | 15% (10-20) | 49% (41-56) | -14 pts (-19 to -9) | 119/180 |
| Poor GPS under trees | 65% (57-72) | 70% (14-99) | 21% (15-27) | 48% (42-55) | -14 pts (-21 to -8) | 118/180 |
| Wet or loose ground | 53% (46-59) | 53% (23-82) | 23% (18-29) | 45% (38-51) | -27 pts (-36 to -18) | 95/180 |
| Steep stretch | 55% (49-62) | 56% (26-83) | 24% (19-30) | 52% (46-59) | -24 pts (-32 to -18) | 100/180 |
| Weak drive (hot motors, low battery) | 2% (1-5) | 0% (0-11) | 5% (2-8) | 98% (95-99) | -79 pts (-86 to -72) | 2/180 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 31 ran out of time without getting closer, 3 never got 1 m away, 2 slid before it could start |
| Log across the direct line | 57 ran out of time without getting closer, 2 slid before it could start, 2 never got 1 m away |
| Many fallen logs | 28 ran out of time without getting closer, 5 never got 1 m away, 2 slid before it could start |
| 10 kg carried on top | 47 ran out of time without getting closer, 12 never got 1 m away, 2 slid before it could start |
| Poor GPS under trees | 53 ran out of time without getting closer, 4 ran out of time on the way, 3 never got 1 m away, 2 slid before it could start |
| Wet or loose ground | 63 ran out of time without getting closer, 16 slid before it could start, 5 left the simulated area, 1 stopped on a sensor fault |
| Steep stretch | 72 ran out of time without getting closer, 4 slid before it could start, 2 never got 1 m away, 1 tipped over, 1 ran out of time on the way |
| Weak drive (hot motors, low battery) | 91 never got 1 m away, 85 ran out of time without getting closer, 1 tipped over, 1 slid before it could start |

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Wheel torque | 44% | 68% | +24 pts (+5 to +43) |
| Slope of the area | 72% | 49% | -23 pts (-37 to -9) |
| Climb to the goal | 67% | 48% | -19 pts (-32 to -6) |
| Rover mass (not clear) | 63% | 48% | -16 pts (-35 to +4) |
| Resistance to rolling over (not clear) | 63% | 48% | -15 pts (-34 to +4) |
| Map error patch size (not clear) | 54% | 66% | +12 pts (-6 to +30) |
| Rocks nearby (not clear) | 64% | 52% | -12 pts (-26 to +2) |
| Map height error (not clear) | 66% | 56% | -10 pts (-29 to +9) |
| Small bumps (not clear) | 64% | 54% | -10 pts (-28 to +9) |
| Resistance to pitching (not clear) | 61% | 52% | -10 pts (-29 to +9) |
| Resistance to spinning (not clear) | 62% | 52% | -10 pts (-29 to +10) |
| Battery size (not clear) | 56% | 65% | +9 pts (-10 to +28) |
