"""Label placement, rule based and deterministic (ADR 0023 §6; T-215 A contract A11, completed by T-216 B
contract B8).

A label has candidate positions in priority order. Requests are taken in `(priority, key)` order, and each
takes the first candidate whose box lies inside its viewport's frame and overlaps nothing it must avoid:
- the boxes of the labels placed before it;
- the sheet's obstacles: symbols (markers, the north arrow, the scale bar), dimensions, the title block and
  the revision table;
- the protected paths of its own viewport (paths on `protect` layers, mapped to paper), as segments;
- the frames of the other viewports.

A request with `leader` and no free candidate then tries 3, 6 and 9 mm from its anchor in the eight
directions. A leader runs from the anchor (or from the candidate's `leader_from`) to the box's nearest corner,
and is drawn whenever that corner is more than `LEADER_MIN_MM` from where it starts. The leader crosses no
protected path and no box: a path that passes through the anchor itself, and an obstacle that holds the anchor
(an object's own symbol), are not counted as crossed; a box placed later avoids the leaders placed before it.
A request with no free position is reported as unplaced; a hidden request is counted as hidden and never
placed.

The lines of the sheet's marks (T-294: a cloud, a callout's shape, the leaders of callouts and notes) are
avoided too, by the box and by the leader. A request that is free nowhere clear of them takes the position it
would have without them, and the placement reports `drawing.label_crosses_mark` for it: a mark is set over a
drawing that is finished, so it never takes a label off the sheet.

A label override (T-221 B) wins. Its `offset_mm` runs from the anchor to the text's baseline start (justified
`bl`, the point a composed `Text` gives as its origin), whatever the request's own candidates justify. The
overridden requests are placed first, each exactly where its override puts it, and the other labels avoid
them. One that overlaps something it would otherwise avoid stays where it is, and the placement reports
`drawing.label_override_overlaps` for it.

Every overlap is the separating-axis test on the rotated shapes, and a uniform grid of `CELL_MM` cells keeps
the tests local. Keys are unique on a sheet: a duplicate is a programming error and asserts.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_drafting.annotate.candidates import Candidate, leader_candidates
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import DrawingIssue, LabelOverride, Text, UnplacedLabel, ViewportFrame
from coypu_drafting.text import LABEL_ALLOWANCE_MM, FontMetrics, text_width

OVERLAP_EPSILON: Final = 1e-9
INSIDE_EPSILON: Final = 1e-9
LABEL_LAYER: Final = "annotation"
CELL_MM: Final = 10.0
"""The cell of the grid that serves the overlap tests, in paper millimetres."""
LEADER_DISTANCES_MM: Final = (3.0, 6.0, 9.0)
LEADER_MIN_MM: Final = 2.5
"""A leader is drawn when the box's nearest corner is farther than this from the anchor."""
LEADER_START_MM: Final = 0.05
"""A leader is tested from this far along it: a protected path through the anchor is not crossed."""

Point = tuple[float, float]


@dataclass(frozen=True)
class LabelRequest:
    """A label to place: its key, viewport, text and role, its anchor in paper millimetres and its candidates.

    `hidden` is set by a label override (T-221 B); a hidden request is counted and never placed. `overridden`
    is set by an offset override: the request's one candidate is placed as it is, free or not.
    """

    key: str
    viewport_id: str
    text: str
    role: str
    face: str
    anchor: tuple[float, float]
    candidates: tuple[Candidate, ...]
    priority: float = 0
    leader: bool = False
    hidden: bool = False
    overridden: bool = False


@dataclass(frozen=True)
class Placement:
    """The placed texts, the leaders as (anchor, box corner, key), the unplaced labels, the hidden keys and
    the issues (an overridden label that overlaps, a label that crosses a mark)."""

    texts: tuple[Text, ...]
    leaders: tuple[tuple[tuple[float, float], tuple[float, float], str], ...]
    unplaced: tuple[UnplacedLabel, ...]
    hidden: tuple[str, ...]
    issues: tuple[DrawingIssue, ...] = ()


def apply_overrides(
    requests: Sequence[LabelRequest], overrides: Mapping[str, LabelOverride]
) -> tuple[LabelRequest, ...]:
    """The requests with their viewport's label overrides: a hidden one is hidden, and an offset one is placed
    with its baseline start at the anchor plus the offset, in the override's rotation; an override without one
    keeps the rotation of the label's first own position (F393)."""
    adjusted: list[LabelRequest] = []
    for request in requests:
        override = overrides.get(request.key)
        if override is None:
            adjusted.append(request)
        elif override.hidden:
            adjusted.append(replace(request, hidden=True))
        elif override.offset_mm is not None:
            rotation = override.rotation_rad
            if rotation is None:
                rotation = request.candidates[0].rotation_rad if request.candidates else 0.0
            candidate = Candidate(offset_mm=override.offset_mm, rotation_rad=rotation, justify="bl")
            adjusted.append(replace(request, candidates=(candidate,), overridden=True))
        else:
            adjusted.append(request)
    return tuple(adjusted)


# --- shapes and the separating-axis test ---------------------------------------------------------------


class Shape:
    """A convex polygon, or a segment when it has two points: its points, the axes of the separating-axis test
    (the unit normals of its edges; a segment's normal and direction) and its bounding box."""

    __slots__ = ("axes", "bbox", "points")

    def __init__(self, points: Sequence[Point]) -> None:
        self.points: tuple[Point, ...] = tuple((float(x), float(y)) for x, y in points)
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self.axes = _axes_of(self.points)


def _axes_of(points: tuple[Point, ...]) -> tuple[Point, ...]:
    count = len(points)
    if count == 2:
        dx, dy = points[1][0] - points[0][0], points[1][1] - points[0][1]
        length = math.hypot(dx, dy)
        if length == 0.0:
            return ()
        ux, uy = dx / length, dy / length
        return ((-uy, ux), (ux, uy))
    axes: list[Point] = []
    for index in range(count):
        x0, y0 = points[index]
        x1, y1 = points[(index + 1) % count]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length > 0.0:
            axes.append((-dy / length, dx / length))
    return tuple(axes)


def _projection(points: tuple[Point, ...], axis: Point) -> tuple[float, float]:
    ux, uy = axis
    values = [x * ux + y * uy for x, y in points]
    return min(values), max(values)


def shapes_overlap(first: Shape, second: Shape, epsilon: float = OVERLAP_EPSILON) -> bool:
    """True when two convex shapes share an area deeper than `epsilon`. The bounding boxes are tried first
    (their axes separate too), then every axis of both shapes."""
    ax0, ay0, ax1, ay1 = first.bbox
    bx0, by0, bx1, by1 = second.bbox
    if min(ax1 - bx0, bx1 - ax0) <= epsilon or min(ay1 - by0, by1 - ay0) <= epsilon:
        return False
    for axis in first.axes + second.axes:
        a_low, a_high = _projection(first.points, axis)
        b_low, b_high = _projection(second.points, axis)
        if min(a_high - b_low, b_high - a_low) <= epsilon:
            return False
    return True


def overlaps(first: np.ndarray, second: np.ndarray, epsilon: float = OVERLAP_EPSILON) -> bool:
    """True when two convex polygons (or segments) share an area deeper than `epsilon`, by the separating
    axis test on their own edges."""
    return shapes_overlap(Shape(np.asarray(first)), Shape(np.asarray(second)), epsilon)


def inside(box: np.ndarray, rect: tuple[float, float, float, float], epsilon: float = INSIDE_EPSILON) -> bool:
    x, y, width, height = rect
    return bool(
        np.all(box[:, 0] >= x - epsilon)
        and np.all(box[:, 0] <= x + width + epsilon)
        and np.all(box[:, 1] >= y - epsilon)
        and np.all(box[:, 1] <= y + height + epsilon)
    )


def _inside_points(points: Sequence[Point], rect: tuple[float, float, float, float]) -> bool:
    x, y, width, height = rect
    return all(
        x - INSIDE_EPSILON <= px <= x + width + INSIDE_EPSILON
        and y - INSIDE_EPSILON <= py <= y + height + INSIDE_EPSILON
        for px, py in points
    )


def _contains(shape: Shape, point: Point) -> bool:
    """Whether a convex polygon holds a point (on its edge counts); a segment holds none."""
    if len(shape.points) < 3:
        return False
    sign = 0.0
    count = len(shape.points)
    for index in range(count):
        x0, y0 = shape.points[index]
        x1, y1 = shape.points[(index + 1) % count]
        cross = (x1 - x0) * (point[1] - y0) - (y1 - y0) * (point[0] - x0)
        if abs(cross) <= OVERLAP_EPSILON:
            continue
        if sign == 0.0:
            sign = cross
        elif (cross > 0.0) != (sign > 0.0):
            return False
    return True


class Grid:
    """A uniform grid of `cell` millimetre cells over shapes: a query gives the shapes whose bounding boxes
    meet the cells of a box, each once, in the order they were added."""

    def __init__(self, cell: float = CELL_MM) -> None:
        self.cell = cell
        self.shapes: list[Shape] = []
        self._cells: dict[tuple[int, int], list[int]] = {}

    def _span(self, bbox: tuple[float, float, float, float]) -> Iterator[tuple[int, int]]:
        x0, y0, x1, y1 = bbox
        for i in range(math.floor(x0 / self.cell), math.floor(x1 / self.cell) + 1):
            for j in range(math.floor(y0 / self.cell), math.floor(y1 / self.cell) + 1):
                yield (i, j)

    def add(self, shape: Shape) -> None:
        index = len(self.shapes)
        self.shapes.append(shape)
        for cell in self._span(shape.bbox):
            self._cells.setdefault(cell, []).append(index)

    def near(self, bbox: tuple[float, float, float, float]) -> list[Shape]:
        found: set[int] = set()
        for cell in self._span(bbox):
            found.update(self._cells.get(cell, ()))
        return [self.shapes[index] for index in sorted(found)]

    def hits(self, shape: Shape) -> bool:
        return any(shapes_overlap(shape, other) for other in self.near(shape.bbox))


def segments_of(polyline: np.ndarray, closed: bool = False) -> list[Shape]:
    """The segments of a paper polyline as shapes; a closed one includes its closing segment."""
    points = np.asarray(polyline, dtype=np.float64)
    if closed and len(points) > 2:
        points = np.vstack([points, points[:1]])
    out: list[Shape] = []
    for start, end in zip(points[:-1], points[1:], strict=True):
        if start[0] != end[0] or start[1] != end[1]:
            out.append(Shape((start, end)))
    return out


# --- placement ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Measure:
    width: float
    height: float
    depth: float
    top: float


def _measure(request: LabelRequest, metrics: FontMetrics, style: DrawingStyle) -> _Measure:
    height = style.text_roles[request.role].height_mm
    face = metrics.faces[request.face]
    width = text_width(metrics, request.text, height, request.face)
    depth = height * (-face.descender) / face.cap_height
    return _Measure(width, height, depth, height + LABEL_ALLOWANCE_MM)


def _box_points(measure: _Measure, anchor: Point, rotation: float, justify: str) -> tuple[Point, ...]:
    """The corners of a text's box, computed as `text_origin` and `text_box` compute them."""
    fraction_y = {"b": 0.0, "m": 0.5, "t": 1.0}[justify[0]]
    fraction_x = {"l": 0.0, "c": 0.5, "r": 1.0}[justify[1]]
    offset_x = fraction_x * measure.width
    offset_y = fraction_y * measure.height
    cos, sin = math.cos(rotation), math.sin(rotation)
    origin_x = anchor[0] - (cos * offset_x - sin * offset_y)
    origin_y = anchor[1] - (sin * offset_x + cos * offset_y)
    corners = ((0.0, -measure.depth), (measure.width, -measure.depth), (measure.width, measure.top))
    corners += ((0.0, measure.top),)
    return tuple((origin_x + cos * x - sin * y, origin_y + sin * x + cos * y) for x, y in corners)


def _text(request: LabelRequest, candidate: Candidate, height: float) -> Text:
    anchor = (
        float(request.anchor[0] + candidate.offset_mm[0]),
        float(request.anchor[1] + candidate.offset_mm[1]),
    )
    return Text(
        text=request.text,
        anchor=anchor,
        height_mm=height,
        rotation_rad=float(candidate.rotation_rad),
        justify=candidate.justify,
        role=request.role,
        face=request.face,
        layer=LABEL_LAYER,
        key=request.key,
        label_anchor=(float(request.anchor[0]), float(request.anchor[1])),
    )


def _nearest_corner(points: tuple[Point, ...], anchor: Point) -> Point:
    return min(points, key=lambda p: (math.hypot(p[0] - anchor[0], p[1] - anchor[1]), p))


class _Scene:
    """What labels avoid: the placed boxes, the sheet's obstacles, each viewport's protected segments, each
    viewport's blocked areas (the other frames), and the segments of the sheet's marks, which only a test with
    `marks` sees."""

    def __init__(
        self,
        obstacles: Sequence[np.ndarray],
        protected: Mapping[str, Sequence[np.ndarray]],
        blocked: Mapping[str, Sequence[np.ndarray]],
        marks: Sequence[np.ndarray] = (),
    ) -> None:
        self.placed = Grid()
        self.leaders = Grid()
        self.obstacles = Grid()
        for polygon in obstacles:
            points = np.asarray(polygon, dtype=np.float64)
            if len(points) >= 2:
                self.obstacles.add(Shape(points))
        self.protected: dict[str, Grid] = {}
        for viewport_id in sorted(protected):
            grid = Grid()
            for line in protected[viewport_id]:
                for segment in segments_of(np.asarray(line, dtype=np.float64)):
                    grid.add(segment)
            self.protected[viewport_id] = grid
        self.blocked = {
            viewport_id: [Shape(np.asarray(polygon, dtype=np.float64)) for polygon in blocked[viewport_id]]
            for viewport_id in sorted(blocked)
        }
        self.marks = Grid()
        for line in marks:
            for segment in segments_of(line):
                self.marks.add(segment)

    def box_free(self, box: Shape, viewport_id: str, marks: bool = True) -> bool:
        if marks and self.marks.hits(box):
            return False
        if self.placed.hits(box) or self.leaders.hits(box) or self.obstacles.hits(box):
            return False
        grid = self.protected.get(viewport_id)
        if grid is not None and grid.hits(box):
            return False
        return not any(shapes_overlap(box, area) for area in self.blocked.get(viewport_id, ()))

    def leader_free(
        self, anchor: Point, corner: Point, own: Shape, viewport_id: str, marks: bool = True
    ) -> bool:
        length = math.hypot(corner[0] - anchor[0], corner[1] - anchor[1])
        if length <= LEADER_START_MM:
            return True
        t = LEADER_START_MM / length
        start = (anchor[0] + t * (corner[0] - anchor[0]), anchor[1] + t * (corner[1] - anchor[1]))
        leader = Shape((start, corner))
        if marks and self.marks.hits(leader):
            return False
        for grid in (self.placed, self.obstacles):
            for other in grid.near(leader.bbox):
                if other is own or _contains(other, anchor):
                    continue
                if shapes_overlap(leader, other):
                    return False
        grid = self.protected.get(viewport_id)
        return grid is None or not grid.hits(leader)


def _try(
    request: LabelRequest,
    candidate: Candidate,
    measure: _Measure,
    rect: tuple[float, float, float, float],
    scene: _Scene,
    anchor_inside: bool,
    marks: bool,
) -> tuple[Shape, Point | None] | None:
    """The box of a candidate and its leader's corner (None: no leader); None as a whole when the candidate
    is not free. `marks` says whether the sheet's marks are avoided."""
    anchor = (request.anchor[0] + candidate.offset_mm[0], request.anchor[1] + candidate.offset_mm[1])
    points = _box_points(measure, anchor, candidate.rotation_rad, candidate.justify)
    if not _inside_points(points, rect):
        return None
    box = Shape(points)
    if not scene.box_free(box, request.viewport_id, marks):
        return None
    corner: Point | None = None
    if request.leader or candidate.leader:
        start = _leader_start(request, candidate)
        nearest = _nearest_corner(points, start)
        if math.hypot(nearest[0] - start[0], nearest[1] - start[1]) > LEADER_MIN_MM:
            if not anchor_inside or not scene.leader_free(start, nearest, box, request.viewport_id, marks):
                return None
            corner = nearest
    return box, corner


def _leader_start(request: LabelRequest, candidate: Candidate) -> Point:
    """Where a candidate's leader starts: the request's anchor, or the candidate's own `leader_from`."""
    if candidate.leader_from is None:
        return request.anchor
    return (request.anchor[0] + candidate.leader_from[0], request.anchor[1] + candidate.leader_from[1])


def place_labels(
    requests: Sequence[LabelRequest],
    obstacles: Sequence[np.ndarray],
    frames: Mapping[str, ViewportFrame],
    metrics: FontMetrics,
    style: DrawingStyle,
    *,
    protected: Mapping[str, Sequence[np.ndarray]] | None = None,
    blocked: Mapping[str, Sequence[np.ndarray]] | None = None,
    marks: Sequence[np.ndarray] = (),
) -> Placement:
    """Place the labels of a sheet (contracts A11 and B8). `obstacles` are convex polygons or segments every
    label avoids; `protected` gives each viewport's protected polylines and `blocked` the areas its labels
    avoid (the other viewports' frames), both in paper millimetres. `marks` are the polylines of the sheet's
    marks, avoided where there is room (T-294). `style` gives each role's cap height."""
    keys = [request.key for request in requests]
    assert len(set(keys)) == len(keys), "label keys are unique on a sheet"
    scene = _Scene(obstacles, protected or {}, blocked or {}, marks)
    texts: list[Text] = []
    leaders: list[tuple[tuple[float, float], tuple[float, float], str]] = []
    unplaced: list[UnplacedLabel] = []
    hidden: list[str] = []
    issues: list[DrawingIssue] = []
    for request in sorted(requests, key=lambda item: (not item.overridden, item.priority, item.key)):
        if request.hidden:
            hidden.append(request.key)
            continue
        measure = _measure(request, metrics, style)
        rect = frames[request.viewport_id].rect
        anchor_inside = _inside_points((request.anchor,), rect)
        if request.overridden:
            _place_overridden(request, measure, scene, anchor_inside, texts, leaders, issues)
            continue
        tried = list(request.candidates)
        if request.leader and anchor_inside:
            tried += [
                candidate for distance in LEADER_DISTANCES_MM for candidate in leader_candidates(distance)
            ]
        chosen: tuple[Candidate, Shape, Point | None] | None = None
        for avoid_marks in (True, False) if scene.marks.shapes else (True,):
            for candidate in tried:
                found = _try(request, candidate, measure, rect, scene, anchor_inside, avoid_marks)
                if found is not None:
                    chosen = (candidate, *found)
                    break
            if chosen is not None:
                break
        if chosen is None:
            unplaced.append(
                UnplacedLabel(key=request.key, viewport_id=request.viewport_id, text=request.text)
            )
            continue
        if not avoid_marks:
            issues.append(
                DrawingIssue(
                    "drawing.label_crosses_mark",
                    {"text": request.text, "viewport": request.viewport_id},
                    request.viewport_id,
                )
            )
        candidate, box, corner = chosen
        scene.placed.add(box)
        texts.append(_text(request, candidate, measure.height))
        if corner is not None:
            start = _leader_start(request, candidate)
            leaders.append(((float(start[0]), float(start[1])), corner, request.key))
            scene.leaders.add(Shape((start, corner)))
    return Placement(
        texts=tuple(texts),
        leaders=tuple(leaders),
        unplaced=tuple(unplaced),
        hidden=tuple(hidden),
        issues=tuple(issues),
    )


def _place_overridden(
    request: LabelRequest,
    measure: _Measure,
    scene: _Scene,
    anchor_inside: bool,
    texts: list[Text],
    leaders: list[tuple[tuple[float, float], tuple[float, float], str]],
    issues: list[DrawingIssue],
) -> None:
    """Places an overridden request at its one candidate, free or not; one that overlaps what a label avoids
    gives `drawing.label_override_overlaps`. Its leader, when it asks for one, is drawn unchecked."""
    candidate = request.candidates[0]
    anchor = (request.anchor[0] + candidate.offset_mm[0], request.anchor[1] + candidate.offset_mm[1])
    points = _box_points(measure, anchor, candidate.rotation_rad, candidate.justify)
    box = Shape(points)
    if not scene.box_free(box, request.viewport_id):
        issues.append(
            DrawingIssue(
                "drawing.label_override_overlaps",
                {"text": request.text, "viewport": request.viewport_id},
                request.viewport_id,
            )
        )
    scene.placed.add(box)
    texts.append(_text(request, candidate, measure.height))
    if request.leader and anchor_inside:
        start = _leader_start(request, candidate)
        corner = _nearest_corner(points, start)
        if math.hypot(corner[0] - start[0], corner[1] - start[1]) > LEADER_MIN_MM:
            leaders.append(((float(start[0]), float(start[1])), corner, request.key))
            scene.leaders.add(Shape((start, corner)))
