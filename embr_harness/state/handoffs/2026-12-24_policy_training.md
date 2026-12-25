# Handoff: driving policy training (cloud, branch `claude/project-thread-8kxbqn`)

Work in progress. Nothing here is VERIFIED; all results are simulation results.

## Done
- `rl/observation.py`, `rl/memory.py`: one observation builder for training and driving. v2 adds memory.
- `rl/learned.py`: a trained policy is a view-based driver like the planner; `policy:<name>` loads a released one.
- `rl/imitate.py`: learn from the planner (DAgger). `rl/train.py --resume`: continue PPO/SAC with lineage.
- `sim/fast_tick.py`: cheaper training ticks, equal states (test).
- `EnvConfig(rover="budget:embr_cad_v1")`: another consistent ~50 kg body per episode.
- CI: macOS moved to `macos.yml`; GitHub gave no macOS machine for any label.

## Resume here
```bash
python -m embr_twin.rl.imitate --rounds 5 --episodes 240 --rover budget:embr_cad_v1 --out runs/rl/imitation  # keeps finished rounds
python -m embr_twin.rl.train --resume runs/rl/imitation --rover budget:embr_cad_v1 --learning-rate 1e-4 --timesteps 1000000 --out runs/rl/ppo_a
```
Then one paired comparison of planner, imitation and PPO on fresh worlds 8,200,000+ (unused so far),
release the best with `python -m embr_twin.rl.learned`, update docs, open the PR.
Seeds: training 100,000,000+, development 3,000,000+.
