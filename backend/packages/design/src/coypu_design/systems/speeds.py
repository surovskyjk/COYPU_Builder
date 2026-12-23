"""A design's speed profile (T-287): the speed each part of the track allows, from its curves, its cant, the
active rule pack and the design's line speed.

**One speed per element.** Each element of the horizontal alignment gets one speed: the lowest
`checks.speed.curve_speed` over its length, capped at the design's line speed and at the pack's top band. So a
curve's speed holds over its transitions too: at the arc's end a transition has the arc's radius and cant, and
nowhere a lower speed when the cant rises with the curvature.

**Where it is read.** The curvature and a linear cant ramp are both linear along an element, so their ratio,
and with it the speed, runs one way between two of the element's key stations: its ends and the cant's own
stations inside it. The lowest speed therefore lies at one of them. A Bloss ramp or transition is not linear,
so the profile also reads every `STEP_M` along an element.

Neighbours of one speed are one section. The sections cover the design from its start to its end.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.checks.speed import station_speeds
from coypu_design.rules.pack import RulePack
from coypu_kernel.geometry.alignment import Alignment

STEP_M: Final = 5.0
EDGE_M: Final = 1e-6
"""How far inside an element its ends are read, so a jump of the curvature belongs to the right element."""
SAME_KMH: Final = 1e-6


@dataclass(frozen=True)
class SpeedSection:
    """A stretch of a design with one speed; `kmh` is infinite where nothing limits it."""

    s_from: float
    s_to: float
    kmh: float


def merged(sections: list[SpeedSection]) -> tuple[SpeedSection, ...]:
    """The sections with neighbours of one speed joined."""
    out: list[SpeedSection] = []
    for item in sections:
        if out and (out[-1].kmh == item.kmh or abs(out[-1].kmh - item.kmh) <= SAME_KMH):
            out[-1] = SpeedSection(out[-1].s_from, item.s_to, min(out[-1].kmh, item.kmh))
        else:
            out.append(item)
    return tuple(out)


def _stations(alignment: Alignment, start: float, end: float) -> np.ndarray:
    a, b = start + min(EDGE_M, 0.25 * (end - start)), end - min(EDGE_M, 0.25 * (end - start))
    keys = np.asarray(alignment.cant.key_stations(), dtype=np.float64)
    return np.unique(np.concatenate([[a, b], keys[(keys > a) & (keys < b)], np.arange(a, b, STEP_M)]))


def speed_profile(
    pack: RulePack, mode: str, alignment: Alignment, line_speed_kmh: float | None = None
) -> tuple[SpeedSection, ...]:
    """The speed profile of `alignment` under `pack`, in km/h. A curve whose speed the pack cannot give (it
    has no cant deficiency for it) is limited by the line speed and the pack's top band only."""
    top = min(
        math.inf if line_speed_kmh is None else line_speed_kmh,
        math.inf if pack.top_speed_kmh is None else pack.top_speed_kmh,
    )
    bounds = alignment.horizontal.stations
    found: list[SpeedSection] = []
    for start, end in zip(bounds[:-1], bounds[1:], strict=True):
        stations = _stations(alignment, float(start), float(end))
        speeds = station_speeds(
            pack,
            mode,
            alignment.horizontal.curvature(stations),
            alignment.cant.cant(stations),
            alignment.cant.superelevation_base_mm,
        )
        known = speeds[~np.isnan(speeds)]
        lowest = float(np.min(known)) if known.size else math.inf
        found.append(SpeedSection(float(start), float(end), min(top, lowest)))
    return merged(found)
