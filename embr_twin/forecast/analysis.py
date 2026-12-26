"""From episode rows to odds with honest error bars. Pure statistics: no simulator, no files.

Two different uncertainties are kept apart:
  * `average_p05_p50_p95`: the chance averaged over every rover and site we consider possible. More
    episodes make this range narrower.
  * `one_rover_p05_p50_p95`: the chance for the one real EMBR on the one real trail. Its true mass, friction
    and so on are unknown, so this range stays wide until somebody measures them, however long we simulate.
Both come from a beta-binomial model: every outer draw has its own success chance, spread around a mean.
All numbers are conditional on the simulator, the study's ranges and the controller version.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Callable

import numpy as np

VOID = ("sim_error", "bad_start")  # not an attempt by the rover: reported, not counted
_M = np.linspace(0.0025, 0.9975, 200)  # mean chance
_R = np.concatenate([[1e-6], np.linspace(0.02, 0.9, 45)])  # correlation of episodes within one draw


def counted(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["outcome"] not in VOID]


def _per_draw(rows: list[dict], hit: Callable[[dict], bool]) -> tuple[np.ndarray, np.ndarray]:
    n, k = Counter(), Counter()
    for r in rows:
        n[r["draw"]] += 1
        k[r["draw"]] += bool(hit(r))
    keys = sorted(n)
    return np.array([k[d] for d in keys]), np.array([n[d] for d in keys])


def two_level(k: np.ndarray, n: np.ndarray, seed: int = 0, samples: int = 20000) -> dict[str, list[float]]:
    """Posterior of the mean chance, and of the chance of one new draw. Flat priors on mean and correlation."""
    from scipy.special import betaln

    m, r = np.meshgrid(_M, _R, indexing="ij")
    c = (1 - r) / r
    a, b = m * c, (1 - m) * c
    ll = np.zeros_like(m)
    for (ki, ni), times in Counter(zip(k.tolist(), n.tolist())).items():
        ll += times * (betaln(a + ki, b + ni - ki) - betaln(a, b))
    w = np.exp(ll - ll.max())
    w = (w * np.gradient(_R)[None, :]).ravel()
    rng = np.random.default_rng(seed)
    pick = rng.choice(w.size, samples, p=w / w.sum())
    one = rng.beta(a.ravel()[pick], b.ravel()[pick])
    q = [0.05, 0.5, 0.95]
    return {"average_p05_p50_p95": np.quantile(m.ravel()[pick], q).tolist(), "one_rover_p05_p50_p95": np.quantile(one, q).tolist()}


def _bootstrap(rows: list[dict], stat: Callable[[list[dict]], float], level: float = 0.90, n: int = 2000, seed: int = 0) -> list[float]:
    """Interval for any statistic, resampling whole draws because episodes of one draw are related."""
    by = defaultdict(list)
    for r in rows:
        by[r["draw"]].append(r)
    keys, rng = sorted(by), np.random.default_rng(seed)
    v = [stat([r for i in rng.integers(0, len(keys), len(keys)) for r in by[keys[i]]]) for _ in range(n)]
    return [float(q) for q in np.nanquantile(v, [(1 - level) / 2, 1 - (1 - level) / 2])]


def odds(rows: list[dict]) -> dict[str, Any]:
    """Everything about one scenario."""
    use = counted(rows)
    out: dict[str, Any] = {"episodes": len(rows), "counted": len(use), "draws": len({r["draw"] for r in use}),
                           "void": {v: sum(r["outcome"] == v for r in rows) for v in VOID}}
    if not use:
        return {**out, "success": None}
    out["success_count"] = sum(r["outcome"] == "success" for r in use)
    out["success"] = two_level(*_per_draw(use, lambda r: r["outcome"] == "success"))
    out["ends"] = {o: c / len(use) for o, c in Counter(r["outcome"] for r in use).most_common()}
    out["events"] = {}
    for name in ("collision", "got_stuck"):
        k, n = _per_draw(use, lambda r: r.get(name, False))
        out["events"][name] = {"count": int(k.sum()), **two_level(k, n)}
    good = [r["time_s"] for r in use if r["outcome"] == "success"]
    out["time_s_when_successful_p10_p50_p90"] = np.quantile(good, [0.1, 0.5, 0.9]).tolist() if good else None
    if all("leg_m" in r.get("place", {}) for r in use):
        def per_km(rs):
            return sum(r["outcome"] != "success" for r in rs) / max(sum(r["place"]["leg_m"] for r in rs) / 1000, 1e-9)
        out["failures_per_km"] = {"value": per_km(use), "ci90": _bootstrap(use, per_km, n=500)}
    return out


def by_month(rows: list[dict], weather: dict[str, Any], dry: str, wet: str, snow: str | None = None) -> list[dict[str, Any]]:
    """Chance per month: the dry and the wet scenario weighted by how often each happens. With a `snow`
    scenario the days with snow on the ground take that one; months without a snow reading count as free of snow.
    Without one, that share is only passed on for the reader to see."""
    use = [r for r in counted(rows) if r["scenario"] in (dry, wet, snow)]
    needed, out = [dry, wet] + ([snow] if snow else []), []
    for month, w in weather["months"].items():
        def chance(rs, share=w["wet_share"], white=(w["snow_on_ground_share"] or 0.0) if snow else 0.0):
            parts = [[r["outcome"] == "success" for r in rs if r["scenario"] == sc] for sc in needed]
            weights = [(1 - white) * (1 - share), (1 - white) * share, white]
            return float(sum(q * np.mean(p) for q, p in zip(weights, parts))) if all(parts) else float("nan")
        if w["wet_share"] is not None and {r["scenario"] for r in use} >= set(needed):
            out.append({"month": int(month), "wet_share": w["wet_share"], "snow_on_ground_share": w["snow_on_ground_share"],
                        "snow_simulated": snow is not None, "success": chance(use), "ci90": _bootstrap(use, chance, n=300)})
    return out


def compare(rows: list[dict], a: str, b: str) -> dict[str, Any] | None:
    """Scenario a minus scenario b on the same rovers and seeds, in success chance."""
    ra = {(r["draw"], r["episode"]): r for r in counted(rows) if r["scenario"] == a}
    rb = {(r["draw"], r["episode"]): r for r in counted(rows) if r["scenario"] == b}
    pairs = [{"draw": k[0], "d": (ra[k]["outcome"] == "success") - (rb[k]["outcome"] == "success")} for k in sorted(ra.keys() & rb.keys())]
    if not pairs:
        return None

    def mean(ps):
        return float(np.mean([p["d"] for p in ps]))
    return {"pairs": len(pairs), "difference": mean(pairs), "ci90": _bootstrap(pairs, mean)}


def drivers(rows: list[dict], n_shuffle: int = 2000, seed: int = 0) -> list[dict[str, Any]]:
    """What moves the odds: success in the top third of each factor minus the bottom third.

    Thirds are taken inside each scenario and then pooled, so a factor cannot win by standing in for a
    scenario. Chance is measured by handing each draw's factor values to another random draw, many times:
    whole draws move together, because their episodes are related. The range is as wide as the largest
    effect chance produces among all factors at once, so on data without effects about one study in ten
    calls anything clear. This is association inside the study's ranges: a wider range shows a larger effect.
    """
    use = counted(rows)
    groups = {"unknown": sorted({k for r in use for k in r.get("unknowns", {})}),
              "place": sorted({k for r in use for k in r.get("place", {}) if k not in ("centre_E", "centre_N", "goal_x", "goal_y")})}
    draw_at = {d: i for i, d in enumerate(sorted({r["draw"] for r in use}))}
    cell_at = {c: i for i, c in enumerate(sorted({(r["scenario"], r["episode"]) for r in use}))}
    who = np.array([draw_at[r["draw"]] for r in use], dtype=int)
    cell = np.array([cell_at[r["scenario"], r["episode"]] for r in use], dtype=int)
    scenario = np.array([r["scenario"] for r in use])
    shape = (len(draw_at), len(cell_at))
    ran, won = np.zeros(shape), np.zeros(shape)
    ran[who, cell] = 1.0
    won[who, cell] = [r["outcome"] == "success" for r in use]
    rng = np.random.default_rng(seed)
    # Row 0 is the data as it is.
    shuffles = np.array([np.arange(shape[0])] + [rng.permutation(shape[0]) for _ in range(n_shuffle)])

    def rate(member: np.ndarray) -> np.ndarray:
        """Success among the members, for every shuffle. member[draw, cell] is 1 inside the third."""
        me = np.arange(shape[0])
        return (member @ won.T)[shuffles, me].sum(1) / np.maximum((member @ ran.T)[shuffles, me].sum(1), 1)

    found, null = [], []
    for group, names in groups.items():
        for name in names:
            seen = np.array([r[{"unknown": "unknowns"}.get(group, group)].get(name, np.nan) for r in use], dtype=float)
            low, high = np.zeros(shape), np.zeros(shape)
            for sc in np.unique(scenario):
                m = (scenario == sc) & np.isfinite(seen)
                if m.sum() < 9 or np.ptp(seen[m]) == 0:
                    continue
                a, b = np.quantile(seen[m], [1 / 3, 2 / 3])
                top = m & (seen >= b)
                bottom = m & (seen <= a) & ~top
                high[who[top], cell[top]] = 1.0
                low[who[bottom], cell[bottom]] = 1.0
            if min(low.sum(), high.sum()) < 10:
                continue
            lo, hi = rate(low), rate(high)
            found.append({"factor": name, "kind": group, "low_third": float(lo[0]), "high_third": float(hi[0]), "difference": float(hi[0] - lo[0])})
            null.append((hi - lo)[1:])
    if not found:
        return []
    sd = np.maximum(np.std(null, axis=1), 1e-9)
    largest = np.quantile(np.max(np.abs(null) / sd[:, None], axis=0), 0.90)
    for r, s in zip(found, sd):
        r["ci90_all_factors"] = [r["difference"] - largest * float(s), r["difference"] + largest * float(s)]
        r["clear"] = bool(abs(r["difference"]) > largest * s)
    return sorted(found, key=lambda r: -abs(r["difference"]))


def summarise(rows: list[dict], reference: str = "nominal") -> dict[str, Any]:
    names = list(dict.fromkeys(r["scenario"] for r in sorted(rows, key=lambda r: r["scenario"] != reference)))
    return {"scenarios": {s: odds([r for r in rows if r["scenario"] == s]) for s in names},
            "against_" + reference: {s: compare(rows, s, reference) for s in names if s != reference and reference in names},
            "drivers": drivers(rows) if rows else []}
