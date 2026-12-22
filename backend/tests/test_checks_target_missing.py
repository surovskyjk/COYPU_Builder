"""T-262 contract 5, criterion 7: each range of a built corridor where a point's target is missing is one
issue of the checks report, `earthworks.target_missing`, with the design, the station range, the target's name
and the region.

The reference is the line itself: an edge polyline that exists only over known stations, so the ranges where
it is missing are known by hand, split where the region changes.
"""

from __future__ import annotations

import numpy as np
import pytest

from coypu_design.checks import run
from coypu_design.checks.earthworks import TARGET_MISSING_CHECK
from coypu_design.earthworks import station_grid
from coypu_design.sections.evaluate import CorridorDesign, SectionRegion
from coypu_design.sections.sweep import sweep
from coypu_design.sections.targets import PolylineLine
from coypu_server.check_view import message_of
from coypu_server.sections import target_missing_notes
from test_checks_earthworks import BASE, alignment, ground, of, pack_of, view_of
from test_section_targets import shoulder

STEP = 5.0


def edge_pieces(*ranges: tuple[float, float], north: float = 8.0) -> PolylineLine:
    return PolylineLine(tuple(np.array([[a, north, np.nan], [b, north, np.nan]]) for a, b in ranges))


def corridor_of(evaluation, lines, cut_at: float = 400.0):
    line = evaluation.alignment
    regions = (
        SectionRegion(line.station_start, cut_at, shoulder()),
        SectionRegion(cut_at, line.station_end, shoulder()),
    )
    design = CorridorDesign(line, regions, heights=ground(195.0), lines=lines)
    return sweep(design, stations=station_grid(line.station_start, line.station_end, STEP))


def test_each_missing_range_is_one_issue_split_by_region_with_its_target_and_region():
    ev = alignment()
    corridor = corridor_of(ev, {"edge": edge_pieces((0.0, 200.0), (600.0, 700.0))})
    result = run(view_of(ev, corridor), pack_of(BASE))
    issues = sorted(of(result, TARGET_MISSING_CHECK), key=lambda issue: issue.s_from)
    # the line is missing over (200, 600) and (700, 1000]; the region changes at 400
    expected = [(205.0, 395.0, 1), (400.0, 595.0, 2), (705.0, 1000.0, 2)]
    assert [(i.s_from, i.s_to, i.args["region"]) for i in issues] == pytest.approx(expected, abs=1e-6)
    for issue in issues:
        assert issue.objects == ("d",)
        assert (issue.family, issue.severity, issue.unit) == ("earthworks", "warning", "m")
        assert issue.args["design"] == "d" and issue.args["target"] == "edge"
        assert issue.key == "check.earthworks.target_missing"
        assert issue.value == pytest.approx(issue.s_to - issue.s_from, abs=1e-9) and issue.limit is None
        text = message_of(issue)
        assert "'edge'" in text and f"region {issue.args['region']}" in text
    # the build's notes give the same ranges, unsplit by region
    notes = [(n.station_from, n.station_to) for n in target_missing_notes(corridor)]
    assert notes == pytest.approx([(205.0, 595.0), (705.0, 1000.0)], abs=1e-6)


def test_a_corridor_whose_targets_are_all_met_gives_no_issue_and_one_without_a_build_none_either():
    ev = alignment()
    corridor = corridor_of(ev, {"edge": edge_pieces((-10.0, 1010.0))})
    assert of(run(view_of(ev, corridor), pack_of(BASE)), TARGET_MISSING_CHECK) == []
    result = run(view_of(ev), pack_of(BASE))
    assert of(result, TARGET_MISSING_CHECK) == []
    assert TARGET_MISSING_CHECK not in {entry.check for entry in result.not_checked}


def test_a_target_never_bound_is_missing_over_the_whole_corridor_once_per_region():
    ev = alignment()
    corridor = corridor_of(ev, {})
    issues = sorted(
        of(run(view_of(ev, corridor), pack_of(BASE)), TARGET_MISSING_CHECK), key=lambda i: i.s_from
    )
    assert [(i.s_from, i.s_to) for i in issues] == pytest.approx([(0.0, 395.0), (400.0, 1000.0)], abs=1e-6)
    assert {section.missing_targets for section in corridor.sections} == {("edge",)}
