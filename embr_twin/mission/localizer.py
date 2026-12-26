"""Position filter of the search mission: one linear Kalman filter over the rover and what it has seen.

State: rover x, y; two slide coefficients; the lasting part of the receiver's error, x, y; x, y of
every hot spot looked at. Heading comes from the gyro and is taken as known, so every equation is
linear and the filter keeps the correlations: a fix that moves the rover also moves the spots seen a moment ago, and a spot seen a second time corrects
the rover (loop closure).

Motion. Recorded development runs show that wheel distance is good while the rover drives straight
(0.08 m per 5 s) and poor while it turns: a skid turn on a slope slides downhill by 1-2 m per radian,
which the wheels do not see. The slide is modelled as speed `k * u`, u being the downhill direction
from the IMU (saturating with slope), with separate k along and across the body. Both k start from
values fitted in this simulator and are estimated further from the position fixes of the run itself.
They are DESIGN values, not measurements of the real rover.

Input is what the MissionView holds: wheel and gyro dead reckoning, attitude, position fixes, and the
turn command the mission itself gave.
"""
from __future__ import annotations

import collections
import math
from dataclasses import replace

import numpy as np

from embr_twin.mission.ground import GroundMemory

SLIDE = (0.20, 0.05)  # m/s along and across the body at full turning effort
SLIDE_SD = (0.10, 0.05)
SLOPE_KNEE = 0.034  # rad; above this slope the slide speed stops growing
FULL_TURN = 0.315  # rad/s of commanded turning at which every contact slides
TURN_Q = 0.12  # m^2 per second of turning, per axis: what the slide model leaves over, with the rare long slides
DRIVE_SD = 0.07  # m per square root of metre driven straight
GATE = 4.0

DRIFT_SHARE, DRIFT_TAU_S, DRIFT_FIXES = 0.9, 60.0, 20.0  # assumed before the receiver has been seen at work, and how many fixes that counts for
LAGS = (1, 5, 20, 60)  # fixes apart
REPEATS = 0.6  # share of a look at known ground that the look before already told; its error came out the same again in recorded runs


class FixQuality:
    """How much of a receiver's error lasts, and for how long. Under trees it is wrong the same way for minutes, so averaging
    does not help as it would for independent errors. Two fixes some seconds apart, minus the distance driven, show it:
    what lasts cancels."""

    def __init__(self) -> None:
        self._log = collections.deque(maxlen=max(LAGS) + 1)
        self._sum = {k: [DRIFT_FIXES * (1.0 - DRIFT_SHARE * math.exp(-k / DRIFT_TAU_S)), DRIFT_FIXES] for k in LAGS}
        self.share, self.tau = DRIFT_SHARE, DRIFT_TAU_S

    def learn(self, fix, odom) -> None:
        self._log.append((fix.x - odom[0], fix.y - odom[1], fix.sigma_m))
        corr = {}
        for k in LAGS:
            if len(self._log) > k:
                a, b = self._log[-1 - k], self._log[-1]
                self._sum[k][0] += ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) / (2.0 * (a[2] ** 2 + b[2] ** 2))
                self._sum[k][1] += 1.0
            c, n = 1.0 - self._sum[k][0] / self._sum[k][1], self._sum[k][1]
            if c > 2.0 / math.sqrt(2.0 * n):  # more than chance
                corr[k] = c
        self.share = min(0.98, max(corr.values(), default=0.0))
        far = max(corr, default=None)
        fall = math.log(self.share / corr[far]) if far else 0.0
        self.tau = min(600.0, max(10.0, far / fall if fall > 0 else 10.0 * far)) if far else 10.0


class Localizer:
    def __init__(self) -> None:
        self.started = False

    def start(self, v) -> None:
        self.started, self.t = True, v.t
        self.s = np.array([v.x, v.y, *SLIDE, 0.0, 0.0])
        self.P = np.diag([v.pose_sigma_m ** 2] * 2 + [q * q for q in SLIDE_SD] + [0.0, 0.0])  # no fix yet, no error of it
        self.tracks: list[int] = []
        self._raw, self.odom = (v.odom_x, v.odom_y), np.array([v.odom_x, v.odom_y])
        self.odom_var = 0.0  # grows with dead reckoning, never shrinks: differences price a time span
        self._last_fix_t = 0.0
        self._fix_t = v.gnss_fix.t if v.gnss_fix is not None else -math.inf
        self._streak = 0
        self.ground, self.quality, self._white = GroundMemory(), FixQuality(), math.inf
        self._told = 0.0  # 1/m^2: what the position now owes to looks at known ground

    def moved(self, dx: float, dy: float) -> None:
        """The origin of the map is `dx`, `dy` further on now."""
        d = np.array([dx, dy])
        self.s[:2] -= d
        self.s[6:] -= np.tile(d, len(self.tracks))
        self.ground.xy = self.ground.xy - d

    # ---- rover -----------------------------------------------------------------------------
    def update(self, v, wz: float):
        """Advance to this view. `wz` is the turn rate commanded since the last one, rad/s. Returns the
        view with the filter's position and with dead reckoning corrected for the slide."""
        if not self.started:
            self.start(v)
        dt = v.t - self.t
        if dt > 0:
            self._predict(v, wz, dt)
        fix = v.gnss_fix
        if fix is not None and fix.t > self._fix_t:
            self._fix_t = fix.t
            self._correct(fix)
        self._feel(v)
        return replace(v, x=float(self.s[0]), y=float(self.s[1]), pose_sigma_m=self.sigma_m,
                       odom_x=float(self.odom[0]), odom_y=float(self.odom[1]))

    def _predict(self, v, wz: float, dt: float) -> None:
        step = np.array([v.odom_x - self._raw[0], v.odom_y - self._raw[1]])
        self._raw, self.t = (v.odom_x, v.odom_y), v.t
        q = DRIVE_SD ** 2 * float(np.hypot(*step)) + 2e-5
        effort = min(1.0, abs(wz) / FULL_TURN) * dt if v.probe_state == "STOWED" else 0.0
        if dt > 1.0:  # someone else drove: the commands are unknown, so price the span as turning
            q += TURN_Q * dt
        elif effort > 0 and math.isfinite(v.roll) and math.isfinite(v.pitch):
            h = np.array([math.cos(v.yaw), math.sin(v.yaw)])
            side = np.array([-h[1], h[0]])
            fwd, lat = math.sin(v.pitch), -math.sin(v.roll)  # downhill, in the body frame
            n = math.sqrt(fwd * fwd + lat * lat + SLOPE_KNEE ** 2)
            B = effort / n * np.column_stack([fwd * h, lat * side])
            step = step + B @ self.s[2:4]
            F = np.eye(len(self.s))
            F[:2, 2:4] = B
            self.P = F @ self.P @ F.T
            q += TURN_Q * effort
        self.s[:2] += step
        self.odom += step
        self.odom_var += q
        self._blur(q)

    def _correct(self, fix) -> None:
        """A fix is the position, plus an error that lasts (states 4 and 5), plus one that is new every time."""
        q = self.quality
        q.learn(fix, self.odom)
        lasting = q.share * fix.sigma_m ** 2
        keep = 0.0 if self._white == math.inf else math.exp(-max(0.0, fix.t - self._last_fix_t) / q.tau)
        self._last_fix_t, self._white = fix.t, max(1.0 - q.share, 0.02) * fix.sigma_m ** 2
        F = np.eye(len(self.s))
        F[4, 4] = F[5, 5] = keep
        self.s = F @ self.s
        self.P = F @ self.P @ F.T
        self.P[4, 4] += (1.0 - keep ** 2) * lasting
        self.P[5, 5] += (1.0 - keep ** 2) * lasting
        H = np.zeros((2, len(self.s)))
        H[0, 0] = H[1, 1] = H[0, 4] = H[1, 5] = 1.0
        z, r2 = np.array([fix.x, fix.y]) - H @ self.s, self._white
        s2 = 0.5 * float(np.trace(H @ self.P @ H.T)) + r2
        if z @ z > GATE ** 2 * s2:
            self._streak += 1
            if self._streak < 3:
                return
            self._open(float(z @ z))  # three in a row: the dead reckoning is the wrong one
        self._streak = 0
        self._fuse(H, z, r2)

    def _feel(self, v) -> None:
        """Every few metres, lay the slopes just felt over those felt before (ground.py)."""
        if v.prior_map is not None and self.ground.feel(v, self.odom, self.odom_var):
            self.recognise(v)

    def recognise(self, v) -> None:
        """Use the stretch just driven now, for instance on arrival, if it is long enough to say anything."""
        if len(self.ground.new) < 5:
            return
        got = self.ground.locate(v.prior_map, self.odom, self.odom_var, self.s[:2], self.P[:2, :2])
        if got is not None:
            self._settle(*self._unheard(*got))
        self.ground.remember(v.prior_map, self.odom, self.odom_var, self.s[:2], self.sigma_m)

    def _unheard(self, xy, cov):
        """The part of a look at known ground that is news. Going over the same ground again gives the same answer with the
        same error, so it may renew what driving has blurred since, but not add up to certainty."""
        P, at = self.P[:2, :2], self.s[:2]
        gain = 2.0 / np.trace(cov) - 1.0 / self.sigma_m ** 2
        if gain <= 0.0:
            return xy, cov
        a = max(0.0, gain - REPEATS * self._told) / gain
        self._told += a * gain
        A, B = np.linalg.inv(P), np.linalg.inv(cov)
        cov = np.linalg.inv((1.0 - a) * A + a * B)
        return cov @ ((1.0 - a) * A @ at + a * B @ np.asarray(xy)), cov

    def _settle(self, xy, cov) -> None:
        """The rover is now believed at `xy` with `cov`; everything correlated with it follows."""
        K = np.linalg.solve(self.P[:2, :2], self.P[:2]).T
        self.s = self.s + K @ (np.asarray(xy) - self.s[:2])
        self.P = self.P - K @ (self.P[:2, :2] - cov) @ K.T
        self.P = 0.5 * (self.P + self.P.T)

    def _open(self, d2: float) -> None:
        self._blur(0.5 * d2)

    def _blur(self, q: float) -> None:
        """The rover's own position gets less certain, and what the ground told it goes stale at the same rate."""
        before = self.sigma_m ** 2
        self.P[0, 0] += q
        self.P[1, 1] += q
        self._told *= before / self.sigma_m ** 2

    def _fuse(self, H, z, r2: float) -> None:
        S = H @ self.P @ H.T + r2 * np.eye(2)
        K = np.linalg.solve(S, H @ self.P).T
        self.s = self.s + K @ z
        self.P = self.P - K @ S @ K.T
        self.P = 0.5 * (self.P + self.P.T)

    def time_to(self, sigma: float) -> float:
        """Seconds of standing still until the fixes alone bring the position to `sigma`, at one fix a second."""
        if self.quality.share > 0.2:  # most of the error lasts longer than anyone wants to wait
            return 0.0 if self.sigma_m <= sigma else math.inf
        return max(0.0, self._white * (1.0 / sigma ** 2 - 1.0 / self.sigma_m ** 2))

    @property
    def sigma_m(self) -> float:
        """Position standard deviation per axis."""
        return math.sqrt(0.5 * (self.P[0, 0] + self.P[1, 1]))

    # ---- hot spots -------------------------------------------------------------------------
    def _i(self, track: int) -> int:
        return 6 + 2 * self.tracks.index(track)

    def _H(self, a: int, b: int):
        """Rows for position a minus position b."""
        H = np.zeros((2, len(self.s)))
        H[0, a] = H[1, a + 1] = 1.0
        H[0, b] = H[1, b + 1] = -1.0
        return H

    def _grow(self, track: int, xy, G, r2: float) -> None:
        n = len(self.s)
        P = np.zeros((n + 2, n + 2))
        P[:n, :n] = self.P
        P[n:, :n] = G @ self.P
        P[:n, n:] = P[n:, :n].T
        P[n:, n:] = G @ self.P @ G.T + r2 * np.eye(2)
        self.s, self.P = np.append(self.s, xy), P
        self.tracks.append(track)

    def observe(self, track: int, rel, sigma: float) -> None:
        """A spot was measured at `rel` (map axes) from the rover. The first time it is added."""
        rel = np.asarray(rel, float)
        if track not in self.tracks:
            G = np.zeros((2, len(self.s)))
            G[0, 0] = G[1, 1] = 1.0
            return self._grow(track, self.s[:2] + rel, G, sigma ** 2)
        i = self._i(track)
        self._fuse(self._H(i, 0), rel - (self.s[i:i + 2] - self.s[:2]), sigma ** 2)

    def agrees(self, track: int, rel, sigma: float, gate: float = 3.5) -> bool:
        i = self._i(track)
        H, d = self._H(i, 0), np.asarray(rel, float) - (self.s[i:i + 2] - self.s[:2])
        return float(d @ np.linalg.solve(H @ self.P @ H.T + sigma ** 2 * np.eye(2), d)) <= gate ** 2

    def place(self, track: int, xy, sigma: float) -> None:
        """A spot known from before this run, at a map position."""
        if track not in self.tracks:
            self._grow(track, np.asarray(xy, float), np.zeros((2, len(self.s))), sigma ** 2)

    def where(self, track: int) -> tuple[float, float]:
        i = self._i(track)
        return float(self.s[i]), float(self.s[i + 1])

    def spread(self, a: int, b: int | None = None) -> float:
        """Standard deviation per axis of the offset between two spots, or of a spot from the rover."""
        H = self._H(self._i(a), 0 if b is None else self._i(b))
        return math.sqrt(max(0.0, 0.5 * float(np.trace(H @ self.P @ H.T))))

    def spot_sigma(self, track: int) -> float:
        i = self._i(track)
        return math.sqrt(0.5 * (self.P[i, i] + self.P[i + 1, i + 1]))

    def join(self, keep: int, drop: int, sigma: float = 0.3, gate: float = 3.5) -> bool:
        """Both tracks are the same spot. Pull them together, which also corrects the rover, unless their
        distance says the pairing is doubtful; then only forget the second one."""
        a, b = self._i(keep), self._i(drop)
        H, d = self._H(a, b), self.s[b:b + 2] - self.s[a:a + 2]
        S = H @ self.P @ H.T + sigma ** 2 * np.eye(2)
        ok = float(d @ np.linalg.solve(S, d)) <= gate ** 2
        if ok:
            self._fuse(H, d, sigma ** 2)
        self.forget(drop)
        return ok

    def forget(self, track: int) -> None:
        if track in self.tracks:
            i = self._i(track)
            self.s = np.delete(self.s, [i, i + 1])
            self.P = np.delete(np.delete(self.P, [i, i + 1], 0), [i, i + 1], 1)
            self.tracks.remove(track)
