"""Write what a simulated drive did into the common log format.

    rec = DriveRecorder(env)          # after env.reset()
    ... env.step(...) ...
    rec.save("runs/logs/drive.parquet", driver="planner")
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

from embr_twin.logs import format as fmt
from embr_twin.sensors.frames import roll_pitch


class DriveRecorder:
    def __init__(self, env) -> None:
        self.env, self.rows, self._t0 = env, [], None
        env.on_tick.append(self._tick)

    def _tick(self, sens, truth, asked, allowed, fix) -> None:
        self._t0 = sens.sim_time if self._t0 is None else self._t0
        roll, pitch = roll_pitch(sens.imu_quat_wxyz)
        nan = math.nan
        self.rows.append((sens.sim_time - self._t0, *asked, *allowed, self.env.drive.wheel_speed(sens), *sens.imu_angvel_body, roll, pitch,
                          *((fix.x, fix.y, fix.sigma_m) if fix is not None else (nan, nan, nan)),
                          truth.root_pos[0], truth.root_pos[1], truth.yaw, truth.actual_vx_body))

    def save(self, path: Path, **meta: Any) -> Path:
        table = np.array(self.rows, float)
        env = self.env
        return fmt.write(path, dict(zip(fmt.COLUMNS, table.T)), {
            "source": "simulation", "rover": env.rover_config().to_dict(), "world": env.cfg.scene_prior,
            "patch_centre_EN": [env.patch.centre_E, env.patch.centre_N], "goal": list(map(float, env.goal)), **meta})
