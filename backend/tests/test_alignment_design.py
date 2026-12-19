"""AlignmentDesign evaluator: construction, feasibility, vertical design and cant (ADR 0015 decisions 1–4)."""

import math

import numpy as np
import pytest

from coypu_design.alignment import pi_solver
from coypu_design.alignment.alignment_design import (
    PI,
    VPI,
    AlignmentDesign,
    CurveCant,
    Infeasible,
    TransitionSpec,
    curve_stations,
    evaluate,
    evaluate_full,
)
from coypu_kernel.geometry.cant import RampShape, RotationPivot
from coypu_kernel.lrs import frames
from coypu_kernel.modes import Mode

CLO = lambda length: TransitionSpec("clothoid", length)  # noqa: E731
NONE = TransitionSpec("none", 0.0)


def _design(pis, vpis, cant=(), station_start=0.0, mode=Mode.HEAVY_RAIL, pivot=RotationPivot.LOW_RAIL):
    return AlignmentDesign(
        id="test",
        name="test",
        mode=mode,
        station_start=station_start,
        pis=tuple(pis),
        vpis=tuple(vpis),
        cant=tuple(cant),
        pivot=pivot,
    )


def _two_tangent_design(deflection_rad, side, radius, l1, l2, first=1000.0, second=1500.0):
    """Start at the origin heading east, with one curve at PI 1 turning `side` (+1 left) by `deflection_rad`.
    The end point lies on the outgoing tangent."""
    p1 = np.array([first, 0.0])
    out = np.array([math.cos(side * deflection_rad), math.sin(side * deflection_rad)])
    p2 = p1 + second * out
    pis = [
        PI(0.0, 0.0, None),
        PI(p1[0], p1[1], radius, CLO(l1), CLO(l2)),
        PI(p2[0], p2[1], None),
    ]
    total = first + second
    vpis = [VPI(0.0, 100.0), VPI(total * 0.5, 100.0)]
    return _design(pis, vpis)


def _curve(ev, k):
    """The curve elements of PI `k` in an evaluated design (the chain between its straights)."""
    h = ev.horizontal
    unit = h.units[k]
    start = h.offsets[k]
    segments = h.horizontal.segments[start : start + len(unit.segments)]
    return segments[unit.pre_count :]


CONSTRUCTION = [
    (math.radians(20), 500.0, 60.0, 60.0),
    (math.radians(120), 200.0, 80.0, 80.0),
    (math.radians(60), 400.0, 120.0, 40.0),
    (math.radians(100), 250.0, 30.0, 150.0),
    (math.radians(35), 800.0, 0.0, 90.0),
]


@pytest.mark.parametrize("side", [1.0, -1.0], ids=["left", "right"])
@pytest.mark.parametrize("deflection, radius, l1, l2", CONSTRUCTION)
def test_tangents_pass_through_the_pi_and_the_chain_is_continuous(deflection, radius, l1, l2, side):
    design = _two_tangent_design(deflection, side, radius, l1, l2)
    ev = evaluate_full(design)
    elements = _curve(ev, 1)
    assert [e.kind for e in elements][0] in ("clothoid", "arc")
    pi = np.array([design.pis[1].e, design.pis[1].n])

    ts = np.asarray(elements[0].start)
    heading_in = elements[0].heading_start
    along = np.array([math.cos(heading_in), math.sin(heading_in)])
    offset = pi - ts
    assert abs(offset[0] * along[1] - offset[1] * along[0]) < 1e-9
    assert float(offset @ along) > 0.0

    st = np.asarray(elements[-1].end)
    heading_out = elements[-1].heading_end
    outgoing = np.array([math.cos(heading_out), math.sin(heading_out)])
    back = pi - st
    assert abs(back[0] * outgoing[1] - back[1] * outgoing[0]) < 1e-9
    assert float((st - pi) @ outgoing) > 0.0

    for a, b in zip(elements, elements[1:], strict=False):
        assert np.allclose(np.asarray(a.end), np.asarray(b.start), rtol=0.0, atol=1e-9)
        assert abs(math.remainder(a.heading_end - b.heading_start, 2.0 * math.pi)) < 1e-12


@pytest.mark.parametrize("side", [1.0, -1.0], ids=["left", "right"])
@pytest.mark.parametrize("deflection, radius, l1, l2", CONSTRUCTION)
def test_curvature_is_zero_then_one_over_r_then_zero_and_arc_length_is_r_delta_less_tau(
    deflection, radius, l1, l2, side
):
    design = _two_tangent_design(deflection, side, radius, l1, l2)
    elements = _curve(evaluate_full(design), 1)
    sigma = side
    kinds = [e.kind for e in elements]
    entry_present = l1 > 0
    exit_present = l2 > 0
    expected_kinds = (
        (["clothoid"] if entry_present else []) + ["arc"] + (["clothoid"] if exit_present else [])
    )
    assert kinds == expected_kinds
    index = 0
    if entry_present:
        entry = elements[0]
        assert entry.curvature_start == pytest.approx(0.0, abs=1e-15)
        assert entry.curvature_end == pytest.approx(sigma / radius, rel=1e-12)
        assert entry.length == pytest.approx(l1, abs=1e-12)
        index = 1
    arc = elements[index]
    assert arc.curvature == pytest.approx(sigma / radius, rel=1e-12)
    expected_arc = radius * (deflection - l1 / (2 * radius) - l2 / (2 * radius))
    assert arc.length == pytest.approx(expected_arc, abs=1e-9)
    if exit_present:
        exit_ = elements[index + 1]
        assert exit_.curvature_start == pytest.approx(sigma / radius, rel=1e-12)
        assert exit_.curvature_end == pytest.approx(0.0, abs=1e-15)
        assert exit_.length == pytest.approx(l2, abs=1e-12)


def test_total_heading_change_equals_the_deflection():
    design = _two_tangent_design(math.radians(73), 1.0, 300.0, 70.0, 45.0)
    ev = evaluate_full(design)
    first = _curve(ev, 1)[0]
    last = _curve(ev, 1)[-1]
    assert last.heading_end - first.heading_start == pytest.approx(math.radians(73), abs=1e-12)


def test_the_alignment_is_deterministic_bit_for_bit():
    design = _two_tangent_design(math.radians(60), -1.0, 400.0, 120.0, 40.0)
    a = evaluate(design)
    b = evaluate(design)
    assert a.horizontal.segments == b.horizontal.segments
    assert np.array_equal(a.horizontal.stations, b.horizontal.stations)


def test_design_is_frozen_and_hashable():
    design = _two_tangent_design(math.radians(30), 1.0, 500.0, 60.0, 60.0)
    assert hash(design) == hash(_two_tangent_design(math.radians(30), 1.0, 500.0, 60.0, 60.0))
    with pytest.raises(AttributeError):
        design.name = "changed"  # type: ignore[misc]


def test_overlapping_curves_are_reported_with_their_indices_and_the_overlap():
    p = [
        PI(0.0, 0.0, None),
        PI(1000.0, 0.0, 300.0, CLO(40.0), CLO(40.0)),
        PI(1000.0, 200.0, 300.0, CLO(40.0), CLO(40.0)),
        PI(-1000.0, 200.0, None),
    ]
    design = _design(p, [VPI(0.0, 0.0), VPI(400.0, 0.0)])
    with pytest.raises(Infeasible) as info:
        evaluate(design)
    items = info.value.items
    overlap = [i for i in items if "overlap" in i.sentence]
    assert len(overlap) == 1
    assert overlap[0].element == "PI" and overlap[0].index == 1
    assert "PI 1 and PI 2" in overlap[0].sentence and " m" in overlap[0].sentence


def test_the_overlap_figure_is_the_sum_of_the_two_tangent_lengths_less_the_straight():
    radius, length = 300.0, 40.0
    t1, _ = pi_solver.tangent_lengths(radius, length, length, math.pi / 2)
    straight = 200.0
    expected = 2 * t1 - straight
    p = [
        PI(0.0, 0.0, None),
        PI(1000.0, 0.0, radius, CLO(length), CLO(length)),
        PI(1000.0, straight, radius, CLO(length), CLO(length)),
        PI(-1000.0, straight, None),
    ]
    with pytest.raises(Infeasible) as info:
        evaluate(_design(p, [VPI(0.0, 0.0), VPI(400.0, 0.0)]))
    text = next(i.sentence for i in info.value.items if "overlap" in i.sentence)
    assert f"{expected:.1f} m" in text


def test_negative_arc_length_is_reported_at_its_pi():
    p = [
        PI(0.0, 0.0, None),
        PI(1000.0, 0.0, 100.0, CLO(200.0), CLO(200.0)),
        PI(1000.0, 1000.0, None),
    ]
    with pytest.raises(Infeasible) as info:
        evaluate(_design(p, [VPI(0.0, 0.0), VPI(1000.0, 0.0)]))
    items = info.value.items
    assert [(i.element, i.index) for i in items] == [("PI", 1)]
    assert "arc would have length -" in items[0].sentence


def test_radius_under_the_transition_need_is_reported_at_its_pi():
    p = [
        PI(0.0, 0.0, None),
        PI(1000.0, 0.0, 50.0, CLO(200.0), NONE),
        PI(1000.0, 1000.0, None),
    ]
    with pytest.raises(Infeasible) as info:
        evaluate(_design(p, [VPI(0.0, 0.0), VPI(1000.0, 0.0)]))
    item = info.value.items[0]
    assert (item.element, item.index) == ("PI", 1)
    assert "needs a radius of at least" in item.sentence and "entry transition" in item.sentence


def test_two_pis_at_one_point_are_reported_with_the_index():
    p = [
        PI(0.0, 0.0, None),
        PI(500.0, 0.0, None),
        PI(500.0, 0.0, 300.0, CLO(40.0), CLO(40.0)),
        PI(1000.0, 0.0, None),
    ]
    with pytest.raises(Infeasible) as info:
        evaluate(_design(p, [VPI(0.0, 0.0), VPI(1000.0, 0.0)]))
    assert info.value.items[0].index == 1
    assert "at one point" in info.value.items[0].sentence


def test_a_cubic_transition_past_the_deflection_limit_is_a_warning_at_its_pi_not_a_refusal():
    p = [
        PI(0.0, 0.0, None),
        PI(1000.0, 0.0, 300.0, TransitionSpec("cubic_parabola", 600.0), NONE),
        PI(1000.0, 1000.0, None),
    ]
    ev = evaluate_full(_design(p, [VPI(0.0, 0.0), VPI(1000.0, 0.0)]))
    assert [(w.element, w.index, w.severity) for w in ev.warnings] == [("PI", 1, "warning")]
    assert "PI 1" in ev.warnings[0].sentence and "past the 24.09 degrees" in ev.warnings[0].sentence


def test_a_vpi_ordering_fault_and_a_curve_on_an_endpoint_are_reported():
    p = [PI(0.0, 0.0, None), PI(1000.0, 0.0, None), PI(2000.0, 0.0, None)]
    with pytest.raises(Infeasible) as info:
        evaluate(_design(p, [VPI(0.0, 0.0), VPI(500.0, 0.0), VPI(400.0, 0.0)]))
    assert any(i.element == "VPI" and i.index == 2 for i in info.value.items)
    endpoint = [PI(0.0, 0.0, 200.0), PI(1000.0, 0.0, None)]
    with pytest.raises(Infeasible) as info:
        evaluate(_design(endpoint, [VPI(0.0, 0.0), VPI(1000.0, 0.0)]))
    assert info.value.items[0].index == 0


def _zigzag(count, spacing, radius, transition, offset):
    """A chain of PIs whose headings alternate by about 0.2 rad, so each curve turns enough for its spiral."""
    pts = [np.zeros(2)]
    for i in range(1, count + 1):
        heading = (0.1 + offset * math.sin(0.7 * i)) * (-1.0) ** i
        pts.append(pts[-1] + spacing * np.array([math.cos(heading), math.sin(heading)]))
    pis = [PI(pts[0][0], pts[0][1], None)]
    for i in range(1, count):
        pis.append(PI(pts[i][0], pts[i][1], radius, CLO(transition), CLO(transition)))
    pis.append(PI(pts[count][0], pts[count][1], None))
    length = count * spacing * 0.5
    vpis = [VPI(0.0, 0.0), VPI(length, 0.0)]
    return _design(pis, vpis)


def test_a_feasible_design_never_raises():
    rng = np.random.default_rng(7)
    for _ in range(25):
        radius = float(rng.uniform(300.0, 900.0))
        design = _zigzag(
            count=int(rng.integers(3, 12)),
            spacing=float(rng.uniform(700.0, 1200.0)),
            radius=radius,
            transition=float(rng.uniform(0.0, 0.25 * radius * 0.2)),
            offset=float(rng.uniform(0.0, 0.03)),
        )
        evaluate(design)


def test_vertical_heights_and_grades_follow_the_vpis_outside_their_curves():
    design = _two_tangent_design(math.radians(30), 1.0, 500.0, 60.0, 60.0)
    design = _design(design.pis, [VPI(0.0, 100.0), VPI(1000.0, 103.0), VPI(2000.0, 101.0)])
    profile = evaluate(design).vertical
    assert float(profile.elevation(np.array([0.0]))[0]) == pytest.approx(100.0)
    assert float(profile.elevation(np.array([1000.0]))[0]) == pytest.approx(103.0)
    assert float(profile.elevation(np.array([2000.0]))[0]) == pytest.approx(101.0)
    assert float(profile.gradient(np.array([500.0]))[0]) == pytest.approx(0.003)
    assert float(profile.gradient(np.array([1500.0]))[0]) == pytest.approx(-0.002)


def test_circular_vertical_curve_is_tangent_at_both_ends_and_has_length_r_dg():
    radius = 3000.0
    design = _design(
        _two_tangent_design(math.radians(30), 1.0, 500.0, 60.0, 60.0).pis,
        [VPI(0.0, 100.0), VPI(1000.0, 103.0, radius), VPI(2000.0, 101.0)],
    )
    aln = evaluate(design)
    v = aln.vertical
    g_prev, g_next = 0.003, -0.002
    length = radius * abs(g_next - g_prev)
    half = length / 2.0
    assert v.curve_half_lengths()[1] == pytest.approx(half, abs=1e-9)
    bvc, evc = 1000.0 - half, 1000.0 + half
    assert float(v.gradient(np.array([bvc - 1e-9]))[0]) == pytest.approx(g_prev, abs=1e-9)
    assert float(v.gradient(np.array([bvc + 1e-9]))[0]) == pytest.approx(g_prev, abs=1e-9)
    assert float(v.gradient(np.array([evc - 1e-9]))[0]) == pytest.approx(g_next, abs=1e-9)
    assert float(v.gradient(np.array([evc + 1e-9]))[0]) == pytest.approx(g_next, abs=1e-9)
    assert float(v.elevation(np.array([bvc]))[0]) == pytest.approx(103.0 - g_prev * half, abs=1e-9)
    assert float(v.elevation(np.array([evc]))[0]) == pytest.approx(103.0 + g_next * half, abs=1e-9)


def test_overlapping_vertical_curves_are_reported_with_their_indices():
    # Grades 0.01, −0.1, 0: the curve at VPI 1 has half-length 300 m and at VPI 2 250 m, 100 m apart.
    vpis = [
        VPI(0.0, 0.0),
        VPI(1000.0, 10.0, 600.0 / 0.11),
        VPI(1100.0, 0.0, 5000.0),
        VPI(2000.0, 0.0),
    ]
    design = _design(_two_tangent_design(math.radians(30), 1.0, 500.0, 60.0, 60.0).pis, vpis)
    with pytest.raises(Infeasible) as info:
        evaluate(design)
    overlap = [i for i in info.value.items if i.element == "VPI" and "overlap" in i.sentence]
    assert len(overlap) == 1 and overlap[0].index == 1
    assert "VPI 1 and VPI 2 overlap by 450.0 m" in overlap[0].sentence


def _curve_stations(design, k):
    """(TS, SC, CS, ST) stations of PI `k`: the entry transition's length sets SC, the arc's length CS."""
    ev = evaluate_full(design)
    elements = _curve(ev, k)
    ts, st = curve_stations(ev, k)
    l1 = elements[0].length if elements[0].kind == "clothoid" and elements[0].curvature_start == 0.0 else 0.0
    arc = next(e for e in elements if e.kind == "arc")
    sc = ts + l1
    cs = sc + arc.length
    return ts, sc, cs, st


def test_cant_ramps_follow_the_transitions_by_default_and_roll_is_the_rule():
    design = _two_tangent_design(math.radians(40), 1.0, 400.0, 90.0, 60.0)
    design = _design(design.pis, design.vpis, cant=[CurveCant(1, 120.0)])
    aln = evaluate(design)
    ts, sc, cs, st = _curve_stations(design, 1)
    cant = aln.cant
    assert sc - ts == pytest.approx(90.0, abs=1e-9)
    assert st - cs == pytest.approx(60.0, abs=1e-9)
    assert float(cant.cant(np.array([ts]))[0]) == pytest.approx(0.0, abs=1e-6)
    assert float(cant.cant(np.array([ts + 45.0]))[0]) == pytest.approx(60.0, abs=1e-6)
    assert float(cant.cant(np.array([sc]))[0]) == pytest.approx(120.0, abs=1e-9)
    assert float(cant.cant(np.array([(sc + cs) / 2.0]))[0]) == pytest.approx(120.0, abs=1e-9)
    assert float(cant.cant(np.array([st]))[0]) == pytest.approx(0.0, abs=1e-6)
    fr = frames(aln, np.array([sc + 30.0]))
    arc_curvature = float(_curve(evaluate_full(design), 1)[1].curvature)
    expected = -np.sign(arc_curvature) * math.asin(120.0 / 1500.0)
    assert float(fr.roll[0]) == pytest.approx(expected, abs=1e-9)


def test_explicit_ramp_length_is_honoured():
    design = _two_tangent_design(math.radians(40), -1.0, 400.0, 90.0, 60.0)
    design = _design(design.pis, design.vpis, cant=[CurveCant(1, 100.0, ramp_in=(30.0, "linear"))])
    aln = evaluate(design)
    ts, sc, _, _ = _curve_stations(design, 1)
    assert float(aln.cant.cant(np.array([sc - 30.0]))[0]) == pytest.approx(0.0, abs=1e-6)
    assert float(aln.cant.cant(np.array([sc - 15.0]))[0]) == pytest.approx(50.0, abs=1e-6)
    assert float(aln.cant.cant(np.array([sc]))[0]) == pytest.approx(100.0, abs=1e-9)
    assert float(aln.cant.cant(np.array([ts + 10.0]))[0]) == pytest.approx(0.0, abs=1e-9)


def test_cant_on_an_angle_point_is_reported_and_a_bloss_ramp_is_built():
    design = _two_tangent_design(math.radians(40), 1.0, 400.0, 90.0, 60.0)
    on_corner = _design(design.pis, design.vpis, cant=[CurveCant(0, 50.0)])
    with pytest.raises(Infeasible) as info:
        evaluate(on_corner)
    assert info.value.items[0].element == "CANT" and info.value.items[0].index == 0
    bloss = _design(design.pis, design.vpis, cant=[CurveCant(1, 50.0, ramp_in=(None, "bloss"))])
    assert RampShape.BLOSS in evaluate(bloss).cant.ramp_shapes


def test_a_road_design_evaluates_with_crossfall_read_as_cant():
    design = _two_tangent_design(math.radians(40), 1.0, 400.0, 90.0, 60.0)
    road = _design(design.pis, design.vpis, cant=[CurveCant(1, 20.0)], mode=Mode.ROAD_SERVICE)
    aln = evaluate(road)
    assert aln.mode is Mode.ROAD_SERVICE
    assert float(aln.cant.cant_mm.max()) == pytest.approx(20.0)


def _three_pis(middle):
    return (PI(0.0, 0.0, None), middle, PI(3000.0, 0.0, None))


@pytest.mark.parametrize("bad", [-5.0, math.nan, math.inf], ids=["negative", "nan", "inf"])
def test_a_negative_or_non_finite_transition_length_is_infeasible_at_its_pi(bad):
    middle = PI(1500.0, 300.0, 400.0, TransitionSpec("clothoid", bad), NONE)
    design = _design(_three_pis(middle), [VPI(0.0, 0.0), VPI(3000.0, 0.0)])
    with pytest.raises(Infeasible) as exc:
        evaluate(design)
    assert [(item.element, item.index) for item in exc.value.items] == [("PI", 1)]
    assert "transition at PI 1" in exc.value.items[0].sentence


@pytest.mark.parametrize("side", ["entry", "exit"])
def test_a_none_transition_with_a_length_is_named_with_its_pi_and_side(side):
    """T-173 item 3: the sentence for a none transition that has a length, at PI 3, on either side."""
    none_side = TransitionSpec("none", 12.0)
    clothoid = CLO(40.0)
    middle = (
        PI(2500.0, 500.0, 300.0, none_side, clothoid)
        if side == "entry"
        else PI(2500.0, 500.0, 300.0, clothoid, none_side)
    )
    pis = (PI(0.0, 0.0, None), PI(1000.0, 0.0, None), PI(2000.0, 0.0, None), middle, PI(3000.0, 0.0, None))
    with pytest.raises(Infeasible) as exc:
        evaluate(_design(pis, [VPI(0.0, 0.0), VPI(3000.0, 0.0)]))
    sentences = [item.sentence for item in exc.value.items]
    assert f"PI 3 has no {side} transition, but a transition length of 12 m" in sentences


def test_non_finite_coordinates_are_infeasible_at_their_pi():
    pis = (PI(0.0, 0.0, None), PI(math.nan, 0.0, None), PI(3000.0, 0.0, None))
    with pytest.raises(Infeasible) as exc:
        evaluate(_design(pis, [VPI(0.0, 0.0), VPI(3000.0, 0.0)]))
    assert [(item.element, item.index) for item in exc.value.items] == [("PI", 1)]


def test_a_non_finite_vpi_is_infeasible_at_its_index():
    vpis = [VPI(0.0, 0.0), VPI(1500.0, math.nan), VPI(3000.0, 0.0)]
    with pytest.raises(Infeasible) as exc:
        evaluate(_design(_three_pis(PI(1500.0, 300.0, 400.0)), vpis))
    assert ("VPI", 1) in [(item.element, item.index) for item in exc.value.items]


def test_a_duplicate_vpi_station_is_infeasible_at_the_second_index():
    vpis = [VPI(0.0, 0.0), VPI(1500.0, 0.0), VPI(1500.0, 1.0), VPI(3000.0, 0.0)]
    with pytest.raises(Infeasible) as exc:
        evaluate(_design(_three_pis(PI(1500.0, 300.0, 400.0)), vpis))
    assert ("VPI", 2) in [(item.element, item.index) for item in exc.value.items]


@pytest.mark.parametrize(
    "cant_mm, wording",
    [(math.nan, "not a finite number"), (1500.0, "not below the base width")],
    ids=["nan", "at-base"],
)
def test_a_cant_that_is_not_finite_or_not_below_the_base_is_infeasible_at_its_pi(cant_mm, wording):
    pis = (PI(0.0, 0.0, None), PI(1500.0, 0.0, 500.0), PI(1500.0, 1500.0, None))
    design = _design(pis, [VPI(0.0, 0.0), VPI(3000.0, 0.0)], cant=[CurveCant(1, cant_mm)])
    with pytest.raises(Infeasible) as exc:
        evaluate(design)
    items = [item for item in exc.value.items if item.element == "CANT"]
    assert [item.index for item in items] == [1]
    assert wording in items[0].sentence


def _bent_pis(distance):
    """Two bent curves: PI 2 lies `distance` from PI 1 along a bearing of 0.5 rad, so both PIs deflect."""
    p2 = (1500.0 + distance * math.cos(0.5), distance * math.sin(0.5))
    p3 = (p2[0] + 1500.0 * math.cos(1.2), p2[1] + 1500.0 * math.sin(1.2))
    return (
        PI(0.0, 0.0, None),
        PI(1500.0, 0.0, 400.0, CLO(60.0), CLO(60.0)),
        PI(p2[0], p2[1], 400.0, CLO(60.0), CLO(60.0)),
        PI(p3[0], p3[1], None),
    )


def test_two_curves_that_touch_with_no_straight_between_them_are_feasible():
    vpis = [VPI(0.0, 0.0), VPI(100.0, 0.0)]
    distance = 1000.0
    for _ in range(60):
        solves = evaluate_full(_design(_bent_pis(distance), vpis)).horizontal.solves
        gap = distance - solves[1].t2 - solves[2].t1
        distance -= gap
    assert abs(gap) < 1e-9
    evaluate(_design(_bent_pis(distance), vpis))


def test_the_horizontal_overlap_sentence_gives_the_figure_and_a_remedy():
    from coypu_design.alignment.alignment_design import _pair_overlap_sentence

    sentence = _pair_overlap_sentence(1, 4, 12.5)
    assert "12.5 m" in sentence
    assert "move a PI 12.5 m apart" in sentence


def test_the_vertical_overlap_sentence_gives_the_half_length_sum_and_a_remedy():
    from coypu_design.alignment.vertical_design import build_vertical

    profile, issues = build_vertical(
        [0.0, 1000.0, 1100.0, 2000.0],
        [0.0, 10.0, 0.0, 0.0],
        [None, 5000.0, 5000.0, None],
        0.0,
        2000.0,
    )
    assert profile is None
    text = str(next(error for index, error in issues if index == 1))
    assert "their half lengths total 525.0 m across a 100.0 m gap" in text
    assert "reduce a radius" in text


# --- T-248 contract 1: every vertical curve is built with its VPI's kind -----------------------------------


def _curve_kinds(vertical):
    return [curve.kind for curve in sorted(vertical.curves, key=lambda curve: curve.station)]


def test_build_vertical_builds_each_curve_with_its_vpis_kind():
    from coypu_design.alignment.vertical_design import build_vertical

    args = ([0.0, 400.0, 800.0, 1200.0], [0.0, 4.0, 1.0, 0.0], [None, 4000.0, 4000.0, None], 0.0, 1200.0)
    profile, issues = build_vertical(*args, ["circular", "parabolic", "circular", "circular"])
    assert issues == []
    assert _curve_kinds(profile) == ["parabolic", "circular"]
    default, _ = build_vertical(*args)
    assert _curve_kinds(default) == ["circular", "circular"]
    for given, built in zip(
        sorted(default.curves, key=lambda c: c.station),
        sorted(profile.curves, key=lambda c: c.station),
        strict=True,
    ):
        assert built.length == pytest.approx(given.length, abs=1e-12)


def test_a_design_with_a_parabolic_and_a_circular_vpi_builds_curves_of_those_kinds():
    vpis = [VPI(0.0, 0.0), VPI(400.0, 4.0, 4000.0, "parabolic"), VPI(800.0, 1.0, 4000.0), VPI(1200.0, 0.0)]
    pis = [PI(0.0, 0.0, None), PI(1300.0, 0.0, None)]
    vertical = evaluate(_design(pis, vpis)).vertical
    assert _curve_kinds(vertical) == ["parabolic", "circular"]
    circular = _design(pis, [VPI(v.station, v.height, v.radius) for v in vpis])
    same = evaluate(circular).vertical
    for s in np.linspace(0.0, 1200.0, 241):
        assert vertical.elevation(s) == pytest.approx(same.elevation(s), abs=1e-12)


def test_the_ifc_export_records_each_vertical_curves_vpi_kind(tmp_path):
    """Both kinds are written as `PARABOLICARC`, the parabola the kernel evaluates (ifc-mapping.md), and each
    segment's `COYPU_Design.VerticalCurveKind` names its VPI's kind; the reader restores both."""
    pytest.importorskip("ifcopenshell")
    from dataclasses import replace

    import ifcopenshell

    from coypu_io_ifc import alignment_import
    from test_ifc_alignment_export import H0, _export, _kind_of, _layout, _segments
    from test_ifc_alignment_export import _design as ifc_design

    vpis = (
        VPI(500.0, H0),
        VPI(900.0, H0 + 4.0, 4000.0, "parabolic"),
        VPI(1300.0, H0 + 1.0, 4000.0, "circular"),
        VPI(1700.0, H0),
    )
    alignment = evaluate(replace(ifc_design(cant=False), vpis=vpis))
    path = _export(tmp_path, alignment)
    file = ifcopenshell.open(str(path))
    curves = [
        s
        for s in _segments(file, _layout(file, "IfcAlignmentVertical"))
        if s.DesignParameters.PredefinedType != "CONSTANTGRADIENT"
    ]
    assert [s.DesignParameters.PredefinedType for s in curves] == ["PARABOLICARC", "PARABOLICARC"]
    assert [_kind_of(file, s) for s in curves] == ["parabolic", "circular"]
    (imported,) = alignment_import.read_alignments(path)
    assert _curve_kinds(imported.alignment.vertical) == ["parabolic", "circular"]
