"""Reference implementation: metric DEM grid -> MuJoCo heightfield in a shared local ENU frame.

Verified on 2026-12-04 against MuJoCo 3.17.0 (Linux, Python 3.12) by
reference/tests/test_reference.py, which raycasts the compiled heightfield at
asymmetric landmarks. Seed code: the builder may move it into
embr_twin/geo/ but must keep the tests.

Conventions (see knowledge/05_TERRAIN_NORMALIZATION.md):
  * Local frame: x = E - E0 (east, m), y = N - N0 (north, m), z = H - H0 (up, m).
    E/N are projected metres (e.g. NAD83(CSRS) / UTM 11N); H orthometric (CGVD2013).
  * Input grid follows raster convention: row 0 = NORTH edge, column 0 = WEST edge,
    values are heights at pixel CENTRES (GDAL "pixel is area" -> centre = corner + half pixel).
  * Grid VERTICES are the pixel centres. Extent between first and last centre:
    width = (ncol - 1) * dx, length = (nrow - 1) * dy.
  * MuJoCo hfield: size = (rx, ry, elevation_z, base_z); data normalised to [0, 1];
    MuJoCo's runtime array (model.hfield_data) is stored bottom-to-top, i.e. row 0 = SOUTH (-y).
    The XML 'elevation' attribute is top-to-bottom; we never use it, we write model.hfield_data.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LocalFrame:
    E0: float  # projected easting of local origin (m)
    N0: float  # projected northing (m)
    H0: float  # orthometric height (m)
    crs: str = "EPSG:2955"  # NAD83(CSRS) / UTM zone 11N; confirm against source metadata
    vertical_datum: str = "CGVD2013"

    def to_local(self, E, N, H):
        return np.asarray(E) - self.E0, np.asarray(N) - self.N0, np.asarray(H) - self.H0

    def to_projected(self, x, y, z):
        return np.asarray(x) + self.E0, np.asarray(y) + self.N0, np.asarray(z) + self.H0


@dataclass(frozen=True)
class GridSpec:
    west_center_E: float   # easting of column-0 pixel centre
    north_center_N: float  # northing of row-0 pixel centre
    dx: float
    dy: float
    nrow: int
    ncol: int

    @property
    def width(self) -> float:
        return (self.ncol - 1) * self.dx

    @property
    def length(self) -> float:
        return (self.nrow - 1) * self.dy

    def center_EN(self) -> tuple[float, float]:
        return self.west_center_E + self.width / 2, self.north_center_N - self.length / 2


@dataclass
class HField:
    rx: float
    ry: float
    elevation_z: float
    base_z: float
    data_mj: np.ndarray  # float32, shape (nrow, ncol), row 0 = south, normalised [0, 1]
    geom_pos: tuple[float, float, float]  # local-frame position of the hfield geom
    hmin_local: float

    def asset_xml(self, name: str = "terrain") -> str:
        nrow, ncol = self.data_mj.shape
        return (f'<hfield name="{name}" nrow="{nrow}" ncol="{ncol}" '
                f'size="{self.rx:.6f} {self.ry:.6f} {self.elevation_z:.6f} {self.base_z:.6f}"/>')

    def geom_xml(self, name: str = "terrain", friction: str = "1 0.005 0.0001") -> str:
        x, y, z = self.geom_pos
        return (f'<geom name="{name}" type="hfield" hfield="{name}" pos="{x:.6f} {y:.6f} {z:.6f}" '
                f'friction="{friction}" contype="1" conaffinity="1"/>')

    def load_into(self, model, name: str = "terrain") -> None:
        """Copy normalised data into a compiled MjModel (MuJoCo leaves runtime data to the user)."""
        import mujoco

        hid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_HFIELD, name)
        if hid < 0:
            raise KeyError(name)
        nrow, ncol = int(model.hfield_nrow[hid]), int(model.hfield_ncol[hid])
        if (nrow, ncol) != self.data_mj.shape:
            raise ValueError("shape mismatch")
        adr = int(model.hfield_adr[hid])
        model.hfield_data[adr: adr + nrow * ncol] = self.data_mj.ravel()


def build_hfield(heights_north_up: np.ndarray, grid: GridSpec, frame: LocalFrame, base_z: float = 1.0,
                 min_relief: float = 1e-3) -> HField:
    """heights_north_up: metres (orthometric), shape (nrow, ncol), row 0 north. NaN not allowed here:
    fill or mask NoData upstream and record the mask in the terrain manifest."""
    h = np.asarray(heights_north_up, dtype=np.float64)
    if h.shape != (grid.nrow, grid.ncol):
        raise ValueError(f"heights shape {h.shape} != grid {(grid.nrow, grid.ncol)}")
    if not np.all(np.isfinite(h)):
        raise ValueError("non-finite heights; resolve NoData before building physics terrain")
    if grid.nrow < 2 or grid.ncol < 2:
        raise ValueError("need at least 2x2 vertices")
    hmin, hmax = float(h.min()), float(h.max())
    relief = max(hmax - hmin, min_relief)
    norm = (h - hmin) / relief
    data_mj = np.flipud(norm).astype(np.float32)  # MuJoCo row 0 = south
    cE, cN = grid.center_EN()
    cx, cy, _ = frame.to_local(cE, cN, 0.0)
    return HField(rx=grid.width / 2, ry=grid.length / 2, elevation_z=relief, base_z=base_z, data_mj=data_mj,
                  geom_pos=(float(cx), float(cy), hmin - frame.H0), hmin_local=hmin - frame.H0)


def sample_bilinear(heights_north_up: np.ndarray, grid: GridSpec, E: float, N: float) -> float:
    """Bilinear height at projected (E, N). Exact at vertices; MuJoCo triangulates each cell
    into two triangles, so between vertices the two can differ by O(curvature * dx^2)."""
    c = (E - grid.west_center_E) / grid.dx
    r = (grid.north_center_N - N) / grid.dy
    if not (0 <= c <= grid.ncol - 1 and 0 <= r <= grid.nrow - 1):
        raise ValueError("outside grid")
    c0, r0 = min(int(np.floor(c)), grid.ncol - 2), min(int(np.floor(r)), grid.nrow - 2)
    fc, fr = c - c0, r - r0
    h = heights_north_up
    top = h[r0, c0] * (1 - fc) + h[r0, c0 + 1] * fc
    bot = h[r0 + 1, c0] * (1 - fc) + h[r0 + 1, c0 + 1] * fc
    return float(top * (1 - fr) + bot * fr)


def slope_aspect(heights_north_up: np.ndarray, dx: float, dy: float) -> tuple[np.ndarray, np.ndarray]:
    """Slope (rad) and downslope aspect (rad, clockwise from north) by central differences.
    dz/dE positive eastward; rows increase southward, so dz/dN = -d(row)/dy."""
    h = np.asarray(heights_north_up, dtype=np.float64)
    dzdy_rows, dzdx = np.gradient(h, dy, dx)
    dzdn = -dzdy_rows
    slope = np.arctan(np.hypot(dzdx, dzdn))
    aspect = np.mod(np.arctan2(-dzdx, -dzdn), 2 * np.pi)
    return slope, aspect


def enu_to_three(x, y, z):
    """MuJoCo/ENU (z up) -> three.js (y up, -z forward=north). Proper rotation, det=+1."""
    return x, z, -y


def quat_wxyz_enu_to_three_xyzw(w, x, y, z):
    """Same rotation applied to orientation: q_three = R q R^-1 with R = rot_x(-90 deg).
    Vector part maps like positions; returns three.js (x, y, z, w) order."""
    return x, z, -y, w
