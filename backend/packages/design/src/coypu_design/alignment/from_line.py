"""A drawn polyline read as straights and arcs, and made a design (T-283, contract 4).

A drawing's arc reaches this module as a run of vertices: a bulge or an ARC flattened by the DXF reader puts
every vertex on the circle, so the circle is found again to the drawing's own precision. The reading has two
passes:

1. **Exact arcs.** Runs of vertices whose three-point curvatures agree and that lie on one circle within
   `EXACT_M` (or a twentieth of the tolerance, when that is less).
2. **The rest**, from left to right: the longest straight or the longest arc whose vertices stay within the
   tolerance, whichever reaches further. A line digitised by hand is read this way.

An arc needs `ARC_VERTICES` vertices and no corner sharper than `CORNER_RAD`, so a square is four straights. A
PI is where the tangents on both sides of an arc meet, and a corner between two straights is a PI with no
radius. Where two arcs touch, the tangent at the shared vertex stands for the missing straight. An arc that
turns more than `PART_RAD` is split, since one PI cannot hold it. Transitions are not recognised: they are
read as the arcs that fit them, and the deviation says how well.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, Evaluation, evaluate_full
from coypu_design.alignment.start import horizontal_end
from coypu_design.message_keys import MESSAGES
from coypu_kernel.lrs import project_xy
from coypu_kernel.messages import keyed
from coypu_kernel.modes import Mode

EXACT_M: Final = 0.001
CURVATURE_RELATIVE: Final = 0.002
ARC_VERTICES: Final = 4
CORNER_RAD: Final = math.radians(40.0)
PART_RAD: Final = math.radians(120.0)
SAME_POINT_M: Final = 1e-4
MAX_VERTICES: Final = 50_000
PROJECT_CHUNK: Final = 2_000
ROUND_RELATIVE: Final = 1e-6
"""A fitted radius this close to a whole millimetre is that value."""
SLACK: Final = 1e-9
"""Arcs that touch are given this much less radius, so their tangents do not overlap by a rounding error."""


@dataclass(frozen=True, eq=False)
class LineElement:
    """A straight or an arc over the vertices [first, last] of the line. `radius` is signed, positive to the
    left, and None for a straight."""

    kind: str
    first: int
    last: int
    length: float
    radius: float | None = None
    centre: tuple[float, float] | None = None


@dataclass(frozen=True, eq=False)
class LineReading:
    """How a line reads: its elements, the PIs they make, and the vertices they were read from."""

    elements: tuple[LineElement, ...]
    pis: tuple[PI, ...]
    points: np.ndarray


@dataclass(frozen=True, eq=False)
class LineDesign:
    design: AlignmentDesign
    evaluation: Evaluation
    reading: LineReading
    deviation_m: float
    """The largest distance between a vertex of the line and the design's axis."""


def clean(points: np.ndarray) -> np.ndarray:
    """The plan vertices (n, 2) without repeats. Refuses a line that is too short or too long to read."""
    plan = np.asarray(points, dtype=np.float64)[:, :2]
    if len(plan) > 1:
        keep = np.concatenate([[True], np.hypot(*np.diff(plan, axis=0).T) > SAME_POINT_M])
        plan = plan[keep]
    if len(plan) < 2:
        raise keyed(MESSAGES, "from_line.too_short")
    if len(plan) > MAX_VERTICES:
        raise keyed(MESSAGES, "from_line.too_many_vertices", count=len(plan), limit=MAX_VERTICES)
    return plan


def fit_circle(points: np.ndarray) -> tuple[np.ndarray, float] | None:
    """The least-squares circle through `points` as (centre, radius), or None when they are collinear. The
    points are centred and scaled first, so CRS coordinates keep their precision."""
    middle = points.mean(axis=0)
    local = points - middle
    scale = float(np.abs(local).max())
    if scale == 0.0:
        return None
    x, y = (local / scale).T
    table = np.column_stack([2.0 * x, 2.0 * y, np.ones(len(x))])
    solution, _residual, rank, _values = np.linalg.lstsq(table, x * x + y * y, rcond=1e-12)
    if rank < 3:
        return None
    square = float(solution[2] + solution[0] ** 2 + solution[1] ** 2)
    if square <= 0.0:
        return None
    return middle + solution[:2] * scale, math.sqrt(square) * scale


def _turns(points: np.ndarray) -> np.ndarray:
    """The turn at each inner vertex, radians, positive to the left."""
    steps = np.diff(points, axis=0)
    cross = steps[:-1, 0] * steps[1:, 1] - steps[:-1, 1] * steps[1:, 0]
    return np.arctan2(cross, (steps[:-1] * steps[1:]).sum(axis=1))


def _on_arc(points: np.ndarray, turns: np.ndarray, first: int, last: int, tolerance: float) -> bool:
    """Whether the vertices [first, last] lie on one circle and turn one way with no corner."""
    if last - first + 1 < ARC_VERTICES:
        return False
    inner = turns[first : last - 1]
    if np.abs(inner).max() > CORNER_RAD or not (np.all(inner > 0.0) or np.all(inner < 0.0)):
        return False
    circle = fit_circle(points[first : last + 1])
    if circle is None:
        return False
    centre, radius = circle
    return bool(np.abs(np.hypot(*(points[first : last + 1] - centre).T) - radius).max() <= tolerance)


def _on_line(points: np.ndarray, first: int, last: int, tolerance: float) -> bool:
    start, chord = points[first], points[last] - points[first]
    length = math.hypot(*chord)
    if length <= SAME_POINT_M:
        return False
    offsets = points[first : last + 1] - start
    across = (offsets[:, 0] * chord[1] - offsets[:, 1] * chord[0]) / length
    along = (offsets @ chord) / length
    return bool(
        np.abs(across).max() <= tolerance and along.min() >= -tolerance and along.max() <= length + tolerance
    )


def _furthest(holds: Callable[[int], bool], start: int, end: int) -> int:
    """The last index the run reaches from `start`, which holds, by doubling steps and then halving them."""
    reached, step = start, 1
    while reached < end:
        ahead = min(reached + step, end)
        if holds(ahead):
            reached, step = ahead, step * 2
        elif step == 1:
            break
        else:
            step = max(1, step // 4)
    return reached


def _exact_arcs(points: np.ndarray, turns: np.ndarray, tolerance: float) -> list[tuple[int, int]]:
    """The runs of vertices on one circle within `tolerance`, found by equal three-point curvatures."""
    if len(points) < ARC_VERTICES:
        return []
    spans = np.hypot(*(points[2:] - points[:-2]).T)
    curvature = 2.0 * np.sin(turns) / np.maximum(spans, 1e-12)
    bent = (np.abs(turns) > 1e-6) & (np.abs(turns) <= CORNER_RAD)
    found: list[tuple[int, int]] = []
    index = 0
    while index < len(curvature):
        if not bent[index]:
            index += 1
            continue
        end = index
        while (
            end + 1 < len(curvature)
            and bent[end + 1]
            and abs(curvature[end + 1] - curvature[index]) <= CURVATURE_RELATIVE * abs(curvature[index])
        ):
            end += 1
        first, last = index, end + 2  # inner vertex k of `turns` is vertex k + 1 of the line
        if _on_arc(points, turns, first, last, tolerance):
            found.append((first, last))
            index = end + 2
        else:
            index += 1
    return found


def _greedy(
    points: np.ndarray, turns: np.ndarray, first: int, last: int, tolerance: float
) -> list[tuple[str, int, int]]:
    """The straights and arcs over the vertices [first, last], each the longest that holds."""

    def arc_end(start: int) -> int:
        seed = start + ARC_VERTICES - 1
        if seed > last or not _on_arc(points, turns, start, seed, tolerance):
            return start
        return _furthest(lambda k: _on_arc(points, turns, start, k, tolerance), seed, last)

    found: list[tuple[str, int, int]] = []
    at = first
    while at < last:
        line = _furthest(lambda k, at=at: _on_line(points, at, k, tolerance), at + 1, last)
        arc = arc_end(at) if line < last else at
        # a flat circle over a straight and the curve's first vertices: the curve after the straight reaches
        # further, so the straight is the better reading
        if arc > line and arc_end(line) <= arc:
            found.append(("arc", at, arc))
        else:
            found.append(("line", at, line))
        at = found[-1][2]
    return found


def _runs(points: np.ndarray, tolerance: float) -> list[tuple[str, int, int]]:
    turns = _turns(points)
    runs: list[tuple[str, int, int]] = []
    at = 0
    for first, last in _exact_arcs(points, turns, min(EXACT_M, tolerance / 20.0)):
        first = max(first, at)
        if last - first + 1 < ARC_VERTICES:
            continue
        if first > at:
            runs.extend(_greedy(points, turns, at, first, tolerance))
        runs.append(("arc", first, last))
        at = last
    if at < len(points) - 1:
        runs.extend(_greedy(points, turns, at, len(points) - 1, tolerance))
    return runs


@dataclass(frozen=True, eq=False)
class _Tangent:
    """A straight between two curves as a point and a direction. `at` is set where two arcs touch there."""

    point: np.ndarray
    direction: np.ndarray
    touch: bool = False


def _line_fit(points: np.ndarray) -> _Tangent:
    chord = points[-1] - points[0]
    if len(points) == 2:
        return _Tangent(points[0], chord / math.hypot(*chord))
    middle = points.mean(axis=0)
    _u, _s, axes = np.linalg.svd(points - middle, full_matrices=False)
    direction = axes[0] if float(axes[0] @ chord) >= 0.0 else -axes[0]
    return _Tangent(middle, direction)


@dataclass(frozen=True, eq=False)
class _Arc:
    centre: np.ndarray
    radius: float
    side: float  # +1 left, -1 right
    start: np.ndarray
    end: np.ndarray
    turn: float  # radians, positive

    def tangent_at(self, point: np.ndarray) -> np.ndarray:
        out = (point - self.centre) / math.hypot(*(point - self.centre))
        return self.side * np.array([-out[1], out[0]])

    def point_at(self, share: float) -> np.ndarray:
        angle = math.atan2(*(self.start - self.centre)[::-1]) + self.side * self.turn * share
        return self.centre + self.radius * np.array([math.cos(angle), math.sin(angle)])


def _arc_of(points: np.ndarray) -> _Arc:
    circle = fit_circle(points)
    assert circle is not None, "a run read as an arc has a circle"
    centre, radius = circle
    side = 1.0 if float(_turns(points).sum()) > 0.0 else -1.0
    angles = np.unwrap(np.arctan2(points[:, 1] - centre[1], points[:, 0] - centre[0]))
    rounded = round(radius, 3)
    if abs(rounded - radius) <= ROUND_RELATIVE * radius:
        radius = rounded
    return _Arc(centre, radius, side, points[0], points[-1], abs(float(angles[-1] - angles[0])))


def _meet(a: _Tangent, b: _Tangent) -> np.ndarray | None:
    cross = float(a.direction[0] * b.direction[1] - a.direction[1] * b.direction[0])
    if abs(cross) < 1e-9:
        return None
    gap = b.point - a.point
    return a.point + a.direction * float((gap[0] * b.direction[1] - gap[1] * b.direction[0]) / cross)


def read_line(points: np.ndarray, tolerance: float) -> LineReading:
    """The elements and the PIs of a drawn line. `tolerance` bounds how far a vertex may lie from its
    element."""
    plan = clean(points)
    origin = plan[0].copy()
    local = plan - origin  # PIs are computed near zero, where a float keeps its precision
    parts: list[_Tangent | _Arc] = []
    elements: list[LineElement] = []
    for kind, first, last in _runs(local, tolerance):
        run = local[first : last + 1]
        if kind == "line":
            parts.append(_line_fit(run))
            elements.append(LineElement("line", first, last, math.hypot(*(run[-1] - run[0]))))
            continue
        arc = _arc_of(run)
        elements.append(
            LineElement(
                "arc",
                first,
                last,
                arc.radius * arc.turn,
                arc.side * arc.radius,
                (float(arc.centre[0] + origin[0]), float(arc.centre[1] + origin[1])),
            )
        )
        pieces = max(1, math.ceil(arc.turn / PART_RAD))
        ends = [arc.start, *(arc.point_at(k / pieces) for k in range(1, pieces)), arc.end]
        parts.extend(
            _Arc(arc.centre, arc.radius, arc.side, ends[k], ends[k + 1], arc.turn / pieces)
            for k in range(pieces)
        )
    pis = [(local[0], None), *_corners(parts), (local[-1], None)]
    return LineReading(
        elements=tuple(elements),
        pis=tuple(PI(float(at[0] + origin[0]), float(at[1] + origin[1]), radius) for at, radius in pis),
        points=plan,
    )


def _corners(parts: list[_Tangent | _Arc]) -> list[tuple[np.ndarray, float | None]]:
    """The inner PIs: one for each arc and one for each corner between two straights."""

    def side_of(index: int, arc: _Arc, point: np.ndarray, other: int) -> _Tangent:
        """The tangent of `arc` at its end `point`: the straight beside it, or the one two arcs share."""
        beside = parts[other] if 0 <= other < len(parts) else None
        if isinstance(beside, _Tangent):
            return beside
        direction = arc.tangent_at(point)
        if isinstance(beside, _Arc):
            direction = direction + beside.tangent_at(point)
            direction = direction / math.hypot(*direction)
        return _Tangent(point, direction, touch=True)

    found: list[tuple[np.ndarray, float | None]] = []
    for index, part in enumerate(parts):
        if isinstance(part, _Arc):
            before = side_of(index, part, part.start, index - 1)
            after = side_of(index, part, part.end, index + 1)
            at = _meet(before, after)
            if at is None:
                continue  # the straights on both sides are one line: the arc turns nothing
            half = 0.5 * math.acos(max(-1.0, min(1.0, float(before.direction @ after.direction))))
            room = [math.hypot(*(at - side.point)) for side in (before, after) if side.touch]
            radius = part.radius
            if room and half > 1e-9:
                radius = min(radius, min(room) / math.tan(half)) * (1.0 - SLACK)
            found.append((at, radius))
        elif index + 1 < len(parts) and isinstance(parts[index + 1], _Tangent):
            at = _meet(part, parts[index + 1])
            if at is not None:
                found.append((at, None))
    return found


def design_from_line(
    *,
    id: str,
    name: str,
    mode: Mode,
    points: np.ndarray,
    tolerance: float,
    end_heights: tuple[float, float],
    station_start: float = 0.0,
    gauge_mm: float = 1435.0,
    base_mm: float = 1500.0,
) -> LineDesign:
    """The design of a drawn line, with a profile between its two end heights. Raises `Infeasible` when the
    PIs cannot be built and a keyed `MessageError` for a line that cannot be read."""
    reading = read_line(points, tolerance)
    common = {
        "id": id,
        "name": name,
        "mode": mode,
        "station_start": station_start,
        "pis": reading.pis,
        "gauge_mm": gauge_mm,
        "base_mm": base_mm,
    }
    end = horizontal_end(AlignmentDesign(vpis=(), **common))
    vpis = (VPI(station_start, end_heights[0]), VPI(end, end_heights[1]))
    design = AlignmentDesign(vpis=vpis, **common)
    evaluation = evaluate_full(design)
    return LineDesign(design, evaluation, reading, _deviation(evaluation, reading.points))


def _deviation(evaluation: Evaluation, points: np.ndarray) -> float:
    """The largest distance of `points` from the axis, in chunks: the projection seeds every point on the
    whole axis."""
    largest = 0.0
    for start in range(0, len(points), PROJECT_CHUNK):
        part = points[start : start + PROJECT_CHUNK]
        stations, _offsets = project_xy(evaluation.alignment, part)
        gap = np.asarray(evaluation.alignment.horizontal.point(stations)) - part
        largest = max(largest, float(np.hypot(*gap.T).max()))
    return largest
