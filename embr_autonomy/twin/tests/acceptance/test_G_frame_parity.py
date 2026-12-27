"""Gate G_frame_parity: the web app draws the ground, the rover and the obstacles where MuJoCo has them."""
import re
import tempfile
from pathlib import Path

import numpy as np
import pytest

from embr_twin.checks import api_metrics
from embr_twin.checks.app_server import WEB, node

if node() is None:
    pytest.skip("Node 22.18 or newer is not installed; the drawing code cannot run", allow_module_level=True)


@pytest.fixture(scope="module")
def m():
    return api_metrics.frame_parity(points=2500)


def test_drawn_ground_is_the_ground_physics_collides_with(m):
    d = m["details"]
    assert d["relief_m"] > 0.5  # on flat ground this would prove nothing
    assert m["visual_vs_physics_height_rmse_m"] <= 0.02
    assert d["height_max_abs_m"] <= 0.02  # the worst point too, so the triangles agree and not only the posts
    assert d["drawn_mesh_vs_physics_max_m"] <= 0.02  # rays through the actual three.js mesh


def test_drawn_rover_pose_is_the_physics_pose(m):
    d = m["details"]
    assert d["distance_driven_m"] > 3 and d["poses"] >= 50 and d["points_per_pose"] >= 5
    assert m["pose_transform_err_m"] <= 1e-6 and d["up_vector_err"] <= 1e-6


def test_drawn_heading_is_the_physics_heading(m):
    assert m["details"]["heading_range_deg"] > 10  # it turned
    assert m["heading_err_deg"] <= 0.1


def test_wrong_axes_would_be_caught(monkeypatch, tmp_path):
    """The check can fail: a mirrored north axis in the drawing code must show up."""
    src = (WEB / "src/lib/frame.ts").read_text()
    broken = re.sub(r"positions\[3 \* k \+ 1\] = y0 - r \* g\.dy", "positions[3 * k + 1] = -y0 + r * g.dy", src)
    broken = broken.replace("return [q[1], q[2], q[3], q[0]];", "return [q[1], -q[2], q[3], q[0]];")
    assert broken.count("-y0 + r") == 1 and "-q[2], q[3], q[0]" in broken
    web = tmp_path / "web"
    (web / "src/lib").mkdir(parents=True)
    (web / "tests").mkdir()
    (web / "src/lib/frame.ts").write_text(broken)
    (web / "tests/frame_parity.mjs").write_text((WEB / "tests/frame_parity.mjs").read_text())
    (web / "package.json").write_text('{"type": "module"}')
    (web / "node_modules").symlink_to(WEB / "node_modules")
    monkeypatch.setattr(api_metrics, "WEB", web)
    b = api_metrics.frame_parity(points=300)
    assert b["details"]["drawn_mesh_vs_physics_max_m"] > 0.05 and b["pose_transform_err_m"] > 1e-3


def test_drawn_obstacles_are_the_compiled_obstacles():
    """Rocks, trunks and logs of the world view against the geoms in the compiled model."""
    import mujoco

    from embr_twin.api.scenarios import ScenarioStore
    from embr_twin.api.session import Session

    store, seen = ScenarioStore(Path(tempfile.gettempdir())), {"rock": 0, "tree": 0, "log": 0}
    for seed in (11, 12):
        s = Session(store.get("quail-search"), seed, "hold", live=False)
        w, md, d = s.world_view(), s.env._tsim.sim.model, s.env._tsim.sim.data
        names = {mujoco.mj_id2name(md, mujoco.mjtObj.mjOBJ_GEOM, g) or "": g for g in range(md.ngeom)}
        for kind, items in (("rock", w["rocks"]), ("tree", w["trees"]), ("log", w["logs"])):
            geoms = [g for n, g in names.items() if re.match(rf"obs_{kind}\d+", n) and md.geom_contype[g]]
            at = np.array([d.geom_xpos[g][:2] for g in geoms]).reshape(-1, 2)
            for q in items:
                assert np.min(np.linalg.norm(at - [q["x"], q["y"]], axis=1)) < 0.02, (kind, q)
                seen[kind] += 1
        s.env.close()
    assert min(seen.values()) > 0, seen
