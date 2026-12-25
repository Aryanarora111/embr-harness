"""Interactive 3D view (Viser, in the browser) of the rover driving on real Quail Ridge terrain.

    python -m embr_twin.viz.viser_view                          # classical planner
    python -m embr_twin.viz.viser_view --policy runs/rl/ppo_seed0/model.zip
    python -m embr_twin.viz.viser_view --rover maxon_ec_i52_gpx52_21 --overview

Open the printed URL (default http://127.0.0.1:8090). The terrain mesh is the same patch the
physics uses, coloured by elevation with hillshade; `--overview` also shows the whole AOI
(10 m grid, scaled down) with the estimated waypoints. Rover shapes are read from the MuJoCo
model itself, so any body or drivetrain preset renders without extra code.
"""
from __future__ import annotations

import argparse
import math
import time

import mujoco
import numpy as np

from embr_twin import defaults
from embr_twin.geo.dem import DEM, Patch
from embr_twin.viz.colors import elevation_colors, hillshade


def terrain_mesh(h: np.ndarray, spacing: float, stride: int = 1, z_offset: float = 0.0):
    """Vertices/faces/vertex colours for a north-up height grid centred on the origin."""
    hs = h[::stride, ::stride]
    n_r, n_c = hs.shape
    half_x = spacing * stride * (n_c - 1) / 2
    half_y = spacing * stride * (n_r - 1) / 2
    xs = np.linspace(-half_x, half_x, n_c)
    ys = np.linspace(half_y, -half_y, n_r)
    X, Y = np.meshgrid(xs, ys)
    verts = np.stack([X.ravel(), Y.ravel(), hs.ravel() + z_offset], axis=1).astype(np.float32)
    idx = np.arange(n_r * n_c).reshape(n_r, n_c)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    faces = np.concatenate([np.stack([a, c, b], -1).reshape(-1, 3), np.stack([b, c, d], -1).reshape(-1, 3)])
    rgb = elevation_colors(hs) * (0.55 + 0.45 * hillshade(hs, spacing * stride))[..., None]
    colors = (np.clip(rgb, 0, 1).reshape(-1, 3) * 255).astype(np.uint8)
    return verts, faces.astype(np.int32), colors


def _trimesh(verts, faces, colors=None, rgba=None):
    import trimesh

    m = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    if colors is not None:
        m.visual.vertex_colors = np.concatenate([colors, np.full((len(colors), 1), 255, np.uint8)], 1)
    elif rgba is not None:
        m.visual.face_colors = (np.asarray(rgba) * 255).astype(np.uint8)
    return m


def _geom_trimesh(model: mujoco.MjModel, g: int):
    import trimesh

    t, size = int(model.geom_type[g]), model.geom_size[g]
    G = mujoco.mjtGeom
    if t == G.mjGEOM_MESH:
        mid = int(model.geom_dataid[g])
        va, vn = int(model.mesh_vertadr[mid]), int(model.mesh_vertnum[mid])
        fa, fn = int(model.mesh_faceadr[mid]), int(model.mesh_facenum[mid])
        return trimesh.Trimesh(model.mesh_vert[va:va + vn].copy(), model.mesh_face[fa:fa + fn].copy(), process=False)
    if t == G.mjGEOM_BOX:
        return trimesh.creation.box(extents=2 * size)
    if t == G.mjGEOM_SPHERE:
        return trimesh.creation.icosphere(radius=size[0], subdivisions=2)
    if t == G.mjGEOM_CYLINDER:
        return trimesh.creation.cylinder(radius=size[0], height=2 * size[1], sections=24)
    if t == G.mjGEOM_CAPSULE:
        return trimesh.creation.capsule(radius=size[0], height=2 * size[1], count=[12, 12])
    if t == G.mjGEOM_ELLIPSOID:
        m = trimesh.creation.icosphere(radius=1.0, subdivisions=2)
        m.apply_scale(size)
        return m
    return None


class ModelMeshes:
    """Every visible geom of the rover, movable rocks and the sampled scene objects.

    Geoms on non-world bodies (rover, free rocks) are re-posed every frame; static scene
    geoms (names obs_*/viz_*: trunks, canopies, anchored rocks, logs) are placed once.
    """

    def __init__(self, server, model: mujoco.MjModel, data: mujoco.MjData, root: str = "/model") -> None:
        self.handles, self.root = {}, root
        mujoco.mj_forward(model, data)
        for g in range(model.ngeom):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
            world = int(model.geom_bodyid[g]) == 0
            if world and not name.startswith(("obs_", "viz_")):
                continue
            if model.geom_rgba[g][3] == 0 or (not world and int(model.geom_group[g]) > 2):
                continue
            tm = _geom_trimesh(model, g)
            if tm is None:
                continue
            rgba = model.geom_rgba[g].copy()
            if int(model.geom_matid[g]) >= 0:
                rgba = model.mat_rgba[int(model.geom_matid[g])].copy()
            tm.visual.face_colors = (np.clip(rgba, 0, 1) * 255).astype(np.uint8)
            h = server.scene.add_mesh_trimesh(f"{root}/g{g}", tm)
            self._pose(h, data, g)
            self.handles[g] = (h, world)

    @staticmethod
    def _pose(h, data, g) -> None:
        q = np.zeros(4)
        mujoco.mju_mat2Quat(q, data.geom_xmat[g])
        h.position = tuple(data.geom_xpos[g])
        h.wxyz = tuple(q)

    def update(self, data: mujoco.MjData) -> None:
        for g, (h, world) in self.handles.items():
            if not world:
                self._pose(h, data, g)

    def remove(self) -> None:
        for h, _ in self.handles.values():
            h.remove()
        self.handles.clear()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--policy", default="planner", help="'planner', 'baseline' or a trained model.zip")
    ap.add_argument("--rover", default=defaults.ROVER)
    ap.add_argument("--prior", default=defaults.PRIOR, help="scene prior: the ground and what stands on it")
    ap.add_argument("--overview", action="store_true", help="also show the whole AOI, scaled 1:50, beside the patch")
    ap.add_argument("--auto-next", action="store_true", help="start a new episode 3 s after one ends")
    ap.add_argument("--seconds", type=float, default=0, help="exit after this long (0 = run until Ctrl-C)")
    a = ap.parse_args(argv)

    import viser

    from embr_twin.api.server import SimRunner
    from embr_twin.control.authority import CommandRefused
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(rover=a.rover, scene_prior=a.prior, max_episode_s=600.0))
    dem = env.dem
    # The viewer drives through the same runner as the API: one authority, one safety path. Its own
    # loop below calls tick(); the runner's thread is not started, so there is one simulation writer.
    runner = SimRunner(policy=a.policy, env=env, mode="hold")
    E, N = dem.waypoint_EN("quail_ridge_est")
    state = {"centre": (E, N), "episode": 0}

    server = viser.ViserServer(host=a.host, port=a.port, label="EMBR - Quail Ridge terrain")
    server.scene.set_up_direction("+z")
    server.scene.add_light_directional("/sun", color=(255, 250, 240), intensity=1.4, wxyz=(0.92, 0.2, -0.3, 0.0))
    server.scene.add_light_ambient("/ambient", intensity=0.35)
    server.initial_camera.position = (-9.0, -11.0, 7.0)
    server.initial_camera.look_at = (0.0, 0.0, 0.0)

    runner.reset(seed=0, centre=state["centre"], mode="auto")
    meshes = {"m": ModelMeshes(server, env._tsim.sim.model, env._tsim.sim.data)}
    handles: dict = {}

    def show_patch(belief: Patch) -> None:
        patch = env.scene.truth if env.scene is not None else belief  # draw the ground the physics uses
        v, f, c = terrain_mesh(patch.heights_local, patch.spacing, stride=2)
        handles["terrain"] = server.scene.add_mesh_trimesh("/terrain", _trimesh(v, f, c))
        handles["goal"] = server.scene.add_icosphere("/goal", radius=0.4, color=(230, 60, 40),
                                                     position=(env.goal[0], env.goal[1],
                                                               patch.height_local(*env.goal) + 0.4))

    def show_overview() -> None:
        scale = 1 / 50.0
        v, f, c = terrain_mesh(dem.heights - dem.heights.min(), dem.grid.dx, stride=max(1, int(20 / dem.grid.dx)))
        v *= scale
        v[:, 0] += 90.0
        server.scene.add_mesh_trimesh("/aoi_overview", _trimesh(v, f, c))
        w, s, e, n = dem.bounds_EN()
        cx, cy = (w + e) / 2, (s + n) / 2
        for name, wp in dem.manifest["waypoints"].items():
            x, y = (wp["E"] - cx) * scale + 90.0, (wp["N"] - cy) * scale
            z = (dem.height(wp["E"], wp["N"]) - dem.heights.min()) * scale + 0.6
            server.scene.add_label(f"/aoi_overview_labels/{name}", name.replace("_", " "), position=(x, y, z))
        server.scene.add_label("/aoi_overview_title", "Whole AOI, 1:50 (waypoints ESTIMATED)",
                               position=(90.0, (n - s) * scale / 2 + 4, 6))

    show_patch(env.patch)
    if a.overview:
        show_overview()

    status = server.gui.add_markdown("starting")
    server.gui.add_markdown(f"**Policy:** {a.policy}  \n**Rover:** {env.rover_config().summary()}")
    btn_goal = server.gui.add_button("New goal")
    btn_patch = server.gui.add_button("Random patch in AOI")
    btn_qr = server.gui.add_button("Back to Quail Ridge")
    speed = server.gui.add_slider("Sim speed (x real time)", min=0.25, max=8.0, step=0.25, initial_value=1.0)
    flags = {"reset": None}
    btn_goal.on_click(lambda _: flags.update(reset="goal"))
    btn_patch.on_click(lambda _: flags.update(reset="patch"))
    btn_qr.on_click(lambda _: flags.update(reset="qr"))

    follow = server.gui.add_checkbox("Camera follows rover", initial_value=True)
    with server.gui.add_folder("Control"):
        gui_auto = server.gui.add_button("Autonomy")
        gui_manual = server.gui.add_button("Manual (hold a button to drive)")
        gui_hold = server.gui.add_button("Hold")
        man_speed = server.gui.add_slider("Manual speed", min=0.2, max=1.0, step=0.05, initial_value=0.6)
        keys = [(server.gui.add_button(label), vx, wz) for label, vx, wz in
                (("Forward", 1, 0), ("Turn left", 0, 1), ("Turn right", 0, -1), ("Reverse", -1, 0))]
        gui_rearm = server.gui.add_button("Clear safety fault")
        gui_estop = server.gui.add_button("EMERGENCY STOP", color="red")
        gui_release = server.gui.add_button("Release e-stop (stays in hold)")
    notice = {"text": ""}

    def guarded(fn):
        def run(_=None):
            try:
                fn()
                notice["text"] = ""
            except CommandRefused as e:
                notice["text"] = str(e)
        return run

    gui_auto.on_click(guarded(lambda: runner.set_mode("auto")))
    gui_manual.on_click(guarded(lambda: runner.set_mode("manual")))
    gui_hold.on_click(guarded(lambda: runner.set_mode("hold")))
    gui_rearm.on_click(guarded(runner.rearm))
    gui_estop.on_click(guarded(lambda: runner.set_estop(True)))
    gui_release.on_click(guarded(lambda: runner.set_estop(False)))
    for button, kx, kw in keys:
        # Deadman: Viser repeats this only while the button is held; the command then expires.
        button.on_hold(guarded(lambda kx=kx, kw=kw: runner.command(kx * man_speed.value, kw * man_speed.value)),
                       callback_hz=10.0)

    trail: list = []
    t_end = time.time() + a.seconds if a.seconds else math.inf
    last_outcome, last_shown, next_goal_at = None, None, 0.0
    print(f"[embr-viser] open http://{a.host}:{a.port}")
    while time.time() < t_end:
        tick = time.time()
        if flags["reset"]:
            kind, flags["reset"] = flags["reset"], None
            opts = {}
            if kind == "qr":
                state["centre"] = (E, N)
            if kind in ("goal", "qr"):
                opts["centre"] = state["centre"]
            state["episode"] += 1
            runner.reset(seed=state["episode"], centre=opts.get("centre"), mode="auto")
            state["centre"] = (env.patch.centre_E, env.patch.centre_N)
            show_patch(env.patch)
            meshes["m"].remove()
            meshes["m"] = ModelMeshes(server, env._tsim.sim.model, env._tsim.sim.data)
            trail.clear()
        runner.tick()
        step_info, st = runner.last_info, runner.control.snapshot()
        gt = env._tsim.sim.snapshot()[0]
        meshes["m"].update(env._tsim.sim.data)
        if follow.value:
            x, y, z = gt.root_pos
            for client in server.get_clients().values():
                client.camera.look_at = (x, y, z)
                client.camera.position = (x - 7.0 * math.cos(gt.yaw) - 2.0, y - 7.0 * math.sin(gt.yaw) - 2.0, z + 4.5)
        trail.append(gt.root_pos)
        if len(trail) > 1 and len(trail) % 5 == 0:
            pts = np.asarray(trail[-400:], dtype=np.float32)
            server.scene.add_spline_catmull_rom("/trail", positions=pts, color=(40, 120, 230), line_width=3.0)
        status.content = (f"**t** {env.t:.1f} s  **dist** {env._dist(gt):.1f} m (truth, display only)  "
                          f"**roll/pitch** {math.degrees(gt.roll):.0f}/{math.degrees(gt.pitch):.0f} deg  \n"
                          f"patch E {env.patch.centre_E:.0f} N {env.patch.centre_N:.0f}, "
                          f"max slope {env.patch.max_slope_deg():.0f} deg  \n"
                          + (f"scene: {env.scene.summary()['n_trees']} trees, {env.scene.summary()['n_rocks']} rocks, "
                             f"{env.scene.summary()['n_logs']} logs, terrain error "
                             f"{env.scene.summary()['terrain_error_rms_m']:.2f} m RMS  \n" if env.scene else "")
                          + f"touching: {', '.join(step_info.get('obstacle_contacts', [])) or 'nothing'}  \n"
                          f"mode: {'E-STOP latched' if st['estop'] else st['mode']}  \nsafety: "
                          f"{env.supervisor.fault or env.supervisor.reason or 'clear'}  \n{notice['text']}  \n"
                          f"last outcome: {last_outcome}")
        if st["terminal"] and st["terminal"] != last_shown:
            last_shown = last_outcome = st["terminal"]
            next_goal_at = time.time() + 3.0
        if not st["terminal"]:
            last_shown = None
        elif a.auto_next and not st["estop"] and time.time() > next_goal_at:
            flags["reset"] = "goal"
        time.sleep(max(0.0, env.cfg.action_period_s / speed.value - (time.time() - tick)))
    server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
