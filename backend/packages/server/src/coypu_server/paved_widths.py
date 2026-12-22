"""The paved width of a street design (T-265): what the client draws as its carriageway strip and what a tram
crossing takes as the street's width.

A street is a design of a street mode (`STREET_MODES`). Its carriageway reaches, on each side, to the
outermost point coded `carriageway_edge` of its section, read at the middle of each region it is assigned; a
region with no such point on a side, and a stretch with no region, take half the mode's default width
(`DEFAULT_WIDTH_M`, round synthetic values), as an imported street alignment does over its whole range. A
design of any other mode has no paved width.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.sections.evaluate import SectionError, section_at
from coypu_kernel.modes import Mode
from coypu_server.errors import ProtocolError
from coypu_server.session import DesignEntry, ProjectState

EDGE_CODE: Final = "carriageway_edge"
DEFAULT_WIDTH_M: Final[dict[Mode, float]] = {Mode.TROLLEYBUS: 7.0, Mode.ROAD_SERVICE: 6.0}
"""A street's carriageway width where no section says it: round example values, not taken from a standard."""
STREET_MODES: Final = frozenset(DEFAULT_WIDTH_M)


@dataclass(frozen=True)
class PavedSpan:
    """The carriageway over `[station_from, station_to]`: `left_m` and `right_m` from the axis, each ≥ 0."""

    station_from: float
    station_to: float
    left_m: float
    right_m: float

    @property
    def width_m(self) -> float:
        return self.left_m + self.right_m


def is_street(entry: DesignEntry) -> bool:
    return entry.design.mode in STREET_MODES


def _station_range(project: ProjectState, entry: DesignEntry) -> tuple[float, float]:
    from coypu_server import sections  # deferred: sections imports commands, which imports junction_core

    horizontal = sections.design_alignment(project, entry).horizontal
    return float(horizontal.stations[0]), float(horizontal.station_end)


def _edges(offsets: np.ndarray, codes: tuple[str, ...], half: float) -> tuple[float, float]:
    edge = np.asarray([offset for offset, code in zip(offsets, codes, strict=True) if code == EDGE_CODE])
    left = float(edge.max()) if edge.size and edge.max() > 0.0 else half
    right = float(-edge.min()) if edge.size and edge.min() < 0.0 else half
    return left, right


def paved_spans(project: ProjectState, entry: DesignEntry) -> tuple[PavedSpan, ...]:
    """The street's carriageway along it, in station order, covering its whole range; () for a design that is
    not a street."""
    if not is_street(entry):
        return ()
    half = DEFAULT_WIDTH_M[entry.design.mode] / 2.0
    start, end = _station_range(project, entry)
    if not entry.section_regions:
        return (PavedSpan(start, end, half, half),)
    from coypu_server import sections  # deferred, as in _station_range

    try:
        design = sections.corridor_design(project, entry)
    except ProtocolError:
        return (PavedSpan(start, end, half, half),)
    spans: list[PavedSpan] = []
    at = start
    for index, region in enumerate(design.regions):
        lo, hi = max(region.station_from, start), min(region.station_to, end)
        if hi <= lo:
            continue
        if lo > at:
            spans.append(PavedSpan(at, lo, half, half))
        try:
            cut = section_at(design, 0.5 * (lo + hi), index)
            left, right = _edges(cut.offset, cut.code, half)
        except SectionError:
            left = right = half
        spans.append(PavedSpan(lo, hi, left, right))
        at = hi
    if at < end:
        spans.append(PavedSpan(at, end, half, half))
    return tuple(spans)


def import_spans(mode: Mode, station_start: float, station_end: float) -> tuple[PavedSpan, ...]:
    """An imported alignment's carriageway: the mode's default width over its whole range; () for a rail
    one."""
    if mode not in STREET_MODES:
        return ()
    half = DEFAULT_WIDTH_M[mode] / 2.0
    return (PavedSpan(station_start, station_end, half, half),)


def width_spans(project: ProjectState, entry: DesignEntry) -> tuple[tuple[float, float, float], ...]:
    """The street's carriageway widths `(station_from, station_to, width_m)`, as the crossing's solver takes
    them."""
    return tuple((span.station_from, span.station_to, span.width_m) for span in paved_spans(project, entry))


__all__ = [
    "DEFAULT_WIDTH_M",
    "EDGE_CODE",
    "STREET_MODES",
    "PavedSpan",
    "import_spans",
    "is_street",
    "paved_spans",
    "width_spans",
]
