"""T-252 criterion 1: existing conditions (ADR 0021 §2, amended 2026-12-20) and drainage in fill.

A finding of a check that reads only alignment designs, all of whose objects are `existing` designs, is a
`warning` with `existing: true`; the same design with any other status gives the `error` it gave before. A
check that reads anything else keeps its severity: the drainage of an existing design's corridor stays an
error, and so does the spacing of an existing and a new track. The live checks and the full run agree, in the
domain and through the server. A flat run where the section daylights in fill drains over its slope and gives
no drainage issue; the same run in cut gives one.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign, TransitionSpec, evaluate_full
from coypu_design.checks import StaticView, run
from coypu_design.checks.earthworks import _level
from coypu_design.checks.issues import EXISTING_ARG
from coypu_design.checks.registry import ALIGNMENT_ONLY, checks
from coypu_design.rules import load_pack
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion
from coypu_design.sections.sweep import sweep
from coypu_kernel.modes import Mode
from fixtures.synthetic.placement import kralupy, ok
from fixtures.synthetic.systems import activate
from test_checks_earthworks import BASE, alignment, built, ground, pack_of, section_with
from test_sections import builtin, catalogue_text, load

PACK = """\
schema: coypu/rules/1
name: existing conditions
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
RADIUS = 300.0
TRANSITION = 80.0
SHORT_ARC = 10.0
SHORT = "element_length.min_curve"
SPACING = "track_spacing.min"
DRAINAGE = "drainage.gradient"
CURVE_LENGTH_PI = 5  # the derived Kralupy design's PI 5: an arc of about 3.5 m near 6363 m
CURVE_LENGTH_S = 6364.5
MAST = "catenary_mast_h"


def _design(design_id: str, pis: tuple[PI, ...]) -> AlignmentDesign:
    stub = (VPI(0.0, 100.0), VPI(1.0, 100.0))
    flat = AlignmentDesign(design_id, design_id, Mode.HEAVY_RAIL, 0.0, pis, stub)
    end = evaluate_full(flat).alignment.station_end
    return replace(flat, vpis=(VPI(0.0, 100.0), VPI(end, 100.0)))


def _short_arc(design_id: str = "d") -> AlignmentDesign:
    """A curve whose arc is 10 m between its 80 m transitions: one `element_length.min_curve` finding."""
    deflection = (SHORT_ARC + TRANSITION) / RADIUS
    spiral = TransitionSpec("clothoid", TRANSITION)
    end = (1000.0 + 1000.0 * math.cos(deflection), 1000.0 * math.sin(deflection))
    return _design(design_id, (PI(0.0, 0.0, None), PI(1000.0, 0.0, RADIUS, spiral, spiral), PI(*end, None)))


def _straight(design_id: str, y: float) -> AlignmentDesign:
    return _design(design_id, (PI(0.0, y, None), PI(1000.0, y, None)))


def _view(designs: list[AlignmentDesign], statuses: dict[str, str]) -> StaticView:
    return StaticView({d.id: evaluate_full(d) for d in designs}, statuses=statuses)


def _of(result, check: str) -> list:
    return [issue for issue in result.issues if issue.check == check]


# --- alignment designs -------------------------------------------------------------------------------------


def test_a_short_arc_of_an_existing_design_is_a_warning_and_of_a_new_one_an_error():
    pack = load_pack(PACK)
    (new,) = _of(run(_view([_short_arc()], {"d": "new"}), pack), SHORT)
    (existing,) = _of(run(_view([_short_arc()], {"d": "existing"}), pack), SHORT)
    assert new.severity == "error" and EXISTING_ARG not in new.args
    assert existing.severity == "warning"
    assert existing.args[EXISTING_ARG] is True
    # the key, id, value and limit are unchanged
    assert (existing.id, existing.key) == (new.id, new.key)
    assert (existing.value, existing.limit) == (new.value, new.limit)
    assert existing.value == pytest.approx(SHORT_ARC, abs=1e-6)


@pytest.mark.parametrize("status", ["new", "modified", "to_be_removed"])
def test_a_design_of_any_other_status_keeps_its_error(status):
    (issue,) = _of(run(_view([_short_arc()], {"d": status}), load_pack(PACK)), SHORT)
    assert issue.severity == "error"
    assert EXISTING_ARG not in issue.args


def test_an_existing_and_a_new_track_too_close_give_an_error_and_two_existing_ones_a_warning():
    pack = load_pack(PACK)
    designs = [_straight("a", 0.0), _straight("b", 3.0)]
    (mixed,) = _of(run(_view(designs, {"a": "existing", "b": "new"}), pack), SPACING)
    assert mixed.severity == "error" and EXISTING_ARG not in mixed.args
    (both,) = _of(run(_view(designs, {"a": "existing", "b": "existing"}), pack), SPACING)
    assert both.severity == "warning" and both.args[EXISTING_ARG] is True
    assert both.value == pytest.approx(3.0, abs=1e-9)


def test_the_rule_reads_each_checks_declared_entity_kinds():
    """The checks the rule applies to are found from `Check.reads`, never from a list of ids."""
    alignment_only = {check.id for check in checks() if check.reads == ALIGNMENT_ONLY}
    assert {SHORT, SPACING, "radius.min", "cant_deficiency.max"} <= alignment_only
    assert {DRAINAGE, "clearance.gauge", "clash.objects", "junction.spacing"}.isdisjoint(alignment_only)


def test_a_live_run_on_a_span_gives_the_full_runs_severity():
    view = _view([_short_arc()], {"d": "existing"})
    (full,) = _of(run(view, load_pack(PACK)), SHORT)
    (live,) = _of(run(view, load_pack(PACK), span=(("d", full.s_from, full.s_to),)), SHORT)
    assert (live.id, live.severity, dict(live.args)) == (full.id, full.severity, dict(full.args))
    assert live.severity == "warning"


# --- corridors: drainage keeps its severity ---------------------------------------------------------------


def test_a_drainage_finding_on_an_existing_designs_corridor_stays_an_error():
    ev = alignment(0.0)
    corridor = built(ev, section_with(), ground(205.0))
    view = StaticView({"d": ev}, corridors={"d": corridor}, statuses={"d": "existing"})
    issues = _of(run(view, pack_of(BASE)), DRAINAGE)
    assert sorted(issue.args["side"] for issue in issues) == ["L", "R"]
    assert {issue.severity for issue in issues} == {"error"}
    assert not any(EXISTING_ARG in issue.args for issue in issues)


# --- drainage in fill -------------------------------------------------------------------------------------


def test_a_flat_run_in_fill_gives_no_drainage_issue_and_the_same_run_in_cut_gives_one():
    ev = alignment(0.0)  # a flat formation 1000 m long, against 200 m
    fill = built(ev, section_with(), ground(190.0))
    cut = built(ev, section_with(), ground(205.0))
    assert all("daylight.L.fill.0" in section.link_key for section in fill.sections)
    in_fill = run(StaticView({"d": ev}, corridors={"d": fill}), pack_of(BASE))
    in_cut = run(StaticView({"d": ev}, corridors={"d": cut}), pack_of(BASE))
    assert _of(in_fill, DRAINAGE) == []
    assert sorted(issue.args["side"] for issue in _of(in_cut, DRAINAGE)) == ["L", "R"]


# --- through the server: the live checks and the full run -----------------------------------------------


async def test_the_servers_live_checks_and_full_run_agree_on_an_existing_design(tmp_path):
    session, design_id = await kralupy(tmp_path / "existing.coypub")
    await activate(session, "heavy_rail")
    await ok(session, "entity.set_status", {"ids": [design_id], "status": "existing"})
    placement = {"kind": "lrs", "alignment_id": design_id, "s": CURVE_LENGTH_S, "y": 6.0}
    placed = await ok(session, "object.place", {"ref": MAST, "placement": placement})
    (live,) = [
        issue
        for issue in placed["checks"]["issues_in_span"]
        if issue["check"] == SHORT and issue["args"]["pi"] == CURVE_LENGTH_PI
    ]
    assert live["severity"] == "warning"
    assert live["args"][EXISTING_ARG] == 1  # a bool reaches the wire as 1, as the gauge's `widened` does
    await ok(session, "checks.run")
    full = {issue["id"]: issue for issue in (await ok(session, "checks.issues"))["issues"]}
    assert full[live["id"]]["severity"] == "warning"
    assert full[live["id"]]["args"][EXISTING_ARG] == 1
    await ok(session, "entity.set_status", {"ids": [design_id], "status": "new"})
    await ok(session, "checks.run")
    again = {issue["id"]: issue for issue in (await ok(session, "checks.issues"))["issues"]}
    assert again[live["id"]]["severity"] == "error"
    assert EXISTING_ARG not in again[live["id"]]["args"]


# --- the double-track section's ditch depth --------------------------------------------------------------


DOUBLE = "heavy_rail_ballasted_double"
DITCH_LINES = (
    "  # the cut ditch's depth below the formation edge: a region overrides it to give the ditch its own"
    " fall\n  ditch_depth: 0.5 m\n"
)


def _double_corridor(regions_of):
    """Design `d`, a level 1000 m double track in a 5 m cut, its second track 4 m to the left."""
    line = alignment(0.0).alignment
    target = evaluate_full(_design("t2", (PI(0.0, 4.0, None), PI(1000.0, 4.0, None)))).alignment
    design = CorridorDesign(line, regions_of(line), targets={"t2": target}, heights=ground(205.0))
    return sweep(design, stations=np.arange(0.0, 1000.0 + 1e-9, 10.0))


def test_the_ditch_depths_default_builds_the_corridor_it_built_before_bit_for_bit():
    text = catalogue_text(DOUBLE)
    assert DITCH_LINES in text and "      depth: ditch_depth\n" in text
    before = load(
        text.replace(DITCH_LINES, "").replace("depth: ditch_depth", "depth: 0.5 m"), f"{DOUBLE}.yaml"
    )
    now = builtin(DOUBLE)
    assert now.sha256 != before.sha256
    corridors = [
        _double_corridor(lambda line, item=item: (SectionRegion(0.0, 1000.0, item, {"other_track": "t2"}),))
        for item in (now, before)
    ]
    for a, b in zip(corridors[0].sections, corridors[1].sections, strict=True):
        assert (a.key, a.link_key) == (b.key, b.link_key)
        assert np.array_equal(a.links, b.links) and np.array_equal(a.link_code, b.link_code)
        assert np.array_equal(a.offset, b.offset) and np.array_equal(a.height, b.height)
        assert np.array_equal(a.daylight_offset, b.daylight_offset)
        assert np.array_equal(a.daylight_height, b.daylight_height)
    assert corridors[0].volumes == corridors[1].volumes


def test_regions_that_deepen_the_ditch_give_it_a_fall_and_clear_the_drainage_issue():
    double = builtin(DOUBLE)
    bindings = {"other_track": "t2"}

    def sawtooth(line):
        return (
            SectionRegion(0.0, 10.0, double, bindings),
            SectionRegion(10.0, 500.0, double, bindings, {"ditch_depth": "1.9 m"}, transition_m=490.0),
            SectionRegion(500.0, 1000.0, double, bindings, {"ditch_depth": "0.5 m"}, transition_m=500.0),
        )

    flat = _double_corridor(lambda line: (SectionRegion(0.0, 1000.0, double, bindings),))
    deepened = _double_corridor(sawtooth)
    levels = {s: _level(x, "L") for s, x in zip(deepened.stations, deepened.sections, strict=True)}
    assert levels[250.0] - levels[260.0] == pytest.approx(
        10.0 * 1.4 / 490.0, abs=1e-9
    )  # a fall of 2.86 per mille
    assert levels[700.0] - levels[690.0] == pytest.approx(10.0 * 1.4 / 500.0, abs=1e-9)
    ev = alignment(0.0)

    def issues(corridor):
        return _of(run(StaticView({"d": ev}, corridors={"d": corridor}), pack_of(BASE)), DRAINAGE)

    assert sorted(issue.args["side"] for issue in issues(flat)) == ["L", "R"]
    assert issues(deepened) == []
