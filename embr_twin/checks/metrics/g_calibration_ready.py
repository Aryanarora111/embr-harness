"""Numbers for gate G_calibration_ready: hidden values found again in simulated logs. No log of a real rover is involved."""
from embr_twin.calibration.drive import Values
from embr_twin.calibration.fit import fit, practice
from embr_twin.rover.config import RoverConfig

HIDDEN = (Values(0.48, 15.0, 2.2), Values(0.75, 9.0, 1.2))  # a strong rover on loose ground, a weak one on firm ground


def _split_enforced() -> bool:
    import numpy as np

    n = 200
    log = {"name": "a", "source": "simulation", "slope_deg": 0.0, "heading_deg": 0.0, "asked": np.zeros((n, 2)), "wheel_v": np.zeros(n), "gyro_z": np.zeros(n)}
    refused = 0
    for check in ([], [{**log, "name": "the same log under another name"}]):
        try:
            fit(RoverConfig.load("embr_estimated"), [log], check)
        except ValueError:
            refused += 1
    return refused == 2


def measure() -> dict:
    runs = [practice(v, seed=i) for i, v in enumerate(HIDDEN)]
    return {"synthetic_recovery_rel_err": max(e for r in runs for e in r["relative_error"].values()),
            "holdout_split_enforced": _split_enforced(),
            "real_data_claimed": any("robot" in r["source"] for r in runs), "runs": runs}
