"""Turn a SceneSample into MuJoCo bodies with real collision and mass.

  * tree trunks: static cylinders (collide, block the lidar); canopy: visual only
  * rocks: anchored ellipsoids, or free bodies with mass from rock density when small and
    within `free_corridor_m` of the start-goal line (the rover can push or climb them)
  * logs: static capsules lying on the ground
Collision masks follow upstream: static world 1/2, free bodies 3/3, rover 2/1.
"""
from __future__ import annotations

import math

from embr_twin.scene.priors import SceneSample

TRUNK_RGBA = "0.36 0.25 0.16 1"
CANOPY_RGBA = "0.16 0.33 0.14 0.92"
ROCK_RGBA = "0.52 0.50 0.47 1"
FREE_ROCK_RGBA = "0.62 0.58 0.52 1"
LOG_RGBA = "0.42 0.32 0.22 1"
COLLIDE_TRUNK_M = 3.0  # collision cylinder height; the rest of the tree is visual


def _seg_dist(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def scene_xml(scene: SceneSample, goal: tuple[float, float] = (0.0, 0.0), free_corridor_m: float = 6.0) -> str:
    out: list[str] = []
    for i, t in enumerate(scene.trees):
        r = t.dbh / 2
        hc = min(COLLIDE_TRUNK_M, t.height) / 2
        out.append(f'<geom name="obs_tree{i}" type="cylinder" size="{r:.3f} {hc:.3f}" '
                   f'pos="{t.x:.3f} {t.y:.3f} {t.z + hc - 0.2:.3f}" rgba="{TRUNK_RGBA}" '
                   'friction="0.8 0.005 0.0001" contype="1" conaffinity="2" group="0"/>')
        upper = max(t.height - 2 * hc, 0.1) / 2
        out.append(f'<geom name="viz_trunk{i}" type="cylinder" size="{0.8 * r:.3f} {upper:.3f}" '
                   f'pos="{t.x:.3f} {t.y:.3f} {t.z + 2 * hc + upper - 0.2:.3f}" rgba="{TRUNK_RGBA}" '
                   'contype="0" conaffinity="0" group="1"/>')
        cr = max(1.2, 0.18 * t.height)
        out.append(f'<geom name="viz_canopy{i}" type="ellipsoid" size="{cr:.2f} {cr:.2f} {0.35 * t.height:.2f}" '
                   f'pos="{t.x:.3f} {t.y:.3f} {t.z + 0.62 * t.height:.2f}" rgba="{CANOPY_RGBA}" '
                   'contype="0" conaffinity="0" group="1"/>')
    for i, k in enumerate(scene.rocks):
        free = k.free and min(_seg_dist(k.x, k.y, 0, 0, *goal), math.hypot(k.x, k.y)) < free_corridor_m
        geom = (f'type="ellipsoid" size="{k.rx:.3f} {k.ry:.3f} {k.rz:.3f}" '
                f'friction="{k.friction:.2f} 0.005 0.0001"')
        if free:
            if k.rolling > 0:
                # condim 6 gives rolling resistance; without it a smooth ellipsoid rolls off like a wheel.
                # priority 2 beats the ground's 1, so the rock's own values decide its ground contacts.
                roll = k.rolling * min(k.rx, k.ry)
                geom = (f'type="ellipsoid" size="{k.rx:.3f} {k.ry:.3f} {k.rz:.3f}" condim="6" priority="2" '
                        f'friction="{k.friction:.2f} {roll:.4f} {roll:.4f}"')
            out.append(f'<body name="obs_rock{i}" pos="{k.x:.3f} {k.y:.3f} {k.z if k.z_drop is None else k.z_drop:.3f}" euler="0 0 {k.yaw:.3f}">'
                       f'<freejoint/><geom name="obs_rock{i}" {geom} mass="{k.mass:.3f}" rgba="{FREE_ROCK_RGBA}" '
                       'contype="3" conaffinity="3" group="0"/></body>')
        else:
            out.append(f'<geom name="obs_rock{i}" {geom} pos="{k.x:.3f} {k.y:.3f} {k.z:.3f}" '
                       f'euler="0 0 {k.yaw:.3f}" rgba="{ROCK_RGBA}" contype="1" conaffinity="2" group="0"/>')
    for i, g in enumerate(scene.logs):
        dx, dy = 0.5 * g.length * math.cos(g.yaw), 0.5 * g.length * math.sin(g.yaw)
        z0, z1 = (g.z, g.z) if g.z0 is None else (g.z0, g.z1)
        out.append(f'<geom name="obs_log{i}" type="capsule" size="{g.radius:.3f}" '
                   f'fromto="{g.x - dx:.3f} {g.y - dy:.3f} {z0:.3f} {g.x + dx:.3f} {g.y + dy:.3f} {z1:.3f}" '
                   f'rgba="{LOG_RGBA}" friction="0.7 0.005 0.0001" contype="1" conaffinity="2" group="0"/>')
    return "\n    ".join(out)
