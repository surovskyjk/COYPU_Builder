"""T-203 Part B, the junction checks (family `alignment`, span-local).

Junction spacing: the end of one junction to the start of the next, on one track, must be at least
`junction_spacing.min`. A junction placed in a horizontal transition, a cant ramp or a vertical curve is an
issue. A span-local run gives the issues of the full run that meet its span.

T-270: a street crossing (a junction one of whose tracks is a street) takes no part in the spacing; its extent
on a rail track overlapping another junction's there is `junction.street_crossing_overlap`."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.checks import JunctionExtent, StaticView, checks, restrict, run
from coypu_design.checks.issues import NotChecked
from coypu_design.checks.junctions import transitions
from coypu_design.rules import load_pack
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.modes import Mode
from fixtures.synthetic.check_objects import curve, straight

SPACING = "junction.spacing"
TRANSITION = "junction.in_transition"
STREET_OVERLAP = "junction.street_crossing_overlap"
PACK = """\
schema: coypu/rules/1
name: junction test
modes: [heavy_rail]
common:
  junction_spacing.min: 50 m
bands:
  - v_max_kmh: 160
    limits:
      radius.min: 300 m
"""


def pack_with(text: str = PACK):
    return load_pack(text)


def view_of(evaluations, extents=()):
    return StaticView(evaluations, junction_extents=tuple(extents))


def of(result, check: str) -> list:
    return [issue for issue in result.issues if issue.check == check]


def vertical(station: float, radius: float = 5000.0):
    """A straight 1000 m long with a vertical curve at `station`, its height rising 10 m there."""
    design = AlignmentDesign(
        id="d",
        name="d",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, 0.0, None), PI(1000.0, 0.0, None)),
        vpis=(VPI(0.0, 200.0), VPI(station, 210.0, radius), VPI(1000.0, 200.0)),
    )
    return evaluate_full(design)


# --- spacing ------------------------------------------------------------------------------------------------


def test_junctions_closer_than_the_limit_give_one_issue_over_the_gap():
    ev = straight("d", 2000.0)
    extents = [JunctionExtent("j1", "d", 100.0, 150.0), JunctionExtent("j2", "d", 190.0, 260.0)]
    (issue,) = of(run(view_of({"d": ev}, extents), pack_with()), SPACING)
    assert issue.objects == ("d", "j1", "j2")
    assert issue.value == pytest.approx(40.0, abs=1e-9)
    assert (issue.s_from, issue.s_to) == pytest.approx((150.0, 190.0), abs=1e-9)
    assert (issue.limit, issue.unit, issue.family) == (50.0, "m", "alignment")
    assert issue.args == {"design": "d", "first": "j1", "second": "j2"}


@pytest.mark.parametrize("gap", [50.0, 60.0])
def test_junctions_at_or_beyond_the_limit_give_none(gap):
    ev = straight("d", 2000.0)
    extents = [JunctionExtent("j1", "d", 100.0, 150.0), JunctionExtent("j2", "d", 150.0 + gap, 300.0)]
    assert of(run(view_of({"d": ev}, extents), pack_with()), SPACING) == []


def test_the_spacing_runs_from_the_end_of_one_junction_to_the_start_of_the_next():
    """A mutant that measured start to start would see 80 m here and give none."""
    ev = straight("d", 2000.0)
    extents = [JunctionExtent("j1", "d", 100.0, 150.0), JunctionExtent("j2", "d", 180.0, 230.0)]
    (issue,) = of(run(view_of({"d": ev}, extents), pack_with()), SPACING)
    assert issue.value == pytest.approx(30.0, abs=1e-9)


def test_overlapping_junctions_give_a_negative_spacing():
    ev = straight("d", 2000.0)
    extents = [JunctionExtent("j1", "d", 100.0, 150.0), JunctionExtent("j2", "d", 140.0, 200.0)]
    (issue,) = of(run(view_of({"d": ev}, extents), pack_with()), SPACING)
    assert issue.value == pytest.approx(-10.0, abs=1e-9)
    assert (issue.s_from, issue.s_to) == pytest.approx((140.0, 150.0), abs=1e-9)


def test_a_junction_on_the_other_track_does_not_count_on_this_one():
    ev = straight("d", 2000.0)
    other = straight("e", 2000.0)
    extents = [JunctionExtent("j1", "d", 100.0, 150.0), JunctionExtent("j2", "e", 160.0, 200.0)]
    result = run(view_of({"d": ev, "e": other}, extents), pack_with())
    assert of(result, SPACING) == []


def test_a_crossover_on_two_tracks_is_one_extent_on_each():
    ev = straight("d", 2000.0)
    other = straight("e", 2000.0)
    extents = [
        JunctionExtent("x", "d", 100.0, 150.0),
        JunctionExtent("x", "e", 100.0, 150.0),
        JunctionExtent("y", "d", 160.0, 200.0),
        JunctionExtent("y", "e", 190.0, 200.0),
    ]
    issues = of(run(view_of({"d": ev, "e": other}, extents), pack_with()), SPACING)
    assert sorted(issue.args["design"] for issue in issues) == ["d", "e"]


def test_a_pack_without_the_spacing_limit_reports_the_check_not_checked():
    ev = straight("d", 2000.0)
    extents = [JunctionExtent("j1", "d", 100.0, 150.0), JunctionExtent("j2", "d", 151.0, 200.0)]
    result = run(
        view_of({"d": ev}, extents),
        pack_with(PACK.replace("  junction_spacing.min: 50 m\n", "  x_min_speed_kmh: 40 km/h\n")),
    )
    assert NotChecked("junction.spacing", "junction_spacing.min") in result.not_checked
    assert of(result, SPACING) == []


# --- street crossings (T-270) -------------------------------------------------------------------------------


def street(design_id: str = "s"):
    """A trolleybus street 200 m long, which a tram's rail tracks cross."""
    ev = straight(design_id, 200.0)
    return evaluate_full(replace(ev.design, mode=Mode.TROLLEYBUS))


def crossing(junction_id: str, track: str, at: float, street_at: float = 100.0) -> list[JunctionExtent]:
    """A street crossing's extents: 7.0 m on its rail track from `at`, and ±5 m on the street."""
    return [
        JunctionExtent(junction_id, track, at, at + 7.0, "diamond"),
        JunctionExtent(junction_id, "s", street_at - 5.0, street_at + 5.0, "diamond"),
    ]


def test_a_street_crossing_20_m_from_a_turnout_gives_no_spacing_issue():
    extents = [JunctionExtent("t", "d", 100.0, 150.0, "turnout"), *crossing("c", "d", 170.0)]
    result = run(view_of({"d": straight("d"), "s": street()}, extents), pack_with())
    assert of(result, SPACING) == []
    assert of(result, STREET_OVERLAP) == []


def test_a_street_crossing_over_a_turnouts_extent_gives_the_overlap_issue():
    extents = [JunctionExtent("t", "d", 100.0, 150.0, "turnout"), *crossing("c", "d", 146.0)]
    result = run(view_of({"d": straight("d"), "s": street()}, extents), pack_with())
    (issue,) = of(result, STREET_OVERLAP)
    assert issue.objects == ("c", "d", "t")
    assert issue.value == pytest.approx(4.0, abs=1e-9)
    assert (issue.s_from, issue.s_to) == pytest.approx((146.0, 150.0), abs=1e-9)
    assert (issue.limit, issue.unit, issue.family, issue.severity) == (0.0, "m", "alignment", "error")
    assert issue.args == {"design": "d", "crossing": "c", "junction": "t"}
    assert of(result, SPACING) == []


def test_two_crossings_of_one_street_by_a_double_line_give_nothing():
    """On the street their extents overlap; the street is not checked, and on each track each is alone."""
    extents = [*crossing("c1", "d", 300.0, 98.0), *crossing("c2", "e", 300.0, 101.0)]
    evaluations = {"d": straight("d"), "e": straight("e", n=3.0), "s": street()}
    result = run(view_of(evaluations, extents), pack_with())
    assert of(result, SPACING) == []
    assert of(result, STREET_OVERLAP) == []


def test_two_turnouts_20_m_apart_still_give_the_spacing_issue_beside_a_crossing():
    extents = [
        JunctionExtent("t1", "d", 100.0, 150.0, "turnout"),
        JunctionExtent("t2", "d", 170.0, 220.0, "turnout"),
        *crossing("c", "d", 230.0),
    ]
    result = run(view_of({"d": straight("d"), "s": street()}, extents), pack_with())
    (issue,) = of(result, SPACING)
    assert issue.args == {"design": "d", "first": "t1", "second": "t2"}
    assert issue.value == pytest.approx(20.0, abs=1e-9)
    assert of(result, STREET_OVERLAP) == []


# --- in transition ------------------------------------------------------------------------------------------


def test_a_junction_over_a_spiral_gives_one_horizontal_transition_issue():
    ev = curve(0.0)
    (lo, hi) = next((a, b) for kind, a, b in transitions(ev.alignment) if kind == "horizontal")
    extents = [JunctionExtent("j", "d", lo + 10.0, lo + 30.0)]
    (issue,) = of(run(view_of({"d": ev}, extents), pack_with()), TRANSITION)
    assert issue.args == {"design": "d", "junction": "j", "kind": "horizontal"}
    assert issue.objects == ("d", "j")
    assert issue.value == pytest.approx(20.0, abs=1e-9)
    assert (issue.limit, issue.unit) == (0.0, "m")


def test_a_junction_on_a_straight_is_in_no_transition():
    ev = straight("d", 2000.0)
    extents = [JunctionExtent("j", "d", 100.0, 200.0)]
    assert of(run(view_of({"d": ev}, extents), pack_with()), TRANSITION) == []


def test_a_junction_over_a_vertical_curve_gives_an_issue():
    ev = vertical(500.0)
    extents = [JunctionExtent("j", "d", 450.0, 470.0)]
    (issue,) = of(run(view_of({"d": ev}, extents), pack_with()), TRANSITION)
    assert issue.args["kind"] == "vertical_curve"
    assert issue.value == pytest.approx(20.0, abs=1e-9)


def test_a_junction_clear_of_the_vertical_curve_gives_none():
    ev = vertical(500.0)
    extents = [JunctionExtent("j", "d", 100.0, 200.0)]
    assert of(run(view_of({"d": ev}, extents), pack_with()), TRANSITION) == []


def test_a_junction_over_a_cant_ramp_gives_an_issue():
    base = straight("d", 2000.0)
    cant = CantProfile(np.array([0.0, 1000.0]), np.array([0.0, 100.0]))
    ev = replace(base, alignment=replace(base.alignment, cant=cant))
    assert ("cant_ramp", 0.0, 1000.0) in list(transitions(ev.alignment))
    extents = [JunctionExtent("j", "d", 400.0, 500.0)]
    (issue,) = of(run(view_of({"d": ev}, extents), pack_with()), TRANSITION)
    assert issue.args["kind"] == "cant_ramp"


# --- span-local and full ------------------------------------------------------------------------------------


def test_a_span_local_run_gives_the_issues_of_the_full_run_that_meet_the_span():
    ev = curve(0.0)
    (lo, hi) = next((a, b) for kind, a, b in transitions(ev.alignment) if kind == "horizontal")
    extents = [
        JunctionExtent("a", "d", lo + 10.0, lo + 30.0),
        JunctionExtent("b", "d", lo + 35.0, lo + 60.0),
        JunctionExtent("c", "d", 1800.0, 1850.0),
        JunctionExtent("e", "d", 1900.0, 1950.0),
    ]
    view = view_of({"d": ev}, extents)
    pack = pack_with()
    full = run(view, pack)
    span = (("d", lo, lo + 40.0),)
    live = run(view, pack, span)
    expected = sorted(
        issue.id for issue in restrict(full, view, span) if issue.check in (SPACING, TRANSITION)
    )
    got = sorted(issue.id for issue in live.issues)
    assert got == expected and got
    assert all(issue.check in (SPACING, TRANSITION) for issue in live.issues)


def test_the_junction_checks_are_span_local_and_in_the_alignment_family():
    by_id = {check.id: check for check in checks()}
    for name in (SPACING, TRANSITION, STREET_OVERLAP):
        assert by_id[name].family == "alignment"
        assert by_id[name].span_local is True


def test_the_street_crossing_overlap_has_its_english_sentence():
    from coypu_server.check_view import message_of  # noqa: PLC0415  (the server's sentences, T-270)

    extents = [JunctionExtent("t", "d", 100.0, 150.0, "turnout"), *crossing("c", "d", 146.0)]
    (issue,) = of(run(view_of({"d": straight("d"), "s": street()}, extents), pack_with()), STREET_OVERLAP)
    assert issue.key == "check.junction.street_crossing_overlap"
    assert message_of(issue) == "street crossing 'c' overlaps junction 't' by 4.00 m on this track"
