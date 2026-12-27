"""LandXML 1.2 reader: raw parse (`read_landxml`) and conversion to domain alignments (`to_alignment`).

Conversion rules
- Positions are taken from the file's Start points; only headings are chained. Line and Curve headings are
  exact from their own geometry; a Spiral inherits the previous element's end heading when it starts on
  that element's end (C1 chain) and otherwise uses its Start→PI tangent (the PI written by some exporters
  is only approximate).
- Element length: `length` attribute if present, else Line chord / arc sweep / spiral `length`; the
  alignment's stations follow `staStart` attributes when present, else run cumulatively.
- Spiral `spiType` (lower-case match): `bloss` and `revBloss` give a `BlossCurve`; `cubicParabola` a
  `CubicParabola`, whose `length` is the arc length and whose radius is the non-straight `radiusStart` or
  `radiusEnd` (a negative radius turns the other way, as for a clothoid). A cubic that is compound, has a
  straight at both ends, or cannot be built is read as a `Clothoid` with a `ConversionReport` warning.
  Every other `spiType` is read as a `Clothoid` with a warning that names the type. Never fails the file.
- Lengths are in the unit the file names, and are converted to metres (`units.py`, T-309). `StaEquation`
  elements are the alignment's chainage breaks; one that cannot be carried is a warning with its station.
- Cant `appliedCant` is taken as |mm|; gauge unit is auto-detected (< 10 → metres).
- A heading jump between two elements above the import setting (0.01° by default) is a kink. The report
  lists the kinks and gives one keyed warning, `alignment.heading_kink`, naming the first ten (T-256).
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from coypu_io_landxml.dialects import GENERIC, Dialect, detect_dialect, gauge_to_mm, resolve_coordinates
from coypu_io_landxml.units import INCH_MM, METRE, LinearUnit, gauge_metres, linear_unit
from coypu_kernel.cancel import PARSE_DEADLINE_S, CancelToken, DeadlineExceeded
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.bloss import BlossCurve
from coypu_kernel.geometry.cant import CantProfile, RampShape, RotationPivot
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.cubic_parabola import DEFLECTION_LIMIT_Q, CubicParabola
from coypu_kernel.geometry.horizontal import HorizontalAlignment, HorizontalSegment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve
from coypu_kernel.messages import MessageError, keyed
from coypu_kernel.modes import Mode

CHAIN_TOLERANCE_M = 0.05
EQUATION_BACK_TOL_M = 0.001
# parser elements between two checks of the token inside one alignment (T-163, item 9)
_ELEMENTS_PER_DEADLINE_CHECK = 256
"""A spiral starting within this distance of the previous element's computed End inherits its heading."""


@dataclass
class RawElement:
    kind: str  # "Line" | "Curve" | "Spiral"
    sta_start: float | None
    length: float | None
    points: dict[str, tuple[float, float]]  # Start / End / Center / PI raw tokens (t1, t2)
    attrs: dict[str, str]


@dataclass
class RawProfileItem:
    kind: str  # "PVI" | "ParaCurve" | "CircCurve"
    station: float
    elevation: float
    length: float | None = None
    radius: float | None = None


@dataclass
class RawCant:
    stations: list[float] = field(default_factory=list)
    values: list[float] = field(default_factory=list)
    gauge: float | None = None
    superelevation_base: float | None = None
    rotation_point: str | None = None
    station_type: str | None = None
    transitions: list[str] = field(default_factory=list)
    """`transitionType` of each CantStation, lower case, '' when absent; parallel to `stations`."""


@dataclass(frozen=True)
class StationEquation:
    """A chainage break of a LandXML alignment (`StaEquation`, T-173): from `station` on, the displayed
    chainage is `ahead`, where the back side displays `back`. The three values are in metres."""

    station: float
    back: float
    ahead: float


@dataclass
class LandXmlAlignment:
    name: str
    sta_start: float
    length: float | None
    elements: list[RawElement]
    profile: list[RawProfileItem]
    cant: RawCant | None
    epsg: int | None
    application_name: str | None
    application_version: str | None
    dialect: Dialect
    station_equations: tuple[StationEquation, ...] = ()
    equation_faults: tuple[MessageError, ...] = ()
    """The `StaEquation` elements that cannot be carried, each as the warning that says why (T-309)."""
    unit: LinearUnit = METRE
    """The unit the file is in. Every value of this record is in metres already (T-309)."""


@dataclass
class ConversionReport:
    max_end_deviation_m: float = 0.0
    max_heading_jump_rad: float = 0.0
    spiral_pi_heading_mismatch_rad: float = 0.0
    warnings: list[str] = field(default_factory=list)
    kinks: tuple[Any, ...] = ()
    """The heading kinks between elements (`coypu_design.alignment.derive.Kink`, T-256), in station order."""
    keyed: dict[str, MessageError] = field(default_factory=dict)
    """The keyed warnings among `warnings`, by their English (ADR 0019): the kinks, the file's unit and the
    station equations that need a word."""


@dataclass
class ConversionResult:
    alignment: Alignment
    report: ConversionReport
    station_equations: tuple[StationEquation, ...] = ()
    """The file's chainage breaks that lie on the alignment, in station order (T-309)."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _float(value: str | None) -> float | None:
    if value is None:
        return None
    v = value.strip()
    if v.upper() in ("INF", "INFINITY"):
        return math.inf
    try:
        return float(v)
    except ValueError:
        return None


def _pair(text: str | None) -> tuple[float, float] | None:
    parts = (text or "").split()
    if len(parts) < 2:
        return None
    return float(parts[0]), float(parts[1])


def _parse_epsg(root: ET.Element) -> int | None:
    for el in root.iter():
        if _local(el.tag) != "CoordinateSystem":
            continue
        for key in ("epsgCode", "desc", "name"):
            value = el.get(key) or ""
            digits = "".join(ch for ch in value if ch.isdigit())
            if value.upper().startswith("EPSG") or key == "epsgCode":
                if digits:
                    return int(digits)
    return None


def _check(token: CancelToken) -> None:
    """Refuses a read whose deadline has passed, with the refusal of a parse that ran too long. A cancel stays
    `Cancelled`, which the caller maps to its own code (T-163)."""
    try:
        token.check()
    except DeadlineExceeded as exc:
        raise ValueError(str(exc)) from None


class _Stride:
    """Checks the token once per `_ELEMENTS_PER_DEADLINE_CHECK` elements of the read, so one alignment with
    many elements cannot hold a parse past its deadline (T-163)."""

    def __init__(self, token: CancelToken) -> None:
        self.token = token
        self.count = 0

    def tick(self) -> None:
        self.count += 1
        if self.count % _ELEMENTS_PER_DEADLINE_CHECK == 0:
            _check(self.token)


def read_landxml(source: str | Path | bytes, *, token: CancelToken | None = None) -> list[LandXmlAlignment]:
    """The raw alignments of a LandXML file. The standard parser reads the whole file in one call, so the
    token is checked before that call, after it, before each alignment and every
    `_ELEMENTS_PER_DEADLINE_CHECK` elements of one (T-163). With no token the read has
    `PARSE_DEADLINE_S` from the call."""
    if token is None:
        label = Path(source).name if isinstance(source, str | Path) else "the LandXML file"
        token = CancelToken(PARSE_DEADLINE_S, label)
    _check(token)
    root = ET.fromstring(source) if isinstance(source, bytes) else ET.parse(str(source)).getroot()
    _check(token)
    app_name = app_version = None
    for el in root:
        if _local(el.tag) == "Application":
            app_name, app_version = el.get("name"), el.get("version")
            break
    dialect = detect_dialect(app_name, app_version)
    epsg = _parse_epsg(root)
    unit = linear_unit(child for el in root if _local(el.tag) == "Units" for child in el)

    out: list[LandXmlAlignment] = []
    stride = _Stride(token)
    for aln in root.iter():
        if _local(aln.tag) != "Alignment":
            continue
        _check(token)
        elements: list[RawElement] = []
        profile: list[RawProfileItem] = []
        cant: RawCant | None = None
        equations: list[StationEquation] = []
        faults: list[MessageError] = []
        for child in aln:
            tag = _local(child.tag)
            if tag == "StaEquation":
                equation = _station_equation(child, equations, _float(aln.get("staStart")) or 0.0)
                if isinstance(equation, StationEquation):
                    equations.append(equation)
                else:
                    faults.append(equation)
            elif tag == "CoordGeom":
                for geom in child:
                    stride.tick()
                    kind = _local(geom.tag)
                    if kind not in ("Line", "Curve", "Spiral"):
                        continue
                    points = {}
                    for pt in geom:
                        pair = _pair(pt.text)
                        if pair is not None:
                            points[_local(pt.tag)] = pair
                    elements.append(
                        RawElement(
                            kind,
                            _float(geom.get("staStart")),
                            _float(geom.get("length")),
                            points,
                            dict(geom.attrib),
                        )
                    )
            elif tag == "Profile":
                for prof_align in child:
                    if _local(prof_align.tag) != "ProfAlign":
                        continue
                    for item in prof_align:
                        stride.tick()
                        kind = _local(item.tag)
                        pair = _pair(item.text)
                        if kind in ("PVI", "ParaCurve", "CircCurve") and pair is not None:
                            profile.append(
                                RawProfileItem(
                                    kind,
                                    pair[0],
                                    pair[1],
                                    _float(item.get("length")),
                                    _float(item.get("radius")),
                                )
                            )
            elif tag == "Cant":
                cant = RawCant(
                    gauge=_float(child.get("gauge")),
                    superelevation_base=_float(child.get("superelevationBase")),
                    rotation_point=child.get("rotationPoint"),
                    station_type=child.get("stationType"),
                )
                for st in child:
                    stride.tick()
                    if _local(st.tag) == "CantStation":
                        station, value = _float(st.get("station")), _float(st.get("appliedCant"))
                        if station is not None and value is not None:
                            cant.stations.append(station)
                            cant.values.append(value)
                            cant.transitions.append((st.get("transitionType") or "").strip().lower())
        raw = LandXmlAlignment(
            aln.get("name", ""),
            _float(aln.get("staStart")) or 0.0,
            _float(aln.get("length")),
            elements,
            profile,
            cant,
            epsg,
            app_name,
            app_version,
            dialect,
            tuple(equations),
            tuple(faults),
        )
        out.append(_in_metres(raw, unit) if unit.converts else raw)
    return out


def _equation_fault(key: str, station: float | None) -> MessageError:
    from coypu_design.message_keys import MESSAGES  # noqa: PLC0415 - only a warning needs the table

    return keyed(MESSAGES, key, station=station if station is not None else 0.0)


def _station_equation(
    element: ET.Element, before: list[StationEquation], start: float
) -> StationEquation | MessageError:
    """A `StaEquation` as a chainage break, or the warning that says why it cannot be one: a break needs its
    place on the line (`staInternal`) and the chainage ahead of it, and the chainage must grow along the
    line. A missing `staBack` is the chainage the breaks before it give."""
    station, back, ahead = (_float(element.get(key)) for key in ("staInternal", "staBack", "staAhead"))
    if station is None or ahead is None or not (math.isfinite(station) and math.isfinite(ahead)):
        place = station if station is not None else (ahead if ahead is not None else back)
        return _equation_fault("landxml.equation_incomplete", place)
    if (element.get("staIncrement") or "increasing").strip().lower() == "decreasing":
        return _equation_fault("landxml.equation_decreasing", station)
    if back is None or not math.isfinite(back):
        last = max((e for e in before if e.station <= station), key=lambda e: e.station, default=None)
        back = station if last is None else last.ahead + (station - last.station)
    return StationEquation(station, back, ahead)


_LENGTH_ATTRIBUTES = (
    "staStart",
    "length",
    "radius",
    "radiusStart",
    "radiusEnd",
    "chord",
    "tangent",
    "external",
    "midOrd",
    "constant",
)


def _in_metres(raw: LandXmlAlignment, unit: LinearUnit) -> LandXmlAlignment:
    """A raw alignment read in `unit`, in metres."""
    m, h = unit.metres, unit.height_metres

    def length(value: float | None) -> float | None:
        return None if value is None else value * m

    def attributes(attrs: dict[str, str]) -> dict[str, str]:
        out = dict(attrs)
        for key in _LENGTH_ATTRIBUTES:
            value = _float(attrs.get(key))
            if value is not None and math.isfinite(value):
                out[key] = repr(value * m)
        return out

    elements = [
        RawElement(
            el.kind,
            length(el.sta_start),
            length(el.length),
            {name: (t1 * m, t2 * m) for name, (t1, t2) in el.points.items()},
            attributes(el.attrs),
        )
        for el in raw.elements
    ]
    profile = [
        RawProfileItem(p.kind, p.station * m, p.elevation * h, length(p.length), length(p.radius))
        for p in raw.profile
    ]
    equations = tuple(StationEquation(e.station * m, e.back * m, e.ahead * m) for e in raw.station_equations)
    faults = tuple(_equation_fault(f.key, f.message_args["station"] * m) for f in raw.equation_faults)
    return replace(
        raw,
        sta_start=raw.sta_start * m,
        length=length(raw.length),
        elements=elements,
        profile=profile,
        cant=None if raw.cant is None else _cant_in_metres(raw.cant, unit),
        station_equations=equations,
        equation_faults=faults,
        unit=unit,
    )


def _cant_in_metres(cant: RawCant, unit: LinearUnit) -> RawCant:
    gauge, metric = (None, False) if cant.gauge is None else gauge_metres(cant.gauge, unit)
    base = None if cant.superelevation_base is None else gauge_metres(cant.superelevation_base, unit)[0]
    inches = unit.imperial and not metric
    return replace(
        cant,
        stations=[s * unit.metres for s in cant.stations],
        values=[v * INCH_MM for v in cant.values] if inches else list(cant.values),
        gauge=gauge,
        superelevation_base=base,
    )


MODELLED_SPI_TYPES = frozenset({"clothoid", "bloss", "revbloss", "cubicparabola"})
"""`spiType` values the reader models, compared in lower case. Any other value is read as a clothoid, with a
warning. A Bloss is its own reverse (traversed backwards it is a Bloss with its end curvatures swapped), so
`revBloss` takes the same geometry as `bloss`."""


def _cubic_parabola(
    index: int,
    start: np.ndarray,
    heading: float,
    length: float,
    radius_start: float | None,
    radius_end: float | None,
    sign: float,
    report: ConversionReport,
) -> HorizontalSegment:
    """A cubic parabola between a straight and an arc. A spiral the model does not cover, a compound one or
    one with a straight at both ends, is read as a clothoid with a warning, so it never fails the file."""
    straight_at_start = radius_start in (None, math.inf) or radius_start == 0
    straight_at_end = radius_end in (None, math.inf) or radius_end == 0
    if straight_at_start == straight_at_end:
        reason = "both radii are finite (compound)" if not straight_at_start else "both ends are straight"
        report.warnings.append(
            f"Spiral {index} is a cubicParabola but {reason}, which the reader does not model; "
            "it is read as a clothoid"
        )
        return _clothoid(start, heading, length, radius_start, radius_end, sign)
    radius = radius_end if straight_at_start else radius_start
    try:
        cubic = CubicParabola(
            float(start[0]),
            float(start[1]),
            float(heading),
            float(length),
            float(abs(radius)),
            sign * math.copysign(1.0, radius),
            is_exit=not straight_at_start,
        )
    except ValueError as exc:
        report.warnings.append(
            f"Spiral {index} is a cubicParabola the reader cannot build ({exc}); it is read as a clothoid"
        )
        return _clothoid(start, heading, length, radius_start, radius_end, sign)
    q = cubic.projected_length / (2.0 * cubic.radius)
    if q > DEFLECTION_LIMIT_Q:
        deflection = math.degrees(math.atan(q))
        report.warnings.append(
            f"Spiral {index} is a cubicParabola with an end deflection of {deflection:.2f} degrees, past the "
            f"{math.degrees(math.atan(DEFLECTION_LIMIT_Q)):.2f} degree limit of the cubic parabola: its "
            "curvature peaks inside the element"
        )
    return cubic


def _clothoid(
    start: np.ndarray,
    heading: float,
    length: float,
    radius_start: float | None,
    radius_end: float | None,
    sign: float,
) -> Clothoid:
    k0 = 0.0 if radius_start in (None, math.inf) or radius_start == 0 else sign / radius_start
    k1 = 0.0 if radius_end in (None, math.inf) or radius_end == 0 else sign / radius_end
    return Clothoid(float(start[0]), float(start[1]), float(heading), float(length), k0, k1)


def _horizontal(
    raw: LandXmlAlignment, crs: ProjectCRS, coordinate_order: str, report: ConversionReport
) -> HorizontalAlignment:
    segments = []
    bounds: list[float] = []
    running = raw.sta_start
    prev = None
    for i, el in enumerate(raw.elements):
        names = [n for n in ("Start", "End", "Center", "PI") if n in el.points]
        pts = dict(
            zip(
                names,
                resolve_coordinates(np.array([el.points[n] for n in names]), crs, coordinate_order),
                strict=True,
            )
        )
        if "Start" not in pts:
            raise ValueError(f"element {i} ({el.kind}) has no Start point")
        start = pts["Start"]
        sign = 1.0 if el.attrs.get("rot", "ccw").lower() == "ccw" else -1.0

        if el.kind == "Line":
            if "End" not in pts:
                raise ValueError(f"Line {i} has no End point")
            seg = Line.from_points(start, pts["End"])
            if el.length is not None and el.length > 0:
                seg = Line(seg.start_x, seg.start_y, seg.heading_start, el.length)
        elif el.kind == "Curve":
            if "Center" not in pts or "End" not in pts:
                raise ValueError(f"Curve {i} needs Center and End points")
            seg = CircularArc.from_center(
                start, pts["Center"], pts["End"], "ccw" if sign > 0 else "cw", el.length
            )
        else:
            r0, r1 = _float(el.attrs.get("radiusStart")), _float(el.attrs.get("radiusEnd"))
            k0 = 0.0 if r0 in (None, math.inf) or r0 == 0 else sign / r0
            k1 = 0.0 if r1 in (None, math.inf) or r1 == 0 else sign / r1
            length = el.length
            if length is None:
                raise ValueError(f"Spiral {i} has no length")
            pi_heading = None
            if "PI" in pts:
                d = pts["PI"] - start
                pi_heading = float(np.arctan2(d[1], d[0]))
            heading = pi_heading
            if prev is not None and float(np.hypot(*(start - prev.end))) <= CHAIN_TOLERANCE_M:
                heading = prev.heading_end
                if pi_heading is not None:
                    mismatch = abs((heading - pi_heading + np.pi) % (2 * np.pi) - np.pi)
                    report.spiral_pi_heading_mismatch_rad = max(
                        report.spiral_pi_heading_mismatch_rad, float(mismatch)
                    )
            if heading is None:
                raise ValueError(
                    f"Spiral {i} has neither a PI nor a continuous predecessor to take its heading from"
                )
            spi_type = (el.attrs.get("spiType") or "").strip()
            if spi_type.lower() in ("bloss", "revbloss"):
                seg = BlossCurve(float(start[0]), float(start[1]), float(heading), float(length), k0, k1)
            elif spi_type.lower() == "cubicparabola":
                seg = _cubic_parabola(i, start, heading, length, r0, r1, sign, report)
            else:
                if spi_type and spi_type.lower() not in MODELLED_SPI_TYPES:
                    report.warnings.append(
                        f"Spiral {i} has spiType '{spi_type}', which the reader does not model; "
                        "it is read as a clothoid"
                    )
                seg = Clothoid(float(start[0]), float(start[1]), float(heading), float(length), k0, k1)

        if "End" in pts:
            dev = float(np.hypot(*(seg.end - pts["End"])))
            report.max_end_deviation_m = max(report.max_end_deviation_m, dev)
            if dev > 0.01:
                report.warnings.append(
                    f"element {i} ({el.kind}) computed end deviates {dev:.4f} m from file End"
                )

        if el.sta_start is not None:
            if segments and abs(el.sta_start - running) > 1e-3:
                report.warnings.append(
                    f"element {i} staStart {el.sta_start:.4f} differs from running station {running:.4f}"
                )
            running = el.sta_start
        bounds.append(running)
        running += seg.length
        segments.append(seg)
        prev = seg

    end = running
    if raw.length is not None:
        declared_end = raw.sta_start + raw.length
        if abs(declared_end - running) <= 1e-3:
            end = declared_end
        else:
            report.warnings.append(
                f"declared alignment end {declared_end:.4f} differs from geometric end {running:.4f}"
            )
    bounds.append(end)
    station_bounds = np.array(bounds, dtype=np.float64)
    if np.any(np.diff(station_bounds) <= 0):
        report.warnings.append("staStart attributes are not increasing; using geometric stations")
        horizontal = HorizontalAlignment(tuple(segments), station_start=float(station_bounds[0]))
    else:
        horizontal = HorizontalAlignment(tuple(segments), station_bounds=station_bounds)
        scale_dev = float(np.max(np.abs(horizontal.station_scale - 1.0)))
        if scale_dev > 1e-3:
            report.warnings.append(f"element lengths differ from staStart spans by up to {scale_dev:.2%}")
    for j in horizontal.discontinuities():
        report.max_heading_jump_rad = max(report.max_heading_jump_rad, j.heading_jump_rad)
        if j.gap_m > CHAIN_TOLERANCE_M:
            report.warnings.append(f"gap of {j.gap_m:.3f} m before element {j.index}")
    return horizontal


def _vertical(
    raw: LandXmlAlignment, station_start: float, station_end: float, report: ConversionReport
) -> VerticalAlignment:
    """The profile. A circular curve given by its radius alone gets the length of its parabola, R·|Δg|. Curves
    that would overlap are shortened by the kernel, and the report says which."""
    if not raw.profile:
        return VerticalAlignment.constant(0.0, station_start, station_end)
    stations: list[float] = []
    elevations: list[float] = []
    curves: list[VerticalCurve] = []
    by_radius: list[tuple[float, float]] = []
    for item in raw.profile:
        if stations and abs(item.station - stations[-1]) < 1e-6:
            pass  # Feeder writes a PVI and a ParaCurve at the same station; keep one PVI
        else:
            stations.append(item.station)
            elevations.append(item.elevation)
        if item.kind == "ParaCurve" and item.length:
            curves.append(VerticalCurve(item.station, item.length, "parabolic"))
        elif item.kind == "CircCurve":
            length = item.length
            if (length is None or length <= 0) and item.radius:
                by_radius.append((item.station, abs(item.radius)))
            elif length:
                curves.append(
                    VerticalCurve(item.station, length, "circular", abs(item.radius) if item.radius else None)
                )
    grades = np.diff(elevations) / np.diff(stations) if by_radius else np.zeros(0)
    for station, radius in by_radius:
        at = int(np.argmin(np.abs(np.array(stations) - station)))
        if 0 < at < len(stations) - 1:
            length = radius * abs(float(grades[at] - grades[at - 1]))
            curves.append(VerticalCurve(station, length, "circular", radius))
    vertical = VerticalAlignment(np.array(stations), np.array(elevations), tuple(curves))
    half = vertical.curve_half_lengths()
    short = [
        curve.station
        for curve in vertical.curves
        if curve.length / 2.0 - half[int(np.argmin(np.abs(vertical.pvi_stations - curve.station)))] > 1e-6
    ]
    if short:
        report.warnings.append(f"vertical curves shortened: {len(short)}, first at {min(short):.0f} m")
    return vertical


def _ramp_shapes(cant: RawCant, report: ConversionReport) -> tuple[RampShape, ...] | None:
    """One shape per interval from the `transitionType` of the station that starts it. None unless some
    interval is a Bloss: a file without Bloss ramps reads as before, all linear."""
    kinds = cant.transitions
    if len(kinds) != len(cant.stations) or len(kinds) < 2:
        return None  # the stations were replaced after reading (COYPU's calculated cant), so no mapping
    for kind in sorted({k for k in kinds if k not in ("", "linear", "bloss")}):
        report.warnings.append(f"cant transitionType '{kind}' is not modelled; the ramp is read as linear")
    if not any(k == "bloss" for k in kinds[:-1]):
        return None
    if not np.all(np.diff(np.asarray(cant.stations, dtype=np.float64)) > 0):
        report.warnings.append("cant stations are not strictly increasing; transitionType is ignored")
        return None
    return tuple(RampShape.BLOSS if k == "bloss" else RampShape.LINEAR for k in kinds[:-1])


def _cant(
    raw: LandXmlAlignment,
    station_start: float,
    station_end: float,
    dialect: Dialect,
    report: ConversionReport,
) -> CantProfile:
    c = raw.cant
    if c is None or not c.stations:
        return CantProfile.zero(station_start, station_end)
    gauge_mm = gauge_to_mm(c.gauge, dialect.gauge_unit) if c.gauge else 1435.0
    base_mm = gauge_to_mm(c.superelevation_base, "auto") if c.superelevation_base else 1500.0
    return CantProfile(
        np.array(c.stations),
        np.array(c.values),
        gauge_mm=gauge_mm,
        superelevation_base_mm=base_mm,
        pivot=RotationPivot.from_landxml(c.rotation_point),
        ramp_shapes=_ramp_shapes(c, report),
    )


def _report_kinks(horizontal: HorizontalAlignment, kink_deg: float | None, report: ConversionReport) -> None:
    """The kinks of `horizontal` into `report`, with their one warning. The derivation's own detection is
    used, so the import and the derivation name the same kinks; it is imported here, where it is called, so
    reading a file's raw elements does not load the design package."""
    from coypu_design.alignment.derive import DEFAULT_KINK_DEG, heading_kinks, kink_warning  # noqa: PLC0415

    threshold = DEFAULT_KINK_DEG if kink_deg is None else float(kink_deg)
    report.kinks = heading_kinks(horizontal, threshold)
    if report.kinks:
        warning = kink_warning(report.kinks, threshold)
        report.warnings.append(warning.message)
        report.keyed[warning.message] = warning


def _equations(
    raw: LandXmlAlignment, start: float, end: float, report: ConversionReport
) -> tuple[StationEquation, ...]:
    """The chainage breaks of `raw` that the alignment can carry, in station order; the others with their
    warnings into `report`. A break whose `staBack` is not the chainage that reaches it is carried, since the
    chainage ahead of it is the file's, and named too."""
    warnings = list(raw.equation_faults)
    kept: list[StationEquation] = []
    for item in sorted(raw.station_equations, key=lambda e: e.station):
        if not start - 1e-6 <= item.station <= end + 1e-6:
            warnings.append(_equation_fault("landxml.equation_outside", item.station))
        elif kept and item.station - kept[-1].station <= 1e-6:
            warnings.append(_equation_fault("landxml.equation_repeated", item.station))
        else:
            reached = kept[-1].ahead + (item.station - kept[-1].station) if kept else item.station
            if abs(reached - item.back) > EQUATION_BACK_TOL_M:
                warnings.append(_equation_fault("landxml.equation_back", item.station))
            kept.append(item)
    _keyed(warnings, report)
    return tuple(kept)


def _keyed(warnings: list[MessageError], report: ConversionReport) -> None:
    for warning in warnings:
        if warning.message not in report.keyed:
            report.warnings.append(warning.message)
            report.keyed[warning.message] = warning


def _unit_note(unit: LinearUnit) -> MessageError:
    from coypu_design.message_keys import MESSAGES  # noqa: PLC0415 - only a file in another unit needs it

    return keyed(MESSAGES, "landxml.unit_converted", unit=unit.name, metres=unit.metres)


def to_alignment(
    raw: LandXmlAlignment,
    crs: ProjectCRS,
    coordinate_order: str | None = None,
    mode: Mode = Mode.HEAVY_RAIL,
    kink_deg: float | None = None,
) -> ConversionResult:
    """The domain alignment of `raw`, with its report. A heading jump between two elements above `kink_deg`
    (the import setting; None is its default, 0.01°) is a kink, and the report's one keyed warning
    `alignment.heading_kink` names the kinks (T-256)."""
    report = ConversionReport()
    if raw.unit.converts:
        _keyed([_unit_note(raw.unit)], report)
    dialect = raw.dialect or GENERIC
    order = coordinate_order or dialect.coordinate_order
    horizontal = _horizontal(raw, crs, order, report)
    _report_kinks(horizontal, kink_deg, report)
    s0, s1 = float(horizontal.stations[0]), horizontal.station_end
    vertical = _vertical(raw, s0, s1, report)
    cant = _cant(raw, s0, s1, dialect, report)
    equations = _equations(raw, s0, s1, report)
    alignment = Alignment(horizontal, vertical, cant, name=raw.name, mode=mode)
    return ConversionResult(alignment, report, equations)
