"""The sleeper stations of a track (ADR 0024 §6, T-224 A contract 2): one rule for the IFC export and the
client.

The stations are `station_start + k * spacing_m`, up to `station_end`, each computed as a product so that no
rounding accumulates along a long track. A station inside a closed `excluded` range (a junction's extent) has
no sleeper: the junction's own bearers take its place. A chunk `[a, b)` of the track shows the stations with
`a <= s < b`, and the last chunk also `s = b`, so every station belongs to exactly one chunk.

A track whose sections space their sleepers differently (T-279) is laid out run by run (`lay_out`): each run
counts from its own `grid_start`, and the rule above holds inside it.

`shared/golden/sleepers.json` pins the stations of its cases and the sleeper's size and offsets. The client's
`SleeperField` follows the same rule, and its test reads the same golden.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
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


@dataclass(frozen=True)
class SleeperRun:
    """A stretch `[station_from, station_to)` of a track with one sleeper spacing (T-279); a spacing of 0 has
    no sleepers. The track's last run also holds its end."""

    station_from: float
    station_to: float
    spacing_m: float
    grid_start: float = 0.0


def lay_out(runs: Sequence[SleeperRun]) -> tuple[SleeperRun, ...]:
    """The runs of a track, in station order and without a gap, each with the station its grid is counted
    from, so that no boundary has two sleepers side by side or a gap:

    - a run with its neighbour's spacing goes on with its neighbour's grid;
    - a run of another spacing starts on the next station of its neighbour's grid, the first one at or past
      the boundary, so the sleepers either side of the boundary lie one of the neighbour's spacings apart;
    - the first run, and a run after one with no sleepers, starts at its own first station.
    """
    placed: list[SleeperRun] = []
    for run in runs:
        start = run.station_from
        before = placed[-1] if placed else None
        if before is not None and before.spacing_m > 0.0 and run.spacing_m > 0.0:
            if before.spacing_m == run.spacing_m:
                start = before.grid_start
            else:
                start = before.grid_start + _first_at(before, run.station_from) * before.spacing_m
        placed.append(replace(run, grid_start=start))
    return tuple(placed)


def _first_at(run: SleeperRun, station: float) -> int:
    """The index of the first station of the run's grid at or past `station`."""
    k = max(int(math.floor((station - run.grid_start) / run.spacing_m)) - 1, 0)
    while run.grid_start + k * run.spacing_m < station:
        k += 1
    return k


def run_stations(
    run: SleeperRun, last: bool = False, excluded: Iterable[tuple[float, float]] = ()
) -> np.ndarray:
    """The sleeper stations of a laid-out run: those of its grid in `[station_from, station_to)`, and at
    `station_to` as well for the track's `last` run, minus the closed `excluded` ranges."""
    if not run.spacing_m > 0.0:
        return np.zeros(0, dtype=np.float64)
    grid = sleeper_grid(run.grid_start, run.station_to, run.spacing_m, excluded)
    return grid[(grid >= run.station_from) & ((grid < run.station_to) | last)]
