"""The dimension engine (T-216 B, contract B14).

**Kinds** are the names the sheet rows store (`coypu_document.sheet_rows.DIMENSION_KINDS`), and no others:
- `linear_horizontal` and `linear_vertical`: the distance projected on the viewport's paper axes, measured
  in the model;
- `linear_aligned`: the true distance in the view frame;
- `radius`: the radius of the element at a `TrackPoint`'s s, from the kernel's curvature;
- `angle`: three anchors, the vertex first, in degrees;
- `offset`: the perpendicular offset of the second anchor from the first anchor's track, from the kernel's
  projection, as a magnitude;
- `station`: the displayed chainage of a `TrackPoint` (through the design's breaks), a tick across the track
  and a label with a leader.

**Anchors** resolve against the current document through a resolver:
- `plan_resolver`: a `TrackPoint` is the world point of (s, y) on its track's frames, a `WorldPoint` is
  itself;
- `profile_point`: (s − s0, (h − datum)·exaggeration), the design height where h is None;
- `section_point`: (y, h), the track's height at (s, y) where h is None (T-218 A uses it).

An anchor whose track is gone, or whose s lies outside it, draws nothing and gives
`drawing.dimension_anchor_lost {dimension}`. A dimension the kind cannot measure (a radius on a straight, a
station or offset without a track, too few anchors) draws nothing and gives
`drawing.dimension_unmeasurable {dimension}`.

**Values** are model metres in float64; a vertical component is divided by the exaggeration before it is
measured. They are written with `dimension.decimals` and the decimal sign (angles with the angle decimals).
A `text` override replaces the value; `<>` in it stands for the value.

**Geometry** in paper millimetres, on `annotation.dimension` (or `annotation`), every item keyed
`dim:<viewport>:<id>`:
- the dimension line at `offset_mm`, positive to the left of p1→p2, between q_i = p_i + (offset − (p_i −
  p1)·n)·n;
- extension lines from `extension_gap_mm` past each point to `extension_over_mm` beyond the dimension line;
- the style's terminator at both ends: an arrow (a filled triangle pointing at the end), a tick (a 45° stroke)
  or a dot (a filled disc);
- the text centred above the line and turned with it; when it does not fit between the terminators it is
  moved past the second end, with a short leader along the line.

Every segment and text box is an obstacle for the labels: the composer places labels after dimensions.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.annotate.candidates import normalised, point_candidates, reads_along
from coypu_drafting.annotate.common import LABEL_GAP_MM, LABEL_ROLE, Annotation, layer_or_annotation
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import format_chainage, format_number, style_label
from coypu_drafting.model import Anchor, Dimension, DrawingIssue, Fill, Path, Text, TrackPoint, WorldPoint
from coypu_drafting.text import FontMetrics, text_box, text_width
from coypu_drafting.transform import ViewTransform
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy, to_xyz

LAYER: Final = "annotation.dimension"
LINEAR: Final = ("linear_horizontal", "linear_vertical", "linear_aligned")
ANCHORS: Final[Mapping[str, int]] = {
    "linear_horizontal": 2,
    "linear_vertical": 2,
    "linear_aligned": 2,
    "radius": 1,
    "angle": 3,
    "offset": 2,
    "station": 1,
}
"""Each kind and the number of anchors it reads."""
KINDS: Final = frozenset(ANCHORS)
STATION_TOL_M: Final = 1e-9
TEXT_GAP_MM: Final = 0.8
DOT_SIDES: Final = 16
MIN_ARC_MM: Final = 5.0
STATION_TICK_MM: Final = 3.0
STATION_PRIORITY: Final = 15

Resolver = Callable[[Anchor], np.ndarray | None]


@dataclass(frozen=True)
class DimensionValue:
    """What a dimension measures: its value in model metres (degrees for an angle) and its text."""

    value: float
    text: str


def _track_station_ok(alignment: Alignment, s: float) -> bool:
    return alignment.station_start - STATION_TOL_M <= s <= alignment.station_end + STATION_TOL_M


def plan_resolver(tracks: Mapping[str, Alignment]) -> Resolver:
    """The plan's anchors: a `TrackPoint` at (s, y) on its track's frames (E, N), a `WorldPoint` as itself;
    None for a track that is gone or an s outside it."""

    def resolve(anchor: Anchor) -> np.ndarray | None:
        if isinstance(anchor, WorldPoint):
            return np.array([anchor.e, anchor.n], dtype=np.float64)
        alignment = tracks.get(anchor.track_id)
        if alignment is None or not _track_station_ok(alignment, anchor.s):
            return None
        point = to_xyz(alignment, np.array([anchor.s], dtype=np.float64), anchor.y)[0]
        return np.array([point[0], point[1]], dtype=np.float64)

    return resolve


def profile_point(
    alignment: Alignment, s: float, h: float | None, s0: float, datum: float, exaggeration: float
) -> np.ndarray | None:
    """A profile anchor in the profile's frame: (s − s0, (h − datum)·exaggeration), the design height where h
    is None; None for an s outside the track."""
    if not _track_station_ok(alignment, s):
        return None
    height = h if h is not None else float(alignment.vertical.elevation(np.array([s]))[0])
    return np.array([s - s0, (height - datum) * exaggeration], dtype=np.float64)


def section_point(alignment: Alignment, s: float, y: float, h: float | None) -> np.ndarray | None:
    """A cross-section anchor in its cell's frame: (y, h), the track's height at (s, y) where h is None; None
    for an s outside the track."""
    if not _track_station_ok(alignment, s):
        return None
    height = h if h is not None else float(to_xyz(alignment, np.array([s]), y)[0, 2])
    return np.array([y, height], dtype=np.float64)


def dimension_text(value: str, override: str | None) -> str:
    """The text of a dimension: the override with `<>` replaced by the value, or the value."""
    if override is None:
        return value
    return override.replace("<>", value)


def _unit(vector: np.ndarray) -> np.ndarray:
    length = math.hypot(float(vector[0]), float(vector[1]))
    return vector / length if length > 0.0 else np.array([1.0, 0.0])


def _left(vector: np.ndarray) -> np.ndarray:
    return np.array([-vector[1], vector[0]])


class _Builder:
    """The paper items of one dimension, its obstacles and its issues."""

    def __init__(
        self,
        dimension: Dimension,
        style: DrawingStyle,
        metrics: FontMetrics,
        viewport_id: str,
    ) -> None:
        self.dimension = dimension
        self.style = style
        self.metrics = metrics
        self.layer = layer_or_annotation(style, LAYER)
        self.key = f"dim:{viewport_id}:{dimension.id}"
        self.viewport_id = viewport_id
        self.items: list[Path | Text] = []
        self.obstacles: list[np.ndarray] = []

    def line(self, start: np.ndarray, end: np.ndarray) -> None:
        points = np.array([start, end], dtype=np.float64)
        self.items.append(Path(points=points, closed=False, layer=self.layer, key=self.key))
        self.obstacles.append(points)

    def polygon(self, points: np.ndarray, filled: bool) -> None:
        colour = self.style.layer(self.layer).pen.colour
        fill = Fill("solid", colour) if filled else None
        self.items.append(Path(points=points, closed=True, layer=self.layer, fill=fill, key=self.key))
        self.obstacles.append(points)

    def terminator(self, end: np.ndarray, inward: np.ndarray) -> None:
        spec = self.style.dimension
        size = spec.terminator_size_mm
        if spec.terminator == "arrow":
            base = end + size * inward
            side = _left(inward) * size / 6.0
            self.polygon(np.array([end, base + side, base - side]), True)
        elif spec.terminator == "tick":
            slash = (inward + _left(inward)) / math.sqrt(2.0) * size / 2.0
            self.line(end - slash, end + slash)
        else:
            radius = size / 4.0
            angles = np.linspace(0.0, 2.0 * math.pi, DOT_SIDES, endpoint=False)
            self.polygon(end + radius * np.column_stack([np.cos(angles), np.sin(angles)]), True)

    def text(self, value: str, anchor: np.ndarray, rotation: float, justify: str) -> Text:
        role = self.style.text_roles[self.style.dimension.text_role]
        item = Text(
            text=value,
            anchor=(float(anchor[0]), float(anchor[1])),
            height_mm=role.height_mm,
            rotation_rad=float(rotation),
            justify=justify,
            role=self.style.dimension.text_role,
            face=role.face,
            layer=self.layer,
            key=self.key,
        )
        self.items.append(item)
        self.obstacles.append(np.array(text_box(item, self.metrics), dtype=np.float64))
        return item

    def width(self, value: str) -> float:
        role = self.style.text_roles[self.style.dimension.text_role]
        return text_width(self.metrics, value, role.height_mm, role.face)

    def linear(self, p1: np.ndarray, p2: np.ndarray, axis: np.ndarray, offset: float, value: str) -> None:
        """A linear dimension between paper points along `axis`, its line `offset` to the left."""
        spec = self.style.dimension
        u = _unit(axis)
        if float((p2 - p1) @ u) < 0.0:
            u = -u
        n = _left(u)
        q1 = p1 + offset * n
        q2 = p2 + (offset - float((p2 - p1) @ n)) * n
        for p, q in ((p1, q1), (p2, q2)):
            reach = float((q - p) @ n)
            if abs(reach) <= spec.extension_gap_mm:
                continue
            sign = 1.0 if reach > 0.0 else -1.0
            self.line(p + sign * spec.extension_gap_mm * n, q + sign * spec.extension_over_mm * n)
        self.line(q1, q2)
        length = math.hypot(*(q2 - q1))
        inside = self.width(value) + 2.0 * spec.terminator_size_mm <= length
        self.terminator(q1, u if inside else -u)
        self.terminator(q2, -u if inside else u)
        angle = math.atan2(u[1], u[0])
        rotation = normalised(angle)
        up = np.array([-math.sin(rotation), math.cos(rotation)])
        if inside:
            self.text(value, (q1 + q2) / 2.0 + TEXT_GAP_MM * up, rotation, "bc")
            return
        reach = spec.terminator_size_mm + LABEL_GAP_MM
        end = q2 + reach * u
        self.line(q2, end)
        start = end + TEXT_GAP_MM * u
        self.text(value, start, rotation, "ml" if reads_along(angle) else "mr")


class DimensionEngine:
    """Measures and draws the dimensions of a viewport. `resolve` maps anchors to the view's model frame;
    `to_paper` maps that frame to paper; `rotation` is the view's θ (paper axes in the model);
    `exaggeration` divides a vertical component before it is measured. `tracks` and `breaks` serve the kinds
    that read a track (radius, offset, station)."""

    def __init__(
        self,
        transform: ViewTransform,
        style: DrawingStyle,
        metrics: FontMetrics,
        viewport_id: str,
        resolve: Resolver,
        *,
        tracks: Mapping[str, Alignment] | None = None,
        breaks: Mapping[str, Sequence[ChainageBreak]] | None = None,
        exaggeration: float = 1.0,
    ) -> None:
        self.transform = transform
        self.style = style
        self.metrics = metrics
        self.viewport_id = viewport_id
        self.resolve = resolve
        self.tracks = tracks or {}
        self.breaks = breaks or {}
        self.exaggeration = exaggeration

    def _model(self, vector: np.ndarray) -> np.ndarray:
        return np.array([vector[0], vector[1] / self.exaggeration], dtype=np.float64)

    def _paper_axes(self) -> tuple[np.ndarray, np.ndarray]:
        theta = self.transform.rotation
        return np.array([math.cos(theta), -math.sin(theta)]), np.array([math.sin(theta), math.cos(theta)])

    def _format(self, value: float, decimals: int | None = None) -> str:
        places = self.style.dimension.decimals if decimals is None else decimals
        return format_number(value, places, self.style.number_formats)

    def measure(self, dimension: Dimension) -> DimensionValue | str:
        """The value of a dimension, or the issue key that stops it."""
        kind = dimension.kind
        if kind not in KINDS or len(dimension.points) < ANCHORS[kind]:
            return "drawing.dimension_unmeasurable"
        points = [self.resolve(anchor) for anchor in dimension.points[: ANCHORS[kind]]]
        if any(point is None for point in points):
            return "drawing.dimension_anchor_lost"
        model = [point for point in points if point is not None]
        if kind in LINEAR:
            delta = self._model(model[1] - model[0])
            if kind == "linear_aligned":
                value = math.hypot(*delta)
            else:
                along_x, along_y = self._paper_axes()
                value = abs(float(delta @ (along_x if kind == "linear_horizontal" else along_y)))
            return DimensionValue(value, self._format(value))
        if kind == "angle":
            first = self._model(model[1] - model[0])
            second = self._model(model[2] - model[0])
            cos = float(first @ second)
            sin = float(first[0] * second[1] - first[1] * second[0])
            value = abs(math.degrees(math.atan2(sin, cos)))
            text = self._format(value, self.style.number_formats.angle_decimals)
            return DimensionValue(
                value,
                style_label(
                    self.style.labels, "label.dimension_angle", {"value": text}, self.style.number_formats
                ),
            )
        anchor = dimension.points[0]
        if not isinstance(anchor, TrackPoint) or anchor.track_id not in self.tracks:
            return "drawing.dimension_unmeasurable"
        alignment = self.tracks[anchor.track_id]
        if kind == "radius":
            curvature = float(alignment.horizontal.curvature(np.array([anchor.s]))[0])
            if curvature == 0.0:
                return "drawing.dimension_unmeasurable"
            value = 1.0 / abs(curvature)
            text = style_label(
                self.style.labels,
                "label.dimension_radius",
                {"value": self._format(value)},
                self.style.number_formats,
            )
            return DimensionValue(value, text)
        if kind == "offset":
            _s, y = project_xy(alignment, model[1][None, :])
            value = abs(float(y[0]))
            return DimensionValue(value, self._format(value))
        shown = displayed_station(self.breaks.get(anchor.track_id, ()), anchor.s)
        return DimensionValue(shown, format_chainage(shown, self.style.number_formats))

    def annotate(self, dimensions: Sequence[Dimension]) -> Annotation:
        """The items, obstacles, label requests and issues of a viewport's dimensions, in id order."""
        items: list[Path | Text] = []
        obstacles: list[np.ndarray] = []
        requests: list[LabelRequest] = []
        issues: list[DrawingIssue] = []
        for dimension in sorted(dimensions, key=lambda item: item.id):
            measured = self.measure(dimension)
            if isinstance(measured, str):
                issues.append(DrawingIssue(measured, {"dimension": dimension.id}, self.viewport_id))
                continue
            builder = _Builder(dimension, self.style, self.metrics, self.viewport_id)
            text = dimension_text(measured.text, dimension.text)
            request = self._draw(builder, dimension, text)
            items.extend(builder.items)
            obstacles.extend(builder.obstacles)
            if request is not None:
                requests.append(request)
        return Annotation(
            paper_items=tuple(items),
            label_requests=tuple(requests),
            obstacles=tuple(obstacles),
            issues=tuple(issues),
        )

    def _paper(self, anchor: Anchor) -> np.ndarray:
        point = self.resolve(anchor)
        assert point is not None
        return self.transform.to_paper(point)

    def _draw(self, builder: _Builder, dimension: Dimension, text: str) -> LabelRequest | None:
        kind = dimension.kind
        offset = dimension.offset_mm
        if kind in LINEAR:
            p1, p2 = self._paper(dimension.points[0]), self._paper(dimension.points[1])
            axis = {"linear_horizontal": np.array([1.0, 0.0]), "linear_vertical": np.array([0.0, 1.0])}.get(
                kind, p2 - p1
            )
            builder.linear(p1, p2, axis, offset, text)
            return None
        if kind == "offset":
            track = dimension.points[0]
            assert isinstance(track, TrackPoint)
            alignment = self.tracks[track.track_id]
            far = self.resolve(dimension.points[1])
            assert far is not None
            s, _y = project_xy(alignment, far[None, :])
            foot = np.asarray(alignment.horizontal.point(s), dtype=np.float64)[0]
            p1, p2 = self.transform.to_paper(foot), self.transform.to_paper(far)
            builder.linear(p1, p2, p2 - p1, offset, text)
            return None
        if kind == "angle":
            self._angle(builder, dimension, offset, text)
            return None
        if kind == "radius":
            self._radius(builder, dimension, offset, text)
            return None
        return self._station(builder, dimension, text)

    def _angle(self, builder: _Builder, dimension: Dimension, offset: float, text: str) -> None:
        vertex, first, second = (self._paper(anchor) for anchor in dimension.points[:3])
        radius = max(abs(offset), MIN_ARC_MM)
        a0 = math.atan2(*(first - vertex)[::-1])
        a1 = math.atan2(*(second - vertex)[::-1])
        sweep = math.remainder(a1 - a0, 2.0 * math.pi)
        count = max(int(abs(sweep) / math.radians(5.0)), 2)
        angles = a0 + np.linspace(0.0, sweep, count + 1)
        arc = vertex + radius * np.column_stack([np.cos(angles), np.sin(angles)])
        for start, end in zip(arc[:-1], arc[1:], strict=True):
            builder.line(start, end)
        middle = a0 + sweep / 2.0
        direction = np.array([math.cos(middle), math.sin(middle)])
        anchor = vertex + (radius + TEXT_GAP_MM) * direction
        builder.text(text, anchor, normalised(middle + math.pi / 2.0), "bc")

    def _radius(self, builder: _Builder, dimension: Dimension, offset: float, text: str) -> None:
        anchor = dimension.points[0]
        assert isinstance(anchor, TrackPoint)
        alignment = self.tracks[anchor.track_id]
        stations = np.array([anchor.s])
        heading = float(alignment.horizontal.heading(stations)[0])
        curvature = float(alignment.horizontal.curvature(stations)[0])
        inward_model = math.copysign(1.0, curvature) * np.array([-math.sin(heading), math.cos(heading)])
        model = self.resolve(anchor)
        assert model is not None
        point = self.transform.to_paper(model)
        tip = self.transform.to_paper(model + inward_model)
        inward = _unit(tip - point)
        length = max(abs(offset), MIN_ARC_MM)
        end = point + length * inward
        builder.line(point, end)
        builder.terminator(point, inward)
        angle = math.atan2(inward[1], inward[0])
        rotation = normalised(angle)
        up = np.array([-math.sin(rotation), math.cos(rotation)])
        builder.text(text, (point + end) / 2.0 + TEXT_GAP_MM * up, rotation, "bc")

    def _station(self, builder: _Builder, dimension: Dimension, text: str) -> LabelRequest:
        anchor = dimension.points[0]
        assert isinstance(anchor, TrackPoint)
        alignment = self.tracks[anchor.track_id]
        stations = np.array([anchor.s])
        heading = float(alignment.horizontal.heading(stations)[0])
        centre_model = np.asarray(alignment.horizontal.point(stations), dtype=np.float64)[0]
        centre = self.transform.to_paper(centre_model)
        normal = _unit(
            self.transform.to_paper(centre_model + np.array([-math.sin(heading), math.cos(heading)])) - centre
        )
        half = STATION_TICK_MM / 2.0
        builder.line(centre - half * normal, centre + half * normal)
        role = self.style.text_roles[LABEL_ROLE]
        point = (float(centre[0]), float(centre[1]))
        return LabelRequest(
            key=builder.key,
            viewport_id=self.viewport_id,
            text=text,
            role=LABEL_ROLE,
            face=role.face,
            anchor=point,
            candidates=point_candidates(point, half + LABEL_GAP_MM),
            priority=STATION_PRIORITY,
            leader=True,
        )
