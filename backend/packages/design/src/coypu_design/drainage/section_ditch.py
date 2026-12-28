"""The ditches a corridor's sections already have, read as lines (T-330, contract 3; ADR 0018 §3).

A section's daylight has links coded `ditch` with the keys `daylight.<L|R>.<cut|fill>.<j>`: a cut's ditch at
its foot, or a fill's beyond its toe. `DitchLine` takes the lowest line of one side: at each section the
lowest height, the middle of the points that have it, and the lower of the ditch's two edges. Between two
sections that both have the same ditch it is straight, as the corridor's surface is; elsewhere there is no
ditch.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.sections.evaluate import DITCH_CODE, CrossSection

STATION_EPS_M: Final = 1e-6
FLAT_M: Final = 0.01
"""A rise of the ditch's bottom smaller than this makes no high or low point of its own."""
SHORTEST_M: Final = 1.0
"""A stretch of ditch shorter than this gets no link of its own."""
_KINDS: Final = ("cut", "fill")


@dataclass(frozen=True, eq=False)
class DitchLine:
    """One side's ditch at every section: NaN, and the kind -1, where a section has none."""

    station: np.ndarray
    offset: np.ndarray
    bottom: np.ndarray
    edge: np.ndarray
    kind: np.ndarray

    def _held(self, station: float) -> tuple[int, int, float] | None:
        """The two sections about a station and the share of the way between them; None without a ditch."""
        count = len(self.station)
        k = int(np.searchsorted(self.station, station - STATION_EPS_M))
        if k < count and abs(self.station[k] - station) <= STATION_EPS_M:
            return (k, k, 0.0) if self.kind[k] >= 0 else None
        if k == 0 or k == count or self.kind[k] < 0 or self.kind[k] != self.kind[k - 1]:
            return None
        lo, hi = float(self.station[k - 1]), float(self.station[k])
        return k - 1, k, (station - lo) / (hi - lo)

    def at(self, station: float) -> tuple[float, float, float] | None:
        """The offset, the bottom and the lower edge of the ditch at a station; None where there is none."""
        held = self._held(station)
        if held is None:
            return None
        a, b, t = held
        values = (self.offset, self.bottom, self.edge)
        if a == b:
            return tuple(float(v[a]) for v in values)  # type: ignore[return-value]
        return tuple(float((1.0 - t) * v[a] + t * v[b]) for v in values)  # type: ignore[return-value]

    def between(self, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray] | None:
        """The stations from `lo` to `hi`, every section's among them, and the rows (offset, bottom, edge)
        there; None when the ditch does not run all the way."""
        ends = self.at(lo), self.at(hi)
        first, last = self._held(lo), self._held(hi)
        if ends[0] is None or ends[1] is None or first is None or last is None:
            return None
        inside = (self.station > lo + STATION_EPS_M) & (self.station < hi - STATION_EPS_M)
        if len({int(k) for k in (*self.kind[inside], self.kind[first[0]], self.kind[last[0]])}) > 1:
            return None
        rows = np.column_stack([self.offset, self.bottom, self.edge])[inside]
        return np.concatenate([[lo], self.station[inside], [hi]]), np.vstack([ends[0], rows, ends[1]])

    def runs(self) -> tuple[tuple[int, int], ...]:
        """The stretches with one ditch, as the first and the last of their sections."""
        out: list[tuple[int, int]] = []
        start = 0
        for k in range(1, len(self.kind) + 1):
            if k == len(self.kind) or self.kind[k] != self.kind[start]:
                if self.kind[start] >= 0:
                    out.append((start, k - 1))
                start = k
        return tuple(out)


def ditch_line(sections: Sequence[CrossSection], side: str) -> DitchLine:
    """The ditch of the side `side` (`L` or `R`) through a corridor's sections."""
    count = len(sections)
    values = np.full((count, 3), np.nan)
    kind = np.full(count, -1, dtype=np.int64)
    prefix = f"daylight.{side}."
    for row, section in enumerate(sections):
        own = [
            j
            for j, (code, key) in enumerate(zip(section.link_code, section.link_key, strict=True))
            if code == DITCH_CODE and key.startswith(prefix)
        ]
        if not own:
            continue
        ids = np.unique(np.asarray(section.links, dtype=np.int64).reshape(-1, 2)[own])
        y, h = np.asarray(section.offset)[ids], np.asarray(section.height)[ids]
        if not (np.isfinite(y).all() and np.isfinite(h).all()):
            continue
        low = float(h.min())
        lowest = y[h <= low + 1e-9]
        edge = min(float(h[int(np.argmin(y))]), float(h[int(np.argmax(y))]))
        values[row] = (0.5 * (float(lowest.min()) + float(lowest.max())), low, edge)
        kind[row] = _KINDS.index(section.link_key[own[0]].split(".")[2])
    station = np.array([section.station for section in sections], dtype=np.float64)
    return DitchLine(station, values[:, 0], values[:, 1], values[:, 2], kind)


def turning_points(station: np.ndarray, bottom: np.ndarray, flat: float = FLAT_M) -> tuple[int, ...]:
    """The ends of a stretch and every high and low point between them, by index. A rise or a fall below
    `flat` is no turn. On a level stretch the turn is where the ditch leaves the level again."""
    count = len(bottom)
    if count < 2:
        return tuple(range(count))
    turns = [0]
    high = low = 0
    way = 0
    for k in range(1, count):
        high = k if bottom[k] >= bottom[high] else high
        low = k if bottom[k] <= bottom[low] else low
        if way >= 0 and bottom[high] - bottom[k] > flat:
            if way > 0 or high > 0:
                turns.append(high)
            way, low = -1, k
        elif way <= 0 and bottom[k] - bottom[low] > flat:
            if way < 0 or low > 0:
                turns.append(low)
            way, high = 1, k
    out = [*dict.fromkeys(turns), count - 1]
    return tuple(k for i, k in enumerate(out) if i == 0 or k > out[i - 1])


@dataclass(frozen=True)
class Stretch:
    """A stretch of ditch that falls one way: from the station `upper` to the station `lower`."""

    upper: float
    lower: float


def stretches(
    line: DitchLine,
    held: Sequence[tuple[float, float]],
    s_from: float | None = None,
    s_to: float | None = None,
) -> tuple[Stretch, ...]:
    """The stretches between the turning points of a side's ditch, from `s_from` to `s_to`, less those in
    `held` (the station ranges the network already has). One shorter than `SHORTEST_M` is left out."""
    out: list[Stretch] = []
    for first, last in line.runs():
        rows = slice(first, last + 1)
        turns = [first + k for k in turning_points(line.station[rows], line.bottom[rows])]
        marks = [float(line.station[k]) for k in turns]
        for a, b in zip(marks[:-1], marks[1:], strict=True):
            lo = a if s_from is None else max(a, s_from)
            hi = b if s_to is None else min(b, s_to)
            for free_lo, free_hi in _without(lo, hi, held):
                ends = line.at(free_lo), line.at(free_hi)
                if free_hi - free_lo < SHORTEST_M or ends[0] is None or ends[1] is None:
                    continue
                falls = ends[0][1] >= ends[1][1]
                out.append(Stretch(free_lo, free_hi) if falls else Stretch(free_hi, free_lo))
    return tuple(out)


def _without(lo: float, hi: float, held: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """What is left of a range without the ranges `held`."""
    left: list[tuple[float, float]] = []
    at = lo
    for a, b in sorted((min(pair), max(pair)) for pair in held):
        if b <= at or a >= hi:
            continue
        if a > at:
            left.append((at, a))
        at = max(at, b)
    if at < hi:
        left.append((at, hi))
    return left
