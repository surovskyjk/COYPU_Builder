"""The IFC 4.3 alignment export of a track design (ADR 0024 §7, T-223 Part A, contracts 1 to 3 and acceptance
1
and 3). A synthetic design uses every horizontal, vertical and cant type, both pivots, a curve of each
direction and
a chainage break; its IFC parameters equal the kernel's, its every curve vertex lies within 1e-6 m of the
kernel's
curve, and four seeded defects give exactly four validation findings.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("ifcopenshell")

import ifcopenshell  # noqa: E402
import ifcopenshell.geom  # noqa: E402

from coypu_design.alignment.alignment_design import (  # noqa: E402
    PI,
    VPI,
    AlignmentDesign,
    ChainageBreak,
    CurveCant,
    TransitionSpec,
    evaluate_full,
)
from coypu_io_ifc.export import ExportOptions, export  # noqa: E402
from coypu_io_ifc.validate import validate  # noqa: E402
from coypu_io_ifc.view import BreakInfo, EntityInfo, ProjectInfo, VariantInfo  # noqa: E402
from coypu_kernel.cancel import CancelToken  # noqa: E402
from coypu_kernel.geometry.arc import CircularArc  # noqa: E402
from coypu_kernel.geometry.bloss import BlossCurve  # noqa: E402
from coypu_kernel.geometry.cant import RotationPivot  # noqa: E402
from coypu_kernel.geometry.clothoid import Clothoid  # noqa: E402
from coypu_kernel.geometry.cubic_parabola import CubicParabola  # noqa: E402
from coypu_kernel.geometry.line import Line  # noqa: E402
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve  # noqa: E402
from coypu_kernel.lrs import curvature_side, frames  # noqa: E402
from coypu_kernel.modes import Mode  # noqa: E402

E0, N0, H0 = -745000.0, -1036000.0, 180.0
ORIGIN = (E0, N0, H0)
PROJECT_ID = "0a1b2c3d-0000-4000-8000-000000000001"
DESIGN_ID = "0a1b2c3d-0000-4000-8000-0000000000b1"
TIME = "2026-12-15T10:00:00"
STATION_START = 500.0
TOLERANCE_M = 1e-6
PARAMETER_TOLERANCE = 1e-9
ZERO_RADIUS = 1e-12
DEGENERATE_INTERVAL_M = 1e-3

HORIZONTAL_TYPES = {"LINE", "CIRCULARARC", "CLOTHOID", "CUBIC", "BLOSSCURVE"}
CANT_TYPES = {"CONSTANTCANT", "LINEARTRANSITION", "BLOSSCURVE"}


class _View:
    """An `IfcExportView` of one track design."""

    def __init__(self, entity: EntityInfo) -> None:
        self._entity = entity

    def project(self) -> ProjectInfo:
        return ProjectInfo(PROJECT_ID, "Fixture", "EPSG:5514", "Bpv", ORIGIN)

    def variant(self) -> VariantInfo:
        return VariantInfo("v-base", "Base")

    def cursor_revision(self) -> int:
        return 7

    def entities(self) -> tuple[EntityInfo, ...]:
        return (self._entity,)

    def stages(self) -> tuple[()]:
        return ()

    def terrain_tiles(self, buffer_m: float) -> None:
        return None


def _design(
    pivot: RotationPivot = RotationPivot.LOW_RAIL,
    *,
    cant: bool = True,
    parabolic: bool = False,
) -> AlignmentDesign:
    """A 1.5 km design: a clothoid into an arc to the left, a cubic parabola, a right-hand arc with a Bloss
    entry, and a clothoid out, with a chainage break at 1000 m. Its vertical profile has a circular curve, or
    a
    parabolic one when `parabolic` (set on the kernel alignment, see `_alignment`)."""
    cants = (
        (CurveCant(1, 80.0, (None, "linear"), (None, "bloss")), CurveCant(3, 60.0, (None, "bloss")))
        if cant
        else ()
    )
    return AlignmentDesign(
        DESIGN_ID,
        "Fixture track",
        Mode.HEAVY_RAIL,
        STATION_START,
        pis=(
            PI(E0, N0, None),
            PI(
                E0 + 400.0,
                N0,
                300.0,
                entry=TransitionSpec("clothoid", 80.0),
                exit=TransitionSpec("cubic_parabola", 60.0),
            ),
            PI(
                E0 + 800.0,
                N0 + 300.0,
                250.0,
                entry=TransitionSpec("bloss", 70.0),
                exit=TransitionSpec("clothoid", 90.0),
            ),
            PI(E0 + 1200.0, N0 + 300.0, 200.0, entry=TransitionSpec("cubic_parabola", 50.0)),
            PI(E0 + 1500.0, N0 + 100.0, None),
        ),
        vpis=(VPI(STATION_START, H0), VPI(1200.0, H0 + 4.0, radius=4000.0), VPI(1700.0, H0)),
        cant=cants,
        chainage_breaks=(ChainageBreak(1000.0, 998.0, 1002.0),),
        pivot=pivot,
    )


def _alignment(design: AlignmentDesign, parabolic: bool = False):
    alignment = evaluate_full(design).alignment
    if not parabolic:
        return alignment
    vertical = alignment.vertical
    curves = tuple(VerticalCurve(c.station, c.length, "parabolic", None) for c in vertical.curves)
    return replace(
        alignment, vertical=VerticalAlignment(vertical.pvi_stations, vertical.pvi_elevations, curves)
    )


def _export(tmp_path: Path, alignment, name: str = "alignment.ifc") -> Path:
    entity = EntityInfo(
        DESIGN_ID,
        "alignment_design",
        "track",
        "Fixture track",
        mode="heavy_rail",
        status="new",
        provenance="authored",
        lineage=DESIGN_ID,
        alignment=alignment,
        breaks=(BreakInfo(1000.0, 998.0, 1002.0),),
    )
    path = tmp_path / name
    export(_View(entity), path, ExportOptions(time=TIME), CancelToken())
    return path


def _ifc_alignment(file: Any) -> Any:
    alignments = file.by_type("IfcAlignment")
    assert len(alignments) == 1
    return alignments[0]


def _layout(file: Any, ifc_class: str) -> Any:
    alignment = _ifc_alignment(file)
    for relation in file.by_type("IfcRelNests"):
        if relation.RelatingObject == alignment:
            for child in relation.RelatedObjects:
                if child.is_a(ifc_class):
                    return child
    raise AssertionError(f"no {ifc_class} under the alignment")


def _segments(file: Any, layout: Any) -> list[Any]:
    for relation in file.by_type("IfcRelNests"):
        if relation.RelatingObject == layout:
            return list(relation.RelatedObjects)
    raise AssertionError("the layout nests no segments")


def _kernel_horizontal_expectation(segment) -> dict[str, Any]:
    """The IFC parameters of a kernel horizontal segment, written from the kernel's definitions (not from the
    exporter's specs): the type, the start, the heading, the signed radii and the length."""
    x, y = segment.start[0] - E0, segment.start[1] - N0
    base = {"x": x, "y": y, "direction": float(segment.heading_start), "length": float(segment.length)}
    if isinstance(segment, Line):
        return base | {"type": "LINE", "start_radius": 0.0, "end_radius": 0.0}
    if isinstance(segment, CircularArc):
        radius = 1.0 / float(segment.curvature)
        return base | {"type": "CIRCULARARC", "start_radius": radius, "end_radius": radius}
    if isinstance(segment, Clothoid):
        return base | {
            "type": "CLOTHOID",
            "start_radius": _radius(segment.curvature_start),
            "end_radius": _radius(segment.curvature_end),
        }
    if isinstance(segment, CubicParabola):
        signed = segment.radius * segment.curvature_sign
        start, end = (signed, 0.0) if segment.is_exit else (0.0, signed)
        return base | {"type": "CUBIC", "start_radius": start, "end_radius": end}
    assert isinstance(segment, BlossCurve)
    return base | {
        "type": "BLOSSCURVE",
        "start_radius": _radius(segment.curvature_start),
        "end_radius": _radius(segment.curvature_end),
    }


def _radius(curvature: float) -> float:
    return 0.0 if abs(curvature) < ZERO_RADIUS else 1.0 / curvature


def _vertices(file: Any, representation: str) -> np.ndarray:
    settings = ifcopenshell.geom.settings()
    settings.set("mesher-linear-deflection", 1e-7)
    for shape in file.by_type("IfcShapeRepresentation"):
        if shape.RepresentationType == representation:
            return np.array(ifcopenshell.geom.create_shape(settings, shape.Items[0]).verts).reshape(-1, 3)
    raise AssertionError(f"no {representation} representation")


def _nearest_stations(vertices: np.ndarray, truth, s_lo: float, s_hi: float) -> np.ndarray:
    """The station of each vertex's nearest point on the kernel curve: a 1 m grid, then a ternary search
    within a metre of the nearest grid station (the curve is unimodal there)."""
    grid = np.arange(s_lo, s_hi + 1.0, 1.0)
    distances = np.linalg.norm(vertices[:, None, :] - truth(grid)[None, :, :], axis=2)
    nearest = grid[distances.argmin(axis=1)]
    lo = np.maximum(nearest - 1.0, s_lo)
    hi = np.minimum(nearest + 1.0, s_hi)
    for _ in range(80):
        third = (hi - lo) / 3.0
        m1, m2 = lo + third, hi - third
        left = np.linalg.norm(truth(m1) - vertices, axis=1) < np.linalg.norm(truth(m2) - vertices, axis=1)
        hi = np.where(left, m2, hi)
        lo = np.where(left, lo, m1)
    return (lo + hi) / 2.0


def _gap_to_curve(vertices: np.ndarray, truth, s_lo: float, s_hi: float) -> float:
    """The largest distance from a vertex to the kernel curve (see `_nearest_stations`)."""
    s = _nearest_stations(vertices, truth, s_lo, s_hi)
    return float(np.linalg.norm(truth(s) - vertices, axis=1).max())


def _planar_truth(alignment):
    horizontal = alignment.horizontal

    def truth(s):
        return horizontal.point(np.asarray(s, dtype=float)) - np.array([E0, N0])

    return truth


def _spatial_truth(alignment):
    horizontal, vertical = alignment.horizontal, alignment.vertical

    def truth(s):
        s = np.asarray(s, dtype=float)
        return np.column_stack([horizontal.point(s) - np.array([E0, N0]), vertical.elevation(s) - H0])

    return truth


def test_every_horizontal_segment_carries_the_kernels_parameters(tmp_path):
    alignment = _alignment(_design())
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentHorizontal"))
    expected = [_kernel_horizontal_expectation(s) for s in alignment.horizontal.segments]
    expected.append(
        {
            "type": "LINE",
            "x": 0.0,
            "y": 0.0,
            "direction": 0.0,
            "length": 0.0,
            "start_radius": 0.0,
            "end_radius": 0.0,
        }
    )
    assert len(segments) == len(expected)
    kinds = {segment.DesignParameters.PredefinedType for segment in segments}
    assert kinds == HORIZONTAL_TYPES
    for segment, want in zip(segments[:-1], expected[:-1], strict=True):
        parameters = segment.DesignParameters
        assert parameters.PredefinedType == want["type"]
        assert abs(parameters.StartPoint.Coordinates[0] - want["x"]) <= PARAMETER_TOLERANCE
        assert abs(parameters.StartPoint.Coordinates[1] - want["y"]) <= PARAMETER_TOLERANCE
        assert abs(parameters.StartDirection - want["direction"]) <= PARAMETER_TOLERANCE
        assert abs(parameters.StartRadiusOfCurvature - want["start_radius"]) <= PARAMETER_TOLERANCE
        assert abs(parameters.EndRadiusOfCurvature - want["end_radius"]) <= PARAMETER_TOLERANCE
        assert abs(parameters.SegmentLength - want["length"]) <= PARAMETER_TOLERANCE


def test_a_right_hand_curve_has_a_negative_radius(tmp_path):
    alignment = _alignment(_design())
    curvatures = [
        float(s.curvature) if isinstance(s, CircularArc) else 0.0 for s in alignment.horizontal.segments
    ]
    assert any(k < 0.0 for k in curvatures), "the fixture must have a right-hand curve"
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentHorizontal"))
    for segment, curvature in zip(segments, curvatures, strict=False):
        parameters = segment.DesignParameters
        if parameters.PredefinedType == "CIRCULARARC":
            assert np.sign(parameters.StartRadiusOfCurvature) == np.sign(1.0 / curvature)


def test_start_dist_along_is_the_distance_from_the_start_not_the_station(tmp_path):
    alignment = _alignment(_design())
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentVertical"))
    starts = [float(s.DesignParameters.StartDistAlong) for s in segments]
    assert starts[0] == pytest.approx(0.0, abs=PARAMETER_TOLERANCE)
    assert starts == sorted(starts)
    station_end = float(alignment.horizontal.station_end)
    assert starts[-1] == pytest.approx(station_end - STATION_START, abs=PARAMETER_TOLERANCE)
    assert station_end - STATION_START < station_end


def test_the_final_zero_length_segment_is_written_in_every_layout(tmp_path):
    alignment = _alignment(_design())
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    horizontal = _segments(file, _layout(file, "IfcAlignmentHorizontal"))[-1].DesignParameters
    vertical = _segments(file, _layout(file, "IfcAlignmentVertical"))[-1].DesignParameters
    cant = _segments(file, _layout(file, "IfcAlignmentCant"))[-1].DesignParameters
    assert float(horizontal.SegmentLength) == 0.0
    assert float(vertical.HorizontalLength) == 0.0
    assert float(cant.HorizontalLength) == 0.0


def _cant_rails(file: Any) -> list[tuple[Any, float, float]]:
    layout = _layout(file, "IfcAlignmentCant")
    rails = []
    for segment in _segments(file, layout):
        parameters = segment.DesignParameters
        rails.append(
            (
                parameters.PredefinedType,
                float(parameters.StartCantLeft),
                float(parameters.StartCantRight),
            )
        )
    return rails


def _curvature_sides(alignment, stations: list[float]) -> list[float]:
    """The side of each cant interval: the sign of the curvature of greatest magnitude inside it, so a ramp
    that
    runs out of a straight into its curve takes the curve's side."""
    sides = []
    for s0, s1 in zip(stations[:-1], stations[1:], strict=True):
        samples = alignment.horizontal.curvature(np.linspace(s0, s1, 41))
        sides.append(float(np.sign(samples[np.argmax(np.abs(samples))])))
    return sides


@pytest.mark.parametrize("pivot", [RotationPivot.LOW_RAIL, RotationPivot.CENTERLINE])
def test_cant_puts_the_low_rail_or_both_rails_on_the_right_sides(tmp_path, pivot):
    alignment = _alignment(_design(pivot))
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    stations = [float(s) for s in alignment.cant.stations]
    sides = _curvature_sides(alignment, stations)
    rails = _cant_rails(file)
    assert len(rails) == len(sides) + 1
    values = np.asarray(alignment.cant.cant_mm) / 1000.0
    for index, (kind, left, right) in enumerate(rails[:-1]):
        assert kind in CANT_TYPES
        cant = float(values[index])
        if cant == 0.0:
            assert abs(left) <= PARAMETER_TOLERANCE and abs(right) <= PARAMETER_TOLERANCE
            continue
        if stations[index + 1] - stations[index] < DEGENERATE_INTERVAL_M:
            continue
        assert sides[index] != 0.0, "a cant interval must lie on a curve"
        outer_is_right = sides[index] > 0.0
        if pivot is RotationPivot.LOW_RAIL:
            outer, inner = (right, left) if outer_is_right else (left, right)
            assert outer == pytest.approx(cant, abs=PARAMETER_TOLERANCE)
            assert abs(inner) <= PARAMETER_TOLERANCE
        else:
            assert abs(abs(left) - cant / 2.0) <= PARAMETER_TOLERANCE
            assert abs(abs(right) - cant / 2.0) <= PARAMETER_TOLERANCE
            assert left * right < 0.0


def test_referents_hold_the_start_and_the_break_stations(tmp_path):
    alignment = _alignment(_design())
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    referents = [r for r in file.by_type("IfcReferent")]
    assert len(referents) == 2
    values = {}
    for referent in referents:
        for relation in file.by_type("IfcRelDefinesByProperties"):
            if referent in relation.RelatedObjects:
                props = {
                    p.Name: p.NominalValue.wrappedValue
                    for p in relation.RelatingPropertyDefinition.HasProperties
                }
                values[referent.Name] = props
    assert values["Start"]["Station"] == pytest.approx(STATION_START, abs=PARAMETER_TOLERANCE)
    assert values["Break 1"]["Station"] == pytest.approx(1002.0, abs=PARAMETER_TOLERANCE)
    assert values["Break 1"]["IncomingStation"] == pytest.approx(998.0, abs=PARAMETER_TOLERANCE)
    assert values["Break 1"]["HasIncreasingStation"] is True


def test_every_horizontal_vertex_lies_within_a_micrometre_of_the_kernel(tmp_path):
    alignment = _alignment(_design(cant=False), parabolic=True)
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    horizontal = alignment.horizontal
    assert {c.kind for c in alignment.vertical.curves} == {"parabolic"}
    composite = _vertices(file, "Curve2D")[:, :2]
    planar = _gap_to_curve(
        composite, _planar_truth(alignment), horizontal.station_start, horizontal.station_end
    )
    assert planar < TOLERANCE_M


def test_every_vertical_vertex_lies_within_a_micrometre_of_the_kernel(tmp_path):
    alignment = _alignment(_design(cant=False), parabolic=True)
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    horizontal = alignment.horizontal
    gradient = _vertices(file, "Curve3D")
    spatial = _gap_to_curve(
        gradient, _spatial_truth(alignment), horizontal.station_start, horizontal.station_end
    )
    assert spatial < TOLERANCE_M


def _kind_of(file: Any, segment: Any) -> str | None:
    for rel in file.by_type("IfcRelDefinesByProperties"):
        pset = rel.RelatingPropertyDefinition
        if segment not in rel.RelatedObjects or pset.Name != "COYPU_Design":
            continue
        for prop in pset.HasProperties:
            if prop.Name == "VerticalCurveKind":
                return prop.NominalValue.wrappedValue
    return None


def test_a_circular_vertical_curve_is_written_as_parabolicarc_with_its_kind_recorded(tmp_path):
    alignment = _alignment(_design(cant=False))
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentVertical"))
    kinds = [s.DesignParameters.PredefinedType for s in segments]
    assert "CIRCULARARC" not in kinds
    assert "CONSTANTGRADIENT" in kinds
    parabolic = [s for s in segments if s.DesignParameters.PredefinedType == "PARABOLICARC"]
    assert len(parabolic) == 1
    assert _kind_of(file, parabolic[0]) == "circular"


def test_a_parabolic_vertical_curve_records_the_parabolic_kind(tmp_path):
    alignment = _alignment(_design(cant=False), parabolic=True)
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentVertical"))
    parabolic = [s for s in segments if s.DesignParameters.PredefinedType == "PARABOLICARC"]
    assert len(parabolic) == 1
    assert _kind_of(file, parabolic[0]) == "parabolic"


def test_a_vertical_parabola_is_as_long_as_its_arc_not_its_horizontal_length(tmp_path):
    alignment = _alignment(_design(cant=False))
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentVertical"))
    index = next(i for i, s in enumerate(segments) if s.DesignParameters.PredefinedType == "PARABOLICARC")
    parameters = segments[index].DesignParameters
    curve = file.by_type("IfcGradientCurve")[0].Segments[index]
    first = float(alignment.horizontal.station_start) + float(parameters.StartDistAlong)
    stations = np.linspace(first, first + float(parameters.HorizontalLength), 200001)
    slope = np.gradient(alignment.vertical.elevation(stations), stations)
    arc = float(np.trapezoid(np.sqrt(1.0 + slope * slope), stations))
    written = float(curve.SegmentLength.wrappedValue)
    assert abs(written - arc) < TOLERANCE_M
    assert abs(written - float(parameters.HorizontalLength)) > 1e-4


def test_a_cant_linear_transition_is_a_clothoid_in_the_cant_plane(tmp_path):
    alignment = _alignment(_design(cant=True))
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentCant"))
    curves = file.by_type("IfcSegmentedReferenceCurve")[0].Segments
    linear = [i for i, s in enumerate(segments) if s.DesignParameters.PredefinedType == "LINEARTRANSITION"]
    assert linear
    for index in linear:
        assert curves[index].ParentCurve.is_a("IfcClothoid")


def test_a_bloss_curve_is_a_third_order_polynomial_spiral(tmp_path):
    alignment = _alignment(_design(cant=False))
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    segments = _segments(file, _layout(file, "IfcAlignmentHorizontal"))
    curves = file.by_type("IfcCompositeCurve")[0].Segments
    bloss = [i for i, s in enumerate(segments) if s.DesignParameters.PredefinedType == "BLOSSCURVE"]
    assert bloss
    for index in bloss:
        assert curves[index].ParentCurve.is_a("IfcThirdOrderPolynomialSpiral")


@pytest.mark.parametrize("pivot", [RotationPivot.LOW_RAIL, RotationPivot.CENTERLINE])
def test_the_cant_curve_is_the_kernels_track_plane_centre(tmp_path, pivot):
    """The 3D cant curve is the kernel's track-plane centre, `frames(...).origin`. Under the low-rail pivot
    the centre rises above the profile; under the centreline pivot it stays on it. The export's reference is
    the mean of the rails on the profile, so it differs from the kernel's rise only by the kernel's `up0.z`,
    which is cos(pitch). The residual is therefore vertical and at most |cant / 2| * (1 - cos(pitch)), a
    formula bound, plus the tolerance."""
    alignment = _alignment(_design(pivot))
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    horizontal = alignment.horizontal
    reference = _vertices(file, "Curve3D")

    def centre(s):
        return frames(alignment, np.asarray(s, dtype=float), pivot).origin - np.array(ORIGIN)

    s = _nearest_stations(reference, centre, horizontal.station_start, horizontal.station_end)
    fr = frames(alignment, s, pivot)
    residual = reference - centre(s)
    bound = np.abs(fr.cant_mm) / 2000.0 * (1.0 - np.cos(np.arctan(fr.gradient)))
    assert np.max(np.abs(residual[:, :2])) < TOLERANCE_M
    assert np.all(np.abs(residual[:, 2]) <= bound + TOLERANCE_M)
    profile = alignment.vertical.elevation(s) - H0
    kernel_rise = centre(s)[:, 2] - profile
    ifc_rise = reference[:, 2] - profile
    if pivot is RotationPivot.LOW_RAIL:
        assert np.max(np.abs(kernel_rise)) > 0.03
        assert np.all(ifc_rise * kernel_rise >= 0.0)
    else:
        assert np.max(np.abs(kernel_rise)) < TOLERANCE_M


def test_the_low_rail_cant_is_on_the_outer_rail_of_the_kernels_curve_side(tmp_path):
    """Mutant: the cant sides swapped (left and right). The side of each interval comes from the kernel's
    `curvature_side` at the interval's peak curvature, so an export with the rails swapped fails here."""
    alignment = _alignment(_design(RotationPivot.LOW_RAIL))
    file = ifcopenshell.open(str(_export(tmp_path, alignment)))
    stations = np.asarray(alignment.cant.stations, dtype=float)
    values = np.asarray(alignment.cant.cant_mm) / 1000.0
    rails = _cant_rails(file)
    checked = 0
    for index in range(len(stations) - 1):
        if max(values[index], values[index + 1]) == 0.0:
            continue
        if stations[index + 1] - stations[index] < DEGENERATE_INTERVAL_M:
            continue
        grid = np.linspace(stations[index], stations[index + 1], 201)
        peak = grid[np.argmax(np.abs(alignment.horizontal.curvature(grid)))]
        side = float(curvature_side(alignment, np.array([peak]))[0])
        assert side != 0.0
        _kind, left, right = rails[index]
        outer, inner = (right, left) if side > 0.0 else (left, right)
        assert outer == pytest.approx(values[index], abs=PARAMETER_TOLERANCE)
        assert abs(inner) <= PARAMETER_TOLERANCE
        checked += 1
    assert checked >= 2


@pytest.mark.parametrize("pivot", [RotationPivot.LOW_RAIL, RotationPivot.CENTERLINE])
def test_the_clean_export_has_no_findings(tmp_path, pivot):
    report = validate(_export(tmp_path, _alignment(_design(pivot))))
    assert report.findings == ()


def _findings(path: Path) -> list[str]:
    return sorted(finding.key for finding in validate(path).findings)


def _moved_start(file: Any, index: int, shift: float = 5.0) -> None:
    """Moves the start of a straight horizontal segment along its own tangent, and shortens it by as much, so
    its
    end stays where it was. Its start and its curve's start move together, so only the gap to the previous
    segment shows."""
    segments = _segments(file, _layout(file, "IfcAlignmentHorizontal"))
    parameters = segments[index].DesignParameters
    assert parameters.PredefinedType == "LINE"
    x, y = parameters.StartPoint.Coordinates
    heading = float(parameters.StartDirection)
    dx, dy = shift * np.cos(heading), shift * np.sin(heading)
    parameters.StartPoint.Coordinates = [float(x + dx), float(y + dy)]
    parameters.SegmentLength = float(parameters.SegmentLength) - shift
    curve = _composite(file).Segments[index]
    cx, cy = curve.Placement.Location.Coordinates
    curve.Placement.Location.Coordinates = [float(cx + dx), float(cy + dy)]
    curve.SegmentLength = file.createIfcLengthMeasure(float(curve.SegmentLength.wrappedValue) - shift)


def _shifted_curve(file: Any, index: int) -> None:
    """Moves only the curve segment, so the segment's business start no longer matches it."""
    composite = _composite(file)
    x, y = composite.Segments[index].Placement.Location.Coordinates[:2]
    composite.Segments[index].Placement.Location.Coordinates = [float(x), float(y + 3.0)]


def _composite(file: Any) -> Any:
    for shape in file.by_type("IfcShapeRepresentation"):
        if shape.RepresentationType == "Curve2D":
            return shape.Items[0]
    raise AssertionError("no Curve2D representation")


def _missing_final(file: Any) -> None:
    layout = _layout(file, "IfcAlignmentHorizontal")
    segments = _segments(file, layout)
    final = segments[-1]
    for relation in file.by_type("IfcRelNests"):
        if relation.RelatingObject == layout:
            relation.RelatedObjects = tuple(segments[:-1])
    file.remove(final)


def _unreferenced(file: Any) -> None:
    for relation in file.by_type("IfcRelReferencedInSpatialStructure"):
        file.remove(relation)


def test_a_moved_start_alone_gives_one_gap_finding(tmp_path):
    path = _export(tmp_path, _alignment(_design(cant=False)), "moved.ifc")
    file = ifcopenshell.open(str(path))
    _moved_start(file, 4)
    file.write(str(path))
    assert _findings(path) == ["ifc.alignment_gap"]


def test_a_missing_final_segment_alone_gives_one_finding(tmp_path):
    path = _export(tmp_path, _alignment(_design(cant=False)), "missing.ifc")
    file = ifcopenshell.open(str(path))
    _missing_final(file)
    file.write(str(path))
    assert _findings(path) == ["ifc.alignment_final_segment"]


def test_an_unreferenced_alignment_alone_gives_one_finding(tmp_path):
    path = _export(tmp_path, _alignment(_design(cant=False)), "unreferenced.ifc")
    file = ifcopenshell.open(str(path))
    _unreferenced(file)
    file.write(str(path))
    assert _findings(path) == ["ifc.alignment_unreferenced"]


def test_a_shifted_curve_segment_alone_gives_one_geometry_finding(tmp_path):
    path = _export(tmp_path, _alignment(_design(cant=False)), "shifted.ifc")
    file = ifcopenshell.open(str(path))
    _shifted_curve(file, 2)
    file.write(str(path))
    assert _findings(path) == ["ifc.alignment_geometry"]


def test_the_four_seeded_defects_give_exactly_four_findings(tmp_path):
    path = _export(tmp_path, _alignment(_design(cant=False)), "seeded.ifc")
    file = ifcopenshell.open(str(path))
    _moved_start(file, 4)
    _shifted_curve(file, 2)
    _unreferenced(file)
    _missing_final(file)
    file.write(str(path))
    assert _findings(path) == [
        "ifc.alignment_final_segment",
        "ifc.alignment_gap",
        "ifc.alignment_geometry",
        "ifc.alignment_unreferenced",
    ]
