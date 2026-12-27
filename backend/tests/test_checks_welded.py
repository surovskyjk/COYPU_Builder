"""T-320, contract 8: the check `track.welded_radius` holds a curve in welded rail against the least radii its
own section gives. The stations are the arc's own, and in a transition those where the radius, worked out here
from the clothoid's length, passes each limit."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, TransitionSpec, evaluate_full
from coypu_design.alignment.parallel import SpacingRule, derive_parallel_full
from coypu_design.checks import StaticView, run
from coypu_design.checks.outcomes import NOTHING
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from coypu_server.check_view import message_of
from fixtures.synthetic.check_objects import of
from test_checks_building import bend, line, packs, view_of
from test_section_extend import section_named
from test_sections import builtin, whole

CHECK = "track.welded_radius"
SINGLE = "cz_hr_single_60e2_b91s1"  # 290 m without anchors, 240, 220 and 190 m with them


def judged(evaluation, section=None, regions=None, **overrides):
    alignment = evaluation.alignment
    if regions is None:
        region = SectionRegion(
            alignment.station_start, alignment.station_end, section or section_named(SINGLE), (), overrides
        )
        regions = (region,)
    corridor = sweep(CorridorDesign(alignment, regions), spacing_m=25.0)
    return run(view_of(evaluation, corridors={"d": corridor}), packs())


@pytest.mark.parametrize(
    ("radius", "severity", "key", "limit", "words"),
    [
        (189.0, "error", "", 190.0, "below the least radius of 190 m"),
        (190.0, "info", ".anchor_1", 220.0, "on every sleeper there"),
        (219.0, "info", ".anchor_1", 220.0, "on every sleeper there"),
        (220.0, "info", ".anchor_2", 240.0, "on every second sleeper there"),
        (240.0, "info", ".anchor_3", 290.0, "on every third sleeper there"),
        (289.0, "info", ".anchor_3", 290.0, "on every third sleeper there"),
    ],
)
def test_a_curve_below_a_limit_names_the_sleepers_that_need_anchors(radius, severity, key, limit, words):
    evaluation = bend(radius)
    (issue,) = of(judged(evaluation), CHECK)
    arc = [float(s) for s in evaluation.alignment.horizontal.stations[1:3]]
    assert (issue.severity, issue.key, issue.limit) == (severity, f"check.{CHECK}{key}", limit)
    assert issue.value == pytest.approx(radius, rel=1e-9) and issue.unit == "m"
    assert (issue.s_from, issue.s_to) == pytest.approx(arc, abs=1e-5)
    assert words in message_of(issue)


def test_a_wide_curve_and_a_straight_are_held_against_the_limit_and_pass():
    for evaluation in (bend(290.0), line()):
        result = judged(evaluation)
        assert of(result, CHECK) == [] and not [m for m in result.not_checked if m.check == CHECK]
        (row,) = [row for row in result.rules if row.check == CHECK and row.mode == "heavy_rail"]
        assert row.result == "passed" and row.reason != NOTHING


def test_in_a_transition_the_local_radius_decides():
    """A clothoid of 100 m into 200 m: the radius falls to R at 100 · 200 / R from its start."""
    clothoid = TransitionSpec("clothoid", 100.0)
    pis = (PI(0.0, 0.0, None), PI(1000.0, 0.0, 200.0, clothoid, clothoid), PI(1500.0, 700.0, None))
    design = AlignmentDesign("d", "d", Mode.HEAVY_RAIL, 0.0, pis, (VPI(0.0, 100.0), VPI(1.0, 100.0)))
    evaluation = evaluate_full(design)
    issues = of(judged(evaluation), CHECK)
    start, end = (float(evaluation.alignment.horizontal.stations[k]) for k in (1, 4))
    third, second, every = (100.0 * 200.0 / radius for radius in (290.0, 240.0, 220.0))
    wanted = [
        (3, start + third, start + second),
        (2, start + second, start + every),
        (1, start + every, end - every),
        (2, end - every, end - second),
        (3, end - second, end - third),
    ]
    assert [int(issue.key[-1]) for issue in issues] == [nth for nth, _a, _b in wanted]
    for issue, (_nth, a, b) in zip(issues, wanted, strict=True):
        assert (issue.s_from, issue.s_to) == pytest.approx((a, b), abs=1e-4)


@pytest.mark.parametrize("side", [1, -1])
def test_the_second_track_is_judged_by_its_own_radius(side):
    """The main track has 191 m and lies above the least radius; the second one, 4 m inside or outside of it,
    has 187 or 195 m. Its issue names it and its own arc."""
    evaluation = bend(191.0)
    second = derive_parallel_full(evaluation.design, SpacingRule(4.0), side, design_id="second")
    region = SectionRegion(
        evaluation.alignment.station_start,
        evaluation.alignment.station_end,
        section_named("cz_hr_double_60e2_b91s1"),
        {"other_track": "second"},
    )
    targets = {"second": second.alignment}
    corridor = sweep(CorridorDesign(evaluation.alignment, (region,), targets=targets), spacing_m=25.0)

    class View(StaticView):
        def bound_by(self, design_id):
            return "d" if design_id == "second" else None

    view = View({"d": evaluation, "second": second}, corridors={"d": corridor})
    issues = {issue.objects: issue for issue in of(run(view, packs()), CHECK)}
    assert set(issues) == {("d",), ("second",)}
    assert (issues["d",].value, issues["d",].key) == (pytest.approx(191.0), f"check.{CHECK}.anchor_1")
    found = issues["second",]
    radius = 1.0 / abs(float(second.alignment.horizontal.curvature(np.array([found.args["at"]]))[0]))
    assert found.value == pytest.approx(radius) and abs(radius - 191.0) == pytest.approx(4.0, abs=0.01)
    assert found.severity == ("error" if radius < 190.0 else "info")
    arc = [float(s) for s in second.alignment.horizontal.stations[1:3]]
    assert (found.s_from, found.s_to) == pytest.approx(arc, abs=1e-4)


@pytest.mark.parametrize(
    ("radius", "found"), [(149.0, [("error", 150.0)]), (151.0, []), (170.0, []), (250.0, [])]
)
def test_steel_y_sleepers_have_a_least_radius_of_their_own_and_take_no_anchors(radius, found):
    issues = of(judged(bend(radius), sleeper_type="steel_y"), CHECK)
    assert [(issue.severity, issue.limit) for issue in issues] == found


@pytest.mark.parametrize(
    ("radius", "words"),
    [
        (289.4, "is 289 m, below 290 m"),
        (289.7, "is 289.7 m, below 290 m"),
        (189.96, "is 189.96 m, below the"),
    ],
)
def test_a_radius_is_told_from_the_limit_it_is_below(radius, words):
    (issue,) = of(judged(bend(radius)), CHECK)
    assert words in message_of(issue)


@pytest.mark.parametrize(
    ("overrides", "words"),
    [
        ({"sleeper_spacing": "667 mm"}, "concrete sleepers 667 mm apart with the heavy rail"),
        ({"sleeper_type": "timber"}, "timber sleepers 600 mm apart with the heavy rail"),
        ({"rail_profile": "rail_medium"}, "concrete sleepers 600 mm apart with the medium rail"),
    ],
)
def test_radii_kept_for_other_sleepers_are_named_in_one_note(overrides, words):
    (issue,) = of(judged(line(), **overrides), CHECK)
    assert (issue.severity, issue.key) == ("info", f"check.{CHECK}.other_sleepers")
    assert message_of(issue) == (
        "the least radii of region 1 belong to concrete sleepers 600 mm apart with the heavy rail; check "
        f"them for {words}"
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"sleeper_spacing": "600 mm"},
        {"sleeper_spacing": "667 mm", "radius_basic": "540 m"},
        {"sleeper_spacing": "667 mm", "welded_rail": "0"},
        {"sleeper_type": "steel_y"},
    ],
)
def test_radii_the_user_set_or_that_do_not_count_bring_no_note(overrides):
    assert of(judged(line(), **overrides), CHECK) == []


def test_jointed_track_has_nothing_to_check():
    result = judged(bend(150.0), welded_rail="0")
    assert of(result, CHECK) == [] and not [m for m in result.not_checked if m.check == CHECK]


def test_a_section_without_the_parameters_is_not_checked_and_says_so():
    result = judged(bend(150.0), builtin("tram_grass"))
    assert of(result, CHECK) == []
    (missing,) = [entry for entry in result.not_checked if entry.check == CHECK]
    assert (missing.reason, missing.objects) == ("no_parameters", ("d",))


def test_only_the_region_with_the_parameters_is_judged():
    evaluation = bend(150.0)
    alignment = evaluation.alignment
    regions = (
        SectionRegion(alignment.station_start, 1000.0, builtin("tram_grass")),
        SectionRegion(1000.0, alignment.station_end, section_named(SINGLE)),
    )
    result = judged(evaluation, regions=regions)
    (issue,) = of(result, CHECK)
    assert issue.s_from == pytest.approx(1000.0)
    assert [entry.reason for entry in result.not_checked if entry.check == CHECK] == ["no_parameters"]


def test_a_road_has_no_rail_to_weld():
    evaluation = bend(150.0)
    region = whole(evaluation.alignment, builtin("trolleybus_road"))
    result = judged(evaluation, regions=(region,))
    assert not [entry for entry in result.not_checked if entry.check == CHECK]
