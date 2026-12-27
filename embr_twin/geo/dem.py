"""Load a terrain grid made by geo/import_terrain.py and cut local terrain patches for the simulator.

Local frame (knowledge/05_TERRAIN_NORMALIZATION.md): x east, y north, z up, metres, with the
origin at the patch centre and z = 0 at the DEM height there.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from embr_harness.reference.terrain_hfield import GridSpec, sample_bilinear, slope_aspect

from embr_twin.defaults import TERRAINS

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
# The two terrains every checkout has. available() adds whatever else was imported.
DATASETS = {short: DATA_DIR / f"{stem}.npz" for short, stem in TERRAINS.items()}
DATA = DATASETS["cop30"]


def dataset_path(name: str | Path) -> Path:
    """A short name, the stem of any grid in embr_twin/data, or a path to an .npz anywhere."""
    if str(name) in DATASETS:
        return DATASETS[str(name)]
    p = Path(name)
    p = p if p.suffix == ".npz" else DATA_DIR / f"{name}.npz"
    if not p.exists():
        raise FileNotFoundError(f"no terrain {str(name)!r}; import it with python -m embr_twin.geo.import_terrain")
    return p


def available() -> list[str]:
    """Names of every imported grid: the short ones first, then the stem of any other grid in embr_twin/data."""
    known = {q.resolve() for q in DATASETS.values()}
    grids = [m.with_name(m.name.replace(".manifest.json", ".npz")) for m in DATA_DIR.glob("*.manifest.json")
             if "stats_m" in json.loads(m.read_text())]
    return [*DATASETS, *sorted(q.stem for q in grids if q.exists() and q.resolve() not in known)]


def zone_bounds(zone: str) -> tuple[float, float, float, float]:
    """West, south, east, north of a named zone in any site file (geo/sites/*.json)."""
    for p in sorted((Path(__file__).resolve().parent / "sites").glob("*.json")):
        z = json.loads(p.read_text()).get("zones", {}).get(zone)
        if z:
            return tuple(float(v) for v in z["bounds_EN"])
    raise KeyError(f"no site defines a zone {zone!r}")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def encode_cm(h: np.ndarray) -> np.ndarray:
    """Heights as centimetres, differenced along both axes: small integers that compress well."""
    q = np.round(np.asarray(h, dtype=np.float64) * 100).astype(np.int32)
    return np.diff(np.diff(q, axis=1, prepend=0), axis=0, prepend=0).astype(np.int32)


def decode_cm(dd: np.ndarray) -> np.ndarray:
    return np.cumsum(np.cumsum(dd, axis=0, dtype=np.int64), axis=1) / 100.0


@dataclass
class DEM:
    heights: np.ndarray  # (nrow, ncol), row 0 north, metres
    grid: GridSpec
    manifest: dict

    @classmethod
    def load(cls, path: Path | None = None, verify_hash: bool = True, name: str = "cop30") -> "DEM":
        """`name` may end in "@<zone>" to keep only a named zone of the site, e.g. "hrdem1m@<zone>"."""
        name, _, zone = str(name).partition("@")
        path = path or dataset_path(name)
        manifest = json.loads(path.with_suffix(".manifest.json").read_text())
        if verify_hash:
            digest = file_sha256(path)
            if digest != manifest["npz_sha256"]:
                raise ValueError(f"{path.name} hash {digest} != manifest {manifest['npz_sha256']}")
        z = np.load(path)
        h = decode_cm(z["heights_cm_dd"]) if "heights_cm_dd" in z else np.asarray(z["heights"], dtype=np.float64)
        grid = GridSpec(
            west_center_E=float(z["west_center_E"]),
            north_center_N=float(z["north_center_N"]),
            dx=float(z["dx"]),
            dy=float(z["dy"]),
            nrow=h.shape[0],
            ncol=h.shape[1],
        )
        dem = cls(h, grid, manifest)
        return dem.crop(*zone_bounds(zone)) if zone else dem

    def crop(self, west: float, south: float, east: float, north: float) -> "DEM":
        """The grid cells inside a box. Heights are untouched."""
        g = self.grid
        c0, c1 = round((west - g.west_center_E) / g.dx), round((east - g.west_center_E) / g.dx)
        r0, r1 = round((g.north_center_N - north) / g.dy), round((g.north_center_N - south) / g.dy)
        if min(c0, r0) < 0 or c1 >= g.ncol or r1 >= g.nrow or c1 <= c0 or r1 <= r0:
            raise ValueError("the box reaches outside the terrain")
        h = self.heights[r0: r1 + 1, c0: c1 + 1]
        grid = GridSpec(west_center_E=g.west_center_E + c0 * g.dx, north_center_N=g.north_center_N - r0 * g.dy,
                        dx=g.dx, dy=g.dy, nrow=h.shape[0], ncol=h.shape[1])
        return DEM(h, grid, {**self.manifest, "cropped_to_EN": [west, south, east, north]})

    # --- queries -----------------------------------------------------------------------
    def height(self, E: float, N: float) -> float:
        return sample_bilinear(self.heights, self.grid, E, N)

    def bounds_EN(self) -> tuple[float, float, float, float]:
        g = self.grid
        return g.west_center_E, g.north_center_N - g.length, g.west_center_E + g.width, g.north_center_N

    def slope_deg(self) -> np.ndarray:
        s, _ = slope_aspect(self.heights, self.grid.dx, self.grid.dy)
        return np.degrees(s)

    def waypoint_EN(self, name: str) -> tuple[float, float]:
        w = self.manifest["waypoints"][name]
        return float(w["E"]), float(w["N"])

    # --- patches -----------------------------------------------------------------------
    def patch(
        self,
        centre_E: float,
        centre_N: float,
        half_size: float = 40.0,
        spacing: float = 0.5,
        roughness_m: float = 0.0,
        rng: np.random.Generator | None = None,
    ) -> "Patch":
        """Bilinear resample of the DEM around a centre. `roughness_m` adds SYNTHETIC
        band-limited bumps for domain randomisation; it is not measured terrain."""
        n = int(round(2 * half_size / spacing)) + 1
        offs = np.linspace(-half_size, half_size, n)
        E = centre_E + offs[None, :]
        N = centre_N - offs[:, None]  # row 0 north
        g = self.grid
        c = (E - g.west_center_E) / g.dx
        r = (g.north_center_N - N) / g.dy
        if c.min() < 0 or r.min() < 0 or c.max() > g.ncol - 1 or r.max() > g.nrow - 1:
            raise ValueError("patch extends outside the DEM")
        c0 = np.clip(np.floor(c).astype(int), 0, g.ncol - 2)
        r0 = np.clip(np.floor(r).astype(int), 0, g.nrow - 2)
        fc, fr = c - c0, r - r0
        h = self.heights
        top = h[r0, c0] * (1 - fc) + h[r0, c0 + 1] * fc
        bot = h[r0 + 1, c0] * (1 - fc) + h[r0 + 1, c0 + 1] * fc
        z = top * (1 - fr) + bot * fr
        if roughness_m > 0:
            z = z + synthetic_roughness(z.shape, spacing, roughness_m, rng or np.random.default_rng(0))
        H0 = self.height(centre_E, centre_N)
        return Patch(heights_local=z - H0, spacing=spacing, half_size=half_size,
                     centre_E=centre_E, centre_N=centre_N, H0=H0, roughness_m=roughness_m)


@dataclass
class Patch:
    heights_local: np.ndarray  # (n, n), row 0 north, z relative to H0
    spacing: float
    half_size: float
    centre_E: float
    centre_N: float
    H0: float
    roughness_m: float = 0.0

    def height_local(self, x: float, y: float) -> float:
        """Bilinear height at local (x east, y north)."""
        n = self.heights_local.shape[0]
        c = (x + self.half_size) / self.spacing
        r = (self.half_size - y) / self.spacing
        c = min(max(c, 0.0), n - 1.0)
        r = min(max(r, 0.0), n - 1.0)
        c0, r0 = min(int(c), n - 2), min(int(r), n - 2)
        fc, fr = c - c0, r - r0
        h = self.heights_local
        top = h[r0, c0] * (1 - fc) + h[r0, c0 + 1] * fc
        bot = h[r0 + 1, c0] * (1 - fc) + h[r0 + 1, c0 + 1] * fc
        return float(top * (1 - fr) + bot * fr)

    def heights_at(self, x, y) -> np.ndarray:
        """`height_local` for arrays that broadcast together, same values."""
        n = self.heights_local.shape[0]
        c = np.clip((np.asarray(x) + self.half_size) / self.spacing, 0.0, n - 1.0)
        r = np.clip((self.half_size - np.asarray(y)) / self.spacing, 0.0, n - 1.0)
        c0, r0 = np.minimum(c.astype(int), n - 2), np.minimum(r.astype(int), n - 2)
        fc, fr = c - c0, r - r0
        h = self.heights_local
        top = h[r0, c0] * (1 - fc) + h[r0, c0 + 1] * fc
        bot = h[r0 + 1, c0] * (1 - fc) + h[r0 + 1, c0 + 1] * fc
        return top * (1 - fr) + bot * fr

    def max_slope_deg(self) -> float:
        s, _ = slope_aspect(self.heights_local, self.spacing, self.spacing)
        return float(np.degrees(s.max()))


def synthetic_roughness(shape, spacing: float, amplitude: float, rng: np.random.Generator) -> np.ndarray:
    """Sum of random-phase plane waves with wavelengths 0.5-6 m, scaled to `amplitude` RMS."""
    n_r, n_c = shape
    yy, xx = np.mgrid[0:n_r, 0:n_c] * spacing
    out = np.zeros(shape)
    for _ in range(24):
        lam = rng.uniform(0.5, 6.0)
        th = rng.uniform(0, 2 * np.pi)
        k = 2 * np.pi / lam
        out += lam * np.sin(k * (np.cos(th) * xx + np.sin(th) * yy) + rng.uniform(0, 2 * np.pi))
    out *= amplitude / max(out.std(), 1e-9)
    return out
