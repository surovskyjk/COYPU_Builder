"""The IFC 4.3 alignment reader (ADR 0024 §11, T-223 Part B, contract 5).

`read_alignments(path, token)` reads every `IfcAlignment` of a file into a kernel `Alignment`, built from the
business logic (the layouts' `IfcAlignmentSegment`s), never from the geometry. The types read are those the
export writes (contract 2): horizontal `LINE`, `CIRCULARARC`, `CLOTHOID`, `CUBIC` and `BLOSSCURVE`; vertical
`CONSTANTGRADIENT` and `PARABOLICARC`, and `CIRCULARARC`, which becomes a kernel circular curve; cant
`CONSTANTCANT`, `LINEARTRANSITION` and `BLOSSCURVE`. Any other type, or a segment the kernel cannot build,
refuses the whole file with `ifc.unsupported_segment`, naming the alignment, the layout, the index and the
type: nothing is approximated. A vertical `PARABOLICARC` whose segment carries
`COYPU_Design.VerticalCurveKind` = `circular` is a kernel circular curve again (F158).

Coordinates go through the file's `IfcMapConversion` (`context_import.georeference_of`, in metres): a model
point (x, y) is at E = eastings + s (a x - b y), N = northings + s (b x + a y), with (a, b) the map
conversion's unit x axis and s its scale; a direction turns by atan2(b, a); lengths, radii and distances
along scale by s; heights are orthogonal height + s_z z, so a gradient scales by s_z / s. A map conversion
that scales x and y differently cannot carry an alignment and is refused. A file without a map conversion is
read as project coordinates, with the warning `ifc.no_map_conversion`. The file's length and plane angle
units are applied first.

Stationing comes from the `STATION` referents nested in the alignment (`Pset_Stationing`), sorted by their
distance along. The first referent gives the start station: its `Station` less its distance. A later
referent with an `IncomingStation` is a chainage break (back = incoming, ahead = `Station`); one without it
is a station marker and changes nothing, so the referents ifcopenshell writes at every segment start are
harmless. Without any referent the start is 0, with the warning `ifc.no_stationing`.

The cant pivot is read from the rails: one rail at 0 is the low-rail pivot, rails of opposite cant the
centreline pivot. Anything else refuses the file with `ifc.cant_pivot`. The kernel keeps the magnitude
|right - left|.

`specs_of` gives the business-logic specs of a kernel alignment for comparison (validation layer 3 and the
re-import's change report). ifcopenshell is imported lazily.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

from coypu_io_ifc import alignment_export, context_import
from coypu_io_ifc.errors import refuse
from coypu_io_ifc.view import BreakInfo
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import CantProfile, RampShape, RotationPivot
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve
from coypu_kernel.messages import MessageError
from coypu_kernel.modes import Mode

HORIZONTAL_TYPES: Final = frozenset(
    {
        alignment_export.HORIZONTAL_LINE,
        alignment_export.HORIZONTAL_ARC,
        alignment_export.HORIZONTAL_CLOTHOID,
        alignment_export.HORIZONTAL_CUBIC,
        alignment_export.HORIZONTAL_BLOSS,
    }
)
VERTICAL_CIRCULAR: Final = "CIRCULARARC"
VERTICAL_TYPES: Final = frozenset(
    {alignment_export.VERTICAL_CONSTANT, alignment_export.VERTICAL_PARABOLIC, VERTICAL_CIRCULAR}
)
CANT_TYPES: Final = frozenset(
    {alignment_export.CANT_CONSTANT, alignment_export.CANT_LINEAR, alignment_export.CANT_BLOSS}
)
ZERO_LENGTH_M: Final = 1e-9
"""A segment shorter than this (m) has no extent: a layout's closing segment, or a cant step."""
STATION_TOLERANCE_M: Final = 1e-6
"""A referent's station within this of the station its distance gives is not a break."""
RAIL_TOLERANCE_M: Final = 1e-6
"""A rail's cant within this of 0 (low rail), or two rails within this of opposite (centreline)."""
SCALE_TOLERANCE: Final = 1e-12
GRADE_TOLERANCE: Final = 1e-12
PARAMETER_TOLERANCE: Final = 1e-9
"""Two specs of one segment agree when every number is within this (validation layer 3, T-223 contract 7)."""
STATIONING_PSET: Final = "Pset_Stationing"
ROAD_PARTS: Final = ("IfcRoadPart", "IfcRoad")


@dataclass(frozen=True)
class AlignmentWarning:
    """A warning of the reader: its key, its named values and its English sentence (ADR 0019)."""

    key: str
    args: dict[str, Any]
    message: str


@dataclass(frozen=True)
class ImportedAlignment:
    """One alignment of the file (contract 5): its GlobalId and name, the kernel alignment of its business
    logic in the file's map coordinates, its chainage breaks and the reader's warnings."""

    global_id: str
    name: str
    alignment: Alignment
    breaks: tuple[BreakInfo, ...]
    warnings: tuple[AlignmentWarning, ...]


@dataclass(frozen=True)
class AlignmentFile:
    """Every alignment of a file, with the name of its projected CRS (`crs_name`, None without one) and its
    EPSG code when the name is one (`declared_crs`, `EPSG:<code>`). `origin` is the map conversion's
    eastings, northings and orthogonal height (0, 0, 0 without one)."""

    crs_name: str | None
    declared_crs: str | None
    georeferenced: bool
    origin: tuple[float, float, float]
    alignments: tuple[ImportedAlignment, ...]


def _warning(key: str, **args: Any) -> AlignmentWarning:
    return AlignmentWarning(key, dict(args), refuse(key, **args).message)


@dataclass(frozen=True)
class _Frame:
    """Model units to map metres: the map conversion and the file's units (see the module's formula)."""

    eastings: float = 0.0
    northings: float = 0.0
    height: float = 0.0
    a: float = 1.0
    b: float = 0.0
    scale: float = 1.0
    scale_z: float = 1.0
    unit: float = 1.0
    angle_unit: float = 1.0

    @property
    def rotation(self) -> float:
        return math.atan2(self.b, self.a)

    def point(self, x: float, y: float) -> tuple[float, float]:
        xm, ym = x * self.unit * self.scale, y * self.unit * self.scale
        return self.eastings + self.a * xm - self.b * ym, self.northings + self.b * xm + self.a * ym

    def length(self, value: float) -> float:
        return value * self.unit * self.scale

    def elevation(self, z: float) -> float:
        return self.height + z * self.unit * self.scale_z

    def gradient(self, g: float) -> float:
        return g * self.scale_z / self.scale

    def cant(self, value: float) -> float:
        return value * self.unit * self.scale_z

    def direction(self, value: float) -> float:
        return value * self.angle_unit + self.rotation


def _ifcopenshell() -> Any:
    try:
        import ifcopenshell
        import ifcopenshell.util.unit  # noqa: F401
    except ImportError:
        raise refuse("ifc.unavailable") from None
    return ifcopenshell


def _frame_of(model: Any) -> tuple[_Frame, context_import.Georeference | None]:
    import ifcopenshell.util.unit

    unit = float(ifcopenshell.util.unit.calculate_unit_scale(model))
    angle_unit = float(ifcopenshell.util.unit.calculate_unit_scale(model, "PLANEANGLEUNIT"))
    georeference = context_import.georeference_of(model)
    if georeference is None:
        return _Frame(unit=unit, angle_unit=angle_unit), None
    scale = georeference.scale
    scale_y = scale if georeference.scale_y is None else georeference.scale_y
    scale_z = scale if georeference.scale_z is None else georeference.scale_z
    if abs(scale_y - scale) > SCALE_TOLERANCE * max(abs(scale), 1.0):
        raise refuse("ifc.map_scale", scale=scale, scale_y=scale_y)
    a, b = georeference.x_axis_abscissa, georeference.x_axis_ordinate
    norm = math.hypot(a, b)
    if not (math.isfinite(norm) and norm > 0.0):
        a, b, norm = 1.0, 0.0, 1.0
    frame = _Frame(
        georeference.eastings,
        georeference.northings,
        georeference.orthogonal_height,
        a / norm,
        b / norm,
        scale,
        scale_z,
        unit,
        angle_unit,
    )
    return frame, georeference


def _number(value: Any) -> float:
    """A measure as ifcopenshell gives it: a float, or a select's wrapped value."""
    if value is None:
        return 0.0
    return float(getattr(value, "wrappedValue", value))


def _children(model: Any) -> dict[int, list[Any]]:
    children: dict[int, list[Any]] = {}
    for relation in model.by_type("IfcRelNests"):
        children.setdefault(relation.RelatingObject.id(), []).extend(relation.RelatedObjects or ())
    return children


def _properties(product: Any, set_name: str) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for relation in getattr(product, "IsDefinedBy", None) or ():
        if not relation.is_a("IfcRelDefinesByProperties"):
            continue
        definition = relation.RelatingPropertyDefinition
        if not definition.is_a("IfcPropertySet") or definition.Name != set_name:
            continue
        for prop in definition.HasProperties or ():
            if prop.is_a("IfcPropertySingleValue") and prop.NominalValue is not None:
                found[prop.Name] = prop.NominalValue.wrappedValue
    return found


@dataclass(frozen=True)
class _Context:
    frame: _Frame
    name: str
    token: CancelToken


def _unsupported(context: _Context, layout: str, index: int, kind: object) -> MessageError:
    return refuse(
        "ifc.unsupported_segment", alignment=context.name, layout=layout, index=index, type=str(kind)
    )


def _horizontal(context: _Context, segments: Sequence[Any], station_start: float) -> HorizontalAlignment:
    frame = context.frame
    elements = []
    for index, segment in enumerate(segments):
        context.token.check()
        parameters = segment.DesignParameters
        kind = getattr(parameters, "PredefinedType", None)
        if parameters is None or not parameters.is_a("IfcAlignmentHorizontalSegment"):
            raise _unsupported(context, "horizontal", index, kind)
        if kind not in HORIZONTAL_TYPES:
            raise _unsupported(context, "horizontal", index, kind)
        length = frame.length(_number(parameters.SegmentLength))
        if length <= ZERO_LENGTH_M:
            continue
        coordinates = parameters.StartPoint.Coordinates
        x, y = frame.point(float(coordinates[0]), float(coordinates[1]))
        spec = alignment_export.HorizontalSpec(
            kind,
            x,
            y,
            frame.direction(_number(parameters.StartDirection)),
            frame.length(_number(parameters.StartRadiusOfCurvature)),
            frame.length(_number(parameters.EndRadiusOfCurvature)),
            length,
        )
        try:
            elements.append(alignment_export.horizontal_element(spec))
        except ValueError:
            raise _unsupported(context, "horizontal", index, kind) from None
    if not elements:
        raise refuse("ifc.no_horizontal_layout", alignment=context.name)
    return HorizontalAlignment(tuple(elements), station_start)


@dataclass(frozen=True)
class _Grade:
    kind: str
    start: float
    length: float
    height: float
    g1: float
    g2: float
    curve: str | None
    radius: float | None


def _vertical_kind(segment: Any) -> str | None:
    value = _properties(segment, alignment_export.KIND_PROPERTY_SET).get(alignment_export.KIND_PROPERTY)
    return value if value in ("circular", "parabolic") else None


def _grades(context: _Context, segments: Sequence[Any], station_start: float) -> list[_Grade]:
    frame = context.frame
    grades: list[_Grade] = []
    for index, segment in enumerate(segments):
        context.token.check()
        parameters = segment.DesignParameters
        kind = getattr(parameters, "PredefinedType", None)
        if parameters is None or not parameters.is_a("IfcAlignmentVerticalSegment"):
            raise _unsupported(context, "vertical", index, kind)
        if kind not in VERTICAL_TYPES:
            raise _unsupported(context, "vertical", index, kind)
        length = frame.length(_number(parameters.HorizontalLength))
        g1 = frame.gradient(_number(parameters.StartGradient))
        g2 = frame.gradient(_number(parameters.EndGradient))
        curve = None
        radius = None
        if kind != alignment_export.VERTICAL_CONSTANT and length > ZERO_LENGTH_M:
            change = abs(g2 - g1)
            stored = _vertical_kind(segment)
            curve = "circular" if kind == VERTICAL_CIRCULAR or stored == "circular" else "parabolic"
            if curve == "circular":
                given = getattr(parameters, "RadiusOfCurvature", None)
                if kind == VERTICAL_CIRCULAR and given:
                    radius = abs(frame.length(_number(given)))
                elif change > GRADE_TOLERANCE:
                    radius = length / change
        elif kind != alignment_export.VERTICAL_CONSTANT:
            continue
        grades.append(
            _Grade(
                kind,
                station_start + frame.length(_number(parameters.StartDistAlong)),
                length,
                frame.elevation(_number(parameters.StartHeight)),
                g1,
                g2,
                curve,
                radius,
            )
        )
    return grades


def _vertical(context: _Context, segments: Sequence[Any], station_start: float) -> VerticalAlignment:
    """The PVIs of the vertical segments: the start, one at each curve's middle, one at each joint of two
    straight grades or where the gradient turns between two segments, and the end. A curve is a kernel
    vertical curve at its PVI."""
    grades = _grades(context, segments, station_start)
    extent = [grade for grade in grades if grade.length > ZERO_LENGTH_M]
    if not extent:
        first = grades[0]
        return VerticalAlignment(np.array([first.start]), np.array([first.height]))
    stations = [extent[0].start]
    heights = [extent[0].height]
    curves: list[VerticalCurve] = []
    for k, grade in enumerate(extent):
        kinked = k > 0 and abs(extent[k - 1].g2 - grade.g1) > GRADE_TOLERANCE
        if grade.curve is not None:
            if kinked:
                stations.append(grade.start)
                heights.append(grade.height)
            half = grade.length / 2.0
            station = grade.start + half
            stations.append(station)
            heights.append(grade.height + grade.g1 * half)
            curves.append(VerticalCurve(station, grade.length, grade.curve, grade.radius))
            continue
        if k == 0:
            continue
        if extent[k - 1].curve is None or kinked:
            stations.append(grade.start)
            heights.append(grade.height)
    last = extent[-1]
    stations.append(last.start + last.length)
    heights.append(last.height + last.g1 * last.length + (last.g2 - last.g1) * last.length / 2.0)
    try:
        return VerticalAlignment(np.array(stations), np.array(heights), tuple(curves))
    except ValueError:
        raise _unsupported(context, "vertical", len(segments) - 1, last.kind) from None


def _pivot(context: _Context, index: int, left: float, right: float) -> RotationPivot | None:
    if abs(left) <= RAIL_TOLERANCE_M and abs(right) <= RAIL_TOLERANCE_M:
        return None
    if min(abs(left), abs(right)) <= RAIL_TOLERANCE_M:
        return RotationPivot.LOW_RAIL
    if abs(left + right) <= RAIL_TOLERANCE_M:
        return RotationPivot.CENTERLINE
    raise refuse("ifc.cant_pivot", alignment=context.name, index=index)


def _cant(
    context: _Context, layout: Any, segments: Sequence[Any], station_start: float, station_end: float
) -> CantProfile:
    frame = context.frame
    base_mm = 1000.0 * frame.length(_number(layout.RailHeadDistance)) if layout.RailHeadDistance else 1500.0
    intervals = list(segments)
    if len(intervals) > 1:
        closing = intervals[-1].DesignParameters
        if closing is not None and frame.length(_number(closing.HorizontalLength)) <= ZERO_LENGTH_M:
            intervals = intervals[:-1]
    stations: list[float] = []
    values: list[float] = []
    shapes: list[RampShape] = []
    pivots: set[RotationPivot] = set()
    end = None
    for index, segment in enumerate(intervals):
        context.token.check()
        parameters = segment.DesignParameters
        kind = getattr(parameters, "PredefinedType", None)
        if parameters is None or not parameters.is_a("IfcAlignmentCantSegment"):
            raise _unsupported(context, "cant", index, kind)
        if kind not in CANT_TYPES:
            raise _unsupported(context, "cant", index, kind)
        left0 = frame.cant(_number(parameters.StartCantLeft))
        right0 = frame.cant(_number(parameters.StartCantRight))
        left1, right1 = left0, right0
        if kind != alignment_export.CANT_CONSTANT:
            if parameters.EndCantLeft is not None:
                left1 = frame.cant(_number(parameters.EndCantLeft))
            if parameters.EndCantRight is not None:
                right1 = frame.cant(_number(parameters.EndCantRight))
        for left, right in ((left0, right0), (left1, right1)):
            pivot = _pivot(context, index, left, right)
            if pivot is not None:
                pivots.add(pivot)
        if len(pivots) > 1:
            raise refuse("ifc.cant_pivot", alignment=context.name, index=index)
        start = station_start + frame.length(_number(parameters.StartDistAlong))
        stations.append(start)
        values.append(1000.0 * abs(right0 - left0))
        shapes.append(RampShape.BLOSS if kind == alignment_export.CANT_BLOSS else RampShape.LINEAR)
        end = (start + frame.length(_number(parameters.HorizontalLength)), 1000.0 * abs(right1 - left1))
    if end is None:
        return CantProfile.zero(station_start, station_end, superelevation_base_mm=base_mm)
    stations.append(end[0])
    values.append(end[1])
    pivot = next(iter(pivots), RotationPivot.LOW_RAIL)
    ramp_shapes = tuple(shapes) if RampShape.BLOSS in shapes else None
    try:
        return CantProfile(
            np.array(stations),
            np.array(values),
            superelevation_base_mm=base_mm,
            pivot=pivot,
            ramp_shapes=ramp_shapes,
        )
    except ValueError:
        raise _unsupported(context, "cant", len(intervals) - 1, kind) from None


@dataclass(frozen=True)
class _Referent:
    distance: float
    station: float
    incoming: float | None


def _referents(context: _Context, alignment: Any, children: dict[int, list[Any]]) -> list[_Referent]:
    frame = context.frame
    found: list[_Referent] = []
    for child in children.get(alignment.id(), []):
        if not child.is_a("IfcReferent") or child.PredefinedType != "STATION":
            continue
        values = _properties(child, STATIONING_PSET)
        if "Station" not in values:
            continue
        distance = 0.0
        placement = child.ObjectPlacement
        if placement is not None and placement.is_a("IfcLinearPlacement"):
            location = placement.RelativePlacement.Location
            if location is not None and location.is_a("IfcPointByDistanceExpression"):
                distance = frame.length(_number(location.DistanceAlong))
        incoming = values.get("IncomingStation")
        found.append(
            _Referent(
                distance,
                float(values["Station"]) * frame.unit,
                None if incoming is None else float(incoming) * frame.unit,
            )
        )
    return sorted(found, key=lambda referent: referent.distance)


def stationing(referents: Sequence[_Referent]) -> tuple[float, tuple[BreakInfo, ...]]:
    """The start station and the chainage breaks of referents sorted by distance (the module's rule)."""
    first = referents[0]
    at_start = first.distance <= STATION_TOLERANCE_M
    back = first.station if at_start or first.incoming is None else first.incoming
    start = back - first.distance
    breaks = tuple(
        BreakInfo(start + referent.distance, referent.incoming, referent.station)
        for k, referent in enumerate(referents)
        if referent.incoming is not None and not (k == 0 and at_start)
    )
    return start, breaks


def _layout(children: dict[int, list[Any]], alignment: Any, ifc_class: str) -> Any | None:
    return next((c for c in children.get(alignment.id(), []) if c.is_a(ifc_class)), None)


def _segments_of(children: dict[int, list[Any]], layout: Any | None) -> list[Any]:
    if layout is None:
        return []
    return [s for s in children.get(layout.id(), []) if s.is_a("IfcAlignmentSegment")]


def _road_alignments(model: Any) -> set[int]:
    found: set[int] = set()
    for relation in model.by_type("IfcRelReferencedInSpatialStructure"):
        if relation.RelatingStructure.is_a() in ROAD_PARTS:
            found.update(item.id() for item in relation.RelatedElements or ())
    return found


def _read_one(
    alignment: Any,
    frame: _Frame,
    children: dict[int, list[Any]],
    roads: set[int],
    warnings: Sequence[AlignmentWarning],
    token: CancelToken,
) -> ImportedAlignment:
    global_id = str(alignment.GlobalId)
    name = str(alignment.Name) if alignment.Name else global_id
    context = _Context(frame, name, token)
    found = list(warnings)
    referents = _referents(context, alignment, children)
    if referents:
        station_start, breaks = stationing(referents)
    else:
        station_start, breaks = 0.0, ()
        found.append(_warning("ifc.no_stationing", alignment=name))
    horizontal_layout = _layout(children, alignment, "IfcAlignmentHorizontal")
    if horizontal_layout is None:
        raise refuse("ifc.no_horizontal_layout", alignment=name)
    horizontal = _horizontal(context, _segments_of(children, horizontal_layout), station_start)
    station_end = float(horizontal.station_end)
    vertical_segments = _segments_of(children, _layout(children, alignment, "IfcAlignmentVertical"))
    if vertical_segments:
        vertical = _vertical(context, vertical_segments, station_start)
    else:
        vertical = VerticalAlignment.constant(frame.height, station_start, station_end)
        found.append(_warning("ifc.no_vertical_layout", alignment=name))
    cant_layout = _layout(children, alignment, "IfcAlignmentCant")
    if cant_layout is not None:
        cant = _cant(context, cant_layout, _segments_of(children, cant_layout), station_start, station_end)
    else:
        cant = CantProfile.zero(station_start, station_end)
    mode = Mode.ROAD_SERVICE if alignment.id() in roads else Mode.HEAVY_RAIL
    kernel = Alignment(horizontal, vertical, cant, name=name, mode=mode)
    return ImportedAlignment(global_id, name, kernel, breaks, tuple(found))


def alignments_of(model: Any, token: CancelToken | None = None) -> AlignmentFile:
    """Every alignment of an opened IFC file, in the file's order. Refuses the whole file with the key of
    the first alignment it cannot read."""
    _ifcopenshell()
    token = token or CancelToken()
    frame, georeference = _frame_of(model)
    warnings: list[AlignmentWarning] = []
    if georeference is None:
        warnings.append(_warning("ifc.no_map_conversion"))
    children = _children(model)
    roads = _road_alignments(model)
    read = []
    try:
        alignments = model.by_type("IfcAlignment")
    except RuntimeError:  # a schema without alignments (IFC4, IFC2X3)
        alignments = []
    for alignment in sorted(alignments, key=lambda item: item.id()):
        token.check()
        read.append(_read_one(alignment, frame, children, roads, warnings, token))
    crs_name = None if georeference is None else georeference.crs_name
    origin = (frame.eastings, frame.northings, frame.height)
    return AlignmentFile(
        crs_name, context_import.epsg_of(crs_name), georeference is not None, origin, tuple(read)
    )


def open_file(path: Path) -> Any:
    """The IFC file at `path`, opened by ifcopenshell. Refuses a path that is not absolute, a missing file and
    one ifcopenshell cannot read."""
    ifcopenshell = _ifcopenshell()
    path = Path(path)
    if not path.is_absolute():
        raise refuse("ifc.input_not_absolute", path=str(path))
    if not path.is_file():
        raise refuse("ifc.file_not_found", path=str(path))
    try:
        return ifcopenshell.open(str(path))
    except Exception:  # ifcopenshell raises its own and runtime errors for a file it cannot parse
        raise refuse("ifc.unreadable", name=path.name) from None


def read_alignment_file(path: Path, token: CancelToken | None = None) -> AlignmentFile:
    """Every alignment of the IFC file at `path`, with its CRS and georeferencing (contract 5)."""
    token = token or CancelToken()
    token.check()
    model = open_file(path)
    token.check()
    return alignments_of(model, token)


def read_alignments(path: Path, token: CancelToken | None = None) -> tuple[ImportedAlignment, ...]:
    """Every alignment of the IFC file at `path` (T-223 contract 5)."""
    return read_alignment_file(path, token).alignments


def file_crs(file: AlignmentFile, given: str | None = None) -> str | None:
    """The CRS the file's coordinates are in: `given` (the import's `crs`, as `EPSG:<code>`), else the file's
    EPSG code, else its CRS's name as written; None when there is none."""
    return given or file.declared_crs or file.crs_name


def check_crs(file: AlignmentFile, project: str | None, given: str | None = None) -> None:
    """Refuses a file whose CRS (`file_crs`) differs from the project's (`EPSG:<code>`, or the CRS's own
    text): `ifc.crs_mismatch`. A file without a CRS, or a project without one, passes."""
    declared = file_crs(file, given)
    if declared is None or project is None:
        return
    if declared != project:
        raise refuse("ifc.crs_mismatch", file=declared, project=project)


# ---- comparison: the business-logic specs of a kernel alignment ----------


@dataclass(frozen=True)
class SegmentSpec:
    """One layout segment of a kernel alignment: its layout, index, IFC type, vertical curve kind and named
    parameters, as the export would write them (model coordinates relative to `origin`)."""

    layout: str
    index: int
    type: str
    kind: str | None
    parameters: dict[str, float | None]


def _spec_rows(layout: str, specs: Sequence[Any]) -> list[SegmentSpec]:
    rows = []
    for index, spec in enumerate(specs):
        values = asdict(spec)
        kind = values.pop("kind", None)
        predefined = values.pop("predefined")
        rows.append(SegmentSpec(layout, index, predefined, kind, values))
    return rows


def specs_of(alignment: Alignment, origin: tuple[float, float, float]) -> list[SegmentSpec]:
    """The horizontal, vertical and (with cant) cant specs of a kernel alignment, as the export writes
    them."""
    horizontal = alignment.horizontal
    station_start = float(horizontal.station_start)
    rows = _spec_rows("horizontal", alignment_export.horizontal_specs(horizontal, origin))
    rows += _spec_rows(
        "vertical",
        alignment_export.vertical_specs(
            alignment.vertical, station_start, float(horizontal.station_end), origin[2]
        ),
    )
    if bool(np.any(np.asarray(alignment.cant.cant_mm) != 0.0)):
        rows += _spec_rows("cant", alignment_export.cant_specs(alignment.cant, horizontal, station_start))
    return rows


def same_spec(first: SegmentSpec, second: SegmentSpec, tolerance: float = PARAMETER_TOLERANCE) -> bool:
    """Whether two specs have one type and kind and every parameter within `tolerance`."""
    if (first.type, first.kind) != (second.type, second.kind):
        return False
    if first.parameters.keys() != second.parameters.keys():
        return False
    for name, value in first.parameters.items():
        other = second.parameters[name]
        if (value is None) != (other is None):
            return False
        if value is not None and other is not None and abs(value - other) > tolerance:
            return False
    return True


def spec_differences(
    read: Alignment, expected: Alignment, origin: tuple[float, float, float]
) -> list[tuple[str, int, SegmentSpec | None, SegmentSpec | None]]:
    """The segments whose type or parameters differ, by layout and index: (layout, index, before, after)
    with `before` from `expected` and `after` from `read`; one of them is None for a segment only one has."""
    before = specs_of(expected, origin)
    after = specs_of(read, origin)
    found = []
    for layout in ("horizontal", "vertical", "cant"):
        old = [row for row in before if row.layout == layout]
        new = [row for row in after if row.layout == layout]
        for index in range(max(len(old), len(new))):
            first = old[index] if index < len(old) else None
            second = new[index] if index < len(new) else None
            if first is None or second is None or not same_spec(first, second):
                found.append((layout, index, first, second))
    return found


def ifc_alignment_id(project_id: str, global_id_text: str) -> uuid.UUID:
    """The id an imported alignment takes when the id of its GlobalId is held by another entity (contract
    6): the UUID version 5 of `ifc-alignment/<GlobalId>` in the project's namespace."""
    return uuid.uuid5(uuid.UUID(project_id), f"ifc-alignment/{global_id_text}")


__all__ = [
    "AlignmentFile",
    "AlignmentWarning",
    "ImportedAlignment",
    "SegmentSpec",
    "alignments_of",
    "check_crs",
    "file_crs",
    "ifc_alignment_id",
    "open_file",
    "read_alignment_file",
    "read_alignments",
    "same_spec",
    "spec_differences",
    "specs_of",
    "stationing",
]
