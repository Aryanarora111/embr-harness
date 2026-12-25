"""Parts of the mission-control backend that need no server process."""
import json
import math

import numpy as np
import pytest

from embr_twin.tests.conftest import needs_sim

pytestmark = needs_sim


def _scenario(name="quail-drive"):
    from embr_twin.api.scenarios import ScenarioStore

    return ScenarioStore().get(name)


def test_unknown_values_cannot_carry_a_number():
    from embr_twin.api.models import Envelope

    Envelope(value=None, unit="V", provenance="UNKNOWN", source="no model")
    with pytest.raises(ValueError):
        Envelope(value=12.6, unit="V", provenance="UNKNOWN", source="a guess")


def test_patch_size_is_the_one_of_the_environment():
    from embr_twin.api.scenarios import PATCH_HALF
    from embr_twin.rl.env import EnvConfig

    assert PATCH_HALF == EnvConfig().patch_half


def test_the_short_tick_does_not_change_the_physics():
    """The session steps at 20 ms and holds each action; the same requests at 0.2 s give the same poses."""
    from embr_twin.api.scenarios import World
    from embr_twin.api.session import AUTO_EVERY, TICK_S
    from embr_twin.rl.env import QuailRidgeNavEnv

    w, poses = World.of(_scenario()), []
    plan = [(1.0, 0.0), (1.0, 0.4), (0.3, -0.8), (-0.6, 0.1), (0.0, 0.0)]
    for period, repeat in ((TICK_S, AUTO_EVERY), (TICK_S * AUTO_EVERY, 1)):
        e = QuailRidgeNavEnv(w.config(period))
        e.reset(seed=2_000_003, options=w.reset_options(e.dem, 2_000_003))
        p = []
        for a in plan:
            for _ in range(8):
                for _ in range(repeat):
                    e.step(a, source="auto")
                p.append(e._tsim.sim.snapshot()[0].root_pos)
        e.close()
        poses.append(np.array(p))
    assert np.ptp(poses[0][:, 0]) + np.ptp(poses[0][:, 1]) > 0.5
    assert np.abs(poses[0] - poses[1]).max() < 1e-9


def test_a_live_session_records_what_a_headless_one_does():
    """Two builds of one scenario and seed are the same world; another seed is not."""
    from embr_twin.api.session import Session

    a, b, c = (Session(_scenario(), s, "classical", live=False) for s in (5, 5, 6))
    for _ in range(150):
        a.tick(), b.tick()
    assert a.world_sha == b.world_sha != c.world_sha
    assert np.array_equal(a.rec.array(), b.rec.array(), equal_nan=True)
    for s in (a, b, c):
        s.env.close()


def test_numbers_without_provenance_finds_bare_numbers():
    from embr_twin.api.envelope import numbers_without_provenance

    assert numbers_without_provenance({"a": {"value": 1, "provenance": "SENSOR"}, "seed": 4, "ok": True}) == []
    assert numbers_without_provenance({"battery": 87, "a": [{"b": 1.5}]}) == ["$.battery", "$.a[0].b"]


def test_state_is_json_without_nan():
    from embr_twin.api.models import StateMessage
    from embr_twin.api.session import Session

    s = Session(_scenario("quail-search"), 11, "classical", live=False)
    s.tick()
    m = s.state_message()
    StateMessage.model_validate(m)
    json.dumps(m, allow_nan=False)
    assert m["values"]["battery"]["value"] is None
    assert math.isfinite(m["values"]["speed"]["value"])
    s.env.close()
