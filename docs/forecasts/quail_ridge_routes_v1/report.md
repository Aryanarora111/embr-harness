# Forecast quail_ridge_routes_v1: one autonomous 8-25 m leg

Controller `planner`, code `ba7c520a21a0` (checkout `29523c991954`), rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Pine Trail, dry | 87% (80-92) | 93% (52-100) | 9% (6-15) | 35% (27-43) |  | 106/120 |
| Pine Trail, wet | 74% (67-81) | 76% (44-96) | 16% (11-23) | 32% (25-40) |  | 90/120 |
| Western paths, dry | 86% (80-91) | 89% (59-100) | 9% (5-14) | 42% (34-50) |  | 105/120 |
| Western paths, wet | 70% (62-77) | 71% (40-93) | 22% (16-29) | 37% (30-45) |  | 84/120 |
| By Quail Flume Trail, dry | 86% (79-91) | 87% (63-99) | 13% (8-19) | 39% (30-48) |  | 104/120 |
| By Quail Flume Trail, wet | 73% (65-79) | 74% (49-92) | 18% (13-25) | 39% (31-47) |  | 88/120 |

| Scenario | How the failed runs ended |
|---|---|
| Pine Trail, dry | 14 ran out of time without getting closer |
| Pine Trail, wet | 22 ran out of time without getting closer, 6 slid before it could start, 2 left the simulated area |
| Western paths, dry | 14 ran out of time without getting closer, 1 slid before it could start |
| Western paths, wet | 23 ran out of time without getting closer, 8 slid before it could start, 4 left the simulated area, 1 ran out of time on the way |
| By Quail Flume Trail, dry | 16 ran out of time without getting closer |
| By Quail Flume Trail, wet | 26 ran out of time without getting closer, 5 slid before it could start, 1 left the simulated area |

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Slope of the area | 88% | 70% | -18 pts (-29 to -7) |
| Friction at this place (not clear) | 74% | 83% | +10 pts (-2 to +21) |
| Length of the leg (not clear) | 82% | 73% | -9 pts (-21 to +2) |
| Balance point height (not clear) | 83% | 74% | -9 pts (-21 to +3) |
| Wheel torque (not clear) | 76% | 83% | +7 pts (-5 to +19) |
| Trees the lidar found (not clear) | 78% | 85% | +7 pts (-6 to +19) |
| Climb to the goal (not clear) | 80% | 74% | -6 pts (-17 to +5) |
| rover.static_tip_front_deg (not clear) | 77% | 83% | +6 pts (-6 to +18) |
| Average ground friction (not clear) | 76% | 82% | +6 pts (-7 to +18) |
| Small bumps (not clear) | 82% | 77% | -5 pts (-17 to +7) |
| Map height error (not clear) | 82% | 77% | -5 pts (-17 to +7) |
| Logs nearby (not clear) | 77% | 82% | +5 pts (-5 to +15) |
