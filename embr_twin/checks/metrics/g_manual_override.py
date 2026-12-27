"""Numbers for gate G_manual_override, measured on the running dashboard server (checks/api_metrics.py)."""
from embr_twin.checks import api_metrics


def measure() -> dict:
    return api_metrics.measure("G_manual_override")
