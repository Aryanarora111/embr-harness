"""Search mission: look for heat, inspect it, register it once, come home.

    PREFLIGHT -> SET_HOME -> DEPART -> SEARCH -> CONFIRM -> APPROACH -> INSPECT -> REGISTER -> STOW -> RESUME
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

from embr_twin.autonomy.planner import LocalPlanner
from embr_twin.mission.coverage import Coverage
from embr_twin.mission.localizer import Localizer
from embr_twin.mission.targets import JOIN_M, REJOIN_M, Candidate, Registry

WARM_C = 8.0  # above ambient: start a candidate (DESIGN; a buried ember leaks only a tenth of its heat)
CONFIRM_PROBE_C = 70.0  # upstream mission's sample threshold, read at the ground by the probe
DWELL_S = 0.4  # upstream dwell
MAX_TRIES = 4
STANDOFF_M = 3.1  # start of the final straight: just outside the thermal sample range
NEW_SIGHTING_S = 15.0  # seeing a registered spot again within this time is the same encounter
LOOK_END_S = 1.5  # a look is over, and measured, this long after its last warm reading
EDGE_M = 1.2
PROBE_SIGMA = 0.35  # m, probe contact relative to the centre of the spot
HOME_SIGMA = 0.32  # m, per axis: known this well, a rover 0.15 m from home has proved it
HOME_TRACK_SIGMA = 0.35  # m: track known this well can lead home
HOME_CLOSE_M = 0.3  # a rover that believes it is further off than this first drives the rest, if that takes no turn
HOME_ROUNDS = 5  # more goes over the ground around home. Tries share their error, and whoever tries until the doubt looks small ends up sure of a wrong place
TRAPPED_S, TRAPPED_STEP_S, TRAPPED_M = 300.0, 30.0, 2.0  # of 213 recorded missions 6 failures were this long in one place and none of the 117 successes
HOME_WITNESS_SIGMA, HOME_WITNESS_S = 0.4, 30.0  # fixes to hear before claiming home: until their mean would be this good, or this long
HOME_STAND_S = 240.0  # stand and average if that settles it within this time
DEPART_M = 4.0
TERMINAL = ("COMPLETE", "FAULT", "RETURN_FAILED")


@dataclass(frozen=True)
class MissionOrder:
    """Operator inputs, fixed before the start."""

    mission_id: str
    area: tuple[float, float, float, float]  # x0, y0, x1, y1 in the local frame
    time_budget_s: float = 1500.0  # stands in for energy: no battery model exists, so none is claimed
    home: tuple[float, float] | None = None  # None: where the rover starts
    home_radius_m: float = 1.0  # the rover must really end this close to home
    home_tolerance_m: float = 0.6  # and its estimate this close
    min_spacing_m: float = 3.5  # spots closer than this may be reported as one: a metre-class fix cannot split them
    rechecks: int = 1  # listed spots to look at once more before going home, if none was met again on the way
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
        self.loc, self._cmd = Localizer(), (0.0, 0.0)
        self.state, self.log, self.t0 = "PREFLIGHT", [], None
        self.probe_command: str | None = None
        self.cands: list[Candidate] = []
        self.active: Candidate | None = None
        self.unconfirmed: list[dict] = []
        self.rejected: list[dict] = []  # duplicates: a registered spot met again
        self._next_track = 1 + max([r.track for r in self.registry.records.values()] + [len(self.registry.records)])
        self.home = self.order.home
        self.viewpoint, self.reason, self._entered, self._last_t, self._home_rounds = None, None, 0.0, None, 0
        self._still_since, self._reading, self._standoff, self._blocked_since = None, None, None, None
        self._witness: dict = {}
        self._shift, self._shift_from, self._contact_used = None, (0.0, 0.0), False
        self._patience, self._trim, self._align, self._progress = 80.0, False, False, (0.0, 0.0)
        self._legs, self._rechecks, self._last_call = [], 0, False
        self._shifted = False  # moved straight towards home since the last arrival
        self._via: tuple[float, float] | None = None  # on the way home: the known track first
        self._sum, self._places, self._steps = np.zeros(4), [], 0  # see _trapped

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
        self._witness = {}  # position fixes heard since, by their time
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
        """Time to get home and prove it. Pace is straight-line distance over time: what this mission has
        achieved on its own legs so far, never better than 0.125 m/s. Averaging the position at the end
        depends on the receiver."""
        d, t = map(sum, zip(*self._legs)) if self._legs else (0.0, 0.0)
        pace = min(0.125, (d + 15.0) / (t + 120.0))  # starts as if 15 m had been driven at 0.125 m/s
        return math.hypot(self.home[0] - v.x, self.home[1] - v.y) / pace + 45.0 + min(90.0, (self._fix_sigma(v) / 0.2) ** 2)

    # ---- sensing ---------------------------------------------------------------------------
    def _sense(self, v) -> None:
        if not v.lidar_valid or not np.isfinite(v.thermal_c).all():
            return  # no scan, no known sample point: this is not evidence of "cold"
        r = v.thermal_range_m
        ang = v.yaw + v.thermal_angles
        # sample points on the ground plane: the bins tilt with the body
        c, s = r * np.cos(v.pitch), np.stack([np.cos(ang), np.sin(ang)], 1)
        pts = np.array([v.odom_x, v.odom_y]) + s * c[:, None]
        self.coverage.observe(pts + np.array([v.x - v.odom_x, v.y - v.odom_y]), v.pose_sigma_m)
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
                k = Candidate(self._next_track, v.t, last_hot_t=v.t, odom_var0=self.loc.odom_var)
                self.cands.append(k)
                self._next_track += 1
            else:
                continue
            if k.settled and e >= WARM_C:
                k.samples, k.settled, k.odom_var0 = [], False, self.loc.odom_var  # a new look
            if not k.settled:
                k.odom_var = self.loc.odom_var
                k.add(v.t, float(px), float(py), e, (v.x - v.odom_x, v.y - v.odom_y), e >= WARM_C)

    @staticmethod
    def _gap(v, k: Candidate, px, py, mx, my) -> float | None:
        """Distance of a reading to a candidate if it can belong to it."""
        if v.t - k.last_hot_t <= 4.0:
            d = math.hypot(k.peak[0] - px, k.peak[1] - py)
            return d if d < JOIN_M else None
        d = math.hypot(k.map_xy[0] - mx, k.map_xy[1] - my)
        return d if d < REJOIN_M else None

    def _settle(self, v, k: Candidate) -> None:
        """A look is over: hand its centre to the filter, once, as a measurement relative to the rover."""
        if not k.settled and v.t - k.last_hot_t >= LOOK_END_S:
            cx, cy = k.centre()
            slack = max(0.0, self.loc.odom_var - k.odom_var)
            rel, sigma = (cx - v.odom_x, cy - v.odom_y), math.sqrt(k.look_sigma() ** 2 + slack)
            if k.track in self.loc.tracks and not self.loc.agrees(k.track, rel, sigma):
                other = Candidate(self._next_track, k.t0, k.samples, k.last_hot_t, max_c=k.peak[2], settled=True)
                self._next_track += 1  # this look shows another spot; keep the earlier one as it was
                self.cands.append(other)
                self.loc.observe(other.track, rel, sigma)
                other.map_xy = self.loc.where(other.track)
            else:
                self.loc.observe(k.track, rel, sigma)
            k.map_xy, k.settled = self.loc.where(k.track), True

    def _from_filter(self, k: Candidate) -> bool:
        """Use the filtered position, unless the look in progress already says more by itself."""
        return k.settled or (k.track in self.loc.tracks and k.look_sigma() > self.loc.spread(k.track))

    def _refresh(self) -> None:
        """Every stored position follows the filter, so later fixes also improve older entries."""
        for k in self.cands:
            if self._from_filter(k):
                k.map_xy = self.loc.where(k.track)
        for u in self.unconfirmed:
            u["x"], u["y"] = self.loc.where(u["track"])
        for rec in self.registry.records.values():
            if rec.track in self.loc.tracks:
                (rec.x, rec.y), rec.sigma_m = self.loc.where(rec.track), self.loc.spot_sigma(rec.track)

    def _given_up(self, m) -> dict | None:
        near = min(self.unconfirmed, key=lambda u: math.hypot(u["x"] - m[0], u["y"] - m[1]), default=None)
        return near if near and math.hypot(near["x"] - m[0], near["y"] - m[1]) < self.registry.gate_m else None

    def _is_new(self, k: Candidate, anything: bool = False) -> bool:
        """Not one of the known spots. The first readings of a look come from the edge of a spot, up to
        1.2 m from its centre, so near a known spot wait until the look is over. If it is still doubtful
        then, leave it: another look is likely to come by itself. `anything` drops that margin."""
        known = [(r.x, r.y) for r in self.registry.records.values()] + [(u["x"], u["y"]) for u in self.unconfirmed]
        d = min((math.hypot(x - k.map_xy[0], y - k.map_xy[1]) for x, y in known), default=math.inf)
        return d > self.registry.gate_m + (0.0 if anything else self.loc.spread(k.track) if k.settled else EDGE_M)

    def _sort_candidates(self, v) -> None:
        """Candidates that are a registered or already given-up spot never become the active one."""
        for k in list(self.cands):
            self._settle(v, k)
            if k is self.active or not k.settled:
                continue  # still in view: decide once, after the encounter
            rec, u = self.registry.match(*k.map_xy), self._given_up(k.map_xy)
            if rec is not None:
                self._repeat(v, rec, k, k.map_xy)
                self.loc.join(rec.track, k.track)
                self.cands.remove(k)
            elif u is not None:
                self.loc.join(u["track"], k.track)  # another look at a spot that was given up
                self.cands.remove(k)
        self._fold()
        self._refresh()

    def _fold(self) -> None:
        """Readings from opposite edges of one spot can start two candidates. Keep one: the active one,
        else the older one."""
        done = sorted((k for k in self.cands if k.settled), key=lambda k: (k is not self.active, k.track))
        for i, k in enumerate(done):
            for q in done[i + 1:]:
                if q in self.cands and k in self.cands and math.dist(k.map_xy, q.map_xy) < self.registry.gate_m:
                    self.loc.join(k.track, q.track)
                    k.max_c, k.last_hot_t = max(k.max_c, q.max_c), max(k.last_hot_t, q.last_hot_t)
                    k.map_xy = self.loc.where(k.track)
                    self.cands = [c for c in self.cands if c is not q]

    def _reconcile(self, v) -> None:
        """Positions improve after a spot was listed. Two records that turn out closer than two spots
        can be are one spot: keep the earlier one, list the later one as a repeat."""
        while (pair := self.registry.closest_pair()) is not None:
            keep, extra = pair
            self.rejected.append({"t": round(v.t, 2), "record": keep.key, "x": extra.x, "y": extra.y,
                                  "peak_c": round(extra.evidence.get("thermal_peak_c", extra.probe_c), 1),
                                  "track": extra.track, "merged": extra.key})
            self.registry.merge(keep, extra)
            if keep.track in self.loc.tracks and extra.track in self.loc.tracks:
                self.loc.join(keep.track, extra.track)
            self._refresh()

    def _repeat(self, v, rec, k, m) -> None:
        """A registered spot met again. Within the same encounter it is not news."""
        if k.t0 - rec.last_seen_t >= NEW_SIGHTING_S:
            rec.sightings += 1
            self.rejected.append({"t": round(v.t, 2), "record": rec.key, "x": m[0], "y": m[1],
                                  "peak_c": round(k.max_c + v.ambient_c, 1), "track": k.track})
        rec.last_seen_t = max(rec.last_seen_t, k.last_hot_t)

    # ---- main ------------------------------------------------------------------------------
    def act(self, v) -> tuple[float, float]:
        v = self.loc.update(v, self._cmd[1] * v.max_wz)
        self._cmd = self._act(v)
        return self._cmd

    def _act(self, v) -> tuple[float, float]:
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
            for k in self.cands:
                self.loc.forget(k.track)
            self.cands.clear()
            self._sum, self._places = np.zeros(4), []
            self._go(v, "STOW", "control handed back")
        self._last_t = v.t
        if v.safety_fault:
            return self._go(v, "FAULT", f"safety: {v.safety_fault}")
        if v.probe_state == "FAULT":
            return self._go(v, "FAULT", "probe fault; not safe to drive with the probe out")
        if self.state not in ("PREFLIGHT", "SET_HOME"):
            self._sense(v)
            self._sort_candidates(v)
        if self._trapped(v):
            return self._go(v, "FAULT", f"stuck in one place for {TRAPPED_S:.0f} s; needs a person")
        return getattr(self, "_" + self.state.lower())(v)

    def _trapped(self, v) -> bool:
        """Minutes of trying to drive without leaving the place. Every way out the planner has was tried several times by then,
        and more of it only wears the rover and what it leans on."""
        self._sum += v.x, v.y, abs(self._cmd[0]) + abs(self._cmd[1]) > 0.05, 1.0
        if v.t - self.t0 < TRAPPED_STEP_S * (self._steps + 1):
            return False
        self._steps = int((v.t - self.t0) / TRAPPED_STEP_S)
        self._places = [*self._places, self._sum[:3] / self._sum[3]][-round(TRAPPED_S / TRAPPED_STEP_S):]
        self._sum = np.zeros(4)
        q = np.array(self._places)
        return len(q) * TRAPPED_STEP_S >= TRAPPED_S and q[:, 2].mean() > 0.5 \
            and float(np.linalg.norm(q[:, None, :2] - q[None, :, :2], axis=2).max()) < TRAPPED_M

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
        for rec in self.registry.records.values():  # from before a restart
            self.loc.place(rec.track, (rec.x, rec.y), rec.sigma_m)
        self._depart_odo = v.odom_total_m
        return self._go(v, "DEPART", f"home at {self.home[0]:.2f}, {self.home[1]:.2f}")

    def _depart(self, v):
        """First straight ahead a little. The position is still exact and a straight drive keeps it so, which gives the rover
        a stretch of ground it can recognise when it comes back. A turn at the start would lose that."""
        self.planner.cost_map(v)
        left = DEPART_M - (v.odom_total_m - self._depart_odo)
        near = math.hypot(self.home[0] - v.x, self.home[1] - v.y) < DEPART_M + 0.5
        if left <= 0 or not near or v.t - self._entered > 5.0 * DEPART_M or not self.planner._lane_open(v, min(left, 0.6)):
            self.loc.recognise(v)  # book it before a turn blurs the position
            return self._go(v, "SEARCH", f"{max(0.0, DEPART_M - left):.1f} m of known ground at home")
        return 1.0, 0.0

    def _reserve_hit(self, v) -> bool:
        return self.order.time_budget_s - (v.t - self.t0) < self._return_time(v)

    def _search(self, v):
        if self._reserve_hit(v):
            return self._go(v, "RETURN", "time reserve reached, search incomplete")
        ready = [k for k in self.cands if self._is_new(k, self._last_call)]
        self._last_call = False
        if ready:
            self.active = min(ready, key=lambda k: math.hypot(k.map_xy[0] - v.x, k.map_xy[1] - v.y))
            return self._go(v, "CONFIRM", f"{self.active.max_c + v.ambient_c:.0f} C seen")
        p = self.planner
        p.arrive_m = 0.5
        if self.viewpoint is not None:
            late = v.t - self._vp_t > 30.0 + 8.0 * self._vp_d
            if p.status == "arrived" and self.viewpoint == p.goal:
                self._legs.append((self._vp_d, v.t - self._vp_t))
                self.viewpoint = None
            elif late or (p.status == "no_route" and v.t - self._vp_t > 5.0):
                self.coverage.defer(self.viewpoint, "too slow" if late else "no route")
                if late:
                    self._legs.append((max(0.0, self._vp_d - math.hypot(self.viewpoint[0] - v.x, self.viewpoint[1] - v.y)),
                                       v.t - self._vp_t))
                self.viewpoint = None
        if self.viewpoint is None:
            cost = p.cost_map(v)
            reach = float(np.max(v.thermal_range_m)) if len(v.thermal_range_m) else 0.0
            self.viewpoint = self.coverage.next_viewpoint(v.x, v.y, v.yaw, reach, lambda q: np.isfinite(cost[p._ij(*q)]),
                                                           p.turn_rate())
            if self.viewpoint is None and any(self._is_new(k, True) for k in self.cands):
                self._last_call = True  # nothing else to do: now settle the doubtful ones
                return 0.0, 0.0
            if self.viewpoint is None and self._second_pass(v):
                return self._go(v, "APPROACH", "second attempt at a spot that was given up")
            if self.viewpoint is None and self.coverage.todo is None and v.t - self.t0 < 0.5 * self.order.time_budget_s:
                self.coverage.second_pass()  # plenty of time left
                return 0.0, 0.0
            if self.viewpoint is None:
                self.viewpoint = self._recheck(v)
            if self.viewpoint is None:
                return self._go(v, "RETURN", f"nothing left worth a visit, {100 * self.coverage.fraction:.0f}% seen")
            self._vp_t, self._vp_d = v.t, math.hypot(self.viewpoint[0] - v.x, self.viewpoint[1] - v.y)
        return p.act(v, self.viewpoint)

    def _recheck(self, v) -> tuple[float, float] | None:
        """Drive towards a listed spot, so that the sensor arc crosses it once more: it shows that the
        list recognises its own entries, and it corrects the position before the way home."""
        recs = list(self.registry.records.values())
        if not recs or len(self.rejected) >= self.order.rechecks or self._rechecks >= 4:
            return None
        self._rechecks += 1
        far = [q for q in recs if math.hypot(q.x - v.x, q.y - v.y) > 3.2]
        if far:
            q = min(far, key=lambda q: math.hypot(q.x - v.x, q.y - v.y))
            return q.x, q.y
        x0, y0, x1, y1 = self.order.area  # too close to see any: step back first
        return max(((x, y) for x in (x0 + 1.5, 0.5 * (x0 + x1), x1 - 1.5) for y in (y0 + 1.5, y1 - 1.5)),
                   key=lambda c: min(math.hypot(q.x - c[0], q.y - c[1]) for q in recs) - 0.3 * math.hypot(c[0] - v.x, c[1] - v.y))

    def _second_pass(self, v) -> bool:
        """The area is searched and time is left: try the spots that were given up once more."""
        left = [u for u in self.unconfirmed if u["retry_left"]]
        if not left:
            return False
        u = min(left, key=lambda q: math.hypot(q["x"] - v.x, q["y"] - v.y))
        self.unconfirmed.remove(u)
        self.active = Candidate(u["track"], u["t"], [(*self._to_odom(v, (u["x"], u["y"])), u["peak_c"] - v.ambient_c)],
                                last_hot_t=v.t - 60.0, map_xy=(u["x"], u["y"]), max_c=u["peak_c"] - v.ambient_c,
                                second_pass=True, settled=True)
        self.cands.append(self.active)
        self._standoff = None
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
                self.loc.forget(k.track)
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
        k.last_hot_t = min(k.last_hot_t, v.t - LOOK_END_S)
        self._settle(v, k)
        m = k.map_xy = self.loc.where(k.track)
        self.unconfirmed.append({"track": k.track, "x": m[0], "y": m[1], "peak_c": round(k.max_c + v.ambient_c, 1),
                                 "why": why, "t": round(v.t, 2), "retry_left": not k.second_pass})
        self.cands = [q for q in self.cands if q is not k]
        self.active = None
        return self._go(v, "RESUME", f"not confirmed: {why}")

    def _approach(self, v):
        """Get in line, look at the spot once more as it crosses the sensor arc, then drive over it.
        The last 2.5 m are blind for the thermal bins and the rover may slide, so the stowed probe
        tip, which passes 4 cm above the ground, decides where to stop."""
        k = self.active
        if self._reserve_hit(v):
            return self._give_up(v, "time reserve")
        if v.t - self._entered > self._patience:
            return self._retry(v, "approach took too long")
        if self._standoff is None:
            self._line_up(v, k)
            if self._standoff is None:
                return self._give_up(v, "no clear way over it")
            way = math.hypot(self._standoff[0] - v.x, self._standoff[1] - v.y)
            self._patience = 60.0 + way / 0.1 + 4.0 / self.planner.turn_rate()
        if not self._servo:
            self.planner.arrive_m = 0.5
            cmd = self.planner.act(v, self._standoff)
            if self.planner.status == "arrived":
                self._servo, self._align, self._best_probe, self._servo_odo = True, True, 0.0, v.odom_total_m
            elif self.planner.status == "no_route" and v.t - self._entered > 6.0:
                return self._retry(v, "no route to the start of the approach")
            return cmd
        self.planner.cost_map(v)  # keep mapping
        c = self._to_odom(v, k.map_xy) if self._from_filter(k) else k.centre()
        rel = self.loc.spread(k.track) if self._from_filter(k) else 0.2  # how well we know where it is from here
        dx, dy = c[0] - v.odom_x, c[1] - v.odom_y
        fx = dx * math.cos(v.yaw) + dy * math.sin(v.yaw) - v.probe_x
        side = -dx * math.sin(v.yaw) + dy * math.cos(v.yaw)
        dist, err = math.hypot(dx, dy), self._bearing(v, c)
        p = v.probe_c - v.ambient_c if v.probe_valid and math.isfinite(v.probe_c) else 0.0
        self._best_probe = max(self._best_probe, p)
        if p > 1.6 * (CONFIRM_PROBE_C - v.ambient_c) or (self._best_probe > 5.0 and p < 0.93 * self._best_probe):
            return self._go(v, "INSPECT", f"heat under the rover ({v.probe_c:.0f} C at the stowed tip)")
        if self._align:  # at the start of the lane, facing anywhere
            self._align = dist > 0.5 and abs(err) > 0.1
            self._progress = (v.t, v.odom_total_m)
            if self._align:
                return self.planner.face(v, err)
        if fx < -0.7 - 1.5 * rel or v.odom_total_m - self._servo_odo > 2.2 * STANDOFF_M:
            return self._retry(v, "drove past without heat under the rover")
        if v.odom_total_m - self._progress[1] > 0.1:
            self._progress = (v.t, v.odom_total_m)
        elif v.t - self._progress[0] > 6.0:
            return self._retry(v, "wheels do not move the rover")
        if v.safety_reason == "obstacle_ahead":
            self._blocked_since = self._blocked_since or v.t
            if v.t - self._blocked_since > 2.0:
                return self._retry(v, "blocked")
        else:
            self._blocked_since = None
        # Every turn slides the rover downhill, so correct only a miss that matters, and then fully.
        if fx > 0.7:
            self._trim = abs(side) > (0.1 if self._trim else 0.25)
            if self._trim and abs(err) > 0.35:
                self._align = True
                return self.planner.face(v, err)
            return 1.0, (max(-1.0, min(1.0, 1.5 * err / v.max_wz)) if self._trim else 0.0)
        return (0.6 if rel < 0.45 or self._best_probe > 2.0 else 1.0), 0.0

    def _line_up(self, v, k) -> None:
        """Choose the approach direction. Straight from here if the spot is in view and the way is clear."""
        m, cost = k.map_xy, self.planner.cost_map(v)
        here, dist = math.atan2(m[1] - v.y, m[0] - v.x), math.hypot(m[0] - v.x, m[1] - v.y)
        self._servo = self._trim = self._align = False
        self._progress = (v.t, v.odom_total_m)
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
                self._probe_odom, self._contact_used = (px, py), False
                if self._reading >= CONFIRM_PROBE_C:
                    return self._go(v, "REGISTER", f"probe reads {self._reading:.1f} C")
                return self._go(v, "STOW", f"probe reads only {self._reading:.1f} C")
        elif v.t - self._entered > 12.0:
            return self._go(v, "STOW", "probe gave no reading")
        return 0.0, 0.0

    def _register(self, v):
        """Stand still while more position fixes could still change the decision "new or already listed",
        then commit. The probe contact is one more measurement of where the spot is."""
        k = self.active
        if not self._contact_used:
            if k.settled or sum(q[2] >= WARM_C for q in k.samples) >= 3:
                k.last_hot_t = min(k.last_hot_t, v.t - LOOK_END_S)
                self._settle(v, k)
            rel = self._probe_odom[0] - v.odom_x, self._probe_odom[1] - v.odom_y
            if k.track in self.loc.tracks and math.dist(self._to_map(v, self._probe_odom), self.loc.where(k.track)) > self.registry.gate_m:
                # Heat, but not where the target is: another spot was on the way. The target stays open.
                e = self._reading - v.ambient_c
                k = self.active = Candidate(self._next_track, v.t, [(*self._probe_odom, e)], v.t, max_c=e)
                self.cands.append(k)
                self._next_track += 1
            self.loc.observe(k.track, rel, PROBE_SIGMA)
            self._contact_used = k.settled = True
        self._refresh()
        dwell = min(40.0, max(1.0, (self._fix_sigma(v) / 0.4) ** 2))
        if v.t - self._entered < dwell and (v.pose_sigma_m > 0.5 or self._undecided(k)):
            return 0.0, 0.0
        x, y = k.map_xy
        old = self.registry.match(x, y)
        self.cands = [q for q in self.cands if q is not k]
        self.active = None
        if old is not None:
            self._repeat(v, old, k, (x, y))
            self.loc.join(old.track, k.track)
            return self._go(v, "STOW", f"already on the list as {old.key}")
        rec, new = self.registry.commit(k.track, x=x, y=y, sigma_m=self.loc.spot_sigma(k.track), probe_c=self._reading, t=v.t,
                                        evidence={"thermal_peak_c": k.max_c + v.ambient_c, "readings": len(k.samples),
                                                  "tries": k.tries + 1})
        return self._go(v, "STOW", f"{'registered' if new else 'already registered'} {rec.key}")

    def _undecided(self, k) -> bool:
        """Is the distance to the nearest record within 2 sigma of the limit between same and new?"""
        for rec in self.registry.records.values():
            if rec.track in self.loc.tracks:
                d = math.hypot(rec.x - k.map_xy[0], rec.y - k.map_xy[1])
                if abs(d - self.registry.gate_m) < 2.0 * self.loc.spread(k.track, rec.track):
                    return True
        return False

    @staticmethod
    def _fix_sigma(v) -> float:
        """What the receiver says about its own accuracy; 2 m when it says nothing."""
        return v.gnss_fix.sigma_m if v.gnss_fix is not None else 2.0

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
        """Go home, the last metres along the track of the first departure where there is one: the rover recognises that
        ground (ground.py) and so learns where it is, whatever the receiver says."""
        self._reconcile(v)
        if self._via is None:
            self._via = self.loc.ground.known_from(self.home, HOME_TRACK_SIGMA) or self.home
        near = math.hypot(self.home[0] - v.x, self.home[1] - v.y) < 1.0 and self._home_rounds == 0 and v.pose_sigma_m < HOME_TRACK_SIGMA
        if self._via != self.home and (near or math.hypot(self._via[0] - v.x, self._via[1] - v.y) < 0.6):
            self._via = self.home
        self.planner.arrive_m = 0.3
        cmd = self.planner.act(v, self._via)
        if self.planner.status == "arrived":
            self.loc.recognise(v)
            self._shifted = False
            return self._go(v, "HOME_CHECK", "at the home position")
        if self.planner.status != "no_route":
            self._routed_t = v.t
        elif self._via != self.home:
            self._via = self.home
        elif v.t - max(getattr(self, "_routed_t", 0.0), self._entered) > 30.0:
            return self._go(v, "RETURN_FAILED", "no route home; holding position")
        if v.t - self.t0 > self.order.time_budget_s + 300.0:
            return self._go(v, "RETURN_FAILED", "out of time on the way home; holding position")
        return cmd

    def _witnessed(self, v) -> bool | None:
        """Do the fixes heard while standing here allow that this is home? None: not enough of them yet. The filter alone must
        not claim it, because it may be wrong and sure of itself; a receiver can be wrong too, so it only has a veto."""
        w, sig = list(self._witness.values()), self._fix_sigma(v)
        if v.t - self._entered < HOME_WITNESS_S and (not w or sig / math.sqrt(len(w)) > HOME_WITNESS_SIGMA):
            return None
        off = math.dist(np.mean([(f.x, f.y) for f in w], axis=0), self.home) if w else 0.0
        return off <= self.order.home_radius_m + 2.6 * sig

    def _home_check(self, v):
        """Stand still while more position fixes still help. Then the position either proves the rover is home, or shows how
        far it is off, or stays doubtful: then go over the known ground around home once more."""
        if self._shift is not None:
            left = self._shift - (v.odom_x - self._shift_from[0]) * math.cos(v.yaw) - (v.odom_y - self._shift_from[1]) * math.sin(v.yaw)
            if left * self._shift > 0.0 and abs(left) > 0.05 and v.t - self._entered < 12.0 \
                    and v.safety_reason not in ("rear_unseen", "obstacle_ahead"):
                return math.copysign(0.5, left), 0.0
            self._shift = None
            return self._go(v, "HOME_CHECK", "straight correction done")
        if not self._stopped(v, 2.0):
            return 0.0, 0.0
        dx, dy = self.home[0] - v.x, self.home[1] - v.y
        gap, sig = math.hypot(dx, dy), v.pose_sigma_m
        if v.gnss_fix is not None and v.gnss_fix.t > self._entered:
            self._witness[v.gnss_fix.t] = v.gnss_fix
        along, side = dx * math.cos(v.yaw) + dy * math.sin(v.yaw), -dx * math.sin(v.yaw) + dy * math.cos(v.yaw)
        near = sig <= HOME_SIGMA or not self._shifted
        straight = near and abs(side) < 0.4 and 0.1 < abs(along) < 2.0  # no turn needed, and turning is what loses the position
        closer = straight and not self._shifted and gap > HOME_CLOSE_M  # would pass, but a rover that waits on a slope may creep out
        if not closer and gap <= self.order.home_tolerance_m and gap + 2.6 * sig <= self.order.home_radius_m and (seen := self._witnessed(v)) is not False:
            if seen is None:
                return 0.0, 0.0
            self._reconcile(v)
            return self._go(v, "COMPLETE", f"{len(self.registry.records)} registered, {len(self.rejected)} repeats "
                                           f"rejected, {100 * self.coverage.fraction:.0f}% seen")
        off = gap - 2.2 * sig > self.order.home_tolerance_m
        if not off and not (closer and sig <= HOME_SIGMA) and self.loc.time_to(HOME_SIGMA) < HOME_STAND_S - (v.t - self._entered) or v.t - self._entered < 3.0:
            return 0.0, 0.0
        if v.t - self.t0 > self.order.time_budget_s + 200.0 or self._home_rounds >= HOME_ROUNDS:
            return self._go(v, "RETURN_FAILED", f"{gap:.2f} m off, known to {sig:.2f} m; holding position")
        if straight:
            self._shifted = True
            self._go(v, "HOME_CHECK", f"{gap:.2f} m off; {along:+.2f} m straight")
            self._shift, self._shift_from = along, (v.odom_x, v.odom_y)
            return 0.0, 0.0
        self._home_rounds += 1
        self._via = None if sig > HOME_SIGMA else self.home
        return self._go(v, "RETURN", f"{gap:.2f} m off, known to {sig:.2f} m")

    def report(self) -> dict:
        return {"mission_id": self.order.mission_id, "state": self.state, "reason": self.reason,
                "area": list(self.order.area), "coverage": self.coverage.fraction,
                "deferred": self.coverage.deferred_first + self.coverage.deferred, "registered": [vars(r) for r in self.registry.records.values()],
                "rejected_repeats": self.rejected, "unconfirmed": self.unconfirmed, "log": self.log}
