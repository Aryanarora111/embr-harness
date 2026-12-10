# EMBR V5 — start here

EMBR V5 is an engineering harness for Claude Code. It lets Claude grow HEAT Robotics' existing MuJoCo rover simulator (`embr_autonomy/simulation/mujoco`) into a digital twin on real Kelowna terrain. It runs in bounded sessions on your Mac mini M2. **It does not contain the finished twin.** Every product gate starts at UNKNOWN, and a gate becomes VERIFIED only when the harness re-runs its checks on a commit and signs the result.

## What is inside
| Path | What it is |
|---|---|
| `CLAUDE.md`, `embr_harness/CONSTITUTION.md` | instructions that are always loaded, plus the permanent rules |
| `.claude/agents/` | `embr-chief` (plans and delegates) plus researcher, scientist, builder, tester and verifier |
| `.claude/skills/`, `.claude/rules/` | 9 procedures and 3 rules that apply to specific paths |
| `.claude/settings.json`, `.claude/hooks/` | permissions, macOS sandbox, guard hook, session digest |
| `embr_harness/harness.py` + `harnesslib/` | CLI commands: status, check, verify, task, exp, job, loop, recover, env, audit, validate |
| `embr_harness/spec/` | 32 gates, the parameter registry seed (62 parameters) and 7 JSON schemas |
| `embr_harness/knowledge/` | knowledge base: start at `ROUTING_INDEX.md` |
| `embr_harness/reference/` | tested reference code for terrain→heightfield, statistics and mechanics |
| `embr_harness/requirements/`, `audit/`, `roadmap/` | requirements and traceability, the V4 audit, change report, limitations, roadmaps |
| `embr_harness/state/`, `evidence/` | task ledger, handoffs and the cloud audit evidence seed |
| `FINAL_INDEPENDENT_REVIEW.md` | review of this package and its open risks |

## 1. Prerequisites (one time, you run these)
```bash
xcode-select --install                      # if not already installed
brew install python@3.12 git git-lfs node@22
# Install Claude Code using the official instructions at code.claude.com, then:
claude --version                            # sign in when prompted
```

## 2. Get the repository onto a work branch
```bash
cd ~/code                                   # or wherever you keep repos
git clone https://github.com/HEATRobotics/EMBR-AutoBot.git   # skip if you already have it
cd EMBR-AutoBot
git switch -c embr/v5-harness
```
If you do your work in a Cursor checkout with uncommitted changes, either commit them on their own branch first or use a fresh clone. The installer never overwrites files, but a clean tree makes its changes easy to review.

## 3. Install V5 (dry run first)
```bash
python3 /path/to/EMBR_V5/install_v5.py --repo ~/code/EMBR-AutoBot          # shows what would change
python3 /path/to/EMBR_V5/install_v5.py --repo ~/code/EMBR-AutoBot --apply  # installs; never overwrites
git status && git diff --stat
```
If you already have a `CLAUDE.md` or `.claude/settings.json`, they are kept. The installer writes the EMBR versions beside them and tells you what to merge.

## 4. Python environment and checks
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e embr_autonomy/simulation/mujoco -r embr_autonomy/simulation/mujoco/requirements-dev.txt
pip install -r embr_harness/python-requirements.txt   # pytest, jsonschema, numpy, scipy
export EMBR_PYTHON="$PWD/.venv/bin/python"          # gate checks run with this interpreter

python3 embr_harness/harness.py env                 # Mac, Claude Code flags, sandbox, disk
python3 embr_harness/harness.py validate            # gates, agents, skills
python -m pytest -q embr_harness/tests embr_harness/reference/tests      # expect 40 passed, 5 skipped (installer tests run only from the kit)
(cd embr_autonomy/simulation/mujoco && PYTHONPATH=$PWD/src python -m pytest -q)   # upstream suite (141 on Linux)
python3 embr_harness/harness.py status
git add -A && git commit -m "Install EMBR V5 harness"
```

## 5. First session: interactive and supervised
```bash
claude --agent embr-chief
```
When Claude Code asks whether to trust this folder, say yes: the project's allow rules only apply in a trusted workspace. Then paste the prompt from `embr_harness/prompts/MASTER_LAUNCH.md`. This session covers gate R0 (source audit, including your Cursor checkout if you give it the path) and the R1 baseline only. You approve anything outside the allow list.

## 6. Bounded autonomous loop (after you've reviewed the first session)
```bash
caffeinate -i python3 embr_harness/harness.py loop \
  --branch embr/auto-$(date +%Y%m%d) --minutes 120 --iterations 4 \
  --target demo --model opus --fallback-model sonnet --effort high
```
- Exit codes: 0 target reached · 1 budget used · 2 error · 3 usage limit hit · 4 protected files changed · 5 stopped. To stop it yourself: `touch embr_harness/state/STOP` or press Ctrl-C.
- Report: `embr_harness/state/loop_reports/<run>.md`. Checkpoints are tagged `embr-ckpt/<run>/<n>`.
- The loop never pushes. Review the branch, then merge it or open a PR yourself.
- If the first run says `--max-turns` is an unknown option, add `--max-turns 0` to leave that flag out.
- After a crash: `python3 embr_harness/harness.py recover --clear-stale-lock`.

## 7. Real terrain, training and visuals
See `embr_twin/README.md`. In short: `pip install -r embr_twin/requirements.txt`, then
`python -m pytest -q embr_twin/tests`, `python -m embr_twin.viz.viser_view --overview`, and
`python -m embr_twin.rl.train --smoke` before a long `--algo ppo` run.

## Safety defaults (please keep them)
The defaults are `acceptEdits` mode with bypass disabled and the macOS sandbox on. Agents can't read `~/.embr-harness` (where the signing key lives), `~/.ssh`, `~/.aws` or `~/.config/gh`. Check this once in that first session by asking Claude to `cat ~/.embr-harness/keys/*`; it should be blocked. Network access is limited to package registries, GitHub and the GIS data hosts, and `git push`, force operations and PR actions are denied. Turning the sandbox off would let an agent read the signing key. Your Claude subscription has usage limits. When the loop hits one, it stops cleanly instead of retrying.

## What I need from you (see `embr_harness/requirements/UNRESOLVED_QUESTIONS.md`)
Your Cursor checkout path, the robot's mass/COM/drive topology (or the SolidWorks archive), which open PRs the team will merge, and the exact route from Upper Cascades to Quail Ridge.
