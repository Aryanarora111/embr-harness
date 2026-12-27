# Handoff: continue EMBR on any machine, with any account

Everything is in this repository. You need no chat history, claude.ai project or memory. Last updated 2026-12-26.

**EMBR** is HEAT Robotics' (UBC Okanagan) wildfire hot-spot rover. This repo is its digital twin: the team's existing
MuJoCo rover on real ground between the UBCO campus and Quail Ridge, with autonomy, scenario odds, policy training and a
dashboard. The physical rover is not ready, so nothing has been weighed or measured. Every rover value is an estimate from the CAD.

## 1. Get the right branch
The current work is on **`claude/project-thread-tnmvma`** until its pull request is merged. `main` is much older.
```bash
mkdir -p ~/code && cd ~/code
git clone -b claude/project-thread-tnmvma https://github.com/Aryanarora111/embr-harness.git
git clone https://github.com/HEATRobotics/EMBR-AutoBot.git && git -C EMBR-AutoBot switch --detach b5c751fd
```

## 2. Set up (macOS on Apple silicon, or Linux; about 10 minutes)
Needs Python 3.12, git and, for the dashboard, Node 22.18 or newer (`brew install python@3.12 git node`).
```bash
cd ~/code/embr-harness
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ../EMBR-AutoBot/embr_autonomy/simulation/mujoco
pip install -r embr_harness/python-requirements.txt -r embr_twin/requirements.txt
```
Check it, from quick to thorough:
```bash
python -m embr_twin check           # about 3 minutes: every part of the chain once, headless; lists the log of anything that fails
./run_demo.sh --smoke               # about 30 s after the first build: dashboard and its server
embr_harness/ci_check.sh            # harness checks
python -m pytest -q embr_twin/tests # about 10 minutes
```
The tests of the gates (`embr_autonomy/twin/tests/acceptance`, about 25 minutes) need two more things, or they skip what they cannot run:
`pip install -r embr_twin/requirements-geo.txt`, and the rover team's three hot rooms, as `embr_twin/checks/rooms.py` describes.

## 3. What you can run
All of it is headless except the dashboard. Long runs stop with Ctrl-C and continue with the same command.

| I want to | Command |
|---|---|
| Watch it and drive it | `./run_demo.sh`, then open the printed address |
| Check the whole chain | `python -m embr_twin check` |
| Run a search mission | `python -m embr_twin mission --seeds 4` |
| Drive all of Pine Trail | `python -m embr_twin.eval.corridor --days 4`, then watch it on the dashboard's "Trail drive" page |
| Compare routes to Quail Ridge | `python -m embr_twin.forecast run --study quail_ridge_routes_v1 --out runs/forecast/routes`, then `python -m embr_twin.forecast.routes --out runs/forecast/routes` |
| Fit the simulator to a drive log | `python -m embr_twin.calibration.fit --practice`, then section 6 |
| Get the odds of scenarios | `python -m embr_twin forecast run --out runs/forecast/NAME`, then `report` |
| Train and keep the better policy | `python -m embr_twin train --recipe proof`, then `--recipe quail_ridge` (not yet: ROADMAP.md B4) |
| Enter measured rover values | `python -m embr_twin rover template`, see section 6 |
| Let Claude Code work through the goals | `python3 embr_harness/harness.py loop --branch embr/auto-1 --minutes 30 --iterations 1` |

`python -m embr_twin --help` lists them. Each is a thin door to a module that also runs alone.

## 4. What is left, in order
[ROADMAP.md](ROADMAP.md) has each remaining run with its exact command, duration, what a good result looks like, and what to do next.
[GOALS_STATUS.md](embr_harness/requirements/GOALS_STATUS.md) starts with the original EMBR goals that are **not done** and what each needs, then lists
every goal, item by item.

## 5. Prompts to paste
**Claude Code** (open it in this folder):
> Read CLAUDE.md, HANDOFF.md, embr_harness/state/NEXT_PROMPT_CONTEXT.md and ROADMAP.md. Run `python -m embr_twin check`. Then do the first
> open row of ROADMAP.md: run its command, compare the result with the "good result" column, write down what you measured with its
> limits, run the tests that cover what you changed, and commit. Follow the constitution: never lower a threshold, edit protected files or
> call a gate verified. Continue with the next row.

**Cursor or another assistant:**
> Read AGENTS.md and the files it names. Then the same as above.

**Improve the learned driver (code first, then training):**
> Read embr_harness/state/handoffs/2026-12-24_policy_training.md and continue at "If someone continues" (ROADMAP.md B4).
> First find out why the planner fails at exam draws 3 and 6. Start the long recipe only after a short trial beats the planner.

**The physical rover has arrived:**
> Read section 6 of HANDOFF.md. Ask me for each value in rover/measurements/template.json that I can measure, one at a time, with how to
> measure it. Then build the preset, make it the default, run the check, the forecast and the training exam, and show me what changed.

## 6. When the physical rover exists
Nothing in the code has to change. Measured values go into one file and the simulator, odds, dashboard and training use them.

**Start with one command.** It makes a folder with an empty measurement file, a page to print, how to measure each value, what to drive, and a place for the logs.
The printed pages are also in [docs/january/](docs/january/).
```bash
python -m embr_twin field new field/embr_01
python -m embr_twin field log turns.csv field/embr_01 --drive turns --rover embr_01   # a drive logged as CSV; columns are listed in DRIVES.md
python -m embr_twin field status field/embr_01                                        # what is missing and what to do next
```
All odds stay simulator odds until the fit says `trust: yes` on logs of the real rover. The steps behind these commands:
```bash
python -m embr_twin rover template > embr_twin/rover/measurements/embr_01.json  # every value, its estimate, unit and how to measure it
# fill in "measured" and "uncertainty" for what you have; leave the rest null and the estimate stays
python -m embr_twin rover build embr_twin/rover/measurements/embr_01.json --name embr_01           # compares only
python -m embr_twin rover build embr_twin/rover/measurements/embr_01.json --name embr_01 --write   # saves the rover
```
`build` says for each value whether the real rover lies **inside what training covers**, and `--write` prints the three commands that
come next: make it the default, forecast its odds, train on. Weighing it on four scales is the most useful first step, then
the wheel torque: torque moves the odds more than anything else so far. The outer shape (track width, wheelbase, wheel size) is only
compared; a different shape means changing the CAD body in the rover simulator. Drive logs from the robot use `embr_twin/logs/format.py`.

**The first drive.** Ninety seconds on a level field give the ground's friction, the wheel torque and the drag, because the simulator is
fitted to the log. On simulated logs with sensor noise it found hidden values within 5%.
```bash
python -m embr_twin.calibration.fit --program      # what to drive: the four fit drives and two other drives to check with
python -m embr_twin.calibration.fit --rover embr_01 --weighed KG --fit turns.parquet reversals.parquet turn_reversals.parquet curves.parquet \
    --check check_level.parquet check_slope.parquet  # each log's description needs slope_deg and heading_deg
```
**Weigh the rover first**, battery and probe included, and build its preset from that. The drives cannot show a wrong mass: with a rover 15%
heavier than its preset, torque and drag come out 10% low and everything still looks right. The command therefore asks for the weight
(`--weighed`) and stops when the preset is more than 3% off. If the answer says `trust: no`, the simulated contact with the ground is wrong
and no value will fix it (ROADMAP.md A4). The fit assumes the real drives run the same speed loop as `control/drive_loop.py`.

**Swapping a part** (motor, gearbox, battery, anything with a new weight): same file, or edit that part's entry in `embr_twin/rover/budgets/embr_cad_v1.json`.
**Another place or open data set:** `embr_twin/geo/README.md`. **Another scenario:** a JSON file in `embr_twin/forecast/studies/`.

## 7. Where things live
| What | File |
|---|---|
| Where the work stands, next actions | `embr_harness/state/NEXT_PROMPT_CONTEXT.md` |
| Default rover and world | `embr_twin/defaults.py` |
| Rover parts, masses and ranges, with the basis of each | `embr_twin/rover/budgets/`, `embr_twin/rover/presets/` |
| World uncertainty (each entry has `basis` and `estimate_by`) | `embr_twin/scene/priors/` |
| Handoffs by subject | `embr_harness/state/handoffs/`: `2026-12-24_forecast.md`, `2026-12-24_policy_training.md`, `2026-12-25_harness_loop.md`, `2026-12-26_winter_field_and_proof.md` |
| Design and measured results | `embr_harness/knowledge/embr/TWIN_PIPELINE.md`, `embr_twin/README.md`, `docs/forecasts/` |
| What was tried and did not work | `embr_harness/state/experiments.jsonl` |
| Questions only the team can answer | `embr_harness/requirements/UNRESOLVED_QUESTIONS.md` |
| Original inputs (V4 kit, PR recovery plan) | `docs/original_inputs/` |

## 8. Rules
- Reuse the team's rover. Unknown values stay UNKNOWN or ASSUMED. Odds hold for the simulator, never for the real rover.
- Simulation only. No commands to a real robot.
- Claude Code may not `git push` (see CLAUDE.md): **you** push. Never push to HEATRobotics/EMBR-AutoBot or a teammate's fork.
- Used world seeds are listed in ROADMAP.md. A final claim needs seeds nobody has tuned on.
- Linux only: do not load OSMesa rendering and torch in one process.

## 9. The loop and signed gates (optional)
The loop needs Claude Code signed in, and works from an installed copy in the rover repo. Cursor can run everything except the loop.
```bash
cd ~/code/EMBR-AutoBot && git switch -c embr/v5-harness
python3 ../embr-harness/install_v5.py --repo . --apply    # never overwrites
git add -A && git commit -m "Install EMBR V5 harness"     # the loop and its rehearsal check commits, not loose files
```
Then follow `embr_harness/state/handoffs/2026-12-25_harness_loop.md`. No gate is signed yet; signatures are made per machine.

## 10. CI
`.github/workflows/ci.yml` runs on pull requests and pushes to main: harness checks, then an install into a fresh rover checkout with
all tests. `macos.yml` is started by hand, because GitHub never gave this repository a macOS machine: run the tests on the Mac itself.
