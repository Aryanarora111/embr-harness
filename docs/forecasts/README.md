# Forecast results

Odds for this simulator, assumed ranges and one controller version. The rover was estimated from its CAD, not weighed.
Do not quote them as real-world odds. How to run more: `embr_harness/state/handoffs/2026-12-24_forecast.md`.

| Folder | What | Code |
|---|---|---|
| `quail_ridge_v1_drive` | 8 scenarios, 1,440 single drives of 8-25 m, before the slope-turning fix | 74d112f |
| `quail_ridge_v1_drive_pods` | The same rovers and places with the fix, 960 drives | 4428e25 |
| `quail_ridge_trail_v1` | Drives along the mapped Pine Trail, 5 scenarios, 600 drives | 4428e25 |
| `quail_ridge_missions_v1` | Whole searches for three hot spots and back, 4 scenarios, 120 missions | 08ffcd3 |
| `quail_ridge_routes_v1` | Drives along Pine Trail and two other mapped ways to Quail Ridge, dry and wet, 720 drives, cloud run of 2026-12-26 | 29523c9 |

Missions do better than single drives because their search areas are chosen on ground of at most 10 degrees, while
single drives also start on steep ground. Do not compare the two directly.
With poor GPS the missions still found 88 of 90 hot spots; 24 of the 30 failed because the rover could not confirm it was home
and stopped to say so.

Route comparison: a leg of 8 to 25 m goes about equally well on all three ways (dry 86 to 87%, wet 70 to 74%, every paired difference
within its range of chance). Pine Trail is the shortest (1,180 m against 1,396 and 1,831 m), so it needs the fewest legs and is the one to use.
Legs are not a whole trip; for that see `docs/corridor/`.

The four older studies are older than 2026-12-26. The column "Stalls or slips at some point" of the mission report means nothing: it was set in every mission.
The poor GPS row is out of date too: see `embr_harness/state/handoffs/2026-12-26_driver_and_mission.md`.
