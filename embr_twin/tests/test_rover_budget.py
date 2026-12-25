import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim
from embr_twin.rover.budget import RoverBudget, ranges
from embr_twin.rover.config import RoverConfig


def test_every_part_states_its_basis_and_adds_up():
    b = RoverBudget.load()
    assert all(p["basis"] for p in b.spec["parts"])
    f = b.nominal().facts
    assert f["mass_kg"] == pytest.approx(sum(v for k, v in f.items() if k.startswith("part_")))
    # Datasheet parts alone: 4 motors, 4 gearheads, 40 cells. Anything lighter is impossible.
    assert ranges(b, 300)["p05_p50_p95"]["mass_kg"][0] > 4 * 0.752 + 4 * 0.698 + 40 * 0.0438


def test_draws_are_reproducible_and_physically_consistent():
    from embr_harness.reference.mechanics import inertia_valid

    b = RoverBudget.load()
    a, c = b.sample(np.random.default_rng(3)), b.sample(np.random.default_rng(3))
    assert a.facts == c.facts and a.config == c.config
    for i in range(50):
        xx, yy, zz, xy, xz, yz = b.sample(np.random.default_rng(i)).config.inertial["inertia_kg_m2"]
        assert inertia_valid(np.array([[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]]))[0]


@needs_sim
def test_preset_matches_the_budget():
    p, n = RoverConfig.load("embr_estimated"), RoverBudget.load().nominal().config
    assert p.param_overrides() == n.param_overrides() and p.inertial == n.inertial


def test_inertial_without_mass_is_refused():
    with pytest.raises(ValueError):
        RoverConfig(inertial={"com_m": [0, 0, 0], "inertia_kg_m2": [1, 1, 1, 0, 0, 0]})


def test_cells_counted_in_the_cad_mesh():
    trimesh = pytest.importorskip("trimesh")
    pytest.importorskip("embr_local_sim")
    from embr_local_sim.cad_model import cad_mesh_path

    parts = trimesh.load(cad_mesh_path(), force="mesh").split(only_watertight=False)
    size = np.array([p.extents for p in parts])
    faces = np.array([len(p.faces) for p in parts])
    cells = (np.abs(size[:, 2] - 0.065) < 0.007) & (size[:, :2].max(1) < 0.03) & (size[:, :2].max(1) > 0.011) & (faces > 8)
    assert cells.sum() == RoverBudget.load().spec["battery"]["cells"]


def test_model_gets_the_mass_balance_and_springs():
    pytest.importorskip("embr_local_sim")
    from embr_twin.checks.rover_traces import ramp
    from embr_twin.sim.terrain_sim import TerrainSim

    d = RoverBudget.load().nominal()
    ts = TerrainSim(ramp(0.0), rover=d.config)
    m = ts.sim.model
    root = int(m.body("root").id)
    assert m.body_subtreemass[root] == pytest.approx(d.facts["mass_kg"], rel=0.002)  # + the massless-ish probe arm
    assert m.body_ipos[root] == pytest.approx(d.config.inertial["com_m"], abs=1e-5)
    assert sorted(m.body_inertia[root]) == pytest.approx(sorted([d.facts[k] for k in ("ixx_kg_m2", "iyy_kg_m2", "izz_kg_m2")]), rel=1e-3)
    ts.reset()
    # The belly plate must clear the ground: unscaled roller springs would let it rest there.
    assert ts.sim.snapshot()[0].root_pos[2] == pytest.approx(0.075, abs=0.01)
    assert ts.start_report.status == "settled"


def test_other_rovers_are_untouched_afterwards():
    pytest.importorskip("embr_local_sim")
    from embr_twin.checks.rover_traces import ramp
    from embr_twin.sim.terrain_sim import TerrainSim

    m = TerrainSim(ramp(0.0), rover=RoverConfig.load("upstream_default")).sim.model
    assert m.body_mass[int(m.body("root").id)] == pytest.approx(4.0)


def test_parked_rover_holds_on_a_slope():
    """The first forecast campaign was discarded because parked rovers crept at 4-5 cm/s."""
    pytest.importorskip("embr_local_sim")
    from embr_twin.checks.rover_traces import ramp
    from embr_twin.control.drive_loop import DriveLoop
    from embr_twin.sim.terrain_sim import TerrainSim

    ts = TerrainSim(ramp(12.0), rover=RoverBudget.load().nominal().config, extra_overrides={"floor_friction": (0.6, 0.005, 0.0001)})
    drag = [ts.sim.model.dof_frictionloss[ts.sim.model.joint(n).dofadr[0]] for n in
            ("front_left_maxon", "front_right_maxon", "rear_left_maxon", "rear_right_maxon")]
    assert min(drag) > 1.0
    for yaw in (0.0, np.pi / 4, np.pi / 2):  # along, diagonal, across
        ts.reset(yaw=yaw)
        loop = DriveLoop(ts.params)  # upstream's wheel loop has no integral term, so alone it rolls slowly
        a = np.array(ts.sim.snapshot()[0].root_pos)
        for _ in range(250):
            ts.sim.drive(*loop.step(0.0, 0.0, ts.sim.snapshot()[1], 0.02), source="test")
            b = np.array(ts.sim.step_control_tick().root_pos)
        assert np.linalg.norm(b - a) / 5.0 < 0.01, yaw
