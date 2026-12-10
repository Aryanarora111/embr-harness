"""Reference-code tests. MuJoCo tests skip if mujoco is not installed; SciPy cross-checks skip without SciPy."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mechanics  # noqa: E402
import stats  # noqa: E402
import terrain_hfield as th  # noqa: E402

mujoco = pytest.importorskip("mujoco")


def _asymmetric_dem():
    """North-up 2-D ramp with distinct corners: rises 6 m to the EAST and 2 m to the NORTH, plus a
    1.5 m bump near the north-west corner, so any row/column flip or transpose is detectable."""
    nrow, ncol, dx, dy = 41, 61, 0.5, 0.5
    grid = th.GridSpec(west_center_E=500000.0, north_center_N=5530020.0, dx=dx, dy=dy, nrow=nrow, ncol=ncol)
    E = grid.west_center_E + np.arange(ncol) * dx
    N = grid.north_center_N - np.arange(nrow) * dy
    EE, NN = np.meshgrid(E, N)
    h = 430.0 + 6.0 * (EE - E[0]) / (E[-1] - E[0]) + 2.0 * (NN - N[-1]) / (N[0] - N[-1])
    h += 1.5 * np.exp(-(((EE - (E[0] + 5)) ** 2 + (NN - (N[0] - 4)) ** 2) / 4.0))
    return h, grid


def _compile(hf: th.HField):
    xml = f"""<mujoco><asset>{hf.asset_xml()}</asset><worldbody>{hf.geom_xml()}</worldbody></mujoco>"""
    m = mujoco.MjModel.from_xml_string(xml)
    hf.load_into(m)
    return m, mujoco.MjData(m)


def _ray_z(m, d, x, y):
    geomid = np.zeros(1, dtype=np.int32)
    pnt = np.array([x, y, 1000.0])
    dist = mujoco.mj_ray(m, d, pnt, np.array([0.0, 0.0, -1.0]), None, 1, -1, geomid)
    assert dist >= 0, "ray missed terrain"
    return 1000.0 - dist


def test_hfield_matches_source_at_vertices_and_landmarks():
    h, grid = _asymmetric_dem()
    frame = th.LocalFrame(E0=500010.0, N0=5530000.0, H0=430.0)
    hf = th.build_hfield(h, grid, frame)
    m, d = _compile(hf)
    mujoco.mj_forward(m, d)
    errs = []
    rng = np.random.default_rng(0)
    for _ in range(200):
        r, c = int(rng.integers(0, grid.nrow)), int(rng.integers(0, grid.ncol))
        E = grid.west_center_E + c * grid.dx
        N = grid.north_center_N - r * grid.dy
        x, y, z_true = frame.to_local(E, N, h[r, c])
        errs.append(_ray_z(m, d, float(x), float(y)) - float(z_true))
    errs = np.abs(errs)
    assert errs.max() < 2e-3, errs.max()  # float32 normalisation only
    # landmark: the bump is in the NORTH-WEST; east edge higher than west edge
    nw = frame.to_local(grid.west_center_E + 5, grid.north_center_N - 4, 0)
    se = frame.to_local(grid.west_center_E + 25, grid.north_center_N - 16, 0)
    assert _ray_z(m, d, float(nw[0]), float(nw[1])) > _ray_z(m, d, float(nw[0]) + 3, float(nw[1])) - 1.0
    east = frame.to_local(grid.west_center_E + grid.width - 0.1, grid.north_center_N - 10, 0)
    west = frame.to_local(grid.west_center_E + 0.1 + 10, grid.north_center_N - 10, 0)
    assert _ray_z(m, d, float(east[0]), float(east[1])) > _ray_z(m, d, float(west[0]), float(west[1])) + 2.0


def test_wrong_orientation_would_be_detected():
    """If we forgot the flipud, heights at north vertices would be wrong by the N-S relief."""
    h, grid = _asymmetric_dem()
    frame = th.LocalFrame(E0=500010.0, N0=5530000.0, H0=430.0)
    hf = th.build_hfield(h, grid, frame)
    hf.data_mj = np.flipud(hf.data_mj).copy()  # deliberately wrong
    m, d = _compile(hf)
    mujoco.mj_forward(m, d)
    E, N = grid.west_center_E + 20 * grid.dx, grid.north_center_N  # north edge
    x, y, z = frame.to_local(E, N, h[0, 20])
    assert abs(_ray_z(m, d, float(x), float(y)) - float(z)) > 1.0


def test_metric_extent_and_between_vertex_error_bound():
    h, grid = _asymmetric_dem()
    frame = th.LocalFrame(E0=grid.west_center_E, N0=grid.north_center_N - grid.length, H0=0.0)
    hf = th.build_hfield(h, grid, frame)
    assert math.isclose(2 * hf.rx, (grid.ncol - 1) * grid.dx) and math.isclose(2 * hf.ry, (grid.nrow - 1) * grid.dy)
    m, d = _compile(hf)
    mujoco.mj_forward(m, d)
    rng = np.random.default_rng(1)
    worst = 0.0
    for _ in range(300):
        E = grid.west_center_E + rng.uniform(0.01, grid.width - 0.01)
        N = grid.north_center_N - rng.uniform(0.01, grid.length - 0.01)
        x, y, _ = frame.to_local(E, N, 0)
        worst = max(worst, abs(_ray_z(m, d, float(x), float(y)) - th.sample_bilinear(h, grid, E, N)))
    assert worst < 0.05, worst  # triangulation vs bilinear on a smooth bump at 0.5 m spacing


def test_slope_on_planar_ramp():
    nrow, ncol, dx = 11, 11, 1.0
    E = np.arange(ncol) * dx
    h = np.tile(np.tan(np.radians(10)) * E, (nrow, 1))  # 10 deg rising to the east
    slope, aspect = th.slope_aspect(h, dx, dx)
    assert np.allclose(np.degrees(slope), 10, atol=1e-9)
    assert np.allclose(np.degrees(aspect), 270, atol=1e-9)  # downslope faces west


def test_three_mapping_is_proper_rotation_and_quaternion_consistent():
    R = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)  # (x,y,z)->(x,z,-y)
    assert np.isclose(np.linalg.det(R), 1)
    v = np.array([1.0, 2.0, 3.0])
    assert np.allclose(th.enu_to_three(*v), R @ v)
    # random rotation: rotating a vector then mapping == mapping then applying mapped quaternion
    q = np.array([0.8, 0.1, -0.3, 0.5]); q /= np.linalg.norm(q)
    def qrot(qw, qv, vec):
        t = 2 * np.cross(qv, vec)
        return vec + qw * t + np.cross(qv, t)
    a = R @ qrot(q[0], q[1:], v)
    x, y, z, w = th.quat_wxyz_enu_to_three_xyzw(*q)
    b = qrot(w, np.array([x, y, z]), R @ v)
    assert np.allclose(a, b)


def test_wilson_matches_scipy_and_known_value():
    lo, hi = stats.wilson(87, 100)
    assert abs(lo - 0.79021) < 1e-4 and abs(hi - 0.92236) < 1e-4
    sp = pytest.importorskip("scipy.stats")
    for k, n in [(0, 10), (3, 20), (87, 100), (999, 1000), (50, 50)]:
        ci = sp.binomtest(k, n).proportion_ci(confidence_level=0.95, method="wilson")
        assert abs(stats.wilson(k, n)[0] - ci.low) < 1e-9 and abs(stats.wilson(k, n)[1] - ci.high) < 1e-9
        ex = sp.binomtest(k, n).proportion_ci(confidence_level=0.95, method="exact")
        cp = stats.clopper_pearson(k, n)
        assert abs(cp[0] - ex.low) < 1e-7 and abs(cp[1] - ex.high) < 1e-7


def test_mcnemar_and_planning():
    assert stats.mcnemar_exact(0, 0) == 1.0
    assert stats.mcnemar_exact(10, 0) < 0.01
    assert stats.n_for_halfwidth(0.05) == 385
    with pytest.raises(ValueError):
        stats.wilson(0, 0)


def test_mechanics_examples_and_inertia_checks():
    assert mechanics.to_si(170, "g*cm^2") == pytest.approx(1.7e-5)
    assert mechanics.to_si(3800, "rpm") == pytest.approx(397.94, rel=1e-4)
    I = mechanics.box_inertia(10, 1.0, 0.5, 0.2)
    assert mechanics.inertia_valid(I)[0]
    assert not mechanics.inertia_valid(np.diag([1.0, 1.0, 3.0]))[0]
    Ip = mechanics.parallel_axis(I, 10, np.array([0, 0, 1.0]))
    assert Ip[0, 0] == pytest.approx(I[0, 0] + 10) and Ip[2, 2] == pytest.approx(I[2, 2])
    M, com, Itot = mechanics.combine([(1, [0, 0, 0], np.eye(3) * 1e-3), (1, [1, 0, 0], np.eye(3) * 1e-3)])
    assert M == 2 and np.allclose(com, [0.5, 0, 0]) and Itot[1, 1] == pytest.approx(2e-3 + 0.5)
    ex = mechanics.worked_examples()
    dt = ex["drivetrain"]
    assert dt["output_torque_cont_Nm"] == pytest.approx(0.972 * 20700 / 988 * 0.92, rel=1e-9)
    assert dt["output_torque_peak_Nm"] == pytest.approx(min(30 * 0.0467, 4.56) * 20700 / 988 * 0.92)
    assert 1.5 < dt["track_speed_nominal_m_s"] < 1.8
