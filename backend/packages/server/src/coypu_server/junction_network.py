"""The derived network of a mode (T-187, ADR 0020 §4) and its validation.

The network is derived, never stored: from one variant's designs of the mode (the active variant's unless
another is named, T-250, F220), derived tracks and the designs continuing from legs included, each one link
`<design id>` from `<design id>/start` to `<design id>/end`, and that variant's junctions on them, applied
with `apply_junctions` after their legs are named by their document design ids. Then the free ends are joined:
two ends within `JOIN_M` whose outward headings are opposite within `JOIN_RAD` become one `connection` node;
any other free end is a `buffer_stop`. Two ends within `NEAR_M` that are not joined are reported
(`topology.ends_not_joined`). A flagged junction is left out, its legs with it, and reported
(`topology.junction_flagged`).

`validate` runs `coypu_model.topology.graph.validate`, whose warnings are sentences, and gives each its key
and arguments; it adds the check the graph cannot make, a link's station range inside its design.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

from coypu_design.junctions import JunctionInfeasible, JunctionSolution, apply_junctions
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import to_xyz
from coypu_kernel.modes import Mode
from coypu_model.network import Junction, JunctionKind, Link, Network, Node
from coypu_model.topology import graph
from coypu_protocol import messages as wire
from coypu_server import junction_core, junction_messages
from coypu_server.session import ProjectState

JOIN_M = 1e-3
JOIN_RAD = 1e-6
NEAR_M = 1.0
STATION_TOLERANCE_M = 1e-6


@dataclass(frozen=True)
class Issue:
    key: str
    values: tuple
    node_id: str | None = None
    link_id: str | None = None

    def dto(self) -> wire.TopologyWarningDTO:
        args = junction_messages.named(self.key, self.values)
        return wire.TopologyWarningDTO(
            key=self.key,
            args=args,
            message=junction_messages.sentence(self.key, args),
            node_id=self.node_id,
            link_id=self.link_id,
        )


@dataclass(frozen=True)
class DerivedNetwork:
    network: Network
    alignments: dict[str, Alignment]  # by design id: every link's design
    issues: tuple[Issue, ...] = field(default=())


@dataclass(frozen=True)
class _End:
    node: str
    position: np.ndarray  # (E, N, H)
    outward: float  # the heading pointing away from the track, radians


def _wrap(angle: float) -> float:
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _end_of(link: Link, node: str, alignment: Alignment) -> _End:
    at_start = link.start_node == node
    station = link.s_start if at_start else link.s_end
    other = link.s_end if at_start else link.s_start
    heading = float(alignment.horizontal.heading(station)[0])
    outward = heading if station > other else heading + math.pi
    return _End(node, to_xyz(alignment, np.array([station]))[0], _wrap(outward))


def derive(project: ProjectState, mode: str, variant_id: str | None = None) -> DerivedNetwork:
    """The network of `mode` on the designs and junctions of `variant_id`, default the active variant."""
    variant = project.active_variant_id() if variant_id is None else variant_id
    try:
        mode_value = Mode(mode)
    except ValueError:
        raise junction_core.refused("topology.unknown_mode", (mode,)) from None
    designs = {
        design_id: entry
        for design_id, entry in sorted(junction_core.active_designs(project, variant).items())
        if entry.design.mode == mode_value and entry.generated is None
    }
    alignments: dict[str, Alignment] = {}
    nodes: list[Node] = []
    links: list[Link] = []
    for design_id, entry in designs.items():
        alignment = junction_core.evaluation(project, entry).alignment
        alignments[design_id] = alignment
        start, end = alignment.station_start, alignment.station_end
        points = to_xyz(alignment, np.array([start, end]))
        nodes.append(Node(f"{design_id}/start", tuple(float(v) for v in points[0])))
        nodes.append(Node(f"{design_id}/end", tuple(float(v) for v in points[1])))
        links.append(Link(design_id, design_id, f"{design_id}/start", f"{design_id}/end", start, end))
    base = Network(f"network/{mode}", mode_value, tuple(nodes), tuple(links))

    issues: list[Issue] = []
    solutions: dict[str, JunctionSolution] = {}
    for junction_id, (_row, record) in junction_core.rows(project, variant).items():
        if record.placement.main not in designs:
            continue
        if record.status != "ok":
            key, values = record.reason or ("junction.flagged", ())
            reason = junction_messages.sentence(key, junction_messages.named(key, values))
            issues.append(Issue("topology.junction_flagged", (junction_id, reason), node_id=None))
            continue
        try:
            solved = junction_core.solve_record(project, junction_id, record)
        except JunctionInfeasible as exc:
            issues.append(Issue("topology.junction_flagged", (junction_id, exc.key)))
            continue
        legs = record.leg_map()
        solutions[junction_id] = junction_core.named_legs(solved.solution, legs)
        for leg_id in legs.values():
            leg = project.design_entry(leg_id)
            if leg is not None:
                alignments[leg_id] = junction_core.evaluation(project, leg).alignment
    network = apply_junctions(base, solutions)
    network, joined = _join(network, alignments)
    return DerivedNetwork(network, alignments, tuple(issues) + joined)


def _join(network: Network, alignments: dict[str, Alignment]) -> tuple[Network, tuple[Issue, ...]]:
    """Free ends joined into connections, the rest made buffer stops; unreferenced nodes dropped."""
    degree: dict[str, int] = {}
    ends: dict[str, _End] = {}
    for link in network.links:
        for node in (link.start_node, link.end_node):
            degree[node] = degree.get(node, 0) + 1
    by_id = {node.id: node for node in network.nodes}
    for link in network.links:
        for node in (link.start_node, link.end_node):
            held = by_id.get(node)
            if held is not None and held.junction is None and degree[node] == 1 and node not in ends:
                ends[node] = _end_of(link, node, alignments[link.alignment_id])
    free = sorted(ends)
    issues: list[Issue] = []
    merged: dict[str, str] = {}
    for index, a in enumerate(free):
        for b in free[index + 1 :]:
            if a in merged or b in merged:
                continue
            gap = float(np.linalg.norm(ends[a].position[:2] - ends[b].position[:2]))
            if gap > NEAR_M:
                continue
            angle = abs(_wrap(ends[a].outward - ends[b].outward - math.pi))
            if gap <= JOIN_M and angle <= JOIN_RAD:
                merged[b] = a
                merged[a] = a
            else:
                issues.append(Issue("topology.ends_not_joined", (a, b, gap, angle), node_id=a))
    nodes: list[Node] = []
    for node in network.nodes:
        if degree.get(node.id, 0) == 0 or merged.get(node.id, node.id) != node.id:
            continue
        if node.id in merged:
            nodes.append(Node(node.id, node.position, Junction(JunctionKind.CONNECTION), node.name))
        elif node.id in ends:
            nodes.append(Node(node.id, node.position, Junction(JunctionKind.BUFFER_STOP), node.name))
        else:
            nodes.append(node)
    links = tuple(
        Link(
            link.id,
            link.alignment_id,
            merged.get(link.start_node, link.start_node),
            merged.get(link.end_node, link.end_node),
            link.s_start,
            link.s_end,
            link.name,
        )
        for link in network.links
    )
    return Network(network.id, network.mode, tuple(nodes), links, network.name), tuple(issues)


# --- validation -------------------------------------------------------------------------------------------

_PATTERNS: tuple[tuple[re.Pattern[str], str, tuple[str, ...]], ...] = (
    (re.compile(r"^duplicate entity id: node (\S+)$"), "topology.duplicate_id", ("node",)),
    (re.compile(r"^duplicate entity id: link (\S+)$"), "topology.duplicate_id", ("link",)),
    (re.compile(r"^link (\S+) has a dangling start node (\S+)$"), "topology.dangling_start", ("link", "-")),
    (re.compile(r"^link (\S+) has a dangling end node (\S+)$"), "topology.dangling_end", ("link", "-")),
    (re.compile(r"^link (\S+) has a zero-length station range$"), "topology.zero_length", ("link",)),
    (
        re.compile(r"^node (\S+) has degree (\d+) but no junction is declared$"),
        "topology.undeclared_junction",
        ("node", "-"),
    ),
    (
        re.compile(r"^node (\S+) is a (\S+) but has degree (\d+), expected (?:at least )?(\d+)$"),
        "topology.degree_mismatch",
        ("node", "-", "-", "-"),
    ),
)


def keyed(sentence: str) -> Issue:
    """A warning of `graph.validate` with its key and arguments, and the node or link it names."""
    for pattern, key, roles in _PATTERNS:
        match = pattern.match(sentence)
        if match is None:
            continue
        values = tuple(int(v) if v.isdigit() else v for v in match.groups())
        node = next((v for v, role in zip(values, roles, strict=True) if role == "node"), None)
        link = next((v for v, role in zip(values, roles, strict=True) if role == "link"), None)
        return Issue(
            key,
            values,
            node_id=None if node is None else str(node),
            link_id=None if link is None else str(link),
        )
    return Issue("topology.issue", (sentence,))


def validate(derived: DerivedNetwork) -> tuple[Issue, ...]:
    issues = [keyed(sentence) for sentence in graph.validate(derived.network)]
    for link in derived.network.links:
        alignment = derived.alignments.get(link.alignment_id)
        if alignment is None:
            continue
        lo, hi = sorted((link.s_start, link.s_end))
        if (
            lo < alignment.station_start - STATION_TOLERANCE_M
            or hi > alignment.station_end + STATION_TOLERANCE_M
        ):
            values = (
                link.id,
                link.alignment_id,
                link.s_start,
                link.s_end,
                alignment.station_start,
                alignment.station_end,
            )
            issues.append(Issue("topology.station_outside", values, link_id=link.id))
    issues.extend(derived.issues)
    return tuple(issues)


def network_dto(derived: DerivedNetwork, revision: int, mode: str) -> wire.NetworkGetResult:
    nodes = []
    for node in derived.network.nodes:
        junction = node.junction
        properties = {} if junction is None else dict(junction.properties)
        routes = tuple(
            wire.RouteDTO(str(a[0]), str(a[1]), str(b[0]), str(b[1])) for a, b in properties.get("routes", ())
        )
        nodes.append(
            wire.NetworkNodeDTO(
                id=node.id,
                kind="" if junction is None else str(junction.kind),
                position=(float(node.position[0]), float(node.position[1]), float(node.position[2])),
                routes=routes,
                junction=properties.get("junction"),
                role=properties.get("role"),
                slip_routes=tuple(properties.get("slip_routes", ())),
            )
        )
    links = tuple(
        wire.NetworkLinkDTO(
            link.id, link.alignment_id, link.start_node, link.end_node, link.s_start, link.s_end
        )
        for link in derived.network.links
    )
    return wire.NetworkGetResult(revision=revision, mode=mode, nodes=tuple(nodes), links=links)
