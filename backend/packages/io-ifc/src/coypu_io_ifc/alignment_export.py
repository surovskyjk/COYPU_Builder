"""The IFC 4.3 alignment of a track design (ADR 0024 §7, T-223 Part A, contracts 1 to 3).

`horizontal_specs`, `vertical_specs`, `cant_specs` and `referent_specs` give, from a kernel alignment, the
business-logic parameters of every layout segment and of every stationing referent. `horizontal_element`
rebuilds the kernel element of a horizontal spec, which validation reads for its end point. `write_alignment`
creates the IFC objects of one design: the `IfcAlignment` with its layouts and their segments, the 2D and 3D
curves the segments are placed on, the `STATION` referents, and the `COYPU_Design` property that records a
vertical curve's kind.

The geometry is the mapping of ifcopenshell 0.8.5's alignment API: `ifcopenshell/api/alignment/` in its
`_map_alignment_horizontal_segment.py` (`_map_line`, `_map_circular_arc`, `_map_clothoid`, `_map_cubic`,
`_map_bloss_curve`), `_map_alignment_vertical_segment.py` (`_map_constant_gradient`, `_map_parabolic_arc`) and
`_map_alignment_cant_segment.py` (`_map_constant_cant`, `_map_linear_transition`, `_map_bloss_curve`),
reproduced here with our GlobalIds and nesting. The public `create` and `create_layout_segment` are not used:
they create a stationing referent for every segment start and random GlobalIds, which the contract does not
allow (ifc-mapping.md, Decisions).

No layout segment is shorter than `MIN_SEGMENT_M` but the zero-length one at the end (T-265): a shorter
horizontal or vertical segment, such as the grade left when the last VPI stands a micrometre before the
alignment's end, is merged into the segment before it (into the one after it when it comes first), and the end
segment follows the merged one. `merged_segments` counts them for the export's note.

Everything is in model coordinates (ADR 0024 §2). Stations are absolute metres; `StartDistAlong` is the
distance along the horizontal from the alignment's start, so a chainage break does not move it.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

import numpy as np

from coypu_io_ifc import spatial
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.view import BreakInfo, EntityInfo
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.bloss import BlossCurve
from coypu_kernel.geometry.cant import CantProfile, RampShape, RotationPivot
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.cubic_parabola import CubicParabola, projected_length_from_arc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment

STRAIGHT_EPS: Final = 1e-12
"""Below this |curvature| (1/m) an element is a straight, and its radius is 0 in IFC."""
ZERO_LENGTH_EPS: Final = 1e-9
"""A straight shorter than this (m) between two curves is not written."""
MIN_SEGMENT_M: Final = 1e-3
"""A horizontal or vertical segment shorter than this (m) is merged into its neighbour (T-265)."""
DEGENERATE_INTERVAL_M: Final = 1e-3
"""A cant interval shorter than this (m) is written as it is; it has no ramp to speak of."""
HORIZONTAL_LINE: Final = "LINE"
HORIZONTAL_ARC: Final = "CIRCULARARC"
HORIZONTAL_CLOTHOID: Final = "CLOTHOID"
HORIZONTAL_CUBIC: Final = "CUBIC"
HORIZONTAL_BLOSS: Final = "BLOSSCURVE"
VERTICAL_CONSTANT: Final = "CONSTANTGRADIENT"
VERTICAL_PARABOLIC: Final = "PARABOLICARC"
CANT_CONSTANT: Final = "CONSTANTCANT"
CANT_LINEAR: Final = "LINEARTRANSITION"
CANT_BLOSS: Final = "BLOSSCURVE"
AXIS_CONTEXT: Final = "Axis"
STATION: Final = "STATION"
KIND_PROPERTY_SET: Final = "COYPU_Design"
KIND_PROPERTY: Final = "VerticalCurveKind"


@dataclass(frozen=True)
class HorizontalSpec:
    """One horizontal segment: its type, start point (model metres), start direction (rad from east, CCW),
    signed radii (positive to the left, 0 for infinite) and arc length (m)."""

    predefined: str
    x: float
    y: float
    direction: float
    start_radius: float
    end_radius: float
    length: float


@dataclass(frozen=True)
class VerticalSpec:
    """One vertical segment. `kind` is the kernel's curve kind of a curve ("circular" or "parabolic", both
    written as `PARABOLICARC`), or None for a straight grade."""

    predefined: str
    dist_along: float
    length: float
    height: float
    start_gradient: float
    end_gradient: float
    kind: str | None = None


@dataclass(frozen=True)
class CantSpec:
    predefined: str
    dist_along: float
    length: float
    left_start: float
    right_start: float
    left_end: float | None = None
    right_end: float | None = None


@dataclass(frozen=True)
class ReferentSpec:
    name: str
    dist_along: float
    station: float
    incoming: float | None


def _radius_of(curvature: float) -> float:
    return 0.0 if abs(curvature) < STRAIGHT_EPS else 1.0 / curvature


def _curvature_of(radius: float) -> float:
    return 0.0 if radius == 0.0 else 1.0 / radius


def _model(point: Any, origin: tuple[float, float, float]) -> tuple[float, float]:
    return float(point[0]) - origin[0], float(point[1]) - origin[1]


def _horizontal_spec(segment: Any, x: float, y: float) -> HorizontalSpec:
    heading = float(segment.heading_start)
    if isinstance(segment, Line):
        return HorizontalSpec(HORIZONTAL_LINE, x, y, heading, 0.0, 0.0, float(segment.length))
    if isinstance(segment, CircularArc):
        radius = 1.0 / segment.curvature
        return HorizontalSpec(HORIZONTAL_ARC, x, y, heading, radius, radius, float(segment.length))
    if isinstance(segment, Clothoid):
        return HorizontalSpec(
            HORIZONTAL_CLOTHOID,
            x,
            y,
            heading,
            _radius_of(segment.curvature_start),
            _radius_of(segment.curvature_end),
            float(segment.length),
        )
    if isinstance(segment, CubicParabola):
        signed = segment.radius * segment.curvature_sign
        start, end = (signed, 0.0) if segment.is_exit else (0.0, signed)
        return HorizontalSpec(HORIZONTAL_CUBIC, x, y, heading, start, end, float(segment.length))
    if isinstance(segment, BlossCurve):
        return HorizontalSpec(
            HORIZONTAL_BLOSS,
            x,
            y,
            heading,
            _radius_of(segment.curvature_start),
            _radius_of(segment.curvature_end),
            float(segment.length),
        )
    raise refuse("ifc.unknown_kernel_segment", kind=type(segment).__name__)


def horizontal_specs(
    horizontal: HorizontalAlignment, origin: tuple[float, float, float]
) -> tuple[HorizontalSpec, ...]:
    """The horizontal segments in order, each with its start, then a zero-length LINE at the alignment's
    end; a segment under `MIN_SEGMENT_M` merged into its neighbour (`merge_tiny_horizontal`)."""
    return merge_tiny_horizontal(_horizontal_specs(horizontal, origin))[0]


def _horizontal_specs(
    horizontal: HorizontalAlignment, origin: tuple[float, float, float]
) -> tuple[HorizontalSpec, ...]:
    specs = [_horizontal_spec(seg, *_model(seg.start, origin)) for seg in horizontal.segments]
    last = horizontal.segments[-1]
    end_x, end_y = _model(last.end, origin)
    specs.append(HorizontalSpec(HORIZONTAL_LINE, end_x, end_y, float(last.heading_end), 0.0, 0.0, 0.0))
    return tuple(specs)


def _merged_away(lengths: Sequence[float]) -> list[int]:
    """The indices of the segments to merge, of all but the last (the zero-length end): those shorter than
    `MIN_SEGMENT_M`, when another segment is left to take them."""
    inner = len(lengths) - 1
    tiny = [i for i in range(inner) if lengths[i] < MIN_SEGMENT_M]
    return tiny if len(tiny) < inner else tiny[1:]


def merge_tiny_horizontal(specs: Sequence[HorizontalSpec]) -> tuple[tuple[HorizontalSpec, ...], int]:
    """The specs with every segment under `MIN_SEGMENT_M` merged into the one before it, or into the one after
    it when it is the first; the zero-length end LINE then starts where the last segment now ends. Returns the
    specs and how many were merged."""
    tiny = set(_merged_away([spec.length for spec in specs]))
    if not tiny:
        return tuple(specs), 0
    kept: list[HorizontalSpec] = []
    carried: HorizontalSpec | None = None  # a tiny first segment, whose start the next one takes
    for i, spec in enumerate(specs[:-1]):
        if i in tiny:
            if kept:
                kept[-1] = replace(kept[-1], length=kept[-1].length + spec.length)
            else:
                carried = spec if carried is None else replace(carried, length=carried.length + spec.length)
            continue
        if carried is not None:
            spec = replace(spec, x=carried.x, y=carried.y, length=spec.length + carried.length)
            carried = None
        kept.append(spec)
    last = horizontal_element(kept[-1])
    end_x, end_y = (float(v) for v in np.asarray(last.end, dtype=np.float64).reshape(-1)[:2])
    kept.append(replace(specs[-1], x=end_x, y=end_y, direction=float(last.heading_end)))
    return tuple(kept), len(tiny)


def merge_tiny_vertical(specs: Sequence[VerticalSpec]) -> tuple[tuple[VerticalSpec, ...], int]:
    """The specs with every segment under `MIN_SEGMENT_M` merged into the one before it, which keeps its
    gradients, or into the one after it when it is the first, which starts where it started; the zero-length
    end segment then follows the last segment. Returns the specs and how many were merged."""
    tiny = set(_merged_away([spec.length for spec in specs]))
    if not tiny:
        return tuple(specs), 0
    kept: list[VerticalSpec] = []
    carried: VerticalSpec | None = None
    for i, spec in enumerate(specs[:-1]):
        if i in tiny:
            if kept:
                kept[-1] = replace(kept[-1], length=kept[-1].length + spec.length)
            else:
                carried = spec if carried is None else replace(carried, length=carried.length + spec.length)
            continue
        if carried is not None:
            spec = replace(
                spec,
                dist_along=carried.dist_along,
                height=carried.height,
                length=spec.length + carried.length,
            )
            carried = None
        kept.append(spec)
    last = kept[-1]
    end = replace(
        specs[-1],
        dist_along=last.dist_along + last.length,
        height=vertical_end_height(last),
        start_gradient=last.end_gradient,
        end_gradient=last.end_gradient,
    )
    return (*kept, end), len(tiny)


def merged_segments(alignment: Alignment, origin: tuple[float, float, float]) -> int:
    """How many horizontal and vertical segments of `alignment` the export merges into a neighbour."""
    horizontal = alignment.horizontal
    station_start = float(horizontal.station_start)
    raw = _vertical_specs(alignment.vertical, station_start, float(horizontal.station_end), origin[2])
    return merge_tiny_horizontal(_horizontal_specs(horizontal, origin))[1] + merge_tiny_vertical(raw)[1]


def horizontal_element(spec: HorizontalSpec) -> Any:
    """The kernel element of a horizontal spec: the business logic rebuilt, so its end point and heading
    follow
    from the parameters alone."""
    length = spec.length
    if spec.predefined == HORIZONTAL_LINE:
        return Line(spec.x, spec.y, spec.direction, length)
    if spec.predefined == HORIZONTAL_ARC:
        return CircularArc(spec.x, spec.y, spec.direction, length, _curvature_of(spec.start_radius))
    if spec.predefined == HORIZONTAL_CLOTHOID:
        return Clothoid(
            spec.x,
            spec.y,
            spec.direction,
            length,
            _curvature_of(spec.start_radius),
            _curvature_of(spec.end_radius),
        )
    if spec.predefined == HORIZONTAL_CUBIC:
        signed = spec.start_radius if spec.start_radius != 0.0 else spec.end_radius
        return CubicParabola(
            spec.x,
            spec.y,
            spec.direction,
            length,
            abs(signed),
            1.0 if signed > 0.0 else -1.0,
            spec.start_radius != 0.0,
        )
    if spec.predefined == HORIZONTAL_BLOSS:
        return BlossCurve(
            spec.x,
            spec.y,
            spec.direction,
            length,
            _curvature_of(spec.start_radius),
            _curvature_of(spec.end_radius),
        )
    raise refuse("ifc.unknown_segment_type", predefined=spec.predefined)


def _curve_kind_at(vertical: VerticalAlignment) -> dict[int, str]:
    kinds: dict[int, str] = {}
    for curve in vertical.curves:
        index = int(np.argmin(np.abs(vertical.pvi_stations - curve.station)))
        kinds[index] = curve.kind
    return kinds


def vertical_specs(
    vertical: VerticalAlignment, station_start: float, station_end: float, base_height: float
) -> tuple[VerticalSpec, ...]:
    """The vertical elements in order: each straight grade between two vertical curves, each curve, the last
    grade carried on to the horizontal's end (the kernel extrapolates it), and a zero-length constant gradient
    there. A circular and a parabolic kernel curve are both a parabola in the kernel, so both are
    `PARABOLICARC`; `kind` records which one the design had. A segment under `MIN_SEGMENT_M` is merged into
    its neighbour (`merge_tiny_vertical`)."""
    return merge_tiny_vertical(_vertical_specs(vertical, station_start, station_end, base_height))[0]


def _vertical_specs(
    vertical: VerticalAlignment, station_start: float, station_end: float, base_height: float
) -> tuple[VerticalSpec, ...]:
    stations = vertical.pvi_stations
    elevations = vertical.pvi_elevations
    grades = vertical.grades
    half = vertical.curve_half_lengths()
    count = len(stations)

    def height(s: float, i: int) -> float:
        return float(elevations[i] + grades[i] * (s - stations[i]) - base_height)

    def dist(s: float) -> float:
        return float(s - station_start)

    if count == 1:
        return (VerticalSpec(VERTICAL_CONSTANT, 0.0, 0.0, float(elevations[0] - base_height), 0.0, 0.0),)
    kinds = _curve_kind_at(vertical)
    specs: list[VerticalSpec] = []
    cursor = float(stations[0])
    for i in range(count - 1):
        j = i + 1
        curved = j < count - 1 and half[j] > 0.0
        end = float(stations[j] - half[j]) if curved else float(stations[j])
        if end - cursor > ZERO_LENGTH_EPS:
            specs.append(
                VerticalSpec(
                    VERTICAL_CONSTANT,
                    dist(cursor),
                    end - cursor,
                    height(cursor, i),
                    float(grades[i]),
                    float(grades[i]),
                )
            )
        if not curved:
            cursor = float(stations[j])
            continue
        h = float(half[j])
        bvc = float(stations[j] - h)
        specs.append(
            VerticalSpec(
                VERTICAL_PARABOLIC,
                dist(bvc),
                2.0 * h,
                height(bvc, i),
                float(grades[i]),
                float(grades[j]),
                kinds.get(j, "parabolic"),
            )
        )
        cursor = float(stations[j] + h)
    last = count - 2
    end = max(float(station_end), cursor)
    if end - cursor > ZERO_LENGTH_EPS:
        specs.append(
            VerticalSpec(
                VERTICAL_CONSTANT,
                dist(cursor),
                end - cursor,
                height(cursor, last),
                float(grades[last]),
                float(grades[last]),
            )
        )
    specs.append(
        VerticalSpec(
            VERTICAL_CONSTANT,
            dist(end),
            0.0,
            height(end, last),
            float(grades[last]),
            float(grades[last]),
        )
    )
    return tuple(specs)


def _side(horizontal: HorizontalAlignment, s0: float, s1: float) -> float:
    """The side of an interval: the sign of the curvature of greatest magnitude inside it, so a ramp that runs
    out of a straight into its curve takes the curve's side. +1 (the default) for a straight."""
    samples = horizontal.curvature(np.linspace(s0, s1, 41))
    if float(np.max(np.abs(samples))) <= STRAIGHT_EPS:
        return 1.0
    return float(np.sign(samples[int(np.argmax(np.abs(samples)))]))


def cant_specs(
    cant: CantProfile, horizontal: HorizontalAlignment, station_start: float
) -> tuple[CantSpec, ...]:
    """The cant intervals in order, in metres, and a zero-length constant cant at the end.

    The kernel gives the magnitude only. The outer rail of a left curve (positive curvature) is the right one,
    so with the low-rail pivot the right rail carries the whole cant and the left rail 0; with the centreline
    pivot the right rail carries half, up, and the left half, down. A curve to the right swaps the two
    rails."""
    stations = cant.stations
    values = np.asarray(cant.cant_mm, dtype=np.float64) / 1000.0
    shapes = cant.ramp_shapes
    centre = cant.pivot is RotationPivot.CENTERLINE

    def rails(value: float, side: float) -> tuple[float, float]:
        outer, inner = (value / 2.0, -value / 2.0) if centre else (value, 0.0)
        return (inner, outer) if side > 0.0 else (outer, inner)

    specs: list[CantSpec] = []
    for i in range(len(stations) - 1):
        s0, s1 = float(stations[i]), float(stations[i + 1])
        side = _side(horizontal, s0, s1)
        c0, c1 = float(values[i]), float(values[i + 1])
        left0, right0 = rails(c0, side)
        dist = s0 - station_start
        if c0 == c1:
            specs.append(CantSpec(CANT_CONSTANT, dist, s1 - s0, left0, right0))
            continue
        left1, right1 = rails(c1, side)
        shape = RampShape.LINEAR if shapes is None else shapes[i]
        predefined = CANT_LINEAR if shape is RampShape.LINEAR else CANT_BLOSS
        specs.append(CantSpec(predefined, dist, s1 - s0, left0, right0, left1, right1))
    last = len(stations) - 1
    side = _side(horizontal, float(stations[last - 1]), float(stations[last]))
    left, right = rails(float(values[last]), side)
    specs.append(CantSpec(CANT_CONSTANT, float(stations[last]) - station_start, 0.0, left, right))
    return tuple(specs)


def referent_specs(breaks: Iterable[BreakInfo], station_start: float) -> tuple[ReferentSpec, ...]:
    """The stationing referents: the start, then one per chainage break in station order. A break's referent
    is at the break's position on the horizontal; its station is the one ahead, and its incoming station the
    one back (ADR 0015)."""
    specs = [ReferentSpec("Start", 0.0, float(station_start), None)]
    for k, item in enumerate(sorted(breaks, key=lambda b: b.station), start=1):
        specs.append(ReferentSpec(f"Break {k}", float(item.station) - station_start, item.ahead, item.back))
    return tuple(specs)


def vertical_end_height(spec: VerticalSpec) -> float:
    """The height at the end of a vertical spec, which the next spec starts at: the parabola's integral of its
    grade, g1 L + (g2 - g1) L / 2 above the start (a constant grade has g1 = g2)."""
    return (
        spec.height
        + spec.start_gradient * spec.length
        + (spec.end_gradient - spec.start_gradient) * spec.length / 2.0
    )


# ---- geometry: the mapping of ifcopenshell 0.8.5's alignment API (see the module docstring) ----------


def _sign(value: float) -> float:
    return 1.0 if value >= 0.0 else -1.0


def _power(value: float, exponent: float) -> float:
    """`A = L * |a|^(-1/k) * sign(a)`, the scaling of the spiral terms (`_map_cubic`, `_map_bloss_curve`)."""
    return math.pow(abs(value), exponent) * _sign(value)


def _point(file: Any, x: float, y: float) -> Any:
    return file.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y)))


def _direction(file: Any, x: float, y: float) -> Any:
    return file.create_entity("IfcDirection", DirectionRatios=(float(x), float(y)))


def _origin_placement(file: Any) -> Any:
    return file.create_entity(
        "IfcAxis2Placement2D", Location=_point(file, 0.0, 0.0), RefDirection=_direction(file, 1.0, 0.0)
    )


def _placement_2d(file: Any, x: float, y: float, angle: float) -> Any:
    return file.create_entity(
        "IfcAxis2Placement2D",
        Location=_point(file, x, y),
        RefDirection=_direction(file, math.cos(angle), math.sin(angle)),
    )


def _placement_3d(file: Any, location: tuple[float, float, float], axis: Any, angle: float) -> Any:
    return file.create_entity(
        "IfcAxis2Placement3D",
        Location=file.create_entity("IfcCartesianPoint", Coordinates=tuple(float(v) for v in location)),
        Axis=axis,
        RefDirection=file.create_entity(
            "IfcDirection", DirectionRatios=(math.cos(angle), math.sin(angle), 0.0)
        ),
    )


def _curve_segment(file: Any, placement: Any, parent: Any, start: float, length: float) -> Any:
    return file.create_entity(
        "IfcCurveSegment",
        Transition="DISCONTINUOUS",
        Placement=placement,
        SegmentStart=file.createIfcLengthMeasure(float(start)),
        SegmentLength=file.createIfcLengthMeasure(float(length)),
        ParentCurve=parent,
    )


def _line_parent(file: Any) -> Any:
    return file.create_entity(
        "IfcLine",
        Pnt=_point(file, 0.0, 0.0),
        Dir=file.create_entity("IfcVector", Orientation=_direction(file, 1.0, 0.0), Magnitude=1.0),
    )


def _circle_parent(file: Any, radius: float) -> Any:
    return file.create_entity("IfcCircle", Position=_origin_placement(file), Radius=abs(float(radius)))


def _curve_factor(spec: HorizontalSpec) -> float:
    """`_get_curve_factor` of the API: L / Re - L / Rs, with a zero radius contributing nothing."""
    length = spec.length
    end = 0.0 if spec.end_radius == 0.0 else length / spec.end_radius
    start = 0.0 if spec.start_radius == 0.0 else length / spec.start_radius
    return end - start


def _horizontal_curve(file: Any, spec: HorizontalSpec) -> Any:
    """The curve segment of a horizontal spec, over the parent the API maps its type to (`_map_line`,
    `_map_circular_arc`, `_map_clothoid`, `_map_cubic`, `_map_bloss_curve`). A degenerate clothoid or Bloss
    curve (equal radii) is a circle, which the API's formulas cannot express."""
    placement = _placement_2d(file, spec.x, spec.y, spec.direction)
    length = float(spec.length)
    rs, re = spec.start_radius, spec.end_radius
    if spec.predefined == HORIZONTAL_LINE or (length > 0.0 and rs == 0.0 and re == 0.0):
        return _curve_segment(file, placement, _line_parent(file), 0.0, length)
    if spec.predefined == HORIZONTAL_ARC or (
        spec.predefined in (HORIZONTAL_CLOTHOID, HORIZONTAL_BLOSS) and rs == re
    ):
        return _curve_segment(file, placement, _circle_parent(file, rs), 0.0, math.copysign(length, rs))
    if spec.predefined == HORIZONTAL_CLOTHOID:
        f = _curve_factor(spec)
        a = (length / math.sqrt(abs(f))) * _sign(f)
        if (abs(rs) < abs(re) and rs != 0.0) or re == 0.0:
            offset = -length - (length * rs / (re - rs) if re != 0.0 else 0.0)
        else:
            offset = length * re / (rs - re) if rs != 0.0 else 0.0
        parent = file.create_entity(
            "IfcClothoid", Position=_origin_placement(file), ClothoidConstant=float(a)
        )
        return _curve_segment(file, placement, parent, offset, length)
    if spec.predefined == HORIZONTAL_CUBIC:
        if (rs != 0.0) == (re != 0.0):
            raise refuse("ifc.unknown_segment_type", predefined=spec.predefined)
        exit_ = rs != 0.0
        radius = rs if exit_ else re
        projected = projected_length_from_arc(length, abs(radius))
        a3 = (-1.0 if exit_ else 1.0) / (6.0 * radius * projected)
        offset = -length if exit_ else 0.0
        parent = file.create_entity(
            "IfcPolynomialCurve",
            Position=_origin_placement(file),
            CoefficientsX=(0.0, 1.0),
            CoefficientsY=(0.0, 0.0, 0.0, float(a3)),
        )
        return _curve_segment(file, placement, parent, offset, length)
    if spec.predefined == HORIZONTAL_BLOSS:
        f = _curve_factor(spec)
        a0 = length / rs if rs != 0.0 else 0.0
        a2, a3 = 3.0 * f, -2.0 * f
        big_a0 = length * _power(a0, -1.0) if a0 != 0.0 else 0.0
        big_a2 = length * _power(a2, -1.0 / 3.0) if a2 != 0.0 else 0.0
        big_a3 = length * _power(a3, -1.0 / 4.0) if a3 != 0.0 else 0.0
        parent = file.create_entity(
            "IfcThirdOrderPolynomialSpiral",
            Position=_origin_placement(file),
            CubicTerm=float(big_a3),
            QuadraticTerm=float(big_a2) if big_a2 != 0.0 else None,
            ConstantTerm=float(big_a0) if big_a0 != 0.0 else None,
        )
        return _curve_segment(file, placement, parent, 0.0, length)
    raise refuse("ifc.unknown_segment_type", predefined=spec.predefined)


def _polynomial_length(a0: float, b: float, c: float, length: float) -> float:
    """The arc length over [0, L] of y = a0 + b x + c x^2 in closed form (`_polynomial_length` of the API; the
    constant term does not enter)."""
    if length <= 0.0:
        return 0.0
    if c == 0.0:
        return length * math.sqrt(1.0 + b * b)
    a = 4.0 * c * c
    bb = 4.0 * b * c
    cc = b * b + 1.0

    def primitive(x: float) -> float:
        v1 = (bb + 2.0 * a * x) / (4.0 * a)
        v2 = math.sqrt(a * x * x + bb * x + cc)
        v3 = (4.0 * a * cc - bb * bb) / (8.0 * math.pow(a, 1.5))
        v4 = math.log(abs(2.0 * a * x + bb + 2.0 * math.sqrt(a * (a * x * x + bb * x + cc))))
        return v1 * v2 + v3 * v4

    return primitive(length) - primitive(0.0)


def _vertical_curve(file: Any, spec: VerticalSpec) -> Any:
    """The curve segment of a vertical spec (`_map_constant_gradient` and `_map_parabolic_arc` of the API):
    the straight grade is a line whose length is the horizontal length over cos(atan g); a parabolic curve is
    a polynomial y = height + g1 x + c x^2 with c = (g2 - g1) / (2 L), over its exact arc length."""
    angle = math.atan(spec.start_gradient)
    placement = _placement_2d(file, spec.dist_along, spec.height, angle)
    if spec.predefined == VERTICAL_CONSTANT:
        return _curve_segment(file, placement, _line_parent(file), 0.0, spec.length / math.cos(angle))
    c = (spec.end_gradient - spec.start_gradient) / (2.0 * spec.length)
    parent = file.create_entity(
        "IfcPolynomialCurve",
        Position=_origin_placement(file),
        CoefficientsX=(0.0, 1.0),
        CoefficientsY=(float(spec.height), float(spec.start_gradient), float(c)),
    )
    arc = _polynomial_length(spec.height, spec.start_gradient, c, spec.length)
    return _curve_segment(file, placement, parent, 0.0, arc)


def _rail_axis(file: Any, left: float, right: float, rail_head_distance: float) -> Any:
    """The upward direction of the track plane, whose rail heads stand `left` and `right` above the profile.

    It leans away from the higher rail: to the left (positive y) in a left curve, whose right rail is up, and
    to the right in a right curve. IFC 4.3 gives the rail head distance between the centres of the two contact
    patches, so along the tilted plane: the cant over it is the sine of the angle, as in the kernel. The
    API's `_get_axis` takes the mean cant alone for the tangent of the angle, always to the left (F266)."""
    y = (right - left) / rail_head_distance if rail_head_distance > 0.0 else 0.0
    return file.create_entity("IfcDirection", DirectionRatios=(0.0, y, math.sqrt(max(0.0, 1.0 - y * y))))


def _cant_curve(file: Any, spec: CantSpec, rail_head_distance: float) -> Any:
    """The cant segment of a cant spec (`_map_constant_cant`, `_map_linear_transition`, `_map_bloss_curve` of
    the API). The reference is the mean of the two rails; a linear ramp is a clothoid, a Bloss ramp a
    third-order polynomial spiral, and a constant cant a line."""
    length = float(spec.length)
    ds = 0.5 * (spec.left_start + spec.right_start)
    axis = _rail_axis(file, spec.left_start, spec.right_start, rail_head_distance)
    if spec.left_end is None or spec.predefined == CANT_CONSTANT:
        placement = _placement_3d(file, (spec.dist_along, ds, 0.0), axis, 0.0)
        return _curve_segment(file, placement, _line_parent(file), 0.0, length)
    de = 0.5 * (spec.left_end + spec.right_end)
    f = de - ds
    if spec.predefined == CANT_LINEAR:
        a0, a1 = ds, f
        big_a0 = length**2 * _power(a0, -1.0) if a0 != 0.0 else 0.0
        big_a1 = length**1.5 * _power(a1, -0.5) if a1 != 0.0 else 0.0
        parent = file.create_entity(
            "IfcClothoid", Position=_origin_placement(file), ClothoidConstant=float(big_a1)
        )
        y = length**2 / big_a0 if big_a0 != 0.0 else 0.0
        start_direction = math.atan(big_a1 * length**2 / abs(big_a1**3.0)) if big_a1 != 0.0 else 0.0
        placement = _placement_3d(
            file,
            (spec.dist_along, y, 0.0),
            axis,
            start_direction,
        )
        return _curve_segment(file, placement, parent, 0.0, length)
    a0, a2, a3 = ds, 3.0 * f, -2.0 * f
    big_a0 = length**2 * _power(a0, -1.0) if a0 != 0.0 else 0.0
    big_a2 = length ** (4.0 / 3.0) * _power(a2, -1.0 / 3.0) if a2 != 0.0 else 0.0
    big_a3 = length ** (5.0 / 4.0) * _power(a3, -1.0 / 4.0) if a3 != 0.0 else 0.0
    parent = file.create_entity(
        "IfcThirdOrderPolynomialSpiral",
        Position=_origin_placement(file),
        CubicTerm=float(big_a3),
        QuadraticTerm=float(big_a2) if big_a2 != 0.0 else None,
        ConstantTerm=float(big_a0) if big_a0 != 0.0 else None,
    )
    placement = _placement_3d(file, (spec.dist_along, ds, 0.0), axis, 0.0)
    return _curve_segment(file, placement, parent, 0.0, length)


# ---- the IFC objects of one design ----------


def _layout(
    skeleton: spatial.Skeleton, ifc_class: str, role: str, design: str, name: str, **attributes: Any
) -> Any:
    return skeleton.file.create_entity(
        ifc_class,
        GlobalId=skeleton.gid(f"layout/{role}/{design}"),
        Name=name,
        **attributes,
    )


def _segments(
    skeleton: spatial.Skeleton, layout: Any, role: str, design: str, parameters: Sequence[Any]
) -> list:
    file = skeleton.file
    segments = [
        file.create_entity(
            "IfcAlignmentSegment",
            GlobalId=skeleton.gid(f"segment/{role}/{design}/{index}"),
            Name=f"{role} {index}",
            DesignParameters=parameter,
        )
        for index, parameter in enumerate(parameters)
    ]
    file.create_entity(
        "IfcRelNests",
        GlobalId=skeleton.gid(f"rel/nests/{layout.GlobalId}"),
        RelatingObject=layout,
        RelatedObjects=segments,
    )
    return segments


def _horizontal_parameters(file: Any, spec: HorizontalSpec) -> Any:
    return file.create_entity(
        "IfcAlignmentHorizontalSegment",
        StartPoint=_point(file, spec.x, spec.y),
        StartDirection=float(spec.direction),
        StartRadiusOfCurvature=float(spec.start_radius),
        EndRadiusOfCurvature=float(spec.end_radius),
        SegmentLength=float(spec.length),
        PredefinedType=spec.predefined,
    )


def _vertical_parameters(file: Any, spec: VerticalSpec) -> Any:
    return file.create_entity(
        "IfcAlignmentVerticalSegment",
        StartDistAlong=float(spec.dist_along),
        HorizontalLength=float(spec.length),
        StartHeight=float(spec.height),
        StartGradient=float(spec.start_gradient),
        EndGradient=float(spec.end_gradient),
        PredefinedType=spec.predefined,
    )


def _cant_parameters(file: Any, spec: CantSpec) -> Any:
    return file.create_entity(
        "IfcAlignmentCantSegment",
        StartDistAlong=float(spec.dist_along),
        HorizontalLength=float(spec.length),
        StartCantLeft=float(spec.left_start),
        EndCantLeft=None if spec.left_end is None else float(spec.left_end),
        StartCantRight=float(spec.right_start),
        EndCantRight=None if spec.right_end is None else float(spec.right_end),
        PredefinedType=spec.predefined,
    )


def _axis_context(file: Any) -> Any:
    for context in file.by_type("IfcGeometricRepresentationSubContext"):
        if context.ContextIdentifier == AXIS_CONTEXT:
            return context
    raise refuse("ifc.no_axis_context")


def _kind_property(skeleton: spatial.Skeleton, segment: Any, kind: str) -> None:
    """Records a vertical curve's kernel kind on its segment, in the `COYPU_Design` property set, so that the
    reader restores it (T-223 Part B)."""
    file = skeleton.file
    value = file.create_entity("IfcLabel", kind)
    prop = file.create_entity("IfcPropertySingleValue", Name=KIND_PROPERTY, NominalValue=value)
    pset = file.create_entity(
        "IfcPropertySet",
        GlobalId=skeleton.gid(f"pset/{segment.GlobalId}/{KIND_PROPERTY_SET}"),
        Name=KIND_PROPERTY_SET,
        HasProperties=[prop],
    )
    file.create_entity(
        "IfcRelDefinesByProperties",
        GlobalId=skeleton.gid(f"rel/defines/{pset.GlobalId}"),
        RelatedObjects=[segment],
        RelatingPropertyDefinition=pset,
    )


def _stationing(
    skeleton: spatial.Skeleton, alignment: Any, basis: Any, design: str, specs: Sequence[ReferentSpec]
) -> None:
    file = skeleton.file
    referents = []
    for index, spec in enumerate(specs):
        gid = skeleton.gid(f"referent/{design}/{index}")
        relative = file.create_entity(
            "IfcAxis2PlacementLinear",
            Location=file.create_entity(
                "IfcPointByDistanceExpression",
                DistanceAlong=file.createIfcLengthMeasure(spec.dist_along),
                BasisCurve=basis,
            ),
        )
        referent = file.create_entity(
            "IfcReferent",
            GlobalId=gid,
            Name=spec.name,
            ObjectPlacement=file.create_entity("IfcLinearPlacement", RelativePlacement=relative),
            PredefinedType=STATION,
        )
        values = [
            ("Station", file.createIfcLengthMeasure(spec.station)),
            ("HasIncreasingStation", file.create_entity("IfcBoolean", True)),
        ]
        if spec.incoming is not None:
            values.append(("IncomingStation", file.createIfcLengthMeasure(spec.incoming)))
        properties = [
            file.create_entity("IfcPropertySingleValue", Name=name, NominalValue=value)
            for name, value in sorted(values)
        ]
        pset = file.create_entity(
            "IfcPropertySet",
            GlobalId=skeleton.gid(f"pset/{gid}/Pset_Stationing"),
            Name="Pset_Stationing",
            HasProperties=properties,
        )
        file.create_entity(
            "IfcRelDefinesByProperties",
            GlobalId=skeleton.gid(f"rel/defines/{pset.GlobalId}"),
            RelatedObjects=[referent],
            RelatingPropertyDefinition=pset,
        )
        referents.append(referent)
    file.create_entity(
        "IfcRelNests",
        GlobalId=skeleton.gid(f"rel/nests/{alignment.GlobalId}/referents"),
        RelatingObject=alignment,
        RelatedObjects=referents,
    )


def write_alignment(
    skeleton: spatial.Skeleton,
    entity: EntityInfo,
    alignment: Alignment,
    part: Any,
    origin: tuple[float, float, float],
) -> Any:
    """Writes the `IfcAlignment` of one track design under the project and referenced by its part (T-223
    contract 1 and 3). `origin` is the project base point (E0, N0, H0). Returns the alignment."""
    file = skeleton.file
    design = str(uuid.UUID(entity.id))
    horizontal = alignment.horizontal
    station_start = float(horizontal.station_start)
    h_specs = horizontal_specs(horizontal, origin)
    v_specs = vertical_specs(alignment.vertical, station_start, float(horizontal.station_end), origin[2])
    has_cant = bool(np.any(np.asarray(alignment.cant.cant_mm) != 0.0))
    c_specs = cant_specs(alignment.cant, horizontal, station_start) if has_cant else ()
    r_specs = referent_specs(entity.breaks, station_start)
    rail_head_distance = float(alignment.cant.superelevation_base_mm) / 1000.0

    object_type = (
        "Generated junction leg"
        if entity.generated
        else ("Derived track" if entity.reference_track else "Track")
    )
    ifc_alignment = file.create_entity(
        "IfcAlignment",
        GlobalId=global_id(entity.id),
        Name=entity.name,
        ObjectType=object_type,
    )
    spatial.aggregate(skeleton, skeleton.project, ifc_alignment)
    file.create_entity(
        "IfcRelReferencedInSpatialStructure",
        GlobalId=skeleton.gid(f"rel/referenced/{ifc_alignment.GlobalId}"),
        RelatingStructure=part,
        RelatedElements=[ifc_alignment],
    )

    composite = file.create_entity(
        "IfcCompositeCurve",
        Segments=[_horizontal_curve(file, spec) for spec in h_specs],
        SelfIntersect=False,
    )
    gradient = file.create_entity(
        "IfcGradientCurve",
        Segments=[_vertical_curve(file, spec) for spec in v_specs],
        BaseCurve=composite,
        SelfIntersect=False,
    )
    axis_3d = gradient
    if has_cant:
        axis_3d = file.create_entity(
            "IfcSegmentedReferenceCurve",
            Segments=[_cant_curve(file, spec, rail_head_distance) for spec in c_specs],
            BaseCurve=gradient,
            SelfIntersect=False,
        )
    context = _axis_context(file)
    ifc_alignment.Representation = file.create_entity(
        "IfcProductDefinitionShape",
        Representations=[
            file.create_entity(
                "IfcShapeRepresentation",
                ContextOfItems=context,
                RepresentationIdentifier=AXIS_CONTEXT,
                RepresentationType="Curve2D",
                Items=(composite,),
            ),
            file.create_entity(
                "IfcShapeRepresentation",
                ContextOfItems=context,
                RepresentationIdentifier=AXIS_CONTEXT,
                RepresentationType="Curve3D",
                Items=(axis_3d,),
            ),
        ],
    )

    horizontal_layout = _layout(skeleton, "IfcAlignmentHorizontal", "horizontal", design, "Horizontal")
    vertical_layout = _layout(skeleton, "IfcAlignmentVertical", "vertical", design, "Vertical")
    layouts = [horizontal_layout, vertical_layout]
    _segments(
        skeleton, horizontal_layout, "horizontal", design, [_horizontal_parameters(file, s) for s in h_specs]
    )
    vertical_segments = _segments(
        skeleton, vertical_layout, "vertical", design, [_vertical_parameters(file, s) for s in v_specs]
    )
    for segment, spec in zip(vertical_segments, v_specs, strict=True):
        if spec.kind is not None:
            _kind_property(skeleton, segment, spec.kind)
    if has_cant:
        cant_layout = _layout(
            skeleton,
            "IfcAlignmentCant",
            "cant",
            design,
            "Cant",
            RailHeadDistance=rail_head_distance,
        )
        layouts.append(cant_layout)
        _segments(skeleton, cant_layout, "cant", design, [_cant_parameters(file, s) for s in c_specs])
    file.create_entity(
        "IfcRelNests",
        GlobalId=skeleton.gid(f"rel/nests/{ifc_alignment.GlobalId}"),
        RelatingObject=ifc_alignment,
        RelatedObjects=layouts,
    )
    _stationing(skeleton, ifc_alignment, gradient, design, r_specs)
    return ifc_alignment


__all__ = [
    "CantSpec",
    "HorizontalSpec",
    "ReferentSpec",
    "VerticalSpec",
    "cant_specs",
    "horizontal_element",
    "horizontal_specs",
    "merge_tiny_horizontal",
    "merge_tiny_vertical",
    "merged_segments",
    "referent_specs",
    "vertical_end_height",
    "vertical_specs",
    "write_alignment",
]
