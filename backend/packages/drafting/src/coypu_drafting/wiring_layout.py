"""The layout of the wiring scheme (T-282, contract 6): where each cabinet, consumer and feed is drawn, in
columns and rows. Pure and stable: the same network in any order gives the same layout.

**Groups.** The feeds are laid out system by system, in the order of the network's `systems`. The feeds of one
system that hang together are a tree with a root: the cabinet no other cabinet feeds, else the first cabinet,
else the first node. A cabinet that is the root in several systems is one box beside all its rows; any other
node appears once in each system it takes part in.

**Rows.** From the root each feed runs to the right on a row of its own, in the order of the consumers'
stations (those without one last, by name). A node's first onward feed keeps its row, so a chain is one
straight line; its others go down from the node, each below everything the one before it feeds. So every
node's part of the scheme is a block of whole rows, and no line of a tree crosses another.

**Loops.** A feed back to a node already drawn leaves its source to the right, goes down beyond the last
column of the block it closes, and returns on a row under that block. Several loops into one node nest, the
later one inside. Only a loop inside another that ends at a different node can cross it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

CABINET: Final = "cabinet"
OPEN: Final = "open"
"""The role of the end of a feed that joins no object there."""
GROUP_ROWS: Final = 0.7
"""The rows kept above a system's feeds for its name."""
ROOT_ROWS: Final = 0.5
"""The rows between two roots."""
DROP: Final = 0.04
"""The part of a column between two lines that leave a node downwards."""
TURN: Final = 0.12
"""How far beyond a block's last column its loops turn down, and how far apart, in columns."""
MAX_DEPTH: Final = 250


@dataclass(frozen=True)
class WiringNode:
    """A cabinet, a chamber or a consumer. `station` is the displayed order on its track, None without one."""

    id: str
    name: str
    role: str
    station: float | None = None
    track: str = ""


@dataclass(frozen=True)
class WiringFeed:
    """A cable between two nodes; an empty id is an open end."""

    id: str
    name: str
    system: str
    from_id: str
    to_id: str
    type: str = ""
    cores: int = 1
    length_m: float = 0.0


@dataclass(frozen=True)
class WiringNetwork:
    """The cabinets, the consumers and the cables of a variant, and its systems in drawing order."""

    nodes: tuple[WiringNode, ...]
    feeds: tuple[WiringFeed, ...]
    systems: tuple[str, ...]


@dataclass(frozen=True)
class NodePlace:
    """A node drawn at `column` and `row`; a root's box covers the rows to `last_row`."""

    node: WiringNode
    system: str
    column: int
    row: float
    last_row: float
    root: bool


@dataclass(frozen=True)
class FeedPlace:
    """A feed's orthogonal line in (column, row), and the straight part its text stands on: from the column
    `text_from`, on the row `text_row`."""

    feed: WiringFeed
    points: tuple[tuple[float, float], ...]
    text_from: float
    text_row: float


@dataclass(frozen=True)
class GroupPlace:
    """The name of a system over its feeds from one root."""

    system: str
    root: str
    row: float


@dataclass(frozen=True)
class WiringLayout:
    nodes: tuple[NodePlace, ...] = ()
    feeds: tuple[FeedPlace, ...] = ()
    groups: tuple[GroupPlace, ...] = ()
    columns: float = 0.0
    rows: float = 0.0
    cut: bool = False
    """Whether a chain longer than `MAX_DEPTH` was left out."""


def _order(node: WiringNode) -> tuple:
    return (node.station is None, node.track, node.station or 0.0, node.name, node.id)


@dataclass
class _Return:
    feed: WiringFeed
    row: float
    column: int


@dataclass
class _Tree:
    """The feeds of one system from one root, as they are placed."""

    nodes: dict[str, WiringNode]
    around: dict[str, list[WiringFeed]]
    system: str
    seen: dict[str, NodePlace] = field(default_factory=dict)
    used: set[str] = field(default_factory=set)
    returns: dict[str, list[_Return]] = field(default_factory=dict)
    out: list[FeedPlace] = field(default_factory=list)
    cut: bool = False

    def other(self, feed: WiringFeed, node: str) -> str:
        return feed.to_id if feed.from_id == node else feed.from_id

    def place(self, node: str, column: int, row: float, root: bool, depth: int = 0) -> tuple[float, float]:
        """Place a node and everything it feeds from `row` down. Returns the first free row under them and
        the last column they reach."""
        self.seen[node] = NodePlace(self.nodes[node], self.system, column, row, row, root)
        free, reach, own = row, float(column), True
        feeds = [feed for feed in self.around[node] if feed.id not in self.used]
        for feed in feeds:
            back = self.other(feed, node)
            if back in self.seen:
                self.used.add(feed.id)
                at = row if own else free
                self.returns.setdefault(back, []).append(_Return(feed, at, column))
                own, free = False, at + 1.0
        for feed in sorted(feeds, key=lambda f: (*_order(self.nodes[self.other(f, node)]), f.name, f.id)):
            child = self.other(feed, node)
            if feed.id in self.used or child in self.seen:
                continue
            if depth >= MAX_DEPTH:
                self.cut = True
                continue
            self.used.add(feed.id)
            at = row if own else free
            own = False
            below, far = self.place(child, column + 1, at, False, depth + 1)
            self.out.append(FeedPlace(feed, ((column, row), (column, at), (column + 1, at)), column, at))
            free, reach = below, max(reach, far)
            closing = sorted(self.returns.pop(node, []), key=lambda r: (r.row, r.column), reverse=True)
            for turn, item in enumerate(closing, start=1):
                x = far + TURN * turn
                points = (
                    (item.column, self.seen_row(item)),
                    (item.column, item.row),
                    (x, item.row),
                    (x, free),
                    (column, free),
                    (column, row),
                )
                self.out.append(FeedPlace(item.feed, points, column, free))
                free, reach = free + 1.0, max(reach, x)
        return max(free, row + 1.0), reach

    def seen_row(self, item: _Return) -> float:
        for end in (item.feed.from_id, item.feed.to_id):
            place = self.seen[end]
            if place.column == item.column and place.row <= item.row:
                return place.row
        return item.row


def _spread(feeds: Sequence[FeedPlace]) -> list[FeedPlace]:
    """The lines with those that leave one node downwards set apart, the deepest nearest the node, so that
    each passes the ones above it on their inner side."""
    down: dict[tuple[float, float], list[float]] = {}
    for item in feeds:
        for a, b in ((item.points[0], item.points[1]), (item.points[-1], item.points[-2])):
            if a[0] == b[0] and b[1] > a[1]:
                down.setdefault(a, []).append(b[1])
    out = []
    for item in feeds:
        points = list(item.points)
        for a, b in ((0, 1), (-1, -2)):
            start, end = points[a], points[b]
            if start[0] != end[0] or end[1] <= start[1]:
                continue
            rows = sorted(set(down[start]), reverse=True)
            x = start[0] + DROP * rows.index(end[1])
            points[a], points[b] = (x, start[1]), (x, end[1])
        kept = [p for k, p in enumerate(points) if k == 0 or p != points[k - 1]]
        out.append(FeedPlace(item.feed, tuple(kept), item.text_from, item.text_row))
    return out


def _components(ids: Sequence[str], feeds: Sequence[WiringFeed]) -> list[list[str]]:
    parent = {node: node for node in ids}

    def find(node: str) -> str:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for feed in feeds:
        parent[find(feed.to_id)] = find(feed.from_id)
    found: dict[str, list[str]] = {}
    for node in ids:
        found.setdefault(find(node), []).append(node)
    return list(found.values())


def _root(members: Sequence[str], nodes: dict[str, WiringNode], feeds: Sequence[WiringFeed]) -> str:
    order = sorted(members, key=lambda node: _order(nodes[node]))
    cabinets = [node for node in order if nodes[node].role == CABINET]
    fed = {feed.to_id for feed in feeds if nodes[feed.from_id].role == CABINET}
    return next((node for node in cabinets if node not in fed), (cabinets or order)[0])


def wiring_layout(network: WiringNetwork) -> WiringLayout:
    """The layout of a wiring network; empty for one without a feed."""
    nodes = {node.id: node for node in network.nodes}
    feeds = []
    for feed in sorted(network.feeds, key=lambda f: f.id):
        ends = []
        for side, end in (("from", feed.from_id), ("to", feed.to_id)):
            if end not in nodes:
                end = f"{OPEN}:{side}:{feed.id}"
                nodes[end] = WiringNode(end, "", OPEN)
            ends.append(end)
        values = (feed.id, feed.name, feed.system, *ends, feed.type, feed.cores, feed.length_m)
        if ends[0] != ends[1]:
            feeds.append(WiringFeed(*values))
    systems = [system for system in network.systems if any(f.system == system for f in feeds)]
    trees: list[tuple[str, str, list[WiringFeed]]] = []
    for system in systems:
        own = [feed for feed in feeds if feed.system == system]
        ids = sorted({end for feed in own for end in (feed.from_id, feed.to_id)})
        for members in _components(ids, own):
            held = set(members)
            inside = [feed for feed in own if feed.from_id in held]
            trees.append((_root(members, nodes, inside), system, inside))
    places: list[NodePlace] = []
    lines: list[FeedPlace] = []
    groups: list[GroupPlace] = []
    row, columns, cut = 0.0, 0.0, False
    for root in sorted({root for root, _s, _f in trees}, key=lambda node: _order(nodes[node])):
        first = row + GROUP_ROWS
        last = first
        for _root_id, system, inside in (tree for tree in trees if tree[0] == root):
            groups.append(GroupPlace(system, root, row))
            row += GROUP_ROWS
            around: dict[str, list[WiringFeed]] = {}
            for feed in inside:
                around.setdefault(feed.from_id, []).append(feed)
                around.setdefault(feed.to_id, []).append(feed)
            tree = _Tree(nodes, around, system)
            below, reach = tree.place(root, 0, row, True)
            lines.extend(_flattened(tree, root))
            places.extend(place for node, place in tree.seen.items() if node != root)
            last, row, columns, cut = below - 1.0, below, max(columns, reach), cut or tree.cut
        places.append(NodePlace(nodes[root], "", 0, first, last, True))
        row += ROOT_ROWS
    return WiringLayout(
        nodes=tuple(sorted(places, key=lambda p: (p.row, p.column, p.node.id))),
        feeds=tuple(sorted(lines, key=lambda line: (line.text_row, line.text_from, line.feed.id))),
        groups=tuple(groups),
        columns=columns,
        rows=max(row - ROOT_ROWS, 0.0),
        cut=cut,
    )


def _flattened(tree: _Tree, root: str) -> list[FeedPlace]:
    """A tree's lines, those at its root starting at the box on their own rows, the others spread."""
    at = tree.seen[root]
    spread = []
    direct = []
    for item in tree.out:
        points = list(item.points)
        changed = False
        for a, b in ((0, 1), (-1, -2)):
            if points[a] == (at.column, at.row) and points[b][0] == at.column:
                points[a] = points[b]
                changed = True
        kept = [p for k, p in enumerate(points) if k == 0 or p != points[k - 1]]
        moved = FeedPlace(item.feed, tuple(kept), item.text_from, item.text_row)
        (direct if changed and len(kept) <= 2 else spread).append(moved)
    return [*direct, *_spread(spread)]
