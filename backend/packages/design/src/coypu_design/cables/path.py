"""The path of a cable route in 3D (T-282, contract 1).

A route is a list of pieces, each with its type (`route_type`):

- `along`: beside a design from `s_from` to `s_to` (either may be the larger: the route then runs back) at
  `offset` metres across it, left positive. It follows the design;
- `cross`: across a design at the station `s_from`, square to it, from the offset `y_from` to `y_to`;
- `points`: a polyline through plan points (E, N).

**Heights.** `level` says where the surface of an `along` or a `cross` piece is: `track`, `surface_z` metres
above the top of rail (negative: below it), so it rises and falls with the design; or `ground`, the bare
ground. A `points` piece is on the ground. The ground is sampled every `GROUND_STEP_M` along the piece, and
linear between the samples. Without ground, an `along` or `cross` piece takes its track level and a `points`
piece the surface of the piece before it (the next one for the first); such a stretch has `no_ground`. An
`under_track` piece is always at the depth of its type below the top of rail of the design it crosses. The
offset is horizontal and cant is ignored, as the earthworks take them (`earthworks.section_line`).

**Joints.** A stretch starts where the one before it ended: the gap between two pieces is a straight line that
belongs to the later one, and so is the step down from one type's level to the next.

**Length.** The chainage along a route is the length of its cables' line. Along a design it is the integral of
`sqrt(((1 - k y) ds)² + dH²)` over the station, with the curvature `k` taken in the middle of each step; the
steps end at every element of the design's horizontal alignment, where `k` jumps, so the length beside an arc
or a clothoid is that of the offset curve, not of its chords.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from coypu_design.cables.route_type import RouteType, cable_level, resolve
from coypu_design.cables.schema import UNDER_TRACK
from coypu_design.earthworks import section_line
from coypu_kernel.geometry.alignment import Alignment

ALONG: Final = "along"
CROSS: Final = "cross"
POINTS: Final = "points"
PIECE_KINDS: Final = (ALONG, CROSS, POINTS)
TRACK_LEVEL: Final = "track"
GROUND_LEVEL: Final = "ground"
LEVELS: Final = (TRACK_LEVEL, GROUND_LEVEL)
STEP_M: Final = 1.0
GROUND_STEP_M: Final = 5.0
JOINT_EPS_M: Final = 1e-6
DEFAULT_SURFACE_Z: Final = -0.7

Ground = Callable[[np.ndarray, np.ndarray], np.ndarray]
"""The bare ground's height at plan points: NaN where there is none."""


@dataclass(frozen=True)
class Piece:
    """One piece of a route, as its row holds it. `type` is the SHA-256 of its type's text."""

    kind: str
    type: str
    alignment_id: str = ""
    s_from: float = 0.0
    s_to: float = 0.0
    offset: float = 0.0
    y_from: float = 0.0
    y_to: float = 0.0
    points: tuple[tuple[float, float], ...] = ()
    level: str = TRACK_LEVEL
    surface_z: float = DEFAULT_SURFACE_Z
    parameters: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True, eq=False)
class Stretch:
    """A piece laid out: the line of its cables (n, 3) in project coordinates, the surface's height and the
    chainage of each point, and each point's station on the piece's design (NaN for `points` and for the
    joint before it)."""

    index: int
    piece: Piece
    type: RouteType
    values: Mapping[str, float]
    line: np.ndarray
    surface: np.ndarray
    chainage: np.ndarray
    station: np.ndarray
    no_ground: bool = False
    clipped: bool = False

    @property
    def form(self) -> str:
        return self.type.form

    @property
    def start(self) -> float:
        return float(self.chainage[0])

    @property
    def end(self) -> float:
        return float(self.chainage[-1])

    @property
    def length(self) -> float:
        return self.end - self.start


@dataclass(frozen=True, eq=False)
class RoutePath:
    """A route laid out, its stretches in order. `missing` holds the indexes of the pieces whose design is
    gone or no longer holds any of their stations: they have no stretch."""

    stretches: tuple[Stretch, ...] = ()
    missing: tuple[int, ...] = ()
    _joined: list[np.ndarray] = field(default_factory=list, repr=False)

    @property
    def length(self) -> float:
        return self.stretches[-1].end if self.stretches else 0.0

    def _all(self) -> tuple[np.ndarray, np.ndarray]:
        """Every point of the route and its chainage, kept after the first call."""
        if not self._joined:
            if self.stretches:
                line = np.vstack([s.line for s in self.stretches])
                chainage = np.concatenate([s.chainage for s in self.stretches])
            else:
                line, chainage = np.zeros((0, 3)), np.zeros(0)
            self._joined.extend((line, chainage))
        return self._joined[0], self._joined[1]

    def at(self, chainage: float) -> np.ndarray:
        """The point (E, N, H) of the cables' line at a chainage, clamped to the route's ends."""
        line, along = self._all()
        if not len(line):
            return np.full(3, np.nan)
        return np.array([np.interp(chainage, along, line[:, k]) for k in range(3)])

    def between(self, lo: float, hi: float) -> np.ndarray:
        """The cables' line from one chainage to another, its ends included."""
        line, along = self._all()
        lo, hi = sorted((min(max(lo, 0.0), self.length), min(max(hi, 0.0), self.length)))
        if not len(line) or hi - lo <= JOINT_EPS_M:
            return np.zeros((0, 3))
        inside = (along > lo + JOINT_EPS_M) & (along < hi - JOINT_EPS_M)
        return np.vstack([self.at(lo), line[inside], self.at(hi)])

    def nearest(self, e: float, n: float) -> tuple[float, float]:
        """The chainage of the route's point nearest to a plan point, and the plan distance to it."""
        line, along = self._all()
        if len(line) < 2:
            return 0.0, math.inf
        a, d = line[:-1, :2], np.diff(line[:, :2], axis=0)
        q = np.array([e, n]) - a
        long2 = np.sum(d * d, axis=1)
        t = np.clip(np.sum(q * d, axis=1) / np.where(long2 > 0.0, long2, 1.0), 0.0, 1.0)
        distance = np.linalg.norm(q - t[:, None] * d, axis=1)
        k = int(np.argmin(distance))
        return float(along[k] + t[k] * (along[k + 1] - along[k])), float(distance[k])


def _stations(alignment: Alignment, lo: float, hi: float) -> np.ndarray:
    """The steps along a design from `lo` to `hi`: at most `STEP_M`, and every element's end between them."""
    steps = max(1, math.ceil((hi - lo) / STEP_M))
    elements = np.asarray(alignment.horizontal.stations, dtype=np.float64)
    inside = elements[(elements > lo) & (elements < hi)]
    grid = np.unique(np.concatenate([np.linspace(lo, hi, steps + 1), inside]))
    keep = np.concatenate([[True], np.diff(grid) > JOINT_EPS_M])
    return grid[keep]


def _sampled(ground: Ground | None, line: np.ndarray) -> np.ndarray:
    """The ground along a plan line, sampled every `GROUND_STEP_M` and linear between the samples."""
    if ground is None:
        return np.full(len(line), np.nan)
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    count = max(2, math.ceil(along[-1] / GROUND_STEP_M) + 1)
    at = np.linspace(0.0, along[-1], count)
    e, n = np.interp(at, along, line[:, 0]), np.interp(at, along, line[:, 1])
    return np.interp(along, at, np.asarray(ground(e, n), dtype=np.float64))


@dataclass(frozen=True, eq=False)
class _OnDesign:
    """An `along` or a `cross` piece on its design, before its type's level."""

    plan: np.ndarray
    surface: np.ndarray
    rail_h: np.ndarray
    station: np.ndarray
    advance: np.ndarray  # the plan length of each step
    clipped: bool
    no_ground: bool


def _on_design(piece: Piece, alignment: Alignment, ground: Ground | None) -> _OnDesign | None:
    """A piece on its design; None when the design holds none of its stations."""
    start, end = alignment.station_start, alignment.station_end
    clipped = False
    if piece.kind == CROSS:
        if not start - JOINT_EPS_M <= piece.s_from <= end + JOINT_EPS_M:
            return None
        s = min(max(piece.s_from, start), end)
        e, n, ae, an, rail = (float(v[0]) for v in section_line(alignment, np.array([s])))
        steps = max(1, math.ceil(abs(piece.y_to - piece.y_from) / STEP_M))
        y = np.linspace(piece.y_from, piece.y_to, steps + 1)
        plan = np.column_stack([e + y * ae, n + y * an])
        station, rail_h = np.full(len(y), s), np.full(len(y), rail)
        advance = np.abs(np.diff(y))
    else:
        lo, hi = sorted((piece.s_from, piece.s_to))
        a, b = max(lo, start), min(hi, end)
        if b - a <= JOINT_EPS_M:
            return None
        clipped = a > lo + 1e-3 or b < hi - 1e-3
        station = _stations(alignment, a, b)
        e, n, ae, an, rail_h = section_line(alignment, station)
        plan = np.column_stack([e + piece.offset * ae, n + piece.offset * an])
        middle = 0.5 * (station[:-1] + station[1:])
        curvature = np.asarray(alignment.horizontal.curvature(middle), dtype=np.float64)
        advance = np.diff(station) * np.abs(1.0 - curvature * piece.offset)
        if piece.s_to < piece.s_from:
            plan, station, rail_h, advance = plan[::-1], station[::-1], rail_h[::-1], advance[::-1]
    surface = rail_h + piece.surface_z
    no_ground = False
    if piece.level == GROUND_LEVEL:
        found = _sampled(ground, plan)
        no_ground = not bool(np.isfinite(found).all())
        surface = np.where(np.isfinite(found), found, surface)
    return _OnDesign(plan, surface, rail_h, station, advance, clipped, no_ground)


def _dense(points: Sequence[tuple[float, float]]) -> np.ndarray:
    corners = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    out = [corners[:1]]
    for a, b in zip(corners[:-1], corners[1:], strict=True):
        steps = max(1, math.ceil(float(np.linalg.norm(b - a)) / GROUND_STEP_M))
        t = np.arange(1, steps + 1)[:, None] / steps
        out.append(a + t * (b - a))
    return np.vstack(out)


def _next_surface(
    pieces: Sequence[Piece], first: int, alignments: Mapping[str, Alignment], ground: Ground | None
) -> float:
    """The surface where the first piece after `first` with a design starts: what a `points` piece takes
    without ground and without a piece before it."""
    for piece in pieces[first + 1 :]:
        alignment = alignments.get(piece.alignment_id) if piece.kind != POINTS else None
        found = None if alignment is None else _on_design(piece, alignment, ground)
        if found is not None:
            return float(found.surface[0])
    return 0.0


def lay_out(
    pieces: Sequence[Piece],
    types: Mapping[str, RouteType],
    alignments: Mapping[str, Alignment],
    ground: Ground | None = None,
) -> RoutePath:
    """The path of a route. `types` holds each piece's type by SHA-256 (a missing one is a `KeyError`) and
    `alignments` each design by id; a piece whose design is not there is `missing`."""
    stretches: list[Stretch] = []
    missing: list[int] = []
    chainage = 0.0
    for index, piece in enumerate(pieces):
        kind = types[piece.type]
        values = resolve(kind, dict(piece.parameters))
        no_ground = clipped = False
        if piece.kind == POINTS:
            plan = _dense(piece.points)
            advance = np.linalg.norm(np.diff(plan, axis=0), axis=1)
            station = np.full(len(plan), np.nan)
            surface = _sampled(ground, plan)
            if not np.isfinite(surface).all():
                no_ground = True
                held = (
                    float(stretches[-1].surface[-1])
                    if stretches
                    else _next_surface(pieces, index, alignments, ground)
                )
                surface = np.where(np.isfinite(surface), surface, held)
            datum = surface
        else:
            alignment = alignments.get(piece.alignment_id)
            laid = None if alignment is None else _on_design(piece, alignment, ground)
            if laid is None:
                missing.append(index)
                continue
            plan, surface, station, advance = laid.plan, laid.surface, laid.station, laid.advance
            clipped, no_ground = laid.clipped, laid.no_ground
            datum = laid.rail_h if kind.form == UNDER_TRACK else surface
        line = np.column_stack([plan, datum + cable_level(kind.form, values)])
        if stretches:
            before = stretches[-1]
            if float(np.linalg.norm(line[0] - before.line[-1])) > JOINT_EPS_M:
                line = np.vstack([before.line[-1], line])
                surface = np.concatenate([before.surface[-1:], surface])
                station = np.concatenate([[np.nan], station])
                flat = float(np.linalg.norm(line[1, :2] - line[0, :2]))
                advance = np.concatenate([[flat], advance])
        steps = np.hypot(advance, np.diff(line[:, 2]))
        along = chainage + np.concatenate([[0.0], np.cumsum(steps)])
        chainage = float(along[-1])
        stretches.append(
            Stretch(index, piece, kind, values, line, surface, along, station, no_ground, clipped)
        )
    return RoutePath(tuple(stretches), tuple(missing))
