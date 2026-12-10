"""Gymnasium environment: drive the existing EMBR rover to a goal on real Quail Ridge terrain.

Each episode cuts an 80 m x 80 m patch from the Copernicus grid (embr_twin/data), places the
rover at the patch centre with a random heading, and samples a goal 8-25 m away. The policy
commands body twist (vx, wz) through the upstream velocity controller every 0.2 s.

Probabilistic world (default, `scene_prior="quail_ridge_v0"`): each episode samples a TRUE
world from embr_twin/scene/priors: the DEM plus a correlated height-error field and
micro-roughness, and trees, rocks (some movable) and logs placed by slope and aspect. The
physics runs on the true world. The rover only gets the DEM it was given (belief) and what
its sensors return, so it never knows the exact terrain. `scene_prior=None` gives the plain
DEM with no objects.

Observation (float32, 7 + 49 + 21 = 77), all from SENSORS, never ground truth (P5):
    goal in body frame (x/25, y/25), distance/25 - from wheel odometry fused with a noisy 1 Hz
        GNSS fix (rl/estimator.py); roll, pitch (IMU); forward speed (odometry); yaw rate (gyro);
    7 x 7 BELIEF terrain heights (1 m spacing, body frame) around the odometry pose,
    21 lidar ranges / max range (upstream 2D fan; sees trees, rocks, logs; ground segmented out).
Reward and termination use ground truth; that is the environment's job, not the rover's.
A SafetySupervisor (rl/safety.py) filters every command (`safety=True`).
Reward: progress toward the goal (m) - 0.01 per step - tilt penalty - 0.05 per step pressed
    against an anchored obstacle; +10 on reaching the goal (< 1 m), -10 on tip-over or leaving the patch.

The DEM is a 30 m DSM upsampled to 0.5 m. `roughness_max_m` adds extra SYNTHETIC bumps on top.
"""
from __future__ import annotations

import collections
import math
from dataclasses import asdict, dataclass, replace

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from embr_local_sim.types import DriveCommand

from embr_twin.geo.dem import DEM
from embr_twin.scene.mjcf import scene_xml
from embr_twin.scene.priors import ScenePrior
from embr_twin.rl.estimator import PoseEstimator
from embr_twin.rl.safety import SafetySupervisor
from embr_twin.rover.config import RoverConfig
from embr_twin.sim.terrain_sim import TerrainSim

# "Stuck" (a metric, never seen by the policy): less than this net displacement over this window
# while the goal is not reached. Chosen as ~3x GNSS sigma over 10 s; a DESIGN value, not measured.
STUCK_WINDOW_S = 10.0
STUCK_DISPLACEMENT_M = 0.3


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
    scene_prior: str | None = "quail_ridge_v0"  # None: exact DEM, no objects
    scene_objects: bool = True
    scene_terrain_error: bool = True
    free_corridor_m: float = 6.0
    safety: bool = True
    gnss: bool = True  # False: odometry-only dead reckoning
    gnss_sigma_m: float = 1.0  # used when the scene prior gives none


class QuailRidgeNavEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, config: EnvConfig | None = None, dem: DEM | None = None) -> None:
        super().__init__()
        self.cfg = config or EnvConfig()
        self.dem = dem or DEM.load()
        self.n_lidar = 21
        n_obs = 7 + self.cfg.hmap_n ** 2 + self.n_lidar
        self.obs_layout = {"goal": slice(0, 3), "attitude": slice(3, 5), "motion": slice(5, 7),
                           "heightmap": slice(7, 7 + self.cfg.hmap_n ** 2),
                           "lidar": slice(7 + self.cfg.hmap_n ** 2, n_obs)}
        self.prior = ScenePrior.load(self.cfg.scene_prior) if self.cfg.scene_prior else None
        self.scene = None
        self.supervisor = SafetySupervisor()
        self._spawn = (0.0, 0.0, 0.0)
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
        yaw = float(o.get("yaw", self.np_random.uniform(-math.pi, math.pi)))
        if "goal" in o:
            self.goal = np.asarray(o["goal"], dtype=float)
        else:
            r = self.np_random.uniform(self.cfg.goal_min, self.cfg.goal_max)
            b = self.np_random.uniform(-math.pi, math.pi)
            self.goal = np.array([r * math.cos(b), r * math.sin(b)])
        self.belief = patch
        heat, extra = [], {}
        if self.prior is not None:
            rng = np.random.default_rng(int(self.np_random.integers(1 << 62)))
            self.scene = self.prior.sample(patch, rng, keep_clear=[tuple(self.goal)],
                                           objects=self.cfg.scene_objects and o.get("objects", True),
                                           terrain_error=self.cfg.scene_terrain_error)
            truth = self.scene.truth
            xml = scene_xml(self.scene, tuple(self.goal), self.cfg.free_corridor_m)
            heat = [{"x": h.x, "y": h.y, "z": h.z + 0.02, "peak_c": h.peak_c, "sigma": h.sigma, "kind": "smolder",
                     "buried": h.buried, "reveal_m": 1.0 if h.buried else 0.0, "leak": 0.1 if h.buried else 1.0,
                     "provenance": f"sampled:{self.prior.name}"} for h in self.scene.hotspots]
            if self.scene.rover_scale:
                from embr_local_sim.body import apply_body
                from embr_local_sim.model import RobotParams

                rc = self.rover_config()
                base = {**vars(apply_body(RobotParams(morphology=rc.morphology))), **rc.param_overrides()}
                ts = self.scene.rover_scale.get("torque_scale", 1.0)
                extra["max_wheel_torque"] = base["max_wheel_torque"] * ts
                extra["velocity_kp"] = base["velocity_kp"] * ts
                extra["chassis_mass"] = base["chassis_mass"] * self.scene.rover_scale.get("mass_scale", 1.0)
            if self.scene.ground_friction is not None:
                extra["floor_friction"] = (self.scene.ground_friction, 0.005, 0.0001)
        else:
            self.scene, truth, xml = None, patch, ""
        if self._tsim is None or self.prior is not None or self._tsim.objects_xml:
            self._tsim = TerrainSim(truth, rover=self.rover_config(), seed=int(seed or 0),
                                    settle_s=self.cfg.settle_s, objects_xml=xml, heat=heat, extra_overrides=extra)
        else:
            self._tsim.set_patch(truth)
        if self.scene is not None and self.scene.sensor_noise:
            sm = self._tsim.sim.sensors
            sm.encoder_noise_std = self.scene.sensor_noise.get("encoder_noise_rad", 0.0)
            sm.imu_gyro_noise_std = self.scene.sensor_noise.get("gyro_noise_rad_s", 0.0)
            sm.imu_acc_noise_std = self.scene.sensor_noise.get("accel_noise_m_s2", 0.0)
        self._tsim.reset(0.0, 0.0, yaw)
        self._spawn = (0.0, 0.0, yaw)
        sig = (self.scene.sensor_noise.get("gnss_sigma_m") if self.scene is not None and self.scene.sensor_noise
               else None) or self.cfg.gnss_sigma_m
        self.estimator = PoseEstimator(sig if self.cfg.gnss else None,
                                       rng=np.random.default_rng(int(self.np_random.integers(1 << 62))))
        self.estimator.reset(self._spawn)
        self._pose = self._spawn
        self.supervisor.reset()
        self._last_odom = None
        self.t = 0.0
        gt = self._tsim.sim.snapshot()[0]
        self._prev_dist = self._dist(gt)
        self.patch = patch
        info = {"patch_centre_EN": (patch.centre_E, patch.centre_N), "goal": self.goal.tolist(),
                "roughness_m": patch.roughness_m, "max_patch_slope_deg": patch.max_slope_deg(),
                "scene": self.scene.summary() if self.scene else None}
        self._contact_steps = 0
        self._max_tilt, self._path_len, self._stuck = 0.0, 0.0, False
        self._trail = collections.deque(maxlen=int(round(STUCK_WINDOW_S / self.cfg.action_period_s)) + 1)
        self._trail.append(tuple(gt.root_pos[:2]))
        return self._obs(gt), info

    def step(self, action):
        a = np.clip(np.asarray(action, dtype=float), -1.0, 1.0)
        p = self._tsim.params
        vx, wz = float(a[0]) * p.max_vx, float(a[1]) * p.max_wz
        if self.cfg.safety:
            sens = self._tsim.sim.snapshot()[1]
            roll, pitch = _roll_pitch(sens.imu_quat_wxyz)
            vx, wz = self.supervisor.filter(vx, wz, roll, pitch, sens.lidar_ranges, sens.lidar_angles)
        cmd = DriveCommand(vx, wz, 0.0, "rl")
        gt = self._tsim.sim.run_for(self.cfg.action_period_s, cmd)
        self.t += self.cfg.action_period_s
        d = self._dist(gt)
        reward = (self._prev_dist - d) - 0.01
        self._prev_dist = d
        tilt = max(abs(gt.roll), abs(gt.pitch))
        self._max_tilt = max(self._max_tilt, tilt)
        xy = tuple(gt.root_pos[:2])
        self._path_len += float(np.hypot(xy[0] - self._trail[-1][0], xy[1] - self._trail[-1][1]))
        self._trail.append(xy)
        if (len(self._trail) == self._trail.maxlen and d >= self.cfg.goal_tolerance
                and np.hypot(xy[0] - self._trail[0][0], xy[1] - self._trail[0][1]) < STUCK_DISPLACEMENT_M):
            self._stuck = True
        reward -= 0.5 * max(0.0, tilt - 0.35)
        hits = self._tsim.obstacle_contacts() if self.scene is not None else []
        anchored = [h for h in hits if not self._tsim.is_free(h)]
        if anchored:
            reward -= 0.05
            self._contact_steps += 1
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
        info = {"distance": d, "outcome": outcome, "sim_time": self.t, "obstacle_contacts": hits,
                "contact_steps": self._contact_steps, "safety_interventions": self.supervisor.interventions,
                "odometry_error_m": self._odom_error(gt), "max_tilt_rad": self._max_tilt,
                "path_length_m": self._path_len, "stuck": self._stuck}
        return self._obs(gt), float(reward), terminated, truncated, info

    # ------------------------------------------------------------------------------------
    def _dist(self, gt) -> float:
        return float(math.hypot(self.goal[0] - gt.root_pos[0], self.goal[1] - gt.root_pos[1]))

    def estimated_pose(self, sens=None) -> tuple[float, float, float]:
        """Latest pose estimate (odometry + GNSS). Updated once per observation."""
        return self._pose

    def _odom_error(self, gt) -> float:
        ex, ey, _ = self._pose
        return float(math.hypot(ex - gt.root_pos[0], ey - gt.root_pos[1]))

    def _obs(self, gt) -> np.ndarray:
        sens = self._tsim.sim.snapshot()[1]
        # GNSS is a sensor: its fix is the true position plus noise, generated inside the estimator.
        self._pose = self.estimator.update(sens, self.cfg.action_period_s if self._last_odom is not None else 0.0,
                                           (gt.root_pos[0], gt.root_pos[1]))
        x, y, yaw = self._pose
        roll, pitch = _roll_pitch(sens.imu_quat_wxyz)
        odo = (sens.wheel_odom_x, sens.wheel_odom_y)
        vx = 0.0 if self._last_odom is None else math.hypot(odo[0] - self._last_odom[0],
                                                           odo[1] - self._last_odom[1]) / self.cfg.action_period_s
        self._last_odom = odo
        wz = float(sens.imu_angvel_body[2])
        c, s = math.cos(yaw), math.sin(yaw)
        dx, dy = self.goal[0] - x, self.goal[1] - y
        gx, gy = c * dx + s * dy, -s * dx + c * dy
        gm = self.cfg.goal_max
        wx = x + c * self._hx - s * self._hy
        wy = y + s * self._hx + c * self._hy
        b = self.belief  # what the rover was told, not the true ground
        hm = np.array([b.height_local(a, bb) for a, bb in zip(wx, wy)]) - b.height_local(x, y)
        head = [gx / gm, gy / gm, math.hypot(dx, dy) / gm, roll, pitch, vx, wz]
        lid = np.asarray(sens.lidar_ranges[: self.n_lidar], dtype=float) / max(sens.lidar_max_range, 1e-6)
        if lid.size < self.n_lidar:
            lid = np.pad(lid, (0, self.n_lidar - lid.size), constant_values=1.0)
        return np.clip(np.concatenate([head, hm, lid]), -10, 10).astype(np.float32)

    def rover_config(self) -> RoverConfig:
        rc = RoverConfig.load(self.cfg.rover)
        if self.cfg.rover_overrides:
            rc = rc.with_drivetrain(**self.cfg.rover_overrides)
        if self.cfg.chassis_mass_kg is not None:
            rc = replace(rc, chassis_mass_kg=self.cfg.chassis_mass_kg)
        return rc

    def config_dict(self) -> dict:
        return {**asdict(self.cfg), "rover_resolved": self.rover_config().summary()}


def _roll_pitch(q) -> tuple[float, float]:
    w, x, y, z = q
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    return roll, pitch
