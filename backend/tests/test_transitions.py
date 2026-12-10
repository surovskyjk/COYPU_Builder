"""T-165: Bloss and cubic parabola transitions, checked against quadrature and closed forms.

Also covers their LandXML import and the golden pins in `shared/golden/transitions.json`.
"""

from __future__ import annotations

import json
import math
import warnings
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import IntegrationWarning, quad

from coypu_builder.domain.crs import ProjectCRS
from coypu_builder.domain.geometry import BlossCurve as ExportedBloss
from coypu_builder.domain.geometry import CubicParabola as ExportedCubic
from coypu_builder.domain.geometry import RampShape as ExportedRampShape
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.geometry.arc import CircularArc
from coypu_builder.domain.geometry.bloss import BlossCurve
from coypu_builder.domain.geometry.clothoid import Clothoid
from coypu_builder.domain.geometry.cubic_parabola import (
    DEFLECTION_LIMIT_Q,
    CubicParabola,
    arc_length_from_projected,
    projected_length_from_arc,
)
from coypu_builder.domain.geometry.horizontal import HorizontalAlignment, HorizontalSegment
from coypu_builder.domain.geometry.line import Line
from coypu_builder.domain.lrs import frames
from coypu_builder.io.landxml import read_landxml, to_alignment

GOLDEN = Path(__file__).resolve().parents[2] / "shared" / "golden" / "transitions.json"

BLOSS_CASES = [
    (25.0, 0.0, 1 / 50),
    (60.0, 0.01, -0.01),
    (150.0, 1 / 50, 0.0),
    (400.0, -1 / 50, 1 / 80),
    (1000.0, 1 / 50, -1 / 50),
    (1000.0, 0.0, -1 / 50),
    (600.0, 1 / 300, 1 / 50),
    (240.0, -1 / 120, 1 / 300),
    # Long and gentle: the panel rule's worst case. The first is exactly at the one-panel limit
    # (peak curvature × length = 0.25 rad, the panel phase limit), the others need two and three panels.
    (1000.0, 0.0, 2.5e-4),
    (1000.0, 2.5e-4, -2.5e-4),
    (1000.0, 0.0, 6e-4),
    # Peak phase near 1 rad: a single panel at the old phase limit of 1.0 is off by more than 1e-9 m.
    (1000.0, 0.0, 1e-3),
    (1000.0, 1e-3, -1e-3),
]


def _quad(fn, a: float, b: float) -> float:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", IntegrationWarning)
        return quad(fn, a, b, epsabs=1e-14, epsrel=1e-14, limit=2000)[0]


def _bloss_heading(b: BlossCurve, u: float) -> float:
    t = u / b.length
    return (
        b.heading_start
        + b.curvature_start * u
        + (b.curvature_end - b.curvature_start) * b.length * (t**3 - t**4 / 2)
    )


def _check_tangent_consistency(seg, n: int = 25, h: float = 1e-5) -> None:
    s = np.linspace(h, seg.length - h, n)
    derivative = (seg.point(s + h) - seg.point(s - h)) / (2 * h)
    theta = seg.heading(s)
    assert np.allclose(derivative, np.column_stack([np.cos(theta), np.sin(theta)]), atol=1e-7)
    dtheta = (seg.heading(s + h) - seg.heading(s - h)) / (2 * h)
    assert np.allclose(dtheta, seg.curvature(s), atol=1e-7)


def _unit_arc(q: float) -> float:
    """∫₀¹ √(1 + q²τ⁴) dτ by adaptive quadrature."""
    return _quad(lambda t: math.sqrt(1 + q * q * t**4), 0.0, 1.0)


def _projected_by_bisection(length: float, radius: float) -> float:
    """X from L by bisection on the closed-form integrand, independent of the Newton solver."""
    lo, hi = 0.0, length
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        arc = mid * _unit_arc(mid / (2 * radius))
        lo, hi = (mid, hi) if arc < length else (lo, mid)
    return 0.5 * (lo + hi)


# --- Bloss -------------------------------------------------------------------------------------------------


def test_bloss_is_a_horizontal_segment():
    assert isinstance(BlossCurve(0.0, 0.0, 0.0, 100.0, 0.0, 1 / 300), HorizontalSegment)


@pytest.mark.parametrize(("length", "k0", "k1"), BLOSS_CASES)
def test_bloss_positions_agree_with_adaptive_quadrature(length, k0, k1):
    b = BlossCurve(12.0, -7.0, 0.45, length, k0, k1)
    s = np.linspace(0.0, length, 13)
    points = b.point(s)
    for i, si in enumerate(s):
        ix = _quad(lambda u: math.cos(_bloss_heading(b, u)), 0.0, si)
        iy = _quad(lambda u: math.sin(_bloss_heading(b, u)), 0.0, si)
        assert points[i, 0] == pytest.approx(12.0 + ix, abs=1e-9)
        assert points[i, 1] == pytest.approx(-7.0 + iy, abs=1e-9)


@pytest.mark.parametrize(("length", "k0", "k1"), BLOSS_CASES)
def test_bloss_heading_is_the_integral_of_curvature_and_closes_in_closed_form(length, k0, k1):
    b = BlossCurve(0.0, 0.0, 0.3, length, k0, k1)
    for s in (0.0, 0.3 * length, length):
        turned = _quad(lambda u: float(b.curvature(u)[0]), 0.0, s)
        assert b.heading(s)[0] == pytest.approx(0.3 + turned, abs=1e-12)
    assert b.heading_end == pytest.approx(0.3 + length * (k0 + k1) / 2.0, abs=1e-12)


@pytest.mark.parametrize(("length", "k0", "k1"), BLOSS_CASES)
def test_bloss_tangent_and_curvature_are_consistent_with_position(length, k0, k1):
    _check_tangent_consistency(BlossCurve(3.0, 4.0, -0.7, length, k0, k1))


def test_bloss_curvature_and_its_slope_match_line_and_arc_at_both_ends():
    b = BlossCurve(0.0, 0.0, 0.0, 180.0, 0.0, 1 / 300)
    assert b.curvature(0.0)[0] == 0.0
    assert b.curvature(180.0)[0] == pytest.approx(1 / 300, abs=1e-15)
    step = 1e-6 * b.length
    slope_start = (b.curvature(step)[0] - b.curvature(0.0)[0]) / step
    slope_end = (b.curvature(b.length)[0] - b.curvature(b.length - step)[0]) / step
    scale = (1 / 300) / b.length
    assert abs(slope_start) < 1e-5 * scale
    assert abs(slope_end) < 1e-5 * scale


def test_bloss_joins_line_and_arc_with_no_discontinuity():
    line_in = Line(0.0, 0.0, 0.0, 100.0)
    entry = BlossCurve(*line_in.end, line_in.heading_end, 120.0, 0.0, 1 / 300)
    arc = CircularArc(*entry.end, entry.heading_end, 150.0, 1 / 300)
    exit_ = BlossCurve(*arc.end, arc.heading_end, 120.0, 1 / 300, 0.0)
    line_out = Line(*exit_.end, exit_.heading_end, 80.0)
    alignment = HorizontalAlignment((line_in, entry, arc, exit_, line_out))
    for joint in alignment.discontinuities():
        assert joint.gap_m < 1e-9
        assert joint.heading_jump_rad < 1e-12
        assert abs(joint.curvature_jump) < 1e-15


def test_bloss_compound_reversed_end_curvature_is_exact():
    b = BlossCurve(0.0, 0.0, 0.0, 240.0, 1 / 400, -1 / 180)
    assert b.heading_end == pytest.approx(240.0 * (1 / 400 - 1 / 180) / 2.0, abs=1e-12)
    assert b.curvature(240.0)[0] == pytest.approx(-1 / 180, abs=1e-15)


def test_bloss_with_equal_end_curvatures_falls_back_to_line_and_arc():
    line = BlossCurve(10.0, 2.0, 0.4, 30.0, 0.0, 0.0)
    expected_line = Line(10.0, 2.0, 0.4, 30.0)
    s = np.linspace(0.0, 30.0, 7)
    assert np.allclose(line.point(s), expected_line.point(s), atol=1e-12, rtol=0.0)
    assert line.kind == "bloss"

    arc = BlossCurve(0.0, 0.0, 0.0, 50.0, 1 / 400, 1 / 400)
    expected_arc = CircularArc(0.0, 0.0, 0.0, 50.0, 1 / 400)
    s_arc = np.linspace(0.0, 50.0, 7)
    assert np.allclose(arc.point(s_arc), expected_arc.point(s_arc), atol=1e-12, rtol=0.0)


@pytest.mark.parametrize("length", [0.0, -5.0, math.inf, math.nan])
def test_bloss_rejects_a_bad_length(length):
    with pytest.raises(ValueError):
        BlossCurve(0.0, 0.0, 0.0, length, 0.0, 1 / 300)


def test_bloss_empty_input_returns_empty_results():
    b = BlossCurve(0.0, 0.0, 0.0, 100.0, 0.0, 1 / 300)
    empty = np.array([])
    assert b.point(empty).shape == (0, 2)
    assert b.heading(empty).shape == (0,)
    assert b.curvature(empty).shape == (0,)


# --- Cubic parabola ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("length", "radius"),
    [(20.0, 30.0), (80.0, 300.0), (300.0, 150.0), (1000.0, 600.0), (1000.0, 20.0), (1000.0, 1.0)],
)
def test_projected_length_round_trip_and_arc_length_agree_with_quadrature(length, radius):
    x_proj = projected_length_from_arc(length, radius)
    assert arc_length_from_projected(x_proj, radius) == pytest.approx(length, abs=1e-12)
    assert x_proj * _unit_arc(x_proj / (2 * radius)) == pytest.approx(length, abs=1e-12)
    assert x_proj == pytest.approx(_projected_by_bisection(length, radius), abs=1e-9)


def test_the_closed_form_arc_integral_is_the_hypergeometric_function():
    # The module evaluates ∫₀ᵗ √(1+q²τ⁴) dτ as t·₂F₁(−½, ¼; 5/4; −q²t⁴); check the identity at large q.
    from scipy.special import hyp2f1

    for q, t in ((0.3, 0.7), (8.0, 1.0), (38.0, 0.9)):
        closed = t * hyp2f1(-0.5, 0.25, 1.25, -(q * q) * t**4)
        numeric = _quad(lambda v, q=q: math.sqrt(1 + q * q * v**4), 0.0, t)
        assert closed == pytest.approx(numeric, rel=1e-12)


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_cubic_entry_points_follow_the_closed_form_parabola(sign):
    length, radius, heading = 120.0, 300.0, 0.3
    c = CubicParabola(5.0, -2.0, heading, length, radius, sign, False)
    x_proj = c.projected_length
    local = c.point(np.linspace(0.0, length, 21)) - c.start
    cos_h, sin_h = math.cos(heading), math.sin(heading)
    along = cos_h * local[:, 0] + sin_h * local[:, 1]
    across = -sin_h * local[:, 0] + cos_h * local[:, 1]
    assert np.allclose(across, sign * along**3 / (6 * radius * x_proj), atol=1e-12, rtol=0.0)
    q = x_proj / (2 * radius)
    for x_local, s_true in zip(along[1:], np.linspace(0.0, length, 21)[1:], strict=True):
        arc = x_proj * _quad(lambda t: math.sqrt(1 + q * q * t**4), 0.0, x_local / x_proj)
        assert arc == pytest.approx(s_true, abs=1e-11)


def test_cubic_end_curvature_and_heading_are_the_exact_arc_end_values():
    c = CubicParabola(0.0, 0.0, -0.4, 150.0, 250.0, 1.0, False)
    q = c.projected_length / (2 * 250.0)
    assert c.curvature_end == pytest.approx((1 / 250.0) * (1 + q * q) ** -1.5, rel=1e-14)
    assert abs(c.curvature_end - 1 / 250.0) > 1e-4 / 250.0
    assert c.curvature(150.0)[0] == pytest.approx(c.curvature_end, rel=1e-12)
    assert c.heading_end == pytest.approx(-0.4 + math.atan(q), abs=1e-12)


@pytest.mark.parametrize("is_exit", [False, True])
@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_cubic_tangent_and_curvature_are_consistent_with_position(sign, is_exit):
    _check_tangent_consistency(CubicParabola(-3.0, 8.0, 0.9, 130.0, 260.0, sign, is_exit))


def test_cubic_entry_starts_tangent_to_its_straight():
    c = CubicParabola(0.0, 0.0, 0.2, 100.0, 300.0, 1.0, False)
    assert c.heading(0.0)[0] == pytest.approx(0.2, abs=1e-15)
    assert c.curvature(0.0)[0] == 0.0
    assert c.start.tolist() == [0.0, 0.0]


def test_cubic_exit_curvature_and_geometry_are_the_mirror_of_the_entry():
    length, radius = 110.0, 260.0
    entry = CubicParabola(0.0, 0.0, 0.0, length, radius, 1.0, False)
    exit_ = CubicParabola(0.0, 0.0, 0.0, length, radius, 1.0, True)
    v = np.linspace(0.0, length, 23)
    assert np.allclose(exit_.curvature(length - v), entry.curvature(v), atol=1e-15, rtol=0.0)
    rho = entry.heading_end + math.pi
    cos_r, sin_r = math.cos(rho), math.sin(rho)
    fx, fy = exit_.point(length - v).T
    back = np.column_stack([cos_r * fx + sin_r * fy, sin_r * fx - cos_r * fy])
    assert np.allclose(back, entry.point(v) - entry.end, atol=1e-9, rtol=0.0)


def test_cubic_exit_starts_at_its_straight_and_ends_with_the_closed_form_heading():
    c = CubicParabola(4.0, 4.0, -1.0, 90.0, 180.0, -1.0, True)
    q = c.projected_length / (2 * 180.0)
    assert c.start.tolist() == [4.0, 4.0]
    assert c.heading(0.0)[0] == pytest.approx(-1.0, abs=1e-15)
    assert c.curvature_start == pytest.approx(-c.arc_end_curvature, rel=1e-15)
    assert c.curvature_end == 0.0
    assert c.heading_end == pytest.approx(-1.0 - math.atan(q), abs=1e-12)


def test_cubic_meets_its_arc_with_the_reported_curvature_step():
    line_in = Line(0.0, 0.0, 0.0, 60.0)
    entry = CubicParabola(*line_in.end, line_in.heading_end, 120.0, 300.0, 1.0, False)
    arc = CircularArc(*entry.end, entry.heading_end, 200.0, 1 / 300)
    alignment = HorizontalAlignment((line_in, entry, arc))
    joint = alignment.discontinuities()[1]
    assert joint.gap_m < 1e-9
    assert joint.heading_jump_rad < 1e-12
    expected_step = 1 / 300 - (1 / 300) * (1 + (entry.projected_length / 600.0) ** 2) ** -1.5
    assert joint.curvature_jump == pytest.approx(expected_step, abs=1e-15)
    assert 0.0 < joint.curvature_jump < 0.1 / 300.0


def test_cubic_curvature_peaks_inside_the_element_only_past_the_deflection_limit():
    below = CubicParabola(0.0, 0.0, 0.0, 100.0, 300.0, 1.0, False)
    assert below.projected_length / (2 * 300.0) < DEFLECTION_LIMIT_Q
    s = np.linspace(0.0, below.length, 400)
    assert np.all(np.diff(below.curvature(s)) >= 0.0)
    above = CubicParabola(0.0, 0.0, 0.0, 100.0, 50.0, 1.0, False)
    assert above.projected_length / (2 * 50.0) > DEFLECTION_LIMIT_Q
    peak = above.curvature(np.linspace(0.0, above.length, 4001))
    assert np.argmax(peak) < 4000
    assert peak.max() > above.curvature_end


@pytest.mark.parametrize(
    ("length", "radius", "sign"),
    [(0.0, 300.0, 1.0), (100.0, 0.0, 1.0), (100.0, math.inf, 1.0), (100.0, 300.0, 0.5)],
)
def test_cubic_rejects_bad_inputs(length, radius, sign):
    with pytest.raises(ValueError):
        CubicParabola(0.0, 0.0, 0.0, length, radius, sign, False)


def test_cubic_is_a_horizontal_segment():
    assert isinstance(CubicParabola(0.0, 0.0, 0.0, 100.0, 300.0, 1.0, False), HorizontalSegment)


@pytest.mark.parametrize("is_exit", [False, True])
def test_cubic_empty_input_returns_empty_results(is_exit):
    c = CubicParabola(0.0, 0.0, 0.0, 100.0, 300.0, 1.0, is_exit)
    empty = np.array([])
    assert c.point(empty).shape == (0, 2)
    assert c.heading(empty).shape == (0,)
    assert c.curvature(empty).shape == (0,)


def test_geometry_package_exports_the_new_names():
    assert ExportedBloss is BlossCurve
    assert ExportedCubic is CubicParabola
    assert ExportedRampShape.BLOSS.value == "bloss"


# --- Alignments through lrs.frames -------------------------------------------------------------------------


def _assert_frames_continuous(horizontal: HorizontalAlignment, step: float = 0.01) -> None:
    alignment = Alignment.flat(horizontal)
    s = np.arange(horizontal.station_start, horizontal.station_end + step / 2, step)
    origin = frames(alignment, s).origin[:, :2]
    jumps = np.hypot(*np.diff(origin, axis=0).T)
    assert float(np.max(jumps)) <= step + 1e-9
    joints = list(zip(horizontal.segments[:-1], horizontal.segments[1:], strict=True))
    for joint_station, (before, after) in zip(horizontal.stations[1:-1], joints, strict=True):
        at = frames(alignment, np.array([joint_station])).origin[0, :2]
        assert np.hypot(*(at - before.end)) < 1e-9
        assert np.hypot(*(at - after.start)) < 1e-9


def test_bloss_alignment_straight_bloss_arc_bloss_straight_is_continuous_through_frames():
    line_in = Line(0.0, 0.0, 0.0, 100.0)
    entry = BlossCurve(*line_in.end, line_in.heading_end, 120.0, 0.0, 1 / 300)
    arc = CircularArc(*entry.end, entry.heading_end, 150.0, 1 / 300)
    exit_ = BlossCurve(*arc.end, arc.heading_end, 120.0, 1 / 300, 0.0)
    line_out = Line(*exit_.end, exit_.heading_end, 80.0)
    _assert_frames_continuous(HorizontalAlignment((line_in, entry, arc, exit_, line_out)))


def test_cubic_alignment_straight_cubic_arc_cubic_straight_is_continuous_through_frames():
    line_in = Line(0.0, 0.0, 0.0, 100.0)
    entry = CubicParabola(*line_in.end, line_in.heading_end, 120.0, 300.0, 1.0, False)
    arc = CircularArc(*entry.end, entry.heading_end, 150.0, -1 / 300)
    exit_ = CubicParabola(*arc.end, arc.heading_end, 120.0, 300.0, -1.0, True)
    line_out = Line(*exit_.end, exit_.heading_end, 80.0)
    _assert_frames_continuous(HorizontalAlignment((line_in, entry, arc, exit_, line_out)))


# --- LandXML ----------------------------------------------------------------------------------------------

LANDXML_CRS = ProjectCRS("EPSG:32633")


def _landxml_chain():
    """A straight, a Bloss entry, an arc, a cubic parabola exit and a straight, built from the domain."""
    line_in = Line(0.0, 0.0, 0.0, 100.0)
    bloss = BlossCurve(*line_in.end, line_in.heading_end, 120.0, 0.0, 1 / 300)
    arc = CircularArc(*bloss.end, bloss.heading_end, 150.0, 1 / 300)
    cubic = CubicParabola(*arc.end, arc.heading_end, 90.0, 300.0, 1.0, True)
    line_out = Line(*cubic.end, cubic.heading_end, 50.0)
    return line_in, bloss, arc, cubic, line_out


def _pair(point) -> str:
    """LandXML's native order is north then east."""
    return f"{float(point[1])!r} {float(point[0])!r}"


def _line_row(sta: float, seg: Line) -> str:
    return (
        f'<Line staStart="{sta!r}" length="{seg.length!r}">'
        f"<Start>{_pair(seg.start)}</Start><End>{_pair(seg.end)}</End></Line>"
    )


def _spiral_row(sta: float, seg, spi_type: str, radius_start: str, radius_end: str, rot: str = "ccw") -> str:
    return (
        f'<Spiral staStart="{sta!r}" length="{seg.length!r}" radiusStart="{radius_start}" '
        f'radiusEnd="{radius_end}" rot="{rot}" spiType="{spi_type}">'
        f"<Start>{_pair(seg.start)}</Start><End>{_pair(seg.end)}</End></Spiral>"
    )


def _curve_row(sta: float, arc: CircularArc, rot: str) -> str:
    return (
        f'<Curve staStart="{sta!r}" length="{arc.length!r}" radius="{abs(1 / arc.curvature)!r}" rot="{rot}">'
        f"<Start>{_pair(arc.start)}</Start><Center>{_pair(arc.center)}</Center>"
        f"<End>{_pair(arc.end)}</End></Curve>"
    )


def _document(rows: list[str]) -> bytes:
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">'
        '<Application name="COYPU synthetic" version="1"/>'
        '<Alignments><Alignment name="synthetic_spirals" staStart="0">'
        f"<CoordGeom>{''.join(rows)}</CoordGeom></Alignment></Alignments></LandXML>"
    )
    return text.encode("utf-8")


def _landxml_text(spi_type: str = "bloss", cubic_type: str = "cubicParabola") -> bytes:
    line_in, bloss, arc, cubic, line_out = _landxml_chain()
    sta = [0.0]
    for seg in (line_in, bloss, arc, cubic):
        sta.append(sta[-1] + seg.length)
    return _document(
        [
            _line_row(sta[0], line_in),
            _spiral_row(sta[1], bloss, spi_type, "INF", "300"),
            _curve_row(sta[2], arc, "ccw"),
            _spiral_row(sta[3], cubic, cubic_type, "300", "INF"),
            _line_row(sta[4], line_out),
        ]
    )


def _convert(text: bytes):
    return to_alignment(read_landxml(text)[0], LANDXML_CRS)


def test_landxml_spiral_types_map_to_the_new_elements_and_stations_match_lengths():
    raw = read_landxml(_landxml_text())
    assert len(raw) == 1
    result = to_alignment(raw[0], LANDXML_CRS)
    horizontal = result.alignment.horizontal
    assert [seg.kind for seg in horizontal.segments] == ["line", "bloss", "arc", "cubic_parabola", "line"]
    lengths = [seg.length for seg in horizontal.segments]
    assert np.allclose(np.diff(horizontal.stations), lengths, rtol=0.0, atol=1e-9)
    assert horizontal.stations[0] == pytest.approx(0.0)
    cubic = horizontal.segments[3]
    assert cubic.is_exit and cubic.radius == pytest.approx(300.0)
    assert cubic.length == pytest.approx(90.0, abs=1e-9)
    bloss = horizontal.segments[1]
    assert bloss.curvature_start == 0.0 and bloss.curvature_end == pytest.approx(1 / 300)
    assert result.report.max_end_deviation_m < 1e-6
    assert result.report.warnings == []


def test_landxml_points_reproduce_the_domain_geometry():
    _, bloss, arc, cubic, _ = _landxml_chain()
    converted = _convert(_landxml_text()).alignment.horizontal
    for ours, theirs in zip(converted.segments[1:4], (bloss, arc, cubic), strict=True):
        s = np.linspace(0.0, theirs.length, 9)
        assert np.allclose(ours.point(s), theirs.point(s), atol=1e-6, rtol=0.0)


def test_landxml_other_spiral_types_keep_the_clothoid_reading():
    result = _convert(_landxml_text(spi_type="biquadratic"))
    segments = result.alignment.horizontal.segments
    assert isinstance(segments[1], Clothoid)
    assert segments[1].kind == "clothoid"


def test_landxml_bloss_is_not_read_as_a_clothoid():
    segments = _convert(_landxml_text()).alignment.horizontal.segments
    assert segments[1].kind == "bloss"
    assert not isinstance(segments[1], Clothoid)


def test_landxml_an_unknown_spiral_type_warns_and_is_read_as_a_clothoid():
    result = _convert(_landxml_text(spi_type="biquadratic"))
    assert result.alignment.horizontal.segments[1].kind == "clothoid"
    matches = [w for w in result.report.warnings if "biquadratic" in w]
    assert len(matches) == 1
    assert matches[0].startswith("Spiral 1 has spiType 'biquadratic'")


def test_landxml_rev_bloss_maps_to_a_bloss_in_any_case():
    for spelling in ("revBloss", "revbloss", "REVBLOSS"):
        segments = _convert(_landxml_text(spi_type=spelling)).alignment.horizontal.segments
        assert segments[1].kind == "bloss", spelling
        assert segments[1].curvature_end == pytest.approx(1 / 300)
    assert not _convert(_landxml_text(spi_type="revBloss")).report.warnings


def test_landxml_mixed_case_spiral_types_are_matched():
    result = _convert(_landxml_text(spi_type="BLOSS", cubic_type="CubicParabola"))
    segments = result.alignment.horizontal.segments
    assert [seg.kind for seg in segments] == ["line", "bloss", "arc", "cubic_parabola", "line"]


def _with_cubic_radii(radius_start: str, radius_end: str) -> bytes:
    """The synthetic chain with the cubic's radii replaced; the cubic is the only element with them."""
    text = _landxml_text().decode("utf-8")
    old = 'radiusStart="300" radiusEnd="INF"'
    return text.replace(old, f'radiusStart="{radius_start}" radiusEnd="{radius_end}"').encode("utf-8")


def test_landxml_cubic_parabola_with_both_radii_finite_is_a_clothoid_with_a_warning():
    result = _convert(_with_cubic_radii("300", "200"))
    assert result.alignment.horizontal.segments[3].kind == "clothoid"
    matches = [w for w in result.report.warnings if w.startswith("Spiral 3 is a cubicParabola")]
    assert len(matches) == 1 and "compound" in matches[0] and "clothoid" in matches[0]


def test_landxml_cubic_parabola_with_both_ends_straight_is_a_clothoid_with_a_warning():
    result = _convert(_with_cubic_radii("INF", "INF"))
    assert result.alignment.horizontal.segments[3].kind == "clothoid"
    matches = [w for w in result.report.warnings if w.startswith("Spiral 3 is a cubicParabola")]
    assert len(matches) == 1 and "both ends are straight" in matches[0] and "clothoid" in matches[0]


def test_landxml_a_clockwise_cubic_entry_honours_its_rotation():
    straight = Line(0.0, 0.0, 0.0, 100.0)
    entry = CubicParabola(*straight.end, straight.heading_end, 120.0, 300.0, -1.0, False)
    arc = CircularArc(*entry.end, entry.heading_end, 150.0, -1 / 300)
    out = Line(*arc.end, arc.heading_end, 50.0)
    sta = [0.0, 100.0, 220.0, 370.0]
    text = _document(
        [
            _line_row(sta[0], straight),
            _spiral_row(sta[1], entry, "cubicParabola", "INF", "300", rot="cw"),
            _curve_row(sta[2], arc, "cw"),
            _line_row(sta[3], out),
        ]
    )
    converted = _convert(text).alignment.horizontal.segments[1]
    assert isinstance(converted, CubicParabola)
    assert converted.curvature_sign == -1.0
    assert converted.curvature_end < 0.0
    s = np.linspace(0.0, entry.length, 9)
    assert np.allclose(converted.point(s), entry.point(s), atol=1e-6, rtol=0.0)


def test_landxml_a_zero_radius_start_is_a_straight_for_a_cubic_entry():
    straight = Line(0.0, 0.0, 0.0, 100.0)
    entry = CubicParabola(*straight.end, straight.heading_end, 120.0, 300.0, 1.0, False)
    arc = CircularArc(*entry.end, entry.heading_end, 150.0, 1 / 300)
    out = Line(*arc.end, arc.heading_end, 50.0)
    sta = [0.0, 100.0, 220.0, 370.0]
    text = _document(
        [
            _line_row(sta[0], straight),
            _spiral_row(sta[1], entry, "cubicParabola", "0", "300"),
            _curve_row(sta[2], arc, "ccw"),
            _line_row(sta[3], out),
        ]
    )
    result = _convert(text)
    converted = result.alignment.horizontal.segments[1]
    assert isinstance(converted, CubicParabola)
    assert converted.is_exit is False
    assert converted.curvature_start == 0.0
    s = np.linspace(0.0, entry.length, 9)
    assert np.allclose(converted.point(s), entry.point(s), atol=1e-6, rtol=0.0)


def test_landxml_a_negative_cubic_radius_follows_the_clothoid_sign_convention():
    straight = Line(0.0, 0.0, 0.0, 100.0)
    rows = [
        _line_row(0.0, straight),
        _spiral_row(100.0, Line(*straight.end, 0.0, 120.0), "cubicParabola", "INF", "-300"),
    ]
    result = _convert(_document(rows + [_line_row(220.0, Line(*straight.end, 0.0, 50.0))]))
    cubic = result.alignment.horizontal.segments[1]
    assert isinstance(cubic, CubicParabola)
    assert cubic.radius == pytest.approx(300.0)
    assert cubic.curvature_sign == -1.0


def test_landxml_a_cubic_past_the_deflection_limit_warns_and_is_kept():
    straight = Line(0.0, 0.0, 0.0, 100.0)
    entry = CubicParabola(*straight.end, straight.heading_end, 110.0, 50.0, 1.0, False)
    rows = [
        _line_row(0.0, straight),
        _spiral_row(100.0, entry, "cubicParabola", "INF", "50"),
        _line_row(210.0, Line(*entry.end, entry.heading_end, 50.0)),
    ]
    result = _convert(_document(rows))
    assert isinstance(result.alignment.horizontal.segments[1], CubicParabola)
    assert any("past the 24.09 degree limit" in w for w in result.report.warnings)


def test_landxml_a_cubic_within_the_deflection_limit_does_not_warn():
    assert not _convert(_landxml_text()).report.warnings


# --- Golden pins -------------------------------------------------------------------------------------------


def _golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_golden_bloss_values_are_reproduced():
    for case in _golden()["bloss"]:
        b = BlossCurve(
            case["start_x"],
            case["start_y"],
            case["heading_start"],
            case["length"],
            case["curvature_start"],
            case["curvature_end"],
        )
        for sample in case["samples"]:
            assert b.point(sample["s"])[0].tolist() == pytest.approx(sample["point"], abs=1e-9), case["name"]
            assert b.heading(sample["s"])[0] == pytest.approx(sample["heading"], abs=1e-12), case["name"]
            assert b.curvature(sample["s"])[0] == pytest.approx(sample["curvature"], abs=1e-12), case["name"]
        assert b.end.tolist() == pytest.approx(case["end"]["point"], abs=1e-9), case["name"]
        assert b.heading_end == pytest.approx(case["end"]["heading"], abs=1e-12), case["name"]


def test_golden_cubic_parabola_values_are_reproduced():
    for case in _golden()["cubic_parabola"]:
        c = CubicParabola(
            case["start_x"],
            case["start_y"],
            case["heading_start"],
            case["length"],
            case["radius"],
            case["curvature_sign"],
            case["is_exit"],
        )
        assert c.projected_length == pytest.approx(case["projected_length"], abs=1e-12), case["name"]
        assert c.arc_end_curvature == pytest.approx(case["arc_end_curvature"], rel=1e-14), case["name"]
        for sample in case["samples"]:
            assert c.point(sample["s"])[0].tolist() == pytest.approx(sample["point"], abs=1e-9), case["name"]
            assert c.heading(sample["s"])[0] == pytest.approx(sample["heading"], abs=1e-12), case["name"]
            assert c.curvature(sample["s"])[0] == pytest.approx(sample["curvature"], abs=1e-12), case["name"]
        assert c.end.tolist() == pytest.approx(case["end"]["point"], abs=1e-9), case["name"]
        assert c.heading_end == pytest.approx(case["end"]["heading"], abs=1e-12), case["name"]


def test_golden_projected_length_relation_is_reproduced():
    for row in _golden()["projected_length"]:
        x_proj = projected_length_from_arc(row["length"], row["radius"])
        assert x_proj == pytest.approx(row["projected_length"], abs=1e-12)
        assert arc_length_from_projected(x_proj, row["radius"]) == pytest.approx(row["length"], abs=1e-12)
        assert row["length_from_projected"] == pytest.approx(row["length"], abs=1e-12)
