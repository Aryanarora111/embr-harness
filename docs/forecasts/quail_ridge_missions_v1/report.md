# Forecast quail_ridge_v1: a search mission

Controller `planner`, code `1328f50c7ba3` (checkout `08ffcd33b710`), rover budget `embr_cad_v1`, world `quail_ridge_corridor_v2`.

| Scenario | Success, all plausible rovers | Success, the one real rover | Hits something | Stalls or slips at some point | Versus nominal | Episodes |
|---|---|---|---|---|---|---|
| Dry day, typical ground | 88% (77-95) | 98% (29-100) | 37% (24-52) | 98% (91-100) |  | 27/30 |
| 10 kg carried on top | 85% (73-93) | 97% (18-100) | 37% (24-52) | 98% (91-100) | -3 pts (-10 to +0) | 26/30 |
| Poor GPS under trees | 18% (9-31) | 6% (0-89) | 28% (16-42) | 98% (91-100) | -73 pts (-87 to -60) | 5/30 |
| Wet or loose ground | 85% (73-93) | 97% (18-100) | 47% (33-61) | 95% (86-99) | -3 pts (-17 to +10) | 26/30 |

| Scenario | How the failed runs ended |
|---|---|
| Dry day, typical ground | 3 missed a hot spot |
| 10 kg carried on top | 3 did not get home, 1 missed a hot spot |
| Poor GPS under trees | 24 did not get home, 1 missed a hot spot |
| Wet or loose ground | 2 did not get home, 1 slid before it could start, 1 missed a hot spot |

| Month | Days with rain | Snow on the ground | Success over dry and wet days |
|---|---|---|---|
| Jan | 19% | 95% | 89% (81-97) |
| Feb | 17% | 79% | 89% (81-97) |
| Mar | 16% | 48% | 89% (80-97) |
| Apr | 13% | no readings | 90% (80-97) |
| May | 16% | no readings | 89% (80-97) |
| Jun | 19% | no readings | 89% (81-97) |
| Jul | 10% | no readings | 90% (80-97) |
| Aug | 11% | no readings | 90% (80-97) |
| Sep | 14% | 0% | 90% (80-97) |
| Oct | 19% | 5% | 89% (81-97) |
| Nov | 22% | 54% | 89% (80-96) |
| Dec | 28% | 85% | 89% (81-96) |

Rain and snow: records of the site's weather station. Driving on snow is not simulated, so the winter rows are too hopeful.

Middle value with a 90% range. All odds hold for this simulator, these assumed ranges and this controller; they are not measured on the real rover.

| What moves the odds | Low third | High third | Difference (90% range, all factors at once) |
|---|---|---|---|
| Trees the lidar found (not clear) | 78% | 55% | -22 pts (-48 to +3) |
| Resistance to pitching (not clear) | 80% | 60% | -20 pts (-45 to +5) |
| Resistance to spinning (not clear) | 80% | 60% | -20 pts (-46 to +6) |
| Rover mass (not clear) | 78% | 57% | -20 pts (-46 to +6) |
| Friction at this place (not clear) | 75% | 55% | -20 pts (-45 to +5) |
| Average ground friction (not clear) | 75% | 57% | -18 pts (-43 to +8) |
| Resistance to rolling over (not clear) | 75% | 57% | -18 pts (-43 to +8) |
| Wheel torque (not clear) | 57% | 75% | +18 pts (-8 to +43) |
| Lidar trees that are real (not clear) | 62% | 80% | +18 pts (-9 to +44) |
| Rock size (not clear) | 80% | 68% | -12 pts (-38 to +13) |
| Balance point, front-back (not clear) | 80% | 68% | -12 pts (-38 to +13) |
| Battery size (not clear) | 65% | 75% | +10 pts (-16 to +36) |
