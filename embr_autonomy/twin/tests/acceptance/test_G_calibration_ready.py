"""G_calibration_ready: the way from a drive log to rover values works on logs whose answer is known."""
import numpy as np
import pytest

pytest.importorskip("mujoco")
pytest.importorskip("pyarrow")

from embr_twin.calibration import fit as F  # noqa: E402
from embr_twin.calibration.drive import Drive, Values, requests, simulate  # noqa: E402
from embr_twin.rover.config import RoverConfig  # noqa: E402

TRUTH = Values(ground_friction=0.55, wheel_torque_nm=11.0, wheel_drag_nm=1.9)


@pytest.fixture(scope="module")
def found():
    return F.practice(TRUTH, seed=7)


def test_hidden_values_are_found_within_ten_percent(found):
    assert max(found["relative_error"].values()) < 0.10, found


def test_held_out_drives_are_explained_better_than_before_and_named(found):
    assert found["misfit_on_check_logs"] < 0.5 * found["misfit_on_check_logs_before"]
    assert found["check_logs"] and not set(found["check_logs"]) & set(found["fit_logs"])
    assert found["source"] == ["simulation"]  # a practice run must not pass for a real calibration


def _log(tmp_path, name, source="robot", **meta):
    from embr_twin.logs import format as fmt

    rover = RoverConfig.load("embr_estimated")
    d = Drive(name, 0.0, 0.0, ((0, 0, 1), (0, 1, 2)))
    c = simulate(rover, TRUTH, requests(d, 0.8, 1.8), d.slope_deg, d.heading_deg, noise_seed=1)
    return fmt.write(tmp_path / f"{name}.parquet", c, {"source": source, **meta}), c


def test_a_log_file_is_read_in_the_common_format(tmp_path):
    path, c = _log(tmp_path, "a", slope_deg=0.0, heading_deg=0.0)
    q = F.load(path)
    assert q["source"] == "robot" and len(q["asked"]) == pytest.approx(len(c["t"]), abs=1)
    n = len(q["gyro_z"])
    np.testing.assert_allclose(q["gyro_z"], c["gyro_z"][:n], atol=1e-4)
    np.testing.assert_allclose(q["asked"], np.column_stack([c["request_v"], c["request_w"]])[:n], atol=1e-6)


def test_a_log_without_its_slope_is_refused(tmp_path):
    path, _ = _log(tmp_path, "b")
    with pytest.raises(ValueError, match="slope_deg"):
        F.load(path)


def test_fit_and_check_logs_must_differ(tmp_path):
    q = F.load(_log(tmp_path, "c", slope_deg=0.0, heading_deg=0.0)[0])
    rover = RoverConfig.load("embr_estimated")
    with pytest.raises(ValueError, match="both"):
        F.fit(rover, [q], [{**q, "name": "renamed"}])
    with pytest.raises(ValueError, match="check"):
        F.fit(rover, [q], [])
