"""The legend of what a sheet shows (ADR 0023 §5; contract A9; T-258, contract 2).

`legend_entries` collects, from every viewport's styled content (its model items and its paper items): the
layers drawn, the hatches drawn, the symbols placed and the statuses present. A layer whose style entry says
`legend: false` (the frame, the title block, annotation, the base map and the like) is left out, and so is a
viewport whose option `legend` is false; a status's marker symbol is listed with its status, not as a symbol.
A thin part filled solid instead of hatched (T-269, `hatching.hatched`) lists its layer as a solid: a swatch
filled in the layer pen's colour, labelled with the layer's name. Each entry is listed once per sheet, in the
style's order: statuses, then layers (the style's layer order), hatches (the style's hatch order), solids
(the layer order) and symbols (by name).

The sheet annotator `legend_annotator` draws the entries, after every viewport is composed:
- in each legend viewport of the sheet, else in the template's `slots.legend`; a sheet with neither has none;
- a legend viewport whose option `scope` is `set`, or a sheet that holds only legend viewports (the set's
  cover), lists the entries of the whole set (`SheetContext.set_legend`), merged with its own.
The heading (`legend.title`) is the first row. Each entry is a row: a `SAMPLE_MM` sample (a line in the
status's or the layer's pen, a swatch of the hatch, or the symbol) and its label: `legend.status.<status>`,
`legend.layer.<layer>`, `legend.hatch.<hatch>` and `legend.symbol.<symbol>` from the style's labels, else the
name. Rows run down the area in columns `COLUMN_MM` wide; what does not fit gives `drawing.legend_full`.

The legend view itself (kind `legend`) draws nothing: its frame is the area the annotator fills.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Final

import numpy as np

from coypu_drafting.definitions import DrawingStyle, Rect
from coypu_drafting.formats import DEFAULT_LABELS, STATUSES, style_label
from coypu_drafting.hatching import is_solid_part
from coypu_drafting.model import (
    DrawingIssue,
    Fill,
    Image,
    LegendEntries,
    Path,
    Pen,
    Symbol,
    Text,
    Viewport,
    snap_width,
)
from coypu_drafting.text import FontMetrics, fit_text
from coypu_drafting.view import (
    ComposeContext,
    DrawingView,
    PaperItem,
    SheetContext,
    ViewContent,
    register_sheet_annotator,
    register_view,
)

SAMPLE_MM: Final = 15.0
SWATCH_MM: Final = 4.0
PAD_MM: Final = 2.0
ROW_MM: Final = 7.0
GAP_MM: Final = 2.0
COLUMN_MM: Final = 60.0
UNLISTED_KINDS: Final = ("legend", "table", "key_plan")
"""The viewport kinds whose own lines no legend lists: a legend, and since T-284 a table and a key plan."""
LAYER: Final = "legend"
ROLE: Final = "legend"
TITLE_KEY: Final = "legend.title"
EPSILON: Final = 1e-9


def status_pen(style: DrawingStyle, status: str) -> Pen:
    """The pen of a status: the normal width times the status's factor on the ISO 128 series, its colour and
    its line type made for that width."""
    convention = style.statuses[status]
    width = snap_width(style.pens["normal"].width_mm * convention.width_factor)
    return Pen(
        name=f"status.{status}",
        width_mm=width,
        colour=convention.colour,
        linetype=None if convention.linetype is None else convention.linetype.at(width),
    )


def _wanted(viewport: Viewport) -> bool:
    value = viewport.options.get("legend", True)
    return value is not False and str(value).lower() not in ("false", "0", "off", "no")


def legend_entries(style: DrawingStyle, composed: Sequence[tuple[Viewport, ViewContent]]) -> LegendEntries:
    """What the sheet's legend lists: the entries of every composed viewport (each with its content) but the
    legends and those whose option `legend` is false."""
    layers: set[str] = set()
    hatches: set[str] = set()
    symbols: set[str] = set()
    statuses: set[str] = set()
    solids: set[str] = set()
    markers = {convention.marker for convention in style.statuses.values() if convention.marker}
    for viewport, content in composed:
        if viewport.kind in UNLISTED_KINDS or not _wanted(viewport):
            continue
        items: Iterable[PaperItem] = (*content.model_items, *content.paper_items)
        for item in items:
            if isinstance(item, (Path, Image)):
                layers.add(item.layer)
            if isinstance(item, Path):
                if item.status is not None:
                    statuses.add(item.status)
                if item.fill is not None and item.fill.hatch is not None:
                    hatches.add(item.fill.hatch.name)
                elif is_solid_part(item, style):
                    solids.add(item.layer)
            elif isinstance(item, Symbol) and item.name not in markers:
                symbols.add(item.name)
    entries = LegendEntries(tuple(layers), tuple(hatches), tuple(symbols), tuple(statuses), tuple(solids))
    return merged(style, entries)


def merged(style: DrawingStyle, *found: LegendEntries) -> LegendEntries:
    """The union of legend entries in the style's order, each once; a layer the style does not hold, or one
    it leaves out of legends, is dropped."""
    layers = {name for entries in found for name in entries.layers}
    hatches = {name for entries in found for name in entries.hatches}
    symbols = {name for entries in found for name in entries.symbols}
    statuses = {name for entries in found for name in entries.statuses}
    solids = {name for entries in found for name in entries.solids}
    return LegendEntries(
        layers=tuple(layer.name for layer in style.layers if layer.name in layers and layer.legend),
        hatches=tuple(name for name in style.hatches if name in hatches),
        symbols=tuple(sorted(name for name in symbols if name in style.symbols)),
        statuses=tuple(status for status in STATUSES if status in statuses and status in style.statuses),
        solids=tuple(layer.name for layer in style.layers if layer.name in solids and layer.legend),
    )


def _label(style: DrawingStyle, key: str, fallback: str) -> str:
    if key in style.labels or key in DEFAULT_LABELS:
        return style_label(style.labels, key, {}, style.number_formats)
    return fallback


def _rows(style: DrawingStyle, entries: LegendEntries) -> list[tuple[str, str, str]]:
    rows = [("status", name, _label(style, f"legend.status.{name}", name)) for name in entries.statuses]
    rows += [("layer", name, style.layer(name).label or name) for name in entries.layers]
    rows += [("hatch", name, _label(style, f"legend.hatch.{name}", name)) for name in entries.hatches]
    rows += [("solid", name, style.layer(name).label or name) for name in entries.solids]
    rows += [("symbol", name, _label(style, f"legend.symbol.{name}", name)) for name in entries.symbols]
    return rows


def _sample(style: DrawingStyle, kind: str, name: str, left: float, mid: float) -> PaperItem:
    line = np.array([[left, mid], [left + SAMPLE_MM, mid]], dtype=np.float64)
    if kind == "status":
        return Path(line, closed=False, layer=LAYER, pen=status_pen(style, name), key=f"legend:{kind}:{name}")
    if kind == "layer":
        return Path(line, closed=False, layer=LAYER, pen=style.layer(name).pen, key=f"legend:{kind}:{name}")
    if kind in ("hatch", "solid"):
        half = SWATCH_MM / 2.0
        box = np.array(
            [
                [left, mid - half],
                [left + SAMPLE_MM, mid - half],
                [left + SAMPLE_MM, mid + half],
                [left, mid + half],
            ],
            dtype=np.float64,
        )
        if kind == "solid":
            pen = style.layer(name).pen
            fill = Fill("solid", pen.colour)
            return Path(box, closed=True, layer=LAYER, pen=pen, fill=fill, key=f"legend:{kind}:{name}")
        pattern = style.hatches[name]
        return Path(
            box,
            closed=True,
            layer=LAYER,
            pen=pattern.pen,
            fill=Fill("hatch", pattern.pen.colour, pattern),
            key=f"legend:{kind}:{name}",
        )
    return Symbol(
        name=name,
        at=(left + SAMPLE_MM / 2.0, mid),
        scale=1.0,
        rotation_rad=0.0,
        layer=LAYER,
        key=f"legend:{kind}:{name}",
    )


def legend_items(
    style: DrawingStyle,
    metrics: FontMetrics,
    entries: LegendEntries,
    rect: Rect | tuple[float, float, float, float],
    viewport_id: str | None = None,
) -> tuple[list[PaperItem], list[DrawingIssue]]:
    """The legend's heading and rows in `rect`, in columns, with `drawing.legend_full` for what is left."""
    x, y, width, height = _rect(rect)
    items: list[PaperItem] = []
    issues: list[DrawingIssue] = []
    rows = _rows(style, entries)
    if not rows:
        return items, issues
    columns = max(1, int((width - PAD_MM + EPSILON) // COLUMN_MM))
    column_w = (width - PAD_MM) / columns
    per_column = int((height - 2.0 * PAD_MM + EPSILON) // ROW_MM)
    if per_column < 1:
        issues.append(DrawingIssue("drawing.legend_full", {"count": len(rows)}, viewport_id))
        return items, issues
    top = y + height - PAD_MM
    title = _label(style, TITLE_KEY, "Legend")
    _put_text(
        items, issues, style, metrics, title, (x + PAD_MM, top - ROW_MM / 2.0), width - 2 * PAD_MM, TITLE_KEY
    )
    capacity = columns * per_column - 1
    for index, (kind, name, label) in enumerate(rows):
        if index >= capacity:
            issues.append(DrawingIssue("drawing.legend_full", {"count": len(rows) - index}, viewport_id))
            break
        slot = index + 1
        column, row = divmod(slot, per_column)
        left = x + PAD_MM + column * column_w
        mid = top - ROW_MM * (row + 0.5)
        items.append(_sample(style, kind, name, left, mid))
        text_left = left + SAMPLE_MM + GAP_MM
        _put_text(
            items,
            issues,
            style,
            metrics,
            label,
            (text_left, mid),
            left + column_w - PAD_MM - text_left,
            f"legend.{kind}.{name}",
        )
    return items, issues


def _rect(rect: Rect | tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    if isinstance(rect, Rect):
        return (rect.x_mm, rect.y_mm, rect.w_mm, rect.h_mm)
    return rect


def _put_text(
    items: list[PaperItem],
    issues: list[DrawingIssue],
    style: DrawingStyle,
    metrics: FontMetrics,
    label: str,
    at: tuple[float, float],
    width: float,
    key: str,
) -> None:
    fitted = fit_text(label, max(width, 0.0), ROLE, style, metrics)
    if fitted.cut:
        issues.append(DrawingIssue("drawing.text_cut", {"field": key}))
    if fitted.dropped:
        issues.append(DrawingIssue("drawing.text_too_long", {"field": key}))
    if fitted.text:
        items.append(
            Text(
                text=fitted.text,
                anchor=at,
                height_mm=fitted.height_mm,
                rotation_rad=0.0,
                justify="ml",
                role=ROLE,
                face=style.text_roles[ROLE].face,
                layer=LAYER,
            )
        )


def lists_set(viewports: Sequence[Viewport]) -> bool:
    """Whether a sheet of `viewports` lists its whole set in its legend: a legend viewport with the option
    `scope: set`, as a drawing set's cover has."""
    return any(viewport.kind == "legend" and viewport.options.get("scope") == "set" for viewport in viewports)


def set_scoped(ctx: SheetContext) -> bool:
    """Whether the sheet's legend lists the whole set (`lists_set`)."""
    return lists_set(ctx.sheet.viewports)


def legend_annotator(ctx: SheetContext) -> tuple[list[PaperItem], list[DrawingIssue]]:
    entries = ctx.legend
    if set_scoped(ctx) and ctx.set_legend is not None:
        entries = merged(ctx.style, entries, ctx.set_legend)
    legends = [viewport for viewport in ctx.sheet.viewports if viewport.kind == "legend"]
    items: list[PaperItem] = []
    issues: list[DrawingIssue] = []
    if legends:
        for viewport in legends:
            found, problems = legend_items(ctx.style, ctx.metrics, entries, viewport.rect, viewport.id)
            items.extend(found)
            issues.extend(problems)
    elif ctx.template.legend_slot is not None:
        found, problems = legend_items(ctx.style, ctx.metrics, entries, ctx.template.legend_slot)
        items.extend(found)
        issues.extend(problems)
    return items, issues


class LegendComposer:
    """The legend view: its frame is the area `legend_annotator` fills."""

    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        return ViewContent()


register_view("legend", LegendComposer())
register_sheet_annotator(legend_annotator)
