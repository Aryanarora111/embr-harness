# Forecast quail_ridge_v1: one autonomous 8-25 m leg

Controller `planner`, code `1328f50c7ba3` (checkout `4428e25e3da2`), rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 80% (73-87) | 92% (20-100) | 13% (9-19) | 30% (23-37) |  | 97/120 |
| Log across the direct line | 70% (62-77) | 73% (27-99) | 28% (22-35) | 47% (39-54) | -11 pts (-17 to -5) | 84/120 |
| Many fallen logs | 83% (76-88) | 87% (46-100) | 14% (9-20) | 34% (27-41) | +2 pts (-2 to +8) | 100/120 |
| 10 kg carried on top | 73% (65-80) | 80% (20-100) | 18% (13-25) | 41% (33-49) | -8 pts (-13 to -2) | 88/120 |
| Poor GPS under trees | 69% (60-76) | 78% (9-100) | 24% (18-31) | 50% (42-58) | -12 pts (-18 to -6) | 83/120 |
| Wet or loose ground | 61% (53-68) | 62% (24-93) | 25% (18-32) | 35% (28-43) | -20 pts (-30 to -11) | 73/120 |
| Steep stretch | 70% (63-77) | 72% (37-96) | 26% (20-34) | 47% (39-55) | -10 pts (-17 to -3) | 85/120 |
| Weak drive (hot motors, low battery) | 1% (0-3) | 0% (0-2) | 7% (4-12) | 98% (95-100) | -81 pts (-88 to -74) | 0/120 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 22 ran out of time without getting closer, 1 slid before it could start |
| Log across the direct line | 34 ran out of time without getting closer, 1 slid before it could start, 1 never got 1 m away |
| Many fallen logs | 18 ran out of time without getting closer, 1 ran out of time on the way, 1 slid before it could start |
| 10 kg carried on top | 31 ran out of time without getting closer, 1 slid before it could start |
| Poor GPS under trees | 34 ran out of time without getting closer, 1 slid before it could start, 1 never got 1 m away, 1 ran out of time on the way |
| Wet or loose ground | 29 ran out of time without getting closer, 11 slid before it could start, 5 left the simulated area, 1 tipped over, 1 ran out of time on the way |
| Steep stretch | 33 ran out of time without getting closer, 2 slid before it could start |
| Weak drive (hot motors, low battery) | 95 ran out of time without getting closer, 24 never got 1 m away, 1 tipped over |

| Month | Days with rain | Snow on the ground | Success over dry and wet days |
|---|---|---|---|
| Jan | 19% | 95% | 77% (71-83) |
| Feb | 17% | 79% | 77% (72-84) |
| Mar | 16% | 48% | 78% (72-84) |
| Apr | 13% | no readings | 78% (72-85) |
| May | 16% | no readings | 78% (72-84) |
| Jun | 19% | no readings | 77% (72-84) |
| Jul | 10% | no readings | 79% (73-85) |
| Aug | 11% | no readings | 79% (73-85) |
| Sep | 14% | 0% | 78% (72-85) |
| Oct | 19% | 5% | 77% (71-84) |
| Nov | 22% | 54% | 76% (71-83) |
| Dec | 28% | 85% | 75% (70-81) |

Rain and snow: records of the site's weather station. Driving on snow is not simulated, so the winter rows are too hopeful.

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Wheel torque | 50% | 74% | +25 pts (+5 to +44) |
| Climb to the goal | 71% | 50% | -21 pts (-37 to -5) |
| Resistance to rolling over (not clear) | 71% | 53% | -18 pts (-38 to +2) |
| Rover mass (not clear) | 70% | 53% | -17 pts (-37 to +3) |
| Slope of the area | 73% | 58% | -16 pts (-31 to -0) |
| Small bumps (not clear) | 72% | 57% | -15 pts (-34 to +4) |
| Map error patch size (not clear) | 58% | 72% | +14 pts (-5 to +33) |
| Balance point, front-back (not clear) | 71% | 58% | -13 pts (-32 to +6) |
| Resistance to pitching (not clear) | 70% | 57% | -12 pts (-32 to +7) |
| Resistance to spinning (not clear) | 70% | 58% | -12 pts (-32 to +8) |
| Rocks nearby (not clear) | 68% | 57% | -12 pts (-29 to +5) |
| Battery size (not clear) | 62% | 73% | +11 pts (-9 to +31) |
