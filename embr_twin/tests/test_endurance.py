import numpy as np
import pytest

from embr_twin.rover.endurance import G, wh_per_m


def test_energy_per_metre_against_a_hand_calculation():
    e = {"motion_resistance": 0.1, "turning_factor": 1.0, "motor_and_controller_efficiency": 0.5, "electronics_w": 35.0, "moving_share": 1.0}
    flat = wh_per_m(np.zeros(4), 50.0, 0.35, 0.8, e)
    assert flat * 3600 == pytest.approx(50 * G * 0.1 / (0.8 * 0.5) + 35 / 0.35)
    # Up and down the same hill costs more than flat only when the descent is steeper than the resistance.
    gentle, steep = np.array([0.05, -0.05]), np.array([0.3, -0.3])
    assert wh_per_m(gentle, 50.0, 0.35, 0.8, e) == pytest.approx(flat)
    assert wh_per_m(steep, 50.0, 0.35, 0.8, e) > 1.3 * flat
