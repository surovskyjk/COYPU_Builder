"""The network with its junctions (ADR 0020 §4): links cut at the junction nodes, and the legs' links added.

`apply_junctions(network, solutions)` takes the network of the plain tracks and the solutions by junction id,
and returns a new network:

- each junction node becomes a `Node` with id `<junction>/<node role>` and its `Junction`;
- each link on a track a junction node lies on is cut there; a cut link's pieces are `<link>@<node>`, named
  after the node each piece starts at;
- each leg that is not a slip route becomes links along its design (`alignment_id` is the leg design's id),
  cut at the junction nodes on it: `<junction>/<leg key>`, or `<junction>/<leg key>@<node>` when cut; a free
  leg end gets the node `<junction>/<leg key>/end`;
- every junction node's `Junction.properties["routes"]` lists its routes as pairs of link ends
  `(link id, "start" or "end")`, and a slip node's `properties["slip_routes"]` names the leg key of each route
  after the two straight ones, in order.

Ids are derived from the network's own ids and the junction and leg ids, so the same inputs give the same ids
and a re-solve with an unchanged placement keeps them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Final

from coypu_design.junctions.solve import AFTER, BEFORE, SLIP_ROUTE, JunctionSolution, leg_keys
from coypu_model.network import Junction, JunctionKind, Link, Network, Node

STATION_EPS_M: Final = 1e-9


def _node_id(junction_id: str, role: str) -> str:
    return f"{junction_id}/{role}"


def _cut(
    link: Link,
    cuts: list[tuple[float, str]],
    base: str,
) -> list[Link]:
    """`link` cut at the (station, node id) points inside it; a point at an end takes that end over."""
    forward = link.s_end >= link.s_start
    lo, hi = sorted((link.s_start, link.s_end))
    start_node, end_node = link.start_node, link.end_node
    inner: list[tuple[float, str]] = []
    for station, node in cuts:
        if abs(station - link.s_start) <= STATION_EPS_M:
            start_node = node
        elif abs(station - link.s_end) <= STATION_EPS_M:
            end_node = node
        elif lo < station < hi:
            inner.append((station, node))
    inner.sort(key=lambda item: item[0], reverse=not forward)
    if not inner:
        return [replace(link, start_node=start_node, end_node=end_node)]
    stations = [link.s_start, *(s for s, _ in inner), link.s_end]
    nodes = [start_node, *(n for _, n in inner), end_node]
    return [
        Link(
            f"{base}@{nodes[k]}",
            link.alignment_id,
            nodes[k],
            nodes[k + 1],
            stations[k],
            stations[k + 1],
            link.name,
        )
        for k in range(len(stations) - 1)
    ]


def apply_junctions(network: Network, solutions: Mapping[str, JunctionSolution]) -> Network:
    """The network with each junction's nodes, cuts and leg links (module docstring)."""
    cuts: dict[str, list[tuple[float, str]]] = {}
    new_nodes: list[Node] = []
    leg_links: list[Link] = []
    node_info: list[tuple[str, str, JunctionSolution, int]] = []
    leg_alignment: dict[tuple[str, str], str] = {}
    for junction_id in sorted(solutions):
        solution = solutions[junction_id]
        keys = leg_keys(solution.legs)
        leg_cuts: dict[str, list[tuple[float, str]]] = {}
        for key, leg in zip(keys, solution.legs, strict=True):
            if leg.role != SLIP_ROUTE:
                leg_cuts[key] = []
                leg_alignment[(junction_id, key)] = leg.design.id
        for index, node in enumerate(solution.nodes):
            node_id = _node_id(junction_id, node.role)
            node_info.append((junction_id, node_id, solution, index))
            for target, station in node.on:
                if target in leg_cuts:
                    leg_cuts[target].append((station, node_id))
                else:
                    cuts.setdefault(target, []).append((station, node_id))
        for key, leg in zip(keys, solution.legs, strict=True):
            if key not in leg_cuts:
                continue
            length = leg.design.vpis[-1].station
            points = sorted(leg_cuts[key])
            if not points or abs(points[0][0]) > STATION_EPS_M:
                start = f"{junction_id}/{key}/start"
                new_nodes.append(Node(start, _leg_point(leg, 0.0)))
                points.insert(0, (0.0, start))
            if abs(points[-1][0] - length) > STATION_EPS_M:
                end = f"{junction_id}/{key}/end"
                new_nodes.append(Node(end, _leg_point(leg, length)))
                points.append((length, end))
            base = f"{junction_id}/{key}"
            if len(points) == 2:
                leg_links.append(
                    Link(base, leg.design.id, points[0][1], points[1][1], points[0][0], points[1][0])
                )
                continue
            for k in range(len(points) - 1):
                leg_links.append(
                    Link(
                        f"{base}@{points[k][1]}",
                        leg.design.id,
                        points[k][1],
                        points[k + 1][1],
                        points[k][0],
                        points[k + 1][0],
                    )
                )

    links: list[Link] = []
    for link in network.links:
        track_cuts = cuts.get(link.alignment_id, [])
        links.extend(_cut(link, track_cuts, link.id) if track_cuts else [link])
    links.extend(leg_links)

    ends: dict[tuple[str, str, str], tuple[str, str]] = {}
    for link in links:
        ends[(link.alignment_id, link.start_node, AFTER if link.s_end >= link.s_start else BEFORE)] = (
            link.id,
            "start",
        )
        ends[(link.alignment_id, link.end_node, BEFORE if link.s_end >= link.s_start else AFTER)] = (
            link.id,
            "end",
        )

    junction_nodes: list[Node] = []
    for junction_id, node_id, solution, index in node_info:
        node = solution.nodes[index]
        keys = leg_keys(solution.legs)

        def alignment_of(target: str, junction_id: str = junction_id) -> str:
            return leg_alignment.get((junction_id, target), target)

        routes = tuple(
            tuple(ends.get((alignment_of(target), node_id, side), (target, side)) for target, side in route)
            for route in node.routes
        )
        properties: dict[str, object] = {"junction": junction_id, "role": node.role, "routes": routes}
        if node.kind is JunctionKind.SLIP:
            properties["slip_routes"] = tuple(
                k for k, leg in zip(keys, solution.legs, strict=True) if leg.role == SLIP_ROUTE
            )
        junction_nodes.append(Node(node_id, node.position, Junction(node.kind, properties)))

    return Network(
        network.id,
        network.mode,
        tuple(network.nodes) + tuple(junction_nodes) + tuple(new_nodes),
        tuple(links),
        network.name,
    )


def _leg_point(leg, station: float) -> tuple[float, float, float]:
    pis = leg.design.pis
    vpis = leg.design.vpis
    pi = pis[0] if station == 0.0 else pis[-1]
    height = vpis[0].height if station == 0.0 else vpis[-1].height
    return (float(pi.e), float(pi.n), float(height))


__all__ = ["apply_junctions"]
