# Handoff: pick this up on any machine, with any Claude account

This repo is self-contained. Nothing here depends on the claude.ai project, chat threads or
memory it was built in. Everything a new person or a new Claude Code session needs is below
or linked from here.

## 1. What this is (60 seconds)
- **EMBR** is HEAT Robotics' (UBC Okanagan) wildfire-hotspot ground rover. Rover code:
  [HEATRobotics/EMBR-AutoBot](https://github.com/HEATRobotics/EMBR-AutoBot) (MuJoCo sim on `main`
  at `embr_autonomy/simulation/mujoco`, package `embr_local_sim`, merged via PR 60; PR 13 was the
  original baseline by Thanmay30, branch `autonomy/mujoco-baseline`).
- **Goal:** a MuJoCo digital twin of that *existing* rover on real Upper Cascades → Pine Trail →
  Quail Ridge terrain (UBCO, Kelowna): autonomy (classical, PPO, SAC, hybrid), probabilistic
  scenarios and Monte Carlo, a God's-eye dashboard, and later calibration to the real robot.
- **This repo holds two things:**
  1. the **V5 Claude Code harness** (`CLAUDE.md`, `.claude/`, `embr_harness/`, `install_v5.py`):
     agents, skills, rules, gates and a bounded loop that signs evidence;
  2. **`embr_twin/`**, the twin built so far (terrain, rover on terrain, probabilistic world,
     RL env and trainers, Monte Carlo, API, visuals), tested in CI.
- Where it stands, item by item against every original goal:
  [embr_harness/requirements/GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md).
  What's next and what each step needs: [ROADMAP.md](ROADMAP.md).
- The original inputs (V4 kit, PR-recovery plan) are in [docs/original_inputs/](docs/original_inputs/)
  (in this repo only; the installer copies HANDOFF.md and ROADMAP.md but not `docs/`);
  the original briefs are summarised in `embr_harness/requirements/CHAT_REQUIREMENTS.md`.

## 2. Fresh machine setup (macOS on Apple silicon; Linux works the same)
```bash
# one time
xcode-select --install
brew install python@3.12 git
# Claude Code: install per code.claude.com, then `claude` and sign in with your own account

mkdir -p ~/code && cd ~/code
git clone https://github.com/Aryanarora111/embr-harness.git
git clone https://github.com/HEATRobotics/EMBR-AutoBot.git
```

### Option A (recommended for real work): install into the rover repo
```bash
cd ~/code/EMBR-AutoBot && git switch -c embr/v5-harness
python3 ../embr-harness/install_v5.py --repo .            # dry run
python3 ../embr-harness/install_v5.py --repo . --apply    # never overwrites; 0 conflicts expected on a clean main
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e embr_autonomy/simulation/mujoco -r embr_autonomy/simulation/mujoco/requirements-dev.txt
pip install -r embr_harness/python-requirements.txt -r embr_twin/requirements.txt
embr_harness/ci_check.sh                                  # harness: validate + tests
python -m pytest -q embr_twin/tests                       # twin tests, ~4 min
```
Then follow [README_START_HERE.md](README_START_HERE.md) from step 5 (first supervised session).

### Option B: work on the kit/twin itself in this repo
```bash
cd ~/code/embr-harness
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ../EMBR-AutoBot/embr_autonomy/simulation/mujoco
pip install -r embr_harness/python-requirements.txt -r embr_twin/requirements.txt
embr_harness/ci_check.sh && python -m pytest -q embr_twin/tests
```
Note: `CLAUDE.md` here is written for the *installed* layout (Option A); in this repo the rover
sim lives in `../EMBR-AutoBot`. Push changes here; CI re-installs into a fresh rover checkout.

## 3. First message to give a new Claude Code session
Open Claude Code in the folder (Option A: the rover repo) and paste:

> Read HANDOFF.md, then
> embr_harness/state/NEXT_PROMPT_CONTEXT.md, embr_harness/requirements/GOALS_STATUS.md and
> ROADMAP.md. Run the tests to confirm the setup works. Then take the first unblocked step of
> the roadmap. Follow CLAUDE.md and the constitution; do not mark gates VERIFIED yourself.

For the autonomous loop: `claude --agent embr-chief` (supervised first, see README_START_HERE step 5).

## 4. Where state and decisions live (no chat memory needed)
| What | File |
|---|---|
| Current status and next 3 actions | `embr_harness/state/NEXT_PROMPT_CONTEXT.md` |
| Every goal, item by item | `embr_harness/requirements/GOALS_STATUS.md` |
| Requirements and where they came from | `embr_harness/requirements/CHAT_REQUIREMENTS.md`, `REQUIREMENTS_TRACEABILITY.md` |
| Decisions made / failures seen | `embr_harness/requirements/PREVIOUS_DECISIONS.md`, `KNOWN_FAILURES.md` |
| Open questions for the team | `embr_harness/requirements/UNRESOLVED_QUESTIONS.md` |
| Twin design notes and measured results | `embr_harness/knowledge/embr/TWIN_PIPELINE.md`, `embr_twin/README.md` |
| Rover parameters and provenance | `embr_harness/spec/parameter_registry.seed.json`, `embr_twin/rover/presets/` |
| Uncertainty model (every parameter has a basis and an estimation plan) | `embr_twin/scene/priors/` (v0 = first version, dtm_v1 = current) |

## 5. Ground rules carried over
- Reuse the existing rover; never swap in a generic robot. Unknown values stay UNKNOWN/ASSUMED.
- Target machine is a Mac mini M2 without unrestricted permissions: keep the sandboxed settings.
- Don't push to HEATRobotics/EMBR-AutoBot or teammates' forks; work on your own branch or fork.
- Terrain data: Copernicus GLO-30 (public S3) and a 1 m NRCan lidar bare-earth crop are committed with
  manifests. Orthophotos and the route line still need fetching (see ROADMAP Phase 3).
- Linux only: don't load OSMesa rendering and torch in one process (segfault); render separately.

## 6. CI
`.github/workflows/macos.yml` is started by hand: GitHub never gave this repository a macOS machine, so
run `embr_harness/ci_check.sh` and `python -m pytest -q embr_twin/tests` on the Mac itself.
`.github/workflows/ci.yml` runs on every pull request and push to main: kit checks on Ubuntu, and a job that
installs the kit into a fresh EMBR-AutoBot checkout and runs all tests, a 20-episode baseline,
physics traces and renders, uploaded as the `quail-ridge-visuals-and-eval` artifact.
