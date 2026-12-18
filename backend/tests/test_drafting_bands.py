"""T-217 criterion 4: the band rows under a profile. Every value equals the `alignment.bands` row at its
station in the style's format, every station text lies on its station's x, no two band texts overlap, and
every text left out is in `unplaced`. The horizontal and cant diagrams, the gradient cells and the titles are
checked here too."""

from __future__ import annotations

import math

import numpy as np
import pytest

from coypu_design.alignment.alignment_design import ChainageBreak
from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.formats import style_label
from coypu_drafting.model import Path, Text
from coypu_drafting.text import text_box
from coypu_drafting.views.bands import STEP_SHARE, difference
from drafting_support import metrics
from profile_support import (
    RECT,
    TRACK,
    ProfileView,
    compose_one,
    holed_ground,
    neutral_style,
    profile_design,
    profile_vp,
    texts,
)

ROWS = ("stations", "horizontal", "cant", "gradient", "ground", "design", "difference")


def _label(key: str, values: dict) -> str:
    style = neutral_style()
    return style_label(style.labels, key, values, style.number_formats)


def _row_rects() -> dict[str, tuple[float, float, float, float]]:
    """The band rows of a viewport at RECT in the default order, from the top, under the 40 mm header."""
    heights = neutral_style().profile.band_heights_mm
    x, y, width, _height = RECT
    top = y + sum(heights[row] for row in ROWS)
    out = {}
    for row in ROWS:
        top -= heights[row]
        out[row] = (x + 40.0, top, width - 40.0, heights[row])
    return out


def _band_texts(composed, row: str) -> dict[int, Text]:
    """A row's value texts by their station in millimetres (titles and diagram texts keyed otherwise)."""
    out: dict[int, Text] = {}
    for text in texts(composed, f"band:{row}:"):
        tail = (text.key or "").split(":")[2]
        if tail.lstrip("-").isdigit() and (text.key or "").count(":") == 2:
            out[int(tail)] = text
    return out


def _x(composed, station: float, s_from: float) -> float:
    frame = composed.viewports[0].frame
    return frame.rect[0] + (station - s_from) * 1000.0 / frame.scale_n


def _compose(evaluation, s_from=0.0, s_to=700.0, **kwargs):
    view = ProfileView(evaluation, **kwargs)
    composed = compose_one(view, profile_vp(s_from=s_from, s_to=s_to))
    bands = view.profile_bands(TRACK, max(s_from, 0.0), s_to)
    return composed, bands


@pytest.fixture(scope="module")
def broken():
    """The synthetic design with a chainage break at 250 m (displayed 250 → 1230)."""
    return profile_design(breaks=(ChainageBreak(250.0, 250.0, 1230.0),))[1]


def test_every_station_text_is_the_displayed_chainage_of_its_tick_on_its_stations_x(broken):
    composed, bands = _compose(broken, 0.0, 700.0)
    found = _band_texts(composed, "stations")
    breaks = broken.design.chainage_breaks
    unplaced = {item.key for item in composed.unplaced}
    assert len(found) >= 8
    for tick in bands.ticks:
        key = round(tick.station * 1000.0)
        if key not in found:
            assert f"band:stations:{key}" in unplaced
            continue
        text = found[key]
        assert text.text == _label("band.station", {"station": displayed_station(breaks, tick.station)})
        assert abs(text.anchor[0] - _x(composed, tick.station, 0.0)) <= 1e-9
        assert abs(text.rotation_rad - math.pi / 2.0) <= 1e-12 and text.justify == "ml"
    assert found[400000].text == "km 1.380"


def test_the_design_and_ground_rows_are_the_tick_heights_and_the_difference_is_design_minus_ground():
    evaluation = profile_design()[1]
    composed, bands = _compose(evaluation, 0.0, 700.0)
    design, ground, diff = (_band_texts(composed, row) for row in ("design", "ground", "difference"))
    nonzero = 0
    for tick in bands.ticks:
        key = round(tick.station * 1000.0)
        assert tick.ground_height is not None
        assert design[key].text == _label("band.height", {"height": tick.design_height})
        assert ground[key].text == _label("band.height", {"height": tick.ground_height})
        value = tick.design_height - tick.ground_height
        assert diff[key].text == _label("band.difference", {"difference": value})
        nonzero += abs(value) > 0.05
        for row in (design, ground, diff):
            assert abs(row[key].anchor[0] - _x(composed, tick.station, 0.0)) <= 1e-9
    assert nonzero >= 5
    assert difference(201.0, 199.5) == 1.5 and difference(201.0, None) is None


def test_the_difference_is_blank_where_there_is_no_ground():
    evaluation = profile_design()[1]
    composed, bands = _compose(evaluation, 600.0, 900.0, heights=holed_ground)
    diff, ground = _band_texts(composed, "difference"), _band_texts(composed, "ground")
    blank = [tick for tick in bands.ticks if tick.ground_height is None]
    assert blank
    unplaced = {item.key for item in composed.unplaced}
    for tick in blank:
        key = round(tick.station * 1000.0)
        assert key not in diff and key not in ground
        assert f"band:difference:{key}" not in unplaced


def _boxes(composed) -> list[tuple[str, np.ndarray]]:
    return [
        (text.key or "", np.array(text_box(text, metrics()), dtype=np.float64))
        for text in texts(composed, "band:")
        if not (text.key or "").endswith(":title")
    ]


def _overlap(first: np.ndarray, second: np.ndarray) -> bool:
    low = np.maximum(first.min(axis=0), second.min(axis=0))
    high = np.minimum(first.max(axis=0), second.max(axis=0))
    return bool(np.all(high - low > 1e-9))


@pytest.mark.parametrize("scale_n", [1000, 5000, 20000])
def test_no_two_band_texts_overlap_and_every_text_left_out_is_unplaced(scale_n):
    evaluation = profile_design()[1]
    view = ProfileView(evaluation)
    s_to = 3000.0 if scale_n > 1000 else 700.0
    composed = compose_one(view, profile_vp(s_from=0.0, s_to=s_to, scale_n=scale_n, vertical_n=scale_n // 10))
    boxes = _boxes(composed)
    assert boxes
    for index, (key, box) in enumerate(boxes):
        for other_key, other in boxes[index + 1 :]:
            assert not _overlap(box, other), (key, other_key)
    rects = _row_rects()
    for key, box in boxes:
        x, y, width, height = rects[key.split(":")[1]]
        assert box[:, 1].min() >= y - 1e-9 and box[:, 1].max() <= y + height + 1e-9, key
    bands = view.profile_bands(TRACK, 0.0, min(s_to, float(evaluation.alignment.station_end)))
    unplaced = {item.key for item in composed.unplaced}
    for row in ("stations", "design", "ground", "difference"):
        found = _band_texts(composed, row)
        for tick in bands.ticks:
            key = round(tick.station * 1000.0)
            assert key in found or f"band:{row}:{key}" in unplaced, (row, key)
    if scale_n == 20000:
        assert any(key.startswith("band:stations:") for key in unplaced)
        assert any(key.startswith("band:horizontal:") for key in unplaced)


def test_kept_station_texts_are_at_least_their_height_plus_half_a_millimetre_apart():
    evaluation = profile_design()[1]
    composed = compose_one(ProfileView(evaluation), profile_vp(s_from=0.0, s_to=3000.0, scale_n=10000))
    style, font = neutral_style(), metrics()
    role = style.text_roles["label"]
    face = font.faces[role.face]
    least = role.height_mm * (1.0 + (-face.descender) / face.cap_height) + 0.5
    xs = sorted(text.anchor[0] for text in _band_texts(composed, "stations").values())
    assert len(xs) >= 10 and min(np.diff(xs)) >= least - 1e-9
    assert any(key.startswith("band:stations:") for key in {item.key for item in composed.unplaced})


def _diagram(composed, row: str, s_from: float) -> np.ndarray:
    key = f"band:{row}:{round(s_from * 1000.0)}:diagram"
    (path,) = [item for item in composed.paper_items if isinstance(item, Path) and item.key == key]
    return path.points


def _level(points: np.ndarray, x: float) -> float:
    return float(np.interp(x, points[:, 0], points[:, 1]))


@pytest.mark.parametrize(("deflection", "sign"), [(-20.0, 1.0), (20.0, -1.0)])
def test_the_curvature_diagram_steps_up_for_a_right_curve_and_down_for_a_left_one(deflection, sign):
    evaluation = profile_design(deflection_deg=deflection)[1]
    composed, bands = _compose(evaluation, 1000.0, 1760.0)
    points = _diagram(composed, "horizontal", 1000.0)
    x, y, _width, height = _row_rects()["horizontal"]
    middle, step = y + height / 2.0, STEP_SHARE * height
    rows = {row.kind: row for row in bands.horizontal}
    arc = rows["arc"]
    assert arc.direction == ("right" if sign > 0 else "left")
    entry = next(row for row in bands.horizontal if row.kind == "clothoid")

    def at(station: float) -> float:
        return _level(points, _x(composed, station, 1000.0))

    assert abs(at(entry.s0) - middle) <= 1e-9
    assert abs(at(arc.s0) - (middle + sign * step)) <= 1e-9
    assert abs(at((arc.s0 + min(arc.s1, 1760.0)) / 2.0) - (middle + sign * step)) <= 1e-9
    assert abs(at((entry.s0 + entry.s1) / 2.0) - (middle + sign * step / 2.0)) <= 1e-9
    assert abs(at(1000.0) - middle) <= 1e-9
    by_key = {text.key: text.text for text in texts(composed, "band:horizontal:")}
    assert by_key[f"band:horizontal:{round(arc.s0 * 1000.0)}"] == _label("band.radius", {"radius": 1000.0})
    assert by_key[f"band:horizontal:{round(entry.s0 * 1000.0)}"] == _label(
        "band.clothoid", {"a": math.sqrt(1000.0 * 80.0)}
    )


def test_the_cant_diagram_peaks_at_035_of_the_row_and_writes_d_on_the_plateau():
    evaluation = profile_design(cant_mm=120.0)[1]
    composed, bands = _compose(evaluation, 1000.0, 1760.0)
    points = _diagram(composed, "cant", 1000.0)
    x, y, _width, height = _row_rects()["cant"]
    middle = y + height / 2.0
    assert abs(points[:, 1].max() - (middle + STEP_SHARE * height)) <= 1e-9
    plateau = next(row for row in bands.cant if row.d0_mm == row.d1_mm and row.d0_mm > 0)
    assert abs(_level(points, _x(composed, plateau.s0 + 1.0, 1000.0)) - points[:, 1].max()) <= 1e-9
    (text,) = [text for text in texts(composed, "band:cant:") if not text.key.endswith(":title")]
    assert text.key == f"band:cant:{round(plateau.s0 * 1000.0)}" and text.text == _label(
        "band.cant", {"cant": 120}
    )


def test_gradient_cells_hold_the_grades_lengths_and_curve_radii_separated_at_their_bounds():
    evaluation = profile_design()[1]
    composed, bands = _compose(evaluation, 0.0, 700.0)
    found = {text.key: text.text for text in texts(composed, "band:gradient:")}
    bounds = {
        round(float(item.points[0, 0]), 9)
        for item in composed.paper_items
        if isinstance(item, Path) and (item.key or "").endswith(":bound")
    }
    for row in bands.vertical:
        key = f"band:gradient:{round(row.s0 * 1000.0)}"
        if row.kind == "grade":
            assert found[f"{key}:0"] == _label("band.grade", {"grade": row.grade_permille})
            assert found[f"{key}:1"] == _label("band.grade_length", {"length": row.s1 - row.s0})
        else:
            assert found[f"{key}:0"] == _label("band.curve", {"radius": row.radius})
        for station in (row.s0, min(row.s1, 700.0)):
            assert round(_x(composed, station, 0.0), 9) in bounds
    assert found["band:gradient:0:0"] == "+10.0 ‰"


def test_every_row_has_its_title_in_the_header():
    evaluation = profile_design()[1]
    composed, _bands = _compose(evaluation)
    for row in ROWS:
        (title,) = texts(composed, f"band:{row}:title")
        assert title.text == _label(f"band.{row}.title", {})
        assert title.anchor[0] < RECT[0] + 40.0
