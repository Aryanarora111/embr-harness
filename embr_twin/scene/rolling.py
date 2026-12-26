"""One world for a long drive, though the simulator only holds one patch of it at a time.

`RollingWorld` stands in for a ScenePrior. Each time the patch moves on, it lays the new sample over the ground and the
objects that were already there: what the two patches share stays as it was, loose rocks where the rover pushed them, and
only the strip that comes into view is new. Friction is drawn again for each patch, because the priors describe it as a
spread between places.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from embr_twin.distributions import draw
from embr_twin.geo.dem import Patch
from embr_twin.scene.priors import SceneSample, ScenePrior

GRID_M = 2.0  # patches move by multiples of this, so that their height grids and the planner's cells coincide
FADE_M = 4.0  # the error of the known ground runs into that of the new strip over this width


class RollingWorld:
    def __init__(self, prior: ScenePrior, trail_xy: np.ndarray | None = None, block_every_m: float = 28.0, seed: int = 0) -> None:
        """`trail_xy` (absolute): each `block_every_m` of it is blocked by a log with the prior's probability."""
        self.base, self.spec, self.name = prior, prior.spec, prior.name
        self.scene: SceneSample | None = None
        self._count = 0
        self.blocks = self._blocks(trail_xy, block_every_m, np.random.default_rng([seed, 77])) if trail_xy is not None else []

    def _blocks(self, xy, every: float, rng) -> list[tuple]:
        sc = self.spec.get("scenarios")
        if not sc:
            return []
        s, out = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]), []
        for a in np.arange(0.0, s[-1] - every / 2, every):
            hit = rng.uniform() < draw(sc["blocked_trail_probability"], rng)
            d, turn = a + rng.uniform(0.35, 0.65) * every, rng.normal(0, 0.2)
            size = float(draw(sc["blocked_log_length_m"], rng)), float(draw(self.spec["logs"]["diameter_m"], rng)) / 2
            if hit:
                p, q = (np.array([np.interp(d + o, s, xy[:, i]) for i in (0, 1)]) for o in (-1.0, 1.0))
                out.append((*(0.5 * (p + q)), *size, math.atan2(*(q - p)[::-1]) + math.pi / 2 + turn))
        return out

    def objects(self) -> list[tuple[str, object]]:
        """Every tree, rock and log of the present patch; `uid` stays with an object from patch to patch."""
        s = self.scene
        return [(k, o) for k, q in (("tree", s.trees), ("rock", s.rocks), ("log", s.logs)) for o in q]

    def rocks_moved(self, where: dict[int, tuple[float, float]]) -> None:
        """Loose rocks (by index) now lie at these places."""
        h = self.scene.truth.height_local
        for i, (x, y) in where.items():
            r = self.scene.rocks[i]
            by = h(x, y) - h(r.x, r.y)
            r.x, r.y, r.z = x, y, r.z + by
            r.z_drop = None if r.z_drop is None else r.z_drop + by

    def sample(self, belief: Patch, rng, keep_clear=(), objects: bool = True, terrain_error: bool = True) -> SceneSample:
        new, old = self.base.sample(belief, rng, [], objects, terrain_error), self.scene
        old_ground = new.truth
        if old is not None:
            de, dn = belief.centre_E - old.belief.centre_E, belief.centre_N - old.belief.centre_N
            if max(abs(q / GRID_M - round(q / GRID_M)) for q in (de, dn)) > 1e-6:
                raise ValueError(f"the patch moved by {de:.2f}, {dn:.2f} m, not by multiples of {GRID_M} m")
            new.truth = self._ground(belief, new.truth, old, de, dn)
            for name in ("trees", "rocks", "logs"):
                fresh = [self._put(o, 0.0, 0.0, old_ground, new.truth) for o in getattr(new, name)
                         if max(abs(o.x + de), abs(o.y + dn)) > old.belief.half_size - 1.0]
                kept = [self._put(o, de, dn, old.truth, new.truth) for o in getattr(old, name)
                        if max(abs(o.x - de), abs(o.y - dn)) < belief.half_size - 1.0]
                setattr(new, name, kept + fresh)
            new.reclassified = []
        for x, y, length, radius, yaw in self.blocks if objects else []:
            x, y = x - belief.centre_E, y - belief.centre_N
            seen = old is not None and max(abs(x + de), abs(y + dn)) < old.belief.half_size - 5.0
            if max(abs(x), abs(y)) < belief.half_size - 5.0 and not seen:
                new.logs.append(self.base._log(new.truth, float(x), float(y), length, radius, float(yaw)))
                new.blocked_trail = True
        self.scene = new
        for _, o in self.objects():
            if not hasattr(o, "uid"):
                o.uid, self._count = self._count, self._count + 1
        return new

    @staticmethod
    def _ground(belief: Patch, drawn: Patch, old: SceneSample, de: float, dn: float) -> Patch:
        n, sp, half = belief.heights_local.shape[0], belief.spacing, belief.half_size
        r, c = np.meshgrid(np.arange(n) - round(dn / sp), np.arange(n) + round(de / sp), indexing="ij")
        shared = (r >= 0) & (r < n) & (c >= 0) & (c < n)
        w = np.clip((half - np.maximum(abs(c * sp - half), abs(half - r * sp))) / FADE_M, 0.0, 1.0) * shared
        r, c = np.clip(r, 0, n - 1), np.clip(c, 0, n - 1)
        was = (old.truth.heights_local - old.belief.heights_local)[r, c]
        h = belief.heights_local + w * was + (1.0 - w) * (drawn.heights_local - belief.heights_local)
        return Patch(h, sp, half, belief.centre_E, belief.centre_N, belief.H0, belief.roughness_m)

    @staticmethod
    def _put(o, de: float, dn: float, was: Patch, now: Patch):
        """The object on the new patch, as high above the ground as it was."""
        q = copy.copy(o)
        q.x, q.y = o.x - de, o.y - dn
        by = now.height_local(q.x, q.y) - was.height_local(o.x, o.y)
        for name in ("z", "z_drop", "z0", "z1"):
            if getattr(o, name, None) is not None:
                setattr(q, name, getattr(o, name) + by)
        return q
