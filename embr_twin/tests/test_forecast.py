"""Forecasts: draws, resuming and the statistics, each checked against a known answer."""
import json

import numpy as np
import pytest

from embr_twin.forecast.analysis import compare, drivers, odds, two_level
from embr_twin.forecast.study import Study, set_path


def test_scenarios_share_the_same_rover_and_differ_only_where_they_should():
    s = Study.load()
    base = s.draw("nominal", 5)
    assert base == s.draw("nominal", 5) and base["unknowns"] != s.draw("nominal", 6)["unknowns"]
    slippery = s.draw("slippery", 5)
    assert slippery["rover"]["chassis_mass_kg"] == base["rover"]["chassis_mass_kg"]
    assert {k for k in base["unknowns"] if base["unknowns"][k] != slippery["unknowns"][k]} == {"ground.friction.mean"}
    heavy = s.draw("extra_payload", 5)["unknowns"]
    assert heavy["rover.mass_kg"] == pytest.approx(base["unknowns"]["rover.mass_kg"] + 10)
    assert heavy["rover.wheel_torque_nm"] == base["unknowns"]["rover.wheel_torque_nm"]
    assert "rover" not in base["prior"]  # mass and torque are not varied twice


def test_a_typo_in_a_study_is_an_error():
    with pytest.raises(KeyError):
        set_path({"ground": {"friction": 1}}, "ground.fricton", 2)


def test_two_kinds_of_uncertainty_are_told_apart():
    n = np.full(400, 5)
    rng = np.random.default_rng(0)
    same = two_level(rng.binomial(n, 0.7), n)  # every rover has the same chance
    apart = two_level(rng.binomial(n, rng.beta(1.4, 0.6, 400)), n)  # chances differ a lot between rovers
    width = lambda q: q[2] - q[0]  # noqa: E731
    for r in (same, apart):
        assert r["average_p05_p50_p95"][1] == pytest.approx(0.7, abs=0.04) and width(r["average_p05_p50_p95"]) < 0.08
    assert width(same["one_rover_p05_p50_p95"]) < 0.25
    assert width(apart["one_rover_p05_p50_p95"]) == pytest.approx(np.ptp(np.quantile(rng.beta(1.4, 0.6, 10**5), [0.05, 0.95])), abs=0.08)


def test_average_range_covers_the_truth_about_as_often_as_it_says():
    rng, hits = np.random.default_rng(1), 0
    n = np.full(60, 3)
    for i in range(120):
        q = two_level(rng.binomial(n, rng.beta(3.0, 1.5, 60)), n, samples=4000)["average_p05_p50_p95"]
        hits += q[0] <= 2 / 3 <= q[2]
    assert 0.80 <= hits / 120 <= 0.98  # nominal 0.90


def _rows(p, scenario="nominal", factor=None, n=300):
    rng = np.random.default_rng(7)
    out = []
    for k in range(n):
        x = rng.uniform()
        chance = p if factor is None else np.clip(p + factor * (x - 0.5), 0, 1)
        for j in range(3):
            out.append({"scenario": scenario, "draw": k, "episode": j, "time_s": 10.0, "unknowns": {"real": x, "noise": float(rng.uniform())},
                        "outcome": "success" if rng.uniform() < chance else "stuck"})
    return out


def test_drivers_finds_the_real_one_and_not_the_noise():
    d = {r["factor"]: r for r in drivers(_rows(0.5, factor=0.8))}
    assert d["real"]["clear"] and d["real"]["difference"] == pytest.approx(0.8 * 2 / 3, abs=0.1)
    assert not d["noise"]["clear"]


@pytest.mark.parametrize("draws,episodes", [(60, 3), (16, 1)])
def test_drivers_rarely_calls_chance_clear(draws, episodes):
    """Draws differ in how well they do, but no factor explains it. Designed to be wrong in 10% of studies."""
    false = 0
    for study in range(100):
        rng, rows = np.random.default_rng(study), []
        for k in range(draws):
            chance, unknowns = rng.beta(2, 1.5), {f"u{i}": float(rng.uniform()) for i in range(12)}
            for j in range(episodes):
                place = {f"p{i}": float(rng.uniform()) for i in range(6)}
                rows += [{"scenario": sc, "draw": k, "episode": j, "unknowns": unknowns, "place": place,
                          "outcome": "success" if rng.uniform() < chance else "no_progress"} for sc in "abcd"]
        false += any(r["clear"] for r in drivers(rows, n_shuffle=300))
    assert false <= 18, false  # 3 standard deviations above 10


def test_void_episodes_are_reported_but_not_counted():
    rows = _rows(1.0, n=10)
    rows[0]["outcome"], rows[1]["outcome"] = "sim_error", "bad_start"
    o = odds(rows)
    assert o["episodes"] == 30 and o["counted"] == 28 and o["void"] == {"sim_error": 1, "bad_start": 1}
    assert o["success_count"] == 28 and compare(rows, "nominal", "missing") is None


def test_a_campaign_resumes_and_refuses_a_different_setup(tmp_path):
    pytest.importorskip("embr_local_sim")
    from embr_twin.forecast.runner import read_rows, run

    s = Study.load()
    kw = dict(scenarios=["nominal"], episodes=1, workers=2)
    assert len(list(run(s, tmp_path, draws=1, **kw))) == 1
    with open(tmp_path / "episodes.jsonl", "a") as f:
        f.write('{"scenario": "nominal", "draw": 1, "epi')  # killed while writing
    assert [r["draw"] for r in run(s, tmp_path, draws=2, **kw)] == [1]
    rows = read_rows(tmp_path)
    assert [r["draw"] for r in rows] == [0, 1] and all(r["outcome"] != "sim_error" for r in rows), rows
    other = json.loads(json.dumps(s.spec))
    other["leg"]["max_m"] = 20.0
    with pytest.raises(ValueError, match="study"):
        list(run(Study(other), tmp_path, draws=2, **kw))


def test_the_setup_covers_every_input_and_unknown_keys_are_refused(tmp_path, monkeypatch):
    pytest.importorskip("embr_local_sim")
    from embr_twin.forecast import runner

    m = runner.manifest_for(Study.load(), "drive", "planner")
    assert {"site_sha256", "objects_sha256", "rover_code_sha256"} <= m.keys() and all(m[k] for k in ("site_sha256", "objects_sha256", "rover_code_sha256"))
    model = tmp_path / "model.zip"
    model.write_bytes(b"one")
    a = runner.policy_hash(f"hybrid:{model}")
    model.write_bytes(b"two")
    assert a and runner.policy_hash(f"hybrid:{model}") != a and runner.policy_hash(str(tmp_path)) == runner.policy_hash(str(model))
    with pytest.raises(FileNotFoundError):
        runner.policy_hash("hybrid:no_such_policy")
    with pytest.raises(ValueError, match="zone"):
        Study({**Study.load().spec, "zone": "somewhere"})


def test_trail_study_puts_both_ends_of_every_leg_on_the_route():
    from embr_twin.forecast.site import LegSampler
    from embr_twin.geo.dem import DEM
    from embr_twin.geo.paths import Paths

    base, s = Study.load(), Study.load("quail_ridge_trail_v1")
    assert s.scenarios == base.scenarios and s.leg("nominal")["min_m"] == base.leg("nominal")["min_m"]
    paths = Paths.load(s.spec["site"])
    dem = DEM.load(name="hrdem1m@campus_to_quail_ridge")
    sampler = LegSampler(dem, s.spec["site"], s.leg("nominal"))
    route = paths.route("pine_trail", step=1.0)
    for i in range(10):
        leg = sampler.sample(np.random.default_rng(i))
        for x, y in ((0, 0), leg["goal"]):
            assert np.linalg.norm(route - (leg["centre"][0] + x, leg["centre"][1] + y), axis=1).min() < 1.0
        assert 8.0 <= leg["leg_m"] <= 25.0
