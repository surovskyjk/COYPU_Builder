"""Title block and revision table (T-215 A, contract A8): every text sits inside its cell, the revision
table keeps the newest rows, and a value that does not fit is cut with an issue."""

from __future__ import annotations

from dataclasses import replace

from coypu_drafting.model import Path, Text
from coypu_drafting.text import text_box
from coypu_drafting.titleblock import title_block_items
from drafting_support import definitions, metrics, revisions

ITEMS_BY_TEMPLATE = ("a1_landscape", "a4_portrait")
TOLERANCE_MM = 1e-6


def _items(template_name: str, values: dict[str, str], rows: int = 2):
    defs = definitions()
    template = defs.template(defs.builtin[template_name])
    style = defs.style(defs.builtin["neutral"])
    return template, *title_block_items(template, style, metrics(), values, revisions(rows))


def test_the_frame_is_one_closed_path_on_the_paper() -> None:
    template, items, _ = _items("a1_landscape", {})
    frames = [item for item in items if isinstance(item, Path) and item.layer == "frame"]
    assert frames, "no frame path"
    border = frames[0]
    assert border.closed
    assert border.points[:, 0].min() >= 0.0 and border.points[:, 1].min() >= 0.0
    assert border.points[:, 0].max() <= template.paper.width_mm + 1e-9
    assert border.points[:, 1].max() <= template.paper.height_mm + 1e-9


def test_every_text_box_lies_on_the_paper_for_both_templates() -> None:
    values = {"project.name": "Synthetic project", "sheet.title": "Synthetic plan"}
    for name in ITEMS_BY_TEMPLATE:
        template, items, _ = _items(name, values)
        for item in items:
            if isinstance(item, Text):
                corners = text_box(item, metrics())
                xs = [corner[0] for corner in corners]
                ys = [corner[1] for corner in corners]
                assert min(xs) >= -1e-9 and min(ys) >= -1e-9, item.text
                assert max(xs) <= template.paper.width_mm + 1e-9, item.text
                assert max(ys) <= template.paper.height_mm + 1e-9, item.text


def test_every_cell_text_box_lies_inside_its_cell_to_a_micrometre() -> None:
    values = {"project.name": "Synthetic project", "sheet.title": "Synthetic plan", "drawn_by": "Alice"}
    for name in ITEMS_BY_TEMPLATE:
        template, items, _ = _items(name, values)
        cells = [(c.x_mm, c.y_mm, c.x_mm + c.w_mm, c.y_mm + c.h_mm) for c in template.cells]
        checked = 0
        for item in items:
            if not isinstance(item, Text):
                continue
            home = [cell for cell in cells if _inside_rect(item.anchor, cell)]
            if not home:
                continue
            checked += 1
            x0, y0, x1, y1 = home[0]
            for x, y in text_box(item, metrics()):
                assert x0 - TOLERANCE_MM <= x <= x1 + TOLERANCE_MM, item.text
                assert y0 - TOLERANCE_MM <= y <= y1 + TOLERANCE_MM, item.text
        assert checked >= 3, name


def _inside_rect(point: tuple[float, float], rect: tuple[float, float, float, float]) -> bool:
    x, y = point
    x0, y0, x1, y1 = rect
    return x0 <= x <= x1 and y0 <= y <= y1


def test_a_value_too_long_for_its_cell_is_cut_and_reported() -> None:
    long_value = "A value that goes on for far longer than any title cell can hold on a sheet of paper " * 3
    _, items, issues = _items("a4_portrait", {"project.name": long_value})
    assert any(issue.key == "drawing.text_cut" for issue in issues)
    cut = [item for item in items if isinstance(item, Text) and item.text.endswith("…")]
    assert cut, "no cut text shown with an ellipsis"


def test_a_ninth_revision_row_on_an_eight_row_table_drops_the_oldest_with_an_issue() -> None:
    _, items, issues = _items("a1_landscape", {}, rows=9)
    dropped = [issue for issue in issues if issue.key == "drawing.revisions_dropped"]
    assert dropped and dropped[0].args == {"count": 1}
    shown = [item.text for item in items if isinstance(item, Text) and item.text.startswith("Change ")]
    assert len(shown) == 8
    assert shown[0] == "Change 9"
    assert "Change 1" not in shown


def test_a_frame_pen_the_style_lacks_is_reported_and_the_frame_still_drawn() -> None:
    defs = definitions()
    template = defs.template(defs.builtin["a1_landscape"])
    style = defs.style(defs.builtin["neutral"])
    odd = replace(template, frame_pen="no_such_pen")
    items, issues = title_block_items(odd, style, metrics(), {}, revisions(1))
    assert any(issue.key == "drawing.pen_unknown" for issue in issues)
    assert any(isinstance(item, Path) and item.layer == "frame" for item in items)
