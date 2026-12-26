"""Frames of the rover's real heat camera as the thermal reading the twin's autonomy uses.

The camera is a FLIR Lepton 3.1R on a PureThermal 3 board (pull requests 84 and 92 of the rover team): 160 x 120 pixels,
each a temperature in hundredths of a kelvin. The simulated sensor gives nine temperatures over 90 degrees instead. This
turns the first into the second, so a recorded or live frame can take the place of the simulated reading:

    t, frames = load("walk.npz")                     # or one frame as .npy, as the rover team's capture tool saves it
    view = into_view(view, frames[0], age_s=0.1)     # a MissionView with the camera's temperatures

What it does not do: a frame says in which direction heat is, not how far away. `thermal_range_m` stays what the lidar and the
sensor setup say, so a map made from real frames needs the camera's mounting pose, which nobody has measured (registry:
sensor.thermal.mount_pose). The lens is taken as distortion-free, ASSUMED; at 95 degrees it is not quite.
A colour picture or raw counts are refused: they hold no temperatures.
"""
from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np

HEIGHT, WIDTH = 120, 160
HFOV_RAD = 1.65806  # registry: sensor.thermal.hfov
MAX_AGE_S = 0.5  # DESIGN: about four frames at 8.7 Hz
PLAUSIBLE_C = (-40.0, 450.0)  # of the median pixel; a raw or 14-bit frame falls far outside


def load(path: str | Path) -> tuple[np.ndarray, np.ndarray]:
    """Times in seconds and raw frames. An .npz holds `frames` (n, rows, 160) and `t`; an .npy holds one frame."""
    data = np.load(path, allow_pickle=False)
    if isinstance(data, np.ndarray):
        return np.zeros(1), data[None]
    t, frames = np.asarray(data["t"], float), data["frames"]
    if len(t) != len(frames) or (np.diff(t) <= 0).any():
        raise ValueError(f"{path}: every frame needs its own, increasing time")
    return t, frames


def celsius(raw: np.ndarray) -> np.ndarray:
    """Degrees Celsius per pixel; NaN where the camera gave no value. ValueError if the frame holds no temperatures."""
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.dtype != np.uint16 or raw.shape[1] != WIDTH or not HEIGHT <= raw.shape[0] <= HEIGHT + 4:
        raise ValueError(f"not a temperature frame: shape {raw.shape}, {raw.dtype}; needed {HEIGHT} x {WIDTH} of uint16")
    raw = raw[:HEIGHT]  # up to four more rows are the camera's own status, not picture
    if not raw.any():
        raise ValueError("empty frame")
    c = np.where(raw == 0, np.nan, raw / 100.0 - 273.15)
    if not PLAUSIBLE_C[0] <= float(np.nanmedian(c)) <= PLAUSIBLE_C[1]:
        raise ValueError(f"raw counts, not temperatures: they would mean {float(np.nanmedian(c)):.0f} C; switch the camera to TLinear")
    return c


def column_angles(hfov_rad: float = HFOV_RAD) -> np.ndarray:
    """Direction of every pixel column, left of the axis positive, as the lidar and the thermal bins have it."""
    u = (np.arange(WIDTH) + 0.5) / WIDTH * 2.0 - 1.0
    return -np.arctan(u * math.tan(hfov_rad / 2.0))


def bins(frame_c: np.ndarray, angles: np.ndarray, hfov_rad: float = HFOV_RAD) -> np.ndarray:
    """Hottest pixel around each direction, half way to its neighbours. NaN for a direction the camera does not see."""
    angles, col = np.asarray(angles, float), column_angles(hfov_rad)
    half = 0.5 * float(np.min(np.diff(np.sort(angles)))) if len(angles) > 1 else hfov_rad / 2.0
    out = np.full(len(angles), np.nan)
    for i, a in enumerate(angles):
        part = frame_c[:, np.abs(col - a) <= half]
        if abs(a) <= hfov_rad / 2.0 and np.isfinite(part).any():
            out[i] = np.nanmax(part)
    return out


def into_view(view, raw: np.ndarray, age_s: float, hfov_rad: float = HFOV_RAD):
    """The same MissionView with the camera's temperatures. An old or unusable frame gives NaN, which the mission takes as
    "did not look", never as cold ground."""
    try:
        c = bins(celsius(raw), view.thermal_angles, hfov_rad) if 0.0 <= age_s <= MAX_AGE_S else None
    except ValueError:
        c = None
    return dataclasses.replace(view, thermal_c=np.full(len(view.thermal_angles), np.nan) if c is None else c)
