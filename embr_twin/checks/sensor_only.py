"""Does a controller decide from the sensors alone? Repeat its decisions with nothing but the recorded MissionViews.

A controller that also looked at the simulator would decide something else here, where there is no simulator: the
views went through pickle, so they hold no reference to one, and the controller is a new copy.
"""
from __future__ import annotations

import pickle
from typing import Any, Callable

import numpy as np

from embr_twin.autonomy.view import MissionView


class Recorder:
    """Wraps a controller with `act(view)` and keeps every view it got and every request it made."""

    def __init__(self, policy) -> None:
        self.policy, self.views, self.requests = policy, [], []

    def reset(self) -> None:
        self.policy.reset()
        self.views, self.requests = [], []

    def act(self, view: MissionView):
        self.views.append(view)
        self.requests.append(tuple(float(v) for v in self.policy.act(view)))
        return self.requests[-1]

    def tape(self) -> bytes:
        return pickle.dumps((self.views, self.requests))


def oracle_reads(tape: bytes, make_policy: Callable[[], Any]) -> int:
    """Decisions that cannot be repeated from the sensor views alone. 0 for an honest controller."""
    views, requests = pickle.loads(tape)
    if not views or any(type(v) is not MissionView for v in views):
        raise ValueError("nothing recorded, or the controller was given something other than MissionViews")
    policy = make_policy()
    policy.reset()
    again = [tuple(float(x) for x in policy.act(v)) for v in views]
    return int(sum(not np.array_equal(a, b) for a, b in zip(again, requests)))
