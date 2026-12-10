"""Gymnasium environment: drive the existing EMBR rover to a goal on real Quail Ridge terrain.

Each episode cuts an 80 m x 80 m patch from the Copernicus grid (embr_twin/data), places the
rover at the patch centre with a random heading, and samples a goal 8-25 m away. The policy
commands body twist (vx, wz) through the upstream velocity controller every 0.2 s.

Observation (float32, 56):
    goal in body frame (x/25, y/25), distance/25, roll, pitch, body vx, yaw rate,
    7 x 7 terrain heights (1 m spacing, rotated into the body frame) minus the rover's height.
Reward: progress toward the goal (m) - 0.01 per step - tilt penalty;
    +10 on reaching the goal (< 1 m), -10 on tip-over or leaving the patch.

The terrain is a 30 m DSM upsampled to 0.5 m, so slopes are real but small-scale roughness
is not. `roughness_m` adds SYNTHETIC bumps for domain randomisation; keep it at 0 for
evaluations you report as "real terrain".
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from embr_local_sim.types import DriveCommand

from embr_twin.geo.dem import DEM
from embr_twin.rover.config import RoverConfig
from embr_twin.sim.terrain_sim import TerrainSim


@dataclass
class EnvConfig:
    rover: str = "upstream_default"  # preset name or JSON path (embr_twin/rover/presets)
    rover_overrides: dict | None = None  # drivetrain fields, e.g. {"gear_ratio": 35.0}
    chassis_mass_kg: float | None = None  # overrides the preset's chassis mass
    patch_half: float = 40.0
    patch_spacing: float = 0.5
    goal_min: float = 8.0
    goal_max: float = 25.0
    goal_tolerance: float = 1.0
    action_period_s: float = 0.2
    max_episode_s: float = 150.0
    tip_limit_rad: float = 0.9
    roughness_max_m: float = 0.0
    max_patch_slope_deg: float = 35.0
    hmap_n: int = 7
    hmap_spacing: float = 1.0
    settle_s: float = 0.6


class QuailRidgeNavEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, config: EnvConfig | None = None, dem: DEM | None = None) -> None:
        super().__init__()
        self.cfg = config or EnvConfig()
        self.dem = dem or DEM.load()
        n_obs = 7 + self.cfg.hmap_n ** 2
        self.observation_space = spaces.Box(-np.inf, np.inf, shape=(n_obs,), dtype=np.float32)
        self.action_space = spaces.Box(-1.0, 1.0, shape=(2,), dtype=np.float32)
        w, s, e, n = self.dem.bounds_EN()
        m = self.cfg.patch_half + 5.0
        self._centre_box = (w + m, s + m, e - m, n - m)
        self._tsim: TerrainSim | None = None
        k = (self.cfg.hmap_n - 1) / 2
        g = (np.arange(self.cfg.hmap_n) - k) * self.cfg.hmap_spacing
        self._hx, self._hy = [a.ravel() for a in np.meshgrid(g, g)]
        self.goal = np.zeros(2)
        self.t = 0.0

    # ------------------------------------------------------------------------------------
    def _sample_patch(self, centre=None, roughness=None):
        cfg = self.cfg
        for _ in range(50):
            if centre is None:
                w, s, e, n = self._centre_box
                cE, cN = self.np_random.uniform(w, e), self.np_random.uniform(s, n)
            else:
                cE, cN = centre
            rough = cfg.roughness_max_m * self.np_random.uniform() if roughness is None else roughness
            p = self.dem.patch(cE, cN, cfg.patch_half, cfg.patch_spacing, rough,
                               np.random.default_rng(int(self.np_random.integers(1 << 31))))
            if centre is not None or p.max_slope_deg() <= cfg.max_patch_slope_deg:
                return p
        return p

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        o = options or {}
        patch = self._sample_patch(o.get("centre"), o.get("roughness"))
        if self._tsim is None:
            self._tsim = TerrainSim(patch, rover=self.rover_config(), seed=int(seed or 0),
                                    settle_s=self.cfg.settle_s)
        else:
            self._tsim.set_patch(patch)
        yaw = float(o.get("yaw", self.np_random.uniform(-math.pi, math.pi)))
        if "goal" in o:
            self.goal = np.asarray(o["goal"], dtype=float)
        else:
            r = self.np_random.uniform(self.cfg.goal_min, self.cfg.goal_max)
            b = self.np_random.uniform(-math.pi, math.pi)
            self.goal = np.array([r * math.cos(b), r * math.sin(b)])
        self._tsim.reset(0.0, 0.0, yaw)
        self.t = 0.0
        gt = self._tsim.sim.snapshot()[0]
        self._prev_dist = self._dist(gt)
        self.patch = patch
        info = {"patch_centre_EN": (patch.centre_E, patch.centre_N), "goal": self.goal.tolist(),
                "roughness_m": patch.roughness_m, "max_patch_slope_deg": patch.max_slope_deg()}
        return self._obs(gt), info

    def step(self, action):
        a = np.clip(np.asarray(action, dtype=float), -1.0, 1.0)
        p = self._tsim.params
        cmd = DriveCommand(float(a[0]) * p.max_vx, float(a[1]) * p.max_wz, 0.0, "rl")
        gt = self._tsim.sim.run_for(self.cfg.action_period_s, cmd)
        self.t += self.cfg.action_period_s
        d = self._dist(gt)
        reward = (self._prev_dist - d) - 0.01
        self._prev_dist = d
        tilt = max(abs(gt.roll), abs(gt.pitch))
        reward -= 0.5 * max(0.0, tilt - 0.35)
        x, y, _ = gt.root_pos
        lim = self.cfg.patch_half - 1.5
        terminated, outcome = False, None
        if not self._tsim.sim.finite():
            terminated, outcome = True, "nonfinite"
            reward -= 10.0
        elif d < self.cfg.goal_tolerance:
            terminated, outcome = True, "success"
            reward += 10.0
        elif tilt > self.cfg.tip_limit_rad:
            terminated, outcome = True, "tipped"
            reward -= 10.0
        elif abs(x) > lim or abs(y) > lim:
            terminated, outcome = True, "left_patch"
            reward -= 10.0
        truncated = (not terminated) and self.t >= self.cfg.max_episode_s
        if truncated:
            outcome = "timeout"
        info = {"distance": d, "outcome": outcome, "sim_time": self.t}
        return self._obs(gt), float(reward), terminated, truncated, info

    # ------------------------------------------------------------------------------------
    def _dist(self, gt) -> float:
        return float(math.hypot(self.goal[0] - gt.root_pos[0], self.goal[1] - gt.root_pos[1]))

    def _obs(self, gt) -> np.ndarray:
        x, y, z = gt.root_pos
        c, s = math.cos(gt.yaw), math.sin(gt.yaw)
        dx, dy = self.goal[0] - x, self.goal[1] - y
        gx, gy = c * dx + s * dy, -s * dx + c * dy
        gm = self.cfg.goal_max
        wx = x + c * self._hx - s * self._hy
        wy = y + s * self._hx + c * self._hy
        patch = self._tsim.patch
        hm = np.array([patch.height_local(a, b) for a, b in zip(wx, wy)]) - (z - self._tsim.params.spawn_height())
        head = [gx / gm, gy / gm, math.hypot(dx, dy) / gm, gt.roll, gt.pitch, gt.actual_vx_body, gt.actual_wz]
        return np.clip(np.concatenate([head, hm]), -10, 10).astype(np.float32)

    def rover_config(self) -> RoverConfig:
        rc = RoverConfig.load(self.cfg.rover)
        if self.cfg.rover_overrides:
            rc = rc.with_drivetrain(**self.cfg.rover_overrides)
        if self.cfg.chassis_mass_kg is not None:
            rc = replace(rc, chassis_mass_kg=self.cfg.chassis_mass_kg)
        return rc

    def config_dict(self) -> dict:
        return {**asdict(self.cfg), "rover_resolved": self.rover_config().summary()}
