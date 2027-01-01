"""The checks of the drainage that need no limit (T-330, contract 7; ADR 0033 §8): pure, over a network laid
out by `levels`.

- `drainage.no_outlet`: a system from which no link runs into an outfall or a soakaway;
- `drainage.loop`: links that carry the water round in a circle;
- `drainage.runs_back`: a link whose lower end is its upstream one;
- `drainage.low_point`: a joint lower than every neighbour, or a section's ditch that sinks below both its
  ends: water stands there;
- `drainage.above_ground`: a pipe whose crown comes out of the ground, or a shaft whose top is set above it.
  The last `OPEN_END_M` before an outfall or an open ditch, where a pipe comes to light by intent, are left
  out;
- `drainage.cut_by_structure`: a link through the range a bridge or a tunnel clears, within `BESIDE_M` of the
  axis; a section's ditch along a retaining wall on its side; or a trench or a ditch that meets such a wall;
- `drainage.lost_track`: a node whose design is gone or no longer reaches its station;
- `drainage.no_corridor`: a design whose ditches have no level because it has no current corridor;
- `drainage.no_ditch`: a node or a link that names a ditch where the corridor has none.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_design.drainage import levels
from coypu_design.drainage.levels import LaidLink, Layout
from coypu_design.drainage.network import (
    BURIED_KINDS,
    CULVERT,
    JOINT,
    OPEN_KINDS,
    OUTFALL,
    SECTION_DITCH,
    SURFACE,
    Link,
    Node,
    System,
    links_of,
    loops,
    systems,
)
from coypu_design.drainage.part import SHAFTS, crown
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy

NO_OUTLET: Final = "drainage.no_outlet"
LOOP: Final = "drainage.loop"
RUNS_BACK: Final = "drainage.runs_back"
LOW_POINT: Final = "drainage.low_point"
ABOVE_GROUND: Final = "drainage.above_ground"
CUT_BY_STRUCTURE: Final = "drainage.cut_by_structure"
LOST_TRACK: Final = "drainage.lost_track"
NO_CORRIDOR: Final = "drainage.no_corridor"
NO_DITCH: Final = "drainage.no_ditch"
KEYS: Final = (
    NO_OUTLET,
    LOOP,
    RUNS_BACK,
    LOW_POINT,
    ABOVE_GROUND,
    CUT_BY_STRUCTURE,
    LOST_TRACK,
    NO_CORRIDOR,
    NO_DITCH,
)
LEVEL_EPS_M: Final = 0.001
SAG_M: Final = 0.01
"""How far a section's ditch sinks below its lower end before water stands in it."""
PROUD_M: Final = 0.05
"""How far a shaft's top may stand over the ground."""
OPEN_END_M: Final = 5.0
BESIDE_M: Final = 10.0
RETAINING: Final = "wall"


@dataclass(frozen=True)
class DrainageIssue:
    """What a check found: its key, its named values, the node or the link, and where on a design."""

    key: str
    args: Mapping[str, Any]
    node_id: str = ""
    link_id: str = ""
    alignment_id: str = ""
    s_from: float | None = None
    s_to: float | None = None


@dataclass(frozen=True, eq=False)
class StructureRange:
    """What a structure takes of a design: the range a bridge or a tunnel clears, or a retaining wall's on the
    side `side`. `face` holds the wall's stations and offsets where the corridor gives them."""

    id: str
    name: str
    kind: str
    alignment_id: str
    s_from: float
    s_to: float
    side: str = ""
    face: tuple[np.ndarray, np.ndarray] | None = None


@dataclass(frozen=True, eq=False)
class DrainageView:
    """What the checks read: a network, its layout, the designs with their names, and the structures."""

    nodes: Mapping[str, Node]
    links: Mapping[str, Link]
    layout: Layout
    tracks: Mapping[str, Alignment] = field(default_factory=dict)
    names: Mapping[str, str] = field(default_factory=dict)
    structures: Sequence[StructureRange] = ()

    def systems(self) -> tuple[System, ...]:
        return systems(self.nodes, self.links)


def _at(view: DrainageView, node_id: str) -> dict[str, Any]:
    """Where on a design a node stands, for its issue."""
    node = view.nodes[node_id]
    if not node.alignment_id or view.layout.nodes[node_id].reason == levels.LOST:
        return {}
    return {"alignment_id": node.alignment_id, "s_from": node.s, "s_to": node.s}


def _range(view: DrainageView, link_id: str) -> dict[str, Any]:
    """The stations of a link whose two nodes stand on one design."""
    link = view.links[link_id]
    a, b = _at(view, link.from_id), _at(view, link.to_id)
    if not a or not b or a["alignment_id"] != b["alignment_id"]:
        return a or b
    lo, hi = sorted((a["s_from"], b["s_from"]))
    return {"alignment_id": a["alignment_id"], "s_from": lo, "s_to": hi}


def _ways_out(view: DrainageView) -> list[DrainageIssue]:
    out = []
    for system in view.systems():
        if not system.outlets:
            args = {"count": len(system.links), "name": view.links[system.links[0]].name}
            out.append(
                DrainageIssue(NO_OUTLET, args, link_id=system.links[0], **_range(view, system.links[0]))
            )
    for ids in loops(view.links):
        args = {"count": len(ids), "name": view.links[ids[0]].name}
        out.append(DrainageIssue(LOOP, args, link_id=ids[0], **_range(view, ids[0])))
    return out


def _falls(view: DrainageView) -> list[DrainageIssue]:
    out = []
    for link_id, laid in view.layout.links.items():
        a, b = laid.invert_from, laid.invert_to
        if a is None or b is None:
            continue
        if b - a > LEVEL_EPS_M:
            args = {"name": laid.link.name, "value": b - a}
            out.append(DrainageIssue(RUNS_BACK, args, link_id=link_id, **_range(view, link_id)))
        if laid.link.kind != SECTION_DITCH:
            continue
        low = int(np.argmin(laid.line[:, 2]))
        if min(a, b) - float(laid.line[low, 2]) > SAG_M:
            at = float(laid.station[low])
            args = {"name": laid.link.name, "value": min(a, b) - float(laid.line[low, 2])}
            held = view.nodes[laid.link.from_id].alignment_id
            out.append(DrainageIssue(LOW_POINT, args, link_id=link_id, alignment_id=held, s_from=at, s_to=at))
    return out


def _low_points(view: DrainageView, at: Mapping[str, Sequence[str]]) -> list[DrainageIssue]:
    out = []
    for node_id, node in view.nodes.items():
        level = view.layout.nodes[node_id].invert
        if node.kind != JOINT or level is None or not at.get(node_id):
            continue
        rises = []
        for link_id in at[node_id]:
            laid = view.layout.links.get(link_id)
            if laid is None or laid.invert_from is None or laid.invert_to is None:
                rises = []
                break
            far = laid.invert_to if laid.link.from_id == node_id else laid.invert_from
            rises.append(far - level)
        if rises and min(rises) > LEVEL_EPS_M:
            args = {"name": node.name, "value": min(rises)}
            out.append(DrainageIssue(LOW_POINT, args, node_id=node_id, **_at(view, node_id)))
    return out


def _opens(view: DrainageView, node_id: str, at: Mapping[str, Sequence[str]]) -> bool:
    """Whether a pipe comes to light at a node: an outfall, or an open ditch or channel that starts there."""
    return view.nodes[node_id].kind == OUTFALL or any(
        view.links[link_id].kind in OPEN_KINDS and view.links[link_id].from_id == node_id
        for link_id in at[node_id]
    )


def _above(view: DrainageView, at: Mapping[str, Sequence[str]]) -> list[DrainageIssue]:
    out = []
    for link_id, laid in view.layout.links.items():
        if laid.link.kind not in BURIED_KINDS or not len(laid.line):
            continue
        over = laid.line[:, 2] + crown(laid.form, laid.values) - laid.surface
        buried = np.ones(len(over), dtype=bool)
        if _opens(view, laid.link.from_id, at):
            buried &= laid.along > OPEN_END_M
        if _opens(view, laid.link.to_id, at):
            buried &= laid.along < laid.along[-1] - OPEN_END_M
        over = over[buried & np.isfinite(over)]
        if len(over) and float(over.max()) > LEVEL_EPS_M:
            args = {"name": laid.link.name, "value": float(over.max())}
            out.append(DrainageIssue(ABOVE_GROUND, args, link_id=link_id, **_range(view, link_id)))
    for node_id, placed in view.layout.nodes.items():
        node = placed.node
        if node.kind not in SHAFTS or node.top.basis == SURFACE:
            continue
        if placed.top is not None and placed.surface is not None and placed.top - placed.surface > PROUD_M:
            args = {"name": node.name, "value": placed.top - placed.surface}
            out.append(DrainageIssue(ABOVE_GROUND, args, node_id=node_id, **_at(view, node_id)))
    return out


def _beside(view: DrainageView, laid: LaidLink, item: StructureRange) -> tuple[np.ndarray, np.ndarray]:
    """The stations and offsets of a link's points on the design of a structure, those beside its ends left
    out."""
    alignment = view.tracks[item.alignment_id]
    if not len(laid.line):
        return np.zeros(0), np.zeros(0)
    plan = laid.line[:, :2]
    ends = np.asarray(
        alignment.horizontal.point(np.array([item.s_from, 0.5 * (item.s_from + item.s_to), item.s_to]))
    )
    reach = (item.s_to - item.s_from) + BESIDE_M
    if (plan.max(axis=0) < ends.min(axis=0) - reach).any() or (
        plan.min(axis=0) > ends.max(axis=0) + reach
    ).any():
        return np.zeros(0), np.zeros(0)
    s, y = project_xy(alignment, plan)
    foot = np.asarray(alignment.horizontal.point(s), dtype=np.float64)
    square = np.abs(np.linalg.norm(plan - foot, axis=1) - np.abs(y)) < 1e-3
    return s[square], y[square]


def _is_cut(view: DrainageView, laid: LaidLink, item: StructureRange) -> bool:
    link = laid.link
    if link.kind == SECTION_DITCH:
        a, b = view.nodes[link.from_id], view.nodes[link.to_id]
        lo, hi = sorted((a.s, b.s))
        meets = lo < item.s_to - LEVEL_EPS_M and hi > item.s_from + LEVEL_EPS_M
        return meets and a.alignment_id == item.alignment_id and item.side in ("", link.side)
    s, y = _beside(view, laid, item)
    inside = (s > item.s_from) & (s < item.s_to)
    if not inside.any():
        return False
    if item.kind != RETAINING:
        return bool((np.abs(y[inside]) <= BESIDE_M).any())
    if item.face is None:
        return False
    v = laid.values
    half = 0.5 * v.get("trench_width_m", v.get("bottom_width_m", v.get("inner_width_m", 0.0)))
    beyond = y[inside] - np.interp(s[inside], item.face[0], item.face[1])
    return bool((np.abs(beyond) <= half).any() or beyond.min() < 0.0 < beyond.max())


def _structures(view: DrainageView) -> list[DrainageIssue]:
    out = []
    for link_id, laid in view.layout.links.items():
        if laid.link.kind == CULVERT or laid.reason == levels.LOST:
            continue
        for item in view.structures:
            if item.alignment_id in view.tracks and _is_cut(view, laid, item):
                args = {"name": laid.link.name, "kind": item.kind, "structure": item.name}
                place = {"alignment_id": item.alignment_id, "s_from": item.s_from, "s_to": item.s_to}
                out.append(DrainageIssue(CUT_BY_STRUCTURE, args, link_id=link_id, **place))
    return out


def _unknown(view: DrainageView) -> list[DrainageIssue]:
    """What has no place or no level, and why: one issue for a node, and one for a design without a
    corridor."""
    out: list[DrainageIssue] = []
    unbuilt: dict[str, DrainageIssue] = {}

    def without(design: str, **where: Any) -> None:
        args = {"track": view.names.get(design, "")}
        unbuilt.setdefault(design, DrainageIssue(NO_CORRIDOR, args, alignment_id=design, **where))

    for node_id, placed in view.layout.nodes.items():
        node = placed.node
        if placed.reason == levels.LOST:
            out.append(DrainageIssue(LOST_TRACK, {"name": node.name}, node_id=node_id))
        elif placed.reason == levels.NO_CORRIDOR:
            without(node.alignment_id, node_id=node_id)
        elif placed.reason == levels.NO_DITCH:
            out.append(DrainageIssue(NO_DITCH, {"name": node.name}, node_id=node_id, **_at(view, node_id)))
    for link_id, laid in view.layout.links.items():
        design = view.nodes[laid.link.from_id].alignment_id
        if laid.link.kind == SECTION_DITCH and laid.reason == levels.NO_CORRIDOR:
            without(design, link_id=link_id)
        elif laid.link.kind == SECTION_DITCH and laid.reason == levels.NO_DITCH:
            ends = (laid.link.from_id, laid.link.to_id)
            if any(view.layout.nodes[end].reason == levels.NO_DITCH for end in ends):
                continue  # its node says so
            args = {"name": laid.link.name}
            out.append(DrainageIssue(NO_DITCH, args, link_id=link_id, **_range(view, link_id)))
        elif laid.reason == levels.NO_CULVERT:
            args = {"name": laid.link.name}
            out.append(DrainageIssue(LOST_TRACK, args, link_id=link_id, **_range(view, link_id)))
    return [*out, *(unbuilt[design] for design in sorted(unbuilt))]


def check(view: DrainageView) -> tuple[DrainageIssue, ...]:
    """The issues of a network."""
    at = links_of(view.links)
    return (
        *_ways_out(view),
        *_falls(view),
        *_low_points(view, at),
        *_above(view, at),
        *_structures(view),
        *_unknown(view),
    )
