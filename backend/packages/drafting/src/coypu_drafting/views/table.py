"""The table view (T-284, contract 2), registered for the kind `table`: rows of `coypu_drafting.tables` drawn
as a ruled table in the viewport.

- The heading (the option `title`, else `table.title.<source>`) in the style's `field` role, bold; the column
  heads (`table.<column>`) and the cells in its `table` role. A head breaks at its last space where that makes
  its column narrower, so a unit stands under its name. The cells are formatted by their column's kind with
  the style's number formats, a station to the millimetre. Numbers are set right, texts
  left; a missing value is an empty cell.
- A column is as wide as its widest text. A table wider than its viewport narrows its text columns, and their
  texts are cut with an ellipsis (`drawing.table_cut` counts them).
- **Rows that do not fit under one another** run on in a second (third, …) block beside the first, with the
  heads repeated, where the viewport is wide enough. The rows that fit in none are counted by the table's last
  line (`table.left_out`) and by `drawing.table_overflow`, so neither the drawing nor its reader takes the
  table for the whole.

A table is drawn on the style's `table` layer, else `annotation`. It is text and lines on the sheet, so every
export and the PDF's search text have it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Final

import numpy as np

from coypu_drafting.annotate.common import layer_or_annotation
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import (
    DEFAULT_LABELS,
    NumberFormats,
    format_chainage,
    format_date,
    format_number,
    style_label,
)
from coypu_drafting.model import DrawingIssue, Path, Text, Viewport
from coypu_drafting.tables import TRACK_SOURCES, Column, Table, finite, source_of, table_of, track_of
from coypu_drafting.text import FontMetrics, text_width
from coypu_drafting.view import ComposeContext, DrawingView, ViewContent, register_view

KIND: Final = "table"
LAYER: Final = "table"
ROLE: Final = "table"
HEADING_ROLE: Final = "field"
FALLBACK_ROLE: Final = "field"
PAD_MM: Final = 1.2
"""The space between a cell's rule and its text."""
ROW_FACTOR: Final = 1.9
"""A row's height over its text's height."""
LINE_FACTOR: Final = 1.5
"""The distance of a head's two lines over their text's height."""
BLOCK_GAP_MM: Final = 5.0
"""The space between two blocks of a table that runs on."""
LEAST_TEXT_COLUMN_MM: Final = 8.0
ELLIPSIS: Final = "…"
COORDINATE_DECIMALS: Final = 3
RIGHT_KINDS: Final = frozenset(
    {
        "integer",
        "chainage",
        "span",
        "length",
        "radius",
        "height",
        "grade",
        "angle",
        "area",
        "coordinate",
        "ordinate",
        "amount",
    }
)
EPS: Final = 1e-9


def cell_text(value: object, kind: str, formats: NumberFormats) -> str:
    """A cell's text: a number by its column's kind in the style's formats, a date in its format, a text as it
    is, and nothing for a missing value."""
    if value is None:
        return ""
    if kind in ("text", "span"):  # a span is one number, or two with a dash between them
        return str(value)
    if kind == "date":
        return format_date(str(value), formats.date_format)
    number = finite(value)
    if number is None:
        return ""
    if kind == "chainage":
        return format_chainage(number, _to_the_millimetre(formats))
    decimals = {"coordinate": COORDINATE_DECIMALS, "ordinate": COORDINATE_DECIMALS, "amount": 2}.get(kind)
    text = format_number(number, formats.decimals_for(kind) if decimals is None else decimals, formats)
    return text[1:] if text.startswith("-") and not text.strip("-0" + formats.decimal_sign) else text


def _to_the_millimetre(formats: NumberFormats) -> NumberFormats:
    """The style's chainage format with the decimals that write a millimetre: labels in a plan name a station
    to the metre, a setting-out table must not."""
    chainage = formats.chainage
    decimals = max(chainage.decimals, 6 if chainage.unit == "km" else 3)
    return replace(formats, chainage=replace(chainage, decimals=decimals))


def label_text(style: DrawingStyle, key: str, fallback: str, **values: object) -> str:
    if key in style.labels or key in DEFAULT_LABELS:
        return style_label(style.labels, key, values, style.number_formats)
    return fallback


def head_lines(text: str, width_of: Sequence[float] | None, measure) -> tuple[str, ...]:
    """A head in one line, or in two broken at its last space where one line is wider than the cells."""
    widest = max(width_of) if width_of else 0.0
    if measure(text) <= widest or " " not in text:
        return (text,)
    first, last = text.rsplit(" ", 1)
    return (first, last)


def cut_text(text: str, width_mm: float, measure) -> str:
    """The longest start of `text` that fits `width_mm` with an ellipsis; `text` itself when it fits."""
    if measure(text) <= width_mm + EPS:
        return text
    kept = text
    while kept and measure(kept.rstrip() + ELLIPSIS) > width_mm + EPS:
        kept = kept[:-1]
    return kept.rstrip() + ELLIPSIS if kept else ""


def fitted_widths(natural: Sequence[float], columns: Sequence[Column], width_mm: float) -> list[float]:
    """The columns' widths within `width_mm`: their own when they fit, else the text columns narrowed in
    proportion (each at least `LEAST_TEXT_COLUMN_MM`), else every column in proportion."""
    total = sum(natural)
    if total <= width_mm + EPS:
        return list(natural)
    texts = [index for index, column in enumerate(columns) if column.kind == "text"]
    fixed = total - sum(natural[index] for index in texts)
    room = width_mm - fixed
    widths = list(natural)
    # The narrow text columns keep their width; the wide ones share what is left.
    wide = sorted(texts, key=lambda index: natural[index])
    while wide and room > 0.0:
        share = room / len(wide)
        if natural[wide[0]] > share:
            break
        room -= natural[wide.pop(0)]
    if wide and room / len(wide) >= LEAST_TEXT_COLUMN_MM:
        for index in wide:
            widths[index] = room / len(wide)
        return widths
    return [value * width_mm / total for value in natural]


def rows_per_block(height_mm: float, style: DrawingStyle) -> int:
    """The rows one block of a table with a heading and one-line heads holds in `height_mm`."""
    role = style.text_roles[ROLE if ROLE in style.text_roles else FALLBACK_ROLE]
    head_role = style.text_roles[HEADING_ROLE if HEADING_ROLE in style.text_roles else role.name]
    row_mm = ROW_FACTOR * role.height_mm
    return max(0, int((height_mm - ROW_FACTOR * head_role.height_mm - row_mm) / row_mm + 1e-6))


def _rule(points: list[tuple[float, float]], layer: str, key: str) -> Path:
    return Path(points=np.array(points, dtype=np.float64), closed=False, layer=layer, key=key)


def table_items(
    table: Table,
    heading: str,
    rect: tuple[float, float, float, float],
    style: DrawingStyle,
    metrics: FontMetrics,
    viewport_id: str,
) -> tuple[tuple[Path | Text, ...], tuple[DrawingIssue, ...]]:
    """The rules and texts of a table in `rect`, and its issues (see the module)."""
    role = style.text_roles[ROLE if ROLE in style.text_roles else FALLBACK_ROLE]
    head_role = style.text_roles[HEADING_ROLE if HEADING_ROLE in style.text_roles else role.name]
    bold = "bold" if "bold" in metrics.faces else role.face
    layer = layer_or_annotation(style, LAYER)
    formats = style.number_formats
    key = f"table:{viewport_id}"

    def cell_width(text: str) -> float:
        return text_width(metrics, text, role.height_mm, role.face)

    def head_width(text: str) -> float:
        return text_width(metrics, text, role.height_mm, bold)

    cells = [
        [cell_text(record.get(column.name), column.kind, formats) for column in table.columns]
        for record in table.rows
    ]
    heads: list[tuple[str, ...]] = []
    natural: list[float] = []
    for index, column in enumerate(table.columns):
        widths = [cell_width(row[index]) for row in cells]
        lines = head_lines(label_text(style, f"table.{column.name}", column.name), widths, head_width)
        heads.append(lines)
        natural.append(max([0.0, *widths, *(head_width(line) for line in lines)]) + 2.0 * PAD_MM)

    x, y, width, height = rect
    row_mm = ROW_FACTOR * role.height_mm
    head_mm = row_mm + (max(len(lines) for lines in heads) - 1) * LINE_FACTOR * role.height_mm
    heading_mm = ROW_FACTOR * head_role.height_mm if heading else 0.0
    columns = fitted_widths(natural, table.columns, width)
    block_mm = sum(columns)
    items: list[Path | Text] = []
    issues: list[DrawingIssue] = []
    cut = 0

    def put(
        text: str, at: tuple[float, float], justify: str, *, size: float, face: str, name: str, item_key: str
    ) -> None:
        if text:
            items.append(
                Text(
                    text=text,
                    anchor=at,
                    height_mm=size,
                    rotation_rad=0.0,
                    justify=justify,
                    role=name,
                    face=face,
                    layer=layer,
                    key=item_key,
                )
            )

    if heading:
        shown = cut_text(heading, width, lambda text: text_width(metrics, text, head_role.height_mm, bold))
        put(
            shown,
            (x, y + height - heading_mm / 2.0),
            "ml",
            size=head_role.height_mm,
            face=bold,
            name=head_role.name,
            item_key=f"{key}:title",
        )
    top = y + height - heading_mm
    per_block = int((height - heading_mm - head_mm) / row_mm + 1e-6)
    blocks = max(1, int((width + BLOCK_GAP_MM) / (block_mm + BLOCK_GAP_MM) + 1e-6))
    room = max(per_block, 0) * blocks
    shown_rows = len(cells)
    left_out = 0
    if len(cells) > room:
        # The last line of the last block says how many rows are missing.
        shown_rows = max(room - 1, 0)
        left_out = len(cells) - shown_rows
        issues.append(
            DrawingIssue("drawing.table_overflow", {"rows": left_out, "count": len(cells)}, viewport_id)
        )
    lines_used = shown_rows + (1 if left_out and room else 0)
    if per_block < 1:
        return tuple(items), tuple(issues)
    needed = max(1, -(-lines_used // per_block))
    for block in range(needed):
        left = x + block * (block_mm + BLOCK_GAP_MM)
        first = block * per_block
        count = min(per_block, lines_used - first)
        note = left_out > 0 and block == needed - 1  # its last line, under the ruled rows
        bottom = top - head_mm - (count - (1 if note else 0)) * row_mm
        edges = [left]
        for value in columns:
            edges.append(edges[-1] + value)
        for index, column in enumerate(table.columns):
            right = column.kind in RIGHT_KINDS
            lines = heads[index]
            middle = top - head_mm / 2.0 + (len(lines) - 1) * LINE_FACTOR * role.height_mm / 2.0
            for number, line in enumerate(lines):
                fitted = cut_text(line, columns[index] - 2.0 * PAD_MM, head_width)
                at = (
                    edges[index + 1] - PAD_MM if right else edges[index] + PAD_MM,
                    middle - number * LINE_FACTOR * role.height_mm,
                )
                put(
                    fitted,
                    at,
                    "mr" if right else "ml",
                    size=role.height_mm,
                    face=bold,
                    name=role.name,
                    item_key=f"{key}:head:{block}:{column.name}",
                )
        levels = [top, top - head_mm]
        for line in range(count):
            middle = top - head_mm - (line + 0.5) * row_mm
            if first + line >= shown_rows:
                text = label_text(style, "table.left_out", "{count}", count=left_out)
                put(
                    cut_text(text, x + width - left - PAD_MM, cell_width),
                    (left + PAD_MM, middle),
                    "ml",
                    size=role.height_mm,
                    face=role.face,
                    name=role.name,
                    item_key=f"{key}:left_out",
                )
                continue
            levels.append(top - head_mm - (line + 1) * row_mm)
            for index, column in enumerate(table.columns):
                right = column.kind in RIGHT_KINDS
                text = cells[first + line][index]
                fitted = cut_text(text, columns[index] - 2.0 * PAD_MM, cell_width)
                cut += fitted != text
                put(
                    fitted,
                    (edges[index + 1] - PAD_MM if right else edges[index] + PAD_MM, middle),
                    "mr" if right else "ml",
                    size=role.height_mm,
                    face=role.face,
                    name=role.name,
                    item_key=f"{key}:{first + line}:{column.name}",
                )
        for level in levels:
            items.append(_rule([(left, level), (edges[-1], level)], layer, f"{key}:rule"))
        for edge in edges:
            items.append(_rule([(edge, top), (edge, bottom)], layer, f"{key}:rule"))
    if cut:
        issues.append(DrawingIssue("drawing.table_cut", {"count": cut}, viewport_id))
    return tuple(items), tuple(issues)


class TableComposer:
    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        source = source_of(viewport)
        table = table_of(view, viewport, ctx)
        if table is None:
            issue = DrawingIssue("drawing.table_source", {"source": source}, viewport.id)
            return ViewContent(issues=(issue,))
        issues = [
            DrawingIssue("drawing.table_column", {"column": name, "source": source}, viewport.id)
            for name in table.unknown
        ]
        if source in TRACK_SOURCES and track_of(view, viewport) is None:
            issues.append(DrawingIssue("drawing.table_target", {}, viewport.id))
        elif not table.rows:
            issues.append(DrawingIssue("drawing.table_empty", {"source": source}, viewport.id))
        given = viewport.options.get("title")
        heading = label_text(ctx.style, f"table.title.{source}", source) if given is None else str(given)
        items, found = table_items(table, heading, viewport.rect, ctx.style, ctx.metrics, viewport.id)
        return ViewContent(paper_items=items, issues=(*issues, *found))


register_view(KIND, TableComposer())
