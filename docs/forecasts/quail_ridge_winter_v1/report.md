# Forecast quail_ridge_winter_v1: one autonomous 8-25 m leg

Controller `planner`, code `dfcc3852ee43` (checkout `05b3c6de7cca`), rover budget `embr_cad_v1`, world `quail_ridge_winter_v1`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 85% (73-93) | 97% (18-100) | 12% (5-23) | 37% (24-52) |  | 26/30 |
| Sensor readings arrive late | 79% (65-89) | 90% (7-100) | 21% (11-35) | 37% (24-52) | -7 pts (-13 to +0) | 24/30 |
| Battery nearly empty at the start | 47% (33-61) | 46% (0-100) | 5% (1-14) | 31% (19-45) | -40 pts (-57 to -27) | 14/30 |
| Wet or loose ground | 47% (33-61) | 46% (0-100) | 34% (21-49) | 47% (33-61) | -40 pts (-53 to -27) | 14/30 |
| Snow on the ground, as in January | 76% (62-86) | 86% (5-100) | 18% (9-31) | 28% (16-42) | -10 pts (-23 to +3) | 23/30 |
| Lidar later than the safety limit | 2% (0-9) | 0% (0-16) | 2% (0-9) | 2% (0-9) | -87 pts (-97 to -77) | 0/30 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 3 ran out of time without getting closer, 1 never got 1 m away |
| Sensor readings arrive late | 4 ran out of time without getting closer, 1 stopped on a sensor fault, 1 never got 1 m away |
| Battery nearly empty at the start | 16 ran out of battery |
| Wet or loose ground | 14 ran out of time without getting closer, 2 slid before it could start |
| Snow on the ground, as in January | 6 ran out of time without getting closer, 1 never got 1 m away |
| Lidar later than the safety limit | 30 stopped on a sensor fault |

| Month | Days with rain | Snow on the ground | Success over all days |
|---|---|---|---|
| Jan | 19% | 95% | 77% (64-87) |
| Feb | 17% | 79% | 77% (66-87) |
| Mar | 16% | 48% | 79% (70-86) |
| Apr | 13% | no readings | 82% (72-90) |
| May | 16% | no readings | 80% (70-89) |
| Jun | 19% | no readings | 79% (69-87) |
| Jul | 10% | no readings | 83% (73-91) |
| Aug | 11% | no readings | 82% (72-91) |
| Sep | 14% | 0% | 81% (71-89) |
| Oct | 19% | 5% | 79% (69-87) |
| Nov | 22% | 54% | 77% (67-85) |
| Dec | 28% | 85% | 77% (64-86) |

Rain and snow: records of the site's weather station. Days with snow on the ground use the snow scenario, which leaves out the belly dragging on snow: still hopeful.

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Rocks nearby (not clear) | 68% | 43% | -25 pts (-60 to +10) |
| Electronics power (not clear) | 45% | 70% | +25 pts (-10 to +60) |
| IMU delay (not clear) | 70% | 90% | +20 pts (-34 to +74) |
| Battery charge at the start (not clear) | 30% | 50% | +20 pts (-46 to +86) |
| Motor efficiency (not clear) | 40% | 60% | +20 pts (-14 to +54) |
| Rock size (not clear) | 67% | 48% | -18 pts (-52 to +16) |
| How many rocks (not clear) | 58% | 43% | -15 pts (-50 to +20) |
| Length of the leg (not clear) | 43% | 58% | +15 pts (-20 to +50) |
| Map height error (not clear) | 63% | 48% | -15 pts (-50 to +20) |
| Slope of the area (not clear) | 62% | 48% | -13 pts (-47 to +20) |
| Wheel torque (not clear) | 50% | 62% | +12 pts (-23 to +46) |
| Snow depth (not clear) | 80% | 70% | -10 pts (-64 to +44) |
