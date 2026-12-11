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
# ASSUMED effective rolling resistance (rolling-friction length / radius) of a loose stone.
# Real stones are angular, not smooth ellipsoids; they start to move at roughly 25-30 deg on soil,
# so the smooth ellipsoid gets coeff ~ tan(27 deg) ~ 0.5 so that it stays put below that slope
# (static condition: coeff * r >= r * tan(slope)). Estimate by tilting a board of soil with stones on it.
ROCK_ROLLING_COEFF = 0.5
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
            zd = k.z_drop if k.z_drop is not None else k.z
            # Rolling resistance (condim 6), see ROCK_ROLLING_COEFF. Without it a smooth ellipsoid
            # rolls downhill on its edge like a wheel even on gentle slopes.
            roll = ROCK_ROLLING_COEFF * min(k.rx, k.ry)
            # priority 2 > the ground's 1, so this rock's friction and condim decide its ground contacts
            fgeom = (f'type="ellipsoid" size="{k.rx:.3f} {k.ry:.3f} {k.rz:.3f}" condim="6" priority="2" '
                     f'friction="{k.friction:.2f} {roll:.4f} {roll:.4f}"')
            out.append(f'<body name="obs_rock{i}" pos="{k.x:.3f} {k.y:.3f} {zd:.3f}" euler="0 0 {k.yaw:.3f}">'
                       f'<freejoint/><geom name="obs_rock{i}" {fgeom} mass="{k.mass:.3f}" rgba="{FREE_ROCK_RGBA}" '
                       'contype="3" conaffinity="3" group="0"/></body>')
        else:
            out.append(f'<geom name="obs_rock{i}" {geom} pos="{k.x:.3f} {k.y:.3f} {k.z:.3f}" '
                       f'euler="0 0 {k.yaw:.3f}" rgba="{ROCK_RGBA}" contype="1" conaffinity="2" group="0"/>')
    for i, g in enumerate(scene.logs):
        dx, dy = 0.5 * g.length * math.cos(g.yaw), 0.5 * g.length * math.sin(g.yaw)
        z0 = g.z if g.z0 is None else g.z0
        z1 = g.z if g.z1 is None else g.z1
        out.append(f'<geom name="obs_log{i}" type="capsule" size="{g.radius:.3f}" '
                   f'fromto="{g.x - dx:.3f} {g.y - dy:.3f} {z0:.3f} {g.x + dx:.3f} {g.y + dy:.3f} {z1:.3f}" '
                   f'rgba="{LOG_RGBA}" friction="0.7 0.005 0.0001" contype="1" conaffinity="2" group="0"/>')
    return "\n    ".join(out)
