"""The sleeper stations of a track (ADR 0024 §6, T-224 A contract 2): one rule for the IFC export and the
client.

The stations are `station_start + k * spacing_m`, up to `station_end`, each computed as a product so that no
rounding accumulates along a long track. A station inside a closed `excluded` range (a junction's extent) has
no sleeper: the junction's own bearers take its place. A chunk `[a, b)` of the track shows the stations with
`a <= s < b`, and the last chunk also `s = b`, so every station belongs to exactly one chunk.

`shared/golden/sleepers.json` pins the stations of four cases and the sleeper's size and offsets. The client's
`SleeperField` follows the same rule, and its test reads the same golden.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Final

import numpy as np

from coypu_design.message_keys import MESSAGES
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import keyed

DEFAULT_SPACING_M: Final = 0.6
"""The sleeper pitch (m)."""
SLEEPER_LENGTH_M: Final = 2.6
"""A sleeper's length across the track (m)."""
SLEEPER_HEIGHT_M: Final = 0.16
"""A sleeper's height (m)."""
SLEEPER_WIDTH_M: Final = 0.26
"""A sleeper's width along the track (m)."""
RAIL_FOOT_DEPTH_M: Final = 0.172
"""The depth of the rail foot below the track plane (m), `io/mesh/profiles.py: DEFAULT_RAIL_HEIGHT_M`."""
SLEEPER_TOP_ABOVE_BALLAST_M: Final = 0.015
"""How far the sleeper top sits above the ballast top (m), so the two are not coplanar (T-161 G1)."""
SLEEPER_DROP_M: Final = SLEEPER_HEIGHT_M / 2.0 + RAIL_FOOT_DEPTH_M - SLEEPER_TOP_ABOVE_BALLAST_M
"""How far below the track plane a sleeper's centre sits, along the frame's own up axis."""
_EPS: Final = 1e-9


def sleeper_grid(
    station_start: float,
    station_end: float,
    spacing_m: float = DEFAULT_SPACING_M,
    excluded: Iterable[tuple[float, float]] = (),
) -> np.ndarray:
    """The sleeper stations of a track from `station_start` to `station_end`, minus the closed `excluded`
    ranges. Raises `ValueError` for a spacing that is not positive.
    """
    if not spacing_m > 0.0:
        raise keyed(MESSAGES, "track.spacing_not_positive", spacing_m=spacing_m)
    if not station_end >= station_start:
        return np.zeros(0, dtype=np.float64)
    count = int(math.floor((station_end - station_start) / spacing_m + _EPS)) + 1
    stations = station_start + np.arange(count, dtype=np.float64) * spacing_m
    stations = stations[stations <= station_end + _EPS]
    for lo, hi in excluded:
        low, high = (float(lo), float(hi)) if lo <= hi else (float(hi), float(lo))
        stations = stations[~((stations >= low) & (stations <= high))]
    return stations


def sleeper_stations(
    alignment: Alignment,
    spacing_m: float = DEFAULT_SPACING_M,
    excluded: Iterable[tuple[float, float]] = (),
) -> np.ndarray:
    """The sleeper stations of `alignment` (its `station_start` to `station_end`), see `sleeper_grid`."""
    start = float(alignment.station_start)
    end = float(alignment.station_end)
    return sleeper_grid(start, end, spacing_m, excluded)


def in_chunk(stations: np.ndarray, lo: float, hi: float, last: bool) -> np.ndarray:
    """The mask of the stations a chunk `[lo, hi)` shows: `lo <= s < hi`, and `s = hi` too for the last
    chunk."""
    if last:
        return (stations >= lo) & (stations <= hi)
    return (stations >= lo) & (stations < hi)
