"""Gymnasium environment: drive the existing EMBR rover to a goal on real Quail Ridge terrain.

Each episode cuts an 80 m x 80 m patch from the Copernicus grid (embr_twin/data), places the
rover at the patch centre with a random heading, and samples a goal 8-25 m away. The policy
commands body twist (vx, wz) through the upstream velocity controller every 0.2 s.

Probabilistic world (default, `scene_prior=defaults.PRIOR`): each episode samples a TRUE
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

from embr_local_sim.physics import UiRequest
from embr_local_sim.types import WHEEL_JOINTS

from embr_twin import defaults
from embr_twin.geo.dem import DEM
from embr_twin.scene.mjcf import scene_xml
from embr_twin.scene.priors import ScenePrior
from embr_twin.autonomy.view import MissionView
from embr_twin.control.drive_loop import DriveLoop
from embr_twin.rl.estimator import PoseEstimator
from embr_twin.rl.observation import UNKNOWN_RANGE, ObservationBuilder  # noqa: F401  (UNKNOWN_RANGE: public)
from embr_twin.rl.safety import SafetyInput, SafetySupervisor, scan_fault
from embr_twin.sensors.frames import roll_pitch
from embr_twin.sensors.gnss import GnssReceiver
from embr_twin.sensors.latency import LateSensors
from embr_twin.rover.battery import Battery
from embr_twin.rover.budget import RoverBudget
from embr_twin.rover.config import RoverConfig
from embr_twin.sim import fast_tick
from embr_twin.sim.reset import put_down
from embr_twin.sim.terrain_sim import TerrainSim

# "Stuck" (a metric, never seen by the policy): less than this net displacement over this window
# while the goal is not reached. Chosen as ~3x GNSS sigma over 10 s; a DESIGN value, not measured.
STUCK_WINDOW_S = 10.0
STUCK_DISPLACEMENT_M = 0.3
FAULT_END_S = 2.0  # an autonomous episode ends this long after the supervisor latched a fault
PROBE_X_M = -0.074  # deployed probe tip in the body frame, from the rover model (test_mission checks it)


@dataclass
class EnvConfig:
    task: str = "goal"  # "goal": drive to a point. "mission": no point goal, the mission decides when it is over
    rover: str = defaults.ROVER  # preset name, JSON path, or "budget:<name>" for a new body per episode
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
    settle_s: float = 0.6  # legacy placement only; support placement waits until still (max 3 s)
    placement: str = "support"  # "legacy": the pre-audit reset, for regression comparison
    scene_prior: str | None = defaults.PRIOR  # None: exact DEM, no objects
    terrain: str | None = None  # "cop30" or "hrdem1m"; None: what the scene prior names, else cop30
    scene_objects: bool = True
    scene_terrain_error: bool = True
    free_corridor_m: float = 6.0
    safety: bool = True
    gnss: bool = True  # False: odometry-only dead reckoning
    gnss_sigma_m: float = 1.0  # used when the scene prior gives none
    drive_loop: bool = True  # integral speed loop (control/drive_loop.py); False: upstream P-only loop
    fast_ticks: bool = False  # training: leave out thermal readings (sim/fast_tick.py); same physics
    upstream_ticks: bool = False  # run upstream's own, slower tick; only to test that ours gives the same bits
    obs: str = "v1"  # "v2" appends what the rover remembers (rl/memory.py); its first 77 values equal v1.
    # "correct": actions change the planner's request (rl/observation.py)


class QuailRidgeNavEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, config: EnvConfig | None = None, dem: DEM | None = None) -> None:
        super().__init__()
        self.cfg = config or EnvConfig()
        self.n_lidar = 21
        self.observer = ObservationBuilder(self.cfg.obs, self.cfg.hmap_n, self.cfg.hmap_spacing, self.n_lidar,
                                           self.cfg.goal_max)
        self.obs_layout = self.observer.layout
        self.prior = ScenePrior.load(self.cfg.scene_prior) if self.cfg.scene_prior else None
        self.dem = dem or DEM.load(name=self.cfg.terrain or (self.prior.spec.get("terrain", "cop30") if self.prior else "cop30"))
        self.scene = None
        self._budget = (RoverBudget.load(self.cfg.rover.split(":", 1)[1]) if self.cfg.rover.startswith("budget:")
                        else None)
        self._rover: RoverConfig | None = None  # set per episode; None: the preset in the config
        self.rover_facts: dict | None = None  # what this episode's body is like; logs only, never observed
        self.supervisor = SafetySupervisor()
        self._spawn = (0.0, 0.0, 0.0)
        self.observation_space = spaces.Box(-np.inf, np.inf, shape=(self.observer.size,), dtype=np.float32)
        self.action_space = spaces.Box(-1.0, 1.0, shape=(2,), dtype=np.float32)
        w, s, e, n = self.dem.bounds_EN()
        m = self.cfg.patch_half + 5.0
        self._centre_box = (w + m, s + m, e - m, n - m)
        self._tsim: TerrainSim | None = None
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
        if "prior" in o:  # another world model from this episode on (same terrain)
            self.prior = o["prior"]
        self._draw_rover(o.get("rover"))
        patch = self._sample_patch(o.get("centre"), o.get("roughness"))
        yaw = float(o.get("yaw", self.np_random.uniform(-math.pi, math.pi)))
        if "goal" in o:
            self.goal = np.asarray(o["goal"], dtype=float)
        else:
            r = self.np_random.uniform(self.cfg.goal_min, self.cfg.goal_max)
            b = self.np_random.uniform(-math.pi, math.pi)
            self.goal = np.array([r * math.cos(b), r * math.sin(b)])
        self.belief = patch
        mission = o.get("mission")  # scene/mission_world.py: hot spots inside a search area
        heat, extra = [], {}
        if self.prior is not None:
            rng = np.random.default_rng(int(self.np_random.integers(1 << 62)))
            self.scene = self.prior.sample(patch, rng, keep_clear=[tuple(self.goal)] if mission is None else [],
                                           objects=self.cfg.scene_objects and o.get("objects", True),
                                           terrain_error=self.cfg.scene_terrain_error)
            if mission is not None:
                mission.place(self.scene, rng)
            truth = self.scene.truth
            xml = scene_xml(self.scene, tuple(self.goal), self.cfg.free_corridor_m)
            heat = [{"x": h.x, "y": h.y, "z": h.z + 0.02, "peak_c": h.peak_c, "sigma": h.sigma, "kind": "smolder",
                     "buried": h.buried, "reveal_m": 1.0 if h.buried else 0.0, "leak": 0.1 if h.buried else 1.0,
                     "provenance": f"sampled:{self.prior.name}"} for h in self.scene.hotspots]
            if self.scene.rover_scale and self._rover is None:  # a budget already covers mass and torque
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
        if self._tsim is None or self.prior is not None or self._rover is not None or self._tsim.objects_xml:
            self._tsim = TerrainSim(truth, rover=self.rover_config(), seed=int(seed or 0),
                                    settle_s=self.cfg.settle_s, placement=self.cfg.placement,
                                    drive_loop=self.cfg.drive_loop, objects_xml=xml, heat=heat, extra_overrides=extra)
        else:
            self._tsim.set_patch(truth)
        if self.scene is not None and self.scene.extra_resistance:
            self._tsim.add_resistance(self.scene.extra_resistance)
        if self.cfg.fast_ticks and self.cfg.task != "goal":
            raise ValueError("fast_ticks has no thermal readings; use it for goal driving only")
        if not self.cfg.upstream_ticks:
            fast_tick.enable(self._tsim.sim, thermal=not self.cfg.fast_ticks)
        if self.scene is not None and self.scene.sensor_noise:
            sm = self._tsim.sim.sensors
            sm.encoder_noise_std = self.scene.sensor_noise.get("encoder_noise_rad", 0.0)
            sm.imu_gyro_noise_std = self.scene.sensor_noise.get("gyro_noise_rad_s", 0.0)
            sm.imu_acc_noise_std = self.scene.sensor_noise.get("accel_noise_m_s2", 0.0)
        self.estimator = PoseEstimator()

        x0, y0 = o.get("start", (0.0, 0.0))  # the rover need not start in the middle of the patch

        def put(x, y):
            x, y = x + x0, y + y0
            self._spawn = (x, y, yaw)
            self.estimator.reset(self._spawn)  # surveyed start pose; settling motion comes from the sensors
            self._tsim.reset(x, y, yaw, on_tick=self.estimator.predict)
            return self._tsim.start_report

        self.start, _ = put_down(put, yaw)
        sig = (self.scene.sensor_noise.get("gnss_sigma_m") if self.scene is not None and self.scene.sensor_noise
               else None) or self.cfg.gnss_sigma_m
        noise = self.scene.sensor_noise if self.scene is not None else {}
        self.gnss = GnssReceiver(sig, rng=np.random.default_rng(int(self.np_random.integers(1 << 62))), 
                                 drift_s=noise.get("gnss_drift_s", 0.0), late_s=noise.get("gnss_delay_s", 0.0))
        self.gnss.outage = not self.cfg.gnss
        self._late_sensors = LateSensors(self._tsim.params.control_hz, noise.get("lidar_delay_s", 0.0), noise.get("imu_delay_s", 0.0))
        self._sens = self._late_sensors.deliver(self._tsim.sim.snapshot()[1])
        self.battery = None
        if self.scene is not None and self.scene.battery:
            gears = self.rover_config().drivetrain
            self.battery = Battery(**self.scene.battery, gear_efficiency=gears.gear_efficiency if gears else 1.0)
        self.gnss.start(self._sens.sim_time)
        self._fix, self._odom_total, self._over = None, 0.0, False
        self.drive = DriveLoop(self._tsim.params)
        self.supervisor.reset()
        self.t = 0.0
        self.last_applied = (0.0, 0.0)
        self._request = (0.0, 0.0)
        ticks = int(round(noise.get("command_delay_s", 0.0) * self._tsim.params.control_hz))
        self._late = collections.deque([(0.0, 0.0)] * ticks)  # requests on their way to the drive
        self.on_tick = []  # callbacks (sensors, truth, request, applied) for recorders; cleared per episode
        self.observer.reset()
        gt = self._tsim.sim.snapshot()[0]
        self._prev_dist = self._dist(gt)
        self.patch = patch
        info = {"patch_centre_EN": (patch.centre_E, patch.centre_N), "goal": self.goal.tolist(),
                "roughness_m": patch.roughness_m, "max_patch_slope_deg": patch.max_slope_deg(),
                "scene": self.scene.summary() if self.scene else None, "start": self.start.to_dict(), "rover": self.rover_facts}
        self._contact_steps = self._contact_run = self._contact_longest = 0
        self._asking_s = 0.0
        self._max_tilt, self._path_len, self._stuck = 0.0, 0.0, False
        self._trail = collections.deque(maxlen=int(round(STUCK_WINDOW_S / self.cfg.action_period_s)) + 1)
        self._trail.append(tuple(gt.root_pos[:2]))
        return self._obs(gt), info

    def _advance(self, vx: float, wz: float, source: str):
        """Run one action period. Safety, the speed loop and the estimator run every control tick."""
        sim, p = self._tsim.sim, self._tsim.params
        dt, acted, hits = 1.0 / p.control_hz, False, set()
        for _ in range(int(round(self.cfg.action_period_s * p.control_hz))):
            sens = self._sens
            ax, aw = asked = self._delayed(vx, wz)
            if self.cfg.safety:
                ax, aw = self.supervisor.filter(ax, aw, SafetyInput.from_sensors(sens, self.estimator.forward_m),
                                                manual=source == "manual")
                acted |= not (math.isclose(ax, asked[0]) and math.isclose(aw, asked[1]))
            allowed = ax, aw
            if self.cfg.drive_loop:
                ax, aw = self.drive.step(ax, aw, sens, dt)
            else:
                self.drive.reset()
            self._tsim.drive(ax, aw, self.drive.counter, source=source)
            gt = sim.step_control_tick()
            self._sens = self._late_sensors.deliver(sim.snapshot()[1])
            if self.battery is not None:
                self.battery.drain(((gt.applied_torque[k], gt.joint_vel[k]) for k in WHEEL_JOINTS), dt)
            self.estimator.predict(self._sens)
            self._odom_total += abs(self.estimator.forward_m)
            fix = self.gnss.sample(gt.sim_time, gt.root_pos[:2])
            if fix is not None:
                self._fix = fix
                self.estimator.correct(fix)
            for cb in self.on_tick:
                cb(self._sens, gt, (vx, wz), allowed, fix)
            if self.scene is not None:
                hits.update(self._tsim.obstacle_contacts())
        self.supervisor.interventions += acted
        self.last_applied = (ax, aw)
        return gt, sorted(hits)

    def _delayed(self, vx: float, wz: float) -> tuple[float, float]:
        """Computing, network and motor controller take time; safety acts on what arrives."""
        self._late.append((vx, wz))
        return self._late.popleft()

    @property
    def over(self) -> bool:
        return self._over

    def coast(self) -> np.ndarray:
        """Zero demand for one action period without touching the episode record (after it is over, or while nobody
        has authority, or in an emergency stop). The speed loop keeps holding the rover: DESIGN, a stop with the drives
        powered. Dropping it let the rover roll back 0.6 m in 10 s on 20 degrees. If the real emergency stop cuts the
        motor power, the rover needs a brake; ask the electrical team."""
        self._request = (0.0, 0.0)
        gt, _ = self._advance(0.0, 0.0, "hold")
        return self._obs(gt)

    def request_probe(self, command: str) -> None:
        """Ask the upstream probe machine to "deploy" or "stow". Deploying needs a rover that stands still."""
        if command not in ("deploy", "stow"):
            raise ValueError(f"unknown probe command {command!r}")
        if command == "deploy" and (abs(self.estimator.v) > 0.05 or self.supervisor.fault):
            return
        self._tsim.sim.enqueue(UiRequest(kind=f"probe_{command}"))

    def step(self, action, source: str = "auto"):
        if self._over:
            raise RuntimeError("episode is over; call reset() (use coast() to keep the physics running)")
        a = np.asarray(action, dtype=float)
        a = self._request = self.observer.request(a if np.isfinite(a).all() else np.zeros(2))
        gt, hits = self._advance(float(a[0]) * self._tsim.request_max_vx, float(a[1]) * self._tsim.request_max_wz, source)
        self.t += self.cfg.action_period_s
        d = self._dist(gt)
        reward = (self._prev_dist - d) - 0.01
        self._prev_dist = d
        tilt = max(abs(gt.roll), abs(gt.pitch))
        self._max_tilt = max(self._max_tilt, tilt)
        xy = tuple(gt.root_pos[:2])
        self._path_len += float(np.hypot(xy[0] - self._trail[-1][0], xy[1] - self._trail[-1][1]))
        self._trail.append(xy)
        # A mission also stops on purpose, to look and to probe, so only time spent asking to drive counts there.
        self._asking_s = self._asking_s + self.cfg.action_period_s if a[0] != 0.0 else 0.0
        busy = self._asking_s >= STUCK_WINDOW_S if self.cfg.task == "mission" else d >= self.cfg.goal_tolerance
        if (len(self._trail) == self._trail.maxlen and busy
                and np.hypot(xy[0] - self._trail[0][0], xy[1] - self._trail[0][1]) < STUCK_DISPLACEMENT_M):
            self._stuck = True
        reward -= 0.5 * max(0.0, tilt - 0.35)
        anchored = [h for h in hits if not self._tsim.is_free(h)]
        self._contact_run = self._contact_run + 1 if anchored else 0
        self._contact_longest = max(self._contact_longest, self._contact_run)
        if anchored:
            reward -= 0.05
            self._contact_steps += 1
        x, y, _ = gt.root_pos
        lim = self.cfg.patch_half - 1.5
        terminated, outcome = False, None
        if not self.start.valid:
            terminated, outcome = True, "invalid_start"
        elif not self._tsim.sim.finite():
            terminated, outcome = True, "nonfinite"
            reward -= 10.0
        elif d < self.cfg.goal_tolerance and self.cfg.task == "goal":
            terminated, outcome = True, "success"
            reward += 10.0
        elif tilt > self.cfg.tip_limit_rad:
            terminated, outcome = True, "tipped"
            reward -= 10.0
        elif abs(x) > lim or abs(y) > lim:
            terminated, outcome = True, "left_patch"
            reward -= 10.0
        elif self.supervisor.fault and self._sens.sim_time - self.supervisor.fault_time >= FAULT_END_S:
            terminated, outcome = True, "fault_stop"
            reward -= 5.0
        elif self.battery is not None and self.battery.empty:
            terminated, outcome = True, "battery_empty"
            reward -= 5.0
        truncated = (not terminated) and self.t >= self.cfg.max_episode_s
        if truncated:
            outcome = "timeout"
        self._over = terminated or truncated
        obs = self._obs(gt)
        info = {"distance": d, "outcome": outcome, "sim_time": self.t, "obstacle_contacts": hits,
                "contact_steps": self._contact_steps, "safety_interventions": self.supervisor.interventions,
                "odometry_error_m": self._odom_error(gt), "max_tilt_rad": self._max_tilt,
                "path_length_m": self._path_len, "stuck": self._stuck, "safety_reason": self.supervisor.reason,
                "safety_fault": self.supervisor.fault, "true_speed_m_s": gt.actual_vx_body,
                "energy_wh": None if self.battery is None else self.battery.used_wh}
        return obs, float(reward), terminated, truncated, info

    # ------------------------------------------------------------------------------------
    def _dist(self, gt) -> float:
        return float(math.hypot(self.goal[0] - gt.root_pos[0], self.goal[1] - gt.root_pos[1]))

    def estimated_pose(self, sens=None) -> tuple[float, float, float]:
        """Latest pose estimate (wheels + gyro + GNSS), updated every control tick."""
        return self.estimator.pose

    def _odom_error(self, gt) -> float:
        ex, ey, _ = self.estimator.pose
        return float(math.hypot(ex - gt.root_pos[0], ey - gt.root_pos[1]))

    def lidar_fault(self) -> str | None:
        q = self._sens
        return scan_fault(q.lidar_ranges, q.lidar_angles, q.lidar_stamp_sim, q.sim_time, q.lidar_valid,
                          q.lidar_max_range, self.n_lidar, self.supervisor.max_scan_age_s)

    def view(self) -> MissionView:
        """What autonomy may know right now. Copies only; no simulator objects."""
        q, e = self._sens, self.estimator
        roll, pitch = roll_pitch(q.imu_quat_wxyz)
        ok = self.lidar_fault() is None
        return MissionView(
            t=q.sim_time, x=e.x, y=e.y, yaw=e.yaw, pose_sigma_m=e.sigma_m, roll=roll, pitch=pitch, speed=e.v,
            yaw_rate=float(q.imu_angvel_body[2]), odom_total_m=self._odom_total, odom_x=e.odom_x, odom_y=e.odom_y,
            gnss_fix=self._fix, probe_x=PROBE_X_M, thermal_range_m=self._thermal_ranges(q, ok),
            lidar_ranges=np.array(q.lidar_ranges if ok else [], float),
            lidar_angles=np.array(q.lidar_angles if ok else [], float), lidar_valid=ok,
            lidar_max_range=q.lidar_max_range, thermal_c=np.array(q.thermal_c, float),
            thermal_angles=np.array(q.thermal_angles, float), ambient_c=q.ambient_c, probe_state=q.probe_state,
            probe_c=q.probe_c, probe_valid=bool(q.probe_valid), prior_map=self.belief,
            goal=(float(self.goal[0]), float(self.goal[1])), safety_reason=self.supervisor.reason,
            safety_fault=self.supervisor.fault, max_vx=self._tsim.request_max_vx, max_wz=self._tsim.request_max_wz,
            battery_left=None if self.battery is None else self.battery.left)

    def _thermal_ranges(self, q, ok: bool) -> np.ndarray:
        """Where the upstream thermal sensor samples each bin: a fixed range, or the lidar hit before it."""
        a = np.asarray(q.thermal_angles, float)
        r = np.full(a.shape, self._tsim.params.thermal_sample_range)
        if ok and len(q.lidar_angles):
            k = np.abs(np.asarray(q.lidar_angles)[None, :] - a[:, None]).argmin(1)
            r = np.minimum(r, np.asarray(q.lidar_ranges, float)[k])
        return r

    def _obs(self, gt=None) -> np.ndarray:
        return self.observer.build(self.view(), self._request)

    def _draw_rover(self, given: RoverConfig | None) -> None:
        """The body of this episode: given by the caller, or a new consistent draw from a budget."""
        if given is not None:
            self._rover, self.rover_facts = given, None
        elif self._budget is not None:
            d = self._budget.sample(np.random.default_rng(int(self.np_random.integers(1 << 62))), "episode")
            self._rover, self.rover_facts = d.config, {k: v for k, v in d.facts.items() if not k.startswith("part_")}

    def rover_config(self) -> RoverConfig:
        rc = getattr(self, "_rover", None)
        if rc is None:
            rc = (RoverBudget.load(self.cfg.rover.split(":", 1)[1]).nominal().config
                  if self.cfg.rover.startswith("budget:") else RoverConfig.load(self.cfg.rover))
        if self.cfg.rover_overrides:
            rc = rc.with_drivetrain(**self.cfg.rover_overrides)
        if self.cfg.chassis_mass_kg is not None:
            rc = replace(rc, chassis_mass_kg=self.cfg.chassis_mass_kg)
        return rc

    def config_dict(self) -> dict:
        return {**asdict(self.cfg), "rover_resolved": self.rover_config().summary()}
