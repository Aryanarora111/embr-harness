# Handoff: faster simulation, and tuning the planner

Simulation results only; nothing is VERIFIED. Work started from commit 1ee3585.

## Speed (MEASURED, one process on an idle 2.6 GHz cloud Xeon, 300 actions, 50 kg rover)
| Per action (0.2 s of driving) | Before | After | |
|---|---|---|---|
| Exam and forecast drive, planner included | 26.5 ms | 18.7 ms | 1.42 times faster |
| Training drive (no thermal readings), planner included | 23.1 ms | 16.3 ms | 1.41 times faster |
| The planner alone | 4.0 ms | 1.6 ms | |

**The results are the same bits.** All 88 exam drives of the planner gave the same rows as before (53 arrive in both), and
`tests/test_fast_tick.py` compares state and sensors with `==` on three rovers, with and without the compiled loop.
Old and new results can therefore be compared, but the runner still asks for a new folder, because the code hash changed.

What changed: a control tick is one MuJoCo call instead of 20, with the wheel controller compiled by numba and called from inside
(`sim/wheel_loop.py`); the sensor packet is built without small numpy arrays (`sim/fast_tick.py`); the planner's route search and
obstacle map use lists and whole-ray operations. Without numba everything runs, a little slower.

**Where the time goes now:** about 14 of 17 ms of a simulated action is MuJoCo itself, 69 microseconds per 1 ms step. Contacts
are 57 of those: the four wheels on the terrain about half, loose rocks most of the rest. Python has little left to give.

### Options that were looked at
| Option | Verdict |
|---|---|
| MuJoCo Warp (batched GPU simulation) | Needs an **NVIDIA GPU**. The way to go if the team gets one: it supports all shapes. Not on the M2 |
| MJX (JAX) | Lists Apple Silicon, but does not support cylinders on a heightfield, and our wheels are cylinders. About 10 times slower than normal MuJoCo for a single scene |
| More processes | Already used: one per core minus one. `--workers 8` on the M2 uses the last core too. Not timed on an M2 |
| `mujoco.rollout` threads | Fixed commands only; our driver reacts to sensors, so it does not fit |
| Sleeping rocks | Would change how loose rocks settle, so not bit-equal. Loose rocks cost about 12 of 69 microseconds in the world measured |
| 2 ms physics step | Would save most of half the physics time but changes every result. Not tried. It needs its own comparison with 1 ms first |

Sources: [MuJoCo Warp](https://mujoco.readthedocs.io/en/latest/mjwarp/), [MJX](https://mujoco.readthedocs.io/en/stable/mjx.html).

## Learning (MEASURED in simulation, commit of the drives in the table)
Published work suggested learning a planner's settings rather than replacing the planner:
[APPLR](https://arxiv.org/abs/2011.00397) reports that learned settings beat hand-set ones, and
[a 2026 study](https://arxiv.org/html/2603.08862) gives gains of a few points on 300 unseen simulated courses. It fits an M2, because no
network runs or trains; that study used a 3-billion-weight model and up to 300 parallel simulations on a cluster, which we did not copy.

`rl/tune.py` drives each random world twice with mirrored changes of all 12 settings and fits the effect of each.

| Driver | 150 fresh worlds (seeds 220,000,000+) | Won / lost against the planner | The 88 exam drives |
|---|---|---|---|
| Planner | 114 | | 53 |
| Tuned settings (`docs/tuning/2026-12-26_tuned.json`) | 110 | 6 / 10, -3 points (90% interval -7 to +2) | 55 (at 76ff12f) |
| Planner with shuttle turn (`docs/tuning/2026-12-26_shuttle.json`) | 118 | 4 / 0, +3 points (+1 to +5) | 53, the same drives as the planner |

- **Tuning does not help.** After 480 drives no setting had an effect clearly above the noise (largest: 1.3 standard errors). The two
  extra arrivals on the 88 drives were chance: on fresh worlds it was worse. The hand-set values are good enough; do not repeat this.
- **The shuttle turn looks useful, and is not proven.** Four wins and no loss could still be luck (two-sided sign test p = 0.13), and on the 88 drives it neither won nor lost one. It is off by
  default (`PlannerSettings.shuttle_below`, 0.06 when on). It was designed after looking at failed drives on seeds 210,000,000+, and the 150 worlds are others.
- The 150 and 240 random worlds leave out `weak_drive`, where nobody ever arrives; the 88 exam drives include it.

## What stops the rover: too little torque to turn
In the search, 390 of 480 drives arrived and 28 of 240 places failed both times. I looked at 12 of those 28: in 10, most of the stuck time is a turn
in place that does not happen, on 4 to 12 degrees of slope with the base plate clear of the ground.

Compare the wheel torque with what it takes to spin a loaded wheel: `(friction + motion resistance) x weight x wheel radius / 4`.

| Wheel torque / that torque | Arrived (480 search drives) |
|---|---|
| below 0.9 | 10 of 36 (28%) |
| 0.9 to 1.25 | 73 of 100 (73%) |
| above 1.25 | 307 of 344 (89%) |

For a 50 kg rover 1.25 means about 10 N m per wheel at friction 0.6 and 14.5 N m at 0.9 (motion resistance 0.16). The estimate for the real motors
is 7.7 to 18.7 N m, because the current limit and heat losses are unknown (Q5, Q13). **So the motor current limit decides more than any
driver.** Limit of this result: the simulated rover stands on four outer wheels, not on whole tracks (ROADMAP A4).

## The 88-drive exam is too narrow
It holds 8 places. The planner reaches 53 of its 80 drives without `weak_drive` (66%) but 114 of 150 random places (76%). Use `rl.tune --check` with at least 150 worlds
for choosing between drivers; 88 drives cannot show a difference of a few points.

## If someone continues
1. DONE: the shuttle turn on the newer planner (450c7fb, seeds 221,000,000 to 221,149,999, 150 new worlds). 121 arrive against 119: three won, one
   lost (90% interval of the gain -1 to +4 points), nobody tipped. Both checks together: 7 won, 1 lost of 300 (sign test p = 0.07), on two planner versions.
   **It stays off.** This file asked for no loss before switching it on, the gain is at most a few points, and a new default would make the published results
   outdated. Switch it on (`shuttle_below` 0.06) if the real rover cannot turn in place. Next check: use a seed range after 222,000,000.
2. Do not start the long network training: nothing here changes that advice. A network cannot supply missing torque.
3. Measure the turn on the real rover early: standing on grass, can it turn in place, and at what motor current?
