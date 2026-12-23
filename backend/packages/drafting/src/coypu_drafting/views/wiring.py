"""The wiring scheme (T-282, contract 6): registered for the kind `wiring_scheme`.

Paper only and not to scale, as the track schematic: its target is `NoTarget`. It reads the variant's
cabinets, consumers and cables (`DrawingView.wiring`), lays them out with `coypu_drafting.wiring_layout`, and
draws, in paper millimetres:

- **cabinets** on `wiring.box`: a root's box is as high as the rows of its feeds, with its name inside; a
  cabinet fed by another is a small box on its feed's line;
- **consumers** on `wiring.symbol`: the symbol `wiring.<role>` (`wiring.object` for a role the style has none
  of), with the name and the displayed chainage below it;
- **feeds** on `cable.<system>`, orthogonal, with the cable's name, type, cores and length above the line;
- the **system's name** over its feeds.

**Options** (`viewport.options`): `row_mm` (12) and `column_mm` (by default as wide as the longest text
needs), and `systems`, a subset of the systems (all by default). The rows and columns that do not fit are
drawn closer together, with `drawing.wiring_crowded`. `drawing.wiring_empty` when there is no cable.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Final

import numpy as np

from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.annotate.common import LABEL_ROLE
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import style_label
from coypu_drafting.model import DrawingIssue, Path, Symbol, Text, UnplacedLabel, Viewport
from coypu_drafting.text import fit_text, text_width
from coypu_drafting.view import ComposeContext, DrawingView, ViewContent, register_view
from coypu_drafting.wiring_layout import (
    CABINET,
    FeedPlace,
    NodePlace,
    WiringNetwork,
    WiringNode,
    wiring_layout,
)

KIND: Final = "wiring_scheme"
BOX: Final = "wiring.box"
SYMBOL_LAYER: Final = "wiring.symbol"
FALLBACK_LAYER: Final = "annotation"
SYMBOL: Final = "wiring."
ROW_MM: Final = 12.0
PAD_MM: Final = 5.0
BOX_MIN_MM: Final = 25.0
BOX_PAD_MM: Final = 2.0
TEXT_GAP_MM: Final = 1.0
TEXT_PAD_MM: Final = 3.0
SMALL_BOX_MM: Final = (5.0, 4.0)
SYMBOL_REACH_MM: Final = 2.5


def _number(viewport: Viewport, name: str, default: float) -> float:
    try:
        value = float(viewport.options.get(name, default) or default)
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) and value > 0.0 else default


def _chosen(viewport: Viewport, network: WiringNetwork) -> WiringNetwork:
    value = viewport.options.get("systems")
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",") if part.strip()]
    if not isinstance(value, (list, tuple)) or not value:
        return network
    return replace(network, systems=tuple(name for name in network.systems if name in value))


class _Scheme:
    """The paper items of one wiring scheme, as the composer builds them."""

    def __init__(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> None:
        self.view, self.viewport, self.ctx = view, viewport, ctx
        self.style: DrawingStyle = ctx.style
        self.role = LABEL_ROLE if LABEL_ROLE in self.style.text_roles else sorted(self.style.text_roles)[0]
        self.spec = self.style.text_roles[self.role]
        self.items: list[Path | Symbol | Text] = []
        self.unplaced: list[UnplacedLabel] = []

    def layer(self, name: str) -> str:
        return name if self.style.has_layer(name) else FALLBACK_LAYER

    def label(self, key: str, values: dict) -> str:
        return style_label(self.style.labels, key, values, self.style.number_formats)

    def width(self, text: str) -> float:
        return text_width(self.ctx.metrics, text, self.spec.height_mm, self.spec.face)

    def feed_text(self, place: FeedPlace) -> str:
        feed = place.feed
        cable = " ".join(part for part in (feed.name, feed.type) if part)
        return self.label("label.wiring_feed", {"cable": cable, "cores": feed.cores, "length": feed.length_m})

    def node_text(self, node: WiringNode) -> str:
        if node.station is None:
            return node.name
        station = displayed_station(self.view.chainage_breaks(node.track), node.station)
        return self.label("label.wiring_node", {"name": node.name, "station": station})

    def text(self, text: str, at: tuple[float, float], justify: str, key: str, room: float) -> None:
        """A text cut to the room it has; one with no room at all is reported as unplaced."""
        fitted = fit_text(text, room, self.role, self.style, self.ctx.metrics) if room > 0.0 else None
        if not text:
            return
        if fitted is None or fitted.dropped:
            self.unplaced.append(UnplacedLabel(key, self.viewport.id, text))
            return
        self.items.append(
            Text(
                text=fitted.text,
                anchor=at,
                height_mm=fitted.height_mm,
                rotation_rad=0.0,
                justify=justify,
                role=self.role,
                face=self.spec.face,
                layer=FALLBACK_LAYER,
                key=key,
            )
        )

    def rectangle(self, x0: float, y0: float, x1: float, y1: float, key: str) -> None:
        ring = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float64)
        self.items.append(Path(points=ring, closed=True, layer=self.layer(BOX), key=key))


class WiringComposer:
    """The composer of a wiring scheme."""

    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        network = view.wiring()
        layout = None if network is None else wiring_layout(_chosen(viewport, network))
        if layout is None or not layout.feeds:
            return ViewContent(issues=(DrawingIssue("drawing.wiring_empty", {}, viewport.id),))
        scheme = _Scheme(view, viewport, ctx)
        issues: list[DrawingIssue] = []
        x, y, width, height = viewport.rect
        roots = [place for place in layout.nodes if place.root]
        box_mm = max([BOX_MIN_MM, *(scheme.width(p.node.name) + 2.0 * BOX_PAD_MM for p in roots)])
        box_mm = min(box_mm, width / 3.0)
        texts = [scheme.width(scheme.feed_text(place)) for place in layout.feeds]
        names = [scheme.width(scheme.node_text(p.node)) for p in layout.nodes if not p.root]
        column_mm = _number(viewport, "column_mm", max([*texts, *names]) + 2.0 * TEXT_PAD_MM)
        row_mm = _number(viewport, "row_mm", ROW_MM)
        columns = max(layout.columns, 1.0)
        needed_w = 2.0 * PAD_MM + box_mm + columns * column_mm + SYMBOL_REACH_MM
        needed_h = 2.0 * PAD_MM + layout.rows * row_mm
        if needed_w > width + 1e-6 or needed_h > height + 1e-6:
            args = {"needed_w": needed_w, "needed_h": needed_h, "width": width, "height": height}
            issues.append(DrawingIssue("drawing.wiring_crowded", args, viewport.id))
            column_mm = min(column_mm, (width - 2.0 * PAD_MM - box_mm - SYMBOL_REACH_MM) / columns)
            row_mm = min(row_mm, (height - 2.0 * PAD_MM) / max(layout.rows, 1.0))
        if layout.cut:
            issues.append(DrawingIssue("drawing.wiring_cut", {}, viewport.id))
        left, top = x + PAD_MM + box_mm, y + height - PAD_MM

        def at(column: float, row: float) -> tuple[float, float]:
            return left + column * column_mm, top - (row + 0.5) * row_mm

        for index, group in enumerate(layout.groups):
            place = at(0.0, group.row - 0.5)
            text = scheme.label(f"cable.system.{group.system}", {})
            anchor = (place[0] + TEXT_PAD_MM, place[1] - TEXT_GAP_MM)
            key = f"wiring.group:{index}:{group.system}"
            scheme.text(text, anchor, "tl", key, columns * column_mm)
        for feed in layout.feeds:
            self._feed(scheme, feed, at, column_mm)
        for place in layout.nodes:
            self._node(scheme, place, at, box_mm, column_mm, row_mm)
        return ViewContent(
            paper_items=tuple(scheme.items), issues=tuple(issues), unplaced=tuple(scheme.unplaced)
        )

    def _feed(self, scheme: _Scheme, place: FeedPlace, at, column_mm: float) -> None:
        points = np.array([at(*point) for point in place.points], dtype=np.float64)
        layer = scheme.layer(f"cable.{place.feed.system}")
        scheme.items.append(
            Path(points=points, closed=False, layer=layer, key=f"wiring.feed:{place.feed.id}")
        )
        start = at(place.text_from, place.text_row)
        anchor = (start[0] + TEXT_PAD_MM, start[1] + TEXT_GAP_MM)
        room = column_mm - TEXT_PAD_MM - SYMBOL_REACH_MM
        scheme.text(scheme.feed_text(place), anchor, "bl", f"wiring.text:{place.feed.id}", room)

    def _node(
        self, scheme: _Scheme, place: NodePlace, at, box_mm: float, column_mm: float, row_mm: float
    ) -> None:
        node, key = place.node, f"wiring.node:{place.node.id}:{place.system}"
        x, y = at(place.column, place.row)
        if place.root:
            bottom = at(0.0, place.last_row)[1]
            half = min(row_mm / 2.0, 4.0)
            scheme.rectangle(x - box_mm, bottom - half, x, y + half, key)
            middle = (x - box_mm / 2.0, (y + bottom) / 2.0)
            scheme.text(node.name, middle, "mc", f"{key}:name", box_mm - 2.0 * BOX_PAD_MM)
            return
        if node.role == CABINET:
            w, h = SMALL_BOX_MM
            scheme.rectangle(x - w / 2.0, y - h / 2.0, x + w / 2.0, y + h / 2.0, key)
        else:
            name = f"{SYMBOL}{node.role}"
            if name not in scheme.style.symbols:
                name = f"{SYMBOL}object"
            if name in scheme.style.symbols:
                layer = scheme.layer(SYMBOL_LAYER)
                scheme.items.append(Symbol(name, (x, y), 1.0, 0.0, layer, key=key))
        anchor = (x + SYMBOL_REACH_MM, y - SYMBOL_REACH_MM - TEXT_GAP_MM)
        scheme.text(scheme.node_text(node), anchor, "tr", f"{key}:name", column_mm - TEXT_PAD_MM)


register_view(KIND, WiringComposer())
