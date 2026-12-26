"""What a drive along the trail looked like, for showing it afterwards: the path, the obstacles beside it, the helps.

Everything is in map coordinates (E, N). This is a recording for people and reports. No controller reads it.

    trip = Trip()
    trip.surroundings(scene, centre)          # after every reset that brings new or more obstacles
    trip.step(env, centre, believed_en)       # after every control step
    trip.help(at_en, along_m, outcome)        # when a person has to step in
    row.update(trip.result())
"""
from __future__ import annotations

import numpy as np

EVERY_S = 2.0  # one point of the path
BESIDE_M = 5.0  # obstacles further than this from the driven path are left out


class Trip:
    def __init__(self) -> None:
        self.clock, self.leg, self.track, self.helps, self._seen = 0.0, -1, [], [], {}
        self._t, self._next = 0.0, 0.0

    def surroundings(self, scene, centre) -> None:
        self.clock, self._t, self._next, self.leg = self.clock + self._t, 0.0, 0.0, self.leg + 1
        cx, cy = centre
        rows = [{"kind": "tree", "E": cx + q.x, "N": cy + q.y, "size": q.dbh} for q in scene.trees]
        rows += [{"kind": "rock", "E": cx + q.x, "N": cy + q.y, "size": q.rx + q.ry} for q in scene.rocks]
        rows += [{"kind": "log", "E": cx + q.x, "N": cy + q.y, "size": 2 * q.radius, "length": q.length, "yaw": q.yaw} for q in scene.logs]
        self._seen[self.leg] = [{k: round(float(v), 2) if k != "kind" else v for k, v in r.items()} for r in rows]

    def step(self, env, centre, believed_en) -> None:
        self._t = env.t
        if env.t + 1e-9 < self._next:
            return
        self._next = env.t + EVERY_S
        g = env._tsim.sim.snapshot()[0]
        self.track.append([round(self.clock + env.t, 1), round(centre[0] + g.root_pos[0], 2), round(centre[1] + g.root_pos[1], 2), round(g.yaw, 2),
                           round(float(believed_en[0]), 2), round(float(believed_en[1]), 2), self.leg])

    def help(self, at_en, along_m: float, outcome: str) -> None:
        self.helps.append({"t": round(self.clock + self._t, 1), "E": round(float(at_en[0]), 2), "N": round(float(at_en[1]), 2),
                           "along_m": round(float(along_m), 1), "outcome": outcome})

    def result(self) -> dict:
        near = []
        path = np.array(self.track, float).reshape(-1, 7)
        for leg, rows in self._seen.items():
            p = path[path[:, 6] == leg, 1:3]
            near += [{**r, "leg": leg} for r in rows if len(p) and np.hypot(*(p - (r["E"], r["N"])).T).min() < BESIDE_M + r.get("length", 0.0) / 2]
        return {"track": self.track, "help_places": self.helps, "obstacles": near}
