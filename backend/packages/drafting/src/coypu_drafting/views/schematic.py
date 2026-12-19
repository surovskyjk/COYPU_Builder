"""The track schematic (ADR 0023 §4; T-218 B, contract B9): registered for the kind `schematic`.

Paper only and not to scale: the view has no model space. Its target is `NoTarget`. It reads the derived
network of its mode (`DrawingView.schematic_network`) and the variant's platforms, lays them out with
`coypu_drafting.schematic_layout`, and draws, in paper millimetres:

- **tracks** on `schematic.track`, one polyline per network link, keyed `schematic.track:<link id>`: a
  horizontal line in its track's lane between its end nodes' x. Where its track leaves another track's lane
  at a `turnout`, `crossing` or `slip` node (its track has one link there and the other runs through), the
  line starts on the other lane at the node's x and reaches its own lane half a gap further: that first
  segment is the turnout's diagonal. A connector (a crossover's leg) is one diagonal between its ends' lanes;
- **symbols** on `schematic.symbol`, keyed `schematic.node:<node id>`: `schematic.turnout` at a turnout,
  turned towards its diverging track, `schematic.crossing` at a crossing or a slip, `schematic.buffer_stop` at
  a buffer stop, turned to face its track. A symbol is scaled down so that it fits in a gap and in a lane;
- **platforms** on `schematic.platform`, keyed `schematic.platform:<id>`: a rectangle beside its track's lane,
  on its side, over the x of its station range;
- **labels** through the placer: `label.schematic_junction` (`{name}`, the junction's number in x order from
  1, and `{station}`, the displayed chainage of its station on its main track) at its first node;
  `label.schematic_platform` (`{name}`, `{from}`, `{to}` as displayed chainages) beside its rectangle; each
  laned track's name at its left end.

**Options** (`viewport.options`): `mode` (default `heavy_rail`), `reference` (a design id; by default the
longest track, ties by lineage), `min_gap_mm` (12), `lane_mm` (10), and `show`, a subset of `junctions`,
`platforms` and `track_names` (a list or comma-separated text; all three by default). `junctions` shows the
junctions' symbols and labels; buffer stops are always drawn.

**Issues.** `drawing.schematic_unavailable {mode}` when the network cannot be read or has no track;
`drawing.schematic_reference_unknown {id}` when `reference` names no track of it (the default is used);
`drawing.schematic_crowded {gap_mm, min_gap_mm}` when the width cannot hold the nodes `min_gap_mm` apart.
Lanes that do not fit the frame's height are drawn closer together.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np

from coypu_design.alignment.chainage import displayed_station
from coypu_drafting.annotate.candidates import Candidate, point_candidates
from coypu_drafting.annotate.common import LABEL_GAP_MM, LABEL_ROLE
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.formats import style_label
from coypu_drafting.model import DrawingIssue, Path, Symbol, Text, Viewport
from coypu_drafting.schematic_layout import (
    JUNCTION_KINDS,
    SchematicGraph,
    SchematicLayout,
    default_reference,
    extended_abscissa,
    schematic_layout,
    through_track,
)
from coypu_drafting.text import FontMetrics, text_width
from coypu_drafting.view import (
    ComposeContext,
    DrawingView,
    SchematicNetwork,
    SchematicPlatform,
    ViewContent,
    register_view,
)

KIND: Final = "schematic"
DEFAULT_MODE: Final = "heavy_rail"
MIN_GAP_MM: Final = 12.0
LANE_MM: Final = 10.0
SHOW: Final = ("junctions", "platforms", "track_names")
PAD_MM: Final = 5.0
SYMBOL_FILL: Final = 0.8
"""A symbol takes at most this share of a gap and of a lane."""
PLATFORM_GAP: Final = 0.15
PLATFORM_DEPTH: Final = 0.3
"""A platform's rectangle lies from 0.15 to 0.45 of a lane from its track."""
TRACK: Final = "schematic.track"
SYMBOL_LAYER: Final = "schematic.symbol"
PLATFORM: Final = "schematic.platform"
TURNOUT: Final = "schematic.turnout"
CROSSING: Final = "schematic.crossing"
BUFFER_STOP: Final = "schematic.buffer_stop"
TRACK_NAME_PRIORITY: Final = 10
JUNCTION_PRIORITY: Final = 20
PLATFORM_PRIORITY: Final = 30


def _option(viewport: Viewport, name: str, default: Any) -> Any:
    options: Mapping[str, Any] = viewport.options
    value = options.get(name, default)
    return default if value is None else value


def _number(viewport: Viewport, name: str, default: float) -> float:
    try:
        value = float(_option(viewport, name, default))
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) and value > 0.0 else default


def _shown(viewport: Viewport) -> frozenset[str]:
    value = _option(viewport, "show", SHOW)
    if isinstance(value, str):
        parts = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple)):
        parts = [str(part) for part in value]
    else:
        parts = list(SHOW)
    return frozenset(part for part in parts if part in SHOW)


def _layer(style: DrawingStyle, name: str) -> str:
    return name if style.has_layer(name) else "annotation"


def _role(style: DrawingStyle) -> tuple[str, str, float]:
    name = LABEL_ROLE if LABEL_ROLE in style.text_roles else sorted(style.text_roles)[0]
    role = style.text_roles[name]
    return role.name, role.face, role.height_mm


def _symbol_extent(style: DrawingStyle, name: str) -> tuple[float, float]:
    """The width and height of a symbol's shape, in symbol millimetres."""
    shape = style.symbols.get(name)
    if shape is None:
        return 0.0, 0.0
    xs = [x for path in shape.paths for x, _y in path.points]
    ys = [y for path in shape.paths for _x, y in path.points]
    for cx, cy, r in shape.circles:
        xs.extend((cx - r, cx + r))
        ys.extend((cy - r, cy + r))
    if not xs:
        return 0.0, 0.0
    return max(xs) - min(xs), max(ys) - min(ys)


class _Drawing:
    """The paper items of one schematic, as the composer builds them."""

    def __init__(
        self,
        viewport: Viewport,
        ctx: ComposeContext,
        network: SchematicNetwork,
        layout: SchematicLayout,
        left_mm: float,
        lane_mm: float,
        lane_mid: float,
    ) -> None:
        self.viewport = viewport
        self.ctx = ctx
        self.style = ctx.style
        self.network = network
        self.layout = layout
        self.graph = SchematicGraph(network)
        self.left_mm = left_mm
        self.lane_mm = lane_mm
        self.lane_mid = lane_mid
        x, y, _w, h = viewport.rect
        self.origin = (x + left_mm, y + h / 2.0)
        self.paths: list[Path] = []
        self.symbols: list[Symbol] = []
        self.requests: list[LabelRequest] = []
        self.protected: list[np.ndarray] = []
        self.reach: dict[str, float] = {}
        _role_name, face, height = _role(self.style)
        typeface = ctx.metrics.faces[face]
        self.descent = height * max(0.0, -typeface.descender) / typeface.cap_height
        self.half = layout.gap_mm / 2.0

    def px(self, node: str) -> float:
        return self.origin[0] + self.layout.x[node]

    def py(self, lane: int) -> float:
        return self.origin[1] + (lane - self.lane_mid) * self.lane_mm

    def lane_at(self, node: str, track: str) -> int | None:
        """The lane of the track `track` leaves at `node`: the one running through it, when that is not
        `track`'s own lane."""
        other = through_track(self.graph, node, self.layout.lanes, exclude=track)
        if other is None or self.graph.count_at.get((node, track), 0) != 1:
            return None
        if self.graph.kind(node) not in JUNCTION_KINDS:
            return None
        return self.layout.lanes[other]

    def tracks(self) -> None:
        for link in sorted(self.network.links, key=lambda item: item.id):
            if link.track not in self.graph.links_of or link not in self.graph.links_of[link.track]:
                continue
            a, b = link.start_node, link.end_node
            if link.track in self.layout.connectors:
                lane_a, lane_b = self.layout.connectors[link.track]
                points = [(self.px(a), self.py(lane_a)), (self.px(b), self.py(lane_b))]
            else:
                lane = self.layout.lanes[link.track]
                xa, xb = self.px(a), self.px(b)
                y = self.py(lane)
                half = min(self.half, abs(xb - xa) / 2.0)
                toward = 1.0 if xb >= xa else -1.0
                points = []
                start = self.lane_at(a, link.track)
                if start is not None and start != lane:
                    points += [(xa, self.py(start)), (xa + toward * half, y)]
                else:
                    points.append((xa, y))
                end = self.lane_at(b, link.track)
                if end is not None and end != lane:
                    points += [(xb - toward * half, y), (xb, self.py(end))]
                else:
                    points.append((xb, y))
            array = np.array(points, dtype=np.float64)
            self.paths.append(
                Path(points=array, closed=False, layer=_layer(self.style, TRACK), key=f"{TRACK}:{link.id}")
            )
            self.protected.extend(array[k : k + 2] for k in range(len(array) - 1))

    def node_lane(self, node: str) -> int | None:
        """The lane a node's symbol stands on: the lane of the track that runs through it, else of the first
        track in a lane at it."""
        track = through_track(self.graph, node, self.layout.lanes)
        return None if track is None else self.layout.lanes[track]

    def node_symbols(self, junctions: bool) -> None:
        nodes = sorted(
            (node for node in self.graph.nodes if node in self.layout.x), key=lambda n: (self.layout.x[n], n)
        )
        names = {"turnout": TURNOUT, "crossing": CROSSING, "slip": CROSSING, "buffer_stop": BUFFER_STOP}
        for node in nodes:
            kind = self.graph.kind(node)
            name = names.get(kind)
            if name is None or (name != BUFFER_STOP and not junctions) or name not in self.style.symbols:
                continue
            lane = self.node_lane(node)
            if lane is None:
                continue
            width, height = _symbol_extent(self.style, name)
            scale = 1.0
            if width > 0.0:
                scale = min(scale, SYMBOL_FILL * self.layout.gap_mm / width)
            if height > 0.0:
                scale = min(scale, SYMBOL_FILL * self.lane_mm / height)
            self.reach[node] = max(width, height) / 2.0 * scale
            self.symbols.append(
                Symbol(
                    name=name,
                    at=(self.px(node), self.py(lane)),
                    scale=float(scale),
                    rotation_rad=self.turn(node, kind),
                    layer=_layer(self.style, SYMBOL_LAYER),
                    key=f"schematic.node:{node}",
                )
            )

    def turn(self, node: str, kind: str) -> float:
        """A turnout's symbol points to its diverging track; a buffer stop's faces its track."""
        x0 = self.layout.x[node]
        for track in sorted(self.graph.at_node.get(node, [])):
            count = self.graph.count_at.get((node, track), 0)
            if kind == "turnout" and count != 1:
                continue
            for link in self.graph.links_of.get(track, []):
                if node in (link.start_node, link.end_node):
                    other = link.end_node if link.start_node == node else link.start_node
                    return 0.0 if self.layout.x[other] >= x0 else math.pi
        return 0.0

    def junction_labels(self) -> None:
        tracks = {track.id: track for track in self.network.tracks}
        role, face, _height = _role(self.style)
        firsts: list[tuple[float, str, str]] = []
        for junction in self.network.junctions:
            nodes = [
                node.id
                for node in self.network.nodes
                if node.junction == junction.id
                and node.id in self.layout.x
                and self.node_lane(node.id) is not None
            ]
            if not nodes:
                continue
            first = min(nodes, key=lambda n: (self.layout.x[n], n))
            firsts.append((self.layout.x[first], junction.id, first))
        firsts.sort()
        by_id = {junction.id: junction for junction in self.network.junctions}
        for number, (_x, junction_id, node) in enumerate(firsts, start=1):
            junction = by_id[junction_id]
            track = tracks.get(junction.track)
            breaks = () if track is None else track.breaks
            text = style_label(
                self.style.labels,
                "label.schematic_junction",
                {"name": str(number), "station": displayed_station(breaks, junction.station)},
                self.style.number_formats,
            )
            lane = self.node_lane(node)
            anchor = (self.px(node), self.py(0 if lane is None else lane))
            gap = LABEL_GAP_MM + self.reach.get(node, 0.0)
            self.requests.append(
                LabelRequest(
                    key=f"schematic_junction:{self.viewport.id}:{junction_id}",
                    viewport_id=self.viewport.id,
                    text=text,
                    role=role,
                    face=face,
                    anchor=anchor,
                    candidates=point_candidates(anchor, gap),
                    priority=JUNCTION_PRIORITY,
                )
            )

    def track_names(self) -> None:
        role, face, _height = _role(self.style)
        for track in self.network.tracks:
            if track.id not in self.layout.lanes or not track.name:
                continue
            nodes = self.graph.nodes_of(track.id)
            left = min(nodes, key=lambda n: (self.layout.x[n], n))
            anchor = (self.px(left), self.py(self.layout.lanes[track.id]))
            gap = LABEL_GAP_MM
            candidates = (
                Candidate((-gap, 0.0), 0.0, "mr"),
                Candidate((-gap, gap), 0.0, "br"),
                Candidate((-gap, -gap), 0.0, "tr"),
                Candidate((gap, gap), 0.0, "bl"),
                Candidate((gap, -gap), 0.0, "tl"),
            )
            self.requests.append(
                LabelRequest(
                    key=f"schematic_track:{self.viewport.id}:{track.id}",
                    viewport_id=self.viewport.id,
                    text=track.name,
                    role=role,
                    face=face,
                    anchor=anchor,
                    candidates=candidates,
                    priority=TRACK_NAME_PRIORITY,
                )
            )

    def platforms(self, platforms: Sequence[SchematicPlatform]) -> None:
        tracks = {track.id: track for track in self.network.tracks}
        reference = tracks[self.layout.reference].alignment
        role, face, _height = _role(self.style)
        for platform in sorted(platforms, key=lambda item: item.id):
            track = tracks.get(platform.track)
            if track is None or platform.track not in self.layout.lanes:
                continue
            stations = np.array([platform.s_from, platform.s_to], dtype=np.float64)
            points = np.asarray(track.alignment.horizontal.point(stations), dtype=np.float64)
            ends = extended_abscissa(reference, points)
            x0, x1 = sorted(self.origin[0] + self.layout.x_of(float(value)) for value in ends)
            sense = 1.0 if ends[1] >= ends[0] else -1.0
            up = 1.0 if (platform.side == "left") == (sense > 0.0) else -1.0
            y = self.py(self.layout.lanes[platform.track])
            near = y + up * PLATFORM_GAP * self.lane_mm
            far = y + up * (PLATFORM_GAP + PLATFORM_DEPTH) * self.lane_mm
            low, high = min(near, far), max(near, far)
            rectangle = np.array([[x0, low], [x1, low], [x1, high], [x0, high]], dtype=np.float64)
            self.paths.append(
                Path(
                    points=rectangle,
                    closed=True,
                    layer=_layer(self.style, PLATFORM),
                    key=f"{PLATFORM}:{platform.id}",
                )
            )
            text = style_label(
                self.style.labels,
                "label.schematic_platform",
                {
                    "name": platform.name,
                    "from": displayed_station(track.breaks, min(platform.s_from, platform.s_to)),
                    "to": displayed_station(track.breaks, max(platform.s_from, platform.s_to)),
                },
                self.style.number_formats,
            )
            anchor = ((x0 + x1) / 2.0, far)
            gap = LABEL_GAP_MM
            if up > 0.0:
                rise = gap + self.descent
                outward = (
                    Candidate((0.0, rise), 0.0, "bc"),
                    Candidate((gap, rise), 0.0, "bl"),
                    Candidate((-gap, rise), 0.0, "br"),
                )
            else:
                outward = (
                    Candidate((0.0, -gap), 0.0, "tc"),
                    Candidate((gap, -gap), 0.0, "tl"),
                    Candidate((-gap, -gap), 0.0, "tr"),
                )
            self.requests.append(
                LabelRequest(
                    key=f"schematic_platform:{self.viewport.id}:{platform.id}",
                    viewport_id=self.viewport.id,
                    text=text,
                    role=role,
                    face=face,
                    anchor=anchor,
                    candidates=outward,
                    priority=PLATFORM_PRIORITY,
                )
            )


def _reference(viewport: Viewport, network: SchematicNetwork, issues: list[DrawingIssue]) -> str | None:
    linked = {link.track for link in network.links}
    tracks = [track for track in network.tracks if track.id in linked]
    wanted = _option(viewport, "reference", None)
    if wanted not in (None, ""):
        if any(track.id == str(wanted) for track in tracks):
            return str(wanted)
        issues.append(DrawingIssue("drawing.schematic_reference_unknown", {"id": str(wanted)}, viewport.id))
    return default_reference(tracks)


def _name_room(network: SchematicNetwork, style: DrawingStyle, metrics: FontMetrics) -> float:
    _role_name, face, height = _role(style)
    widest = max((text_width(metrics, track.name, height, face) for track in network.tracks), default=0.0)
    return widest + 2.0 * LABEL_GAP_MM


class SchematicComposer:
    """The composer of a schematic viewport (contract B9)."""

    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        issues: list[DrawingIssue] = []
        mode = str(_option(viewport, "mode", DEFAULT_MODE))
        network = view.schematic_network(mode)
        reference = None if network is None else _reference(viewport, network, issues)
        if network is None or reference is None:
            issues.append(DrawingIssue("drawing.schematic_unavailable", {"mode": mode}, viewport.id))
            return ViewContent(issues=tuple(issues))
        shown = _shown(viewport)
        min_gap = _number(viewport, "min_gap_mm", MIN_GAP_MM)
        lane_mm = _number(viewport, "lane_mm", LANE_MM)
        _x, _y, width, height = viewport.rect
        left = PAD_MM + (_name_room(network, ctx.style, ctx.metrics) if "track_names" in shown else 0.0)
        usable = width - left - PAD_MM
        if usable <= 0.0:
            left, usable = PAD_MM, max(width - 2.0 * PAD_MM, 1.0)
        layout = schematic_layout(network, reference, usable, min_gap)
        if layout.crowded:
            issues.append(
                DrawingIssue(
                    "drawing.schematic_crowded",
                    {"gap_mm": round(layout.gap_mm, 3), "min_gap_mm": min_gap},
                    viewport.id,
                )
            )
        used = [*layout.lanes.values(), *(lane for pair in layout.connectors.values() for lane in pair)]
        low, high = (min(used), max(used)) if used else (0, 0)
        room = height - 2.0 * PAD_MM
        if high > low and (high - low) * lane_mm > room:
            lane_mm = room / (high - low)
        drawing = _Drawing(viewport, ctx, network, layout, left, lane_mm, (low + high) / 2.0)
        drawing.tracks()
        drawing.node_symbols("junctions" in shown)
        if "junctions" in shown:
            drawing.junction_labels()
        if "platforms" in shown:
            drawing.platforms(view.schematic_platforms())
        if "track_names" in shown:
            drawing.track_names()
        paper: list[Path | Text | Symbol] = [*drawing.paths, *drawing.symbols]
        return ViewContent(
            paper_items=tuple(paper),
            label_requests=tuple(drawing.requests),
            protected=tuple(drawing.protected),
            issues=tuple(issues),
        )


register_view(KIND, SchematicComposer())
