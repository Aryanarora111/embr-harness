"""Drive logs: strict format, honest gaps, and a recorder that writes what happened."""
import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytest.importorskip("pyarrow")


def _cols(n=100):
    t = np.arange(n) * 0.02
    return {"t": t, "request_v": t * 0 + 0.3, "request_w": t * 0, "wheel_v": t * 0 + 0.29, "gyro_z": t * 0}


def test_round_trip_keeps_units_gaps_and_origin(tmp_path):
    import pyarrow.parquet as pq

    from embr_twin.logs import format as fmt

    c = {**_cols(), "gnss_e": np.where(np.arange(100) % 50 == 0, 1.5, np.nan)}
    p = fmt.write(tmp_path / "a.parquet", c, {"source": "robot", "notes": "test"})
    back, meta = fmt.read(p)
    assert meta["source"] == "robot" and "truth_e" not in back  # absent, not invented
    assert np.isnan(back["gnss_e"]).sum() == 98
    np.testing.assert_allclose(back["wheel_v"], c["wheel_v"], atol=1e-6)
    assert pq.read_schema(p).field("wheel_v").metadata[b"unit"] == b"m/s"


def test_format_reports_every_problem_at_once(tmp_path):
    from embr_twin.logs import format as fmt

    c = _cols()
    del c["gyro_z"]
    c["speed_mph"], c["t"] = c["t"], c["t"][::-1]
    with pytest.raises(ValueError) as e:
        fmt.write(tmp_path / "a.parquet", c, {"source": "guess"})
    assert all(w in str(e.value) for w in ("gyro_z", "speed_mph", "source", "increasing"))


@needs_sim
def test_recorder_writes_what_the_rover_did(tmp_path):
    from embr_twin.logs import format as fmt
    from embr_twin.logs.record import DriveRecorder
    from embr_twin.rl.env import EnvConfig, QuailRidgeNavEnv

    env = QuailRidgeNavEnv(EnvConfig(rover="budget:embr_cad_v1", scene_prior="quail_ridge_dtm_v1", fast_ticks=True))
    env.reset(seed=3_000_001)
    rec = DriveRecorder(env)
    for _ in range(15):
        env.step((1.0, 0.0))
    log, meta = fmt.read(rec.save(tmp_path / "d.parquet", driver="test"))
    assert len(log["t"]) == 150 and meta["source"] == "simulation" and meta["rover"]["chassis_mass_kg"] > 30
    assert log["request_v"][0] == pytest.approx(0.35) and log["wheel_v"][-1] > 0.1
    assert np.isfinite(log["gnss_e"]).sum() in (2, 3)  # one fix per second
