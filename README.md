# EMBR V5 harness

Claude Code engineering harness for growing HEAT Robotics' existing MuJoCo rover simulator
(`embr_autonomy/simulation/mujoco` in HEATRobotics/EMBR-AutoBot) into a digital twin on real
Upper Cascades → Quail Ridge terrain. This repo holds the **kit**, not the twin: every product
gate starts UNKNOWN.

- Setup and first run: [README_START_HERE.md](README_START_HERE.md)
- Open risks: [FINAL_INDEPENDENT_REVIEW.md](FINAL_INDEPENDENT_REVIEW.md), `embr_harness/audit/KNOWN_LIMITATIONS.md`
- Knowledge base entry point: `embr_harness/knowledge/ROUTING_INDEX.md`

## Check the kit
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r embr_harness/python-requirements.txt
embr_harness/ci_check.sh      # validate gates/agents/skills + 45 harness and reference tests
```

## Install into the rover repo
```bash
python3 install_v5.py --repo ~/code/EMBR-AutoBot           # dry run
python3 install_v5.py --repo ~/code/EMBR-AutoBot --apply   # never overwrites
```
Repo-only files (`README.md`, `.gitignore`, `.github/`) are not copied.

## CI
GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request:
- **Kit checks** on Ubuntu and the latest macOS (Apple silicon): `embr_harness/ci_check.sh`.
- **Install into rover**: installs the kit into a fresh HEATRobotics/EMBR-AutoBot `main`
  checkout, fails if anything would be overwritten, then runs the harness checks and the
  upstream MuJoCo test suite there.

CI never runs Claude and never signs gates; gates are verified only by the loop on your Mac.
