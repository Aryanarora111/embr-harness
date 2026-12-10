---
paths:
  - "embr_autonomy/twin/**/*.py"
  - "embr_autonomy/**/*.py"
---
# Physics integrity (applies to simulation and autonomy code)
- No `data.qpos[...] =`, `data.qvel[...] =` or `mj_resetData` outside `embr_autonomy/twin/src/embr_twin/world/reset.py` / upstream `Simulator.reset`. The NO_QPOS gate check enforces this.
- Controllers, mission logic and policies import only `MissionView` types. No `data.xpos`, `data.qpos`, `model.` access in `embr_twin/control/`, `embr_twin/mission/`, `embr_twin/rl/` (under `embr_autonomy/twin/src/`). The NO_ORACLE check enforces this.
- No AOI coordinates, UTM numbers or DEM paths in code; read the terrain manifest. The NO_GEO_HARDCODE check enforces this.
