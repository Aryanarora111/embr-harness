"""Mapped paths and roads of a site, and named routes along them. Read-only: no network, no geo libraries.

    from embr_twin.geo.paths import Paths
    p = Paths.load(site)
    xy = p.route(name)                    # points [E, N] in the terrain's coordinates, about 5 m apart or less
    p.nearest(east, north)           # distance to the closest path, and which one

The files in geo/routes/ are made by geo/import_paths.py from a map source and carry its licence.
"""
from __future__ import annotations

import heapq
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from embr_twin.defaults import SITE

ROUTES = Path(__file__).resolve().parent / "routes"
# How much longer a walk may be to stay off the road: a metre of road counts as this many metres.
WEIGHT = {"path": 1.0, "track": 1.0, "footway": 1.2, "cycleway": 1.2, "bridleway": 1.0, "pedestrian": 1.2, "service": 2.0, "steps": math.inf}
WEIGHT_OTHER = 3.0


def length(xy: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(xy, axis=0), axis=1).sum())


def densify(xy: np.ndarray, step: float) -> np.ndarray:
    """The same line with no gap longer than `step` metres. Original points are kept."""
    out = [xy[:1]]
    for a, b in zip(xy[:-1], xy[1:]):
        n = max(1, math.ceil(float(np.linalg.norm(b - a)) / step))
        out.append(a + (b - a) * np.linspace(1 / n, 1, n)[:, None])
    return np.concatenate(out)


def _project(xy: np.ndarray, q: np.ndarray) -> tuple[float, int, np.ndarray]:
    """Distance from q to the line, the piece it is on, and the closest point."""
    a, d = xy[:-1], np.diff(xy, axis=0)
    t = np.clip(((q - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
    near = a + t[:, None] * d
    gap = np.linalg.norm(near - q, axis=1)
    i = int(gap.argmin())
    return float(gap[i]), i, near[i]


def find_route(pieces: list[dict[str, Any]], start: tuple[float, float], end: tuple[float, float],
               weight: dict[str, float] = WEIGHT) -> tuple[np.ndarray, list[int]]:
    """Cheapest way between the mapped points closest to `start` and `end`.

    A piece is {"nodes": [a, b], "class": str, "xy": array}; pieces that share a node are connected.
    Start and end may lie in the middle of a piece. Returns the line and the pieces used.
    """
    usable = [i for i, p in enumerate(pieces) if weight.get(p["class"], WEIGHT_OTHER) < math.inf and len(p["xy"]) > 1]
    if not usable:
        raise ValueError("no usable paths")
    graph: dict[Any, list[tuple[float, Any, np.ndarray, int]]] = {}

    def link(a, b, xy, i):
        cost = length(xy) * weight.get(pieces[i]["class"], WEIGHT_OTHER)
        graph.setdefault(a, []).append((cost, b, xy, i))
        graph.setdefault(b, []).append((cost, a, xy[::-1], i))

    for i in usable:
        link(*pieces[i]["nodes"], np.asarray(pieces[i]["xy"], dtype=float), i)
    ends = []
    for name, q in (("start", start), ("end", end)):
        hits = {i: _project(np.asarray(pieces[i]["xy"], dtype=float), np.asarray(q, dtype=float)) for i in usable}
        i = min(hits, key=lambda k: hits[k][0])
        ends.append((name, i, hits[i][1], hits[i][2]))
        xy = np.asarray(pieces[i]["xy"], dtype=float)
        _, k, at = hits[i]
        link(pieces[i]["nodes"][0], name, np.vstack([xy[:k + 1], at]), i)
        link(name, pieces[i]["nodes"][1], np.vstack([at, xy[k + 1:]]), i)
    if ends[0][1] == ends[1][1]:  # both on one piece: the direct stretch between them
        _, i, k0, p0 = ends[0]
        _, _, k1, p1 = ends[1]
        xy = np.asarray(pieces[i]["xy"], dtype=float)
        first = k0 < k1 or (k0 == k1 and np.linalg.norm(p0 - xy[k0]) <= np.linalg.norm(p1 - xy[k0]))
        between = xy[k0 + 1:k1 + 1] if first else xy[k1 + 1:k0 + 1][::-1]
        link("start", "end", np.vstack([p0, between, p1]), i)
    best, back, heap, tick = {"start": 0.0}, {}, [(0.0, 0, "start")], 0
    while heap:
        c, _, u = heapq.heappop(heap)
        if u == "end":
            break
        if c > best[u]:
            continue
        for w, v, xy, i in graph[u]:
            if c + w < best.get(v, math.inf):
                best[v], back[v], tick = c + w, (u, xy, i), tick + 1
                heapq.heappush(heap, (c + w, tick, v))
    if "end" not in best:
        raise ValueError("the mapped paths do not connect start and end")
    parts, used, v = [], [], "end"
    while v != "start":
        v, xy, i = back[v]
        parts.append(xy)
        used.append(i)
    line = np.vstack(parts[::-1])
    keep = np.r_[True, np.linalg.norm(np.diff(line, axis=0), axis=1) > 1e-6]
    return line[keep], used[::-1]


class Paths:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec
        self.pieces = [{**p, "xy": np.asarray(p["xy"], dtype=float)} for p in spec["paths"]]

    @classmethod
    def load(cls, name_or_path: str | Path = SITE) -> "Paths":
        p = Path(name_or_path)
        return cls(json.loads((p if p.suffix else ROUTES / f"{name_or_path}.json").read_text(encoding="utf-8")))

    @property
    def routes(self) -> list[str]:
        return list(self.spec["routes"])

    def route(self, name: str, step: float = 5.0) -> np.ndarray:
        if name not in self.spec["routes"]:
            raise KeyError(f"no route {name!r}; known: {self.routes}")
        return densify(np.asarray(self.spec["routes"][name]["xy"], dtype=float), step)

    def nearest(self, e: float, n: float, classes: tuple[str, ...] | None = None) -> tuple[float, dict[str, Any]]:
        use = [p for p in self.pieces if classes is None or p["class"] in classes]
        gaps = [_project(p["xy"], np.array([e, n]))[0] for p in use]
        i = int(np.argmin(gaps))
        return gaps[i], use[i]
