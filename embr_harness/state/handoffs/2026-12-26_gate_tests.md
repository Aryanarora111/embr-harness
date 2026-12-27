# Handoff: a test and a measurement for every gate (2026-12-26)

Work order item 7 of the software build pack. **All numbers are CLOUD-RUN** (Linux, Python 3.12, MuJoCo 3.17.0, 4 cores), simulation only.
No gate is signed: that takes the independent verifier and the loop on the Mac (`2026-12-25_harness_loop.md`).

## Run it
    python -m embr_twin.checks.gate_metrics G_sensors            # writes embr_harness/evidence/G_sensors/metrics.json
    python -m pytest -q embr_autonomy/twin/tests/acceptance/test_G_sensors.py
    python embr_harness/harness.py check G_sensors               # both, against the gate's limits; feedback only

## What each gate gives
| Gate | Result | Remarks |
|---|---|---|
| R2 three rooms | meets: 3 of 3 rooms, probe 73.7, 74.0, 74.2 C | code of pull request 88 (`96b38fe`), read from a checkout (`checks/rooms.py`). No chance in the rooms: one run per room, not a rate. Room 3 is told where the spot is. See `proposals/R2_three_room_thermal.md` |
| G_registry | meets: 62 parameters | 18 are honestly UNKNOWN |
| G_robot_reusable | meets | same bodies, motors, masses and sensor places in both worlds |
| G_geo_aoi | meets | |
| G_terrain_patch | meets: ground within 0.006 m of the survey | `checks/dem_source.py` compares our copy with the publisher's file: 0.013 m |
| G_terrain_reuse | meets: 0.005 m | also imports a piece of the Swiss Alps; needs the internet |
| G_physics_terrain | meets | tilt within 0.1 degrees of the formula, trunks stop the rover |
| G_sensors | meets | the simulated accelerometer leaves out the rover's own acceleration |
| G_safety | meets, little margin: dead-man stop 0.46 s, limit 0.5 | |
| G_scenarios | meets: 11 kinds | |
| G_montecarlo | meets: 104 drives, 8 repeated bit for bit | |
| G_classical | meets: 86 of 100 (78 to 91%), limit 80% | at 15718c3. 12 ran out of time, 2 had no valid start. Before the last driving fix 81; on the same worlds 7 won, 2 lost |
| G_mission | meets: 10 of 12 (55 to 95%), limit 70% | at 15718c3; 9 before the fix. 35 of 36 spots, none twice, none false. Lost: 9902006 stuck and declared, 9902008 met every goal but leaned 12.8 s (limit 10) |
| G_corridor_visual | meets: 1,180 m of route, no step between patches | patches off the survey's grid differed by 0.053 m (limit 0.05), so `eval/corridor.py` centres them on whole metres |
| G_corridor_drive | meets: 112 m over 5 changes of patch, no teleport, 1 help | "continuous" is checked: 50 to 79 objects stand on both patches, none moved |
| G_ppo_flat, G_sac | meet: 3 trainings each, 20 of 20 goals each | flat ground only |
| G_rl_curriculum, G_hybrid | **open**: no released policy for real ground | names and levels: `checks/learned.py`, `rl/levels.py`. The tests of the exams themselves use stand-in networks |
| G_imagery | **open**: no aerial photo | form and place: `checks/metrics/g_imagery.py` |

R1, G_calibration_ready, G_api, G_frontend, G_frame_parity, G_manual_override and G_replay_compare had theirs before.

## Changed on the way
- Place names left `embr_twin/geo` (the gate forbids them there); the default site and terrains are in `embr_twin/defaults.py`.
- `env.reset(options={"start": (x, y)})` starts the rover off the middle of the patch.
- `HybridDriver.takeovers` lists when and why the planner took over.
