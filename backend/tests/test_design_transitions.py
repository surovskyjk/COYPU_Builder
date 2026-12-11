"""T-177: Bloss and cubic-parabola transitions in alignment design (ADR 0015 decision 2, ADR 0006).

Each kind's turn is pinned to its own element's end heading, each evaluated curve is checked against the
tangent points its T1 and T2 predict, and the derivation, the cant ramps, the refusals and the edits are
checked for every kind. The golden pin for the added synthetic cases is at the end.
"""

import importlib.util
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from coypu_design.alignment import cant_design, derive, pi_solver
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    Infeasible,
    Issue,
    LockedEdit,
    TransitionSpec,
    curve_stations,
    evaluate,
    evaluate_full,
)
from coypu_design.alignment.edits import move_pi, set_radius, set_transition
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.cant import CantProfile, RampShape, RotationPivot
from coypu_kernel.geometry.cubic_parabola import CubicParabola, projected_length_from_arc
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.lrs import frames
from coypu_kernel.modes import Mode

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "shared" / "golden" / "alignment_design.json"
KINDS = ("clothoid", "bloss", "cubic_parabola")
CUBIC = "cubic_parabola"


def _wrap(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


def _design(pis, vpis, cant=(), station_start=0.0, design_id="transitions"):
    return AlignmentDesign(
        id=design_id,
        name=design_id,
        mode=Mode.HEAVY_RAIL,
        station_start=station_start,
        pis=tuple(pis),
        vpis=tuple(vpis),
        cant=tuple(cant),
        pivot=RotationPivot.LOW_RAIL,
    )


def _single_pi(entry_kind, exit_kind, deflection_deg, radius=400.0, entry_len=None, exit_len=None):
    """Start at the origin heading east; PI 1 at (1000, 0) turns left by the deflection; the end lies on the
    outgoing tangent 1000 m past PI 1. Each transition defaults to 0.6·R·D, a turn of 0.3·D (for a cubic
    parabola, slightly less)."""
    turn = math.radians(deflection_deg)
    entry_len = 0.6 * radius * turn if entry_len is None else entry_len
    exit_len = 0.6 * radius * turn if exit_len is None else exit_len
    p1 = np.array([1000.0, 0.0])
    out = np.array([math.cos(turn), math.sin(turn)])
    p2 = p1 + 1000.0 * out
    pis = [
        PI(0.0, 0.0, None),
        PI(p1[0], p1[1], radius, TransitionSpec(entry_kind, entry_len), TransitionSpec(exit_kind, exit_len)),
        PI(p2[0], p2[1], None),
    ]
    return _design(pis, [VPI(0.0, 100.0), VPI(1000.0, 100.0)])


def _with_end_vpi(pis, cant=(), design_id="transitions"):
    """The design with its last VPI at the station where the alignment of `pis` ends."""
    probe = _design(pis, [VPI(0.0, 100.0), VPI(1000.0, 100.0)], cant=cant, design_id=design_id)
    end = evaluate_full(probe).alignment.station_end
    return _design(pis, [VPI(0.0, 100.0), VPI(end, 100.0)], cant=cant, design_id=design_id)


def _spread_vpis(pis, cant=(), design_id="transitions", step=900.0):
    """The design with a VPI about every `step` metres along its alignment, heights alternating by 0.5 m, so
    an edit's span is local (ADR 0015 section 6) and not the whole alignment."""
    end = _with_end_vpi(pis, cant=cant, design_id=design_id).vpis[-1].station
    stations = [0.0]
    s = step
    while s < end - 0.5 * step:
        stations.append(s)
        s += step
    stations.append(end)
    vpis = [VPI(st, 100.0 + 0.5 * (i % 2)) for i, st in enumerate(stations)]
    return _design(pis, vpis, cant=cant, design_id=design_id)


def _pairs():
    out = []
    for entry in KINDS:
        for exit_ in KINDS:
            degrees = (5.0, 20.0) if CUBIC in (entry, exit_) else (5.0, 30.0, 90.0)
            for deg in degrees:
                out.append(pytest.param(entry, exit_, deg, id=f"{entry}-{exit_}-{deg:g}deg"))
    return out


@pytest.mark.parametrize("entry_kind, exit_kind, deflection_deg", _pairs())
def test_a_single_pi_of_each_kind_pair_evaluates_to_its_elements_and_tangent_points(
    entry_kind, exit_kind, deflection_deg
):
    design = _single_pi(entry_kind, exit_kind, deflection_deg)
    ev = evaluate_full(design)
    unit_ = ev.horizontal.units[1]
    curve = unit_.segments[unit_.pre_count :]
    assert [seg.kind for seg in curve] == [entry_kind, "arc", exit_kind]

    pi1, pi2 = design.pis[1], design.pis[2]
    p1 = np.array([pi1.e, pi1.n])
    u_in, _ = pi_solver.unit(p1 - np.zeros(2))
    u_out, _ = pi_solver.unit(np.array([pi2.e, pi2.n]) - p1)
    _, turn = pi_solver.deflection(u_in, u_out)
    t1, t2 = pi_solver.tangent_lengths(
        pi1.radius, pi1.entry.length, pi1.exit.length, turn, entry_kind, exit_kind
    )

    assert unit_.pre_count == 1
    horizontal = ev.alignment.horizontal
    ts, st = curve_stations(ev, 1)
    tangent_straight = unit_.segments[0]
    assert tangent_straight.kind == "line"
    ts_error = np.hypot(*(tangent_straight.end - (p1 - t1 * u_in)))
    st_error = np.hypot(*(curve[-1].end - (p1 + t2 * u_out)))
    assert ts_error <= 1e-9
    assert st_error <= 1e-9
    assert float(np.hypot(*(horizontal.point(np.array([ts]))[0] - tangent_straight.end))) <= 1e-9
    assert float(np.hypot(*(horizontal.point(np.array([st]))[0] - curve[-1].end))) <= 1e-9

    outgoing = horizontal.segments[-1]
    assert outgoing.kind == "line"
    assert abs(_wrap(outgoing.heading_start - pi_solver.heading_of(u_out))) <= 1e-12
    chain_end_heading = float(curve[-1].heading_end)
    assert abs(_wrap(chain_end_heading - pi_solver.heading_of(u_out))) <= 1e-12


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("radius, length", [(400.0, 60.0), (250.0, 35.0), (900.0, 120.0)])
def test_each_kind_turns_by_the_angle_its_element_turns(kind, radius, length):
    element = pi_solver.spiral(kind, 0.0, 0.0, 0.0, length, 0.0, 1.0 / radius)
    assert pi_solver.turn_of(kind, length, radius) == pytest.approx(float(element.heading_end), abs=1e-12)


def test_a_bloss_turn_is_the_clothoid_turn_and_a_cubic_turn_is_the_arc_tangent_of_its_projection():
    radius, length = 400.0, 60.0
    assert pi_solver.turn_of("bloss", length, radius) == pi_solver.turn_of("clothoid", length, radius)
    projected = projected_length_from_arc(length, radius)
    assert pi_solver.turn_of(CUBIC, length, radius) == pytest.approx(
        math.atan(projected / (2.0 * radius)), abs=1e-15
    )
    assert pi_solver.turn_of(CUBIC, length, radius) < pi_solver.turn_of("clothoid", length, radius)


def _three_curve_design():
    """Five PIs with one curve of each kind: a Bloss curve at PI 1, a cubic parabola at PI 2 and a clothoid at
    PI 3, all of about 0.35 rad, with straights of 1200 m between the PIs."""
    headings = [0.0, 0.35, 0.0, 0.35]
    radii = [None, 400.0, 350.0, 450.0, None]
    kinds = [None, ("bloss", 60.0), ("cubic_parabola", 50.0), ("clothoid", 60.0), None]
    pts = [np.zeros(2)]
    for h in headings:
        pts.append(pts[-1] + 1200.0 * np.array([math.cos(h), math.sin(h)]))
    pis = []
    for k, p in enumerate(pts):
        if radii[k] is None:
            pis.append(PI(float(p[0]), float(p[1]), None))
        else:
            kind, length = kinds[k]
            spec = TransitionSpec(kind, length)
            pis.append(PI(float(p[0]), float(p[1]), radii[k], spec, spec))
    return _spread_vpis(pis, design_id="one-of-each")


def test_a_design_with_one_curve_of_each_kind_round_trips_through_derive():
    design = _three_curve_design()
    alignment = evaluate(design)
    derivation = derive(alignment, id="one-of-each-derived")
    assert derivation.design is not None, derivation.unrepresented
    derived = derivation.design
    assert len(derived.pis) == len(design.pis)
    for original, back in zip(design.pis, derived.pis, strict=True):
        assert math.hypot(original.e - back.e, original.n - back.n) <= 1e-9
        assert (original.radius is None) == (back.radius is None)
        if original.radius is not None:
            assert abs(original.radius - back.radius) <= 1e-9
        for spec, other in ((original.entry, back.entry), (original.exit, back.exit)):
            assert other.kind == spec.kind
            assert abs(spec.length - other.length) <= 1e-9
    assert [pi.entry.kind for pi in derived.pis] == [pi.entry.kind for pi in design.pis]


def _ramp_expected_roll(c0, c1, start, end, stations, base_mm, sign):
    t = (stations - start) / (end - start)
    cant = c0 + (c1 - c0) * (3.0 * t * t - 2.0 * t**3)
    return -sign * np.arcsin(cant / base_mm)


def test_a_bloss_ramped_curve_gives_the_frames_rolls_of_the_bloss_ramp():
    design = replace(
        _single_pi("clothoid", "clothoid", 40.0),
        cant=(CurveCant(1, 50.0, ramp_in=(None, "bloss"), ramp_out=(None, "bloss")),),
    )
    ev = evaluate_full(design)
    aln = ev.alignment
    assert aln.cant.ramp_shapes is not None and RampShape.BLOSS in aln.cant.ramp_shapes
    _, cant_mm, start_in, sc, cs, end_out = ev.cant_windows[0]
    inside = np.linspace(start_in, sc, 41)[1:-1]
    outside = np.linspace(cs, end_out, 41)[1:-1]
    for stations, c0, c1, begin, finish in (
        (inside, 0.0, cant_mm, start_in, sc),
        (outside, cant_mm, 0.0, cs, end_out),
    ):
        expected = _ramp_expected_roll(c0, c1, begin, finish, stations, design.base_mm, 1.0)
        rolls = frames(aln, stations).roll
        assert np.max(np.abs(rolls - expected)) <= 1e-12


def test_a_bloss_ramped_curve_rolls_as_the_kernels_bloss_ramp_evaluated_directly():
    """The same curve against T-165's own Bloss ramp: a CantProfile built by hand on the window's four knots
    with Bloss ramps on both sides, evaluated with `CantProfile.roll` for the left turn (κ > 0)."""
    design = replace(
        _single_pi("bloss", "bloss", 40.0),
        cant=(CurveCant(1, 50.0),),
    )
    ev = evaluate_full(design)
    _, cant_mm, start_in, sc, cs, end_out = ev.cant_windows[0]
    direct = CantProfile(
        stations=np.array([start_in, sc, cs, end_out]),
        cant_mm=np.array([0.0, cant_mm, cant_mm, 0.0]),
        superelevation_base_mm=design.base_mm,
        ramp_shapes=(RampShape.BLOSS, RampShape.LINEAR, RampShape.BLOSS),
    )
    stations = np.concatenate(
        [np.linspace(start_in, sc, 41)[1:-1], np.linspace(sc, cs, 11), np.linspace(cs, end_out, 41)[1:-1]]
    )
    rolls = frames(ev.alignment, stations).roll
    assert np.max(np.abs(rolls - direct.roll(stations, 1.0))) <= 1e-12


def test_an_all_linear_design_is_bit_identical_to_its_cant_built_without_shapes():
    """An all-linear design (default ramps on a clothoid curve, explicit linear ones on a cubic and a clothoid
    curve) builds the profile T-172 built, which took no shapes: the same knots, and bit-identical frames."""
    pis = _chain(("clothoid", "cubic_parabola", "clothoid"))
    cant = (
        CurveCant(1, 50.0),
        CurveCant(2, 40.0, ramp_in=(None, "linear"), ramp_out=(None, "linear")),
        CurveCant(3, 30.0, ramp_in=(90.0, "linear"), ramp_out=(None, None)),
    )
    ev = evaluate_full(_with_end_vpi(pis, cant=cant, design_id="all-linear"))
    design, aln = ev.design, ev.alignment
    unshaped, issues = cant_design.build_cant(
        list(ev.cant_windows),
        design.station_start,
        aln.horizontal.station_end,
        design.gauge_mm,
        design.base_mm,
        design.pivot,
    )
    assert issues == []
    assert aln.cant.ramp_shapes is None and unshaped.ramp_shapes is None
    assert np.array_equal(aln.cant.stations, unshaped.stations)
    assert np.array_equal(aln.cant.cant_mm, unshaped.cant_mm)
    rebuilt = Alignment(aln.horizontal, aln.vertical, unshaped, name=aln.name, mode=aln.mode)
    stations = np.linspace(aln.station_start, aln.station_end, 2001)
    got, want = frames(aln, stations), frames(rebuilt, stations)
    for field_name in ("origin", "heading", "curvature", "elevation", "roll"):
        assert np.array_equal(getattr(got, field_name), getattr(want, field_name)), field_name


def test_an_all_linear_design_keeps_no_ramp_shapes_and_its_linear_roll():
    design = replace(_single_pi("clothoid", "clothoid", 40.0), cant=(CurveCant(1, 50.0),))
    ev = evaluate_full(design)
    assert ev.alignment.cant.ramp_shapes is None
    _, cant_mm, start_in, sc, _, _ = ev.cant_windows[0]
    stations = np.linspace(start_in, sc, 21)[1:-1]
    linear = cant_mm * (stations - start_in) / (sc - start_in)
    assert np.allclose(ev.alignment.cant.cant(stations), linear, rtol=0.0, atol=1e-9)


def _ramp_roll_errors(ev, shapes):
    """The largest gap between the frames' rolls and each ramp's shape's roll, for the ramp in and the ramp
    out of the cant window. A Bloss ramp rolls by the smoothstep of the cant, a linear one by its ramp."""
    aln = ev.alignment
    _, cant_mm, start_in, sc, cs, end_out = ev.cant_windows[0]
    errors = []
    for shape, stations, c0, c1, begin, finish in (
        (shapes[0], np.linspace(start_in, sc, 41)[1:-1], 0.0, cant_mm, start_in, sc),
        (shapes[1], np.linspace(cs, end_out, 41)[1:-1], cant_mm, 0.0, cs, end_out),
    ):
        t = (stations - begin) / (finish - begin)
        smooth = 3.0 * t * t - 2.0 * t**3 if shape == "bloss" else t
        expected = -np.arcsin((c0 + (c1 - c0) * smooth) / ev.design.base_mm)
        errors.append(float(np.max(np.abs(frames(aln, stations).roll - expected))))
    return tuple(errors)


def _other_shape(shape):
    return "linear" if shape == "bloss" else "bloss"


@pytest.mark.parametrize(
    "entry_kind, exit_kind, ramp_in, ramp_out, expected_in, expected_out",
    [
        pytest.param("clothoid", "clothoid", None, None, "linear", "linear", id="clothoid-default"),
        pytest.param("bloss", "bloss", None, None, "bloss", "bloss", id="bloss-default"),
        pytest.param("cubic_parabola", "cubic_parabola", None, None, "linear", "linear", id="cubic-default"),
        pytest.param("bloss", "clothoid", None, None, "bloss", "linear", id="bloss-in-clothoid-out"),
        pytest.param("bloss", "bloss", "linear", None, "linear", "bloss", id="bloss-overridden-linear"),
        pytest.param(
            "clothoid", "clothoid", None, "bloss", "linear", "bloss", id="clothoid-overridden-bloss"
        ),
        pytest.param(
            "cubic_parabola", "bloss", "bloss", "linear", "bloss", "linear", id="cubic-overridden-both"
        ),
    ],
)
def test_a_cant_ramp_with_no_shape_follows_its_transition_and_an_explicit_shape_overrides_it(
    entry_kind, exit_kind, ramp_in, ramp_out, expected_in, expected_out
):
    base = _single_pi(entry_kind, exit_kind, 40.0)
    design = replace(base, cant=(CurveCant(1, 50.0, ramp_in=(None, ramp_in), ramp_out=(None, ramp_out)),))
    ev = evaluate_full(design)
    assert max(_ramp_roll_errors(ev, (expected_in, expected_out))) <= 1e-12
    assert _ramp_roll_errors(ev, (_other_shape(expected_in), expected_out))[0] > 1e-6
    assert _ramp_roll_errors(ev, (expected_in, _other_shape(expected_out)))[1] > 1e-6


@pytest.mark.parametrize("kind", ["clothoid", "cubic_parabola", "none"])
def test_a_cant_ramp_that_is_linear_by_default_keeps_no_ramp_shapes(kind):
    length = 0.0 if kind == "none" else None
    design = replace(
        _single_pi(kind, kind, 40.0, entry_len=length, exit_len=length),
        cant=(CurveCant(1, 50.0),),
    )
    assert evaluate_full(design).alignment.cant.ramp_shapes is None


def test_a_bloss_ramp_default_is_built_without_any_explicit_ramp_shape():
    design = replace(_single_pi("bloss", "bloss", 40.0), cant=(CurveCant(1, 50.0),))
    shapes = evaluate_full(design).alignment.cant.ramp_shapes
    assert shapes is not None and RampShape.BLOSS in shapes


def test_a_cubic_parabola_past_the_deflection_limit_evaluates_with_a_warning_naming_its_pi():
    design = _single_pi(CUBIC, "clothoid", 60.0, radius=100.0, entry_len=120.0, exit_len=40.0)
    ev = evaluate_full(design)
    assert [(w.element, w.index, w.severity) for w in ev.warnings] == [("PI", 1, "warning")]
    sentence = ev.warnings[0].sentence
    assert (
        sentence.startswith("the cubic parabola entry at PI 1 turns ")
        and "past the 24.09 degrees" in sentence
    )
    assert ev.alignment.horizontal.segments[1].kind == CUBIC


def test_an_issue_is_an_error_unless_it_says_otherwise():
    assert Issue("PI", 1, "a sentence").severity == "error"
    assert Issue("PI", 1, "a sentence", "warning").severity == "warning"


def test_a_clean_design_carries_no_warnings():
    assert evaluate_full(_single_pi("clothoid", "clothoid", 40.0)).warnings == ()


def test_a_cubic_parabola_that_turns_more_than_its_deflection_is_refused_naming_its_pi():
    design = _single_pi(CUBIC, "clothoid", 5.0, radius=400.0, entry_len=80.0, exit_len=20.0)
    with pytest.raises(Infeasible) as info:
        evaluate(design)
    item = info.value.items[0]
    assert (item.element, item.index) == ("PI", 1)
    assert "PI 1" in item.sentence and "turns" in item.sentence and "5.00 degree deflection" in item.sentence


def test_a_bloss_transition_longer_than_its_radius_allows_is_refused_naming_its_pi():
    design = _single_pi("bloss", "clothoid", 5.0, radius=400.0, entry_len=200.0, exit_len=20.0)
    with pytest.raises(Infeasible) as info:
        evaluate(design)
    item = info.value.items[0]
    assert (item.element, item.index) == ("PI", 1)
    assert "PI 1" in item.sentence and "needs a radius of at least" in item.sentence


@pytest.mark.parametrize("side", ["entry", "exit"])
def test_a_cubic_parabola_too_long_for_its_radius_is_refused_naming_its_pi(side):
    """A length of 1e200 m on R = 400 m has no finite projected length, so no finite turn: an error at its PI,
    with its side, never a NaN evaluated into the alignment."""
    long_, short = 1e200, 20.0
    entry_len, exit_len = (long_, short) if side == "entry" else (short, long_)
    entry_kind, exit_kind = (CUBIC, "clothoid") if side == "entry" else ("clothoid", CUBIC)
    design = _single_pi(entry_kind, exit_kind, 30.0, entry_len=entry_len, exit_len=exit_len)
    with pytest.raises(Infeasible) as info:
        evaluate(design)
    assert [(item.element, item.index, item.severity) for item in info.value.items] == [("PI", 1, "error")]
    sentence = info.value.items[0].sentence
    assert f"cubic parabola {side} transition at PI 1 has no finite turn" in sentence
    assert "nan" not in sentence


def test_a_cubic_parabola_within_the_limit_is_accepted_and_built():
    design = _single_pi(CUBIC, CUBIC, 20.0, radius=400.0, entry_len=40.0, exit_len=40.0)
    assert [seg.kind for seg in evaluate(design).horizontal.segments].count(CUBIC) == 2


def _imported_cubic_past_the_limit():
    """A straight, a cubic parabola whose end deflection is past 24.09 degrees, a 57 m arc, the mirror
    cubic parabola and a straight: the curve at PI 1 has R = 100 m and transitions of 110 m."""
    line0 = Line(0.0, 0.0, 0.0, 1000.0)
    entry = CubicParabola(1000.0, 0.0, 0.0, 110.0, 100.0, 1.0, False)
    arc = CircularArc(*entry.end, entry.heading_end, 57.0, 1.0 / 100.0)
    exit_ = CubicParabola(*arc.end, arc.heading_end, 110.0, 100.0, 1.0, True)
    line2 = Line(*exit_.end, exit_.heading_end, 1000.0)
    horizontal = HorizontalAlignment((line0, entry, arc, exit_, line2), station_start=0.0)
    return Alignment.flat(horizontal, name="imported_cubic")


def test_derive_keeps_an_imported_cubic_past_its_limit_with_a_note():
    result = derive(_imported_cubic_past_the_limit(), id="imported-cubic")
    assert result.design is not None, result.unrepresented
    assert result.design.pis[1].entry.kind == CUBIC
    assert len(result.notes) == 2 and all("PI 1" in note and "24.09" in note for note in result.notes)
    assert evaluate(result.design).horizontal.segments[1].kind == CUBIC


def test_a_derived_over_limit_cubic_evaluates_with_one_warning_per_transition():
    result = derive(_imported_cubic_past_the_limit(), id="imported-cubic-warnings")
    assert result.design is not None, result.unrepresented
    warnings = evaluate_full(result.design).warnings
    assert [(w.index, w.severity) for w in warnings] == [(1, "warning"), (1, "warning")]
    assert all("PI 1" in w.sentence and "24.09 degrees" in w.sentence for w in warnings)


def test_an_edit_pushing_a_cubic_past_its_limit_is_not_refused_and_shows_the_warning():
    design = _single_pi("clothoid", "clothoid", 60.0, radius=100.0, entry_len=40.0, exit_len=40.0)
    base = evaluate_full(design)
    result = set_transition(design, 1, entry=TransitionSpec(CUBIC, 120.0), base=base)
    assert result.design.pis[1].entry.kind == CUBIC
    assert [(w.index, "PI 1" in w.sentence) for w in result.evaluation.warnings] == [(1, True)]
    assert result.evaluation.alignment.horizontal.segments[1].kind == CUBIC


def test_a_bloss_to_clothoid_entry_edit_changes_only_its_span():
    """PI 1 lies between the VPIs at 900 m and 1800 m, so its span is that stretch, inside the alignment."""
    design = _three_curve_design()
    base = evaluate_full(design)
    result = set_transition(design, 1, entry=TransitionSpec("clothoid", 60.0), base=base)
    start, end = base.alignment.station_start, base.alignment.station_end
    assert start + 1.0 < result.span.before[0] < result.span.before[1] < end - 1.0
    checked = _assert_outside_span_unchanged(base.alignment, evaluate(result.design), result.span)
    assert checked > 0


def _dense_change(base, after, delta, s, shift):
    point_b = base.horizontal.point(np.array([s]))[0]
    point_a = after.horizontal.point(np.array([s + shift]))[0]
    height_b = float(base.vertical.elevation(np.array([s]))[0])
    height_a = float(after.vertical.elevation(np.array([s + shift]))[0])
    cant_b = float(base.cant.cant(np.array([s]))[0])
    cant_a = float(after.cant.cant(np.array([s + shift]))[0])
    return max(float(np.hypot(*(point_b - point_a))), abs(height_b - height_a), abs(cant_b - cant_a))


def _assert_outside_span_unchanged(base, after, span) -> int:
    """Every station outside the span is unchanged; returns how many stations were checked."""
    checked = 0
    if span.before[0] - 1.0 > base.station_start:
        for s in np.linspace(base.station_start, span.before[0] - 1.0, 30):
            assert _dense_change(base, after, span.delta, s, 0.0) <= 1e-9
            checked += 1
    if span.before[1] + 1.0 < base.station_end - 1.0:
        for s in np.linspace(span.before[1] + 1.0, base.station_end - 1.0, 30):
            assert _dense_change(base, after, span.delta, s, span.delta) <= 1e-9
            checked += 1
    return checked


def _random_zigzag(rng, count):
    """A chain of `count` curves on headings that alternate by 0.3 rad, with random radii, kinds and
    transition lengths (each 0.2 to 0.6 of R·D, so the turns fit). On about half of the curves the cant has
    explicit ramps 1.5 times their transitions, longer than the transitions, with the default ramp shape
    (None), so a Bloss transition takes a Bloss ramp. A VPI about every 900 m keeps each edit's span local."""
    headings = [0.0] + [0.15 if i % 2 else -0.15 for i in range(1, count + 1)]
    pts = [np.zeros(2)]
    for h in headings:
        step = float(rng.uniform(1100.0, 1400.0))
        pts.append(pts[-1] + step * np.array([math.cos(h), math.sin(h)]))
    pis = [PI(float(pts[0][0]), float(pts[0][1]), None)]
    cant = []
    for k in range(1, count + 1):
        radius = float(rng.uniform(350.0, 600.0))
        deflection = abs(headings[k] - headings[k - 1])
        kind_in = str(rng.choice(KINDS))
        kind_out = str(rng.choice(KINDS))
        length_in = float(rng.uniform(0.2, 0.6)) * radius * deflection
        length_out = float(rng.uniform(0.2, 0.6)) * radius * deflection
        pis.append(
            PI(
                float(pts[k][0]),
                float(pts[k][1]),
                radius,
                TransitionSpec(kind_in, length_in),
                TransitionSpec(kind_out, length_out),
            )
        )
        if rng.uniform() < 0.5:
            cant.append(
                CurveCant(k, 40.0, ramp_in=(1.5 * length_in, None), ramp_out=(1.5 * length_out, None))
            )
    pis.append(PI(float(pts[count + 1][0]), float(pts[count + 1][1]), None))
    return _spread_vpis(pis, cant=cant, design_id=f"random-{count}")


@pytest.mark.parametrize("seed", range(10))
def test_random_edits_change_nothing_outside_their_span_and_carry_a_full_evaluations_warnings(seed):
    """Thirty feasible edits per seed (300 in all): moves, radius changes, entry and exit kind changes. Each
    edit checks at least one station outside its span, and its warnings equal a full evaluation's."""
    rng = np.random.default_rng(seed)
    design = _random_zigzag(rng, int(rng.integers(4, 7)))
    base = evaluate_full(design)
    edits = 0
    attempts = 0
    while edits < 30 and attempts < 200:
        attempts += 1
        k = int(rng.integers(1, len(design.pis) - 1))
        choice = rng.uniform()
        try:
            if choice < 0.25:
                pi = design.pis[k]
                result = move_pi(
                    design,
                    k,
                    pi.e + float(rng.uniform(-40.0, 40.0)),
                    pi.n + float(rng.uniform(-40.0, 40.0)),
                    base=base,
                )
            elif choice < 0.45:
                result = set_radius(design, k, float(rng.uniform(350.0, 600.0)), base=base)
            elif choice < 0.72:
                kind = str(rng.choice(KINDS))
                result = set_transition(
                    design, k, entry=TransitionSpec(kind, design.pis[k].entry.length), base=base
                )
            else:
                kind = str(rng.choice(KINDS))
                result = set_transition(
                    design, k, exit=TransitionSpec(kind, design.pis[k].exit.length), base=base
                )
        except (Infeasible, LockedEdit):
            continue
        checked = _assert_outside_span_unchanged(base.alignment, evaluate(result.design), result.span)
        assert checked > 0, "the span covers the whole alignment, so the edit checks nothing"
        assert result.evaluation.warnings == evaluate_full(result.design).warnings
        edits += 1
        design = result.design
        base = result.evaluation
    assert edits == 30


def _make_golden_module():
    spec = importlib.util.spec_from_file_location("make_golden_under_test", ROOT / "tools" / "make_golden.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_transition_synthetic_golden_is_reproduced_by_the_evaluator():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    maker = _make_golden_module()
    design = maker._synthetic_transitions()
    entry = next(item for item in golden["synthetic"] if item["name"] == design.name)
    aln = evaluate(design)
    assert entry["segment_kinds"] == [seg.kind for seg in aln.horizontal.segments]
    assert aln.length == pytest.approx(entry["length"], abs=1e-9)
    assert aln.station_end == pytest.approx(entry["station_end"], abs=1e-9)
    stations = np.array(entry["stations"])
    assert np.allclose(aln.horizontal.stations, stations, rtol=0.0, atol=1e-9)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("shape", ["linear", "bloss"])
def test_a_derived_cant_ramp_keeps_its_explicit_shape_and_exact_length(kind, shape):
    deg = 20.0 if kind == CUBIC else 40.0
    design = replace(
        _single_pi(kind, kind, deg),
        cant=(CurveCant(1, 50.0, ramp_in=(None, shape), ramp_out=(None, shape)),),
    )
    ev = evaluate_full(design)
    _, _, start_in, sc, cs, end_out = ev.cant_windows[0]
    result = derive(ev.alignment, id=f"round-{kind}-{shape}")
    assert result.design is not None, result.unrepresented
    derived = result.design.cant[0]
    assert derived.ramp_in[1] == shape and derived.ramp_out[1] == shape
    assert derived.ramp_in[0] == pytest.approx(sc - start_in, abs=1e-9)
    assert derived.ramp_out[0] == pytest.approx(end_out - cs, abs=1e-9)
    stations = np.linspace(start_in, end_out, 201)
    rebuilt = evaluate(result.design).cant.cant(stations)
    assert np.allclose(rebuilt, ev.alignment.cant.cant(stations), rtol=0.0, atol=1e-6)


@pytest.mark.parametrize("entry_kind, exit_kind", [(CUBIC, "bloss"), ("bloss", CUBIC)])
def test_a_mixed_kind_curve_derives_and_rebuilds_its_stations(entry_kind, exit_kind):
    ev = evaluate_full(_single_pi(entry_kind, exit_kind, 20.0))
    result = derive(ev.alignment, id=f"mixed-{entry_kind}-{exit_kind}")
    assert result.design is not None, result.unrepresented
    assert result.design.pis[1].entry.kind == entry_kind and result.design.pis[1].exit.kind == exit_kind
    rebuilt = evaluate(result.design)
    assert np.allclose(rebuilt.horizontal.stations, ev.alignment.horizontal.stations, rtol=0.0, atol=1e-6)


def test_a_cubic_transition_steps_the_curvature_at_its_arc_junctions_only():
    design = _single_pi(CUBIC, CUBIC, 40.0)
    hz = evaluate_full(design).alignment.horizontal
    assert [seg.kind for seg in hz.segments] == ["line", CUBIC, "arc", CUBIC, "line"]
    jumps = {d.index: d.curvature_jump for d in hz.discontinuities()}
    radius = design.pis[1].radius
    q = projected_length_from_arc(design.pis[1].entry.length, radius) / (2.0 * radius)
    step = (1.0 / radius) * (1.0 - (1.0 + q * q) ** -1.5)
    assert step > 1e-4
    assert jumps[2] == pytest.approx(step, rel=1e-9, abs=1e-12)
    assert jumps[3] == pytest.approx(-step, rel=1e-9, abs=1e-12)
    assert jumps[1] == pytest.approx(0.0, abs=1e-12)
    assert jumps[4] == pytest.approx(0.0, abs=1e-12)


def _warning_chain():
    """Five PIs with headings of 0.7 rad. PI 1 is a cubic parabola of R = 150 m past its 24.09 degree limit (a
    warning, not a refusal), PI 2 a Bloss curve and PI 3 a clothoid, with straights of 1200 m and VPIs about
    every 900 m."""
    headings = [0.0, 0.7, 0.0, 0.7]
    pts = [np.zeros(2)]
    for h in headings:
        pts.append(pts[-1] + 1200.0 * np.array([math.cos(h), math.sin(h)]))
    pis = [
        PI(float(pts[0][0]), float(pts[0][1]), None),
        PI(
            float(pts[1][0]),
            float(pts[1][1]),
            150.0,
            TransitionSpec(CUBIC, 150.0),
            TransitionSpec("clothoid", 20.0),
        ),
        PI(
            float(pts[2][0]),
            float(pts[2][1]),
            400.0,
            TransitionSpec("bloss", 60.0),
            TransitionSpec("bloss", 60.0),
        ),
        PI(
            float(pts[3][0]),
            float(pts[3][1]),
            350.0,
            TransitionSpec("clothoid", 60.0),
            TransitionSpec("clothoid", 60.0),
        ),
        PI(float(pts[4][0]), float(pts[4][1]), None),
    ]
    return _spread_vpis(pis, design_id="warning-chain")


def _warned_indices(evaluation):
    return [(w.element, w.index) for w in evaluation.warnings]


def test_the_warning_chain_carries_one_warning_naming_its_cubic_pi():
    base = evaluate_full(_warning_chain())
    assert _warned_indices(base) == [("PI", 1)]
    assert "PI 1" in base.warnings[0].sentence and "past the 24.09 degrees" in base.warnings[0].sentence


def test_a_far_edit_keeps_an_over_limit_warning():
    design = _warning_chain()
    base = evaluate_full(design)
    result = move_pi(design, 4, design.pis[4].e + 15.0, design.pis[4].n, base=base)
    assert _warned_indices(result.evaluation) == [("PI", 1)]
    assert result.evaluation.warnings == evaluate_full(result.design).warnings


def test_a_kind_change_at_the_warned_pi_clears_its_warning():
    design = _warning_chain()
    base = evaluate_full(design)
    result = set_transition(design, 1, entry=TransitionSpec("clothoid", 150.0), base=base)
    assert result.evaluation.warnings == () == evaluate_full(result.design).warnings


def test_a_shorter_transition_at_the_warned_pi_clears_its_warning():
    design = _warning_chain()
    base = evaluate_full(design)
    result = set_transition(design, 1, entry=TransitionSpec(CUBIC, 60.0), base=base)
    assert result.evaluation.warnings == () == evaluate_full(result.design).warnings


def test_a_larger_radius_at_the_warned_pi_clears_its_warning():
    design = _warning_chain()
    base = evaluate_full(design)
    result = set_radius(design, 1, 400.0, base=base)
    assert result.evaluation.warnings == () == evaluate_full(result.design).warnings


def test_a_cubic_warning_is_not_raised_for_a_non_finite_end_deflection():
    assert pi_solver.cubic_warning("PI 1", "entry", 1e200, 400.0) is None


def _chain(kinds, radius=400.0, length=60.0):
    """PIs 1 to len(kinds) are curves of the given kinds (entry and exit alike) with R = `radius`, each
    turning 0.35 rad, with straights of 1200 m; PI 0 and the last PI are angle points."""
    headings = [0.0 if j % 2 == 0 else 0.35 for j in range(len(kinds) + 1)]
    pts = [np.zeros(2)]
    for h in headings:
        pts.append(pts[-1] + 1200.0 * np.array([math.cos(h), math.sin(h)]))
    pis = [PI(float(pts[0][0]), float(pts[0][1]), None)]
    for k, kind in enumerate(kinds, start=1):
        spec = TransitionSpec(kind, length)
        pis.append(PI(float(pts[k][0]), float(pts[k][1]), radius, spec, spec))
    pis.append(PI(float(pts[len(kinds) + 1][0]), float(pts[len(kinds) + 1][1]), None))
    return pis


def _vpi_before_curve_design(pis, cant, k, gap=20.0, step=900.0):
    """The design with a VPI about every `step` metres, and one `gap` metres before PI k's curve starts.
    A span that starts at that curve is bounded by the VPI before it, so a cant ramp that begins before that
    VPI lies outside the span unless the span covers the ramp."""
    probe = _with_end_vpi(pis, cant=cant, design_id="vpi-before-curve")
    ts, _ = curve_stations(evaluate_full(probe), k)
    end = probe.vpis[-1].station
    stations = {0.0, end, ts - gap}
    s = step
    while s < end - 0.5 * step:
        stations.add(s)
        s += step
    ordered = sorted(stations)
    vpis = [VPI(st, 100.0 + 0.5 * (i % 2)) for i, st in enumerate(ordered)]
    return _design(pis, vpis, cant=cant, design_id="vpi-before-curve")


def _assert_stations_before_the_span_unchanged(base, after, span, ramp_start, curve_start):
    """Every station from the ramp's start to the curve's start that the span leaves out is unchanged."""
    outside = [s for s in np.linspace(ramp_start, curve_start - 1.0, 60) if s < span.before[0]]
    for s in outside:
        assert _dense_change(base, after, span.delta, s, 0.0) <= 1e-9, s
    return len(outside)


@pytest.mark.parametrize("neighbour", [1, 2, 3], ids=["previous-pi", "own-pi", "next-pi"])
def test_an_explicit_cant_ramp_beyond_its_curve_keeps_its_cant_outside_the_span_when_a_neighbour_moves(
    neighbour,
):
    """Regression for the T-172 span rule: PI 2's explicit cant ramp (90 m on a 60 m transition) starts before
    the VPI that bounds the span. A set_radius at PI 2 moves PI 2's curve, and the cant before the span must
    not change, so PI 2's ramp must be inside the span. The same holds for a set_radius at PI 1 or PI 3."""
    cant = (CurveCant(2, 40.0, ramp_in=(90.0, None), ramp_out=(90.0, None)),)
    design = _vpi_before_curve_design(_chain(("clothoid", "clothoid", "clothoid")), cant, k=2)
    base = evaluate_full(design)
    window = next(w for w in base.cant_windows if w[0] == 2)
    _, _, ramp_start, sc, _, _ = window
    ts, _ = curve_stations(base, 2)
    assert ramp_start < ts - 20.0 < sc
    result = set_radius(design, neighbour, 380.0, base=base)
    _assert_stations_before_the_span_unchanged(
        base.alignment, evaluate(result.design), result.span, ramp_start, ts
    )
    assert _assert_outside_span_unchanged(base.alignment, evaluate(result.design), result.span) > 0


def test_a_kind_change_to_bloss_with_a_default_ramp_keeps_the_cant_outside_the_span():
    """Regression for the T-172 span rule: PI 2's default ramp shape follows its transition, so a clothoid to
    Bloss kind change flips the ramp to Bloss. The ramp (90 m, longer than the transition) starts before the
    VPI that bounds the span, and the cant before the span must not change."""
    cant = (CurveCant(2, 40.0, ramp_in=(90.0, None), ramp_out=(90.0, None)),)
    design = _vpi_before_curve_design(_chain(("clothoid", "clothoid", "clothoid")), cant, k=2)
    base = evaluate_full(design)
    window = next(w for w in base.cant_windows if w[0] == 2)
    _, _, ramp_start, sc, _, _ = window
    ts, _ = curve_stations(base, 2)
    assert ramp_start < ts - 20.0 < sc
    result = set_transition(design, 2, entry=TransitionSpec("bloss", 60.0), base=base)
    _assert_stations_before_the_span_unchanged(
        base.alignment, evaluate(result.design), result.span, ramp_start, ts
    )
    assert _assert_outside_span_unchanged(base.alignment, evaluate(result.design), result.span) > 0
