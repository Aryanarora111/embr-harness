"""The only module that reaches into upstream `embr_local_sim` internals.

Three narrow hooks, all inactive unless asked for:
  * build_mjcf: a WorldSpec with extras["hfield"] gets a MuJoCo heightfield instead of the
    flat floor plane.
  * apply_body: parameters set with `param_overrides(...)` are applied after the body's own
    defaults (the CAD body otherwise resets torque, mass and gains to its bundled values).
  * chassis_inertial(...): the CAD body gets a real COM and inertia tensor instead of a box centred
    on the wheel axles, and the roller springs scale with the mass (see _with_inertial).

If upstream changes these functions, this file and its tests are what break.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
from typing import Any, Iterator

from embr_local_sim import body as _body
from embr_local_sim import physics as _physics
from embr_local_sim.model import RobotParams, WorldSpec

HFIELD_NAME = "terrain"
ELEVATION_RANGE_M = 80.0  # fixed so patches can be swapped without recompiling
BASE_Z_M = 2.0
TERRAIN_TEXTURE = "embr_terrain_tex"
TEXTURE_PX = 512

_FLOOR_RE = re.compile(r'<geom name="floor" type="plane"[^>]*/>', re.S)
_overrides: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar("embr_param_overrides", default={})
_inertial: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("embr_chassis_inertial", default=None)
_orig_build_mjcf = _physics.build_mjcf
_orig_apply_body = _body.apply_body


_INERTIAL_RE = re.compile(r'(<freejoint name="root_free"/>\s*)<inertial [^>]*/>')
_SUSP_RE = re.compile(r'(<joint name="susp_[^>]*?stiffness=")([\d.]+)("[^>]*?damping=")([\d.]+)(")')
UPSTREAM_CAD_MASS_KG = 4.2  # chassis + rollers the upstream roller springs were chosen for


def _with_inertial(xml: str, robot: RobotParams, spec: dict[str, Any]) -> str:
    """Put a measured or estimated chassis COM and inertia into the model.

    The tensor is given for `mass_kg` and scales with whatever mass the run uses. Upstream's roller
    springs (ASSUMED, 700 N/m) hold a 4 kg chassis; under 30-50 kg they bottom out and the belly plate
    rests on the ground. Springs and dampers therefore scale with mass, which keeps the sag and the
    bounce frequency upstream chose. The real rover's compliance is unknown either way.
    """
    k = robot.chassis_mass / float(spec["mass_kg"])
    com = " ".join(f"{float(v):.6f}" for v in spec["com_m"])
    tensor = " ".join(f"{k * float(v):.8e}" for v in spec["inertia_kg_m2"])
    xml, n = _INERTIAL_RE.subn(rf'\g<1><inertial pos="{com}" mass="{robot.chassis_mass}" fullinertia="{tensor}"/>', xml)
    r = (robot.chassis_mass + 4 * robot.wheel_mass) / UPSTREAM_CAD_MASS_KG
    xml, m = _SUSP_RE.subn(lambda g: f"{g[1]}{float(g[2]) * r:.3f}{g[3]}{float(g[4]) * r:.3f}{g[5]}", xml)
    if n != 1 or m != 4:
        raise RuntimeError("the upstream CAD body changed: chassis inertial or roller springs not found")
    return xml


def _build_mjcf(robot: RobotParams, world: WorldSpec | None = None) -> str:
    xml = _orig_build_mjcf(robot, world)
    inertial = _inertial.get()
    if inertial:
        xml = _with_inertial(xml, robot, inertial)
    spec = (world.extras or {}).get("hfield") if world is not None else None
    if not spec:
        return xml
    n, half = int(spec["n"]), float(spec["half_size"])
    mu = " ".join(str(v) for v in robot.floor_friction)
    # priority 1: the ground's friction decides wheel-ground contacts (MuJoCo otherwise takes
    # the max of both geoms, so a low-traction ground would never show up).
    # group 2: the upstream 2D lidar casts against group 0 only, so it sees trees, rocks and
    # logs but not the ground. That stands in for ground segmentation (ASSUMED perfect).
    # The geom sits at z = -range/2, fixed at compile time: MuJoCo does not refresh static
    # world geoms when geom_pos changes, so patches are re-normalised around it instead.
    geom = (
        f'<geom name="floor" type="hfield" hfield="{HFIELD_NAME}" pos="0 0 {-ELEVATION_RANGE_M / 2}" '
        f'material="embr_terrain" friction="{mu}" priority="1" contype="1" conaffinity="2" group="2"/>'
    )
    xml, k = _FLOOR_RE.subn(geom, xml, count=1)
    if k != 1:
        raise RuntimeError("could not find the flat floor geom in the upstream MJCF")
    asset = (
        f'<hfield name="{HFIELD_NAME}" nrow="{n}" ncol="{n}" '
        f'size="{half} {half} {ELEVATION_RANGE_M} {BASE_Z_M}"/>\n'
        f'    <texture name="{TERRAIN_TEXTURE}" type="2d" builtin="flat" rgb1="0.40 0.40 0.30" '
        f'width="{TEXTURE_PX}" height="{TEXTURE_PX}"/>\n'
        f'    <material name="embr_terrain" texture="{TERRAIN_TEXTURE}" texrepeat="1 1" texuniform="false" '
        'specular="0.05" shininess="0.0"/>'
    )
    if 'type="skybox"' not in xml:
        asset += ('\n    <texture name="embr_sky" type="skybox" builtin="gradient" rgb1="0.55 0.70 0.88" '
                  'rgb2="0.93 0.95 0.98" width="256" height="256"/>')
    xml = xml.replace("<asset>", "<asset>\n    " + asset, 1)
    # Even daylight so relief reads in renders (upstream lights a small indoor scene).
    light = ('<light name="embr_sun" directional="true" pos="0 0 100" dir="-0.4 0.3 -1" '
             'diffuse="0.75 0.75 0.72" specular="0.1 0.1 0.1" castshadow="true"/>')
    objects = str((world.extras or {}).get("objects_xml", ""))
    return xml.replace("<worldbody>", "<worldbody>\n    " + light + ("\n    " + objects if objects else ""), 1)


def _apply_body(params: RobotParams) -> RobotParams:
    out = _orig_apply_body(params)
    ov = _overrides.get()
    return out.with_overrides(**ov) if ov else out


@contextlib.contextmanager
def param_overrides(values: dict[str, Any]) -> Iterator[None]:
    """Apply RobotParams overrides to any Simulator constructed inside the block."""
    bad = [k for k in values if not hasattr(RobotParams(), k)]
    if bad:
        raise KeyError(f"unknown RobotParams fields: {bad}")
    token = _overrides.set(dict(values))
    try:
        yield
    finally:
        _overrides.reset(token)


@contextlib.contextmanager
def chassis_inertial(mass_kg: float | None, inertial: dict[str, Any] | None) -> Iterator[None]:
    """Use this COM and tensor for any Simulator constructed inside the block. None: upstream's box."""
    token = _inertial.set({"mass_kg": mass_kg, **inertial} if inertial else None)
    try:
        yield
    finally:
        _inertial.reset(token)


_physics.build_mjcf = _build_mjcf
_body.apply_body = _apply_body
