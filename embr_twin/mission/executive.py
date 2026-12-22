"""Search mission: look for heat, inspect it, register it once, come home.

    PREFLIGHT -> SET_HOME -> SEARCH -> CONFIRM -> APPROACH -> INSPECT -> REGISTER -> STOW -> RESUME
                                ^------------------------------------------------------------|
    SEARCH -> RETURN -> HOME_CHECK -> COMPLETE        any state -> FAULT or RETURN_FAILED (stopped)

Input is a MissionView plus a MissionOrder (what an operator declares before the start). The number,
place and strength of the hot spots are never given. Every transition is logged with its reason.

The probe sits under the chassis, so inspecting means driving over the spot and stopping with the
probe above it. While the probe is out the safety supervisor refuses all motion.

Thermal readings are temperatures at a known sample range along each bin (the upstream sensor
model). A real camera gives a bearing only, so the range step has to be replaced before field use.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from embr_twin.autonomy.planner import TURN_RATE, LocalPlanner
from embr_twin.mission.coverage import Coverage
from embr_twin.mission.targets import JOIN_M, REJOIN_M, Candidate, Registry

WARM_C = 8.0  # above ambient: start a candidate (DESIGN; a buried ember leaks only a tenth of its heat)
CONFIRM_PROBE_C = 70.0  # upstream mission's sample threshold, read at the ground by the probe
DWELL_S = 0.4  # upstream dwell
MAX_TRIES = 4
STANDOFF_M = 3.1  # start of the final straight: just outside the thermal sample range
NEW_SIGHTING_S = 15.0  # seeing a registered spot again within this time is the same encounter
TERMINAL = ("COMPLETE", "FAULT", "RETURN_FAILED")


@dataclass(frozen=True)
class MissionOrder:
    """Operator inputs, fixed before the start."""

    mission_id: str
    area: tuple[float, float, float, float]  # x0, y0, x1, y1 in the local frame
    time_budget_s: float = 1500.0  # stands in for energy: no battery model exists, so none is claimed
    home: tuple[float, float] | None = None  # None: where the rover starts
    home_tolerance_m: float = 0.6  # on the estimate
    min_spacing_m: float = 3.5  # spots closer than this may be reported as one: a metre-class fix cannot split them
    registry_path: Path | None = None


class SearchMission:
    name = "mission"

    def __init__(self, order: MissionOrder) -> None:
        self.order = order
        self.reset()

    def reset(self) -> None:
        self.planner = LocalPlanner(arrive_m=0.5)
        self.coverage = Coverage(self.order.area)
        self.registry = Registry(self.order.mission_id, self.order.registry_path, self.order.min_spacing_m)
        self.state, self.log, self.t0 = "PREFLIGHT", [], None
        self.probe_command: str | None = None
        self.cands: list[Candidate] = []
        self.active: Candidate | None = None
        self.unconfirmed: list[dict] = []
        self.rejected: list[dict] = []  # duplicates: a registered spot met again
        self._next_track = 1 + len(self.registry.records)
        self.home = self.order.home
        self.viewpoint, self.reason, self._entered, self._last_t, self._home_rounds = None, None, 0.0, None, 0
        self._still_since, self._reading, self._standoff, self._blocked_since = None, None, None, None

    # ---- bookkeeping -----------------------------------------------------------------------
    @property
    def done(self) -> bool:
        return self.state in TERMINAL

    @property
    def status(self) -> str:
        return self.state

    @property
    def recoveries(self) -> int:
        return self.planner.recoveries

    def _go(self, v, state: str, reason: str) -> tuple[float, float]:
        self.log.append({"id": len(self.log), "t": round(v.t, 2), "from": self.state, "to": state, "reason": reason,
                         "x": round(v.x, 2), "y": round(v.y, 2), "sigma_m": round(v.pose_sigma_m, 2),
                         "track": self.active.track if self.active else None, "seen": round(self.coverage.fraction, 3)})
        self.state, self._entered, self._still_since, self.reason = state, v.t, None, reason
        return 0.0, 0.0

    def _to_map(self, v, p) -> tuple[float, float]:
        return p[0] + v.x - v.odom_x, p[1] + v.y - v.odom_y

    def _to_odom(self, v, p) -> tuple[float, float]:
        return p[0] - v.x + v.odom_x, p[1] - v.y + v.odom_y

    def _stopped(self, v, dwell: float) -> bool:
        if abs(v.speed) > 0.03 or abs(v.yaw_rate) > 0.08:
            self._still_since = None
            return False
        self._still_since = v.t if self._still_since is None else self._still_since
        return v.t - self._still_since >= dwell

    def _return_time(self, v) -> float:
        """Assumed time to get home: detour factor 1.6 at 0.2 m/s, plus a minute."""
        return 1.6 * math.hypot(self.home[0] - v.x, self.home[1] - v.y) / 0.2 + 60.0

    # ---- sensing ---------------------------------------------------------------------------
    def _sense(self, v) -> None:
        if not v.lidar_valid or not np.isfinite(v.thermal_c).all():
            return  # no scan, no known sample point: this is not evidence of "cold"
        r = v.thermal_range_m
        ang = v.yaw + v.thermal_angles
        # sample points on the ground plane: the bins tilt with the body
        c, s = r * np.cos(v.pitch), np.stack([np.cos(ang), np.sin(ang)], 1)
        pts = np.array([v.odom_x, v.odom_y]) + s * c[:, None]
        self.coverage.observe(pts + np.array([v.x - v.odom_x, v.y - v.odom_y]))
        x0, y0, x1, y1 = self.order.area
        for (px, py), temp in zip(pts, v.thermal_c):
            e = float(temp - v.ambient_c)
            if e < 1.0:
                continue
            mx, my = self._to_map(v, (float(px), float(py)))
            near = [(d, i) for i, k in enumerate(self.cands) if (d := self._gap(v, k, px, py, mx, my)) is not None]
            if near:
                k = self.cands[min(near)[1]]
            elif e >= WARM_C and x0 - 0.5 <= mx <= x1 + 0.5 and y0 - 0.5 <= my <= y1 + 0.5:
                k = Candidate(self._next_track, v.t, last_hot_t=v.t)
                self.cands.append(k)
                self._next_track += 1
            else:
                continue
            if e >= WARM_C and k is self.active:
                self._look = (v.t, v.odom_total_m, v.yaw)
            k.add(v.t, float(px), float(py), e, (v.x - v.odom_x, v.y - v.odom_y), e >= WARM_C)

    @staticmethod
    def _gap(v, k: Candidate, px, py, mx, my) -> float | None:
        """Distance of a reading to a candidate if it can belong to it."""
        if v.t - k.last_hot_t <= 4.0:
            d = math.hypot(k.peak[0] - px, k.peak[1] - py)
            return d if d < JOIN_M else None
        d = math.hypot(k.map_xy[0] - mx, k.map_xy[1] - my)
        return d if d < REJOIN_M else None

    def _sort_candidates(self, v) -> None:
        """Candidates that are a registered or already given-up spot never become the active one."""
        for k in list(self.cands):
            if k is self.active:
                continue
            m = k.map_xy
            rec = self.registry.match(*m, v.pose_sigma_m, k.t0)
            if rec is not None:
                if v.t - k.last_hot_t < 1.5:
                    continue  # still in view: decide once, after the encounter
                self._repeat(v, rec, k, m)
                self.cands.remove(k)
            else:
                u = next((u for u in self.unconfirmed if math.hypot(u["x"] - m[0], u["y"] - m[1]) < 1.7), None)
                if u is not None and v.t - k.last_hot_t >= 1.5:
                    u["x"], u["y"] = m  # a newer look at a spot that was given up; the second pass uses it
                    self.cands.remove(k)

    def _repeat(self, v, rec, k, m) -> None:
        """A registered spot met again. Within the same encounter it is not news."""
        if k.t0 - rec.last_seen_t >= NEW_SIGHTING_S:
            rec.sightings += 1
            self.rejected.append({"t": round(v.t, 2), "record": rec.key, "x": m[0], "y": m[1],
                                  "peak_c": round(k.max_c + v.ambient_c, 1), "track": k.track})
        rec.last_seen_t = max(rec.last_seen_t, k.last_hot_t)

    # ---- main ------------------------------------------------------------------------------
    def act(self, v) -> tuple[float, float]:
        self.probe_command = None
        if self.t0 is None:
            self.t0 = v.t
        if self.done:
            return 0.0, 0.0
        if self._last_t is not None and v.t - self._last_t > 1.0 and self.state not in ("PREFLIGHT", "SET_HOME"):
            # Someone else had control. Autonomy was re-selected explicitly (the authority never does
            # it on its own); drop local plans and continue from the pose we have now.
            self.planner = LocalPlanner(arrive_m=0.5)
            self.viewpoint = self._standoff = self.active = None
            self.cands.clear()
            self._go(v, "STOW", "control handed back")
        self._last_t = v.t
        if v.safety_fault:
            return self._go(v, "FAULT", f"safety: {v.safety_fault}")
        if v.probe_state == "FAULT":
            return self._go(v, "FAULT", "probe fault; not safe to drive with the probe out")
        if self.state not in ("PREFLIGHT", "SET_HOME"):
            self._sense(v)
            self._sort_candidates(v)
        return getattr(self, "_" + self.state.lower())(v)

    def _preflight(self, v):
        lim, (x0, y0, x1, y1) = v.prior_map.half_size - 3.0, self.order.area
        bad = ("search area leaves the map" if max(-x0, -y0, x1, y1) > lim else
               "no lidar" if not v.lidar_valid else "probe not stowed" if v.probe_state != "STOWED" else
               "position unknown" if v.pose_sigma_m > 1.0 else None)
        if bad is None:
            return self._go(v, "SET_HOME", "checks passed")
        return self._go(v, "FAULT", f"preflight: {bad}") if v.t - self._entered_or(v) > 5.0 else (0.0, 0.0)

    def _entered_or(self, v) -> float:
        return max(self._entered, self.t0)

    def _set_home(self, v):
        self.home = self.home or (v.x, v.y)
        return self._go(v, "SEARCH", f"home at {self.home[0]:.2f}, {self.home[1]:.2f}")

    def _reserve_hit(self, v) -> bool:
        return self.order.time_budget_s - (v.t - self.t0) < self._return_time(v)

    def _search(self, v):
        if self._reserve_hit(v):
            return self._go(v, "RETURN", "time reserve reached, search incomplete")
        ready = [k for k in self.cands if self.registry.match(*k.map_xy, v.pose_sigma_m, k.t0) is None
                 and not any(math.hypot(u["x"] - k.map_xy[0], u["y"] - k.map_xy[1]) < 1.7 for u in self.unconfirmed)]
        if ready:
            self.active = min(ready, key=lambda k: math.hypot(k.map_xy[0] - v.x, k.map_xy[1] - v.y))
            self._look = (v.t, v.odom_total_m, v.yaw)
            return self._go(v, "CONFIRM", f"{self.active.max_c + v.ambient_c:.0f} C seen")
        p = self.planner
        p.arrive_m = 0.5
        if self.viewpoint is not None:
            late = v.t - self._vp_t > 30.0 + 8.0 * self._vp_d
            if p.status == "arrived" and self.viewpoint == p.goal:
                self.viewpoint = None
            elif late or (p.status == "no_route" and v.t - self._vp_t > 5.0):
                self.coverage.defer(self.viewpoint, "too slow" if late else "no route")
                self.viewpoint = None
        if self.viewpoint is None:
            cost = p.cost_map(v)
            reach = float(np.max(v.thermal_range_m)) if len(v.thermal_range_m) else 0.0
            self.viewpoint = self.coverage.next_viewpoint(v.x, v.y, v.yaw, reach, lambda q: np.isfinite(cost[p._ij(*q)]))
            if self.viewpoint is None and self._second_pass(v):
                return self._go(v, "APPROACH", "second attempt at a spot that was given up")
            if self.viewpoint is None:
                return self._go(v, "RETURN", f"nothing left worth a visit, {100 * self.coverage.fraction:.0f}% seen")
            self._vp_t, self._vp_d = v.t, math.hypot(self.viewpoint[0] - v.x, self.viewpoint[1] - v.y)
        return p.act(v, self.viewpoint)

    def _second_pass(self, v) -> bool:
        """The area is searched and time is left: try the spots that were given up once more."""
        left = [u for u in self.unconfirmed if u["retry_left"]]
        if not left:
            return False
        u = min(left, key=lambda q: math.hypot(q["x"] - v.x, q["y"] - v.y))
        self.unconfirmed.remove(u)
        self.active = Candidate(u["track"], u["t"], [(*self._to_odom(v, (u["x"], u["y"])), u["peak_c"] - v.ambient_c)],
                                last_hot_t=v.t - 60.0, map_xy=(u["x"], u["y"]), max_c=u["peak_c"] - v.ambient_c, second_pass=True)
        self.cands.append(self.active)
        self._standoff, self._look = None, (v.t - 60.0, -1e9, v.yaw)
        return True

    def _confirm(self, v):
        """Keep moving slowly until the spot has crossed the sensor arc, so it is seen from several
        positions, then stop and decide."""
        k = self.active
        cx, cy = k.centre()
        rng = math.hypot(cx - v.odom_x, cy - v.odom_y)
        if v.t - k.last_hot_t > 4.0:  # met earlier, not in view now
            self._standoff = None
            return self._go(v, "APPROACH", "seen earlier")
        if v.t - self._entered > 6.0 or rng < 1.9 or v.t - k.last_hot_t > 0.5 or v.safety_reason == "obstacle_ahead":
            if not self._stopped(v, 0.4):
                return 0.0, 0.0
            hot = sum(s[2] >= WARM_C for s in k.samples)
            if hot < 3:
                self.cands.remove(k)
                self.active = None
                return self._go(v, "SEARCH", "not repeatable, dropped")
            self._standoff = None
            return self._go(v, "APPROACH", f"{hot} warm readings")
        err = self._bearing(v, (cx, cy))
        return 0.6, max(-1.0, min(1.0, 1.0 * err / v.max_wz)) if abs(err) < 0.9 else 0.0

    def _bearing(self, v, p) -> float:
        return math.remainder(math.atan2(p[1] - v.odom_y, p[0] - v.odom_x) - v.yaw, 2 * math.pi)

    def _lane_cost(self, v, cost, target, h, start_m) -> float:
        """Cost of driving over the target with heading h (map frame), from the standoff to 0.8 m past
        it. Crossing the slope costs extra, because a skid-steered rover drifts downhill sideways."""
        a = (target[0] - start_m * math.cos(h), target[1] - start_m * math.sin(h))
        b = (target[0] + 0.8 * math.cos(h), target[1] + 0.8 * math.sin(h))
        if not np.isfinite(cost[self.planner._ij(*a)]):
            return math.inf
        p, (x, y) = v.prior_map, target
        gx = (p.height_local(x + 1, y) - p.height_local(x - 1, y)) / 2
        gy = (p.height_local(x, y + 1) - p.height_local(x, y - 1)) / 2
        return self.planner._clear_line(cost, a, b) + 60.0 * abs(-gx * math.sin(h) + gy * math.cos(h))

    def _give_up(self, v, why: str):
        k = self.active
        m = k.map_xy
        self.unconfirmed.append({"track": k.track, "x": m[0], "y": m[1], "peak_c": round(k.max_c + v.ambient_c, 1),
                                 "why": why, "t": round(v.t, 2), "retry_left": not k.second_pass})
        self.cands = [q for q in self.cands if q is not k]
        self.active = None
        return self._go(v, "RESUME", f"not confirmed: {why}")

    def _approach(self, v):
        """Get in line, look at the spot once more as it crosses the sensor arc, then drive over it.
        The last 2.5 m are blind for the thermal bins and the wheels may slip, so the stowed probe
        tip, which passes 4 cm above the ground, decides where to stop."""
        k = self.active
        if self._reserve_hit(v):
            return self._give_up(v, "time reserve")
        if v.t - self._entered > 80.0:
            return self._retry(v, "approach took too long")
        if self._standoff is None:
            self._line_up(v, k)
            if self._standoff is None:
                return self._give_up(v, "no clear way over it")
        if not self._servo:
            self.planner.arrive_m = 0.5
            cmd = self.planner.act(v, self._standoff)
            if self.planner.status == "arrived":
                self._servo, self._best_probe, self._servo_odo = True, 0.0, v.odom_total_m
            elif self.planner.status == "no_route" and v.t - self._entered > 6.0:
                return self._retry(v, "no route to the start of the approach")
            return cmd
        self.planner.cost_map(v)  # keep mapping
        # Trust a look only while it is recent in time, distance and turning: every turn slides. Without
        # one, drive through the remembered place at full speed; the sensor arc sweeps 3.6 m wide.
        fresh = (v.t - k.last_hot_t < 25.0 and v.odom_total_m - self._look[1] < 4.0
                 and abs(math.remainder(v.yaw - self._look[2], 2 * math.pi)) < 0.8)
        c = k.centre() if fresh else self._to_odom(v, k.map_xy)
        dx, dy = c[0] - v.odom_x, c[1] - v.odom_y
        fx = dx * math.cos(v.yaw) + dy * math.sin(v.yaw) - v.probe_x
        dist, err = math.hypot(dx, dy), self._bearing(v, c)
        side = -dx * math.sin(v.yaw) + dy * math.cos(v.yaw)
        p = v.probe_c - v.ambient_c if v.probe_valid and math.isfinite(v.probe_c) else 0.0
        self._best_probe = max(self._best_probe, p)
        if p > 1.6 * (CONFIRM_PROBE_C - v.ambient_c) or (self._best_probe > 5.0 and p < 0.93 * self._best_probe):
            return self._go(v, "INSPECT", f"heat under the rover ({v.probe_c:.0f} C at the stowed tip)")
        if (fresh and fx < -1.6) or v.odom_total_m - self._servo_odo > 2.2 * STANDOFF_M:
            return self._retry(v, "drove past without heat under the rover")
        if v.safety_reason == "obstacle_ahead":
            self._blocked_since = self._blocked_since or v.t
            if v.t - self._blocked_since > 2.0:
                return self._retry(v, "blocked")
        else:
            self._blocked_since = None
        if dist > 0.9 and (fresh or fx > 0) and abs(err) > (0.12 if self.planner._turning else 0.35):
            self.planner._turning = True
            return 0.0, math.copysign(TURN_RATE, err) / v.max_wz
        self.planner._turning = False
        if not fresh and (self._best_probe < 2.0):
            return 1.0, (max(-1.0, min(1.0, 1.5 * err / v.max_wz)) if fx > 1.5 else 0.0)
        near = fx < 0.6 or self._best_probe > 2.0
        return (0.6 if near else 1.0), (max(-1.0, min(1.0, 1.5 * err / v.max_wz)) if fx > 0.7 else 0.0)

    def _line_up(self, v, k) -> None:
        """Choose the approach direction. Straight from here if the spot is in view and the way is clear."""
        m, cost = k.map_xy, self.planner.cost_map(v)
        here, dist = math.atan2(m[1] - v.y, m[0] - v.x), math.hypot(m[0] - v.x, m[1] - v.y)
        self._servo = False
        if k.tries == 0 and dist > 1.5 and v.t - k.last_hot_t < 4.0 and abs(math.remainder(here - v.yaw, 2 * math.pi)) < 1.0 \
                and self.planner._clear_line(cost, (v.x, v.y), m) < 3.0 * dist:
            self._servo, self._standoff, self._best_probe, self._servo_odo = True, (v.x, v.y), 0.0, v.odom_total_m
            k.headings.append(here)
            return
        for relax, start_m in ((1.0, STANDOFF_M), (0.8, STANDOFF_M), (0.8, 2.0), (0.6, 1.4)):
            cost = self.planner.cost_map(v, relax)
            scored = []
            for i in range(16):
                h = here + i * math.pi / 8
                a = (m[0] - start_m * math.cos(h), m[1] - start_m * math.sin(h))
                way = math.hypot(a[0] - v.x, a[1] - v.y)
                scored.append((self._lane_cost(v, cost, m, h, start_m) + 1.5 * way + self._tried(k, h), h, a))
            best = min(scored)
            if math.isfinite(best[0]):
                self._standoff = best[2]
                k.headings.append(best[1])
                return

    @staticmethod
    def _tried(k, h) -> float:
        """Extra cost for a direction like one that failed. Crossing it at a right angle is best: that
        covers the error the first pass could not see."""
        return sum(8.0 * abs(math.cos(h - q)) for q in k.headings)

    def _retry(self, v, why: str):
        self.active.tries += 1
        self._standoff = self._blocked_since = None
        if self.active.tries >= MAX_TRIES:
            return self._give_up(v, why)
        return self._go(v, "APPROACH", f"try {self.active.tries + 1}: {why}")

    def _inspect(self, v):
        if v.probe_state == "STOWED":
            if self._stopped(v, 0.4):
                self.probe_command, self._reading, self._dwell = "deploy", None, None
            return (0.0, 0.0) if v.t - self._entered < 8.0 else self._retry(v, "rover does not hold still")
        if v.probe_state == "SAMPLING" and v.probe_valid and math.isfinite(v.probe_c):
            self._dwell = v.t if self._dwell is None else self._dwell
            self._reading = max(v.probe_c, self._reading or -math.inf)
            if v.t - self._dwell >= DWELL_S:
                px, py = v.odom_x + v.probe_x * math.cos(v.yaw), v.odom_y + v.probe_x * math.sin(v.yaw)
                self._probe_odom = (px, py)
                if self._reading >= CONFIRM_PROBE_C:
                    return self._go(v, "REGISTER", f"probe reads {self._reading:.1f} C")
                return self._go(v, "STOW", f"probe reads only {self._reading:.1f} C")
        elif v.t - self._entered > 12.0:
            return self._go(v, "STOW", "probe gave no reading")
        return 0.0, 0.0

    def _register(self, v):
        """Average a few position fixes while standing still, then commit. If the spot turns out to be
        one that is already on the list, it is a repeat, not a new record."""
        k = self.active
        if v.pose_sigma_m > 0.35 and v.t - self._entered < 20.0:
            return 0.0, 0.0
        x, y = self._to_map(v, self._probe_odom)  # where the heat was measured
        old = self.registry.match(x, y, v.pose_sigma_m, v.t)
        if old is not None:
            self._repeat(v, old, k, (x, y))
            self.cands = [q for q in self.cands if q is not k]
            self.active = None
            return self._go(v, "STOW", f"already on the list as {old.key}")
        rec, new = self.registry.commit(k.track, x=x, y=y, sigma_m=v.pose_sigma_m, probe_c=self._reading, t=v.t,
                                        evidence={"thermal_peak_c": k.max_c + v.ambient_c, "readings": len(k.samples),
                                                  "tries": k.tries + 1})
        self.cands = [q for q in self.cands if q is not k]
        self.active = None
        return self._go(v, "STOW", f"{'registered' if new else 'already registered'} {rec.key}")

    def _stow(self, v):
        if v.probe_state == "STOWED":
            if self.active is not None:
                return self._retry(v, "reading below the confirm threshold")
            return self._go(v, "RESUME", "probe stowed")
        self.probe_command = "stow"
        return (0.0, 0.0) if v.t - self._entered < 5.0 else self._go(v, "FAULT", "probe did not stow")

    def _resume(self, v):
        self.viewpoint = None
        if self._reserve_hit(v):
            return self._go(v, "RETURN", "time reserve reached, search incomplete")
        return self._go(v, "SEARCH", "continue")

    def _return(self, v):
        self.planner.arrive_m = 0.3
        cmd = self.planner.act(v, self.home)
        if self.planner.status == "arrived":
            return self._go(v, "HOME_CHECK", "at the home position")
        if self.planner.status != "no_route":
            self._routed_t = v.t
        elif v.t - max(getattr(self, "_routed_t", 0.0), self._entered) > 30.0:
            return self._go(v, "RETURN_FAILED", "no route home; holding position")
        if v.t - self.t0 > self.order.time_budget_s + 300.0:
            return self._go(v, "RETURN_FAILED", "out of time on the way home; holding position")
        return cmd

    def _home_check(self, v):
        """Stand still and average position fixes, then close the remaining gap or finish."""
        if not self._stopped(v, 2.0) or (v.pose_sigma_m > 0.3 and v.t - self._entered < 45.0):
            return 0.0, 0.0
        gap = math.hypot(v.x - self.home[0], v.y - self.home[1])
        if gap > self.order.home_tolerance_m and self._home_rounds < 8:
            self._home_rounds += 1
            return self._go(v, "RETURN", f"{gap:.2f} m off after averaging")
        if gap > self.order.home_tolerance_m:
            return self._go(v, "RETURN_FAILED", f"cannot settle closer than {gap:.2f} m; holding position")
        return self._go(v, "COMPLETE", f"{len(self.registry.records)} registered, {len(self.rejected)} repeats "
                                       f"rejected, {100 * self.coverage.fraction:.0f}% seen")

    def report(self) -> dict:
        return {"mission_id": self.order.mission_id, "state": self.state, "reason": self.reason,
                "area": list(self.order.area), "coverage": self.coverage.fraction,
                "deferred": self.coverage.deferred, "registered": [vars(r) for r in self.registry.records.values()],
                "rejected_repeats": self.rejected, "unconfirmed": self.unconfirmed, "log": self.log}
