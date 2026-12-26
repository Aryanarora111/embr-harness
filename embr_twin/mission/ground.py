"""Recognise a place by how the ground tilts the rover.

Roll and pitch, turned into map axes with the gyro heading, are the slope of the ground under the rover. The
slope differs from place to place, and the rover meets the same slope again when it comes back. So the
last few metres driven are laid over what was felt before, shifted a little every way, and the shifts
that fit say where the rover is. No position fix is needed. The idea is that of terrain-aided
navigation: Dean et al. 2008 (pitch and a road map, particle filter) and Wu et al. 2022, "Wheel-SLAM"
(roll angle, map made on the way, https://arxiv.org/abs/2211.03174).

What the ground is like is a Gaussian process: the slope of the map the rover was given, plus a
smooth difference learned from the slopes felt so far. Ground never visited has a wide spread and so says little,
and neighbouring samples count as the related evidence they are.

A sample remembers how well the rover knew its position when it was taken, and only samples clearly better known than
the rover is now may correct it, never to better than they were. Without that rule the rover corrects itself with
its own recent track, which repeats its error, and becomes sure of a wrong place. In effect it is the first
metres after the start, where the position is known, that later tell it the way home.

NOISE, SPREAD and LENGTH are DESIGN values fitted on recorded runs of this simulator. Real grass, ruts and the
rover's own tracks may repeat less well; one drive over the same line twice on the real rover settles it.
"""
from __future__ import annotations

import math

import numpy as np

STEP_M = 0.2  # one sample per this distance
SEGMENT = 15  # samples laid over the map together
NOISE = math.radians(0.7)  # the same place felt twice, any heading
SPREAD = math.radians(2.0)  # felt slope against the given map
LENGTH_M = 2.0  # how far that difference reaches
CHANGE = math.radians(1.3)  # slope change per metre: what a wrong position of an old sample costs
BIAS = math.radians(0.3)  # a sensor mounted a little askew tilts every reading, and turns with the rover
GRID_M, REACH_M = 0.2, 3.0
MAX_MAP = 400
BETTER = 0.6  # a sample may correct the rover when its sigma was below this share of the present one
MIN_NEAR = 5
DOUBT = 0.3  # chance that the ground does not repeat here at all: a rock, a rut, a slide in the middle of the stretch
FOOT = (0.45, 0.40)  # half length and width between the contacts


def felt_slope(roll: float, pitch: float, yaw: float) -> tuple[float, float]:
    """Height gained per metre towards +x and +y of the map."""
    nx, ny, nz = math.sin(pitch) * math.cos(roll), -math.sin(roll), math.cos(pitch) * math.cos(roll)
    c, s = math.cos(yaw), math.sin(yaw)
    return -(c * nx - s * ny) / nz, -(s * nx + c * ny) / nz


def map_slope(patch, x, y, yaw) -> np.ndarray:
    """The slope the given map has under a rover standing there; arrays in, (..., 2) out."""
    x, y, yaw = np.broadcast_arrays(np.asarray(x, float), y, yaw)
    h, n = patch.heights_local, patch.heights_local.shape[0]

    def height(px, py):
        c = np.clip((px + patch.half_size) / patch.spacing, 0.0, n - 1.001)
        r = np.clip((patch.half_size - py) / patch.spacing, 0.0, n - 1.001)
        i, j = r.astype(int), c.astype(int)
        a, b = c - j, r - i
        return (h[i, j] * (1 - a) + h[i, j + 1] * a) * (1 - b) + (h[i + 1, j] * (1 - a) + h[i + 1, j + 1] * a) * b

    c, s, (A, B) = np.cos(yaw), np.sin(yaw), FOOT
    fl, fr, rl, rr = (height(x + c * p * A - s * q * B, y + s * p * A + c * q * B) for p, q in ((1, 1), (1, -1), (-1, 1), (-1, -1)))
    f, w = (fl + fr - rl - rr) / (4 * A), (fl + rl - fr - rr) / (4 * B)
    return np.stack([c * f - s * w, s * f + c * w], -1)


def _kernel(a, b) -> np.ndarray:
    d = np.sqrt(((a[..., :, None, :] - b[..., None, :, :]) ** 2).sum(-1)) / LENGTH_M
    return SPREAD ** 2 * (1 + math.sqrt(3) * d) * np.exp(-math.sqrt(3) * d)


def _askew(a, b) -> np.ndarray:
    return BIAS ** 2 * np.cos(np.asarray(a)[:, None] - np.asarray(b)[None, :])


def _fit(cov, res) -> np.ndarray:
    """Log likelihood of the two slope components, per shift."""
    L = np.linalg.cholesky(cov)
    z = np.linalg.solve(L, res)
    return -0.5 * (z ** 2).sum((1, 2)) - 2.0 * np.log(np.diagonal(L, axis1=1, axis2=2)).sum(1)


class GroundMemory:
    def __init__(self) -> None:
        self.xy, self.rest, self.yaw, self.sigma = np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0), np.zeros(0)
        self.new: list[tuple] = []  # the stretch in progress: dead reckoning x, y, yaw, slope x, y, odometry variance
        self._last = None

    def feel(self, v, odom, odom_var: float) -> bool:
        """Take a sample when the rover has moved on. True when a stretch is complete."""
        p = (float(odom[0]), float(odom[1]))
        if self._last is not None and math.dist(p, self._last) < STEP_M or not (math.isfinite(v.roll) and math.isfinite(v.pitch)):
            return False
        self._last = p
        self.new.append((*p, v.yaw, *felt_slope(v.roll, v.pitch, v.yaw), odom_var))
        return len(self.new) >= SEGMENT

    def known_from(self, xy, sigma: float, reach: float = 4.0) -> tuple[float, float] | None:
        """The far end of the well-known track around `xy`: a rover that comes back along it can recognise the ground."""
        d = np.hypot(*(self.xy - np.asarray(xy)).T)
        ok = np.flatnonzero((self.sigma < sigma) & (d < reach) & (d > 1.0))
        return tuple(map(float, self.xy[ok[np.argmax(d[ok])]])) if len(ok) else None

    def locate(self, patch, odom, odom_var: float, xy, cov) -> tuple[np.ndarray, np.ndarray] | None:
        """Position and covariance of the rover now, given what it believed (`xy`, `cov`) and the stretch just driven.
        None when nothing remembered can help."""
        xy, now = np.asarray(xy), math.sqrt(0.5 * np.trace(cov))
        q = np.array(self.new)
        rel = q[:, :2] - np.asarray(odom)
        reach = min(REACH_M, max(3 * GRID_M, 3.0 * math.sqrt(np.linalg.eigvalsh(cov)[-1])))
        use = self.sigma < BETTER * now
        if use.any():
            gap = np.sqrt(((self.xy[:, None] - (xy + rel)[None]) ** 2).sum(-1)).min(1)
            use &= gap < reach + 0.5
        if use.sum() < MIN_NEAR:
            return None
        m, rest, yaw, sig = self.xy[use], self.rest[use], self.yaw[use], self.sigma[use]
        a = np.arange(-reach, reach + 1e-9, max(GRID_M / 2, reach / 15))
        shift = np.stack(np.meshgrid(a, a), -1).reshape(-1, 2)
        at = xy + shift[:, None, :] + rel[None]
        res = q[None, :, 3:5] - map_slope(patch, at[..., 0], at[..., 1], q[None, :, 2])
        slack = CHANGE ** 2 * np.maximum(0.0, odom_var - q[:, 5])  # the stretch itself is dead reckoning
        own = _kernel(rel, rel) + _askew(q[:, 2], q[:, 2]) + np.diag(NOISE ** 2 + slack)
        blind = _fit(np.broadcast_to(own, (len(at), *own.shape)), res)  # as if this ground were new
        L = np.linalg.cholesky(_kernel(m, m) + _askew(yaw, yaw) + np.diag(NOISE ** 2 + (CHANGE * sig) ** 2))
        Kqm = _kernel(at, np.broadcast_to(m, (len(at), *m.shape))) + _askew(q[:, 2], yaw)
        W = np.linalg.solve(L, Kqm.reshape(-1, len(m)).T).T.reshape(Kqm.shape)
        res = res - W @ np.linalg.solve(L, rest)
        fit = _fit(own - W @ W.transpose(0, 2, 1), res)
        fit = np.logaddexp(math.log(1.0 - DOUBT) + fit, math.log(DOUBT) + np.median(blind))
        logp = fit - 0.5 * np.einsum("ij,jk,ik->i", shift, np.linalg.inv(cov), shift)
        w = np.exp(logp - logp.max())
        w /= w.sum()
        mean = w @ shift
        d = shift - mean
        post = (w[:, None] * d).T @ d
        near = np.sqrt(((m[:, None] - (xy + mean + rel)[None]) ** 2).sum(-1)).min(1) < 1.0
        source = float(np.sqrt(np.mean(sig[near] ** 2))) if near.any() else float(sig.max())
        val, vec = np.linalg.eigh(post)  # no direction may become better known than the samples were
        return xy + mean, vec @ np.diag(np.maximum(val, source ** 2)) @ vec.T

    def remember(self, patch, odom, odom_var: float, xy, sigma: float) -> None:
        """Keep the stretch, at the position now believed. The least certain samples go when it gets too much."""
        q = np.array(self.new)
        at = q[:, :2] - np.asarray(odom) + np.asarray(xy)
        self.xy = np.vstack([self.xy, at])
        self.rest = np.vstack([self.rest, q[:, 3:5] - map_slope(patch, at[:, 0], at[:, 1], q[:, 2])])
        self.yaw = np.append(self.yaw, q[:, 2])
        self.sigma = np.append(self.sigma, np.sqrt(sigma ** 2 + np.maximum(0.0, odom_var - q[:, 5])))
        if len(self.xy) > MAX_MAP:
            keep = np.sort(np.argsort(self.sigma, kind="stable")[:MAX_MAP])
            self.xy, self.rest, self.yaw, self.sigma = self.xy[keep], self.rest[keep], self.yaw[keep], self.sigma[keep]
        self.new = []
