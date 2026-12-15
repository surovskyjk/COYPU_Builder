"""The legend view (ADR 0023 §5; contract A9), registered for the kind `legend`.

The legend lists the status conventions that the sheet's other viewports use (the statuses present among
their model items), and the symbols they place (the symbols among their paper items). Each entry is a 15 mm
sample (a line in the status's pen, or the symbol) with its label, in rows from the top of the frame. An
entry that does not fit gives `drawing.legend_full`. The legend is composed after the other viewports.
"""

from __future__ import annotations

import numpy as np

from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import STATUSES, render_label
from coypu_drafting.model import DrawingIssue, Path, Pen, Symbol, Text, Viewport
from coypu_drafting.text import fit_text
from coypu_drafting.view import ComposeContext, DrawingView, ViewContent, register_view

SAMPLE_MM = 15.0
PAD_MM = 2.0
ROW_MM = 7.0
GAP_MM = 2.0
LAYER = "legend"
ROLE = "legend"
EPSILON = 1e-9


def status_pen(style: DrawingStyle, status: str) -> Pen:
    """The pen of a status: the normal width times the status's factor, its colour and its line type."""
    convention = style.statuses[status]
    return Pen(
        name=f"status.{status}",
        width_mm=style.pens["normal"].width_mm * convention.width_factor,
        colour=convention.colour,
        linetype=convention.linetype,
    )


def _entries(earlier: tuple[tuple[str, ViewContent], ...]) -> list[tuple[str, str]]:
    statuses: set[str] = set()
    symbols: set[str] = set()
    for _, content in earlier:
        for item in content.model_items:
            if isinstance(item, Path) and item.status is not None:
                statuses.add(item.status)
        for item in content.paper_items:
            if isinstance(item, Symbol):
                symbols.add(item.name)
    entries = [("status", status) for status in STATUSES if status in statuses]
    entries.extend(("symbol", name) for name in sorted(symbols))
    return entries


class LegendComposer:
    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        style = ctx.style
        x, y, width, height = viewport.rect
        text_left = x + PAD_MM + SAMPLE_MM + GAP_MM
        text_width = x + width - PAD_MM - text_left
        top = y + height - PAD_MM
        items: list[Path | Symbol | Text] = []
        issues: list[DrawingIssue] = []
        entries = _entries(ctx.earlier)
        for index, (kind, name) in enumerate(entries):
            row_mid = top - ROW_MM * (index + 0.5)
            if row_mid - ROW_MM / 2.0 < y + PAD_MM - EPSILON:
                issues.append(
                    DrawingIssue("drawing.legend_full", {"count": len(entries) - index}, viewport.id)
                )
                break
            if kind == "status":
                points = np.array(
                    [[x + PAD_MM, row_mid], [x + PAD_MM + SAMPLE_MM, row_mid]], dtype=np.float64
                )
                items.append(Path(points, closed=False, layer=LAYER, pen=status_pen(style, name)))
                key = f"legend.status.{name}"
            else:
                at = (x + PAD_MM + SAMPLE_MM / 2.0, row_mid)
                items.append(Symbol(name=name, at=at, scale=1.0, rotation_rad=0.0, layer=LAYER))
                key = f"legend.symbol.{name}"
            label = render_label(key, style.labels[key], {}, style.number_formats)
            fitted = fit_text(label, text_width, ROLE, style, ctx.metrics)
            if fitted.cut:
                issues.append(DrawingIssue("drawing.text_cut", {"field": key}, viewport.id))
            if fitted.text:
                face = style.text_roles[ROLE].face
                items.append(
                    Text(
                        text=fitted.text,
                        anchor=(text_left, row_mid),
                        height_mm=fitted.height_mm,
                        rotation_rad=0.0,
                        justify="ml",
                        role=ROLE,
                        face=face,
                        layer=LAYER,
                    )
                )
        return ViewContent(paper_items=tuple(items), issues=tuple(issues))


register_view("legend", LegendComposer())
