"""Where the nodes and the links lie: places, levels, lengths and depths (T-330, contract 3; ADR 0033 §2).

**A node** stands at its station and offset on its design, or at its plan point. Its invert follows from its
rule (`network.Level`), its top from the finished ground there or from a rule of its own.

**A link** with a geometry of its own is one line in plan (`straight`, through its points) or runs beside the
design of its two nodes (`along`): at each station its offset is linear between the offsets of the nodes. Its
bottom is linear in plan length between its two ends, each its node's invert and a drop over it. A
`section_ditch` is the ditch the corridor has between the stations of its nodes, and a `culvert` the barrel of
a structure.

**Length** is the length in plan. Beside a design it is the integral of `sqrt((1 - k y)² + y'²) ds`, with the
curvature `k` and the offset `y` taken in the middle of each step; the steps end at every element of the
design, where `k` jumps. A link longer than `MAX_LINK_M` is refused by the commands; one that a file holds
all the same is laid out in at most `MAX_STEPS` longer steps. **A gradient** is the fall over that length in
‰, positive in the direction of flow.

**The surface** is the finished ground of a corridor that is current, else the bare ground. Offsets are
horizontal and cant is ignored, as the earthworks take them (`earthworks.section_line`).

What cannot be known stays unknown (`None` or NaN) with its reason: nothing is guessed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

import numpy as np

from coypu_design.drainage.network import (
    ALONG,
    CULVERT,
    DITCH_LEVEL,
    LEFT,
    SECTION_DITCH,
    SURFACE,
    TRACK,
    Level,
    Link,
    Node,
)
from coypu_design.drainage.section_ditch import DitchLine
from coypu_design.earthworks import section_line
from coypu_design.trenches import STEP_M as ALONG_STEP_M
from coypu_design.trenches import Ground, dense, stations_between
from coypu_kernel.geometry.alignment import Alignment

STEP_M: Final = 2.0
"""The longest step of a straight link: where its depth is taken."""
MAX_LINK_M: Final = 10_000.0
"""The longest link with a geometry of its own that a command takes."""
MAX_STEPS: Final = 10_000
"""The most steps a link is laid out in, besides its own points and the ends of its design's elements."""
STATION_EPS_M: Final = 1e-6
LOST: Final = "lost_track"
NO_CORRIDOR: Final = "no_corridor"
NO_DITCH: Final = "no_ditch"
NO_CULVERT: Final = "no_culvert"


@dataclass(frozen=True, eq=False)
class Finished:
    """A corridor's finished ground: its heights at plan points (NaN beside it) and the box it lies in."""

    heights: Ground
    box: tuple[float, float, float, float]  # E from, N from, E to, N to


@dataclass(frozen=True)
class Barrel:
    """A structure's culvert: its two ends (E, N) and the inside bottom at each."""

    ends: tuple[tuple[float, float], tuple[float, float]]
    inverts: tuple[float, float]


@dataclass(frozen=True, eq=False)
class Site:
    """What the network is laid on. `ditches` holds the left and the right ditch of each design whose corridor
    is current, and `finished` its finished ground; `ground` is the bare ground, or None without terrain."""

    alignments: Mapping[str, Alignment] = field(default_factory=dict)
    ditches: Mapping[str, tuple[DitchLine, DitchLine]] = field(default_factory=dict)
    finished: Mapping[str, Finished] = field(default_factory=dict)
    ground: Ground | None = None
    barrels: Mapping[str, Barrel] = field(default_factory=dict)

    def ditch(self, alignment_id: str, side: str) -> DitchLine | None:
        both = self.ditches.get(alignment_id)
        return None if both is None else both[0 if side == LEFT else 1]

    def surface(self, plan: np.ndarray, first: str = "") -> np.ndarray:
        """The finished ground at plan points (n, 2), that of the design `first` before any other's, and the
        bare ground where no corridor has any."""
        e, n = plan[:, 0], plan[:, 1]
        out = np.full(len(plan), np.nan)
        order = sorted(self.finished, key=lambda design: (design != first, design))
        for design in order:
            finished = self.finished[design]
            lo_e, lo_n, hi_e, hi_n = finished.box
            open_rows = np.isnan(out) & (e >= lo_e) & (e <= hi_e) & (n >= lo_n) & (n <= hi_n)
            if open_rows.any():
                out[open_rows] = finished.heights(e[open_rows], n[open_rows])
        open_rows = np.isnan(out)
        if self.ground is not None and open_rows.any():
            out[open_rows] = self.ground(e[open_rows], n[open_rows])
        return out


@dataclass(frozen=True)
class PlacedNode:
    """A node in its place. `datum` is its design's level at its station. `reason` says why a level that is
    None is not known."""

    node: Node
    place: tuple[float, float] | None = None
    datum: float | None = None
    invert: float | None = None
    top: float | None = None
    surface: float | None = None
    reason: str = ""

    @property
    def depth(self) -> float | None:
        return None if self.top is None or self.invert is None else self.top - self.invert


def _known(value: float) -> float | None:
    return float(value) if math.isfinite(value) else None


def _level(rule: Level, datum: float | None, surface: float | None) -> float | None:
    base = {TRACK: datum, SURFACE: surface}.get(rule.basis, 0.0)
    return None if base is None else base + rule.value


def _stand(node: Node, site: Site) -> tuple[tuple[float, float], float | None] | None:
    """A node's plan point and its design's level there; None when it lost its design."""
    if not node.alignment_id:
        return (node.e, node.n), None
    alignment = site.alignments.get(node.alignment_id)
    if alignment is None or not (
        alignment.station_start - STATION_EPS_M <= node.s <= alignment.station_end + STATION_EPS_M
    ):
        return None
    s = min(max(node.s, alignment.station_start), alignment.station_end)
    e, n, ae, an, level = (float(v[0]) for v in section_line(alignment, np.array([s])))
    return (e + node.y * ae, n + node.y * an), level


def _raised(
    node: Node, place: tuple[float, float], datum: float | None, surface: float | None, site: Site
) -> PlacedNode:
    """A node with its levels, at its place under `surface`."""
    top = _level(node.top, datum, surface)
    if node.invert.basis != DITCH_LEVEL:
        return PlacedNode(node, place, datum, _level(node.invert, datum, None), top, surface)
    line = site.ditch(node.alignment_id, node.side)
    found = None if line is None else line.at(node.s)
    if found is None:
        reason = NO_CORRIDOR if line is None else NO_DITCH
        return PlacedNode(node, place, datum, None, top, surface, reason)
    return PlacedNode(node, place, datum, found[1] + node.invert.value, top, surface)


def place_nodes(nodes: Mapping[str, Node], site: Site) -> dict[str, PlacedNode]:
    """The places and the levels of nodes, by id. The surface is read once for all the nodes of a design."""
    stands = {key: _stand(node, site) for key, node in nodes.items()}
    groups: dict[str, list[str]] = {}
    for key, stand in stands.items():
        if stand is not None:
            groups.setdefault(nodes[key].alignment_id, []).append(key)
    placed = {key: PlacedNode(node, reason=LOST) for key, node in nodes.items()}
    for design, keys in groups.items():
        found = [stands[key] for key in keys]
        surface = site.surface(np.array([stand[0] for stand in found if stand is not None]), design)
        for key, stand, height in zip(keys, found, surface, strict=True):
            if stand is not None:
                placed[key] = _raised(nodes[key], *stand, _known(float(height)), site)
    return placed


def place_node(node: Node, site: Site) -> PlacedNode:
    """A node's place and levels."""
    return place_nodes({"": node}, site)[""]


@dataclass(frozen=True, eq=False)
class LaidLink:
    """A link laid out in the direction of flow: its bottom line (n, 3), the plan length and the station at
    each point (NaN off a design), and the surface over it, which for a section's ditch is its lower edge.
    A link that could not be laid out has no line, and `reason` says why; one whose levels alone are unknown
    has NaN heights."""

    link: Link
    form: str = ""
    values: Mapping[str, float] = field(default_factory=dict)
    line: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    along: np.ndarray = field(default_factory=lambda: np.zeros(0))
    station: np.ndarray = field(default_factory=lambda: np.zeros(0))
    surface: np.ndarray = field(default_factory=lambda: np.zeros(0))
    invert_from: float | None = None
    invert_to: float | None = None
    reason: str = ""

    @property
    def length(self) -> float | None:
        return float(self.along[-1]) if len(self.along) else None

    @property
    def gradient(self) -> float | None:
        """The fall in ‰ from the first end to the last; negative where the link rises."""
        length = self.length
        if self.invert_from is None or self.invert_to is None or not length:
            return None
        return 1000.0 * (self.invert_from - self.invert_to) / length

    @property
    def depths(self) -> tuple[float, float] | None:
        """The least and the greatest depth of the bottom below the surface; None where neither is known."""
        depth = self.surface - self.line[:, 2] if len(self.line) else np.zeros(0)
        depth = depth[np.isfinite(depth)]
        return (float(depth.min()), float(depth.max())) if len(depth) else None

    def at(self, distance: float) -> tuple[np.ndarray, float]:
        """The point (E, N, H) at a plan length from the first end, and its station."""
        point = np.array([np.interp(distance, self.along, self.line[:, k]) for k in range(3)])
        return point, float(np.interp(distance, self.along, self.station))

    def nearest(self, e: float, n: float) -> float:
        """The plan length from the first end to the point of the line nearest to a plan point."""
        return nearest(self.line[:, :2], self.along, e, n)[0]


def nearest(line: np.ndarray, along: np.ndarray, e: float, n: float) -> tuple[float, float]:
    """Where a plan line of two points or more comes nearest to a plan point: the plan length up to there, and
    how far it stays away."""
    start, step = line[:-1], np.diff(line, axis=0)
    rel = np.array([e, n]) - start
    square = np.einsum("ij,ij->i", step, step)
    share = np.clip(np.einsum("ij,ij->i", rel, step) / np.where(square > 0.0, square, 1.0), 0.0, 1.0)
    away = np.linalg.norm(rel - share[:, None] * step, axis=1)
    k = int(np.argmin(away))
    return float(along[k] + share[k] * (along[k + 1] - along[k])), float(away[k])


def _measured(plan: np.ndarray) -> np.ndarray:
    """The plan length up to each point of a line."""
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(plan, axis=0), axis=1))])


def _stepped(points: Sequence[tuple[float, float]]) -> np.ndarray:
    """A straight line through plan points in steps of `STEP_M`, or in longer ones where that would be more
    than `MAX_STEPS`."""
    corners = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    length = float(_measured(corners)[-1])
    return dense(points, max(STEP_M, length / MAX_STEPS)) if math.isfinite(length) else corners


def _beside(
    a: PlacedNode, b: PlacedNode, alignment: Alignment
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """The plan points, the plan length and the stations of a line beside a design; None where the two nodes
    stand at one station, so that it is straight."""
    sa, sb = a.node.s, b.node.s
    lo, hi = max(min(sa, sb), alignment.station_start), min(max(sa, sb), alignment.station_end)
    if hi - lo <= STATION_EPS_M:
        return None
    station = stations_between(alignment, lo, hi, max(ALONG_STEP_M, (hi - lo) / MAX_STEPS))
    if sa > sb:
        station = station[::-1]
    share = (station - sa) / (sb - sa)
    offset = a.node.y + share * (b.node.y - a.node.y)
    e, n, ae, an, _level_h = section_line(alignment, station)
    middle = 0.5 * (station[:-1] + station[1:])
    curvature = np.asarray(alignment.horizontal.curvature(middle), dtype=np.float64)
    step = np.diff(station)
    sideways = (b.node.y - a.node.y) / (sb - sa)
    stretch = np.hypot(1.0 - curvature * 0.5 * (offset[:-1] + offset[1:]), sideways)
    along = np.concatenate([[0.0], np.cumsum(np.abs(step) * stretch)])
    return np.column_stack([e + offset * ae, n + offset * an]), along, station


def _plan(
    link: Link, a: PlacedNode, b: PlacedNode, site: Site
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """The plan points, the plan length and the stations of a link with a geometry of its own; None when a
    node lost its place, or a link beside a design has not both its nodes on it."""
    if a.place is None or b.place is None:
        return None
    if link.course == ALONG:
        if not a.node.alignment_id or a.node.alignment_id != b.node.alignment_id:
            return None
        beside = _beside(a, b, site.alignments[a.node.alignment_id])
        if beside is not None:
            return beside
    plan = _stepped([a.place, *link.points, b.place])
    return plan, _measured(plan), np.full(len(plan), np.nan)


def surely_within(link: Link, a: Node, b: Node, site: Site, limit: float) -> bool:
    """Whether a link between two nodes of one design is no longer than `limit`, found without laying it out:
    a way at least as long leads to the axis, along it and out again. Beside the design the stations count at
    its sharpest curvature. Half the limit is asked for, since a file's stations can be shorter than its
    geometry. False says nothing."""
    alignment = site.alignments.get(a.alignment_id) if a.alignment_id == b.alignment_id else None
    if alignment is None or link.points:
        return False
    stretch = 1.0
    if link.course == ALONG:
        ends = ((seg.curvature_start, seg.curvature_end) for seg in alignment.horizontal.segments)
        sharpest = max((abs(k) for pair in ends for k in pair), default=0.0)
        stretch += sharpest * max(abs(a.y), abs(b.y))
    return abs(b.s - a.s) * stretch + abs(a.y) + abs(b.y) <= 0.5 * limit


def plan_length(link: Link, a: PlacedNode, b: PlacedNode, site: Site) -> float | None:
    """The plan length of a link; None when it cannot be laid out, or its line is not its own: that of a
    section's ditch or of a culvert."""
    found = None if link.kind in (SECTION_DITCH, CULVERT) else _plan(link, a, b, site)
    return None if found is None else float(found[1][-1])


def away_from(
    link: Link, a: PlacedNode, b: PlacedNode, site: Site, place: tuple[float, float]
) -> float | None:
    """How far a plan point lies beside a link; None where `plan_length` gives none."""
    found = None if link.kind in (SECTION_DITCH, CULVERT) else _plan(link, a, b, site)
    return None if found is None else nearest(found[0], found[1], *place)[1]


def _section_ditch(link: Link, a: PlacedNode, b: PlacedNode, site: Site) -> LaidLink:
    design = a.node.alignment_id
    held = site.ditch(design, link.side)
    if held is None:
        return LaidLink(link, reason=NO_CORRIDOR)
    lo, hi = sorted((a.node.s, b.node.s))
    found = held.between(lo, hi) if hi - lo > STATION_EPS_M else None
    if found is None:
        return LaidLink(link, reason=NO_DITCH)
    station, rows = found
    if a.node.s > b.node.s:
        station, rows = station[::-1], rows[::-1]
    e, n, ae, an, _level_h = section_line(site.alignments[design], station)
    plan = np.column_stack([e + rows[:, 0] * ae, n + rows[:, 0] * an])
    along = _measured(plan)
    line = np.column_stack([plan, rows[:, 1]])
    ends = float(line[0, 2]), float(line[-1, 2])
    return LaidLink(link, line=line, along=along, station=station, surface=rows[:, 2], **_ends(ends))


def _ends(both: tuple[float | None, float | None]) -> dict[str, float | None]:
    return {"invert_from": both[0], "invert_to": both[1]}


def _culvert(link: Link, a: PlacedNode, b: PlacedNode, site: Site) -> LaidLink:
    barrel = site.barrels.get(link.structure_id)
    if barrel is None:
        return LaidLink(link, reason=NO_CULVERT)
    ends = np.column_stack([np.array(barrel.ends), np.array(barrel.inverts)])
    if a.place is not None and b.place is not None:
        first, last = np.array(a.place), np.array(b.place)
        kept = np.linalg.norm(first - ends[0, :2]) + np.linalg.norm(last - ends[1, :2])
        turned = np.linalg.norm(first - ends[1, :2]) + np.linalg.norm(last - ends[0, :2])
        ends = ends[::-1] if turned < kept else ends
    plan = _stepped([tuple(ends[0, :2]), tuple(ends[1, :2])])
    along = _measured(plan)
    height = ends[0, 2] + along / along[-1] * (ends[1, 2] - ends[0, 2])
    return LaidLink(
        link,
        line=np.column_stack([plan, height]),
        along=along,
        station=np.full(len(plan), np.nan),
        surface=site.surface(plan, a.node.alignment_id),
        **_ends((float(ends[0, 2]), float(ends[1, 2]))),
    )


def lay_link(
    link: Link, a: PlacedNode, b: PlacedNode, form: str, values: Mapping[str, float], site: Site
) -> LaidLink:
    """A link between its two placed nodes. `form` and `values` are its part's."""
    if link.kind == CULVERT:
        return _culvert(link, a, b, site)
    if a.place is None or b.place is None:
        return LaidLink(link, form, values, reason=LOST)
    on_design = link.kind == SECTION_DITCH or link.course == ALONG
    if on_design and (not a.node.alignment_id or a.node.alignment_id != b.node.alignment_id):
        return LaidLink(link, form, values, reason=LOST)
    if link.kind == SECTION_DITCH:
        return replace(_section_ditch(link, a, b, site), form=form, values=values)
    found = _plan(link, a, b, site)
    assert found is not None  # its nodes have a place, and stand on one design where it runs beside it
    plan, along, station = found
    start = None if a.invert is None else a.invert + link.drop_from_m
    end = None if b.invert is None else b.invert + link.drop_to_m
    if start is None or end is None or not along[-1] > 0.0:
        height = np.full(len(plan), np.nan)
    else:
        height = start + along / along[-1] * (end - start)
    return LaidLink(
        link,
        form,
        values,
        np.column_stack([plan, height]),
        along,
        station,
        site.surface(plan, a.node.alignment_id),
        start,
        end,
        a.reason or b.reason,
    )


@dataclass(frozen=True, eq=False)
class Layout:
    """A network laid out, by id."""

    nodes: Mapping[str, PlacedNode]
    links: Mapping[str, LaidLink]


Forms = Mapping[str, tuple[str, Mapping[str, float]]]
"""The form and the values of the part of each node and link, by the entity's id; those without a part left
out."""


def lay_out(
    nodes: Mapping[str, Node],
    links: Mapping[str, Link],
    forms: Forms,
    site: Site,
    known: Mapping[str, PlacedNode] | None = None,
    only: Sequence[str] | None = None,
) -> Layout:
    """The nodes in their places and the links between them. `known` holds nodes placed already, and `only`
    names the links to lay out (all of them when None). A link whose node is not there is left out."""
    held = {key: placed for key, placed in (known or {}).items() if key in nodes}
    new = place_nodes({key: node for key, node in nodes.items() if key not in held}, site)
    placed = {key: held.get(key) or new[key] for key in nodes}
    laid = {}
    for link_id in links if only is None else only:
        link = links[link_id]
        a, b = placed.get(link.from_id), placed.get(link.to_id)
        if a is None or b is None:
            continue
        form, values = forms.get(link_id, ("", {}))
        laid[link_id] = lay_link(link, a, b, form, values, site)
    return Layout(placed, laid)
