"""T-216 B, match lines (contract B13; criterion 15): two sheets with abutting ranges each show a match line
at the shared station, at the same world points, naming each other's number; an unmatched end shows none."""

from __future__ import annotations

import math

import numpy as np
import pytest

from annotation_support import (
    AnnotationView,
    bend_design,
    compose,
    one_sheet,
    placed_labels,
    plan_track,
    plan_vp,
    transform_of,
)
from coypu_drafting.annotate.match_lines import neighbours
from coypu_drafting.model import Path

SHARED = 400.0


@pytest.fixture(scope="module")
def two_sheets():
    _design, evaluation = bend_design()
    first = one_sheet((plan_vp("v1", s_from=100.0, s_to=SHARED),), sheet_id="s1", number=11, title="First")
    second = one_sheet((plan_vp("v1", s_from=SHARED, s_to=700.0),), sheet_id="s2", number=12, title="Second")
    view = AnnotationView([plan_track(evaluation)], sheets=(first, second))
    return evaluation.alignment, view, compose(view, first), compose(view, second)


def _match_lines(composed) -> list[Path]:
    return [
        item
        for item in composed.paper_items
        if isinstance(item, Path)
        and (item.key or "").startswith("match_line:")
        and not item.key.endswith(":leader")
    ]


def test_each_sheet_shows_one_match_line_at_the_shared_station_and_none_at_its_unmatched_end(two_sheets):
    _alignment, _view, first, second = two_sheets
    assert [item.key for item in _match_lines(first)] == ["match_line:v1:400000"]
    assert [item.key for item in _match_lines(second)] == ["match_line:v1:400000"]
    for line in (*_match_lines(first), *_match_lines(second)):
        assert line.layer == "annotation.match_line"


def test_both_match_lines_pass_through_the_kernels_point_of_the_shared_station_across_the_axis(two_sheets):
    alignment, _view, first, second = two_sheets
    kernel = np.asarray(alignment.horizontal.point(np.array([SHARED])))[0]
    heading = float(alignment.horizontal.heading(np.array([SHARED]))[0])
    tangent = np.array([math.cos(heading), math.sin(heading)])
    for composed in (first, second):
        line = _match_lines(composed)[0]
        model = transform_of(composed, "v1").to_model(line.points)
        direction = (model[1] - model[0]) / np.hypot(*(model[1] - model[0]))
        offset = kernel - model[0]
        distance = abs(float(offset[0] * direction[1] - offset[1] * direction[0]))
        assert distance <= 1e-9
        assert abs(float(direction @ tangent)) <= 1e-9


def test_the_match_line_labels_name_the_other_sheet_and_the_displayed_station(two_sheets):
    _alignment, _view, first, second = two_sheets
    texts = {}
    for name, composed in (("first", first), ("second", second)):
        found = [t for t in placed_labels(composed) if t.key == "match_line:v1:400000"]
        assert found, f"the {name} sheet places its match line label"
        texts[name] = found[0].text
    assert texts == {"first": "Match line km 0.400, sheet 12", "second": "Match line km 0.400, sheet 11"}


def test_a_range_with_no_neighbour_has_no_match_line():
    _design, evaluation = bend_design()
    alone = one_sheet((plan_vp("v1", s_from=100.0, s_to=SHARED),), sheet_id="s1", number=1)
    gap = one_sheet((plan_vp("v1", s_from=SHARED + 0.01, s_to=700.0),), sheet_id="s2", number=2)
    view = AnnotationView([plan_track(evaluation)], sheets=(alone, gap))
    assert neighbours(view.set_layout("set1"), "s1", "trk", 100.0, SHARED) == (None, None)
    assert _match_lines(compose(view, alone)) == []
    assert _match_lines(compose(view, gap)) == []


def test_a_neighbour_on_another_alignment_does_not_match():
    _design, evaluation = bend_design()
    first = one_sheet((plan_vp("v1", s_from=100.0, s_to=SHARED),), sheet_id="s1", number=1)
    other = one_sheet((plan_vp("v1", track_id="other", s_from=SHARED, s_to=700.0),), sheet_id="s2", number=2)
    view = AnnotationView([plan_track(evaluation)], sheets=(first, other))
    assert _match_lines(compose(view, first)) == []
