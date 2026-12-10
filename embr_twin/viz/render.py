"""Static visuals of the real Quail Ridge terrain and the rover driving on it.

    python -m embr_twin.viz.render --out runs/visuals

Writes:
  aoi_map.png        hillshaded Copernicus elevation for the whole AOI, slope map, waypoints
  patch_3d.png       3D surface of one 80 m training patch (true scale and 3x vertical)
  mujoco_*.png       MuJoCo renders of the CAD rover on that patch (offscreen)
  drive.gif          the classical baseline driving to a goal, chase camera

MuJoCo offscreen rendering needs an OpenGL backend: macOS works out of the box; on headless
Linux set MUJOCO_GL=osmesa (apt install libosmesa6) or MUJOCO_GL=egl.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

from embr_twin.geo.dem import DEM, Patch

ATTRIB = "Terrain: Copernicus DEM GLO-30 (DSM, ~30 m), (c) DLR/Airbus, provided under COPERNICUS by the EU and ESA"


def _hillshade(h: np.ndarray, dx: float, az_deg: float = 315, alt_deg: float = 45) -> np.ndarray:
    gy, gx = np.gradient(h, dx)
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(az_deg), math.radians(alt_deg)
    hs = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    return np.clip(hs, 0, 1)


def aoi_map(dem: DEM, out: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    g = dem.grid
    w, s, e, n = dem.bounds_EN()
    ext = [(w - w) / 1000, (e - w) / 1000, 0, (n - s) / 1000]
    fig, ax = plt.subplots(1, 2, figsize=(15, 6.4), constrained_layout=True)
    hs = _hillshade(dem.heights, g.dx)
    im = ax[0].imshow(dem.heights, extent=ext, cmap="terrain", vmin=dem.heights.min() - 40)
    ax[0].imshow(hs, extent=ext, cmap="gray", alpha=0.35)
    fig.colorbar(im, ax=ax[0], label="elevation (m, EGM2008)")
    sl = dem.slope_deg()
    im2 = ax[1].imshow(sl, extent=ext, cmap="magma_r", vmin=0, vmax=35)
    fig.colorbar(im2, ax=ax[1], label="slope (deg) at 10 m grid")
    for a in ax:
        for name, wp in dem.manifest["waypoints"].items():
            x, y = (wp["E"] - w) / 1000, (wp["N"] - s) / 1000
            a.plot(x, y, "o", ms=8, mec="k", mfc="w")
            a.annotate(name.replace("_", " "), (x, y), xytext=(5, 5), textcoords="offset points", fontsize=8,
                       bbox=dict(boxstyle="round", fc="w", alpha=0.7))
        a.set_xlabel("east (km)")
        a.set_ylabel("north (km)")
    ax[0].set_title("Upper Cascades - Quail Ridge AOI (waypoints ESTIMATED)")
    ax[1].set_title(f"slope: median {np.median(sl):.1f} deg, 99th pct {np.percentile(sl, 99):.1f} deg")
    fig.text(0.01, 0.005, ATTRIB + f" | grid {g.dx:.0f} m, {dem.manifest['grid']['crs']}", fontsize=7)
    p = out / "aoi_map.png"
    fig.savefig(p, dpi=130)
    plt.close(fig)
    return p


def patch_3d(patch: Patch, out: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    h = patch.heights_local
    n = h.shape[0]
    xs = np.linspace(-patch.half_size, patch.half_size, n)
    X, Y = np.meshgrid(xs, xs[::-1])
    fig = plt.figure(figsize=(14, 6), constrained_layout=True)
    for i, (exag, title) in enumerate([(1, "true scale"), (3, "3x vertical exaggeration")]):
        ax = fig.add_subplot(1, 2, i + 1, projection="3d")
        st = max(1, n // 80)
        ax.plot_surface(X[::st, ::st], Y[::st, ::st], exag * h[::st, ::st], cmap="terrain", linewidth=0,
                        antialiased=True)
        ax.set_box_aspect((1, 1, max(0.05, exag * np.ptp(h) / (2 * patch.half_size))))
        ax.set_title(f"80 m patch at E {patch.centre_E:.0f}, N {patch.centre_N:.0f} ({title})")
        ax.set_xlabel("east (m)")
        ax.set_ylabel("north (m)")
    p = out / "patch_3d.png"
    fig.savefig(p, dpi=120)
    plt.close(fig)
    return p


class MjCamera:
    """Offscreen MuJoCo renderer that re-uploads the heightfield when the patch changes."""

    def __init__(self, tsim, width: int = 960, height: int = 540) -> None:
        import mujoco

        self.mj = mujoco
        self.tsim = tsim
        m = tsim.sim.model
        m.vis.global_.offwidth = max(int(m.vis.global_.offwidth), width)
        m.vis.global_.offheight = max(int(m.vis.global_.offheight), height)
        m.vis.map.zfar = 400.0
        self.r = mujoco.Renderer(m, height, width)
        tsim.on_patch_change.append(lambda ts: self.upload())
        self.cam = mujoco.MjvCamera()

    def upload(self) -> None:
        m, ctx = self.tsim.sim.model, self.r._mjr_context
        self.mj.mjr_uploadHField(m, ctx, self.tsim.hfield_id)
        self.mj.mjr_uploadTexture(m, ctx, self.tsim.texture_id)

    def frame(self, lookat, distance: float, azimuth: float, elevation: float) -> np.ndarray:
        self.cam.lookat[:] = lookat
        self.cam.distance, self.cam.azimuth, self.cam.elevation = distance, azimuth, elevation
        self.r.update_scene(self.tsim.sim.data, camera=self.cam)
        return self.r.render().copy()


def _steepest_patch_centre(dem: DEM, half: float) -> tuple[float, float]:
    sl = dem.slope_deg()
    g = dem.grid
    m = int(np.ceil((half + 5) / g.dx))
    sub = sl[m:-m, m:-m].copy()
    sub[sub > 30] = 0  # skip cliffs/buildings (DSM artefacts)
    r, c = np.unravel_index(np.argmax(sub), sub.shape)
    return g.west_center_E + (c + m) * g.dx, g.north_center_N - (r + m) * g.dy


def mujoco_views(dem: DEM, out: Path, rover: str = "upstream_default", gif_seconds: float = 90.0) -> list[Path]:
    from PIL import Image

    from embr_twin.rl.baseline import HeadingController
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(rover=rover), dem)
    E, N = dem.waypoint_EN("quail_ridge_est")
    obs, info = env.reset(seed=3, options={"centre": (E, N), "goal": (18.0, 10.0), "yaw": 0.3, "roughness": 0.0})
    cam = MjCamera(env._tsim)
    cam.upload()
    paths = []
    x, y, z = env._tsim.sim.snapshot()[0].root_pos
    for name, (dist, az, el) in {"wide": (75, 135, -30), "rover": (5.5, 150, -18), "top": (110, 90, -89.9)}.items():
        img = cam.frame((x, y, z), dist, az, el)
        p = out / f"mujoco_{name}.png"
        Image.fromarray(img).save(p)
        paths.append(p)
    # A steeper hillside from the same AOI, to show real relief.
    hill = _steepest_patch_centre(dem, env.cfg.patch_half)
    env._tsim.set_patch(dem.patch(*hill, env.cfg.patch_half, env.cfg.patch_spacing))
    env._tsim.reset(0.0, 0.0, 0.0)
    gt = env._tsim.sim.snapshot()[0]
    p = out / "mujoco_hillside.png"
    Image.fromarray(cam.frame(gt.root_pos, 60, 120, -22)).save(p)
    paths.append(p)
    env._tsim.set_patch(env.patch)
    obs, info = env.reset(seed=3, options={"centre": (E, N), "goal": (18.0, 10.0), "yaw": 0.3, "roughness": 0.0})
    pol, frames, done, t = HeadingController(), [], False, 0.0
    while not done and t < gif_seconds:
        act, _ = pol.predict(obs)
        obs, _, term, trunc, step_info = env.step(act)
        done, t = term or trunc, step_info["sim_time"]
        gt = env._tsim.sim.snapshot()[0]
        if int(round(t / env.cfg.action_period_s)) % 3 == 0:
            frames.append(Image.fromarray(cam.frame(gt.root_pos, 9.0, math.degrees(gt.yaw) + 180, -20)).resize((640, 360)))
    gif = out / "drive.gif"
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=120, loop=0)
    paths.append(gif)
    (out / "drive_outcome.json").write_text(json.dumps({"outcome": step_info["outcome"], "sim_time": t,
                                                         "goal": info["goal"], "rover": rover}, indent=2))
    return paths


def main(argv=None) -> int:
    # Headless Linux: pick OSMesa before mujoco is imported (only for this CLI, never on import,
    # so other code in the same process is not switched to a GL backend it may not have).
    if sys.platform.startswith("linux") and "MUJOCO_GL" not in os.environ and not os.environ.get("DISPLAY"):
        os.environ["MUJOCO_GL"] = "osmesa"
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("runs/visuals"))
    ap.add_argument("--rover", default="upstream_default")
    ap.add_argument("--no-mujoco", action="store_true", help="only the matplotlib figures")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    dem = DEM.load()
    paths = [aoi_map(dem, a.out)]
    E, N = dem.waypoint_EN("quail_ridge_est")
    paths.append(patch_3d(dem.patch(E, N), a.out))
    if not a.no_mujoco:
        paths += mujoco_views(dem, a.out, a.rover)
    for p in paths:
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
