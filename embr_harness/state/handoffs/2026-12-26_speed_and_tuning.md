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

