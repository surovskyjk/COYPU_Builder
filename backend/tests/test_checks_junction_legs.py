"""T-252 criterion 2: the tracks a junction joins (ADR 0021 §2, amended 2026-12-20), on synthetic layouts.

- A crossover's generated leg is not compared with the two tracks it joins, and its short straight between
  its two curves, the family's geometry, is not checked for length: it is listed in `not_checked` with the
  reason `junction_geometry`, and the same design as a plain design still gives its issues.
- A siding that continues from a turnout's leg is compared with the turnout's track only from where its
  spacing reaches `track_spacing.min` or stops growing: one that diverges to 6 m gives no issue, and one that
  turns parallel at 3 m gives one, from where it turns parallel.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.checks import JunctionExtent, StaticView, run
from coypu_design.checks.alignment import curves
from coypu_design.checks.issues import JUNCTION_GEOMETRY, NotChecked
from coypu_design.rules import load_pack
from coypu_kernel.modes import Mode

PACK = """\
schema: coypu/rules/1
name: junction legs
modes: [heavy_rail]
common:
  element_length.min_curve: 20 m
  element_length.min_straight: 20 m
  track_spacing.min: 4 m
  track_spacing.max_search_m: 10 m
bands:
  - v_max_kmh: 160
    limits:
      radius.min: 250 m
      cant_deficiency.max: 300 mm
"""
SPACING = "track_spacing.min"
STRAIGHT = "element_length.min_straight"
CURVE = "element_length.min_curve"
GAP = 4.5  # the crossover's two tracks
LEG_RADIUS = 1950.0  # the crossover leg's curves: tangents of 43.9 m leave a straight of 12.4 m between them
LEG_STRAIGHT = 12.4
SIDING_RADIUS = 500.0
LEAVES_AT = (434.0, 1.5)  # where the turnout's leg ends and the siding starts, 1.5 m from the track
STEP_M = 5.0  # the spacing check's sample step


def _design(design_id: str, points: list[tuple[float, float, float | None]]) -> AlignmentDesign:
    pis = tuple(PI(e, n, radius) for e, n, radius in points)
    stub = (VPI(0.0, 100.0), VPI(1.0, 100.0))
    flat = AlignmentDesign(design_id, design_id, Mode.HEAVY_RAIL, 0.0, pis, stub)
    end = evaluate_full(flat).alignment.station_end
    return replace(flat, vpis=(VPI(0.0, 100.0), VPI(end, 100.0)))


def _evaluated(*designs: AlignmentDesign) -> dict:
    return {design.id: evaluate_full(design) for design in designs}


def _of(result, check: str) -> list:
    return [issue for issue in result.issues if issue.check == check]


# --- a crossover -------------------------------------------------------------------------------------------


def _crossover() -> dict:
    """Tracks `a` (y = 0) and `b` (y = 4.5) and the crossover's leg from `a` at 300 m to `b` at 500 m."""
    return _evaluated(
        _design("a", [(0.0, 0.0, None), (1000.0, 0.0, None)]),
        _design("b", [(0.0, GAP, None), (1000.0, GAP, None)]),
        _design(
            "leg",
            [(300.0, 0.0, None), (350.0, 0.0, LEG_RADIUS), (450.0, GAP, LEG_RADIUS), (500.0, GAP, None)],
        ),
    )


def _crossover_view(evaluations: dict, *, as_leg: bool = True) -> StaticView:
    extents = (JunctionExtent("x", "a", 300.0, 500.0), JunctionExtent("x", "b", 300.0, 500.0))
    return StaticView(
        evaluations, junction_extents=extents if as_leg else (), legs={"leg": "x"} if as_leg else {}
    )


def test_the_crossover_legs_short_straight_is_short():
    """The synthetic leg is what the tests need: a straight of about 12 m between its two curves."""
    leg = curves(_crossover()["leg"])
    assert leg[1].ts - leg[0].st == pytest.approx(LEG_STRAIGHT, abs=0.05)


def test_a_crossovers_leg_gives_no_spacing_issue_against_the_two_tracks():
    result = run(_crossover_view(_crossover()), load_pack(PACK))
    assert _of(result, SPACING) == []


def test_a_crossovers_short_straight_is_not_checked_as_junction_geometry():
    result = run(_crossover_view(_crossover()), load_pack(PACK))
    assert _of(result, STRAIGHT) == [] and _of(result, CURVE) == []
    legs = {item for item in result.not_checked if item.reason == JUNCTION_GEOMETRY}
    assert legs == {NotChecked(check, check, JUNCTION_GEOMETRY, ("leg",)) for check in (STRAIGHT, CURVE)}


def test_the_legs_of_every_junction_are_one_entry_of_each_check():
    """Two crossovers' legs: each check is listed once, with both legs, so the footer has one line a check."""
    evaluations = _crossover()
    second = evaluate_full(replace(evaluations["leg"].design, id="leg2"))
    extents = (JunctionExtent("x", "a", 300.0, 500.0), JunctionExtent("x", "b", 300.0, 500.0))
    view = StaticView(
        {**evaluations, "leg2": second}, junction_extents=extents, legs={"leg": "x", "leg2": "x"}
    )
    result = run(view, load_pack(PACK))
    legs = [item for item in result.not_checked if item.reason == JUNCTION_GEOMETRY]
    assert legs == [
        NotChecked(check, check, JUNCTION_GEOMETRY, ("leg", "leg2")) for check in (CURVE, STRAIGHT)
    ]


def test_every_other_check_of_a_leg_still_runs():
    sharp = PACK.replace("radius.min: 250 m", f"radius.min: {LEG_RADIUS + 50.0:g} m")
    result = run(_crossover_view(_crossover()), load_pack(sharp))
    assert {issue.args["pi"] for issue in _of(result, "radius.min")} == {1, 2}
    assert {issue.objects for issue in _of(result, "radius.min")} == {("leg",)}


def test_the_same_design_as_a_plain_design_gives_its_short_straight_and_its_spacing():
    result = run(_crossover_view(_crossover(), as_leg=False), load_pack(PACK))
    (straight,) = _of(result, STRAIGHT)
    assert straight.objects == ("leg",) and straight.severity == "error"
    assert straight.value == pytest.approx(LEG_STRAIGHT, abs=0.05)
    pairs = {frozenset(issue.objects) for issue in _of(result, SPACING)}
    assert pairs == {frozenset({"a", "leg"}), frozenset({"b", "leg"})}
    assert not [item for item in result.not_checked if item.reason == JUNCTION_GEOMETRY]


# --- a siding that continues from a turnout's leg ----------------------------------------------------------


def _siding_view(parallel_at: float) -> StaticView:
    """Track `t` along y = 0; the turnout `j` on it from 400 to 434 m, its leg from (400, 0) to (434, 1.5);
    the siding `s` from the leg's end, bending at (`460` or `480`, `parallel_at`) to run on parallel."""
    bend = 460.0 if parallel_at < 4.0 else 480.0
    evaluations = _evaluated(
        _design("t", [(0.0, 0.0, None), (1000.0, 0.0, None)]),
        _design("leg", [(400.0, 0.0, None), (*LEAVES_AT, None)]),
        _design("s", [(*LEAVES_AT, None), (bend, parallel_at, SIDING_RADIUS), (800.0, parallel_at, None)]),
    )
    return StaticView(
        evaluations,
        junction_extents=(JunctionExtent("j", "t", 400.0, 434.0),),
        legs={"leg": "j"},
        continuations={"s": "leg"},
    )


def test_a_siding_that_leaves_its_track_and_reaches_6_m_gives_no_spacing_issue():
    result = run(_siding_view(6.0), load_pack(PACK))
    assert _of(result, SPACING) == []


def test_a_siding_that_runs_on_parallel_3_m_from_its_track_gives_one_from_where_it_stops_growing():
    view = _siding_view(3.0)
    result = run(view, load_pack(PACK))
    (issue,) = _of(result, SPACING)
    assert (issue.args["design"], issue.args["other"]) == ("s", "t")
    assert issue.value == pytest.approx(3.0, abs=1e-6)
    (bend,) = curves(view.evaluations["s"])
    # the siding turns parallel at the end of its curve: the issue starts at the sample there, not at the
    # siding's start, where it is 1.5 m from the track
    assert bend.st - STEP_M <= issue.s_from <= bend.st + STEP_M
    assert issue.s_from > 0.5 * bend.st
    assert issue.s_to == pytest.approx(view.evaluations["s"].alignment.station_end, abs=1e-6)


def test_the_leaving_sidings_issue_is_the_same_on_a_span():
    view = _siding_view(3.0)
    (full,) = _of(run(view, load_pack(PACK)), SPACING)
    (live,) = _of(run(view, load_pack(PACK), span=(("s", full.s_from + 50.0, full.s_from + 60.0),)), SPACING)
    assert (live.id, live.s_from, live.s_to, live.value) == (full.id, full.s_from, full.s_to, full.value)


def test_the_siding_is_not_compared_with_the_leg_it_continues_from():
    """The leg ends where the siding starts: the junction joins them, so the pair gives nothing."""
    result = run(_siding_view(6.0), load_pack(PACK))
    assert not [issue for issue in _of(result, SPACING) if {"leg", "s"} <= set(issue.objects)]
    plain = replace(_siding_view(6.0), legs={}, continuations={}, junction_extents=())
    found = _of(run(plain, load_pack(PACK)), SPACING)
    assert [issue for issue in found if {"leg", "s"} <= set(issue.objects)]
