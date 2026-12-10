"""Span-local edits: the EditSpan, locality of the rebuilt work, locks and refusals (ADR 0015 §5 and §6)."""

import importlib
from dataclasses import replace

import numpy as np
import pytest

from coypu_builder.domain.design import (
    PI,
    VPI,
    AlignmentDesign,
    Infeasible,
    LockedEdit,
    TransitionSpec,
    derive,
)
from coypu_builder.domain.design.alignment_design import (
    LOCK_POSITION,
    LOCK_RADIUS,
    LOCK_TRANSITION_LENGTHS,
    curve_stations,
    evaluate,
    evaluate_full,
    reevaluate,
)
from coypu_builder.domain.design.edits import (
    delete_pi,
    insert_pi,
    move_pi,
    move_vpi,
    set_cant,
    set_radius,
    set_transition,
    set_vertical_radius,
)
from coypu_builder.domain.geometry.cant import RotationPivot
from coypu_builder.domain.model.modes import Mode

alignment_module = importlib.import_module("coypu_builder.domain.design.alignment_design")


def _clo(length):
    return TransitionSpec("clothoid", length)


def _long_design(locks_on=None):
    """Twelve PIs in a gentle serpentine, about 16 km long, so most units lie outside any one edit's span."""
    pis = [PI(0.0, 0.0, None)]
    radii = [400.0, 350.0, 420.0, 380.0, 360.0, 410.0, 390.0, 370.0, 400.0, 340.0]
    headings = [0.2, -0.25, 0.22, -0.2, 0.24, -0.23, 0.21, -0.22, 0.2, -0.24]
    x = y = 0.0
    heading = 0.0
    for k in range(10):
        heading += headings[k]
        x += 1500.0 * np.cos(heading)
        y += 1500.0 * np.sin(heading)
        pis.append(PI(x, y, radii[k], _clo(60.0), _clo(60.0)))
    heading += 0.2
    x += 1500.0 * np.cos(heading)
    y += 1500.0 * np.sin(heading)
    pis.append(PI(x, y, None))
    if locks_on is not None:
        index, locks = locks_on
        old = pis[index]
        pis[index] = PI(old.e, old.n, old.radius, old.entry, old.exit, frozenset(locks))
    vpis = [VPI(0.0, 0.0), VPI(6000.0, 4.0), VPI(14000.0, 0.0)]
    return AlignmentDesign(
        id="edits",
        name="edits",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=tuple(pis),
        vpis=tuple(vpis),
        pivot=RotationPivot.LOW_RAIL,
    )


def _point(aln, s):
    return aln.horizontal.point(np.array([s], dtype=np.float64))[0]


def test_move_pi_span_bounds_the_change_and_delta_is_the_exact_length_change():
    design = _long_design()
    base = evaluate(design)
    result = move_pi(design, 6, design.pis[6].e + 30.0, design.pis[6].n - 15.0)
    moved, span = result.design, result.span
    after = evaluate(moved)
    assert span.alignment_id == design.id
    assert span.delta == pytest.approx(after.length - base.length, abs=1e-9)
    assert span.after[1] - span.after[0] == pytest.approx(
        span.before[1] - span.before[0] + span.delta, abs=1e-9
    )
    assert span.before[0] < span.before[1]
    assert span.before[1] <= base.station_end + 1e-9


def test_geometry_before_the_span_is_unchanged_and_after_it_is_shifted_by_delta():
    design = _long_design()
    base = evaluate(design)
    result = move_pi(design, 6, design.pis[6].e + 30.0, design.pis[6].n - 15.0)
    moved, span = result.design, result.span
    after = evaluate(moved)
    for s in np.linspace(base.station_start, span.before[0] - 1.0, 9):
        assert np.allclose(_point(base, s), _point(after, s), rtol=0.0, atol=1e-9)
    for s in np.linspace(span.before[1] + 1.0, base.station_end - 1.0, 9):
        assert np.allclose(_point(base, s), _point(after, s + span.delta), rtol=0.0, atol=1e-9)


def test_vpis_beyond_the_change_shift_by_delta_and_the_span_reaches_the_first_one():
    design = _long_design()
    result = move_pi(design, 6, design.pis[6].e + 30.0, design.pis[6].n - 15.0)
    moved, span = result.design, result.span
    before_stations = [v.station for v in design.vpis]
    after_stations = [v.station for v in moved.vpis]
    assert span.before[1] >= before_stations[2]
    assert after_stations[0] == before_stations[0]
    assert after_stations[2] == pytest.approx(before_stations[2] + span.delta, abs=1e-9)
    assert [v.height for v in moved.vpis] == [v.height for v in design.vpis]


def test_a_move_that_changes_nothing_has_zero_delta_and_a_point_span():
    design = _long_design()
    result = move_pi(design, 6, design.pis[6].e, design.pis[6].n)
    moved, span = result.design, result.span
    assert span.delta == 0.0
    assert moved.pis == design.pis
    assert span.after == pytest.approx(span.before)


def test_reevaluate_matches_a_full_evaluation_segment_for_segment_after_a_move():
    design = _long_design()
    previous = evaluate_full(design)
    moved = design.pis[4]
    pis = (
        design.pis[:4]
        + (PI(moved.e + 40.0, moved.n + 20.0, moved.radius, moved.entry, moved.exit),)
        + design.pis[5:]
    )
    candidate = AlignmentDesign(**{**_fields(design), "pis": pis})
    incremental = reevaluate(previous, candidate)
    full = evaluate_full(candidate)
    assert incremental.alignment.horizontal.segments == full.alignment.horizontal.segments
    assert np.array_equal(incremental.alignment.horizontal.stations, full.alignment.horizontal.stations)


def _fields(design):
    return {
        "id": design.id,
        "name": design.name,
        "mode": design.mode,
        "station_start": design.station_start,
        "pis": design.pis,
        "vpis": design.vpis,
        "cant": design.cant,
        "chainage_breaks": design.chainage_breaks,
        "pivot": design.pivot,
        "gauge_mm": design.gauge_mm,
        "base_mm": design.base_mm,
    }


def test_a_span_edit_rebuilds_only_the_pis_near_the_change(monkeypatch):
    design = _long_design()
    evaluate_full(design)
    solved: list[int] = []
    real_solve = alignment_module._solve

    def counting_solve(k, points, pis):
        solved.append(k)
        return real_solve(k, points, pis)

    monkeypatch.setattr(alignment_module, "_solve", counting_solve)
    previous = evaluate_full(design)
    solved.clear()
    k = 6
    moved = _fields(design)
    moved["pis"] = (
        design.pis[:k]
        + (
            PI(
                design.pis[k].e + 30.0,
                design.pis[k].n - 15.0,
                design.pis[k].radius,
                design.pis[k].entry,
                design.pis[k].exit,
            ),
        )
        + design.pis[k + 1 :]
    )
    reevaluate(previous, AlignmentDesign(**moved))
    assert solved, "the changed PI must be rebuilt"
    assert set(solved) <= set(range(k - 2, k + 4))
    assert len(solved) <= 6


def test_a_locked_position_refuses_a_move():
    design = _long_design(locks_on=(3, [LOCK_POSITION]))
    with pytest.raises(LockedEdit):
        move_pi(design, 3, design.pis[3].e + 5.0, design.pis[3].n)


def test_a_locked_radius_refuses_a_radius_change_and_an_unlocked_one_does_not():
    design = _long_design(locks_on=(4, [LOCK_RADIUS]))
    with pytest.raises(LockedEdit):
        set_radius(design, 4, 500.0)
    free = _long_design()
    result = set_radius(free, 4, 500.0)
    changed, span = result.design, result.span
    assert changed.pis[4].radius == 500.0
    assert span.delta != 0.0


def test_locked_transition_lengths_refuse_a_length_change_but_not_an_unchanged_length():
    design = _long_design(locks_on=(5, [LOCK_TRANSITION_LENGTHS]))
    with pytest.raises(LockedEdit):
        set_transition(design, 5, entry=_clo(40.0))
    result = set_transition(design, 5, entry=_clo(60.0))
    unchanged, span = result.design, result.span
    assert unchanged.pis[5].entry == _clo(60.0)
    assert span.delta == pytest.approx(0.0, abs=1e-9)


def test_an_edit_that_makes_the_design_infeasible_is_refused():
    design = _long_design()
    neighbour = design.pis[7]
    with pytest.raises(Infeasible):
        move_pi(design, 6, neighbour.e, neighbour.n)


def test_an_infeasible_base_is_refused_before_any_edit():
    p = [
        PI(0.0, 0.0, None),
        PI(1000.0, 0.0, 300.0, _clo(40.0), _clo(40.0)),
        PI(1000.0, 200.0, 300.0, _clo(40.0), _clo(40.0)),
        PI(-1000.0, 200.0, None),
    ]
    broken = AlignmentDesign(
        id="broken",
        name="broken",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=tuple(p),
        vpis=(VPI(0.0, 0.0), VPI(400.0, 0.0)),
    )
    with pytest.raises(Infeasible):
        move_pi(broken, 1, 1000.0, 10.0)


def test_insert_then_delete_restores_the_geometry_and_the_spans_cancel():
    design = _long_design()
    base = evaluate(design)
    new_pi = PI(design.pis[5].e + 700.0, design.pis[5].n + 500.0, 360.0, _clo(50.0), _clo(50.0))
    result = insert_pi(design, 6, new_pi)
    inserted, add = result.design, result.span
    assert len(inserted.pis) == len(design.pis) + 1
    assert add.delta > 0.0
    result = delete_pi(inserted, 6)
    restored, remove = result.design, result.span
    assert restored.pis == design.pis
    assert remove.delta == pytest.approx(-add.delta, abs=1e-9)
    assert evaluate(restored).length == pytest.approx(base.length, abs=1e-9)


def test_insert_and_delete_refuse_endpoints_and_out_of_range_indices():
    design = _long_design()
    with pytest.raises(ValueError):
        insert_pi(design, 0, PI(1.0, 1.0, None))
    with pytest.raises(ValueError):
        delete_pi(design, 0)
    with pytest.raises(ValueError):
        delete_pi(design, len(design.pis) - 1)
    with pytest.raises(IndexError):
        move_pi(design, 99, 0.0, 0.0)


def test_a_cant_edit_changes_no_horizontal_geometry():
    design = _long_design()
    base = evaluate(design)
    result = set_cant(design, 6, 80.0)
    changed, span = result.design, result.span
    after = evaluate(changed)
    assert span.delta == 0.0
    assert np.array_equal(after.horizontal.stations, base.horizontal.stations)
    assert all(a == b for a, b in zip(after.horizontal.segments, base.horizontal.segments, strict=True))
    ts, st = curve_stations(evaluate_full(design), 6)
    assert float(after.cant.cant(np.array([0.5 * (ts + st)]))[0]) == pytest.approx(80.0, abs=1e-6)


def test_a_vertical_edit_changes_no_horizontal_geometry_and_moves_the_profile_only():
    design = _long_design()
    base = evaluate(design)
    result = move_vpi(design, 1, height=7.0)
    moved, span = result.design, result.span
    after = evaluate(moved)
    assert span.delta == 0.0
    assert all(a == b for a, b in zip(after.horizontal.segments, base.horizontal.segments, strict=True))
    assert float(after.vertical.elevation(np.array([design.vpis[1].station]))[0]) == pytest.approx(
        7.0, abs=1e-9
    )
    assert float(base.vertical.elevation(np.array([design.vpis[1].station]))[0]) == pytest.approx(
        4.0, abs=1e-9
    )


def test_a_vertical_curve_longer_than_its_neighbours_is_refused_and_reported_at_both_vpis():
    design = _long_design()
    with pytest.raises(Infeasible) as info:
        set_vertical_radius(design, 1, 1.0e9)
    items = [(item.element, item.index) for item in info.value.items]
    assert items == [("VPI", 0), ("VPI", 1)]
    assert all("VPI 1" in item.sentence and "past" in item.sentence for item in info.value.items)


def _with_end_vpi(design):
    end = evaluate(design).station_end
    return replace(design, vpis=design.vpis[:-1] + (VPI(end, 0.0),))


@pytest.mark.parametrize(
    "index, dx, dy",
    [(10, 30.0, -15.0), (10, -30.0, 15.0), (11, 60.0, 0.0), (11, -60.0, 0.0)],
    ids=["last-inner-longer", "last-inner-shorter", "end-longer", "end-shorter"],
)
def test_the_end_vpi_follows_the_new_end_for_a_longer_and_a_shorter_move(index, dx, dy):
    design = _with_end_vpi(_long_design())
    pi = design.pis[index]
    result = move_pi(design, index, pi.e + dx, pi.n + dy)
    after = evaluate(result.design)
    assert result.design.vpis[-1].station == pytest.approx(after.station_end, abs=1e-9)
    assert result.span.delta == pytest.approx(after.station_end - evaluate(design).station_end, abs=1e-9)


def test_a_chainage_break_beyond_the_span_moves_by_the_delta():
    from coypu_builder.domain.design.alignment_design import ChainageBreak

    design = replace(_long_design(), chainage_breaks=(ChainageBreak(14000.0, 14000.0, 14000.0),))
    result = move_pi(design, 6, design.pis[6].e + 30.0, design.pis[6].n - 15.0)
    assert result.design.chainage_breaks[0].station == pytest.approx(14000.0 + result.span.delta, abs=1e-9)


def test_vpis_closer_than_the_delta_are_accepted_when_they_stay_ordered():
    base = evaluate(_long_design())
    end = base.station_end
    design = replace(
        _long_design(),
        vpis=(VPI(0.0, 0.0), VPI(end - 40.0, 3.0), VPI(end - 20.0, 3.5), VPI(end, 0.0)),
    )
    last, end_pi = design.pis[10], design.pis[11]
    heading = np.array([end_pi.e - last.e, end_pi.n - last.n])
    step = heading / np.hypot(*heading) * 60.0
    result = move_pi(design, 11, float(end_pi.e - step[0]), float(end_pi.n - step[1]))
    assert result.span.delta < -25.0
    stations = [v.station for v in result.design.vpis]
    assert all(b > a for a, b in zip(stations, stations[1:], strict=False))
    assert 0.0 < stations[2] - stations[1] < abs(result.span.delta)
    assert stations[-1] == pytest.approx(evaluate(result.design).station_end, abs=1e-9)


def _dense_matches(base, after, delta, s, shift):
    point_b = base.horizontal.point(np.array([s]))[0]
    point_a = after.horizontal.point(np.array([s + shift]))[0]
    height_b = float(base.vertical.elevation(np.array([s]))[0])
    height_a = float(after.vertical.elevation(np.array([s + shift]))[0])
    cant_b = float(base.cant.cant(np.array([s]))[0])
    cant_a = float(after.cant.cant(np.array([s + shift]))[0])
    return (
        float(np.hypot(*(point_b - point_a))),
        abs(height_b - height_a),
        abs(cant_b - cant_a),
    )


def _assert_outside_span_matches(base, after, span):
    if span.before[0] - 1.0 > base.station_start:
        for s in np.linspace(base.station_start, span.before[0] - 1.0, 40):
            assert max(_dense_matches(base, after, span.delta, s, 0.0)) <= 1e-9
    if span.before[1] + 1.0 < base.station_end - 1.0:
        for s in np.linspace(span.before[1] + 1.0, base.station_end - 1.0, 40):
            assert max(_dense_matches(base, after, span.delta, s, span.delta)) <= 1e-9


def test_outside_the_span_position_height_and_cant_match_the_base_at_shifted_stations():
    design = _long_design()
    base = evaluate(design)
    result = move_pi(design, 6, design.pis[6].e + 30.0, design.pis[6].n - 15.0)
    _assert_outside_span_matches(base, evaluate(result.design), result.span)


def test_inserting_a_pi_leaves_height_and_cant_outside_the_span_unchanged():
    design = _long_design()
    base = evaluate(design)
    mid = (np.array([design.pis[5].e, design.pis[5].n]) + np.array([design.pis[6].e, design.pis[6].n])) / 2.0
    result = insert_pi(design, 6, PI(float(mid[0]) + 40.0, float(mid[1]), None))
    _assert_outside_span_matches(base, evaluate(result.design), result.span)


def test_the_span_of_a_horizontal_edit_covers_the_curve_and_reaches_the_neighbouring_vpis():
    design = _long_design()
    base_ev = evaluate_full(design)
    ts, st = curve_stations(base_ev, 6)
    result = move_pi(design, 6, design.pis[6].e + 30.0, design.pis[6].n - 15.0)
    assert result.span.before[0] <= ts + 1e-6
    assert result.span.before[1] >= st - 1e-6
    assert result.span.before[0] == pytest.approx(6000.0, abs=1e-6)
    assert result.span.before[1] == pytest.approx(evaluate(design).station_end, abs=1e-6)


def _interior_vpi_design():
    """Five VPIs with the last at the alignment end, so the middle VPIs are clear of both ends."""
    design = replace(
        _long_design(),
        vpis=(VPI(0.0, 0.0), VPI(3000.0, 4.0), VPI(6000.0, 0.0), VPI(10000.0, 3.0), VPI(14000.0, 0.0)),
    )
    return _with_end_vpi(design)


def test_a_vertical_edit_spans_from_the_previous_vpi_to_the_next():
    result = move_vpi(_interior_vpi_design(), 2, height=-2.0)
    assert result.span.before == pytest.approx((3000.0, 10000.0), abs=1e-6)
    assert result.span.delta == 0.0


def _short_ends_design():
    """Design B's shape: the first VPI 500 m in from the start, the last VPI short of the end."""
    return replace(_long_design(), vpis=(VPI(500.0, 0.0), VPI(6000.0, 4.0), VPI(14000.0, 0.0)))


def test_a_vertical_edit_next_to_a_short_end_vpi_reaches_the_alignment_end():
    design = _long_design()
    end = evaluate(design).station_end
    result = move_vpi(design, 1, height=7.0)
    assert result.span.before == pytest.approx((0.0, end), abs=1e-6)
    assert result.span.delta == 0.0


def test_a_vertical_edit_next_to_a_short_start_vpi_reaches_the_alignment_start_and_end():
    design = _short_ends_design()
    end = evaluate(design).station_end
    result = move_vpi(design, 1, height=7.0)
    assert result.span.before == pytest.approx((0.0, end), abs=1e-6)


def test_moving_a_first_vpi_short_of_the_start_reaches_the_start():
    result = move_vpi(_short_ends_design(), 0, height=2.0)
    assert result.span.before[0] == pytest.approx(0.0, abs=1e-6)


def test_moving_a_last_vpi_short_of_the_end_reaches_the_end():
    design = _long_design()
    end = evaluate(design).station_end
    result = move_vpi(design, 2, height=1.0)
    assert result.span.before[1] == pytest.approx(end, abs=1e-6)


def test_a_vertical_edit_next_to_the_last_vpi_on_the_kralupy_derivation_reaches_the_end(kralupy):
    design = derive(kralupy.alignment).design
    assert design is not None
    result = move_vpi(design, len(design.vpis) - 2, height=design.vpis[-2].height - 0.3)
    assert result.span.before[1] == pytest.approx(18184.97, abs=0.01)
    assert result.span.before[1] == pytest.approx(evaluate(design).station_end, abs=1e-6)


def _early_vpi_design():
    """VPI 1 lies before the first curve's TS (about 1420 m), so a move of PI 0 or PI 1 reaches the start only
    through the first straight, not through the profile extension."""
    return replace(
        _long_design(),
        vpis=(VPI(0.0, 0.0), VPI(1000.0, 4.0), VPI(8000.0, 0.0), VPI(14000.0, 0.0)),
    )


def test_moving_pi_0_spans_from_the_alignment_start():
    design = _early_vpi_design()
    result = move_pi(design, 0, design.pis[0].e + 8.0, design.pis[0].n)
    assert result.span.before[0] == pytest.approx(0.0, abs=1e-6)


def test_moving_pi_1_spans_from_the_alignment_start():
    design = _early_vpi_design()
    result = move_pi(design, 1, design.pis[1].e + 3.0, design.pis[1].n - 6.0)
    assert result.span.before[0] == pytest.approx(0.0, abs=1e-6)


def test_inserting_an_angle_point_at_index_1_spans_from_the_alignment_start():
    design = _early_vpi_design()
    result = insert_pi(design, 1, PI(700.0, 150.0, None))
    assert result.span.before[0] == pytest.approx(0.0, abs=1e-6)


def _angle_point_design():
    """A short design whose PI 1 is an angle point and whose PI 2 curve has transitions short enough that
    either PI can be deleted: PI 2's turn after deleting PI 1 is 0.28 rad, against 0.20 rad of transitions."""
    pis = (
        PI(0.0, 0.0, None),
        PI(1500.0, 200.0, None),
        PI(2800.0, 800.0, 400.0, _clo(40.0), _clo(40.0)),
        PI(4300.0, 800.0, None),
    )
    return replace(_short_design(), id="angle", pis=pis, vpis=(VPI(0.0, 0.0), VPI(4300.0, 0.0)))


def test_deleting_pi_1_spans_from_the_alignment_start():
    design = _angle_point_design()
    result = delete_pi(design, 1)
    assert result.span.before[0] == pytest.approx(0.0, abs=1e-6)


def test_a_horizontal_edit_that_reaches_a_short_start_vpi_extends_to_the_start():
    design = _short_ends_design()
    result = move_pi(design, 3, design.pis[3].e + 30.0, design.pis[3].n - 15.0)
    assert result.span.delta != 0.0
    assert result.span.before[0] == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize(
    "edit", ["move_end_pi", "move_last_inner_pi", "insert_before_end", "delete_last_inner"]
)
def test_an_edit_that_turns_the_last_straight_spans_to_the_alignment_end(edit):
    design = _angle_point_design() if edit == "delete_last_inner" else _long_design()
    end = evaluate(design).station_end
    last = len(design.pis) - 1
    if edit == "move_end_pi":
        result = move_pi(design, last, design.pis[last].e + 5.0, design.pis[last].n)
    elif edit == "move_last_inner_pi":
        result = move_pi(design, last - 1, design.pis[last - 1].e + 5.0, design.pis[last - 1].n - 5.0)
    elif edit == "insert_before_end":
        a, b = design.pis[last - 1], design.pis[last]
        result = insert_pi(design, last, PI(0.5 * (a.e + b.e), 0.5 * (a.n + b.n) + 40.0, None))
    else:
        result = delete_pi(design, last - 1)
    assert result.span.before[1] == pytest.approx(end, abs=1e-6)


def test_a_vertical_radius_change_spans_only_its_own_curve():
    design = replace(_long_design(), vpis=(VPI(0.0, 0.0), VPI(6000.0, 40.0, 2000.0), VPI(14000.0, 0.0)))
    old_half = float(evaluate(design).vertical.curve_half_lengths()[1])
    for radius in (6000.0, 500.0):
        result = set_vertical_radius(design, 1, radius)
        new_half = float(evaluate(result.design).vertical.curve_half_lengths()[1])
        half = max(old_half, new_half)
        assert result.span.before == pytest.approx((6000.0 - half, 6000.0 + half), abs=1e-9)
        assert result.span.delta == 0.0
        assert (new_half > old_half) == (radius > 2000.0)


def test_a_lengthened_cant_ramp_spans_the_new_window():
    first = set_cant(_short_design(), 1, 90.0)
    lengthened = set_cant(first.design, 1, 90.0, ramp_in=(200.0, None), base=first.evaluation)
    new_window = lengthened.evaluation.cant_windows[0]
    old_window = first.evaluation.cant_windows[0]
    assert new_window[2] < old_window[2]
    assert lengthened.span.before[0] == pytest.approx(new_window[2], abs=1e-6)
    assert lengthened.span.before[1] >= new_window[5] - 1e-6


def test_a_base_evaluation_is_used_and_the_result_carries_its_evaluation():
    design = _long_design()
    base = evaluate_full(design)
    original = alignment_module.evaluate_full
    alignment_module.evaluate_full = None
    try:
        result = move_pi(design, 6, design.pis[6].e + 30.0, design.pis[6].n - 15.0, base=base)
    finally:
        alignment_module.evaluate_full = original
    assert result.evaluation.alignment.length == pytest.approx(evaluate(result.design).length, abs=1e-9)


def _short_design():
    pis = (
        PI(0.0, 0.0, None),
        PI(1500.0, 0.0, 400.0, _clo(60.0), _clo(60.0)),
        PI(2800.0, 800.0, 400.0, _clo(60.0), _clo(60.0)),
        PI(4300.0, 800.0, None),
    )
    return AlignmentDesign(
        id="short",
        name="short",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=pis,
        vpis=(VPI(0.0, 0.0), VPI(4300.0, 0.0)),
        pivot=RotationPivot.LOW_RAIL,
    )


def test_inserting_at_the_index_of_a_cant_pi_moves_its_cant_with_it():
    design = set_cant(_short_design(), 2, 60.0).design
    mid = (np.array([design.pis[1].e, design.pis[1].n]) + np.array([design.pis[2].e, design.pis[2].n])) / 2.0
    inserted = insert_pi(design, 2, PI(float(mid[0]), float(mid[1]), None)).design
    assert [c.pi_index for c in inserted.cant] == [3]
    assert evaluate(inserted).station_end == pytest.approx(evaluate(design).station_end, abs=1e-6)


def test_the_mapping_switches_at_the_end_of_the_last_changed_curve():
    design = _long_design()
    base = evaluate_full(design)
    pi = design.pis[6]
    e, n = pi.e + 30.0, pi.n - 15.0
    delta = move_pi(design, 6, e, n).span.delta

    def mapped(station):
        probe = replace(design, vpis=(VPI(0.0, 0.0), VPI(station, 1.0), VPI(14000.0, 0.0)))
        return move_pi(probe, 6, e, n).design.vpis[1].station

    def shifted(station):
        return abs(mapped(station) - (station + delta)) < 1e-9

    lo, hi = 5000.0, 13000.0
    assert not shifted(lo)
    assert shifted(hi)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if shifted(mid):
            hi = mid
        else:
            lo = mid
    assert hi == pytest.approx(curve_stations(base, 8)[1], abs=1e-5)


def test_inserting_and_deleting_a_pi_renumbers_the_cant_settings():
    design = set_cant(_short_design(), 2, 60.0).design
    mid = (np.array([design.pis[0].e, design.pis[0].n]) + np.array([design.pis[1].e, design.pis[1].n])) / 2.0
    inserted = insert_pi(design, 1, PI(float(mid[0]), float(mid[1]), None)).design
    assert [c.pi_index for c in inserted.cant] == [3]
    assert [c.cant_mm for c in inserted.cant] == [60.0]
    restored = delete_pi(inserted, 1).design
    assert [c.pi_index for c in restored.cant] == [2]
    dropped = delete_pi(design, 2).design
    assert dropped.cant == ()
    assert len(dropped.pis) == len(design.pis) - 1
