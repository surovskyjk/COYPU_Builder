"""T-216 B, match lines (contract B13; criterion 15): two sheets with abutting ranges each show a match line
at the shared station, at the same world points, naming each other's number; an unmatched end shows none.

T-263 (contract 6, criterion 6): the line crosses the corridor's band and runs on only as far as its label,
and the label names the next sheet's code when it has one."""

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
from coypu_drafting.annotate.common import LABEL_GAP_MM, LABEL_ROLE
from coypu_drafting.annotate.match_lines import match_line_annotation, neighbours
from coypu_drafting.model import Path
from coypu_drafting.text import text_width
from coypu_drafting.views.plan_layers import CORRIDOR_MARGIN_M
from drafting_support import definitions, metrics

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


def _label_mm(text: str) -> float:
    style = definitions().style(definitions().builtin["neutral"])
    role = style.text_roles[LABEL_ROLE]
    return text_width(metrics(), text, role.height_mm, role.face) + 2.0 * LABEL_GAP_MM


def test_the_match_line_crosses_the_band_and_runs_no_further_than_its_label(two_sheets):
    alignment, _view, first, second = two_sheets
    kernel = np.asarray(alignment.horizontal.point(np.array([SHARED])))[0]
    for composed in (first, second):
        line = _match_lines(composed)[0]
        transform = transform_of(composed, "v1")
        band_mm = CORRIDOR_MARGIN_M * 1000.0 / transform.frame.scale_n
        (label,) = [text for text in placed_labels(composed) if text.key == line.key]
        length = float(np.hypot(*(line.points[1] - line.points[0])))
        centre = transform.to_paper(kernel)
        # One end lies the band's half width from the axis, on the side away from the label.
        assert float(np.hypot(*(centre - line.points[0]))) == pytest.approx(band_mm, abs=1e-6)
        assert 2.0 * band_mm < length <= 2.0 * band_mm + _label_mm(label.text) + 1e-9
        frame_x, frame_y, frame_w, frame_h = transform.frame.rect
        assert length < 0.5 * min(frame_w, frame_h)  # not across the whole viewport any more


def test_a_wider_band_gives_a_longer_line_by_the_band_alone(two_sheets):
    alignment, view, first, _second = two_sheets
    transform = transform_of(first, "v1")
    style = definitions().style(definitions().builtin["neutral"])
    layout = view.set_layout("set1")
    lengths = []
    for half_width in (10.0, 35.0):
        annotation = match_line_annotation(
            alignment, (), "trk", 100.0, SHARED, layout, "s1", transform, style, "v1", metrics(), half_width
        )
        (line,) = annotation.paper_items
        lengths.append(float(np.hypot(*(line.points[1] - line.points[0]))))
    band_step_mm = 2.0 * (35.0 - 10.0) * 1000.0 / transform.frame.scale_n
    assert lengths[1] - lengths[0] == pytest.approx(band_step_mm, abs=1e-6)


def test_the_label_names_the_next_sheets_code_when_it_has_one():
    _design, evaluation = bend_design()
    first = one_sheet(
        (plan_vp("v1", s_from=100.0, s_to=SHARED),), sheet_id="s1", number=11, fields={"sheet.code": "D-011"}
    )
    second = one_sheet(
        (plan_vp("v1", s_from=SHARED, s_to=700.0),), sheet_id="s2", number=12, fields={"sheet.code": "D-012"}
    )
    view = AnnotationView([plan_track(evaluation)], sheets=(first, second))
    found = [t.text for t in placed_labels(compose(view, first)) if t.key == "match_line:v1:400000"]
    assert found == ["Match line km 0.400, sheet D-012"]
