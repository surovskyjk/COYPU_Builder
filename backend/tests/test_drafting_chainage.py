"""T-216 B, chainage on a plan (contract B9; criterion 12): every chainage goes through the design's breaks.

The design starts at station 12 900 m and has a break at 13 020 m whose ahead value is 13 040 m, so the
displayed chainage runs 20 m ahead of the station from the break on: the km 13.100 tick lies at the absolute
station 13 080 m, not 13 100 m.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from annotation_support import (
    AnnotationView,
    bend_design,
    compose,
    neutral_style,
    one_sheet,
    placed_labels,
    plan_track,
    plan_vp,
    transform_of,
)
from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.chainage import displayed_station
from coypu_design.sections.sweep import displayed_grid
from coypu_drafting.annotate.chainage import FAR_MM, chainage_annotation, chainage_stations
from coypu_drafting.annotate.labels import place_labels
from coypu_drafting.formats import format_chainage
from coypu_drafting.model import Path
from coypu_drafting.transform import ViewTransform
from coypu_drafting.views.plan import plan_frame
from drafting_support import metrics

BREAK = ChainageBreak(station=13020.0, back=13020.0, ahead=13040.0)
S_FROM, S_TO = 12950.0, 13250.0
MULTIPLE_TOL = 1e-6


@pytest.fixture(scope="module")
def scene():
    _design, evaluation = bend_design(station_start=12900.0, breaks=(BREAK,), leg_m=700.0)
    view = AnnotationView([plan_track(evaluation)], breaks={"trk": (BREAK,)})
    viewport = plan_vp(s_from=S_FROM, s_to=S_TO, rect=(30.0, 160.0, 500.0, 300.0))
    frame, _issues = plan_frame(view, viewport)
    transform = ViewTransform(frame, frame.scale_n, frame.rotation_rad, frame.model_origin)
    annotation = chainage_annotation(
        evaluation.alignment, (BREAK,), S_FROM, S_TO, transform, neutral_style(), "v1", 1435.0
    )
    return evaluation.alignment, view, viewport, transform, annotation


def _station_of(key: str) -> float:
    return int(key.split(":")[2]) / 1000.0


def _is_multiple(value: float, spacing: float) -> bool:
    return abs(value - spacing * round(value / spacing)) <= MULTIPLE_TOL


def test_the_major_stations_are_where_the_displayed_chainage_is_round_not_the_absolute_station():
    stations = chainage_stations(S_FROM, S_TO, 100.0, (BREAK,))
    assert np.allclose(stations, [13000.0, 13080.0, 13180.0], atol=1e-9)


def test_the_tick_stations_are_those_of_displayed_grid_with_the_break(scene):
    _alignment, _view, _viewport, _transform, annotation = scene
    ticks = sorted(_station_of(item.key) for item in annotation.paper_items if isinstance(item, Path))
    grid = displayed_grid(S_FROM, S_TO, 20.0, (BREAK,))
    expected = sorted(
        {round(float(s), 6) for s in grid if _is_multiple(displayed_station((BREAK,), float(s)), 20.0)}
        | {BREAK.station}
    )
    assert np.allclose(ticks, expected, atol=1e-6)
    assert len(ticks) == len(expected)


def test_every_chainage_text_is_the_styles_format_of_the_displayed_station_and_the_break_shows_both(scene):
    _alignment, _view, _viewport, _transform, annotation = scene
    formats = neutral_style().number_formats
    texts = {_station_of(request.key): request.text for request in annotation.label_requests}
    assert texts, "the range has labelled ticks"
    for station, text in texts.items():
        if math.isclose(station, BREAK.station, abs_tol=1e-6):
            assert text == f"{format_chainage(BREAK.back, formats)} = {format_chainage(BREAK.ahead, formats)}"
        else:
            assert text == format_chainage(displayed_station((BREAK,), station), formats)
            assert _is_multiple(displayed_station((BREAK,), station), 100.0)
    assert texts[13080.0] == "km 13.100"
    assert 13100.0 not in texts


def test_the_km_13_100_tick_lies_at_the_kernels_point_for_its_absolute_station_and_crosses_the_axis(scene):
    alignment, _view, _viewport, transform, annotation = scene
    tick = next(item for item in annotation.paper_items if item.key == "chainage:v1:13080000")
    middle = transform.to_model(tick.points.mean(axis=0))
    kernel = np.asarray(alignment.horizontal.point(np.array([13080.0])))[0]
    assert np.max(np.abs(middle - kernel)) <= 1e-9
    heading = float(alignment.horizontal.heading(np.array([13080.0]))[0])
    across = transform.to_model(tick.points[1]) - transform.to_model(tick.points[0])
    assert abs(float(across @ np.array([math.cos(heading), math.sin(heading)]))) <= 1e-9
    style = neutral_style()
    assert math.isclose(float(np.hypot(*(tick.points[1] - tick.points[0]))), style.chainage.major_tick_mm)


def test_minor_ticks_are_shorter_and_carry_no_label(scene):
    _alignment, _view, _viewport, _transform, annotation = scene
    style = neutral_style()
    labelled = {request.key for request in annotation.label_requests}
    for item in annotation.paper_items:
        length = float(np.hypot(*(item.points[1] - item.points[0])))
        if item.key in labelled:
            assert length > style.chainage.minor_tick_mm
        else:
            assert math.isclose(length, style.chainage.minor_tick_mm)


def test_a_composed_plan_sheet_places_chainage_labels_with_the_displayed_values(scene):
    _alignment, view, viewport, _transform, _annotation = scene
    composed = compose(view, one_sheet((viewport,)))
    formats = neutral_style().number_formats
    placed = [t for t in placed_labels(composed) if t.key.startswith("chainage:")]
    assert len(placed) >= 3
    for text in placed:
        station = _station_of(text.key)
        if not math.isclose(station, BREAK.station, abs_tol=1e-6):
            assert text.text == format_chainage(displayed_station((BREAK,), station), formats)
    assert transform_of(composed, "v1").scale_n == 1000


def test_a_world_box_viewport_has_no_chainage():
    _design, evaluation = bend_design()
    from coypu_drafting.model import WorldBox

    view = AnnotationView([plan_track(evaluation)])
    viewport = plan_vp(target=WorldBox(1000.0, 1900.0, 1400.0, 2100.0), orientation="north_up")
    composed = compose(view, one_sheet((viewport,)))
    assert not [
        item for item in composed.paper_items if (getattr(item, "key", None) or "").startswith("chainage:")
    ]


def test_a_chainage_label_with_no_room_beside_its_tick_stands_farther_out_with_a_leader(scene):
    """T-305: with both near places taken the label moves out along its tick, and a leader joins the two."""
    _alignment, _view, _viewport, transform, annotation = scene
    request = min(annotation.label_requests, key=lambda item: math.dist(item.anchor, (280.0, 310.0)))
    assert [candidate.leader for candidate in request.candidates] == [False, False, True, True]
    tick = next(item for item in annotation.paper_items if item.key == request.key).points
    along = (tick[1] - tick[0]) / np.hypot(*(tick[1] - tick[0]))
    frames = {"v1": transform.frame}

    def placed(obstacles):
        return place_labels(
            [request], obstacles, frames, metrics(), neutral_style(), protected={"v1": [tick]}
        )

    free = placed([])
    assert len(free.texts) == 1 and free.leaders == ()
    across = np.array([-along[1], along[0]])
    left, right = np.array(request.anchor), 2.0 * tick.mean(axis=0) - np.array(request.anchor)
    # a line across the axis' normal, 2 mm beyond each end of the tick, on both near places
    walls = [
        end + way * 2.0 * along + np.outer((-3.0, -1.0), across) for end, way in ((left, 1), (right, -1))
    ]
    walls += [w + np.outer((1.0, 1.0), 4.0 * across) for w in walls]
    moved = placed(walls)
    assert len(moved.texts) == 1 and moved.unplaced == ()
    assert len(moved.leaders) == 1 and moved.leaders[0][2] == request.key
    start, corner, _key = moved.leaders[0]
    assert min(math.dist(start, left), math.dist(start, right)) <= 1e-6
    assert math.dist(corner, start) > FAR_MM - 1.0
    assert math.dist(moved.texts[0].anchor, free.texts[0].anchor) > 5.0
