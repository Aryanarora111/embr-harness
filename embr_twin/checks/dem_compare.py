"""How wrong is the 30 m Copernicus surface, measured against the 1 m lidar bare earth?

    python -m embr_twin.checks.dem_compare --out runs/evidence/dem_compare.json

For random 80 m patches inside the AOI it reports the height difference after removing the value at
the patch centre (that is what the simulator's belief error means), the distance at which the
difference decorrelates, and the slope the coarse grid hides. This is the measurement that the
`terrain_error` entry of quail_ridge_v0 asks for in `estimate_by`.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from embr_twin.geo.dem import DEM


def measure(n: int = 300, seed: int = 0, half: float = 40.0) -> dict:
    cop, lid = DEM.load(name="cop30"), DEM.load(name="hrdem1m")
    w, s, e, no = cop.bounds_EN()
    rng = np.random.default_rng(seed)
    rms, corr, sc, sl, micro = [], [], [], [], []
    for _ in range(n):
        E, N = rng.uniform(w + 50, e - 50), rng.uniform(s + 50, no - 50)
        a, b = cop.patch(E, N, half, 1.0), lid.patch(E, N, half, 1.0)
        d = a.heights_local - b.heights_local
        rms.append(float(np.sqrt(np.mean(d ** 2))))
        z = d - d.mean()
        if z.std() > 0.05:
            ac = [float(np.mean(z[:, :-k] * z[:, k:]) / z.var()) for k in range(1, 40)]
            below = [k for k, v in enumerate(ac, 1) if v < 1 / np.e]
            corr.append(below[0] if below else 40)
        sc.append(a.max_slope_deg())
        sl.append(b.max_slope_deg())
        h = b.heights_local
        k = 3  # +-3 m window mean by cumulative sums
        c = np.pad(h, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        m = 2 * k + 1
        mean = (c[m:, m:] - c[:-m, m:] - c[m:, :-m] + c[:-m, :-m]) / m ** 2
        micro.append(float(np.std(h[k:-k, k:-k] - mean)))
    q = lambda v: [float(x) for x in np.quantile(v, [0.1, 0.5, 0.9])]  # noqa: E731
    return {"patches": n, "seed": seed, "patch_half_m": half,
            "belief_error_rms_m_p10_p50_p90": q(rms), "decorrelation_m_p10_p50_p90": q(corr),
            "max_slope_deg_cop30_p10_p50_p90": q(sc), "max_slope_deg_hrdem1m_p10_p50_p90": q(sl),
            "hrdem_roughness_6m_window_std_m_p10_p50_p90": q(micro),
            "note": "GLO-30 is a surface model, so buildings and canopy are part of the difference"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--patches", type=int, default=300)
    ap.add_argument("--out", type=Path, default=Path("runs/evidence/dem_compare.json"))
    a = ap.parse_args(argv)
    r = measure(a.patches)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(r, indent=2) + "\n")
    print(json.dumps(r, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
