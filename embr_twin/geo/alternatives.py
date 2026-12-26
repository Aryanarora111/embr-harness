"""Other mapped ways between the ends of a route, to compare with it. No network: uses the paths already imported.

    python -m embr_twin.geo.alternatives --site quail_ridge       # run again after geo/import_paths.py

Method: find the cheapest way, make every piece it used more expensive, and look again. A way is kept when at
least 55% of it lies away from every route kept so far and it is not much longer than the original. The results
are added to geo/routes/<site>.json next to the original route, with "alternative_to" and the method written down.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from embr_twin.geo.paths import ROUTES, WEIGHT, WEIGHT_OTHER, Paths, _project, densify, find_route, length

APART_M, APART_SHARE, LONGER, DEARER, TRIES = 10.0, 0.55, 1.6, 1.5, 12  # DESIGN


def apart(xy: np.ndarray, other: np.ndarray) -> float:
    """Share of `xy` that lies more than APART_M from `other`."""
    return float(np.mean([_project(other, q)[0] > APART_M for q in densify(xy, 5.0)]))


def _side(xy: np.ndarray, base: np.ndarray) -> str:
    """Which side of the original route this one runs on: a name for ways that have none."""
    e, n = densify(xy, 5.0).mean(0) - densify(base, 5.0).mean(0)
    return ("Eastern" if e > 0 else "Western") if abs(e) >= abs(n) else ("Northern" if n > 0 else "Southern")


def alternatives(p: Paths, name: str) -> list[dict[str, Any]]:
    base = p.route(name)
    kept, out, dearer = [base], [], {}
    for _ in range(TRIES):
        # find_route weighs a metre by its class; a used piece costs more by the factor it has collected.
        pieces = [{**q, "class": f"{q['class']}*{i}"} for i, q in enumerate(p.pieces)]
        weights = {f"{q['class']}*{i}": WEIGHT.get(q["class"], WEIGHT_OTHER) * dearer.get(i, 1.0) for i, q in enumerate(p.pieces)}
        xy, used = find_route(pieces, tuple(base[0]), tuple(base[-1]), weights)
        for i in used:
            dearer[i] = dearer.get(i, 1.0) * DEARER
        share = min(apart(xy, k) for k in kept)
        if share < APART_SHARE or length(xy) > LONGER * length(base):
            continue
        kept.append(xy)
        along: dict[str, float] = {}
        for i in used:
            q = p.pieces[i]
            along[q["name"] or f"unnamed {q['class']}"] = along.get(q["name"] or f"unnamed {q['class']}", 0.0) + length(q["xy"])
        out.append({"length_m": round(length(xy), 1), "apart_from_the_others": round(share, 2),
                    "along": [k for k, _ in sorted(along.items(), key=lambda kv: -kv[1])], "xy": np.round(xy, 2).tolist()})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", default="quail_ridge")
    ap.add_argument("--route", default="pine_trail")
    a = ap.parse_args(argv)
    f = ROUTES / f"{a.site}.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["routes"] = {k: v for k, v in d["routes"].items() if v.get("alternative_to") != a.route}
    base = d["routes"][a.route]
    for i, r in enumerate(alternatives(Paths(d), a.route), 1):
        named = [k for k in r["along"] if not k.startswith("unnamed") and k not in base["along"]]
        title = f"By {named[0]}" if named else f"{_side(np.array(r['xy']), np.array(base['xy']))} paths"
        d["routes"][f"{a.route}_alternative_{i}"] = {
            "title": title, "alternative_to": a.route, "status": "COMPUTED",
            "basis": f"mapped paths; at least {APART_SHARE:.0%} of it more than {APART_M:g} m from the other routes, at most {LONGER:g} times as long. "
                     "Nobody has checked on site that it can be walked or driven.", **r}
        print(f"{title}: {r['length_m']} m, {r['apart_from_the_others']:.0%} apart, along {', '.join(r['along'][:4])}")
    write(f, d)
    return 0


def write(out: Path, d: dict[str, Any]) -> None:
    """One line per path piece, so changes to the file stay readable."""
    head = json.dumps({k: v for k, v in d.items() if k != "paths"}, indent=1, ensure_ascii=False)
    rows = ",\n".join("  " + json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in d["paths"])
    out.write_text(head[:-2] + ',\n "paths": [\n' + rows + "\n ]\n}\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
