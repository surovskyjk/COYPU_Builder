"""The title block, the revision table and the frame of a sheet (ADR 0023 §8; contract A8).

Every text is fitted into its cell with `fit_text`, after a 1 mm inset. The text box (from the descender to
the cap height plus 0.5 mm) lies inside the cell. A field value comes from the composition's values; a cut
gives `drawing.text_cut`, and a text that does not fit even at 1.8 mm gives `drawing.text_too_long`. The
revision table shows the newest row on top, and drops the oldest rows beyond `max_rows`.

A field's cell draws its caption (T-258, EN ISO 7200) in the style's `caption` role at the cell's top left:
the style's label `field.<field>`, else the template's label. Its value takes the cell below the caption's
band of `CAPTION_BAND_MM`. A field the template marks `required` whose value is empty gives
`drawing.titleblock_missing` naming it and its set; the sheet still renders, and its sentence says "on this
sheet" (T-268: a sheet does not count itself). Over a set (an export), `merged_missing` makes one issue of a
field the set's sheets lack, `drawing.titleblock_missing_set` with their count (T-263, T-268).

A field's value that does not fit its cell on one line wraps to two lines at a word before it is cut (T-263,
contract 7): the two lines step down the EN ISO 3098 series from the role's height to one step below the
role's least height, and the split is the most even one at a space that fits.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Final

import numpy as np

from coypu_drafting.definitions import DrawingStyle, SheetTemplate
from coypu_drafting.formats import format_date, render_label
from coypu_drafting.model import TEXT_HEIGHTS_MM, DrawingIssue, Path, RevisionRow, Text
from coypu_drafting.text import LABEL_ALLOWANCE_MM, FontMetrics, fit_text, series_between, text_width

INSET_MM: Final = 1.0
ELLIPSIS: Final = "…"
FIELD_ROLE: Final = "field"
TABLE_ROLE: Final = "table"
TITLE_LAYER: Final = "title_block"
FRAME_LAYER: Final = "frame"
CAPTION_ROLE: Final = "caption"
MISSING: Final = "drawing.titleblock_missing"
MISSING_SET: Final = "drawing.titleblock_missing_set"
CUT_KEYS: Final = frozenset({"drawing.text_cut", "drawing.text_too_long"})
CAPTION_BAND_MM: Final = 5.2
"""The top of a field's cell its caption takes: a 1.8 mm caption with its descender and its allowance, inside
a 1 mm inset."""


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
    if fitted.dropped and value:
        issues.append(DrawingIssue("drawing.text_too_long", {"field": field}))
    elif fitted.cut:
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


def _wrap_floor(spec_min_mm: float) -> float:
    """The least height of a two-line value: one step of the series below the role's least height."""
    lower = [height for height in TEXT_HEIGHTS_MM if height < spec_min_mm - 1e-9]
    return lower[-1] if lower else TEXT_HEIGHTS_MM[0]


def _splits(value: str) -> list[tuple[str, str]]:
    """The two-line splits of a value at its spaces, the most even first."""
    found = []
    for index, char in enumerate(value):
        if char == " ":
            first, second = value[:index].rstrip(), value[index + 1 :].lstrip()
            if first and second:
                found.append((first, second))
    return sorted(found, key=lambda pair: (abs(len(pair[0]) - len(pair[1])), len(pair[0])))


def wrap_text(
    value: str,
    rect: tuple[float, float, float, float],
    justify: str,
    role: str,
    style: DrawingStyle,
    metrics: FontMetrics,
    layer: str = TITLE_LAYER,
) -> tuple[Text, Text] | None:
    """A value on two lines in a rectangle, justified in it as one block, at the largest height of the series
    at which an even split fits; None when no split fits (see the module)."""
    x, y, width, height = rect
    spec = style.text_roles[role]
    typeface = metrics.faces[spec.face]
    descent_ratio = -typeface.descender / typeface.cap_height
    available_width = width - 2.0 * INSET_MM
    available_height = height - 2.0 * INSET_MM
    max_height = (available_height - 2.0 * LABEL_ALLOWANCE_MM) / (2.0 * (1.0 + descent_ratio))
    floor = _wrap_floor(spec.min_height_mm)
    splits = _splits(value)
    if available_width <= 0.0 or max_height < floor - 1e-9 or not splits:
        return None
    for cap in series_between(min(spec.height_mm, max_height), floor):
        for first, second in splits:
            if max(text_width(metrics, part, cap, spec.face) for part in (first, second)) > available_width:
                continue
            line_box = cap * (1.0 + descent_ratio) + LABEL_ALLOWANCE_MM
            horizontal, vertical = justify[1], justify[0]
            anchor_x = {"l": x + INSET_MM, "c": x + width / 2.0, "r": x + width - INSET_MM}[horizontal]
            bottom = {
                "b": y + INSET_MM,
                "m": y + (height - 2.0 * line_box) / 2.0,
                "t": y + height - INSET_MM - 2.0 * line_box,
            }[vertical]
            lines = []
            for text, baseline in ((first, bottom + line_box), (second, bottom)):
                lines.append(
                    Text(
                        text=text,
                        anchor=(anchor_x, baseline + cap * descent_ratio),
                        height_mm=cap,
                        rotation_rad=0.0,
                        justify="b" + horizontal,
                        role=role,
                        face=spec.face,
                        layer=layer,
                    )
                )
            return lines[0], lines[1]
    return None


def place_field(
    value: str,
    rect: tuple[float, float, float, float],
    justify: str,
    role: str,
    style: DrawingStyle,
    metrics: FontMetrics,
    field: str,
    issues: list[DrawingIssue],
) -> list[Text]:
    """A field's value in its cell: on one line, else on two (`wrap_text`), else cut as `place_text` cuts
    it with its issue."""
    found: list[DrawingIssue] = []
    single = place_text(value, rect, justify, role, style, metrics, field, found)
    if any(issue.key in CUT_KEYS for issue in found):
        wrapped = wrap_text(value, rect, justify, role, style, metrics)
        if wrapped is not None:
            return list(wrapped)
    issues.extend(found)
    return [] if single is None else [single]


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
    *,
    set_name: str = "",
) -> tuple[tuple[Path | Text, ...], tuple[DrawingIssue, ...]]:
    """The frame, the title-block cells and the revision table of a sheet, in paper millimetres. `set_name`
    is the name of the sheet's set, which a missing field's issue names."""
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
    captions = CAPTION_ROLE in style.text_roles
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
            if captions and cell.h_mm > CAPTION_BAND_MM + 2.0 * INSET_MM:
                caption = place_text(
                    caption_of(style, template, name),
                    (cell.x_mm, cell.y_mm + cell.h_mm - CAPTION_BAND_MM, cell.w_mm, CAPTION_BAND_MM),
                    "tl",
                    CAPTION_ROLE,
                    style,
                    metrics,
                    f"field.{name}",
                    issues,
                )
                if caption is not None:
                    items.append(caption)
                rect = (cell.x_mm, cell.y_mm, cell.w_mm, cell.h_mm - CAPTION_BAND_MM + INSET_MM)
        if cell.text is not None:
            text = place_text(value, rect, cell.justify, role, style, metrics, name, issues)
            if text is not None:
                items.append(text)
        else:
            items.extend(place_field(value, rect, cell.justify, role, style, metrics, name, issues))
    issues.extend(missing_fields(template, style, values, set_name))
    items.extend(_table_items(template, style, metrics, revisions, issues))
    return tuple(items), tuple(issues)


def caption_of(style: DrawingStyle, template: SheetTemplate, field: str) -> str:
    """A field's caption: the style's label `field.<field>`, else the template's label, else its key."""
    key = f"field.{field}"
    if key in style.labels:
        return render_label(key, style.labels[key], {}, style.number_formats)
    spec = template.fields.get(field)
    return spec.label if spec is not None and spec.label else field


def missing_fields(
    template: SheetTemplate, style: DrawingStyle, values: Mapping[str, str], set_name: str = ""
) -> list[DrawingIssue]:
    """A `drawing.titleblock_missing` for each required field whose value is empty, in key order, on one sheet
    of the set `set_name`."""
    return [
        DrawingIssue(
            MISSING,
            {"field": key, "label": caption_of(style, template, key), "set": set_name},
        )
        for key, spec in sorted(template.fields.items())
        if spec.required and not values.get(key, "").strip()
    ]


def merged_missing(issues: Iterable[tuple[str, str, DrawingIssue]]) -> list[tuple[str, DrawingIssue]]:
    """The issues of a set's sheets, `(sheet id, set id, issue)` in order, with the missing fields of each
    set made one `drawing.titleblock_missing_set` per field (T-263, contract 1; T-268): at the first sheet's
    place, with the count of the sheets that lack it. Every other issue is kept as it is."""
    out: list[tuple[str, DrawingIssue]] = []
    first: dict[tuple[str, str], int] = {}
    counts: dict[tuple[str, str], int] = {}
    for sheet_id, set_id, issue in issues:
        if issue.key not in (MISSING, MISSING_SET):
            out.append((sheet_id, issue))
            continue
        key = (set_id, str(issue.args.get("field", "")))
        counts[key] = counts.get(key, 0) + int(issue.args.get("sheets", 1))
        if key not in first:
            first[key] = len(out)
            out.append((sheet_id, issue))
    for key, at in first.items():
        sheet_id, issue = out[at]
        out[at] = (
            sheet_id,
            DrawingIssue(MISSING_SET, {**issue.args, "sheets": counts[key]}, issue.viewport_id),
        )
    return out
