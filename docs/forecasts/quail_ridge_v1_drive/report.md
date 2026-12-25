# Forecast quail_ridge_v1: one autonomous 8-25 m leg

**Interim: 614 of 1440 drives. The ranges will narrow a little.**

Controller `planner`, code `74d112f015fe`, rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 88% (80-94) | 91% (58-100) | 18% (11-27) | 34% (25-44) |  | 69/77 |
| Log across the direct line | 77% (68-84) | 78% (54-95) | 29% (21-39) | 43% (33-53) | -12 pts (-18 to -5) | 60/77 |
| Many fallen logs | 84% (76-91) | 87% (52-100) | 21% (13-30) | 37% (27-47) | -4 pts (-10 to +3) | 66/77 |
| 10 kg carried on top | 76% (66-84) | 79% (42-98) | 16% (10-24) | 44% (33-55) | -12 pts (-21 to -4) | 59/76 |
| Poor GPS under trees | 70% (57-80) | 83% (3-100) | 22% (14-32) | 46% (35-56) | -19 pts (-31 to -8) | 54/77 |
| Wet or loose ground | 48% (38-58) | 48% (17-81) | 28% (20-38) | 43% (34-53) | -42 pts (-50 to -33) | 37/77 |
| Steep stretch | 58% (48-67) | 58% (34-80) | 24% (17-33) | 50% (40-59) | -31 pts (-40 to -22) | 45/77 |
| Weak drive (hot motors, low battery) | 3% (1-9) | 0% (0-21) | 6% (2-13) | 99% (93-100) | -88 pts (-94 to -82) | 1/76 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 8 ran out of time without getting closer |
| Log across the direct line | 17 ran out of time without getting closer |
| Many fallen logs | 11 ran out of time without getting closer |
| 10 kg carried on top | 16 ran out of time without getting closer, 1 never got 1 m away |
| Poor GPS under trees | 20 ran out of time without getting closer, 3 ran out of time on the way |
| Wet or loose ground | 27 ran out of time without getting closer, 8 slid before it could start, 4 left the simulated area, 1 stopped on a sensor fault |
| Steep stretch | 29 ran out of time without getting closer, 2 slid before it could start, 1 tipped over |
| Weak drive (hot motors, low battery) | 38 ran out of time without getting closer, 36 never got 1 m away, 1 tipped over |

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Slope of the area | 74% | 53% | -21 pts (-35 to -6) |
| Climb to the goal | 67% | 52% | -15 pts (-28 to -3) |
| Friction at this place (not clear) | 54% | 69% | +15 pts (-2 to +33) |
| GPS error (not clear) | 71% | 58% | -12 pts (-31 to +6) |
| How many logs (not clear) | 55% | 68% | +12 pts (-7 to +31) |
| Rock size (not clear) | 70% | 59% | -11 pts (-24 to +1) |
| Rocks nearby (not clear) | 66% | 57% | -9 pts (-24 to +6) |
| Average ground friction (not clear) | 59% | 68% | +9 pts (-13 to +31) |
| Logs nearby (not clear) | 60% | 67% | +8 pts (-7 to +23) |
| rover.izz_kg_m2 (not clear) | 66% | 58% | -8 pts (-29 to +13) |
| Balance point, front-back (not clear) | 70% | 63% | -7 pts (-21 to +6) |
| Trees the lidar found (not clear) | 65% | 58% | -7 pts (-29 to +14) |
