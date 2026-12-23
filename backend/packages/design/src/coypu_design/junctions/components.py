"""Junction components in the main track's LRS (ADR 0020 §6): rail lines, bearers, crossing points and noses.

Every coordinate is (s, y): `s` an absolute station of the main track, `y` the offset from it, left
positive. Meshing maps them through `lrs.frames`, so the track plane, cant and the rotation pivot apply as on
plain track.

**Rail lines** are gauge-face lines, the line where a rail head meets the wheel flange: a track's two gauge
faces lie g/2 either side of its centre line, and a rail head lies outside its gauge face. Their points are at
most `MAX_POINT_SPACING_M` apart, and each line is ordered along its rail. At a turnout:

- `stock`: the outer rail of each route, continuous over the turnout;
- `switch_blade`: each inner rail over the switch length from the turnout start;
- `closure`: each inner rail from the end of the switch to the theoretical crossing point;
- `crossing_nose`: each inner rail from the crossing point to the end of the turnout, the two legs of the V;
- `wing` (when the family gives `flangeway_m`): beside each leg of the V, a flangeway into that route,
  from the crossing point to half the check length past the nose;
- `check` (when the family also gives `check_length_m`): opposite the nose on each route's stock rail, a
  flangeway inside it, centred on the nose's station;
- `through`: plain rails, such as both tracks of a diamond or the middle of a crossover's connecting leg.

A slip route's two rails are `closure` lines.

**Bearers** are perpendicular to the main track (`angle_rad` 0), every `spacing_m` from the start of each
switch-and-crossing zone, at the zone start plus (k + 1/2)·spacing. Each covers every rail of its zone at its
station plus a head width and the overhang on each side, its length rounded up to `length_step_m`. A bearer
longer than `max_length_m` is split at the widest gap between two tracks, again until every piece fits, into
ordinary sleepers, each covering its own rails the same way and rounded up away from its neighbours, so they
never overlap (across a gap narrower than two overhangs, neighbours meet at its middle). A gap between the
two rails of one track, or one too narrow for two sleeper ends, is cut only where no other gap is left.

**Crossing points** are the theoretical crossing points, where two gauge faces meet, solved to 1e-9 m. A
**nose** starts `nose_offset_m` past its crossing point along the bisector of the V.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.junctions._path import Path, root
from coypu_design.junctions.family import BearerRule, RailSpec

MAX_POINT_SPACING_M: Final = 0.25
RAIL_ROLES: Final = ("stock", "switch_blade", "closure", "crossing_nose", "wing", "check", "through")

ToLrs = Callable[[np.ndarray], tuple[np.ndarray, np.ndarray]]
"""World (E, N) points to (s, y) in the main track's LRS."""


@dataclass(frozen=True, eq=False)
class RailLine:
    """A gauge-face line: its role, the track id or leg key it belongs to, and its (s, y) points (n, 2)."""

    role: str
    track: str
    points: np.ndarray

    def __post_init__(self):
        if self.role not in RAIL_ROLES:
            raise ValueError(f"unknown rail role {self.role!r}")
        points = np.array(self.points, dtype=np.float64)
        points.setflags(write=False)
        object.__setattr__(self, "points", points)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, RailLine):
            return NotImplemented
        return (
            self.role == other.role
            and self.track == other.track
            and self.points.shape == other.points.shape
            and bool(np.array_equal(self.points, other.points))
        )

    __hash__ = None  # type: ignore[assignment]


@dataclass(frozen=True)
class Bearer:
    s: float
    y_centre: float
    length: float
    width: float
    angle_rad: float = 0.0


@dataclass(frozen=True)
class JunctionComponents:
    rails: tuple[RailLine, ...]
    bearers: tuple[Bearer, ...]
    crossing_points: tuple[tuple[float, float], ...]
    noses: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Zone:
    """A switch-and-crossing zone: main-track stations [lo, hi] and the indices of the rails it carries."""

    lo: float
    hi: float
    rails: tuple[int, ...]


def samples(u0: float, u1: float, stretch: float = 1.0) -> np.ndarray:
    """Arc lengths from u0 to u1 (either order), both ends included, close enough that a line up to `stretch`
    times as long as the path between them (a gauge face outside a curve) has its points at most
    MAX_POINT_SPACING_M apart."""
    count = max(1, math.ceil(abs(u1 - u0) * stretch / MAX_POINT_SPACING_M - 1e-9))
    return np.linspace(u0, u1, count + 1)


@dataclass(frozen=True)
class RailRequest:
    """A rail line still to be evaluated: the gauge face `offset` left of `path` from arc length u0 to u1."""

    role: str
    track: str
    path: Path
    offset: float
    u0: float
    u1: float


def rail_line(
    role: str, track: str, path: Path, offset: float, u0: float, u1: float, to_lrs: ToLrs
) -> RailLine:
    """The gauge face `offset` left of `path` from arc length u0 to u1, in the main track's LRS."""
    return build_rails([RailRequest(role, track, path, offset, u0, u1)], to_lrs)[0]


def build_rails(requests: Sequence[RailRequest], to_lrs: ToLrs) -> list[RailLine]:
    """Every requested rail line, evaluated together: one pass over each path and one projection."""
    if not requests:
        return []
    arcs = [
        samples(r.u0, r.u1, 1.0 + abs(r.offset) * float(np.abs(r.path.curvatures).max())) for r in requests
    ]
    counts = [len(a) for a in arcs]
    points = np.empty((sum(counts), 2))
    by_path: dict[int, list[int]] = {}
    for k, request in enumerate(requests):
        by_path.setdefault(id(request.path), []).append(k)
    starts = np.concatenate([[0], np.cumsum(counts)])
    for indices in by_path.values():
        path = requests[indices[0]].path
        u = np.concatenate([arcs[k] for k in indices])
        offsets = np.concatenate([np.full(counts[k], requests[k].offset) for k in indices])
        xy, heading = path.point(u)
        xy = xy + offsets[:, None] * np.column_stack([-np.sin(heading), np.cos(heading)])
        at = 0
        for k in indices:
            points[starts[k] : starts[k + 1]] = xy[at : at + counts[k]]
            at += counts[k]
    s, y = to_lrs(points)
    return [
        RailLine(
            r.role, r.track, np.column_stack([s[starts[k] : starts[k + 1]], y[starts[k] : starts[k + 1]]])
        )
        for k, r in enumerate(requests)
    ]


_CROSSING_WIDENINGS: int = 4
"""How many times the search for a gauge crossing doubles its window when the window holds no sign change
(T-206: a curved branch meets a gauge face further along the track than a straight one)."""


def crossing(path_a: Path, offset_a: float, path_b: Path, offset_b: float, lo: float, hi: float) -> float:
    """The arc length on `path_a` where its gauge face at `offset_a` meets the gauge face of `path_b` at
    `offset_b`, inside [lo, hi] (either order) where they cross. When [lo, hi] holds no sign change, the
    window doubles about its middle, up to `_CROSSING_WIDENINGS` times, before the search gives up."""

    def gap(u: float) -> float:
        return path_b.project1(*path_a.gauge1(u, offset_a))[1] - offset_b

    a, b = min(lo, hi), max(lo, hi)
    for _ in range(_CROSSING_WIDENINGS):
        if (gap(a) > 0.0) != (gap(b) > 0.0) or gap(a) == 0.0 or gap(b) == 0.0:
            return root(gap, a, b)
        middle, half = 0.5 * (a + b), 0.5 * (b - a)
        a, b = middle - 2.0 * half, middle + 2.0 * half
    return root(gap, a, b)


def tangent(path: Path, u: float) -> np.ndarray:
    _, heading = path.point(u)
    return np.array([math.cos(float(heading[0])), math.sin(float(heading[0]))])


def nose_point(point: np.ndarray, first: np.ndarray, second: np.ndarray, rail: RailSpec) -> np.ndarray:
    """The start of the nose: `nose_offset_m` from the crossing point along the bisector of the V, whose legs
    leave the crossing point along the unit vectors `first` and `second`."""
    bisector = first + second
    bisector = bisector / float(np.hypot(*bisector))
    return point + rail.nose_offset_m * bisector


def _rail_offsets(line: RailLine, stations: np.ndarray) -> np.ndarray:
    """The offset of `line` at each station where it runs, NaN elsewhere."""
    s, y = line.points[:, 0], line.points[:, 1]
    if len(s) < 2:
        return np.full(stations.shape, np.nan)
    step = s[1:] - s[:-1]
    if step.min() > 0.0:
        return np.interp(stations, s, y, left=np.nan, right=np.nan)
    if step.max() < 0.0:
        return np.interp(stations, s[::-1], y[::-1], left=np.nan, right=np.nan)
    out = np.full(stations.shape, np.nan)
    for k in range(len(s) - 1):
        a, b = s[k], s[k + 1]
        if a == b:
            continue
        t = (stations - a) / (b - a)
        hit = (t >= 0.0) & (t <= 1.0) & np.isnan(out)
        out[hit] = y[k] + t[hit] * (y[k + 1] - y[k])
    return out


def merge_zones(zones: Sequence[Zone]) -> list[Zone]:
    """Zones that overlap become one, carrying the rails of both."""
    ordered = sorted(zones, key=lambda z: (z.lo, z.hi))
    out: list[Zone] = []
    for zone in ordered:
        if out and zone.lo <= out[-1].hi:
            last = out[-1]
            out[-1] = Zone(last.lo, max(last.hi, zone.hi), tuple(sorted(set(last.rails) | set(zone.rails))))
        else:
            out.append(zone)
    return out


_INSIDE_PENALTY_M: Final = 1.0e3
"""Taken off a gap inside a track's own gauge, so that every gap between two tracks is cut before it."""
_LEAST_END_M: Final = 0.1
"""The least a sleeper passes a rail head where a bearer is cut: a narrower gap is cut last."""


def _between(table: np.ndarray, ordered: np.ndarray, tracks: Sequence[str], least: float) -> np.ndarray:
    """Each gap between neighbouring rails of `ordered` (rails by stations), less `_INSIDE_PENALTY_M` where
    the gap is under `least` or lies between the outer rails of one track; -inf where a rail is missing."""
    gaps = np.diff(ordered, axis=0)
    gaps = np.where(gaps < least, gaps - _INSIDE_PENALTY_M, gaps)
    middles = 0.5 * (ordered[:-1] + ordered[1:])
    for track in dict.fromkeys(tracks):
        rows = np.sort(table[[i for i, name in enumerate(tracks) if name == track]], axis=0)
        last = np.maximum(np.isfinite(rows).sum(axis=0) - 1, 0)
        outer = rows[last, np.arange(rows.shape[1])]
        gaps = np.where(
            (middles > rows[0]) & (middles < outer) & (gaps >= 0.0), gaps - _INSIDE_PENALTY_M, gaps
        )
    return np.where(np.isfinite(gaps), gaps, -np.inf)


def bearers(
    zones: Sequence[Zone], rails: Sequence[RailLine], rule: BearerRule, rail: RailSpec
) -> list[Bearer]:
    """The bearers of each zone on its spacing grid, split into sleepers past `max_length_m`."""
    out: list[Bearer] = []
    for zone in merge_zones(zones):
        count = math.floor((zone.hi - zone.lo) / rule.spacing_m + 1e-9)
        if count <= 0:
            continue
        stations = zone.lo + (np.arange(count) + 0.5) * rule.spacing_m
        table = np.vstack([_rail_offsets(rails[i], stations) for i in zone.rails])
        finite = np.isfinite(table)
        present = finite.any(axis=0).tolist()
        reach = rail.head_width_m + rule.overhang_m
        least = 2.0 * (rail.head_width_m + _LEAST_END_M)
        ordered = np.sort(table, axis=0)  # NaN sorts last
        counts = finite.sum(axis=0)
        rows = np.arange(table.shape[1])
        low = ordered[0] - reach
        high = ordered[np.maximum(counts - 1, 0), rows] + reach
        step = rule.length_step_m
        lengths = _rounded(high - low, step)
        # the common split, two sleepers at the widest gap, for all stations at once; `_sleepers` the rest
        gaps = _between(table, ordered, [rails[i].track for i in zone.rails], least)
        cut = np.argmax(gaps, axis=0) if gaps.size else np.zeros(len(rows), dtype=int)
        middle = 0.5 * (ordered[cut, rows] + ordered[np.minimum(cut + 1, len(ordered) - 1), rows])
        high_1 = np.minimum(ordered[cut, rows] + reach, middle)
        low_2 = np.maximum(ordered[np.minimum(cut + 1, len(ordered) - 1), rows] - reach, middle)
        lengths_1, lengths_2 = _rounded(high_1 - low, step), _rounded(high - low_2, step)
        # plain floats for the per-station loop: indexing numpy arrays one element at a time dominates it
        whole = ((lengths <= rule.max_length_m + 1e-9) | (counts < 2)).tolist()
        split = (np.maximum(lengths_1, lengths_2) <= rule.max_length_m + 1e-9).tolist()
        centre = (0.5 * (low + high)).tolist()
        centre_1, centre_2 = (high_1 - lengths_1 / 2.0).tolist(), (low_2 + lengths_2 / 2.0).tolist()
        length, length_1, length_2 = lengths.tolist(), lengths_1.tolist(), lengths_2.tolist()
        for k, s in enumerate(stations.tolist()):
            if not present[k]:
                continue
            if whole[k]:
                out.append(Bearer(s, centre[k], length[k], rule.width_m))
            elif split[k]:
                out.append(Bearer(s, centre_1[k], length_1[k], rule.width_m))
                out.append(Bearer(s, centre_2[k], length_2[k], rule.width_m))
            else:
                n = counts[k]
                pieces = _sleepers(ordered[:n, k].tolist(), gaps[: n - 1, k].tolist(), rule, reach)
                out.extend(Bearer(s, y, size, rule.width_m) for y, size in pieces)
    return out


def _rounded(length, step: float):
    return np.ceil(np.asarray(length) / step - 1e-9) * step


def _sleepers(
    ys: list[float], gaps: list[float], rule: BearerRule, reach: float
) -> list[tuple[float, float]]:
    """(centre, length) of the sleepers that replace one bearer over the sorted rail offsets `ys`: the group
    of rails is cut at the largest of its `gaps` (`_between`) until each piece fits `max_length_m`; neighbours
    meet at the middle of a gap narrower than two reaches, and each piece is rounded up away from its
    neighbours, or down where it has one close on both sides."""
    groups = [ys]
    group_gaps = [gaps]
    while True:
        spans = [_rounded(g[-1] - g[0] + 2.0 * reach, rule.length_step_m) for g in groups]
        long = [
            i
            for i, (g, span) in enumerate(zip(groups, spans, strict=True))
            if span > rule.max_length_m + 1e-9 and len(g) > 1
        ]
        if not long:
            break
        i = long[0]
        g = groups[i]
        inner = group_gaps[i]
        cut = max(range(len(g) - 1), key=lambda j: inner[j]) + 1
        groups[i : i + 1] = [g[:cut], g[cut:]]
        group_gaps[i : i + 1] = [inner[: cut - 1], inner[cut:]]
    middles = [0.5 * (a[-1] + b[0]) for a, b in zip(groups, groups[1:], strict=False)]
    out = []
    for i, g in enumerate(groups):
        lower = middles[i - 1] if i > 0 else -math.inf
        upper = middles[i] if i < len(middles) else math.inf
        low, high = max(g[0] - reach, lower), min(g[-1] + reach, upper)
        length = float(_rounded(high - low, rule.length_step_m))
        extra = length - (high - low)
        if i == 0:
            low -= extra
        elif i == len(groups) - 1:
            high += extra
        else:
            up = min(extra, upper - high)
            if extra - up > low - lower:  # no room to round up between two neighbours: rounded down instead
                length -= rule.length_step_m
            else:
                high += up
                low -= extra - up
        out.append((0.5 * (low + high), length))
    return out
