"""The title block, the revision table and the frame of a sheet (ADR 0023 §8; contract A8).

Every text is fitted into its cell with `fit_text`, after a 1 mm inset. The text box (from the descender to
the cap height plus 0.5 mm) lies inside the cell. A field value comes from the composition's values; a cut
gives `drawing.text_cut`. The revision table shows the newest row on top, and drops the oldest rows beyond
`max_rows`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from coypu_drafting.definitions import DrawingStyle, SheetTemplate
from coypu_drafting.formats import format_date, render_label
from coypu_drafting.model import DrawingIssue, Path, RevisionRow, Text
from coypu_drafting.text import LABEL_ALLOWANCE_MM, FontMetrics, fit_text

INSET_MM: Final = 1.0
ELLIPSIS: Final = "…"
FIELD_ROLE: Final = "field"
TABLE_ROLE: Final = "table"
TITLE_LAYER: Final = "title_block"
FRAME_LAYER: Final = "frame"


def rectangle(x: float, y: float, width: float, height: float) -> np.ndarray:
    """The four corners of an axis-aligned rectangle, counter-clockwise from its bottom-left corner."""
    return np.array([[x, y], [x + width, y], [x + width, y + height], [x, y + height]], dtype=np.float64)


def _role(style: DrawingStyle, name: str, issues: list[DrawingIssue]) -> str:
    if name in style.text_roles:
        return name
    issues.append(DrawingIssue("drawing.role_unknown", {"role": name}))
    return FIELD_ROLE


def place_text(
    value: str,
    rect: tuple[float, float, float, float],
    justify: str,
    role: str,
    style: DrawingStyle,
    metrics: FontMetrics,
    field: str,
    issues: list[DrawingIssue],
    layer: str = TITLE_LAYER,
) -> Text | None:
    """A text fitted into a rectangle, justified in it. Returns None when nothing is left to show."""
    x, y, width, height = rect
    face = style.text_roles[role].face
    typeface = metrics.faces[face]
    descent_ratio = -typeface.descender / typeface.cap_height
    available_width = width - 2.0 * INSET_MM
    available_height = height - 2.0 * INSET_MM
    max_height = (available_height - LABEL_ALLOWANCE_MM) / (1.0 + descent_ratio)
    if available_width <= 0.0 or max_height <= 0.0:
        issues.append(DrawingIssue("drawing.text_cut", {"field": field}))
        return None
    fitted = fit_text(value, available_width, role, style, metrics, max_height_mm=max_height)
    if fitted.cut:
        issues.append(DrawingIssue("drawing.text_cut", {"field": field}))
    if fitted.text == "":
        return None
    cap = fitted.height_mm
    descent = cap * descent_ratio
    box_height = cap + descent + LABEL_ALLOWANCE_MM
    horizontal, vertical = justify[1], justify[0]
    anchor_x = {"l": x + INSET_MM, "c": x + width / 2.0, "r": x + width - INSET_MM}[horizontal]
    bottom = {
        "b": y + INSET_MM,
        "m": y + (height - box_height) / 2.0,
        "t": y + height - INSET_MM - box_height,
    }[vertical]
    baseline = bottom + descent
    anchor_y = {"b": baseline, "m": baseline + cap / 2.0, "t": baseline + cap}[vertical]
    return Text(
        text=fitted.text,
        anchor=(anchor_x, anchor_y),
        height_mm=cap,
        rotation_rad=0.0,
        justify=justify,
        role=role,
        face=face,
        layer=layer,
    )


def _revision_value(row: RevisionRow, column: str, date_format: str) -> str:
    if column == "date":
        return format_date(row.date, date_format)
    return {"rev": row.rev, "description": row.description, "by": row.by}[column]


def _table_items(
    template: SheetTemplate,
    style: DrawingStyle,
    metrics: FontMetrics,
    revisions: Sequence[RevisionRow],
    issues: list[DrawingIssue],
) -> list[Path | Text]:
    table = template.revisions
    rows = tuple(revisions[-table.max_rows :]) if revisions else ()
    dropped = len(revisions) - len(rows)
    if dropped > 0:
        issues.append(DrawingIssue("drawing.revisions_dropped", {"count": dropped}))
    shown = tuple(reversed(rows))
    role = _role(style, TABLE_ROLE, issues)
    number_formats = style.number_formats
    items: list[Path | Text] = []
    top = table.y_mm + (table.max_rows + 1) * table.row_height_mm
    for row_index in range(table.max_rows + 1):
        row_top = top - row_index * table.row_height_mm
        row_bottom = row_top - table.row_height_mm
        left = table.x_mm
        for column in table.columns:
            rect = (left, row_bottom, column.width_mm, table.row_height_mm)
            items.append(Path(rectangle(*rect), closed=True, layer=TITLE_LAYER))
            if row_index == 0:
                key = f"revision.{column.name}"
                value = render_label(key, style.labels[key], {}, number_formats)
            elif row_index - 1 < len(shown):
                value = _revision_value(shown[row_index - 1], column.name, number_formats.date_format)
            else:
                value = ""
            text = place_text(value, rect, "ml", role, style, metrics, f"revision.{column.name}", issues)
            if text is not None:
                items.append(text)
            left += column.width_mm
    return items


def title_block_items(
    template: SheetTemplate,
    style: DrawingStyle,
    metrics: FontMetrics,
    values: Mapping[str, str],
    revisions: Sequence[RevisionRow],
) -> tuple[tuple[Path | Text, ...], tuple[DrawingIssue, ...]]:
    """The frame, the title-block cells and the revision table of a sheet, in paper millimetres."""
    issues: list[DrawingIssue] = []
    frame = template.frame
    frame_pen = style.pens.get(template.frame_pen)
    if frame_pen is None:
        issues.append(DrawingIssue("drawing.pen_unknown", {"pen": template.frame_pen}))
    items: list[Path | Text] = [
        Path(
            rectangle(frame.x_mm, frame.y_mm, frame.w_mm, frame.h_mm),
            closed=True,
            layer=FRAME_LAYER,
            pen=frame_pen,
        )
    ]
    for cell in template.cells:
        rect = (cell.x_mm, cell.y_mm, cell.w_mm, cell.h_mm)
        items.append(Path(rectangle(*rect), closed=True, layer=TITLE_LAYER))
        role = _role(style, cell.role, issues)
        if cell.text is not None:
            value, name = cell.text, "text"
        else:
            name = cell.field or ""
            value = values.get(name, "")
            limit = template.fields[name].max_chars
            if len(value) > limit:
                value = value[: limit - 1] + ELLIPSIS
                issues.append(DrawingIssue("drawing.text_cut", {"field": name}))
        text = place_text(value, rect, cell.justify, role, style, metrics, name, issues)
        if text is not None:
            items.append(text)
    items.extend(_table_items(template, style, metrics, revisions, issues))
    return tuple(items), tuple(issues)
