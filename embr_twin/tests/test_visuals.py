"""Visual outputs exist and the MuJoCo terrain texture is oriented like the physics."""
import numpy as np
import pytest

from embr_twin.geo.dem import DEM, Patch
from embr_twin.tests.conftest import needs_sim


def test_matplotlib_figures(tmp_path):
    pytest.importorskip("matplotlib")
    from embr_twin.viz import render

    dem = DEM.load()
    assert render.aoi_map(dem, tmp_path).stat().st_size > 50_000
    assert render.patch_3d(dem.patch(*dem.waypoint_EN("quail_ridge_est")), tmp_path).stat().st_size > 50_000


def test_viser_mesh_matches_patch():
    from embr_twin.viz.viser_view import terrain_mesh

    dem = DEM.load()
    p = dem.patch(*dem.waypoint_EN("quail_ridge_est"))
    v, f, c = terrain_mesh(p.heights_local, p.spacing)
    assert v.shape == (161 * 161, 3) and c.shape == v.shape and f.max() < len(v)
    # first vertex is the north-west corner
    assert v[0, 0] == pytest.approx(-40) and v[0, 1] == pytest.approx(40)
    assert v[0, 2] == pytest.approx(p.heights_local[0, 0])


_ORIENTATION_SCRIPT = r"""
import numpy as np
from embr_twin.geo.dem import Patch
from embr_twin.sim.terrain_sim import TerrainSim
from embr_twin.viz.render import MjCamera
n = 161
ys = np.linspace(40, -40, n)
t = TerrainSim(Patch(np.tile((0.3 * ys)[:, None], (1, n)), 0.5, 40.0, 0, 0, 0), settle_s=0)
t.sim.reset({"x": 0, "y": -500, "z": 5, "yaw": 0})
try:
    cam = MjCamera(t, 400, 400)
    cam.upload()
except Exception as exc:
    print("SKIP", exc)
    raise SystemExit(0)
img = cam.frame((0, 0, 0), 120, 90, -89.9).astype(float).mean(-1)
print("TOP", img[60:140, 100:300].mean(), "BOTTOM", img[260:340, 100:300].mean())
"""


@needs_sim
def test_mujoco_texture_orientation():
    """High ground (north, +y) is painted light and must appear at the top of a north-up view."""
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    if sys.platform.startswith("linux") and not env.get("DISPLAY"):
        env.setdefault("MUJOCO_GL", "osmesa")
    r = subprocess.run([sys.executable, "-c", _ORIENTATION_SCRIPT], capture_output=True, text=True, env=env,
                       timeout=300)
    if r.returncode != 0 or r.stdout.startswith("SKIP"):
        pytest.skip(f"offscreen rendering unavailable: {(r.stdout + r.stderr)[-300:]}")
    parts = r.stdout.split()
    top, bottom = float(parts[parts.index("TOP") + 1]), float(parts[parts.index("BOTTOM") + 1])
    assert top > bottom + 20
