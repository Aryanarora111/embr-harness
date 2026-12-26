"""A layer of snow over the sampled world: ground that is higher, slipperier and harder to roll on.

Depth comes from the weather station. What the snow does to this rover is ASSUMED from tests of other tracked vehicles.
The rover drives on top of the snow it has pressed together, so only `carried_share` of the depth lifts the ground. Trees,
rocks and logs stay where they are and sink into it by that much; the lidar sees the snow, not what is under it.

Not modelled: the belly dragging on snow between the tracks (it matters where the tracks sink deeper than the ground
clearance, about 5 cm in simulation), ruts, ice, and snow packed into the tracks. Odds on snow are therefore too hopeful.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from embr_twin.distributions import draw

PARTS = {"probability", "depth_m", "carried_share", "uneven_share", "uneven_length_m", "friction", "resistance"}


def cover(scene, spec: dict[str, Any], rng: np.random.Generator) -> None:
    """Lay snow over `scene` with the given probability. Draws the same random numbers either way."""
    from embr_twin.scene.priors import _bilinear, correlated_field

    if set(spec) != PARTS:
        raise ValueError(f"snow needs exactly {sorted(PARTS)}")
    here = rng.uniform() < draw(spec["probability"], rng)
    v = {k: float(draw(spec[k], rng)) for k in sorted(PARTS - {"probability"})}
    truth = scene.truth
    shape = correlated_field(truth.heights_local.shape, truth.spacing, 1.0, v["uneven_length_m"], rng)
    if not here:
        scene.params["snow_depth_m"] = 0.0
        return
    lift = v["depth_m"] * v["carried_share"] * np.clip(1.0 + v["uneven_share"] * shape, 0.0, None)
    start = _bilinear(lift, truth, 0.0, 0.0)  # z = 0 stays under the rover, so everything else moves down by this
    truth.heights_local = truth.heights_local + lift - start
    for thing in (*scene.trees, *scene.rocks, *scene.logs):
        thing.z -= start
    for rock in scene.rocks:  # frozen in, whatever its size
        rock.free, rock.z_drop, rock.rolling = False, None, 0.0
    for log in scene.logs:
        if log.z0 is not None:
            log.z0, log.z1 = log.z0 - start, log.z1 - start
    for spot in scene.hotspots:  # on the surface, where it has melted through
        spot.z = _bilinear(truth.heights_local, truth, spot.x, spot.y)
    scene.ground_friction, scene.extra_resistance = v["friction"], v["resistance"]
    scene.params.update(ground_friction=v["friction"], snow_depth_m=v["depth_m"], snow_lift_m=float(lift.mean()), snow_resistance=v["resistance"])
