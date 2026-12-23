"""T-293 part 1: the rows a full run keeps of each rule (`coypu_design.checks.outcomes`): the issues they
count, the worst value and its place, what passed, and what was not checked and why.

The designs are those of the check tests, whose values follow from closed forms of the geometry.
"""

from __future__ import annotations

import pytest

from coypu_design.checks import StaticView, run
from coypu_design.checks.outcomes import (
    ISSUE,
    NOT_CHECKED,
    NOTHING,
    OTHER_SPEED,
    PASSED,
    RuleOutcome,
    entries_of,
    rules_of,
)
from coypu_design.checks.registry import checks
from coypu_design.rules import load_pack
from coypu_design.rules.pack import GAUGES_PREFIX
from coypu_kernel.modes import Mode
from test_checks_alignment import PACK, _arc, _design, _pis, _run
from test_checks_building import _platform, bend, line, packs, view_of

NOT_RULES = {
    "x_min_speed_kmh",
    "drainage_gradient.min",
    "crossing.road_gradient.reach_m",
    "free_space.height",
    "free_space.low_height",
    "gauge.default",
}
"""The limits a check reads beside the one it compares against."""


def row(result, rule: str, check: str | None = None) -> RuleOutcome:
    (found,) = [item for item in result.rules if item.rule == rule and (check is None or item.check == check)]
    return found


def consistent(result) -> None:
    """What holds of every run: each issue is in one row, no row is there twice, and a row's value is on the
    side of its limit its result says."""
    assert sum(item.issues for item in result.rules) == len(result.issues)
    keys = [(item.check, item.mode, item.rule or item.name) for item in result.rules]
    assert len(set(keys)) == len(keys)
    for issue in result.issues:
        held = [item for item in result.rules if (item.check, item.rule) == (issue.check, issue.rule)]
        assert [item.result for item in held].count(ISSUE) >= 1, issue
    for item in result.rules:
        assert (item.result == ISSUE) == (item.issues > 0)
        assert (item.result == NOT_CHECKED) == bool(item.reason)
        if item.result != PASSED or item.value is None or item.limit is None:
            continue
        if ".min" in item.name or "min_" in item.name or item.name.startswith("free_space"):
            assert item.value >= item.limit - 1e-3, item
        elif item.name != "crossing.cross_only.max_speed":
            assert item.value <= item.limit + 1e-3, item


def test_a_design_inside_its_limits_passes_with_the_value_nearest_each_limit():
    """R 1200 m and R 3000 m with 100 mm of cant and D/L of 1.25 ‰: the report shows the smaller radius, on
    its own arc. Mutant: the largest value kept against a least limit shows R 3000 m."""
    design = _design()
    result = _run(design)
    consistent(result)
    assert result.issues == ()
    radius = row(result, "bands.160.radius.min")
    assert (radius.result, radius.value, radius.limit, radius.unit) == (PASSED, 1200.0, 800.0, "m")
    assert (radius.s_from, radius.s_to) == pytest.approx(_arc(design, 1), abs=1e-6)
    assert (radius.design, radius.v_max_kmh, radius.name) == ("d", 160.0, "radius.min")
    ramp = row(result, "cant_ramp.max_gradient")
    assert (ramp.result, ramp.value) == (PASSED, pytest.approx(100.0 / 80.0))
    grade = row(result, "bands.160.gradient.max")
    assert (grade.result, grade.value, grade.unit) == (PASSED, pytest.approx(5.0), "‰")


def test_a_broken_limit_counts_its_issues_and_shows_the_worst():
    design = _design(pis=_pis(r1=700.0, r2=650.0))
    result = _run(design)
    consistent(result)
    radius = [item for item in result.rules if item.check == "radius.min" and item.issues]
    assert sum(item.issues for item in radius) == 2
    worst = min(radius, key=lambda item: item.value)
    issue = min((item for item in result.issues if item.check == "radius.min"), key=lambda item: item.value)
    assert (worst.value, worst.severity, worst.issue) == (650.0, "error", issue.id)
    assert (worst.s_from, worst.s_to) == (issue.s_from, issue.s_to)


def test_a_band_no_design_falls_under_is_not_checked_for_its_speed():
    result = _run(_design())
    slow = row(result, "bands.100.radius.min")
    assert (slow.result, slow.reason, slow.limit) == (NOT_CHECKED, OTHER_SPEED, 300.0)


def test_a_limit_the_pack_lacks_is_one_row_that_names_it():
    without = PACK.replace("  element_length.min_curve: 20 m\n", "")
    result = _run(_design(), without)
    (found,) = [item for item in result.rules if item.check == "element_length.min_curve"]
    assert (found.result, found.reason, found.missing) == (
        NOT_CHECKED,
        "no_limit",
        "element_length.min_curve",
    )
    assert found.rule == ""
    no_speed = _run(_design(), PACK.replace("  x_min_speed_kmh: 80 km/h\n", ""))
    excess = row(no_speed, "cant_excess.max")
    assert (excess.result, excess.reason, excess.missing) == (NOT_CHECKED, "no_limit", "x_min_speed_kmh")


def test_what_needs_a_corridor_says_so_and_names_the_design():
    found = row(_run(_design()), "cut_slope.max")
    assert (found.result, found.reason, found.left_out) == (NOT_CHECKED, "corridor_not_built", ("d",))


def test_a_straight_passes_no_curve_rule():
    result = run(view_of(line()), packs())
    consistent(result)
    cant = row(result, "cant.max")
    assert (cant.result, cant.reason) == (NOT_CHECKED, NOTHING)


def test_a_live_run_keeps_no_rows():
    view = view_of(line())
    assert run(view, packs(), [("d", 0.0, 100.0)]).rules == ()


def test_a_mode_without_a_pack_has_no_row():
    view = view_of(line("t", mode=Mode.LIGHT_RAIL_TRAM), line("h", n=50.0))
    result = run(view, {"heavy_rail": packs()["heavy_rail"]})
    assert {item.mode for item in result.rules} == {"heavy_rail", ""}


@pytest.mark.parametrize("mode", ["heavy_rail", "light_rail_tram", "trolleybus"])
def test_every_rule_of_a_pack_a_check_reads_is_one_row(mode):
    """The pack's own entries, listed here without the report: each limit a check names, common, by band and
    by category, less those it only reads beside another, and the outline of the gauge check."""
    pack = packs()[mode]
    result = run(view_of(line(mode=Mode(mode))), {mode: pack})
    consistent(result)
    read = {name for check in checks() for name in check.limits} | {"radius.at_short_platform.min"}
    keys = {name for name in pack.common if name in read}
    keys |= {
        f"bands.{band.v_max_kmh:g}.{name}" for band in pack.bands for name in band.limits if name in read
    }
    keys |= {
        f"categories.{item.name}.{name}" for item in pack.categories for name in item.limits if name in read
    }
    keys = {key for key in keys if not any(key.endswith(name) for name in NOT_RULES)} - {"clearance.min"}
    shown = [item.rule for item in result.rules if item.rule]
    outlines = [rule for rule in shown if rule.startswith(GAUGES_PREFIX)]
    if pack.gauge_default is not None:
        assert outlines[0] == f"{GAUGES_PREFIX}{pack.gauge_default}"
    dated = {pack.replaced.get(key, key) for key in keys}
    assert sorted(rule for rule in shown if rule not in outlines) == sorted(dated)


def test_each_typical_value_is_marked_with_its_source():
    pack = packs()["heavy_rail"]
    for item in run(view_of(line()), {"heavy_rail": pack}).rules:
        source = pack.source_of(item.rule) if item.rule else None
        assert item.typical is (source is not None and source.typical)
        assert item.source == ("" if source is None else source.ref)
    assert any(item.typical for item in run(view_of(line()), {"heavy_rail": pack}).rules)


@pytest.mark.parametrize(
    "view",
    [
        view_of(bend(280.0), line("b", n=3.0, grade=5.0), stations={"d": ((0.0, 1500.0),)}),
        view_of(line(), objects=(_platform(1.5, 0.3),)),
        view_of(bend(180.0), stations={"d": ((0.0, 900.0),)}),
        view_of(line(grade=90.0, mode=Mode.LIGHT_RAIL_TRAM)),
    ],
)
def test_the_rows_count_the_issues_of_every_check(view):
    result = run(view, packs())
    assert result.issues
    consistent(result)


def test_the_least_spacing_of_two_tracks_is_shown_where_it_passes():
    result = run(view_of(line("a"), line("b", n=4.3)), packs())
    consistent(result)
    spacing = row(result, "track_spacing.min")
    assert (spacing.result, spacing.value) == (PASSED, pytest.approx(4.3, abs=1e-6))


def test_a_dated_entry_stands_in_the_common_ones_place():
    text = PACK + 'dated:\n  - valid_from: "2020-01-01"\n    limits:\n      cant.max: 90 mm\n'
    import datetime

    pack = load_pack(text).at(datetime.date(2026, 1, 1))
    (entry,) = entries_of(pack, "cant.max")
    assert (entry.limit, entry.valid_from, entry.rule) == (90.0, "2020-01-01", "dated.2020-01-01.cant.max")


def test_a_check_compares_against_limits_the_schema_knows():
    for check in checks():
        assert set(rules_of(check)) <= set(check.limits) | {"radius.at_short_platform.min"}


def test_an_empty_view_has_only_the_imports_row():
    result = run(StaticView({}), packs())
    assert [(item.check, item.reason) for item in result.rules] == [("alignment.heading_kink", NOTHING)]


def test_issues_with_one_start_station_keep_one_order_however_they_are_found():
    """T-305: two issues of one check, object and start share an id until the list makes it unique, so
    their own values order them, and each keeps its id."""
    import itertools

    from coypu_design.checks.issues import Issue
    from coypu_design.checks.registry import _order, _unique

    def issue(value: float | None, end: float, **args) -> Issue:
        return Issue.make(
            check="clearance.gauge",
            family="clearance",
            objects=("a", "b"),
            s_from=100.0,
            s_to=end,
            value=value,
            limit=0.0,
            unit="m",
            args={"design": "a", **args},
        )

    found = [issue(-0.2, 110.0), issue(-0.1, 110.0), issue(None, 110.0), issue(-0.2, 110.0, side="left")]
    orders = {
        tuple((item.id, item.value, str(item.args)) for item in _unique(sorted(items, key=_order)))
        for items in itertools.permutations(found)
    }
    assert len(orders) == 1
    assert len({item[0] for item in next(iter(orders))}) == len(found)
