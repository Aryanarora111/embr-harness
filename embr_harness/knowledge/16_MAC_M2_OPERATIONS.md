# 16 — Mac mini M2 operations

## Prerequisites (install yourself; the harness never installs system software)
- Xcode command-line tools: `xcode-select --install`
- Homebrew, then `brew install python@3.12 git git-lfs node@22` (GDAL only if rasterio wheels fail: `brew install gdal`)
- Claude Code (native installer per code.claude.com docs) and sign in.

## Python environment for the twin
```
cd ~/path/to/EMBR-AutoBot
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e embr_autonomy/simulation/mujoco -r embr_autonomy/simulation/mujoco/requirements-dev.txt
export EMBR_PYTHON="$PWD/.venv/bin/python"
```
Later gates add (pin at the gate, record in pyproject): gymnasium, stable-baselines3, torch (CPU/MPS wheels for arm64), rasterio, pyproj, fastapi, uvicorn, pydantic, scipy. Latest on PyPI 2026-12-04: mujoco 4.1.0 (keep 3.17.0 for now), gymnasium 1.4.0, stable-baselines3 2.9.2, torch 2.15.0, fastapi 0.165.1, uvicorn 0.55.0, pydantic 2.14.4, rasterio 1.5.2, pyproj 3.8.0, numpy 2.5.5, scipy 1.18.1, viser 1.1.1.

## Resource rules
- One heavy job at a time (`harness job run` enforces it). M2 base has 8 cores (4P + 4E) and 8–24 GB RAM; use ≤ 6 parallel envs for RL, ≤ 6 worker processes for Monte Carlo.
- `caffeinate -i` around long runs so the Mac does not sleep; plug in; don't run long loops while on battery.
- Disk: raw DEM tiles and orthophotos can be GBs; keep under `data/raw/` (git-ignored); check free space before downloads.

## Permissions and sandbox
`.claude/settings.json` sets `acceptEdits`, disables bypass mode, enables the macOS Seatbelt sandbox, denies reading `~/.embr-harness`, `~/.ssh`, `~/.aws`, `~/.config/gh`, and limits network to package registries, GitHub and the GIS hosts. Commands outside the allow list ask. If a needed host is blocked, add it to `sandbox.network.allowedDomains` yourself after reviewing it.

## Rate/usage limits
A subscription has usage windows. The loop stops with exit 3 on a limit and writes a report. Resume later with the same branch: `harness loop --branch <same> --resume-dirty` only if the tree is dirty from an interrupted run (review first).
