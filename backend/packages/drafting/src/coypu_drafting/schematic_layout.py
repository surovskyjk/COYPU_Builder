"""The layout of a track schematic (ADR 0023 §4; T-218 B, contract B9): pure and deterministic.

From the derived network's nodes and links, and a reference track:

1. **Abscissas.** Each node's abscissa is its plan position projected on the reference track (the kernel's
   `project_xy`). A node beyond an end of the reference is carried on along the end's tangent, so the nodes
   past an end keep their order. Abscissas within `ABSCISSA_EPS_M` share one position.
2. **Paper x.** The x of the distinct abscissas `u_0 < … < u_m` is proportional to `u_i − u_0`, then a forward
   pass keeps `min_gap_mm` between successive x, and the whole is scaled to the width. The scale is the one
   for which the forward pass ends exactly at the width: `k = min_j (W − (m − j)·g) / (u_j − u_0)` over
   j ≥ 1, and `x_i = max(k·(u_i − u_0), x_{i−1} + g)`. When the width cannot hold `m` gaps of `g`, the layout
   is `crowded`: the gaps shrink evenly to `W / m`.
3. **Lanes.** The reference track is lane 0, and up is its left. The other tracks are taken in order of their
   first abscissa, ties by lineage, then by id. Each takes the nearest free lane on the side it leaves its
   parent: a lane is free when no track already in it spans an overlapping x range. A track's parent is the
   first track already in a lane that it shares a node with, its nodes taken in abscissa order (the
   reference when it shares none). The side is that of the track's middle point from its parent, turned to
   up or down by the parent's sense along the reference. A track that continues its parent through a
   `connection` node tries its parent's lane first.
4. **Connectors.** A track of one link whose two ends are junction nodes (`turnout`, `crossing`, `slip`) on
   tracks in lanes, a crossover's leg, takes no lane: the view draws it as one diagonal between those lanes.
   Without this a crossover's leg would take a lane beyond its second track and be drawn across it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from coypu_drafting.view import NetworkLink, NetworkTrack, SchematicNetwork
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy

ABSCISSA_EPS_M: Final = 1e-6
"""Abscissas closer than this share one x."""
OVERLAP_EPS_MM: Final = 1e-9
END_EPS_M: Final = 1e-9
SIDE_EPS_M: Final = 1e-9
JUNCTION_KINDS: Final = ("turnout", "crossing", "slip")
CONNECTION: Final = "connection"


@dataclass(frozen=True, eq=False)
class SchematicLayout:
    """A schematic's layout, in millimetres from the left of its usable width.

    `abscissa` and `x` are by node id; `stops` and `xs` are the distinct abscissas and their x, which
    `x_of` interpolates between. `lanes` holds the tracks in lanes; `connectors` the tracks drawn as one
    diagonal, each with the lanes of its start and end. `spans` is each track's x range. `gap_mm` is the gap
    in effect (`min_gap_mm`, or less when `crowded`)."""

    reference: str
    abscissa: Mapping[str, float]
    x: Mapping[str, float]
    stops: tuple[float, ...]
    xs: tuple[float, ...]
    lanes: Mapping[str, int]
    connectors: Mapping[str, tuple[int, int]]
    spans: Mapping[str, tuple[float, float]]
    gap_mm: float
    crowded: bool
    order: tuple[str, ...] = field(default=())
    """The tracks in the order they were given lanes, the reference first."""

    def x_of(self, abscissa: float) -> float:
        """The x of an abscissa: linear between the nodes' abscissas, clamped at the ends."""
        if not self.stops:
            return 0.0
        return float(np.interp(abscissa, self.stops, self.xs))


def extended_abscissa(reference: Alignment, points: np.ndarray) -> np.ndarray:
    """The abscissas of plan points (n, 2) on the reference: the kernel's projection, carried on along the
    end's tangent for a point beyond an end."""
    points = np.atleast_2d(np.asarray(points, dtype=np.float64))
    if not len(points):
        return np.empty(0, dtype=np.float64)
    s, _y = project_xy(reference, points)
    s = np.asarray(s, dtype=np.float64).copy()
    horizontal = reference.horizontal
    start, end = float(horizontal.stations[0]), float(horizontal.stations[-1])
    foot = np.asarray(horizontal.point(s), dtype=np.float64)
    heading = np.asarray(horizontal.heading(s), dtype=np.float64)
    along = (points[:, 0] - foot[:, 0]) * np.cos(heading) + (points[:, 1] - foot[:, 1]) * np.sin(heading)
    before = (s <= start + END_EPS_M) & (along < 0.0)
    beyond = (s >= end - END_EPS_M) & (along > 0.0)
    s[before | beyond] += along[before | beyond]
    return s


def default_reference(tracks: Sequence[NetworkTrack]) -> str | None:
    """The longest track, ties by lineage, then by id; None without tracks."""
    if not tracks:
        return None
    best = min(
        tracks,
        key=lambda t: (-(float(t.alignment.station_end) - float(t.alignment.station_start)), t.lineage, t.id),
    )
    return best.id


def _clusters(values: Sequence[tuple[float, str]]) -> list[list[tuple[float, str]]]:
    clusters: list[list[tuple[float, str]]] = []
    for value, node in sorted(values):
        if clusters and value - clusters[-1][-1][0] <= ABSCISSA_EPS_M:
            clusters[-1].append((value, node))
        else:
            clusters.append([(value, node)])
    return clusters


def paper_positions(
    stops: Sequence[float], width_mm: float, min_gap_mm: float
) -> tuple[list[float], float, bool]:
    """The x of distinct ascending abscissas within `width_mm` (step 2 of the module): the positions, the gap
    in effect and whether the layout is crowded."""
    count = len(stops)
    if count == 0:
        return [], min_gap_mm, False
    if count == 1:
        return [width_mm / 2.0], min_gap_mm, False
    m = count - 1
    if m * min_gap_mm > width_mm + OVERLAP_EPS_MM:
        gap = width_mm / m
        return [i * gap for i in range(count)], gap, True
    base = stops[0]
    k = min((width_mm - (m - j) * min_gap_mm) / (stops[j] - base) for j in range(1, count))
    xs = [0.0]
    for j in range(1, count):
        xs.append(max(k * (stops[j] - base), xs[-1] + min_gap_mm))
    return xs, min_gap_mm, False


def _overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] < b[1] - OVERLAP_EPS_MM and b[0] < a[1] - OVERLAP_EPS_MM


class SchematicGraph:
    """The network's links by track and the tracks at each node."""

    def __init__(self, network: SchematicNetwork) -> None:
        self.tracks = {track.id: track for track in network.tracks}
        self.nodes = {node.id: node for node in network.nodes}
        self.links_of: dict[str, list[NetworkLink]] = {}
        self.at_node: dict[str, list[str]] = {}
        self.count_at: dict[tuple[str, str], int] = {}
        for link in sorted(network.links, key=lambda item: item.id):
            if (
                link.track not in self.tracks
                or link.start_node not in self.nodes
                or link.end_node not in self.nodes
            ):
                continue
            self.links_of.setdefault(link.track, []).append(link)
            for node in (link.start_node, link.end_node):
                key = (node, link.track)
                if key not in self.count_at:
                    self.at_node.setdefault(node, []).append(link.track)
                self.count_at[key] = self.count_at.get(key, 0) + 1

    def nodes_of(self, track: str) -> list[str]:
        out: list[str] = []
        for link in self.links_of.get(track, []):
            for node in (link.start_node, link.end_node):
                if node not in out:
                    out.append(node)
        return out

    def kind(self, node: str) -> str:
        return self.nodes[node].kind


def through_track(
    graph: SchematicGraph, node: str, lanes: Mapping[str, int], exclude: str | None = None
) -> str | None:
    """The track in a lane that runs through `node` (two of its links meet there), else the first track in a
    lane at the node, in id order; None when no track at the node has a lane."""
    candidates = sorted(track for track in graph.at_node.get(node, []) if track in lanes and track != exclude)
    for track in candidates:
        if graph.count_at.get((node, track), 0) >= 2:
            return track
    return candidates[0] if candidates else None


def _middle(track: NetworkTrack, links: Sequence[NetworkLink]) -> np.ndarray:
    stations = [value for link in links for value in (link.s_start, link.s_end)]
    middle = (min(stations) + max(stations)) / 2.0
    return np.asarray(
        track.alignment.horizontal.point(np.array([middle], dtype=np.float64)), dtype=np.float64
    )[0]


def _sense(reference: Alignment, track: NetworkTrack, links: Sequence[NetworkLink]) -> float:
    """+1 when the track's stations grow with the abscissa, else −1."""
    stations = [value for link in links for value in (link.s_start, link.s_end)]
    lo, hi = min(stations), max(stations)
    ends = np.asarray(
        track.alignment.horizontal.point(np.array([lo, hi], dtype=np.float64)), dtype=np.float64
    )
    a = extended_abscissa(reference, ends)
    return 1.0 if a[1] >= a[0] else -1.0


def schematic_layout(
    network: SchematicNetwork,
    reference: str,
    width_mm: float,
    min_gap_mm: float,
) -> SchematicLayout:
    """The layout of `network` on `reference` over `width_mm` (module docstring)."""
    graph = SchematicGraph(network)
    ref = graph.tracks[reference].alignment
    used = sorted(
        {
            node
            for links in graph.links_of.values()
            for link in links
            for node in (link.start_node, link.end_node)
        }
    )
    points = np.array([graph.nodes[node].position for node in used], dtype=np.float64).reshape(-1, 2)
    values = extended_abscissa(ref, points)
    abscissa = {node: float(value) for node, value in zip(used, values.tolist(), strict=True)}
    clusters = _clusters([(abscissa[node], node) for node in used])
    stops = [cluster[0][0] for cluster in clusters]
    xs, gap, crowded = paper_positions(stops, width_mm, min_gap_mm)
    x = {node: xs[index] for index, cluster in enumerate(clusters) for _value, node in cluster}

    spans: dict[str, tuple[float, float]] = {}
    first: dict[str, float] = {}
    for track in graph.links_of:
        nodes = graph.nodes_of(track)
        spans[track] = (min(x[n] for n in nodes), max(x[n] for n in nodes))
        first[track] = min(abscissa[n] for n in nodes)

    connectors_wanted = {
        track
        for track, links in graph.links_of.items()
        if track != reference
        and len(links) == 1
        and graph.kind(links[0].start_node) in JUNCTION_KINDS
        and graph.kind(links[0].end_node) in JUNCTION_KINDS
    }
    lanes: dict[str, int] = {reference: 0} if reference in graph.links_of else {}
    order: list[str] = list(lanes)
    by_lane: dict[int, list[tuple[float, float]]] = {0: [spans[reference]]} if lanes else {}

    def free(lane: int, span: tuple[float, float]) -> bool:
        return not any(_overlaps(span, other) for other in by_lane.get(lane, []))

    def place(track: str) -> None:
        links = graph.links_of[track]
        nodes = sorted(graph.nodes_of(track), key=lambda n: (abscissa[n], n))
        parent, shared = reference, None
        for node in nodes:
            placed = [t for t in order if t != track and t in graph.at_node.get(node, [])]
            if placed:
                parent, shared = placed[0], node
                break
        parent_track = graph.tracks[parent]
        parent_links = graph.links_of.get(parent, [])
        _s, y = project_xy(parent_track.alignment, _middle(graph.tracks[track], links)[None, :])
        offset = float(y[0])
        sense = _sense(ref, parent_track, parent_links) if parent_links else 1.0
        direction = 1 if abs(offset) <= SIDE_EPS_M or (offset > 0.0) == (sense > 0.0) else -1
        base = lanes.get(parent, 0)
        span = spans[track]
        steps = [0] if shared is not None and graph.kind(shared) == CONNECTION else []
        steps += list(range(1, len(graph.links_of) + 2))
        lane = base + direction * steps[-1]
        for step in steps:
            candidate = base + direction * step
            if free(candidate, span):
                lane = candidate
                break
        lanes[track] = lane
        order.append(track)
        by_lane.setdefault(lane, []).append(span)

    rest = sorted(
        (track for track in graph.links_of if track not in lanes),
        key=lambda t: (first[t], graph.tracks[t].lineage, t),
    )
    for track in rest:
        if track not in connectors_wanted:
            place(track)
    connectors: dict[str, tuple[int, int]] = {}
    for track in rest:
        if track not in connectors_wanted:
            continue
        (link,) = graph.links_of[track]
        start = through_track(graph, link.start_node, lanes, exclude=track)
        end = through_track(graph, link.end_node, lanes, exclude=track)
        if start is None or end is None:
            place(track)
            continue
        connectors[track] = (lanes[start], lanes[end])
    return SchematicLayout(
        reference=reference,
        abscissa=abscissa,
        x=x,
        stops=tuple(stops),
        xs=tuple(xs),
        lanes=lanes,
        connectors=connectors,
        spans=spans,
        gap_mm=gap,
        crowded=crowded,
        order=tuple(order),
    )
