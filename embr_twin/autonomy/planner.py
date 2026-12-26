"""Local planner: remember what the lidar saw, plan around it, notice when stuck and recover.

Input is a MissionView only. Parts:
  * obstacle memory: a grid in the estimated frame, filled from lidar hits, cleared by rays that
    pass through, plus `blocked` cells learned from stalls (rocks below the lidar plane)
  * route: A* over obstacle, unknown-hazard and prior-map slope cost, replanned once a second
  * tracking: turn towards a point ahead on the route, then drive
  * recovery: a stall (wheels stopped under a forward request) or slip (wheels turn, GNSS does not
    move) backs up over ground just driven, marks what was ahead as blocked and replans
  * detour: three recoveries at one spot mean the remembered map is wrong there by more than the gap
    is wide, so turn until the live scan shows an open lane and drive along it before planning again
If there is no route it stops and says so (`status == "no_route"`); it does not push on.
"""
from __future__ import annotations

import collections
import heapq
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

CELL = 0.4
BODY_HALF = 0.47
WHEEL_X, WHEEL_Y = 0.45, 0.43  # contacts, from the middle of the body
CLEARANCE_M = 0.05  # under the base plate of the simulated rover; ESTIMATED from the CAD parts (question Q20)
SHUTTLE_M, SHUTTLE_S = 0.8, 5.0  # one leg of a shuttle turn; the safety supervisor allows 1 m of blind reverse
DETOUR_AFTER, DETOUR_NEAR, DETOUR_MEMORY_S = 3, 1.5, 150.0  # recoveries, m, s
DETOUR_M = (1.5, 2.5)  # first and later detours at the same spot
GRIP_MIN = 0.2
FORGET = 0.99  # per second: a hit that is never seen again stops counting after about 90 s
_ALONG = np.arange(0.4, 6.0, CELL)  # where a ray passes through free cells
_FADE = np.float32(0.9)
_NB = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
       (-1, -1, 1.4142), (-1, 1, 1.4142), (1, -1, 1.4142), (1, 1, 1.4142)]


@dataclass(frozen=True)
class PlannerSettings:
    """Everything about the planner that is a judgement and not geometry. The defaults were set by hand; `rl/tune.py`
    looks for better ones in simulation. DESIGN values: none of them is a measurement."""

    clearance_m: float = 0.62  # never plan closer to an obstacle than this
    wide_berth_m: float = 1.3  # and pay for being closer than this
    berth_cost: float = 5.0
    max_slope_deg: float = 27.0  # steeper ground on the prior map is a last resort
    slope_cost: float = 4.0  # extra cost of ground at that limit, flat ground costs 1
    turn_rate: float = 0.45  # rad/s; faster turns slide further downhill
    slow_turn_rate: float = 2.0  # rad/s asked where the wheels achieve less than 0.1: more slip gives more moment
    turn_above: float = 0.7  # rad of heading error that is worth stopping for and turning in place
    trim_above: float = 0.25  # rad of heading error before steering while driving
    trim_gain: float = 1.2  # rad/s per rad
    back_off_m: float = 0.6  # first reverse after getting stuck
    grip: float = 0.5  # friction to count on until the ground shows it has less
    crest_cost: float = 8.0  # extra cost of a cell where the map's ground comes up to the base plate
    grip_cost: float = 30.0  # extra cost of a slope that needs all of it; starts at 60% of it
    keep_route: float = 1.25  # a new route must be this much cheaper before the old one is dropped

    shuttle_below: float = 0.0  # rad/s: turn while driving forward and back where turning in place achieves less; 0: never

    @classmethod
    def load(cls, path: str | Path) -> "PlannerSettings":
        return cls(**json.loads(Path(path).read_text())["settings"])


def _crest(patch, c: np.ndarray) -> np.ndarray:
    """How far the ground of the map comes up between the wheels of a rover standing at each cell, m; the worst of four headings."""
    x, y, worst = c[None, :], c[:, None], np.zeros((len(c), len(c)))
    for yaw in np.arange(4) * math.pi / 4:
        co, si = math.cos(yaw), math.sin(yaw)

        def height(u, w):
            return patch.heights_at(x + co * u - si * w, y + si * u + co * w)

        wheels = {(u, w): height(u, w) for u in (-WHEEL_X, WHEEL_X) for w in (-WHEEL_Y, WHEEL_Y)}
        mid = sum(wheels.values()) / 4
        along = sum(u * h for (u, _), h in wheels.items()) / (4 * WHEEL_X ** 2)
        for u in (-0.35, -0.18, 0.0, 0.18, 0.35):
            worst = np.maximum(worst, height(u, 0.0) - mid - along * u)
    return worst


def _disk(radius_m: float) -> list[tuple[int, int, float]]:
    k = int(math.ceil(radius_m / CELL))
    return [(i, j, math.hypot(i, j) * CELL) for i in range(-k, k + 1) for j in range(-k, k + 1)
            if math.hypot(i, j) * CELL <= radius_m]


class LocalPlanner:
    name = "planner"

    def __init__(self, arrive_m: float = 0.35, settings: PlannerSettings | None = None) -> None:
        self.arrive_m, self.settings = arrive_m, settings or PlannerSettings()
        self.reset()

    def reset(self) -> None:
        self.status, self.goal = "idle", None
        self.hits = self._carried = None
        self.blocked: list[tuple[float, float, float]] = []  # x, y, radius learned from stalls
        self.path: list[tuple[float, float]] = []
        self._next_plan = 0.0
        self._hist = collections.deque(maxlen=80)
        self._track_log = collections.deque(maxlen=30)  # one entry per position fix
        self._recover, self._aim, self._aim_until, self.turning, self._ahead = None, None, 0.0, False, 0
        self.grip = self.settings.grip
        self.recoveries, self.replans, self._no_route_since = 0, 0, None
        self._rate = 0.2  # rad/s achieved while turning in place, running average
        self._side_rate: dict[float, tuple[float, float, float, float]] = {}  # side -> rate, t, x, y of a recent try
        self._try, self._long, self._turn_t = None, None, 0.0  # side, t, yaw of the turn in progress; side of a detour
        self._stalls, self._trim = 0, False
        self._shuttle = None  # way (1 or -1), t, odometer of the current leg
        self._spots: list[tuple[float, float, float]] = []  # t, x, y of recoveries from a blocked way ahead

    # ---- obstacle memory -------------------------------------------------------------------
    def _setup(self, view) -> None:
        p = view.prior_map
        self.half = p.half_size
        self.n = int(round(2 * self.half / CELL)) + 1
        self.hits = np.zeros((self.n, self.n), dtype=np.float32)
        if self._carried is not None:
            i, j, hit = self._carried
            self.hits[i, j], self._carried = hit, None
        c = -self.half + CELL * np.arange(self.n)
        h = p.heights_at(c[None, :], c[:, None])  # row = y ascending
        gy, gx = np.gradient(h, CELL)
        self.slope = slope = np.hypot(gx, gy)
        limit = math.tan(math.radians(self.settings.max_slope_deg))
        self.terrain_cost = 1.0 + self.settings.slope_cost * np.clip(slope / limit, 0, 1) ** 2
        if self.settings.crest_cost:
            self.terrain_cost += self.settings.crest_cost * np.clip(_crest(p, c) / CLEARANCE_M - 0.5, 0.0, 1.0)
        self.steep = slope > limit

    def _ij(self, x: float, y: float) -> tuple[int, int]:
        return (min(max(int(round((y + self.half) / CELL)), 0), self.n - 1),
                min(max(int(round((x + self.half) / CELL)), 0), self.n - 1))

    def _cells(self, along: np.ndarray) -> np.ndarray:
        """`_ij` for one axis and many positions."""
        return np.clip(np.rint((along + self.half) / CELL).astype(np.intp), 0, self.n - 1)

    def _xy(self, i: int, j: int) -> tuple[float, float]:
        return -self.half + CELL * j, -self.half + CELL * i

    def _integrate(self, v) -> None:
        if not v.lidar_valid:
            return
        lx, ly = v.x + 0.333 * math.cos(v.yaw), v.y + 0.333 * math.sin(v.yaw)
        for r, a in zip(v.lidar_ranges, v.lidar_angles):
            ca, sa = math.cos(v.yaw + a), math.sin(v.yaw + a)
            d = _ALONG[:max(0, math.ceil((min(r, 6.0) - 0.5 - 0.4) / CELL))]
            if d.size:
                np.multiply.at(self.hits, (self._cells(ly + d * sa), self._cells(lx + d * ca)), _FADE)
            if r < v.lidar_max_range * 0.98:
                self.hits[self._ij(lx + r * ca, ly + r * sa)] = 1.0

    def cost_map(self, v, relax: float = 1.0) -> np.ndarray:
        """Current driving cost per cell (inf = blocked), for callers that choose their own goals.
        `relax` shrinks the clearance around obstacles; the safety supervisor still has the last word."""
        if self.hits is None:
            self._setup(v)
        self._integrate(v)
        return self._cost(relax)

    def moved(self, dx: float, dy: float) -> None:
        """The map in the next view has its origin `dx`, `dy` further on: take the remembered obstacles along."""
        if self.hits is None:
            return
        old, (di, dj) = self.hits, (int(round(dy / CELL)), int(round(dx / CELL)))
        self.hits = None  # `_setup` reads the slopes of the new map
        i, j = np.nonzero(old)
        ok = (i >= di) & (i < self.n + di) & (j >= dj) & (j < self.n + dj)
        self._carried = i[ok] - di, j[ok] - dj, old[i[ok], j[ok]]
        self.blocked = [(x - dx, y - dy, r) for x, y, r in self.blocked]
        self._spots = [(t, x - dx, y - dy) for t, x, y in self._spots]
        self._side_rate = {k: (r, t, x - dx, y - dy) for k, (r, t, x, y) in self._side_rate.items()}
        self.path, self._next_plan, self.goal, self._aim = [], 0.0, None, None
        self._hist.clear()
        self._track_log.clear()

    # ---- route -------------------------------------------------------------------------------
    def _cost(self, relax: float) -> np.ndarray:
        s, cost = self.settings, self.terrain_cost.copy()
        # Close to the friction angle the rover slides back faster than it climbs, so a long way round is quicker.
        cost += s.grip_cost * np.clip((self.slope / self.grip - 0.6) / 0.4, 0.0, 1.5) ** 2
        cost[self.steep] += 15.0
        hard, soft = np.zeros_like(cost, bool), np.zeros_like(cost)
        occ = np.argwhere(self.hits > 0.4)
        for di, dj, d in _disk(s.wide_berth_m):
            i, j = occ[:, 0] + di, occ[:, 1] + dj
            ok = (i >= 0) & (i < self.n) & (j >= 0) & (j < self.n)
            if d <= s.clearance_m * relax:
                hard[i[ok], j[ok]] = True
            else:
                np.maximum.at(soft, (i[ok], j[ok]), s.berth_cost * (1 - d / s.wide_berth_m))
        for bx, by, br in self.blocked:
            for di, dj, d in _disk(br + BODY_HALF * relax):
                i, j = self._ij(bx, by)
                if 0 <= i + di < self.n and 0 <= j + dj < self.n:
                    soft[i + di, j + dj] += 25.0
        edge = int(2.5 / CELL)
        hard[:edge], hard[-edge:], hard[:, :edge], hard[:, -edge:] = True, True, True, True
        cost += soft
        cost[hard] = np.inf
        return cost

    def _route(self, start, goal, cost) -> list[tuple[float, float]] | None:
        cost = cost.copy()
        s, g = self._ij(*start), self._ij(*goal)
        for di, dj, _ in _disk(0.6):  # the rover is already standing here
            i, j = s[0] + di, s[1] + dj
            if 0 <= i < self.n and 0 <= j < self.n and not np.isfinite(cost[i, j]):
                cost[i, j] = 30.0
        if not np.isfinite(cost[g]):  # goal cell itself looks occupied: aim for the nearest free cell
            near = [(d, g[0] + a, g[1] + b) for a, b, d in _disk(1.6)
                    if 0 <= g[0] + a < self.n and 0 <= g[1] + b < self.n and np.isfinite(cost[g[0] + a, g[1] + b])]
            if not near:
                return None
            g = min(near)[1:]
        # Cells as one number (row * n + column) and costs as a list: plain Python is much quicker on those than on
        # numpy scalars. Stepping over the left or right edge lands on the opposite one, which `_cost` always blocks.
        n, flat = self.n, cost.ravel().tolist()
        s, g, gi, gj = s[0] * n + s[1], g[0] * n + g[1], g[0], g[1]
        near_by = [(di * n + dj, w * 0.5) for di, dj, w in _NB]
        best, parent, heap, done, inf = {s: 0.0}, {}, [(0.0, s)], set(), math.inf
        while heap:
            _, u = heapq.heappop(heap)
            if u in done:
                continue
            if u == g:
                out = [g]
                while out[-1] != s:
                    out.append(parent[out[-1]])
                return [self._xy(*divmod(c, n)) for c in reversed(out)]
            done.add(u)
            here, cu = best[u], flat[u]
            for step, half in near_by:
                q = u + step
                if not 0 <= q < n * n or flat[q] == inf:
                    continue
                c = here + half * (cu + flat[q])
                if c < best.get(q, inf):
                    best[q], parent[q] = c, u
                    heapq.heappush(heap, (c + math.hypot(q // n - gi, q % n - gj), q))
        return None

    # ---- turning ---------------------------------------------------------------------------
    def turn_rate(self) -> float:
        """What turning in place really achieves here, rad/s."""
        return max(0.03, self._rate)

    def face(self, v, err: float) -> tuple[float, float]:
        """Turn in place by `err` for a caller that drives by itself, and get free when the turn stalls."""
        if self._recover:
            self.status = f"recover_{self._recover['kind']}"
            cmd = self._recovery_step(v)
            if cmd is not None:
                return cmd
        vx, wz = self.turn(v, err)
        if kind := self._stuck(v, vx, wz):
            self._start_recovery(v, kind)
            return self._recovery_step(v) or (0.0, 0.0)
        return vx, wz

    def turn(self, v, err: float) -> tuple[float, float]:
        """Turn in place by `err`. On a slope the wheels may bring the rover round one way and not the
        other, so measure the rate of each side and, at most once per turn, go the long way round when
        that is quicker. A slow turn is kept up and asked for harder: starting again loses more."""
        near = 1.0 if err > 0 else -1.0
        if self._try is None or v.t - self._turn_t > 0.5:
            self._try = self._long = self._shuttle = None
        if self._long is not None and abs(err) < 0.35:
            self._long = None
        side = self._long or near
        if self._shuttle is not None:
            self._turn_t = v.t
            return self._shuttle_step(v, side)
        if self._try is None or self._try[0] != side:
            self._try = (side, v.t, v.yaw)
        elif v.t - self._try[1] >= 3.0:
            rate = max(0.005, side * math.remainder(v.yaw - self._try[2], 2 * math.pi) / (v.t - self._try[1]))
            self._rate += 0.15 * (rate - self._rate)
            self._side_rate[side] = (rate, v.t, v.x, v.y)
            if self._long is None and abs(err) / rate > 1.3 * (2 * math.pi - abs(err)) / self._expected(v, -side) + 5.0:
                self._long = side = -side
            self._try = (side, v.t, v.yaw)
        self._turn_t = v.t
        if self._weak(v, side) and self._weak(v, -side):
            self._shuttle, self._long = (1.0, v.t, v.odom_total_m), None
            return self._shuttle_step(v, near)
        ask = self.settings.slow_turn_rate if self._expected(v, side) < 0.1 else self.settings.turn_rate
        return 0.0, side * min(1.0, ask / v.max_wz)

    def _weak(self, v, side: float) -> bool:
        """The last try to turn in place to this side hardly brought the rover round. Unlike `_expected` this also counts
        tries at other spots: motors too weak for this load and ground stay too weak."""
        return side in self._side_rate and self._side_rate[side][0] < self.settings.shuttle_below

    def _shuttle_step(self, v, side: float) -> tuple[float, float]:
        """Turn to `side` while driving a short leg forward, then one back. Rolling wheels are easier to push sideways, so
        weak motors that cannot turn the standing rover sometimes can turn the moving one."""
        way, t0, odo = self._shuttle
        blocked = v.t - t0 > 0.3 and v.safety_reason in ("rear_unseen", "obstacle_ahead")
        if blocked or v.odom_total_m - odo > SHUTTLE_M or v.t - t0 > SHUTTLE_S:
            way = -way
            self._shuttle = (way, v.t, v.odom_total_m)
        return way, side

    def _expected(self, v, side: float) -> float:
        r = self._side_rate.get(side)
        fresh = r is not None and v.t - r[1] < 60.0 and math.hypot(v.x - r[2], v.y - r[3]) < 1.0
        return r[0] if fresh else self.turn_rate()

    # ---- stall and slip --------------------------------------------------------------------
    def _stuck(self, v, vx: float, wz: float) -> str | None:
        self._hist.append((v.t, v.x, v.y, v.odom_total_m, vx, v.gnss_fix, wz, v.yaw))
        now = [h for h in self._hist if h[0] >= v.t - 3.0]
        if v.t - now[0][0] >= 2.8:
            if all(h[4] > 0.15 for h in now) and v.odom_total_m - now[0][3] < 0.12:
                return "stall"
        turn = [h for h in self._hist if h[0] >= v.t - 8.0]  # 1 deg/s is slow but it gets there
        if (v.t - turn[0][0] >= 7.8 and all(h[4] == 0 and h[6] * wz > 0 for h in turn)
                and abs(math.remainder(v.yaw - turn[0][7], 2 * math.pi)) < 0.06):
            return "turn_stall"
        fixes = {h[5].t: h[5] for h in self._hist if h[5] is not None}
        f = [fixes[k] for k in sorted(fixes)]
        if len(f) >= 12:
            a, b = f[:4], f[-4:]
            moved = math.hypot(np.mean([q.x for q in b]) - np.mean([q.x for q in a]),
                               np.mean([q.y for q in b]) - np.mean([q.y for q in a]))
            forward = sum(h[4] > 0.15 for h in self._hist) / len(self._hist)
            rolled = v.odom_total_m - self._hist[0][3]
            if forward > 0.8 and rolled * 0.7 - moved > 1.0 + 1.8 * f[-1].sigma_m:
                return "slip"
        return "slip" if self._spinning(v, vx) else None

    def _spinning(self, v, vx: float) -> bool:
        """The same test over 30 s, for a receiver too coarse for the short one: the wheels report a
        steady drive and the averaged fixes stay where they are."""
        if v.gnss_fix is None:
            return False
        if not self._track_log or v.gnss_fix.t > self._track_log[-1][0].t:
            self._track_log.append((v.gnss_fix, v.odom_total_m, vx > 0.15, v.yaw))
        log = list(self._track_log)
        if len(log) < 30 or sum(q[2] for q in log) < 26 or max(abs(math.remainder(q[3] - v.yaw, 2 * math.pi)) for q in log) > 0.7:
            return False
        a, b = log[:8], log[-8:]
        moved = math.hypot(*(np.mean([(q[0].x, q[0].y) for q in b], 0) - np.mean([(q[0].x, q[0].y) for q in a], 0)))
        rolled = np.mean([q[1] for q in b]) - np.mean([q[1] for q in a])
        return bool(moved < 0.4 * rolled - v.gnss_fix.sigma_m)

    def _start_recovery(self, v, kind: str) -> None:
        self.recoveries += 1
        here = math.tan(math.acos(max(-1.0, min(1.0, math.cos(v.roll) * math.cos(v.pitch)))))
        if kind in ("slip", "turn_stall") and here > 0.6 * GRIP_MIN:  # it does not hold here: count on less from now on
            self.grip = max(GRIP_MIN, min(self.grip, max(0.85 * self.grip, 1.1 * here)))
        if kind != "turn_stall":
            self.blocked.append((v.x + 0.75 * math.cos(v.yaw), v.y + 0.75 * math.sin(v.yaw), 0.35))
        # Alternate the first move, so a second attempt at the same spot is a different one.
        order = ["back", "turn"] if kind != "turn_stall" else [["back", "turn"], ["ahead", "turn"]][self.recoveries % 2]
        self._stalls = self._stalls + 1 if kind == "turn_stall" else 0
        # Same stall again: go further, the ground here is what stops the turn.
        self._recover = {"kind": kind, "todo": order, "side": 1.0 if self.recoveries % 2 else -1.0,
                         "dist": self.settings.back_off_m * min(4, max(1, self._stalls))}
        if kind != "turn_stall":
            self._spots = [q for q in self._spots if v.t - q[0] < DETOUR_MEMORY_S] + [(v.t, v.x, v.y)]
            n = sum(math.hypot(q[1] - v.x, q[2] - v.y) < DETOUR_NEAR for q in self._spots) - DETOUR_AFTER
            if n >= 0:  # one side twice, then the other: the first detour may have been too short
                self._recover.update(todo=["back", "look", "along"], side=1.0 if (n // 2) % 2 else -1.0,
                                     detour=DETOUR_M[min(n, 1)])
        self._phase(v)
        self._hist.clear()
        self._track_log.clear()
        self.path = []

    def _lane_open(self, v, length_m: float) -> bool:
        """The live scan shows a lane as wide as the rover ahead, and the map no steep ground on it."""
        a, rng = np.asarray(v.lidar_angles), np.asarray(v.lidar_ranges)
        ahead = (rng * np.cos(a))[np.abs(rng * np.sin(a)) < self.settings.clearance_m]
        if not v.lidar_valid or (ahead.size and ahead.min() < length_m + 0.4):
            return False
        return not any(self.steep[self._ij(v.x + d * math.cos(v.yaw), v.y + d * math.sin(v.yaw))]
                       for d in np.arange(0.0, length_m + CELL, CELL))

    def _phase(self, v) -> None:
        self._recover.update(t0=v.t, odo=v.odom_total_m, yaw=v.yaw, seen=(v.t, v.yaw))

    def _recovery_step(self, v) -> tuple[float, float] | None:
        r = self._recover
        while r["todo"]:
            now, moved = r["todo"][0], v.odom_total_m - r["odo"]
            if now == "turn":
                if abs(math.remainder(v.yaw - r["yaw"], 2 * math.pi)) < 0.6 and v.t - r["t0"] < 4.0:
                    return 0.0, r["side"] * self.settings.turn_rate / v.max_wz
            elif now == "look":
                turned = r["side"] * math.remainder(v.yaw - r["yaw"], 2 * math.pi)
                if v.t - r["seen"][0] > 4.0:  # something holds the rover on this side: look on the other one
                    if abs(math.remainder(v.yaw - r["seen"][1], 2 * math.pi)) < 0.06 and not r.get("other"):
                        r.update(side=-r["side"], other=True, t0=v.t, yaw=v.yaw)
                        turned = 0.0
                    r["seen"] = (v.t, v.yaw)
                if not (turned > 0.5 and self._lane_open(v, r["detour"])) and -0.5 < turned < 2.6 and v.t - r["t0"] < 20.0:
                    return 0.0, r["side"] * self.settings.turn_rate / v.max_wz
            elif now == "along":
                if moved < r["detour"] and v.t - r["t0"] < 5.0 * r["detour"] and self._lane_open(v, 0.3):
                    return 1.0, 0.0
            elif moved < r["dist"] and v.t - r["t0"] < 7.0 * r["dist"]:
                sign = -1.0 if now == "back" else 1.0
                if v.t - r["t0"] < 0.3 or v.safety_reason not in ("rear_unseen", "obstacle_ahead"):
                    return sign, 0.0
            r["todo"].pop(0)
            self._phase(v)
        self._recover, self._next_plan = None, 0.0
        return None

    # ---- main ------------------------------------------------------------------------------
    def act(self, view, goal: tuple[float, float] | None = None) -> tuple[float, float]:
        goal = tuple(goal or view.goal)
        if self.hits is None:
            self._setup(view)
        if goal != self.goal:
            self.goal, self._next_plan, self.path, self._aim = goal, 0.0, [], None
        self._integrate(view)
        if view.safety_fault or not view.lidar_valid:
            self.status = "sensor_hold"
            return 0.0, 0.0
        if math.hypot(goal[0] - view.x, goal[1] - view.y) < self.arrive_m:
            self.status = "arrived"
            return 0.0, 0.0
        if self._recover:
            self.status = f"recover_{self._recover['kind']}"
            cmd = self._recovery_step(view)
            if cmd is not None:
                return cmd
        if view.t >= self._next_plan:
            self._next_plan = view.t + 1.0
            self._replan(view, goal)
        if not self.path:
            self._no_route_since = self._no_route_since if self._no_route_since is not None else view.t
            self.status = "no_route"
            # Look around once: a different heading may reveal a gap. Then hold.
            return (0.0, 0.3) if view.t - self._no_route_since < 12.0 else (0.0, 0.0)
        self._no_route_since = None
        self.status = "driving"
        vx, wz = self._track(view)
        kind = self._stuck(view, vx, wz)
        if kind is None and view.safety_reason == "obstacle_ahead" and vx > 0:
            self._ahead += 1
            if self._ahead > 10:
                kind = "blocked"
        else:
            self._ahead = 0
        if kind:
            self._ahead = 0
            self._start_recovery(view, kind)
            return self._recovery_step(view) or (0.0, 0.0)
        return vx, wz

    def _replan(self, v, goal) -> None:
        """Keep the current route while it is still good: every needless turn costs traction."""
        here = (v.x, v.y)
        self.hits *= FORGET  # the estimate drifts, so an old hit is no longer where it was drawn
        cost = self._cost(1.0)
        if self.path:
            k = self._nearest(v)
            old = self._path_cost(cost, self.path[k:])
            off = math.hypot(self.path[k][0] - v.x, self.path[k][1] - v.y)
        new = self._route(here, goal, cost) or self._route(here, goal, self._cost(0.8)) or []
        if self.path and off < 0.9 and self.path[-1] == (new[-1] if new else None) \
                and old < self.settings.keep_route * self._path_cost(cost, new):
            return
        self.path, self._aim = new, None
        self.replans += 1

    def _nearest(self, v) -> int:
        return int(np.argmin([math.hypot(px - v.x, py - v.y) for px, py in self.path]))

    def _path_cost(self, cost, pts) -> float:
        c = [cost[self._ij(*p)] for p in pts]
        return float(np.sum(c)) * CELL if c else math.inf

    def _clear_line(self, cost, a, b) -> float:
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(2, int(d / (0.5 * CELL)) + 1)
        c = [cost[self._ij(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))] for t in np.linspace(0, 1, n)[1:]]
        return float(np.mean(c)) * d

    def _track(self, v) -> tuple[float, float]:
        """Head for the farthest route point that a straight line reaches at no extra cost."""
        k = self._nearest(v)
        if v.t >= self._aim_until or self._aim is None:
            cost, here = self._cost(0.8), (v.x, v.y)
            best = min(k + 3, len(self.path) - 1)
            for j in range(best + 1, min(k + 20, len(self.path)), 2):
                if self._clear_line(cost, here, self.path[j]) <= 1.1 * self._path_cost(cost, self.path[k:j + 1]) + 0.3:
                    best = j
            self._aim = self.path[best] if best < len(self.path) - 1 else self.goal
            self._aim_until = v.t + 1.0
        tx, ty = self._aim
        err = math.remainder(math.atan2(ty - v.y, tx - v.x) - v.yaw, 2 * math.pi)
        s = self.settings
        self.turning = abs(err) > (0.15 if self.turning else s.turn_above)
        wz = max(-s.turn_rate, min(s.turn_rate, s.trim_gain * err)) / v.max_wz
        if self.turning:
            return self.turn(v, err)
        # On a slope the rover slides downhill whenever the wheels steer, and faster than it climbs. So
        # hold the heading, let small errors be, and correct in one go when the error is worth it.
        self._trim = abs(err) > (0.06 if self._trim else s.trim_above)
        return max(0.5, math.cos(err)), wz if self._trim else 0.0
