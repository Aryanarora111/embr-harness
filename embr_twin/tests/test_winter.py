"""Snow, a battery that runs down, and sensor readings that arrive late."""
import copy
import math

import numpy as np
import pytest

from embr_twin.forecast.study import Study
from embr_twin.rover.battery import Battery
from embr_twin.scene.priors import ScenePrior
from embr_twin.sensors.gnss import GnssReceiver

try:
    import embr_local_sim  # noqa: F401

    HAVE_SIM = True
except ImportError:
    HAVE_SIM = False
needs_sim = pytest.mark.skipif(not HAVE_SIM, reason="needs the rover simulator")
WINTER, BUDGET = "quail_ridge_winter_v1", "budget:embr_cad_v1"
fixed = lambda v: {"dist": "fixed", "value": v}  # noqa: E731


def winter(**groups) -> ScenePrior:
    """The winter prior with some values set, e.g. winter(sensors={"lidar_delay_s": 0.1})."""
    spec = copy.deepcopy(ScenePrior.load(WINTER).spec)
    for group, values in groups.items():
        assert values.keys() <= spec[group].keys()
        spec[group].update({k: fixed(v) for k, v in values.items()})
    return ScenePrior(spec)


def env_with(seed=9_700_000, prior=None, **cfg):
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(rover=BUDGET, scene_prior=WINTER, fast_ticks=True, **cfg))
    env.reset(seed=seed, options={"prior": prior or winter()})
    return env


def scenes(**snow):
    from embr_twin.geo.dem import Patch

    out = []
    for p in (0.0, 1.0):
        flat = Patch(np.zeros((81, 81)), 1.0, 40.0, 0.0, 0.0, 400.0)
        prior = winter(snow={"probability": p, **snow})
        prior.spec["trees"] = ScenePrior.load("quail_ridge_v0").spec["trees"]  # mapped trees need a real place
        out.append(prior.sample(flat, np.random.default_rng(5)))
    return out


def test_every_new_number_says_where_it_comes_from():
    spec = ScenePrior.load(WINTER).spec
    new = [v for g in ("battery", "snow") for v in spec[g].values()] + [spec["sensors"][k] for k in ("lidar_delay_s", "imu_delay_s", "gnss_delay_s")]
    new += [u for sc in Study.load(WINTER).spec["scenarios"].values() for u in sc.get("unknowns", {}).values()]
    assert len(new) > 15
    assert all(v["basis"].startswith(("ASSUMED", "SOURCE", "DESIGN", "off unless")) for v in new)


def test_snow_depth_is_what_the_station_reported():
    from embr_twin.geo.import_weather import load

    low, _, high = load("quail_ridge")["months"]["1"]["snow_depth_m_p05_p50_p95"]
    depth = ScenePrior.load(WINTER).spec["snow"]["depth_m"]
    assert (depth["low"], depth["high"]) == pytest.approx((low, high), abs=0.01)


def test_snow_lies_over_the_same_world():
    bare, white = scenes(depth_m=0.2, carried_share=0.5, friction=0.4, resistance=0.05)
    assert [(r.x, r.y, r.rz) for r in bare.rocks] == [(r.x, r.y, r.rz) for r in white.rocks]
    assert len(bare.trees) == len(white.trees) and len(bare.logs) == len(white.logs)
    lift = white.truth.heights_local - bare.truth.heights_local
    start = bare.rocks[0].z - white.rocks[0].z  # everything moved down by the snow under the rover
    assert (lift + start).mean() == pytest.approx(0.1, abs=0.02) and (lift + start).min() >= 0
    assert white.truth.height_local(0.0, 0.0) == pytest.approx(0.0, abs=1e-9)
    assert not any(r.free for r in white.rocks) and any(r.free for r in bare.rocks)
    assert white.ground_friction == 0.4 and white.extra_resistance == 0.05
    assert bare.extra_resistance == 0.0 and bare.params["snow_depth_m"] == 0.0


def test_a_misspelt_snow_value_is_an_error():
    prior = winter()
    prior.spec["snow"]["dept_m"] = prior.spec["snow"].pop("depth_m")
    from embr_twin.geo.dem import Patch

    with pytest.raises(ValueError, match="snow needs"):
        prior.sample(Patch(np.zeros((81, 81)), 1.0, 40.0, 0.0, 0.0, 400.0), np.random.default_rng(0), objects=False)


def test_battery_against_a_hand_calculation():
    b = Battery(400.0, 0.8, 1.0, 0.5, 30.0, gear_efficiency=0.8)
    for _ in range(100):  # 36 s: two wheels pull 10 N m at 5 rad/s, one brakes, one stands
        b.drain(((10.0, 5.0), (10.0, 5.0), (-10.0, 5.0), (10.0, 0.0)), 0.36)
    assert b.used_wh == pytest.approx((100.0 / 0.4 + 30.0) / 100)
    assert b.left == pytest.approx(1.0 - 2.8 / 320.0) and not b.empty
    with pytest.raises(ValueError):
        Battery(400.0, 0.8, 1.2, 0.5, 30.0)


def test_the_forecast_takes_the_battery_from_the_rover():
    d = Study.load(WINTER).draw("nominal", 3)
    b = d["prior"]["battery"]
    assert b["capacity_wh"]["value"] == d["unknowns"]["rover.battery_wh"]
    assert b["capacity_wh"]["value"] * b["usable_fraction"]["value"] == pytest.approx(d["unknowns"]["rover.battery_usable_wh"])


def test_a_late_fix_says_when_it_was_measured():
    now, late = (GnssReceiver(1.0, rng=np.random.default_rng(2), late_s=s) for s in (0.0, 0.5))
    ticks = [round(0.02 * i, 2) for i in range(200)]
    a = [(t, f) for t in ticks if (f := now.sample(t, (t, 0.0)))]
    b = [(t, f) for t in ticks if (f := late.sample(t, (t, 0.0)))]
    assert [f for _, f in b] == [f for _, f in a][: len(b)] and len(b) == 3
    assert all(t == pytest.approx(f.t + 0.5) for t, f in b)


def test_late_readings_are_old_ones_not_changed_ones():
    pytest.importorskip("embr_local_sim")
    from dataclasses import make_dataclass

    from embr_twin.sensors.latency import IMU, LIDAR, LateSensors

    Reading = make_dataclass("Reading", ["sim_time", "wheel_odom_x", *LIDAR, *IMU])
    late, seen = LateSensors(50.0, lidar_s=0.1, imu_s=0.04), []
    for i in range(10):
        seen.append(late.deliver(Reading(i, i, *[i] * (len(LIDAR) + len(IMU)))))
    assert [r.lidar_stamp_sim for r in seen] == [0, 0, 0, 0, 0, 0, 1, 2, 3, 4]
    assert [r.imu_quat_wxyz for r in seen] == [0, 0, 0, 1, 2, 3, 4, 5, 6, 7]
    assert [r.wheel_odom_x for r in seen] == list(range(10))
    r = Reading(*[1] * 13)
    assert LateSensors(50.0).deliver(r) is r


@needs_sim
def test_a_late_scan_is_used_and_a_stale_one_is_unknown_space():
    from embr_twin.rl.env import UNKNOWN_RANGE

    late = env_with(prior=winter(sensors={"lidar_delay_s": 0.2}))
    for _ in range(5):
        obs = late.step((0.5, 0.0))[0]
    assert late.supervisor.fault is None and late.view().lidar_valid
    assert late._sens.sim_time - late._sens.lidar_stamp_sim == pytest.approx(0.2)

    stale = env_with(prior=winter(sensors={"lidar_delay_s": 0.3}))
    allowed = []
    stale.on_tick.append(lambda sens, gt, asked, ok, fix: allowed.append(ok))
    for _ in range(8):
        obs = stale.step((0.5, 0.3))[0]
    v = stale.view()
    assert stale.supervisor.fault == "lidar_stale"
    assert allowed[0][0] > 0 and set(allowed[-50:]) == {(0.0, 0.0)}  # until the scan is 0.25 s old it still counts
    assert not v.lidar_valid and v.lidar_ranges.size == 0
    assert (obs[stale.obs_layout["lidar"]] == UNKNOWN_RANGE).all()
    from embr_twin.autonomy.planner import LocalPlanner

    p = LocalPlanner()
    p.act(v)
    assert p.act(v)[0] == 0.0  # and the planner does not drive on it either


@needs_sim
def test_snow_drags_and_the_battery_pays_for_it():
    drag, spent = [], []
    for snow in ({"probability": 0.0}, {"probability": 1.0, "depth_m": 0.0, "resistance": 0.1, "friction": 0.6}):
        env = env_with(prior=winter(snow=snow, battery={"electronics_w": 0.0}))
        m = env._tsim.sim.model
        drag.append(float(m.dof_frictionloss.sum()))
        for _ in range(20):
            info = env.step((1.0, 0.0))[4]
        spent.append(info["energy_wh"] / max(info["path_length_m"], 0.1))
        weight = 9.81 * sum(m.body_mass[b] for b in env._tsim._rover_bodies)
        assert 0 < env.view().battery_left < 1
    assert drag[1] - drag[0] == pytest.approx(0.1 * weight * env._tsim.params.wheel_radius, rel=1e-6)
    assert spent[1] > spent[0] > 0


@needs_sim
def test_an_empty_battery_ends_the_drive():
    env = env_with(prior=winter(battery={"start_charge": 1e-5}))
    over = False
    while not over:
        _, _, over, cut, info = env.step((1.0, 0.0))
        assert not cut
    assert info["outcome"] == "battery_empty" and env.view().battery_left == 0.0


@needs_sim
def test_worlds_without_a_battery_model_say_so():
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig())
    env.reset(seed=1)
    assert env.view().battery_left is None and env.step((0.0, 0.0))[4]["energy_wh"] is None


def test_months_with_snow_use_the_snow_scenario():
    from embr_twin.forecast.analysis import by_month

    rows = [{"scenario": s, "draw": k, "episode": 0, "outcome": "success" if s == "dry" else "no_progress"}
            for s in ("dry", "wet", "snow") for k in range(10)]
    w = {"months": {"1": {"wet_share": 0.5, "snow_on_ground_share": 0.8}, "6": {"wet_share": 0.5, "snow_on_ground_share": None}}}
    out = by_month(rows, w, "dry", "wet", "snow")
    assert [m["success"] for m in out] == pytest.approx([0.1, 0.5]) and out[0]["snow_simulated"]
    assert by_month(rows, w, "dry", "wet")[0]["success"] == pytest.approx(0.5)
    assert math.isfinite(out[0]["ci90"][0])
