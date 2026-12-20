"""T-203 criteria 1, 2, 3 and 8: the gauge check. A mast whose face enters the outline gives one issue linked
to the mast and the design, and one 0.05 m beyond the clearance gives none. The cant turns the outline (an
inside mast that is clear without it infringes with it, an outside one the reverse), the widening widens it on
a curve, a platform edge too close infringes over its whole length, and a pack without `clearance.min` reports
the check as not checked.
"""

from __future__ import annotations

import pytest

from coypu_design.checks import issue_id, run
from coypu_design.checks.clearance import CHECK, KEY
from coypu_design.checks.issues import NotChecked
from coypu_design.rules import load_pack
from fixtures.synthetic.check_objects import (
    ARC_STATION,
    curve,
    example_pack,
    of,
    platform,
    straight,
    upright,
    view,
)

OUTLINE_HALF = 1.7  # the example outline's half width between 1.1 m and 3.6 m above the top of rail
CLEARANCE = 0.1
WIDENING_R300 = 0.1  # min(0.3 m, 30 m * 1 m / R) at R 300 m


def _gauge(evaluations, objects, pack=None):
    return of(run(view(evaluations, objects), example_pack() if pack is None else pack), CHECK)


# --- criterion 1: a mast and the gauge -------------------------------------------------------------------


def test_a_mast_inside_the_outline_gives_one_issue_linked_to_the_mast_and_the_design():
    ev = straight()
    mast = upright("m1", ev.alignment, 500.0, OUTLINE_HALF - 0.2)
    (issue,) = _gauge({"d": ev}, [mast])
    assert issue.objects == ("m1", "d")
    assert (issue.args["design"], issue.args["object"]) == ("d", "m1")
    assert issue.value == pytest.approx(-0.2, abs=1e-6)  # inside by 0.2 m: negative
    assert (issue.limit, issue.unit, issue.severity, issue.key) == (CLEARANCE, "m", "error", KEY)
    assert issue.family == "clearance"
    assert 500.0 - 0.15 - 1e-6 <= issue.s_from <= issue.s_to <= 500.0 + 0.15 + 1e-6
    assert issue.id == issue_id(CHECK, ["m1", "d"], issue.s_from)


@pytest.mark.parametrize("side", [1.0, -1.0])
def test_a_mast_0_05_m_beyond_the_clearance_gives_none_and_0_05_m_within_it_gives_one(side):
    ev = straight()
    clear = upright("m", ev.alignment, 500.0, side * (OUTLINE_HALF + CLEARANCE + 0.05))
    near = upright("m", ev.alignment, 500.0, side * (OUTLINE_HALF + CLEARANCE - 0.05))
    assert _gauge({"d": ev}, [clear]) == []
    (issue,) = _gauge({"d": ev}, [near])
    assert issue.value == pytest.approx(CLEARANCE - 0.05, abs=1e-6)


def test_a_mast_far_from_the_track_and_one_beyond_its_end_are_not_checked_against_it():
    ev = straight(length=1000.0)
    far = upright("far", ev.alignment, 500.0, 12.0)
    beyond = upright("beyond", ev.alignment, 1000.0, 0.5, along=30.0)
    assert _gauge({"d": ev}, [far, beyond]) == []


# --- criterion 2: the cant matters --------------------------------------------------------------------------


def _one_mast(cant_mm: float, face: float):
    ev = curve(cant_mm)
    return _gauge({"d": ev}, [upright("m", ev.alignment, ARC_STATION, face)])


def test_an_inside_mast_clear_without_cant_infringes_with_it():
    face = 2.1  # the curve turns left: the inside is on the left, where the canted outline leans
    assert _one_mast(0.0, face) == []
    (issue,) = _one_mast(150.0, face)
    assert issue.value < CLEARANCE


def test_an_outside_mast_that_infringes_without_cant_is_clear_with_it():
    face = -(OUTLINE_HALF + WIDENING_R300 + 0.05)
    (issue,) = _one_mast(0.0, face)
    assert issue.value == pytest.approx(0.05, abs=1e-3)
    assert _one_mast(150.0, face) == []


# --- the widening -------------------------------------------------------------------------------------------


def test_the_outline_is_widened_on_a_curve_and_not_on_a_straight():
    ev = curve()
    face = OUTLINE_HALF + CLEARANCE + 0.05
    on_arc = upright("arc", ev.alignment, ARC_STATION, face)
    on_straight = upright("straight", ev.alignment, 300.0, face)
    (issue,) = _gauge({"d": ev}, [on_arc, on_straight])
    assert issue.objects == ("arc", "d")
    assert issue.value == pytest.approx(0.05, abs=1e-3)  # 0.15 m from the outline, 0.1 m of it widening
    assert issue.args["widened"] == 1


def test_a_pack_without_a_widening_uses_the_outline_as_it_is_and_says_so():
    text = _example_text().replace("  gauge.widening: min(0.3 m, 30 m * 1 m / R)\n", "")
    ev = curve()
    face = OUTLINE_HALF + CLEARANCE - 0.05
    (issue,) = _gauge({"d": ev}, [upright("m", ev.alignment, ARC_STATION, face)], load_pack(text))
    assert issue.value == pytest.approx(CLEARANCE - 0.05, abs=1e-3)
    assert issue.args["widened"] == 0


# --- criterion 3: a platform --------------------------------------------------------------------------------


def test_a_platform_edge_too_close_infringes_over_its_whole_length():
    ev = curve()
    edge = 1.55  # 0.05 m from the outline's 1.5 m below 0.6 m, inside the 0.1 m clearance
    (issue,) = _gauge({"d": ev}, [platform("p", "d", 200.0, 420.0, edge)])
    assert issue.objects == ("p", "d")
    assert issue.s_from == pytest.approx(200.0, abs=0.5)
    assert issue.s_to == pytest.approx(420.0, abs=0.5)
    assert issue.value == pytest.approx(0.05, abs=1e-6)


def test_a_platform_at_the_example_edge_offset_is_clear():
    ev = curve()
    assert _gauge({"d": ev}, [platform("p", "d", 200.0, 420.0, 1.7)]) == []


def test_a_platform_on_another_track_is_measured_through_that_tracks_frames():
    near = straight("a")
    other = straight("b", n=4.0)  # 4 m to the left of `a`
    # on `b`, 2.45 m to its right: 1.55 m from `a`'s axis, too close to `a`
    (issue,) = _gauge({"a": near, "b": other}, [platform("p", "b", 300.0, 500.0, -2.45 - 3.0)])
    assert issue.objects == ("p", "a")
    assert issue.s_from == pytest.approx(300.0, abs=0.5)
    assert issue.s_to == pytest.approx(500.0, abs=0.5)


# --- criterion 8: a pack without `clearance.min`
# --------------------------------------------------------------


def test_a_pack_without_clearance_min_reports_the_gauge_check_as_not_checked():
    text = _example_text().replace("  clearance.min: 0.1 m\n", "")
    ev = straight()
    result = run(view({"d": ev}, [upright("m", ev.alignment, 500.0, 1.0)]), load_pack(text))
    assert of(result, CHECK) == []
    assert NotChecked(CHECK, "clearance.min") in result.not_checked


def test_a_pack_without_an_outline_reports_the_gauge_check_as_not_checked():
    text = _example_text().replace("  gauge.default: example_outline\n", "")
    ev = straight()
    result = run(view({"d": ev}, [upright("m", ev.alignment, 500.0, 1.0)]), load_pack(text))
    assert of(result, CHECK) == []
    assert NotChecked(CHECK, "gauge.default") in result.not_checked


def _example_text() -> str:
    from importlib import resources

    return (
        resources.files("coypu_design.rules")
        .joinpath("catalogue/example_heavy_rail.yaml")
        .read_bytes()
        .decode("utf-8")
    )
