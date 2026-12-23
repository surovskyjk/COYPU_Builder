"""T-253 contract 2: one label for a run of short elements on a plan. A run of key points closer than their
labels need at the scale gets one group label holding every station and value its own labels held; each key
point keeps its tick; an alignment with no short elements keeps the labels it had."""

from __future__ import annotations

import math

import numpy as np
import pytest

from annotation_support import (
    AnnotationView,
    bend_design,
    check_placement,
    compose,
    neutral_style,
    one_sheet,
    plan_track,
    plan_vp,
)
from coypu_design.alignment.bands import compute_bands
from coypu_drafting.annotate import curves
from coypu_drafting.annotate.common import LABEL_GAP_MM, LABEL_ROLE, paper_vector, track_point
from coypu_drafting.annotate.curves import (
    GROUP_SEPARATOR,
    KeyPoint,
    curve_annotation,
    group_threshold_mm,
    runs,
)
from coypu_drafting.model import Text
from coypu_drafting.text import LABEL_ALLOWANCE_MM
from coypu_drafting.transform import ViewTransform
from coypu_drafting.views.plan import plan_frame
from drafting_support import definitions, metrics

S_FROM, S_TO = 300.0, 1000.0
SHORT_M = 3.5
RADIUS_M = 400.0
EXACT = 1e-9
OWN = ("key_point:", "element:")
GROUP = "key_point_group:"


@pytest.fixture(scope="module")
def short_run():
    """A straight, a 3.5 m clothoid, a 3.5 m arc of R = 400 and a 3.5 m clothoid, and a straight: the arc
    turns (3.5 + 3.5) / 400 rad between the transitions' halves."""
    turn = math.degrees((SHORT_M + SHORT_M) / RADIUS_M)
    return bend_design(radius=RADIUS_M, deflection_deg=turn, transition_m=SHORT_M, leg_m=600.0)


@pytest.fixture(scope="module")
def long_bend():
    return bend_design(radius=400.0, deflection_deg=30.0, transition_m=60.0, leg_m=600.0)


def _annotation(evaluation, *, grouped: bool, scale_n: int = 1000, style=None):
    view = AnnotationView([plan_track(evaluation)])
    frame, _issues = plan_frame(view, plan_vp(s_from=S_FROM, s_to=S_TO, scale_n=scale_n))
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    annotation = curve_annotation(
        evaluation.alignment,
        evaluation,
        (),
        S_FROM,
        S_TO,
        transform,
        style or neutral_style(),
        "v1",
        1435.0,
        metrics() if grouped else None,
    )
    return transform, annotation


def _own_texts_in_station_order(annotation) -> list[str]:
    """The key-point and element labels' texts (today's labels) by station: an element's after the key point
    that starts it."""
    keyed = [
        (int(request.key.split(":")[2]), 0 if request.key.startswith("key_point:") else 1, request.text)
        for request in annotation.label_requests
        if request.key.startswith(OWN)
    ]
    return [text for _mm, _order, text in sorted(keyed)]


def test_the_short_runs_elements_are_three_of_3_5_m_between_two_long_straights(short_run):
    _design, evaluation = short_run
    rows = compute_bands(evaluation.alignment, evaluation, S_FROM, S_TO).horizontal
    assert [row.kind for row in rows] == ["line", "clothoid", "arc", "clothoid", "line"]
    for row in rows[1:-1]:
        assert abs((row.s1 - row.s0) - SHORT_M) <= 1e-6
    assert rows[0].s1 - rows[0].s0 > 200.0 and rows[-1].s1 - rows[-1].s0 > 200.0


def test_the_group_labels_hold_every_station_and_value_of_the_run_and_each_key_point_keeps_its_tick(
    short_run,
):
    _design, evaluation = short_run
    _transform, today = _annotation(evaluation, grouped=False)
    _transform, grouped = _annotation(evaluation, grouped=True)
    expected = _own_texts_in_station_order(today)
    assert len(expected) == 7  # four key points and three elements; a straight has no label
    groups = [request for request in grouped.label_requests if request.key.startswith(GROUP)]
    parts = [group.text.split(GROUP_SEPARATOR) for group in groups]  # over six values: two labels (T-294)
    assert [len(part) for part in parts] == [4, 3]
    assert [text for part in parts for text in part] == expected
    assert len({group.key for group in groups}) == 2
    assert all(group.leader for group in groups)
    assert not [request for request in grouped.label_requests if request.key.startswith(OWN)]
    ticks = [item.key for item in grouped.paper_items]
    assert ticks == [item.key for item in today.paper_items]
    assert len(ticks) == 4 and all(key.startswith("key_point:v1:") for key in ticks)
    assert len(grouped.protected) == len(today.protected) == 4


def test_a_run_of_six_values_keeps_one_label(short_run, monkeypatch):
    """The limit is the last count with one label: seven values under a limit of seven are not cut."""
    _design, evaluation = short_run
    assert curves.GROUP_MAX_VALUES == 6
    monkeypatch.setattr(curves, "GROUP_MAX_VALUES", 7)
    _transform, grouped = _annotation(evaluation, grouped=True)
    (group,) = [request for request in grouped.label_requests if request.key.startswith(GROUP)]
    assert len(group.text.split(GROUP_SEPARATOR)) == 7


@pytest.mark.parametrize(("values", "sizes"), [(6, [6]), (7, [4, 3]), (12, [6, 6]), (13, [4, 5, 4])])
def test_the_values_are_shared_about_equally(short_run, values, sizes):
    """Runs of key points alone, a metre apart: each point gives one value."""
    _design, evaluation = short_run
    points = [KeyPoint(400.0 + 1.0 * k, "ts", "left") for k in range(values)]
    view = AnnotationView([plan_track(evaluation)])
    frame, _issues = plan_frame(view, plan_vp(s_from=S_FROM, s_to=S_TO, scale_n=1000))
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    requests = curves._group_requests(
        points, (), evaluation.alignment, (), transform, neutral_style(), "v1", 3.0
    )
    texts = [request.text.split(GROUP_SEPARATOR) for request in requests]
    assert [len(part) for part in texts] == sizes
    assert len({text for part in texts for text in part}) == values
    order = [request.priority for request in requests]  # the last part first, all before the key points
    assert order == sorted(order, reverse=True) and len(set(order)) == len(sizes)
    assert order[-1] == curves.GROUP_PRIORITY and order[0] < curves.GROUP_PRIORITY + 1


def test_a_group_labels_leader_starts_beyond_the_rails_at_the_middle_of_its_part(short_run):
    _design, evaluation = short_run
    alignment = evaluation.alignment
    transform, today = _annotation(evaluation, grouped=False)
    _transform, grouped = _annotation(evaluation, grouped=True)
    groups = [request for request in grouped.label_requests if request.key.startswith(GROUP)]
    boundaries = [float(s) for s in alignment.horizontal.stations[1:-1]]
    # Four values: two key points and the two elements they start, so the first label ends at the third point.
    for group, first, last in zip(groups, (0, 2), (2, 3), strict=True):
        middle = (boundaries[first] + boundaries[last]) / 2.0
        model_point, left = track_point(alignment, middle)
        centre = transform.to_paper(model_point)
        along = paper_vector(transform, np.array([-left[1], left[0]]))
        offset = np.asarray(group.anchor) - centre
        assert abs(float(offset @ along)) <= EXACT  # its foot is the middle station
    own = next(request for request in today.label_requests if request.key.startswith("key_point:"))
    tick = next(item for item in today.paper_items if item.key == own.key)
    reach = float(np.hypot(*(np.asarray(own.anchor) - tick.points.mean(axis=0))))
    assert abs(float(np.hypot(*offset)) - reach) <= EXACT  # as far out as a key point's own anchor


def test_a_composed_sheet_places_the_group_label_with_no_overlap_and_loses_no_value(short_run):
    _design, evaluation = short_run
    _transform, today = _annotation(evaluation, grouped=False)
    view = AnnotationView([plan_track(evaluation)])
    composed = compose(view, one_sheet((plan_vp(s_from=S_FROM, s_to=S_TO),)))
    assert check_placement(composed, neutral_style()) > 0
    placed = [
        item
        for item in composed.paper_items
        if isinstance(item, Text) and (item.key or "").startswith((*OWN, GROUP))
    ]
    assert [item.key for item in placed if item.key.startswith(GROUP)]
    shown = {part for item in placed for part in item.text.split(GROUP_SEPARATOR)}
    assert set(_own_texts_in_station_order(today)) <= shown
    assert not [u for u in composed.unplaced if u.key.startswith((*OWN, GROUP))]


def test_an_alignment_with_no_short_elements_gives_the_labels_it_gives_today(long_bend):
    _design, evaluation = long_bend
    for scale_n in (1000, 5000):
        _transform, today = _annotation(evaluation, grouped=False, scale_n=scale_n)
        _transform, grouped = _annotation(evaluation, grouped=True, scale_n=scale_n)
        assert grouped.label_requests == today.label_requests
        assert [item.key for item in grouped.paper_items] == [item.key for item in today.paper_items]
        assert not [r for r in grouped.label_requests if r.key.startswith(GROUP)]


def test_the_threshold_is_two_rooms_of_a_key_point_label_from_its_height():
    """A key-point label reads across the axis: along it, it takes the cap height, the placement allowance
    and the face's descender at that height, and the gap to its neighbour; a run starts below two such
    rooms."""
    for name in ("neutral", "neutral_cs"):
        style = definitions().style(definitions().builtin[name])
        role = style.text_roles[LABEL_ROLE]
        face = metrics().faces[role.face]
        room = role.height_mm + LABEL_ALLOWANCE_MM + role.height_mm * -face.descender / face.cap_height
        expected = 2.0 * (room + LABEL_GAP_MM)
        assert abs(group_threshold_mm(style, metrics()) - expected) <= EXACT
        assert abs(expected - 10.05) <= 0.01  # 2.5 mm labels: 10.05 m at 1:1000, 50.3 m at 1:5000


def test_a_run_at_1_5000_takes_the_elements_a_1_1000_plan_labels_one_by_one():
    threshold_mm = group_threshold_mm(neutral_style(), metrics())
    points = [KeyPoint(1000.0 + s, "ts", "left") for s in (0.0, 20.0, 40.0, 60.0, 200.0)]
    at_1000 = runs(points, threshold_mm * 1000 / 1000.0)
    at_5000 = runs(points, threshold_mm * 5000 / 1000.0)
    assert [len(run) for run in at_1000] == [1, 1, 1, 1, 1]
    assert [len(run) for run in at_5000] == [4, 1]
    assert [len(run) for run in runs(points, 0.0)] == [1, 1, 1, 1, 1]
