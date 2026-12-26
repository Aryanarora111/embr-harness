"""Numbers for gate G_replay_compare, measured on the running dashboard server (checks/api_metrics.py)."""
from embr_twin.checks import api_metrics


def measure() -> dict:
    return api_metrics.measure("G_replay_compare")
