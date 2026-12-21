"""Derivation of an AlignmentDesign from an imported alignment, and the golden pin (ADR 0015 decision 7)."""

import importlib.util
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from coypu_design.alignment import derive, vertical_design
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    TransitionSpec,
    curve_stations,
    evaluate,
    evaluate_full,
)
from coypu_design.alignment.edits import move_pi
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile, RotationPivot
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve
from coypu_kernel.modes import Mode

derive_module = importlib.import_module("coypu_design.alignment.derive")
ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "shared" / "golden" / "alignment_design.json"


def _make_golden_module():
    spec = importlib.util.spec_from_file_location("make_golden_under_test", ROOT / "tools" / "make_golden.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _golden():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def _clo(length):
    return TransitionSpec("clothoid", length)


def _sample_design(cant=(), vpi_radius=None):
    return AlignmentDesign(
        id="roundtrip",
        name="roundtrip",
        mode=Mode.HEAVY_RAIL,
        station_start=250.0,
        pis=(
            PI(0.0, 0.0, None),
            PI(900.0, 0.0, 350.0, _clo(90.0), _clo(50.0)),
            PI(1300.0, 500.0, 260.0, _clo(60.0), _clo(70.0)),
            PI(1100.0, 1100.0, None),
        ),
        vpis=(VPI(250.0, 120.0), VPI(1200.0, 124.0, vpi_radius), VPI(2300.0, 118.0)),
        cant=tuple(cant),
        pivot=RotationPivot.LOW_RAIL,
    )


def _pis_match(a, b, tol):
    assert len(a.pis) == len(b.pis)
    for x, y in zip(a.pis, b.pis, strict=True):
        assert abs(x.e - y.e) < tol and abs(x.n - y.n) < tol
        if x.radius is None:
            assert y.radius is None
        else:
            assert y.radius == pytest.approx(x.radius, abs=tol)
        assert y.entry.length == pytest.approx(x.entry.length, abs=tol)
        assert y.exit.length == pytest.approx(x.exit.length, abs=tol)


def test_kralupy_derivation_is_within_tolerance(kralupy):
    result = derive(kralupy.alignment)
    assert result.unrepresented == []
    assert result.element_report == ()
    assert result.design is not None
    assert len(result.design.pis) == 18
    assert len(result.design.vpis) == 12
    assert result.design.cant == ()
    assert result.max_deviation.position_m <= 1e-3
    assert result.max_deviation.station_m <= 1e-3
    assert result.max_deviation.height_m <= 1e-4


def test_kralupy_derivation_matches_the_golden_pin(kralupy):
    pinned = _golden()["kralupy"]
    result = derive(kralupy.alignment)
    assert result.design is not None
    assert pinned["within_tolerance"] is True
    assert pinned["unrepresented"] == []
    assert result.max_deviation.position_m == pytest.approx(pinned["max_deviation"]["position_m"], abs=1e-6)
    assert result.max_deviation.station_m == pytest.approx(pinned["max_deviation"]["station_m"], abs=1e-6)
    assert result.max_deviation.height_m == pytest.approx(pinned["max_deviation"]["height_m"], abs=1e-6)
    for got, want in zip(result.design.pis, pinned["pis"], strict=True):
        assert got.e == pytest.approx(want["e"], abs=1e-6)
        assert got.n == pytest.approx(want["n"], abs=1e-6)
        assert got.radius == (None if want["radius"] is None else pytest.approx(want["radius"], abs=1e-6))
        assert got.entry.length == pytest.approx(want["entry"]["length"], abs=1e-6)
        assert got.exit.length == pytest.approx(want["exit"]["length"], abs=1e-6)
    for got, want in zip(result.design.vpis, pinned["vpis"], strict=True):
        assert got.station == pytest.approx(want["station"], abs=1e-6)
        assert got.height == pytest.approx(want["height"], abs=1e-6)


@pytest.mark.parametrize("name", ["symmetric", "asymmetric"])
def test_synthetic_golden_is_reproduced_by_the_evaluator(name):
    golden = _golden()
    maker = _make_golden_module()
    design = maker._synthetic_symmetric() if name == "symmetric" else maker._synthetic_asymmetric()
    entry = next(item for item in golden["synthetic"] if item["name"] == design.name)
    aln = evaluate(design)
    assert aln.length == pytest.approx(entry["length"], abs=1e-6)
    assert aln.station_end == pytest.approx(entry["station_end"], abs=1e-6)
    assert [seg.kind for seg in aln.horizontal.segments] == entry["segment_kinds"]
    assert np.allclose(aln.horizontal.stations, entry["stations"], rtol=0.0, atol=1e-6)
    for sample in entry["samples"]:
        fr = maker._design_samples(aln, [sample["station"]])[0]
        assert np.allclose(fr["origin"], sample["origin"], rtol=0.0, atol=1e-6)
        assert fr["heading"] == pytest.approx(sample["heading"], abs=1e-6)
        assert fr["curvature"] == pytest.approx(sample["curvature"], abs=1e-9)
        assert fr["elevation"] == pytest.approx(sample["elevation"], abs=1e-6)
        assert fr["roll"] == pytest.approx(sample["roll"], abs=1e-9)


@pytest.mark.parametrize("name", ["symmetric", "asymmetric"])
def test_synthetic_golden_span_is_reproduced_by_move_pi(name):
    golden = _golden()
    maker = _make_golden_module()
    design = maker._synthetic_symmetric() if name == "symmetric" else maker._synthetic_asymmetric()
    entry = next(item for item in golden["synthetic"] if item["name"] == design.name)
    edit = entry["edit"]
    result = move_pi(
        design, edit["move_pi"], design.pis[edit["move_pi"]].e + 25.0, design.pis[edit["move_pi"]].n - 10.0
    )
    moved, span = result.design, result.span
    assert span.delta == pytest.approx(edit["delta"], abs=1e-6)
    assert list(span.before) == pytest.approx(edit["before"], abs=1e-6)
    assert list(span.after) == pytest.approx(edit["after"], abs=1e-6)
    assert evaluate(moved).length == pytest.approx(edit["length_after"], abs=1e-6)


@pytest.mark.parametrize(
    "cant, vpi_radius",
    [((), None), ((CurveCant(1, 90.0),), None), ((CurveCant(2, 60.0),), 5000.0)],
    ids=["plain", "cant", "vpi-radius"],
)
def test_a_designed_alignment_derives_back_to_its_own_pis(cant, vpi_radius):
    original = _sample_design(cant=cant, vpi_radius=vpi_radius)
    aln = evaluate(original)
    result = derive(aln)
    assert result.design is not None, result.element_report
    assert result.unrepresented == []
    assert result.max_deviation.position_m <= 1e-6
    assert result.max_deviation.station_m <= 1e-6
    _pis_match(original, result.design, 1e-6)
    assert len(result.design.vpis) == len(original.vpis)
    for got, want in zip(result.design.vpis, original.vpis, strict=True):
        assert got.station == pytest.approx(want.station, abs=1e-6)
        assert got.height == pytest.approx(want.height, abs=1e-6)
        assert got.radius == (None if want.radius is None else pytest.approx(want.radius, abs=1e-6))
    assert len(result.design.cant) == len(original.cant)
    for got, want in zip(result.design.cant, original.cant, strict=True):
        assert got.pi_index == want.pi_index
        assert got.cant_mm == pytest.approx(want.cant_mm, abs=1e-6)


def test_an_alignment_with_no_straight_has_no_tangent_to_take_and_is_reported():
    aln = Alignment.flat(HorizontalAlignment([CircularArc(0.0, 0.0, 0.0, 300.0, 1.0 / 400.0)]))
    result = derive(aln)
    assert result.design is None
    assert "no straight element" in result.unrepresented[0]


def test_an_alignment_that_ends_on_a_curve_is_reported_not_guessed():
    segments = [Line(0.0, 0.0, 0.0, 500.0), CircularArc(500.0, 0.0, 0.0, 300.0, 1.0 / 400.0)]
    result = derive(Alignment.flat(HorizontalAlignment(segments)))
    assert result.design is None
    assert any("ends the alignment on a curve" in text for text in result.unrepresented)


def test_the_element_report_names_the_element_of_a_failing_comparison(monkeypatch):
    aln = evaluate(_sample_design())
    real = derive_module._intersect
    monkeypatch.setattr(derive_module, "_intersect", lambda a, b: real(a, b) + np.array([0.0, 0.01]))
    result = derive(aln)
    assert result.design is None
    assert result.element_report
    assert result.element_report[0].startswith("element ")
    assert "position" in result.element_report[0] and "mm" in result.element_report[0]


def test_the_derived_design_is_a_design_and_not_the_alignment():
    aln = evaluate(_sample_design())
    result = derive(aln, pos_tol=1e-6, sta_tol=1e-6, h_tol=1e-6)
    assert isinstance(result.design, AlignmentDesign)
    assert result.design.id != "roundtrip"
    s0, s1 = curve_stations(evaluate_full(result.design), 1)
    assert s0 < s1


def test_the_station_allowance_grows_with_distance_by_sta_rel():
    aln = evaluate(_sample_design())
    h = aln.horizontal
    scale = 1.0 + 5e-8
    cum = np.concatenate([[0.0], np.cumsum([seg.length for seg in h.segments])])
    stretched_h = HorizontalAlignment(
        h.segments, station_start=aln.station_start, station_bounds=aln.station_start + cum * scale
    )
    v = aln.vertical
    stretched_v = VerticalAlignment(v.pvi_stations * scale, v.pvi_elevations)
    source = Alignment(stretched_h, stretched_v, aln.cant, name=aln.name, mode=aln.mode)
    assert derive(source, sta_tol=0.0, sta_rel=0.0).design is None
    assert derive(source, sta_tol=0.0, sta_rel=1e-7).design is not None


def test_the_station_drift_is_the_rebuilt_end_less_the_source_end(kralupy):
    result = derive(kralupy.alignment)
    assert result.design is not None
    rebuilt_end = evaluate(result.design).station_end
    assert result.station_drift == pytest.approx(rebuilt_end - kralupy.alignment.station_end, abs=1e-9)


def test_a_last_vpi_within_tolerance_of_the_end_is_snapped_to_the_rebuilt_end():
    design = _sample_design()
    end = evaluate(design).station_end
    near_end = replace(design, vpis=design.vpis[:-1] + (VPI(end - 0.0005, design.vpis[-1].height),))
    result = derive(evaluate(near_end))
    assert result.design is not None
    assert result.design.vpis[-1].station == pytest.approx(evaluate(result.design).station_end, abs=1e-9)


def test_cant_ramps_are_measured_from_the_profile_not_copied_from_the_transitions():
    design = replace(_sample_design(), cant=(CurveCant(1, 90.0, ramp_in=(40.0, None)),))
    result = derive(evaluate(design))
    assert result.design is not None
    assert result.design.cant[0].ramp_in[0] == pytest.approx(40.0, abs=1e-3)


def test_the_cant_deviation_is_reported_in_millimetres():
    result = derive(evaluate(_sample_design(cant=(CurveCant(1, 90.0),))))
    assert result.design is not None
    assert 0.0 <= result.max_deviation.cant_mm < 1e-6


def test_straights_that_continue_through_a_point_make_no_pi():
    aln = Alignment.flat(HorizontalAlignment([Line(0.0, 0.0, 0.0, 500.0), Line(500.0, 0.0, 0.0, 700.0)]))
    result = derive(aln)
    assert result.design is not None
    assert len(result.design.pis) == 2


def test_a_curve_turning_180_degrees_or_more_is_reported_in_words():
    segments = [
        Line(0.0, 0.0, 0.0, 500.0),
        CircularArc(500.0, 0.0, 0.0, 400.0 * 3.3, 1.0 / 400.0),
        Line(0.0, 0.0, 3.3, 500.0),
    ]
    result = derive(Alignment.flat(HorizontalAlignment(segments)))
    assert result.design is None
    assert any("180 degrees or more" in text for text in result.unrepresented)


def test_two_arcs_meeting_directly_are_reported_as_a_reverse_or_compound_curve():
    segments = [
        Line(0.0, 0.0, 0.0, 500.0),
        CircularArc(500.0, 0.0, 0.0, 300.0, 1.0 / 400.0),
        CircularArc(500.0, 0.0, 0.75, 300.0, 1.0 / 400.0),
        Line(0.0, 0.0, 1.5, 500.0),
    ]
    result = derive(Alignment.flat(HorizontalAlignment(segments)))
    assert result.design is None
    assert any("a compound or reverse curve" in text for text in result.unrepresented)


def test_the_id_parameter_names_the_derived_design(kralupy):
    result = derive(kralupy.alignment, id="given-id")
    assert result.design is not None
    assert result.design.id == "given-id"


def test_a_parabolic_vertical_curve_keeps_its_vpi_kind():
    profile = VerticalAlignment(
        np.array([0.0, 1000.0, 2000.0]),
        np.array([0.0, 10.0, 0.0]),
        curves=(VerticalCurve(1000.0, 100.0, "parabolic", None),),
    )
    _, _, _, kinds = vertical_design.derive_vpis(profile)
    assert kinds == ["circular", "parabolic", "circular"]


def test_a_vertical_curve_with_no_change_of_grade_is_kept_as_a_vpi_without_its_curve():
    """T-254 item 13 (F291): a curve between two equal grades has an infinite radius. The VPI is kept without
    the curve and the report names it; the heights equal the source's within h_tol. A curve between two grades
    that differ keeps its radius."""
    h_tol = 1e-4
    vertical = VerticalAlignment(
        np.array([0.0, 400.0, 800.0, 1200.0]),
        np.array([100.0, 102.0, 104.0, 100.0]),
        curves=(VerticalCurve(400.0, 120.0, "circular", None), VerticalCurve(800.0, 150.0, "circular", None)),
    )
    _, _, radii, _ = vertical_design.derive_vpis(vertical)
    assert radii[1] == math.inf and radii[2] is not None and math.isfinite(radii[2])
    horizontal = HorizontalAlignment([Line(0.0, 0.0, 0.0, 1200.0)])
    aln = Alignment(horizontal, vertical, CantProfile(np.array([0.0, 1200.0]), np.array([0.0, 0.0])))
    result = derive(aln, h_tol=h_tol)
    assert result.design is not None, result.unrepresented
    assert [vpi.radius for vpi in result.design.vpis][:2] == [None, None]
    assert result.design.vpis[2].radius == pytest.approx(radii[2], rel=1e-12)
    assert result.max_deviation.height_m <= h_tol
    rebuilt = evaluate(result.design)
    s = np.linspace(0.0, 1200.0, 241)
    assert np.max(np.abs(rebuilt.vertical.elevation(s) - vertical.elevation(s))) <= h_tol
    assert result.notes == ("VPI 1 has a curve with no change of grade; kept as a VPI without a curve",)


def test_the_kralupy_derive_and_build_round_trip_keeps_every_vertical_curve_kind(kralupy):
    """T-248 contract 1: every Kralupy curve is a ParaCurve, and the design built from the derived VPIs keeps
    each curve's kind at its station."""
    source = {round(float(c.station), 3): c.kind for c in kralupy.alignment.vertical.curves}
    assert set(source.values()) == {"parabolic"}
    result = derive(kralupy.alignment)
    assert result.design is not None
    assert {v.kind for v in result.design.vpis[1:-1]} == {"parabolic"}
    built = evaluate(result.design).vertical
    assert len(built.curves) == len(source)
    for curve in built.curves:
        station = min(source, key=lambda s: abs(s - curve.station))
        assert abs(station - curve.station) < 1e-3
        assert curve.kind == source[station]


@pytest.mark.parametrize("last_heading", [0.0, 0.5])
def test_two_arcs_turning_opposite_ways_name_the_reverse_curve(last_heading):
    first = CircularArc(500.0, 0.0, 0.0, 300.0, 1.0 / 400.0)
    second = CircularArc(*first.end, 0.75, 300.0, -1.0 / 400.0)
    last = Line(float(second.end[0]), float(second.end[1]), last_heading, 500.0)
    segments = [Line(0.0, 0.0, 0.0, 500.0), first, second, last]
    result = derive(Alignment.flat(HorizontalAlignment(segments)))
    assert result.design is None
    assert len(result.unrepresented) == 1
    assert "turning opposite ways" in result.unrepresented[0]
    assert "a reverse curve needs a PI on its common tangent" in result.unrepresented[0]


def test_parallel_tangents_keep_the_parallel_wording():
    aln = Alignment.flat(HorizontalAlignment([Line(0.0, 0.0, 0.0, 500.0), Line(500.0, 0.0, math.pi, 300.0)]))
    result = derive(aln)
    assert result.design is None
    assert "are parallel" in result.unrepresented[0]


def test_a_cant_bump_alone_is_refused_with_its_run_and_its_largest_deviation_in_words():
    design = _sample_design(cant=(CurveCant(1, 90.0),))
    aln = evaluate(design)
    ts, st = curve_stations(evaluate_full(design), 1)
    mid = 0.5 * (ts + st)
    knots = np.append(aln.cant.stations, mid)
    values = aln.cant.cant(knots)
    values[-1] += 15.0
    bumped = Alignment(
        aln.horizontal,
        aln.vertical,
        CantProfile(knots, values, aln.cant.gauge_mm, aln.cant.superelevation_base_mm, aln.cant.pivot),
        name=aln.name,
        mode=aln.mode,
    )
    result = derive(bumped)
    assert result.design is None
    assert len(result.unrepresented) == 1
    text = result.unrepresented[0]
    assert "does not follow a ramp-and-plateau shape" in text
    assert f"({result.max_deviation.cant_mm:.1f} mm off at " in text
    assert result.max_deviation.cant_mm > 1.0
    station = float(text.split("off at ")[1].split(" m")[0])
    assert ts <= station <= st
    assert any(line.startswith("element ") and "arc" in line for line in result.element_report)
