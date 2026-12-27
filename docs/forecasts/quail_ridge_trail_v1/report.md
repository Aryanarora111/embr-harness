# Forecast quail_ridge_trail_v1: one autonomous 8-25 m leg

Controller `planner`, code `1328f50c7ba3` (checkout `4428e25e3da2`), rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 83% (77-89) | 86% (53-100) | 11% (7-17) | 30% (23-39) |  | 101/120 |
| Log across the direct line | 67% (60-74) | 68% (40-91) | 32% (25-40) | 49% (41-57) | -17 pts (-22 to -11) | 81/120 |
| 10 kg carried on top | 77% (69-84) | 95% (5-100) | 9% (5-14) | 36% (28-45) | -7 pts (-12 to -2) | 93/120 |
| Poor GPS under trees | 73% (65-80) | 77% (27-99) | 13% (9-19) | 46% (38-54) | -11 pts (-16 to -6) | 88/120 |
| Wet or loose ground | 72% (65-78) | 73% (46-93) | 20% (14-26) | 38% (30-46) | -12 pts (-18 to -5) | 87/120 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 17 ran out of time without getting closer, 2 slid before it could start |
| Log across the direct line | 37 ran out of time without getting closer, 2 slid before it could start |
| 10 kg carried on top | 25 ran out of time without getting closer, 2 slid before it could start |
| Poor GPS under trees | 29 ran out of time without getting closer, 2 slid before it could start, 1 ran out of time on the way |
| Wet or loose ground | 27 ran out of time without getting closer, 3 slid before it could start, 2 left the simulated area, 1 ran out of time on the way |

| Month | Days with rain | Snow on the ground | Success over dry and wet days |
|---|---|---|---|
| Jan | 19% | 95% | 82% (77-86) |
| Feb | 17% | 79% | 82% (77-87) |
| Mar | 16% | 48% | 82% (77-87) |
| Apr | 13% | no readings | 83% (78-87) |
| May | 16% | no readings | 82% (77-87) |
| Jun | 19% | no readings | 82% (77-87) |
| Jul | 10% | no readings | 83% (78-88) |
| Aug | 11% | no readings | 83% (78-88) |
| Sep | 14% | 0% | 82% (77-87) |
| Oct | 19% | 5% | 82% (77-86) |
| Nov | 22% | 54% | 82% (76-86) |
| Dec | 28% | 85% | 81% (76-85) |

Rain and snow: records of the site's weather station. Driving on snow is not simulated, so the winter rows are too hopeful.

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Wheel torque | 54% | 90% | +37 pts (+14 to +60) |
| Rover mass (not clear) | 84% | 62% | -22 pts (-46 to +1) |
| Resistance to rolling over (not clear) | 84% | 62% | -21 pts (-44 to +2) |
| Small bumps (not clear) | 85% | 66% | -18 pts (-42 to +5) |
| Resistance to pitching (not clear) | 84% | 66% | -18 pts (-41 to +5) |
| Resistance to spinning (not clear) | 86% | 68% | -17 pts (-40 to +6) |
| Map error patch size (not clear) | 66% | 81% | +15 pts (-8 to +38) |
| Balance point height (not clear) | 80% | 68% | -12 pts (-34 to +10) |
| Map height error (not clear) | 82% | 70% | -11 pts (-35 to +13) |
| rover.static_tip_side_deg (not clear) | 70% | 78% | +9 pts (-13 to +31) |
| Climb to the goal (not clear) | 78% | 70% | -9 pts (-29 to +12) |
| Average ground friction (not clear) | 74% | 82% | +8 pts (-15 to +32) |
