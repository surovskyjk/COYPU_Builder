"""Sheets to drawing standards (T-258): a notes viewport wraps its paragraphs and lists and reports what it
cuts (criterion 1); a double-track ballasted section hatches its ballast, its formation layer and its cut and
fill with distinct patterns of several line families (criterion 3); the ISO 5457 furniture of A1 and A4
landscape sheets at the positions of contract 4 (criterion 4); the ISO 7200 title block's captions, its
mandatory fields and the missing approver, in English and Czech (criterion 5); and the lettering, pens, dashes
and scales on their series (criterion 6)."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from coypu_design.sections.evaluate import CorridorDesign
from coypu_drafting.compose import compose_sheet, scale_issues
from coypu_drafting.definitions import load_drawing_style
from coypu_drafting.hatch import hatch_lines
from coypu_drafting.model import (
    PEN_WIDTHS_MM,
    TEXT_HEIGHTS_MM,
    Angle,
    ComposedSheet,
    HatchPattern,
    NoTarget,
    Path,
    Stations,
    Text,
    Viewport,
)
from coypu_drafting.notes import LINE_FACTOR, MAX_NOTE_CHARS, PAD_MM, PARAGRAPH_GAP
from coypu_drafting.text import FittedText, fit_text, text_width
from coypu_drafting.titleblock import CAPTION_BAND_MM
from coypu_io_drawings.catalogue import builtin_definitions, read_catalogue
from drafting_support import StubView, definitions, metrics, sheet, titled
from test_drafting_cross_sections import TRACK, SectionView, track_of
from test_drafting_point_table import _parallel
from test_section_daylight_sides import LEGACY
from test_sections import builtin, load, straight, whole

PAPER_MM = 0.01
NOTE_RECT = (40.0, 40.0, 120.0, 160.0)
NOTES = (
    "General notes for the synthetic stretch. Every value on this sheet is an example.\n"
    "\n"
    "The levels are in metres above the datum and the stations are absolute metres along the design, "
    "read from its start.\n"
    "\n"
    "- Dimensions in metres unless stated otherwise.\n"
    "- Read with the profile and the cross-sections of the same stretch.\n"
    "1. A numbered item that runs over more than one line, so its second line hangs under its text."
)


def _notes_viewport(text: str, rect: tuple[float, float, float, float] = NOTE_RECT) -> Viewport:
    return Viewport(
        id="v1",
        kind="notes",
        rect=rect,
        scale_n=1,
        vertical_n=None,
        target=NoTarget(),
        orientation=Angle(0.0),
        options={"text": text},
    )


def _notes_sheet(text: str, rect: tuple[float, float, float, float] = NOTE_RECT, **kw) -> ComposedSheet:
    record = titled(sheet(viewports=(_notes_viewport(text, rect),), **kw))
    return compose_sheet(StubView(), record, definitions(), metrics())


def _note_texts(composed: ComposedSheet) -> list[Text]:
    return [item for item in composed.paper_items if isinstance(item, Text) and item.layer == "notes"]


# --- criterion 1: notes -------------------------------------------------------------------------------------


def test_a_notes_viewport_wraps_its_paragraphs_and_its_list_to_its_width():
    composed = _notes_sheet(NOTES)
    assert not [issue for issue in composed.issues if issue.key.startswith("drawing.notes")]
    texts = _note_texts(composed)
    style = definitions().style(definitions().builtin["neutral"])
    role = style.text_roles["note"]
    x, y, width, height = NOTE_RECT
    for text in texts:
        assert text.role == "note" and text.height_mm == pytest.approx(role.height_mm)
        assert text.justify == "bl"
        left = text.label_anchor[0] if text.label_anchor else text.anchor[0]
        assert left >= x + PAD_MM - 1e-9
        assert left + text_width(metrics(), text.text, text.height_mm, text.face) <= x + width - PAD_MM + 1e-9
        assert y + PAD_MM - 1e-9 <= text.anchor[1] <= y + height
    # Every word is drawn once, in order: the markers apart, nothing is lost or repeated.
    markers = {"-", "1."}
    words = [word for text in texts for word in text.text.split() if text.text not in markers]
    assert words == [word for word in NOTES.split() if word not in markers]
    # The list: each marker at the left, its text at one indent, a wrapped line under its text.
    dash = [text for text in texts if text.text == "-"]
    number = [text for text in texts if text.text == "1."]
    assert len(dash) == 2 and len(number) == 1
    assert all(text.anchor[0] == pytest.approx(x + PAD_MM) for text in (*dash, *number))
    pitch = LINE_FACTOR * role.height_mm
    rows = sorted({round(text.anchor[1], 9) for text in texts}, reverse=True)
    gaps = np.round(-np.diff(rows), 9)
    # Lines a pitch apart, and two paragraph breaks half a line more.
    assert set(gaps.tolist()) == {round(pitch, 9), round((1.0 + PARAGRAPH_GAP) * pitch, 9)}
    assert list(gaps).count(round((1.0 + PARAGRAPH_GAP) * pitch, 9)) == 2
    item_lines = [text for text in texts if text.anchor[1] < number[0].anchor[1] + 1e-9 and text.text != "1."]
    assert len(item_lines) >= 2
    indents = {round(text.anchor[0], 9) for text in item_lines}
    assert len(indents) == 1 and indents.pop() > x + PAD_MM


def test_a_note_that_overflows_its_viewport_reports_the_lines_it_cuts():
    whole_note = _note_texts(_notes_sheet(NOTES))
    lines = len({round(text.anchor[1], 9) for text in whole_note})
    short = (NOTE_RECT[0], NOTE_RECT[1], NOTE_RECT[2], 30.0)
    composed = _notes_sheet(NOTES, short)
    (overflow,) = [issue for issue in composed.issues if issue.key == "drawing.notes_overflow"]
    shown = len({round(text.anchor[1], 9) for text in _note_texts(composed)})
    assert 0 < shown < lines
    assert overflow.args == {"lines": lines - shown}
    assert overflow.viewport_id == "v1"
    assert all(text.anchor[1] >= short[1] + PAD_MM - 1e-9 for text in _note_texts(composed))


def test_a_note_over_four_thousand_characters_is_cut_there_and_reported():
    composed = _notes_sheet("word " * 900, (40.0, 40.0, 700.0, 500.0))
    keys = [issue.key for issue in composed.issues]
    assert "drawing.notes_too_long" in keys
    (too_long,) = [issue for issue in composed.issues if issue.key == "drawing.notes_too_long"]
    assert too_long.args == {"chars": 4500, "limit": MAX_NOTE_CHARS}


# --- criterion 3: hatches by content ------------------------------------------------------------------------


def _ground(e, n):
    """Low on the first half (fill), high on the second (cut)."""
    e = np.asarray(e, dtype=np.float64)
    return np.where(e < 500.0, 197.0, 202.0), np.zeros(e.shape, dtype=np.int16)


def _raised_double():
    """The double section with its ballast 0.15 m and more above the formation, as it was before T-303: the
    gap is drawn as the formation layer."""
    path = LEGACY / "heavy_rail_ballasted_double.yaml"
    return load(path.read_bytes().decode("utf-8"), source=path.name)


def _double_sections(section=None) -> ComposedSheet:
    alignment = straight(1000.0, 200.0)
    region = whole(alignment, section or _raised_double(), bindings={"other_track": "other"})
    design = CorridorDesign(alignment, (region,), targets={"other": _parallel(4.0)}, heights=_ground)
    viewport = Viewport(
        id="v1",
        kind="cross_section",
        rect=(20.0, 150.0, 800.0, 420.0),
        scale_n=100,
        vertical_n=None,
        target=Stations(TRACK, (300.0, 700.0)),
        orientation="along_alignment",
        options={"side_m": "14,14"},
    )
    record = titled(sheet(viewports=(viewport,)))
    return compose_sheet(SectionView(track_of(design)), record, definitions(), metrics())


def _hatched(composed: ComposedSheet) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for item in composed.viewports[0].model_items:
        if isinstance(item, Path) and item.fill is not None and item.fill.hatch is not None:
            found.setdefault(item.fill.hatch.name, set()).add((item.key or "").split(":")[0])
    return found


def test_a_double_track_section_hatches_ballast_formation_and_earthworks_each_its_own_way():
    hatched = _hatched(_double_sections())
    assert hatched["ballast"] == {"xsec.area.ballast", "xsec.area.ballast_2"}
    assert hatched["gravel"] == {"xsec.area.formation_layer"}
    assert hatched["cut"] == {"xsec.cut"}
    assert hatched["fill"] == {"xsec.fill"}
    style = definitions().style(definitions().builtin["neutral"])
    patterns = [style.hatches[name] for name in ("ballast", "gravel", "cut", "fill")]
    assert len({pattern.families for pattern in patterns}) == len(patterns)
    assert len(style.hatches["ballast"].families) >= 2


def test_ballast_that_lies_on_the_formation_leaves_no_formation_layer():
    hatched = _hatched(_double_sections(builtin("heavy_rail_ballasted_double")))
    assert hatched["ballast"] == {"xsec.area.ballast", "xsec.area.ballast_2"}
    assert "gravel" not in hatched


def test_the_formation_layer_lies_between_the_tracks_layers_and_the_formation():
    composed = _double_sections()
    rings = [
        item
        for item in composed.viewports[0].model_items
        if isinstance(item, Path) and (item.key or "").startswith("xsec.area.formation_layer")
    ]
    ballast = [
        item
        for item in composed.viewports[0].model_items
        if isinstance(item, Path) and (item.key or "").startswith("xsec.area.ballast")
    ]
    assert len(rings) == 2 and ballast
    for ring in rings:
        assert ring.closed and len(ring.points) >= 4
        x, y = ring.points[:, 0], ring.points[:, 1]
        assert 0.5 * abs(float(np.sum(x * np.roll(y, -1)) - np.sum(np.roll(x, -1) * y))) > 0.0


def test_a_hatch_family_draws_dashed_lines_at_its_angle_spacing_and_offset():
    style = definitions().style(definitions().builtin["neutral"])
    concrete = style.hatches["concrete"]
    assert len(concrete.families) == 2
    square = np.array([[0.0, 0.0], [40.0, 0.0], [40.0, 40.0], [0.0, 40.0]])
    lines = hatch_lines(square, concrete)
    assert len(lines)
    for family in concrete.families:
        theta = np.radians(family.angle_deg)
        direction = np.array([np.cos(theta), np.sin(theta)])
        vectors = lines[:, 1] - lines[:, 0]
        across = np.abs(vectors[:, 0] * direction[1] - vectors[:, 1] * direction[0])
        on = vectors[across <= 1e-9]
        assert len(on), family
        # Dashed: no piece is longer than the family's dash.
        assert np.all(np.hypot(on[:, 0], on[:, 1]) <= family.dashes[0] + 1e-9)
        normal = np.array([-direction[1], direction[0]])
        heights = np.unique(np.round(lines[across <= 1e-9][:, 0] @ normal, 6))
        steps = np.diff(heights)
        assert np.allclose(steps, family.spacing_mm, atol=1e-6)


def test_a_legacy_hatch_is_one_family_of_solid_lines():
    pattern = HatchPattern(name="ground", angle_deg=45.0, spacing_mm=1.5, cross=False, pen=None)
    assert len(pattern.families) == 1
    assert pattern.families[0].angle_deg == 45.0 and pattern.families[0].dashes == ()
    crossed = HatchPattern(name="x", angle_deg=30.0, spacing_mm=2.0, cross=True, pen=None)
    assert [family.angle_deg for family in crossed.families] == [30.0, 120.0]


# --- criterion 4: the furniture -----------------------------------------------------------------------------


def _furniture(template: str) -> dict[str, Path | Text]:
    composed = compose_sheet(StubView(), titled(sheet(template=template)), definitions(), metrics())
    found = {}
    for item in composed.paper_items:
        if isinstance(item, (Path, Text)) and item.layer == "sheet.furniture":
            key = item.key or ""
            found[f"{key}:{item.text}" if isinstance(item, Text) else key] = item
    return found


def _segment(item: Path) -> list[tuple[float, float]]:
    return [(round(float(x), 6), round(float(y), 6)) for x, y in item.points]


def _close(item: Path, *points: tuple[float, float]) -> bool:
    return bool(np.max(np.abs(np.asarray(item.points) - np.asarray(points))) <= PAPER_MM)


@pytest.mark.parametrize(
    ("template", "paper", "frame"),
    [
        ("a1_landscape", (841.0, 594.0), (20.0, 10.0, 831.0, 584.0)),
        ("a4_landscape", (297.0, 210.0), (20.0, 10.0, 287.0, 200.0)),
    ],
)
def test_centring_marks_run_from_the_trimmed_edge_to_five_millimetres_inside_the_frame(
    template, paper, frame
):
    found = _furniture(template)
    width, height = paper
    left, bottom, right, top = frame
    expected = {
        "bottom": ((width / 2, 0.0), (width / 2, bottom + 5.0)),
        "top": ((width / 2, height), (width / 2, top - 5.0)),
        "left": ((0.0, height / 2), (left + 5.0, height / 2)),
        "right": ((width, height / 2), (right - 5.0, height / 2)),
    }
    for side, points in expected.items():
        mark = found[f"furniture:centring:{side}"]
        assert isinstance(mark, Path) and _close(mark, *points), side
        assert mark.pen is not None and mark.pen.width_mm == pytest.approx(0.7)


def _zones(found: dict[str, Path | Text], side: str) -> dict[str, tuple[float, float]]:
    prefix = f"furniture:grid:{side}:"
    return {
        key.rsplit(":", 1)[1]: item.anchor
        for key, item in found.items()
        if isinstance(item, Text) and key.startswith(prefix)
    }


def test_the_a1_grid_reference_numbers_its_columns_from_the_left_and_letters_its_rows_from_the_top():
    found = _furniture("a1_landscape")
    # 841 mm: zones of 50 mm each way from the centre at 420.5, the end zones taking the rest to the frame.
    columns = [20.0, *(70.5 + 50.0 * k for k in range(15)), 831.0]
    rows = [10.0, *(47.0 + 50.0 * k for k in range(11)), 584.0]
    top = _zones(found, "top")
    bottom = _zones(found, "bottom")
    assert sorted(top, key=int) == [str(n) for n in range(1, 17)]
    for n in range(1, 17):
        centre = (columns[n - 1] + columns[n]) / 2
        assert top[str(n)] == pytest.approx((centre, (584.0 + 594.0) / 2), abs=PAPER_MM)
        assert bottom[str(n)] == pytest.approx((centre, 5.0), abs=PAPER_MM)
    letters = "ABCDEFGHJKLM"
    left = _zones(found, "left")
    right = _zones(found, "right")
    assert sorted(left) == sorted(letters)
    for index, letter in enumerate(letters):
        upper, lower = rows[len(rows) - 1 - index], rows[len(rows) - 2 - index]
        assert left[letter] == pytest.approx((10.0, (upper + lower) / 2), abs=PAPER_MM)
        assert right[letter] == pytest.approx(((831.0 + 841.0) / 2, (upper + lower) / 2), abs=PAPER_MM)
    ticks = [key for key in found if key.startswith("furniture:grid:top:") and isinstance(found[key], Path)]
    assert len(ticks) == len(columns) - 2
    tick = found["furniture:grid:top:1"]
    assert isinstance(tick, Path) and _close(tick, (70.5, 584.0), (70.5, 589.0))


def test_the_a4_landscape_grid_reference_and_its_lack_of_folds():
    found = _furniture("a4_landscape")
    columns = [20.0, 48.5, 98.5, 148.5, 198.5, 248.5, 287.0]
    rows = [10.0, 55.0, 105.0, 155.0, 200.0]
    top = _zones(found, "top")
    assert sorted(top, key=int) == [str(n) for n in range(1, 7)]
    for n in range(1, 7):
        assert top[str(n)] == pytest.approx(((columns[n - 1] + columns[n]) / 2, 205.0), abs=PAPER_MM)
    left = _zones(found, "left")
    assert sorted(left) == ["A", "B", "C", "D"]
    for index, letter in enumerate("ABCD"):
        upper, lower = rows[len(rows) - 1 - index], rows[len(rows) - 2 - index]
        assert left[letter] == pytest.approx((10.0, (upper + lower) / 2), abs=PAPER_MM)
    # An A4 sheet is not folded: contract 4's folds are for folding a larger sheet to A4.
    assert not [key for key in found if key.startswith("furniture:fold:")]


def test_an_a1_sheet_has_fold_marks_for_folding_to_a4_with_the_title_block_on_top():
    found = _furniture("a1_landscape")
    folds = {key: item for key, item in found.items() if key.startswith("furniture:fold:")}
    # Vertical folds 210 mm apart from the right edge, while more than the left margin from the left; one
    # horizontal fold 297 mm from the bottom.
    for k, x in enumerate((211.0, 421.0, 631.0), start=1):
        assert _close(folds[f"furniture:fold:x:{k}:bottom"], (x, 0.0), (x, 5.0))
        assert _close(folds[f"furniture:fold:x:{k}:top"], (x, 594.0), (x, 589.0))
    assert _close(folds["furniture:fold:y:1:left"], (0.0, 297.0), (5.0, 297.0))
    assert _close(folds["furniture:fold:y:1:right"], (841.0, 297.0), (836.0, 297.0))
    assert len(folds) == 8


def test_trimming_marks_are_drawn_only_on_an_untrimmed_sheet():
    assert not [key for key in _furniture("a1_landscape") if key.startswith("furniture:trim:")]
    text = read_catalogue("sheet_a1_landscape.yaml").replace(
        "trimming_marks: false, untrimmed: false", "trimming_marks: true, untrimmed: true"
    )
    catalogue = builtin_definitions()
    digest = catalogue.add_builtin("untrimmed", text, is_style=False)
    record = dataclasses.replace(titled(sheet()), template=digest)
    composed = compose_sheet(StubView(), record, catalogue, metrics())
    marks = {
        item.key: item
        for item in composed.paper_items
        if (getattr(item, "key", "") or "").startswith("furniture:trim:")
    }
    assert sorted(marks) == [
        f"furniture:trim:{c}" for c in ("bottom_left", "bottom_right", "top_left", "top_right")
    ]
    assert _close(marks["furniture:trim:bottom_left"], (0.0, 0.0), (10.0, 0.0), (0.0, 10.0))
    assert marks["furniture:trim:bottom_left"].fill is not None


# --- criterion 5: the title block ---------------------------------------------------------------------------


MANDATORY = (
    "legal_owner",
    "sheet.code",
    "sheet.title",
    "approved_by",
    "drawn_by",
    "document_type",
    "sheet.date",
)


def _cell_texts(composed: ComposedSheet, template) -> dict[str, dict[str, Text]]:
    """The title block's texts by the field of the cell they lie in: its `caption` and its `value`."""
    found: dict[str, dict[str, Text]] = {}
    for item in composed.paper_items:
        if not (isinstance(item, Text) and item.layer == "title_block"):
            continue
        x, y = item.anchor
        for cell in template.cells:
            if (
                cell.field
                and cell.x_mm <= x <= cell.x_mm + cell.w_mm
                and cell.y_mm <= y <= cell.y_mm + cell.h_mm
            ):
                found.setdefault(cell.field, {})["caption" if item.role == "caption" else "value"] = item
    return found


@pytest.mark.parametrize(
    ("style", "captions"),
    [
        (
            "neutral",
            {"approved_by": "Approved by", "legal_owner": "Legal owner", "sheet.date": "Date of issue"},
        ),
        ("neutral_cs", {"approved_by": "Schválil", "legal_owner": "Vlastník", "sheet.date": "Datum vydání"}),
    ],
)
def test_each_title_block_cell_draws_its_caption_from_the_style_at_its_top_left(style, captions):
    composed = compose_sheet(StubView(), titled(sheet(style=style)), definitions(), metrics())
    template = definitions().template(definitions().builtin["a1_landscape"])
    texts = _cell_texts(composed, template)
    fields = {cell.field for cell in template.cells if cell.field}
    assert set(MANDATORY) <= fields
    assert {"sheet.revision", "sheet.of", "sheet.language", "sheet.scale"} <= fields
    for field, caption in captions.items():
        text = texts[field]["caption"]
        assert text.text == caption
        assert text.height_mm == pytest.approx(1.8)
        cell = next(cell for cell in template.cells if cell.field == field)
        assert text.justify == "tl"
        assert text.anchor[0] == pytest.approx(cell.x_mm + 1.0)
        assert cell.y_mm + cell.h_mm - 2.0 <= text.anchor[1] <= cell.y_mm + cell.h_mm - 1.0
        # The value lies below the caption's band.
        assert texts[field]["value"].anchor[1] < cell.y_mm + cell.h_mm - CAPTION_BAND_MM
    for field in MANDATORY:
        assert texts[field]["caption"].text and texts[field]["value"].text, field
    assert not [issue for issue in composed.issues if issue.key == "drawing.titleblock_missing"]
    assert texts["approved_by"]["value"].text == "A. Approver"
    assert texts["sheet.language"]["value"].text == ("en" if style == "neutral" else "cs")


def test_a_missing_approver_is_reported_and_the_sheet_still_renders():
    record = titled(sheet())
    fields = {key: value for key, value in record.fields.items() if key != "approved_by"}
    composed = compose_sheet(StubView(), dataclasses.replace(record, fields=fields), definitions(), metrics())
    (missing,) = [issue for issue in composed.issues if issue.key == "drawing.titleblock_missing"]
    assert missing.args == {"field": "approved_by", "label": "Approved by", "set": "Set one"}
    texts = _cell_texts(composed, definitions().template(definitions().builtin["a1_landscape"]))
    assert "value" not in texts["approved_by"] and texts["approved_by"]["caption"].text == "Approved by"
    assert texts["drawn_by"]["value"].text == "D. Drafter"
    assert composed.paper_items


def test_a_sheet_with_no_user_fields_reports_each_mandatory_field_it_lacks():
    composed = compose_sheet(StubView(), sheet(), definitions(), metrics())
    missing = sorted(
        issue.args["field"] for issue in composed.issues if issue.key == "drawing.titleblock_missing"
    )
    assert missing == sorted(set(MANDATORY) - {"sheet.title"})


# --- criterion 6: lettering, lines and scales ---------------------------------------------------------------


def _off_series(composed: ComposedSheet) -> list[tuple[str | None, float]]:
    return [
        (item.key, item.height_mm)
        for item in composed.paper_items
        if isinstance(item, Text) and not any(abs(item.height_mm - h) <= 1e-9 for h in TEXT_HEIGHTS_MM)
    ]


def test_no_composed_text_height_lies_off_the_iso_3098_series():
    for composed in (_double_sections(), _notes_sheet(NOTES), _notes_sheet(NOTES, style="neutral_cs")):
        assert _off_series(composed) == []
    for name in ("neutral", "neutral_cs"):
        style = definitions().style(definitions().builtin[name])
        for role in style.text_roles.values():
            assert any(abs(role.height_mm - h) <= 1e-9 for h in TEXT_HEIGHTS_MM), role
        for pen in style.pens.values():
            assert any(abs(pen.width_mm - w) <= 1e-9 for w in PEN_WIDTHS_MM), pen


def test_fit_text_steps_down_the_series_and_below_it_cuts_or_drops():
    style = definitions().style(definitions().builtin["neutral"])
    value = "A reasonably long synthetic value"
    fitted = fit_text(value, 60.0, "title", style, metrics())
    assert any(abs(fitted.height_mm - h) <= 1e-9 for h in TEXT_HEIGHTS_MM)
    assert fit_text(value, 1000.0, "title", style, metrics()) == FittedText(value, 7.0, False)
    stepped = fit_text(value, text_width(metrics(), value, 5.0, "bold") + 0.01, "title", style, metrics())
    assert stepped == FittedText(value, 5.0, False)
    # Narrower still, the text is cut at the role's smallest height (5 mm), never drawn smaller.
    narrow = fit_text(value, 40.0, "title", style, metrics())
    assert narrow.height_mm == 5.0 and narrow.cut and narrow.text.endswith("\u2026") and not narrow.dropped
    assert fit_text("Short", 100.0, "field", style, metrics(), max_height_mm=1.5).dropped


def test_a_pen_off_the_iso_128_series_loads_on_it_with_a_warning():
    text = read_catalogue("drawing_style_neutral.yaml").replace(
        '  normal: {width_mm: 0.25, colour: "#000000"}', '  normal: {width_mm: 0.3, colour: "#000000"}'
    )
    style = load_drawing_style(text, source="pens.yaml")
    assert style.pens["normal"].width_mm == pytest.approx(0.35)
    (warning,) = [issue for issue in style.warnings if issue.key == "drawing_style.pen_width_snapped"]
    assert warning.args == {"pen": "normal", "width": 0.3, "used": 0.35}
    builtin = definitions().style(definitions().builtin["neutral"])
    assert builtin.warnings == ()


def test_a_dashed_half_millimetre_line_has_six_millimetre_dashes_and_one_and_a_half_millimetre_gaps():
    style = definitions().style(definitions().builtin["neutral"])
    linetype = style.linetype_for("dashed", 0.5)
    assert linetype.dashes == pytest.approx((6.0, -1.5), abs=1e-12)
    assert style.linetype_for("dashed", 0.25).dashes == pytest.approx((3.0, -0.75), abs=1e-12)
    assert style.linetype_for("dash_dot", 0.5).dashes == pytest.approx((12.0, -1.5, 0.25, -1.5), abs=1e-12)


@pytest.mark.parametrize(("scale_n", "warned"), [(250, True), (200, False), (500, False), (1250, True)])
def test_a_scale_off_the_iso_5455_series_is_a_warning_never_a_refusal(scale_n, warned):
    viewport = dataclasses.replace(_notes_viewport("x"), kind="cross_section", scale_n=scale_n)
    record = titled(sheet(viewports=(viewport,)))
    keys = [issue.key for issue in scale_issues(record)]
    assert ("drawing.scale_not_preferred" in keys) is warned
    alignment = straight(1000.0, 200.0)
    region = whole(alignment, builtin("heavy_rail_ballasted_single"))
    design = CorridorDesign(alignment, (region,), heights=_ground)
    section = dataclasses.replace(
        viewport,
        target=Stations(TRACK, (700.0,)),
        options={"side_m": "14,14"},
        rect=(20.0, 150.0, 800.0, 420.0),
    )
    composed = compose_sheet(
        SectionView(track_of(design)), titled(sheet(viewports=(section,))), definitions(), metrics()
    )
    found = [issue for issue in composed.issues if issue.key == "drawing.scale_not_preferred"]
    assert bool(found) is warned
    assert composed.viewports[0].model_items
