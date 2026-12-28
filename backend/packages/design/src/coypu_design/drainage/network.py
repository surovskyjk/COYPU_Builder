"""The network: nodes, the links that carry water from one to another, and what follows from the ends alone
(T-330, ADR 0033 §1 and §3).

- **A node** is a place where water enters, turns, joins or leaves. It stands at a station `s` and an offset
  `y` (left positive) of a design, or at the plan point `(e, n)` when it has no design.
- **A link** runs from `from_id` to `to_id`; that order is the direction of flow its designer means.
- **A level** is a rule, not a height (`Level`): `absolute`, `track` (over the design's own level at the
  node's station) or `ditch` (over the bottom of the ditch the design's section has on the node's side); a
  node's `top` may also be `surface`, the finished ground.

A **system** is a set of links joined by nodes. It has its water's way out where a link runs into an `outfall`
or a `soakaway`. Nothing here needs a geometry, and nothing derived is stored.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from coypu_design.drainage.schema import (
    CHANNEL,
    DITCH,
    DRAIN,
    INLET,
    MANHOLE,
    OUTFALL,
    PIPE,
    SOAKAWAY,
)

JOINT: Final = "joint"
NODE_KINDS: Final = (MANHOLE, INLET, SOAKAWAY, OUTFALL, JOINT)
OUTLETS: Final = frozenset({OUTFALL, SOAKAWAY})
SECTION_DITCH: Final = "section_ditch"
CULVERT: Final = "culvert"
LINK_KINDS: Final = (SECTION_DITCH, DITCH, CHANNEL, DRAIN, PIPE, CULVERT)
OPEN_KINDS: Final = frozenset({SECTION_DITCH, DITCH, CHANNEL})
"""The links whose water is seen from above."""
BURIED_KINDS: Final = frozenset({DRAIN, PIPE})
OWN_KINDS: Final = (DITCH, CHANNEL, DRAIN, PIPE)
"""The links with a part and a geometry of their own."""
BENT_KINDS: Final = frozenset({DITCH, CHANNEL})
"""The links that may run through points of the plan."""

STRAIGHT: Final = "straight"
ALONG: Final = "along"
COURSES: Final = (STRAIGHT, ALONG)
DEFAULT_COURSE: Final[Mapping[str, str]] = {
    SECTION_DITCH: ALONG,
    DITCH: ALONG,
    CHANNEL: ALONG,
    DRAIN: ALONG,
    PIPE: STRAIGHT,
    CULVERT: STRAIGHT,
}

ABSOLUTE: Final = "absolute"
TRACK: Final = "track"
DITCH_LEVEL: Final = "ditch"
SURFACE: Final = "surface"
INVERT_BASES: Final = (ABSOLUTE, TRACK, DITCH_LEVEL)
TOP_BASES: Final = (SURFACE, ABSOLUTE, TRACK)
LEFT: Final = "L"
RIGHT: Final = "R"
SIDES: Final = (LEFT, RIGHT)


@dataclass(frozen=True)
class Level:
    """A level as a rule: `value` metres over its `basis`."""

    basis: str
    value: float = 0.0


@dataclass(frozen=True)
class Node:
    """A node as its row holds it. `part` is the SHA-256 of its part's text, or empty."""

    name: str
    kind: str
    part: str = ""
    parameters: tuple[tuple[str, float], ...] = ()
    alignment_id: str = ""
    s: float = 0.0
    y: float = 0.0
    e: float = 0.0
    n: float = 0.0
    invert: Level = Level(ABSOLUTE)
    top: Level = Level(SURFACE)
    receives: str = ""

    @property
    def side(self) -> str:
        """The side of its design the node lies on: the left for an offset of 0 or more."""
        return LEFT if self.y >= 0.0 else RIGHT


@dataclass(frozen=True)
class Link:
    """A link as its row holds it. `drop_from_m` and `drop_to_m` say how far its ends lie above the inverts of
    its nodes; `points` are plan points a ditch or a channel runs through between them."""

    name: str
    kind: str
    from_id: str
    to_id: str
    part: str = ""
    parameters: tuple[tuple[str, float], ...] = ()
    course: str = STRAIGHT
    points: tuple[tuple[float, float], ...] = ()
    drop_from_m: float = 0.0
    drop_to_m: float = 0.0
    side: str = ""
    structure_id: str = ""


@dataclass(frozen=True)
class System:
    """Links joined by nodes. `outlets` are its outfalls and soakaways that a link runs into."""

    nodes: tuple[str, ...]
    links: tuple[str, ...]
    outlets: tuple[str, ...]


def links_of(links: Mapping[str, Link]) -> dict[str, list[str]]:
    """The links at each node, by id, in the order of their ids."""
    found: dict[str, list[str]] = {}
    for link_id, link in sorted(links.items()):
        for end in dict.fromkeys((link.from_id, link.to_id)):
            found.setdefault(end, []).append(link_id)
    return found


def systems(nodes: Mapping[str, Node], links: Mapping[str, Link]) -> tuple[System, ...]:
    """The systems, by their first node. A node without a link is in none."""
    at = links_of(links)
    seen: set[str] = set()
    out: list[System] = []
    for start in sorted(at):
        if start in seen:
            continue
        held, waiting = {start}, [start]
        own: set[str] = set()
        while waiting:
            for link_id in at[waiting.pop()]:
                own.add(link_id)
                for end in (links[link_id].from_id, links[link_id].to_id):
                    if end not in held:
                        held.add(end)
                        waiting.append(end)
        seen |= held
        entered = {links[link_id].to_id for link_id in own}
        outlets = sorted(end for end in entered if end in nodes and nodes[end].kind in OUTLETS)
        out.append(System(tuple(sorted(held)), tuple(sorted(own)), tuple(outlets)))
    return tuple(out)


def loops(links: Mapping[str, Link]) -> tuple[tuple[str, ...], ...]:
    """The links that carry water round in a circle, one group to each knot of circles."""
    after: dict[str, list[tuple[str, str]]] = {}
    before: dict[str, list[str]] = {}
    for link_id, link in sorted(links.items()):
        after.setdefault(link.from_id, []).append((link.to_id, link_id))
        before.setdefault(link.to_id, []).append(link.from_id)
    order = _finish_order(after)
    group: dict[str, int] = {}
    for index, start in enumerate(reversed(order)):  # against the flow: each reach is one knot
        waiting = [start]
        while waiting:
            node = waiting.pop()
            if node in group:
                continue
            group[node] = index
            waiting.extend(end for end in before.get(node, ()) if end not in group)
    found: dict[int, list[str]] = {}
    for link_id, link in sorted(links.items()):
        if group[link.from_id] == group[link.to_id]:
            found.setdefault(group[link.from_id], []).append(link_id)
    return tuple(sorted(tuple(ids) for ids in found.values()))


def _finish_order(after: Mapping[str, Iterable[tuple[str, str]]]) -> list[str]:
    """The nodes in the order a walk down the flow leaves them."""
    done: list[str] = []
    seen: set[str] = set()
    ends = {end for targets in after.values() for end, _link in targets}
    for start in sorted({*after, *ends}):
        if start in seen:
            continue
        seen.add(start)
        path = [(start, iter(after.get(start, ())))]
        while path:
            node, targets = path[-1]
            step = next((end for end, _link in targets if end not in seen), None)
            if step is None:
                done.append(node)
                path.pop()
            else:
                seen.add(step)
                path.append((step, iter(after.get(step, ()))))
    return done
