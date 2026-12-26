"""Station-range splits (T-211 B, contract 6, ADR 0027 §4).

`split(records, track_id, breakpoints)` cuts a track's records at the breakpoints (stations on that track)
into ranges `[b_k, b_k+1)`, the last one closed at its end. The ends are the track's own extent: the least and
the greatest station of its records and breakpoints. A record that is split is replaced by its parts, each
carrying its range in `s_from` and `s_to`; a record that is not split is replaced by itself with the range it
lies in.

- A volume by average end area (a record with `pairs`) is split pair by pair. The area at a breakpoint inside
  a pair is interpolated linearly in station between the pair's two sections, so the two parts of a pair sum
  to its volume.
- A per-length quantity (a record over a range that is not a volume: `track.length`, `section.*`, `surface.*`,
  a structure's length or area) is split in proportion to the length of each range, less the junctions'
  ranges the record is measured without (T-297). One that changes along the track is split by its own course
  there (T-320). A whole count is split into whole counts (T-303).
- A point quantity (an object, a junction, a pier, a portal) goes to the range that holds its station, a
  station on a breakpoint to the range that starts there.
- A record on another track, or with no station, is kept whole with no range: it falls into the `no station`
  row.

A part of a volume is a record without `pairs`: a split is applied once to a set of records.
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections.abc import Iterable, Sequence
from dataclasses import replace
from functools import partial

from coypu_design.earthworks import pair_ends
from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.junction_ranges import measured_length
from coypu_design.quantities.records import COUNT, Other, Pairs, Quantity
from coypu_kernel.messages import keyed


def _edges(records: Sequence[Quantity], track_id: str, breakpoints: Iterable[float]) -> list[float]:
    points = sorted({float(b) for b in breakpoints})
    stations = list(points)
    for record in records:
        if record.track_id == track_id and record.s_from is not None and record.s_to is not None:
            stations.extend((record.s_from, record.s_to))
    lo, hi = min(stations), max(stations)
    inner = [point for point in points if lo < point < hi]
    return sorted({lo, *inner, hi})


def _ranges(edges: Sequence[float]) -> list[tuple[float, float]]:
    return [(edges[k], edges[k + 1]) for k in range(len(edges) - 1)]


def _range_of(station: float, edges: Sequence[float]) -> int:
    index = bisect.bisect_right(edges, station) - 1
    return min(max(index, 0), len(edges) - 2)


def _volume_parts(record: Quantity, pairs: Pairs, ranges: Sequence[tuple[float, float]]) -> list[Quantity]:
    others = [
        (item, {} if item.pairs is None else pairs_between(item.pairs, ranges)) for item in record.other
    ]
    return [
        replace(
            _part(record, ranges[index], value),
            other=tuple(Other(item.basis, held.get(index, 0.0)) for item, held in others),
        )
        for index, value in sorted(pairs_between(pairs, ranges).items())
    ]


def pairs_between(pairs: Pairs, ranges: Sequence[tuple[float, float]]) -> dict[int, float]:
    """The volume of the pairs within each range that meets one, by the range's index."""
    totals: dict[int, float] = {}
    stations = pairs.stations
    starts, ends = pair_ends(pairs.areas)
    for k in range(len(stations) - 1):
        if not pairs.used[k]:
            continue
        x0, x1 = float(stations[k]), float(stations[k + 1])
        a0, a1 = float(starts[k]), float(ends[k])
        if not x1 > x0:
            continue
        for index, (lo, hi) in enumerate(ranges):
            p0, p1 = max(x0, lo), min(x1, hi)
            if not p1 > p0:
                continue
            area0 = a0 + (a1 - a0) * (p0 - x0) / (x1 - x0)
            area1 = a0 + (a1 - a0) * (p1 - x0) / (x1 - x0)
            totals[index] = totals.get(index, 0.0) + (area0 + area1) / 2.0 * (p1 - p0)
    return totals


def _part(record: Quantity, bounds: tuple[float, float], value: float) -> Quantity:
    lo, hi = bounds
    s_from = lo if record.s_from is None else max(lo, record.s_from)
    s_to = hi if record.s_to is None else min(hi, record.s_to)
    return replace(record, value=value, s_from=s_from, s_to=s_to, pairs=None, without=(), course=None)


def _length_parts(record: Quantity, ranges: Sequence[tuple[float, float]]) -> list[Quantity]:
    assert record.s_from is not None and record.s_to is not None
    measure = partial(measured_length, without=record.without)
    if record.course is not None and record.course.over(record.s_from, record.s_to, record.without) != 0.0:
        measure = partial(record.course.over, without=record.without)
    whole = measure(record.s_from, record.s_to)
    parts = []
    for lo, hi in ranges:
        p0, p1 = max(lo, record.s_from), min(hi, record.s_to)
        if p1 > p0:
            share = measure(p0, p1) / whole if whole != 0.0 else 0.0
            parts.append(_part(record, (p0, p1), record.value * share))
    return _whole_parts(record, parts) if record.dimension == COUNT else parts


def _whole_parts(record: Quantity, parts: Sequence[Quantity]) -> list[Quantity]:
    """The parts of a whole count as whole counts: each range holds the things up to its end, less those up
    to its start, so the parts sum to the record's value."""
    if not record.value.is_integer():
        return list(parts)
    ends = [math.floor(total + 0.5) for total in itertools.accumulate(part.value for part in parts)]
    starts = [0, *ends[:-1]]
    return [replace(part, value=float(hi - lo)) for part, lo, hi in zip(parts, starts, ends, strict=True)]


def _split_one(
    record: Quantity, edges: Sequence[float], ranges: Sequence[tuple[float, float]]
) -> list[Quantity]:
    if record.s_from == record.s_to:
        index = _range_of(record.s_from, edges)
        return [replace(record, s_from=ranges[index][0], s_to=ranges[index][1])]
    if record.pairs is not None:
        return _volume_parts(record, record.pairs, ranges)
    return _length_parts(record, ranges)


def split(
    records: Sequence[Quantity],
    track_id: str,
    breakpoints: Sequence[float],
) -> tuple[Quantity, ...]:
    """The records cut at `breakpoints` on `track_id` (see the module). With no breakpoints the records are
    returned unchanged. Each part's value, summed, equals the record's value to rounding."""
    for station in breakpoints:
        if not math.isfinite(station):
            raise keyed(MESSAGES, "quantities.breakpoint", station=float(station))
    if not breakpoints:
        return tuple(records)
    edges = _edges(records, track_id, breakpoints)
    ranges = _ranges(edges) if len(edges) >= 2 else []
    out: list[Quantity] = []
    for record in records:
        if record.track_id != track_id or record.s_from is None or record.s_to is None:
            out.append(replace(record, s_from=None, s_to=None, pairs=None, course=None))
        elif not ranges:
            out.append(record)
        else:
            out.extend(_split_one(record, edges, ranges))
    return tuple(out)
