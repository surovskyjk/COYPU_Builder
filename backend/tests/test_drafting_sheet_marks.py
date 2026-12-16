"""T-216 B, the north arrow and the scale bar (contract B12; criterion 14)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from annotation_support import AnnotationView, bend_design, compose, one_sheet, plan_track, plan_vp
from coypu_drafting.annotate.sheet_marks import bar_length
from coypu_drafting.model import Angle, Path, Symbol, Text
from drafting_support import legend_viewport


def _largest_by_search(width_mm: float, scale_n: int) -> float:
    values = [m * 10.0**k for k in range(-3, 8) for m in (1.0, 2.0, 5.0)]
    return max(v for v in values if v * 1000.0 / scale_n <= width_mm + 1e-9)


@pytest.mark.parametrize(
    ("width_mm", "scale_n"),
    [
        (60.0, 1000),
        (60.0, 500),
        (60.0, 200),
        (60.0, 2000),
        (60.0, 5000),
        (45.0, 1000),
        (100.0, 250),
        (7.0, 50000),
    ],
)
def test_the_bar_length_is_the_largest_of_1_2_5_times_a_power_of_ten_that_fits(width_mm, scale_n):
    length = bar_length(width_mm, scale_n)
    assert length == _largest_by_search(width_mm, scale_n)
    assert length * 1000.0 / scale_n <= width_mm + 1e-9


def _sheet_with(*viewports, view=None):
    if view is None:
        _design, evaluation = bend_design()
        view = AnnotationView([plan_track(evaluation)])
    return view, compose(view, one_sheet(tuple(viewports)))


def _bar(composed) -> list[Path]:
    return [
        item
        for item in composed.paper_items
        if isinstance(item, Path) and (item.key or "").startswith("scale_bar:")
    ]


@pytest.mark.parametrize(
    ("scale_n", "expected_m", "segments"), [(1000, 50.0, 5), (500, 20.0, 4), (2000, 100.0, 5)]
)
def test_the_scale_bar_is_l_1000_over_n_long_in_alternately_filled_segments(scale_n, expected_m, segments):
    _view, composed = _sheet_with(
        plan_vp(scale_n=scale_n, s_from=100.0, s_to=300.0, rect=(100.0, 160.0, 600.0, 400.0))
    )
    bar = _bar(composed)
    assert len(bar) == segments
    points = np.concatenate([item.points for item in bar])
    assert abs(float(points[:, 0].max() - points[:, 0].min()) - expected_m * 1000.0 / scale_n) <= 1e-9
    assert [item.fill is not None for item in bar] == [index % 2 == 0 for index in range(segments)]
    texts = {
        item.key: item.text
        for item in composed.paper_items
        if isinstance(item, Text) and (item.key or "").startswith("scale_bar:")
    }
    assert texts["scale_bar:scale"] == f"1:{scale_n}"
    assert texts["scale_bar:value:0"] == "0"
    assert texts["scale_bar:value:2"] == f"{expected_m:g} m"


def test_the_north_arrow_in_the_slot_turns_by_the_first_plan_viewports_theta():
    _view, composed = _sheet_with(plan_vp(s_from=100.0, s_to=900.0))
    frame = composed.viewports[0].frame
    assert abs(frame.rotation_rad) > 1e-3, "an along_alignment plan on the bend is turned"
    arrows = [
        item for item in composed.paper_items if isinstance(item, Symbol) and item.name == "north_arrow"
    ]
    assert [arrow.key for arrow in arrows] == ["north_arrow"]
    assert abs(arrows[0].rotation_rad - frame.rotation_rad) <= 1e-12
    x, y, size = 30.0, 540.0, 15.0
    assert arrows[0].at == (x + size / 2.0, y + size / 2.0)


def test_a_plan_viewport_with_another_theta_gets_its_own_corner_arrow_and_one_with_the_same_theta_none():
    first = plan_vp("v1", orientation=Angle(0.0), rect=(30.0, 160.0, 380.0, 400.0), s_from=100.0, s_to=400.0)
    turned = plan_vp(
        "v2", orientation=Angle(30.0), rect=(420.0, 160.0, 380.0, 190.0), s_from=100.0, s_to=300.0
    )
    same = plan_vp("v3", orientation=Angle(0.0), rect=(420.0, 370.0, 380.0, 190.0), s_from=300.0, s_to=500.0)
    _view, composed = _sheet_with(first, turned, same)
    arrows = {
        item.key: item
        for item in composed.paper_items
        if isinstance(item, Symbol) and item.name == "north_arrow"
    }
    assert set(arrows) == {"north_arrow", "north_arrow:v2"}
    assert abs(arrows["north_arrow:v2"].rotation_rad - math.radians(30.0)) <= 1e-12
    x, y, width, height = turned.rect
    cx, cy = arrows["north_arrow:v2"].at
    assert x + width - 14.0 - 1e-9 <= cx <= x + width and y + height - 14.0 - 1e-9 <= cy <= y + height


def test_a_sheet_without_a_plan_viewport_has_no_north_arrow_and_no_scale_bar():
    _view, composed = _sheet_with(legend_viewport())
    assert not [
        item
        for item in composed.paper_items
        if (getattr(item, "key", None) or "").startswith(("north_arrow", "scale_bar"))
    ]


def test_the_sheet_marks_are_obstacles_for_the_labels():
    _view, composed = _sheet_with(plan_vp(s_from=100.0, s_to=900.0))
    from annotation_support import placed_labels, sat_overlap
    from coypu_drafting.text import text_box
    from drafting_support import metrics

    marks = [np.array(item.points) for item in _bar(composed)]
    for label in placed_labels(composed):
        box = np.array(text_box(label, metrics()))
        assert not any(sat_overlap(box, mark) for mark in marks)
