"""One run in one of the rover team's three hot rooms (HEATRobotics/EMBR-AutoBot pull request 88), with their controller.

The rooms are not in the rover team's main branch yet, so this reads them from a checkout of the pull request and copies
nothing. Point EMBR_ROOMS_SRC at its `embr_autonomy/simulation/mujoco/src`:

    git clone https://github.com/HEATRobotics/EMBR-AutoBot.git rooms && cd rooms
    git fetch origin pull/88/head && git checkout 96b38fe4913d18dd22230235c2d23bda9758ed5d
    export EMBR_ROOMS_SRC=$PWD/embr_autonomy/simulation/mujoco/src

Once the pull request is merged the installed simulator has the rooms and the variable is not needed. This file runs as a
program of its own (see checks/metrics/r2_three_room_thermal.py), because it must import another copy of `embr_local_sim`.
It imports nothing from embr_twin: what runs is the rover team's code alone.
"""
from __future__ import annotations

import copy
import json
import math
import sys

LIMIT_S = 200.0


def run(number: int, seed: int) -> dict:
    from embr_local_sim import two_rooms
    from embr_local_sim.body import apply_body
    from embr_local_sim.hot_room import begin_hotspot_mission
    from embr_local_sim.mission import MissionMachine
    from embr_local_sim.model import RobotParams
    from embr_local_sim.physics import Simulator
    from embr_local_sim.worlds import prepare_world

    room = (two_rooms.ROOM_1, two_rooms.ROOM_2, two_rooms.ROOM_3)[number - 1]
    p = apply_body(RobotParams(morphology="cad"))
    sim = Simulator(params=p, world=prepare_world(room, seed, p.morphology), seed=seed)
    sim.reset()
    begin_hotspot_mission(sim, histogram=True)
    m, calls = sim.mission, []
    config, start, tick = copy.deepcopy(m.config), m.start, m.tick

    def recorded_start(t):
        calls.append(("start", t, None, None))
        return start(t)

    def recorded_tick(view, *, wall):
        seen = copy.deepcopy(view)
        out = tick(view, wall=wall)
        calls.append(("tick", seen, wall, (out.velocity, out.turn)))
        return out

    m.start, m.tick = recorded_start, recorded_tick
    spot = sim.world.heat[0]
    hottest, bad, near = -math.inf, 0, math.inf
    while sim.data.time < LIMIT_S and sim.mission.state not in ("COMPLETE", "FAULT"):
        g = sim.step_control_tick()
        q = sim.snapshot()[1]
        bad += not sim.finite()
        if q.probe_valid and q.probe_c > hottest:
            hottest, near = float(q.probe_c), math.hypot(spot["x"] - g.root_pos[0], spot["y"] - g.root_pos[1])
    # The same controller again, given only the sensor views it got: a decision that comes out otherwise used something else.
    again, differ = MissionMachine(config), 0
    for kind, a, wall, want in calls:
        if kind == "start":
            again.start(a)
        else:
            out = again.tick(a, wall=wall)
            differ += (out.velocity, out.turn) != want
    end = sim.snapshot()[0].root_pos
    return {"room": number, "seed": seed, "state": sim.mission.state, "reason": sim.mission.reason, "time_s": round(float(sim.data.time), 2),
            "probe_max_c": hottest, "distance_at_probe_max_m": near, "spots_recorded": len(sim.mission.snapshot()["hotspots"]), "ticks_not_finite": bad, "decisions": len(calls),
            "oracle_reads": differ + bool(sim.mission.used_ground_truth), "told_where_the_spot_is": bool((sim.world.extras or {}).get("aim_at_spot")),
            "end": [float(v) for v in end]}


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]), int(sys.argv[2]))))
