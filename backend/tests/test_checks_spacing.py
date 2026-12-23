"""T-189 criterion 3: track spacing. Kralupy's 4 m derived track against a 4.2 m limit gives one issue over
the whole parallel run, and a widening row clears its widened arc. Pairs of designs that are not derived are
found within the search distance. A span-local run gives the full run's issues on its span, and a cancel
stops a run between chunks of samples.
"""

from __future__ import annotations

import math
import time
from dataclasses import replace

import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, evaluate_full
from coypu_design.alignment.derive import derive
from coypu_design.alignment.parallel import SpacingRule, WideningRow, derive_parallel_full
from coypu_design.checks import StaticView, issue_id, restrict, run
from coypu_design.checks.alignment import curves
from coypu_design.checks.issues import NotChecked
from coypu_design.rules import load_pack
from coypu_kernel.modes import Mode
from timing_budget import assert_within_budget, measuring

FULL_BUDGET_MS = 2000.0


def _pack(minimum: str = "4.2 m", search: str | None = None, extra: str = "") -> str:
    lines = [
        "schema: coypu/rules/1",
        "name: spacing",
        "modes: [heavy_rail]",
        "common:",
        f"  track_spacing.min: {minimum}",
    ]
    if search is not None:
        lines.append(f"  track_spacing.max_search_m: {search}")
    return "\n".join(lines) + "\n" + extra


@pytest.fixture(scope="module")
def kralupy_reference(kralupy):
    design = replace(derive(kralupy.alignment).design, id="a")
    return evaluate_full(design)


def _derived(reference, rule: SpacingRule):
    derived = derive_parallel_full(reference.design, rule, 1)
    return replace(derived, design=replace(derived.design, id="b"))


def _view(reference, derived) -> StaticView:
    return StaticView({"a": reference, "b": derived}, references={"b": "a"})


def _spacing(result):
    return [issue for issue in result.issues if issue.check == "track_spacing.min"]


# --- criterion 3: Kralupy and its derived track --------------------------------------------------------


def test_the_4_m_derived_track_against_4_2_m_gives_one_issue_over_the_whole_run(kralupy_reference):
    derived = _derived(kralupy_reference, SpacingRule(4.0))
    times_ms: list[float] = []
    with measuring():
        for _ in range(10):
            start = time.perf_counter()
            result = run(_view(kralupy_reference, derived), load_pack(_pack()))
            times_ms.append((time.perf_counter() - start) * 1000.0)
    (issue,) = _spacing(result)
    h = derived.alignment.horizontal
    assert issue.s_from == pytest.approx(float(h.stations[0]), abs=1e-6)
    assert issue.s_to == pytest.approx(float(h.station_end), abs=1e-6)
    assert 4.0 - 1e-3 <= issue.value <= 4.0 + 1e-9
    assert (issue.limit, issue.unit, issue.family) == (4.2, "m", "clearance")
    assert issue.objects == ("a", "b")
    assert (issue.args["design"], issue.args["other"]) == ("b", "a")
    assert issue.id == issue_id("track_spacing.min", ["a", "b"], issue.s_from)
    # the pack names no other limit, so the alignment checks are reported, never passed; spacing was run
    assert NotChecked("track_spacing.min", "track_spacing.min") not in result.not_checked
    assert NotChecked("radius.min", "radius.min") in result.not_checked
    assert_within_budget(times_ms, FULL_BUDGET_MS, "a full run on Kralupy and its derived track")


def test_a_limit_the_derived_track_meets_gives_no_issue(kralupy_reference):
    derived = _derived(kralupy_reference, SpacingRule(4.0))
    assert _spacing(run(_view(kralupy_reference, derived), load_pack(_pack("4 m")))) == []


def test_a_widening_row_clears_the_widened_arc(kralupy_reference):
    """The rows widen PI 4 alone (R 363.5 m) by 0.25 m: 4.25 m there, above the 4.2 m limit."""
    rule = SpacingRule(4.0, widening=(WideningRow(320.0, 0.0), WideningRow(370.0, 0.25)))
    derived = _derived(kralupy_reference, rule)
    (arc,) = [curve for curve in curves(derived) if curve.pi == 4]
    issues = _spacing(run(_view(kralupy_reference, derived), load_pack(_pack())))
    assert len(issues) == 2
    assert all(issue.s_to < arc.sc or issue.s_from > arc.cs for issue in issues)
    before, after = issues
    assert before.s_to < arc.sc and after.s_from > arc.cs
    h = derived.alignment.horizontal
    assert before.s_from == pytest.approx(float(h.stations[0]), abs=1e-6)
    assert after.s_to == pytest.approx(float(h.station_end), abs=1e-6)


# --- pairs that are not derived ------------------------------------------------------------------------


def _straight(design_id: str, start: tuple[float, float], end: tuple[float, float], mode=Mode.HEAVY_RAIL):
    length = math.dist(start, end)
    design = AlignmentDesign(
        design_id,
        design_id,
        mode,
        0.0,
        (PI(*start, None), PI(*end, None)),
        (VPI(0.0, 100.0), VPI(length, 100.0)),
    )
    return evaluate_full(design)


def test_two_designs_of_a_mode_within_the_search_distance_are_a_pair():
    a = _straight("a", (0.0, 0.0), (1000.0, 0.0))
    b = _straight("b", (200.0, 3.0), (700.0, 3.0))
    (issue,) = _spacing(run(StaticView({"a": a, "b": b}), load_pack(_pack("4 m"))))
    assert issue.value == pytest.approx(3.0, abs=1e-9)
    assert (issue.s_from, issue.s_to) == pytest.approx((200.0, 700.0), abs=1e-9)
    assert issue.objects == ("a", "b") and issue.args["design"] == "a"


def test_the_search_distance_bounds_a_pair_and_a_mode_separates_one():
    a = _straight("a", (0.0, 0.0), (1000.0, 0.0))
    far = _straight("b", (200.0, 12.0), (700.0, 12.0))
    view = StaticView({"a": a, "b": far})
    assert _spacing(run(view, load_pack(_pack("15 m")))) == []
    (issue,) = _spacing(run(view, load_pack(_pack("15 m", search="20 m"))))
    assert issue.value == pytest.approx(12.0, abs=1e-9)
    tram = _straight("b", (200.0, 3.0), (700.0, 3.0), Mode.LIGHT_RAIL_TRAM)
    assert _spacing(run(StaticView({"a": a, "b": tram}), load_pack(_pack("4 m")))) == []


def test_a_pack_without_a_spacing_limit_reports_the_pair_not_checked():
    a = _straight("a", (0.0, 0.0), (1000.0, 0.0))
    b = _straight("b", (200.0, 3.0), (700.0, 3.0))
    text = "schema: coypu/rules/1\nname: none\nmodes: [heavy_rail]\ncommon:\n  cant.max: 150 mm\n"
    result = run(StaticView({"a": a, "b": b}), load_pack(text))
    assert result.issues == ()
    assert NotChecked("track_spacing.min", "track_spacing.min") in result.not_checked
    assert NotChecked("cant.max", "cant.max") not in result.not_checked


# --- span-local runs and cancelling --------------------------------------------------------------------


@pytest.mark.parametrize(
    "span",
    [
        (("a", 5000.0, 7000.0),),
        (("b", 9000.0, 9500.0),),
        (("a", 100.0, 200.0), ("b", 17000.0, 17500.0)),
    ],
)
def test_a_span_local_run_gives_the_full_runs_issues_on_its_span(kralupy_reference, span):
    derived = _derived(kralupy_reference, SpacingRule(4.0))
    view = _view(kralupy_reference, derived)
    pack = load_pack(_pack())
    full = run(view, pack)
    live = run(view, pack, span)
    assert live.issues == restrict(full, view, span)
    assert [issue.check for issue in live.issues if issue.check == "track_spacing.min"] == [
        "track_spacing.min"
    ]
    assert live.span == span


def test_a_cancel_stops_the_run_between_chunks_of_samples(kralupy_reference):
    derived = _derived(kralupy_reference, SpacingRule(4.0))
    calls = 0

    class Stop(Exception):
        pass

    def checkpoint() -> None:
        nonlocal calls
        calls += 1
        if calls == 5:
            raise Stop

    with pytest.raises(Stop):
        run(_view(kralupy_reference, derived), load_pack(_pack()), checkpoint=checkpoint)
    seen: list[tuple[int, int]] = []
    run(
        _view(kralupy_reference, derived),
        load_pack(_pack()),
        progress=lambda done, total: seen.append((done, total)),
    )
    assert seen == [(1, 2), (2, 2)]
