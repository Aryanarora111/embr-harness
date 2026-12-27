# Winter world, field folder, proof training and exam places 3 and 6, 2026-12-26

Items 8, 9 (snow, battery, late sensors) and 10 of the [software build pack](../../../docs/claude_software_build_2026-12-26/03_SOFTWARE_WORK_ORDER.md).
Simulation only, rover estimated from its CAD at about 50 kg. Everything here ran on the **cloud machine** (4 cores), not on the Mac.

## Exam places 3 and 6: why the planner loses
Replayed on 026212f, all 11 scenarios, seeds 9,503,000 and 9,506,000.

**Place 3: it can be done in time. The planner wastes the time.** Goal 9 m away and 3.5 m up, behind a bank of up to 31 degrees at friction 0.48.

| Driver at place 3 | Limit | Result |
|---|---|---|
| Planner, 11 scenarios | 150 s | 1 of 11 arrives (light build, after 149 s) |
| Planner, without `weak_drive` | 600 s | 9 of 10 arrive, after 149 to 395 s and 27 to 84 m; not on slippery ground |
| Follower that knows the true position and a hand-drawn way round | 150 s | nominal 72 s and 19 m; poor GPS 72 s; late commands 76 s; heavy build 78 s; payload 110 s; slippery ground fails |

- The planner starts the right way, turns up the bank about 4 m too early and slips off it, several times, before it goes far enough round.
- So the cause is slope first, then time. No contact (two short touches of a tree with deadfall) and not a weak turn.
- The earlier note "the gentle way is about 85 m, too long for 150 s" was wrong and is corrected in ROADMAP.md A2d and in the driver handoff. The build pack repeats it.
- Slippery ground (friction 0.26, which holds about 15 degrees) also stopped the follower. That is the ground, at least on this way round.
- Idea for the planner, untested: one slip raises the cost of the whole bank of that steepness, not only the cells ahead. The driving thread has this.

**Place 6: solved by the belly reset.** 9 of 11 arrive, in 36 to 67 s. It loses on slippery ground (friction 0.28: slides downhill and ends 44 m away) and
with weak motors (3.9 N m per wheel, too little to turn).

The follower reads the true position, so it is a diagnosis and never a controller. If it arrives, the drive was possible; if not, that proves nothing.
```bash
python -m embr_twin.checks.known_route --draw 3 --via=-6.6,1.2 --via=-10.8,0.6 --via=-13.4,-0.9
python -m embr_twin.checks.known_route --draw 3 --planner --limit 600
```

## Proof training: every stage works, the policy does not drive
Cloud run on 026212f, 21 minutes with other jobs beside it: teaching, two practice runs, exams, leaderboard. On the 22 exam drives the planner arrives in 16; the taught
policy and both practised ones in 0. The recipe is far too short to learn driving (40 teaching drives), so this shows that the pipeline runs and nothing
about learning. The long recipe stays off: no short trial has beaten the planner.

**Still to do on the Mac**, under an hour, to show the same there:
```bash
source .venv/bin/activate && caffeinate -i python -m embr_twin train --recipe proof
```

## Learned drivers on flat ground
The first original goal for learning (gate G_ppo_flat) asks for three PPO trainings that each reach the goal in 90% of drives on **flat, empty ground**. That is cheap: 150,000 steps,
30 minutes for all three on 4 cores, from nothing. Each arrives in 40 of 40 development drives (seeds 3,050,000+), and the gate's acceptance test passes in the cloud. No gate is signed.
```bash
python -m embr_twin.rl.train --algo ppo --level flat --obs v1 --seed 0 --n-envs 1 --timesteps 150000 --eval-episodes 0 --out runs/rl/ppo_flat_seed0
python -m embr_twin.rl.learned runs/rl/ppo_flat_seed0 --name ppo_flat_seed0
```
**SAC on the same task (gate G_sac).** After 60,000 steps the first training reached 32 of 40, so all three went on to 100,000: 40, 39 and 40 of 40, and the acceptance test passes. PPO
already had 40 of 40 after 60,000 steps (one training checked) and its steps run two to three times faster here, so PPO stays the first choice. To go on with SAC, resume the finished run folder: it holds the replay buffer.
```bash
python -m embr_twin.rl.train --algo sac --level flat --obs v1 --seed 0 --n-envs 1 --timesteps 60000 --eval-episodes 0 --out runs/rl/sac_a
python -m embr_twin.rl.train --resume runs/rl/sac_a --level flat --seed 0 --n-envs 1 --timesteps 40000 --eval-episodes 0 --out runs/rl/sac_b
```
Released in `embr_twin/policies/`. They have only ever seen flat ground: do not use them on the trail, where the planner drives. In their `config.json` the entry `level` decides the
ground; `scene_prior` is then not used. This does not reopen the long recipe. The next level, a 10 degree slope, can be tried the same way (`--level slope --resume policy:ppo_flat_seed0`).

## Snow, battery and late sensors
Off in every world used so far: old drives come out the same. World `quail_ridge_winter_v1` and the study of the same name turn them on. Each value names its basis.

| Effect | How | Basis |
|---|---|---|
| Snow depth 1 to 24 cm | `scene/snow.py`: raises the ground by the part the tracks do not press down, buries rocks and logs | SOURCE: depths reported at KELOWNA UBCO on January days with snow, 302 readings (now also in `geo/weather/quail_ridge.json`) |
| Snow friction 0.3 to 0.6, extra drag 0.4 to 10% of the weight | the same file | SOURCE for an M113 and a SUSV ([US Army CRREL, table 2](https://apps.dtic.mil/sti/tr/pdf/ADA230102.pdf)); that it holds for this rover is ASSUMED |
| Battery 360 to 500 Wh, 70 to 90% usable | `rover/battery.py`: work at the wheels through the losses, plus electronics. Empty ends the drive | ASSUMED, from the rover budget (Q11) |
| Lidar 0.05 to 0.2 s, IMU up to 0.06 s, GPS 0.2 to 1 s late | `sensors/latency.py`, `sensors/gnss.py` | ASSUMED |

A lidar scan older than 0.25 s is unknown space and stops the rover (`tests/test_winter.py`). The limit was not changed. `MissionView.battery_left` tells the mission what is left; no mission code uses it yet.

Odds of one 8 to 25 m drive, 30 paired drives per scenario ([report](../../../docs/forecasts/quail_ridge_winter_v1/report.md)):

| Scenario | Arrived | Against a dry day |
|---|---|---|
| Dry day | 26 of 30 | |
| Snow | 23 of 30 | 2 won, 5 lost: could be chance |
| Late sensors | 24 of 30 | 0 won, 2 lost: could be chance. One of them tilted past the limit |
| Wet ground | 14 of 30 | 0 won, 12 lost |
| Battery nearly empty (0.5 to 7 Wh) | 14 of 30 | 0 won, 12 lost |
| Lidar later than the limit | 0 of 30, all stopped safely | |

- **Snow is still too hopeful.** Not modelled: the belly dragging on snow. Median January depth is 11 cm and the simulated belly is about 5 cm above the ground (Q20), so the real rover may hang on it.
- Driving takes 0.13 Wh per metre (middle value). `rover/endurance.py` gives about 0.10 for the whole trail, so the two agree roughly. Holding still on a slope costs nothing in the model.

## January: the field folder
`python -m embr_twin field new|log|status` (HANDOFF.md section 6): empty measurement file, a page to print, how to measure each value, the six drives, a converter from CSV to the
common log format marked `source: robot`, and what is missing. Nothing is filled in. Pages to print: `docs/january/`. After changing them in `rover/field.py`, run `python -m embr_twin field pages`.
Odds stay simulator odds until the fit says `trust: yes` on logs of the real rover; `status` says which it is.

## Next
1. Planner: stop trying the same bank at place 3, then check on 150 fresh worlds (222,000,000+), not on the 88 exam drives.
2. Mission: go home while `battery_left` still covers the way.
3. Ask the team for the ground clearance (Q20) before trusting any odds on snow.
