"""T-217 criterion 7: a profile across sheets. A 3 km profile on two sheets of a set gives each end the note
with the other sheet's number; with equal datums the design lines meet at the shared station, and with
different datums each sheet labels its own."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_drafting.formats import style_label
from coypu_drafting.view import SetLayout, SheetInfo, ViewportInfo
from coypu_drafting.views.profile import profile_neighbours
from drafting_support import sheet
from profile_support import (
    TRACK,
    ProfileView,
    compose,
    label_text,
    model_paths,
    neutral_style,
    profile_design,
    profile_vp,
    texts,
)

SHARED = 1500.0
NH, NV = 2000, 200
EXAGGERATION = NH / NV
RECT = (20.0, 145.0, 811.0, 439.0)


def _label(key: str, values: dict) -> str:
    style = neutral_style()
    return style_label(style.labels, key, values, style.number_formats)


def _sheets(first_options=None, second_options=None, *, other_alignment: bool = False):
    first = sheet(
        sheet_id="s1",
        number=11,
        viewports=(
            profile_vp(s_from=0.0, s_to=SHARED, scale_n=NH, vertical_n=NV, rect=RECT, options=first_options),
        ),
    )
    second = sheet(
        sheet_id="s2",
        number=12,
        viewports=(
            profile_vp(
                s_from=SHARED,
                s_to=3000.0,
                scale_n=NH,
                vertical_n=NV,
                rect=RECT,
                options=second_options,
                track_id="elsewhere" if other_alignment else TRACK,
            ),
        ),
    )
    return first, second


@pytest.fixture(scope="module")
def evaluation():
    return profile_design()[1]


def test_two_sheets_of_a_3_km_profile_name_each_other_at_their_shared_end(evaluation):
    first, second = _sheets()
    view = ProfileView(evaluation, sheets=(first, second))
    one, two = compose(view, first), compose(view, second)
    assert label_text(one, "continued_to:p1") == _label("label.continued_to", {"sheet": "12"})
    assert label_text(two, "continued_from:p1") == _label("label.continued_from", {"sheet": "11"})
    assert label_text(one, "continued_from:p1") is None and label_text(two, "continued_to:p1") is None
    for composed in (one, two):
        assert "drawing.viewport_overflow" not in [issue.key for issue in composed.issues]


def test_the_notes_sit_inside_the_profile_area_at_their_ends(evaluation):
    first, second = _sheets()
    view = ProfileView(evaluation, sheets=(first, second))
    one, two = compose(view, first), compose(view, second)
    (note,) = texts(one, "continued_to:p1")
    x, y, width, height = one.viewports[0].frame.rect
    assert x < note.anchor[0] <= x + width and y < note.anchor[1] <= y + height
    assert note.justify == "tr"
    (note,) = texts(two, "continued_from:p1")
    assert note.justify == "tl" and note.anchor[0] < x + width / 2.0


def test_with_equal_datums_the_design_lines_meet_at_the_shared_station(evaluation):
    first, second = _sheets({"datum_m": 190}, {"datum_m": 190})
    view = ProfileView(evaluation, sheets=(first, second))
    (one,) = model_paths(compose(view, first), "profile.design")
    (two,) = model_paths(compose(view, second), "profile.design")
    end = (one.points[-1, 0] + 0.0, one.points[-1, 1] / EXAGGERATION + 190.0)
    start = (two.points[0, 0] + SHARED, two.points[0, 1] / EXAGGERATION + 190.0)
    assert abs(end[0] - SHARED) <= 1e-9 and abs(start[0] - SHARED) <= 1e-9
    assert abs(end[1] - start[1]) <= 1e-9
    true = float(evaluation.alignment.vertical.elevation(np.array([SHARED]))[0])
    assert abs(end[1] - true) <= 1e-9


def test_with_different_datums_each_sheet_labels_its_own(evaluation):
    first, second = _sheets({"datum_m": 190}, {"datum_m": 185})
    view = ProfileView(evaluation, sheets=(first, second))
    one, two = compose(view, first), compose(view, second)
    assert label_text(one, "datum:p1") == _label("label.datum", {"datum": 190.0})
    assert label_text(two, "datum:p1") == _label("label.datum", {"datum": 185.0})
    (a,) = model_paths(one, "profile.design")
    (b,) = model_paths(two, "profile.design")
    assert abs((a.points[-1, 1] / EXAGGERATION + 190.0) - (b.points[0, 1] / EXAGGERATION + 185.0)) <= 1e-9
    assert abs(b.points[0, 1] - a.points[-1, 1] - 5.0 * EXAGGERATION) <= 1e-9


def test_automatic_datums_are_each_sheets_own(evaluation):
    first, second = _sheets()
    view = ProfileView(evaluation, sheets=(first, second))
    for item, s_from in ((first, 0.0), (second, SHARED)):
        composed = compose(view, item)
        (line,) = model_paths(composed, "profile.design")
        height = float(evaluation.alignment.vertical.elevation(np.array([s_from]))[0])
        datum = height - line.points[0, 1] / EXAGGERATION
        assert abs(datum - round(datum)) <= 1e-9
        assert label_text(composed, "datum:p1") == _label("label.datum", {"datum": round(datum)})


def test_a_profile_on_another_alignment_is_no_continuation(evaluation):
    first, second = _sheets(other_alignment=True)
    view = ProfileView(evaluation, sheets=(first, second))
    one = compose(view, first)
    assert label_text(one, "continued_to:p1") is None


def test_neighbours_are_the_first_profiles_in_set_order_that_end_and_start_at_the_range():
    def info(sheet_id: str, number: int, kind: str, alignment: str, span: tuple[float, float]) -> SheetInfo:
        return SheetInfo(sheet_id, number, sheet_id, number, (ViewportInfo("v", kind, alignment, span),))

    layout = SetLayout(
        sheet_set_id="set1",
        name="Set",
        fields={},
        sheets=(
            info("a", 1, "plan", "x", (0.0, 1000.0)),
            info("b", 2, "profile", "y", (0.0, 1000.0)),
            info("c", 3, "profile", "x", (0.0, 1000.0)),
            info("d", 4, "profile", "x", (1000.0, 2000.0)),
            info("e", 5, "profile", "x", (2000.0, 3000.0)),
            info("f", 6, "profile", "x", (0.0, 1000.0)),
        ),
    )
    before, after = profile_neighbours(layout, "d", "x", 1000.0, 2000.0)
    assert before is not None and before.id == "c"
    assert after is not None and after.id == "e"
    assert profile_neighbours(layout, "c", "x", 0.0, 1000.0)[0] is None
