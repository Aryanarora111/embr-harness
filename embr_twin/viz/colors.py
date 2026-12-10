"""Terrain colouring shared by the MuJoCo texture, the Viser mesh and the static figures."""
from __future__ import annotations

import math

import numpy as np

# (fraction, rgb) stops: valley green -> dry grass -> rock
_STOPS = [(0.0, (0.25, 0.42, 0.22)), (0.45, (0.55, 0.58, 0.33)), (0.75, (0.66, 0.58, 0.42)), (1.0, (0.80, 0.78, 0.74))]


def elevation_colors(h: np.ndarray, lo: float | None = None, hi: float | None = None) -> np.ndarray:
    lo = float(h.min()) if lo is None else lo
    hi = float(h.max()) if hi is None else hi
    t = np.clip((h - lo) / max(hi - lo, 1e-6), 0, 1)
    xs = [s[0] for s in _STOPS]
    return np.stack([np.interp(t, xs, [s[1][c] for s in _STOPS]) for c in range(3)], axis=-1)


def hillshade(h: np.ndarray, spacing: float, az_deg: float = 315, alt_deg: float = 40) -> np.ndarray:
    gy, gx = np.gradient(h, spacing)
    gy = -gy  # rows run south
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, -gy)
    az, alt = math.radians(az_deg), math.radians(alt_deg)
    return np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)


def terrain_rgb(h: np.ndarray, spacing: float, px: int, grid_m: float = 10.0) -> np.ndarray:
    """uint8 (px, px, 3) image, row 0 north, resampled from heights h (row 0 north)."""
    n = h.shape[0]
    idx = np.linspace(0, n - 1, px)
    i0 = np.clip(idx.astype(int), 0, n - 2)
    f = idx - i0
    rows = h[i0] * (1 - f)[:, None] + h[i0 + 1] * f[:, None]
    hh = rows[:, i0] * (1 - f)[None, :] + rows[:, i0 + 1] * f[None, :]
    step = spacing * (n - 1) / (px - 1)
    rgb = elevation_colors(hh) * (0.55 + 0.45 * hillshade(hh, step))[..., None]
    half = spacing * (n - 1) / 2
    coords = np.linspace(-half, half, px)
    on_line = (np.abs((coords + half) % grid_m) < step) | (np.abs((coords + half) % grid_m - grid_m) < step)
    rgb[on_line, :, :] *= 0.8
    rgb[:, on_line, :] *= 0.8
    return (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
