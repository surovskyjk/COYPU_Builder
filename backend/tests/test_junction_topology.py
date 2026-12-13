"""T-186 criterion 5: junctions in the network (ADR 0020 §4).

A small station: two parallel station tracks `up` and `down`, joined at both ends into a loop, and a track
`cross` that crosses `up` at 1:9. Every kind is placed on it in turn, and all of them together; `validate`
returns no warning, each junction node has the degree and the routes its kind needs, every route names link
ends that really meet at the node, and the ids survive a re-solve with an unchanged placement.
"""

from __future__ import annotations

import math
from functools import cache
from importlib import resources

import numpy as np
import pytest

from coypu_design.junctions import JunctionPlacement, apply_junctions, load_family, solve
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.modes import Mode
from coypu_model.network import JunctionKind, Link, Network, Node
from coypu_model.topology.graph import build_graph, validate

SPACING = 4.5
LENGTH = 1000.0
CROSS_AT = 600.0
ALPHA = math.atan2(1.0, 9.0)


@cache
def family(name: str):
    text = (
        (resources.files("coypu_design.junctions") / "catalogue" / f"{name}.yaml")
        .read_bytes()
        .decode("utf-8")
    )
    return load_family(text)


def tracks() -> dict[str, Alignment]:
    up = Alignment.flat(HorizontalAlignment((Line(0.0, 0.0, 0.0, LENGTH),)))
    down = Alignment.flat(HorizontalAlignment((Line(0.0, SPACING, 0.0, LENGTH),)))
    start = np.array([CROSS_AT, 0.0]) - 200.0 * np.array([math.cos(-ALPHA), math.sin(-ALPHA)])
    cross = Alignment.flat(HorizontalAlignment((Line(float(start[0]), float(start[1]), -ALPHA, 400.0),)))
    return {"up": up, "down": down, "cross": cross}


def station_network() -> Network:
    nodes = (
        Node("west", (-20.0, 2.25, 0.0)),
        Node("up_west", (0.0, 0.0, 0.0)),
        Node("up_east", (LENGTH, 0.0, 0.0)),
        Node("down_west", (0.0, SPACING, 0.0)),
        Node("down_east", (LENGTH, SPACING, 0.0)),
        Node("cross_start", (0.0, 0.0, 0.0)),
        Node("cross_end", (0.0, 0.0, 0.0)),
    )
    links = (
        Link("up", "up", "up_west", "up_east", 0.0, LENGTH),
        Link("down", "down", "down_west", "down_east", 0.0, LENGTH),
        Link("loop_west_up", "loop_west", "west", "up_west", 0.0, 20.0),
        Link("loop_west_down", "loop_west_2", "west", "down_west", 0.0, 20.0),
        Link("loop_east", "loop_east", "up_east", "down_east", 0.0, 30.0),
        Link("cross", "cross", "cross_start", "cross_end", 0.0, 400.0),
    )
    network = Network("station", Mode.HEAVY_RAIL, nodes, links)
    assert validate(network) == []
    return network


TURNOUT = "heavy_rail_turnout_r300_1in9"
CASES = {
    "turnout": (TURNOUT, JunctionPlacement("turnout", "up", 300.0, "left", 1)),
    "symmetrical_turnout": (
        "heavy_rail_symmetrical_r500_1in9",
        JunctionPlacement("symmetrical_turnout", "up", 300.0),
    ),
    "crossover": (
        "heavy_rail_crossover_r300_1in9",
        JunctionPlacement("crossover", "up", 200.0, "left", 1, "down"),
    ),
    "scissors": (
        "heavy_rail_scissors_r300_1in9",
        JunctionPlacement("scissors", "up", 200.0, "left", 1, "down"),
    ),
    "diamond": ("heavy_rail_diamond_1in9", JunctionPlacement("diamond", "up", CROSS_AT, second="cross")),
    "single_slip": (
        "heavy_rail_single_slip_1in9_r190",
        JunctionPlacement("single_slip", "up", CROSS_AT, second="cross"),
    ),
    "double_slip": (
        "heavy_rail_double_slip_1in9_r190",
        JunctionPlacement("double_slip", "up", CROSS_AT, second="cross"),
    ),
}
# node role: (kind, degree, routes)
EXPECTED = {
    "turnout": {"turnout": (JunctionKind.TURNOUT, 3, 2)},
    # mid-track, the main track also runs on past the toe without a route through it (see the test below)
    "symmetrical_turnout": {"turnout": (JunctionKind.TURNOUT, 4, 2)},
    "crossover": {"turnout": (JunctionKind.TURNOUT, 3, 2), "turnout_2": (JunctionKind.TURNOUT, 3, 2)},
    "scissors": {
        "turnout": (JunctionKind.TURNOUT, 3, 2),
        "turnout_2": (JunctionKind.TURNOUT, 3, 2),
        "turnout_3": (JunctionKind.TURNOUT, 3, 2),
        "turnout_4": (JunctionKind.TURNOUT, 3, 2),
        "crossing": (JunctionKind.CROSSING, 4, 2),
    },
    "diamond": {"crossing": (JunctionKind.CROSSING, 4, 2)},
    "single_slip": {"slip": (JunctionKind.SLIP, 4, 3)},
    "double_slip": {"slip": (JunctionKind.SLIP, 4, 4)},
}


def solved(kind: str):
    name, placement = CASES[kind]
    turnout = family(TURNOUT) if kind in ("crossover", "scissors") else None
    return solve(family(name), placement, tracks(), turnout_family=turnout)


def check_routes(network: Network, node: Node) -> None:
    links = {link.id: link for link in network.links}
    for route in node.junction.properties["routes"]:
        assert len(route) == 2
        for link_id, end in route:
            link = links[link_id]
            assert (link.start_node if end == "start" else link.end_node) == node.id
        assert route[0] != route[1]


@pytest.mark.parametrize("kind", sorted(CASES))
def test_every_kind_gives_a_valid_network_with_the_degrees_and_routes_it_needs(kind):
    network = apply_junctions(station_network(), {"j1": solved(kind)})
    assert validate(network) == []
    graph = build_graph(network)
    junctions = {node.id: node for node in network.nodes if node.junction is not None}
    assert set(junctions) == {f"j1/{role}" for role in EXPECTED[kind]}
    for role, (junction_kind, degree, routes) in EXPECTED[kind].items():
        node = junctions[f"j1/{role}"]
        assert node.junction.kind is junction_kind
        assert graph.degree(node.id) == degree
        assert len(node.junction.properties["routes"]) == routes
        assert node.junction.properties["junction"] == "j1"
        assert node.junction.properties["role"] == role
        check_routes(network, node)


def test_a_slip_names_its_slip_routes():
    single = apply_junctions(station_network(), {"j1": solved("single_slip")})
    double = apply_junctions(station_network(), {"j1": solved("double_slip")})
    node = next(n for n in single.nodes if n.id == "j1/slip")
    assert node.junction.properties["slip_routes"] == ("slip_route",)
    node = next(n for n in double.nodes if n.id == "j1/slip")
    assert node.junction.properties["slip_routes"] == ("slip_route", "slip_route_2")


def test_a_turnout_cuts_its_track_and_adds_its_leg_with_derived_ids():
    network = apply_junctions(station_network(), {"j1": solved("turnout")})
    ids = {link.id for link in network.links}
    assert {"up@up_west", "up@j1/turnout", "j1/diverging"} <= ids
    assert "up" not in ids
    by_id = {link.id: link for link in network.links}
    assert by_id["up@up_west"].s_end == pytest.approx(300.0, abs=1e-12)
    assert by_id["up@j1/turnout"].s_start == pytest.approx(300.0, abs=1e-12)
    leg = by_id["j1/diverging"]
    assert (leg.start_node, leg.end_node) == ("j1/turnout", "j1/diverging/end")


def test_a_symmetrical_turnout_where_its_track_ends_has_degree_three():
    network = station_network()
    links = tuple(
        Link("up", "up", "up_west", "up_end", 0.0, 300.0) if link.id == "up" else link
        for link in network.links
        if link.id != "loop_east"
    )
    network = Network(network.id, network.mode, (*network.nodes, Node("up_end", (300.0, 0.0, 0.0))), links)
    result = apply_junctions(network, {"j1": solved("symmetrical_turnout")})
    assert validate(result) == []
    node = next(n for n in result.nodes if n.id == "j1/turnout")
    assert build_graph(result).degree(node.id) == 3
    assert len(node.junction.properties["routes"]) == 2
    check_routes(result, node)


def test_all_kinds_together_give_a_valid_network():
    placements = {
        "a": solved("turnout"),
        "b": solve(
            family("heavy_rail_crossover_r300_1in9"),
            JunctionPlacement("crossover", "up", 100.0, "left", 1, "down"),
            tracks(),
            turnout_family=family(TURNOUT),
        ),
        "c": solved("double_slip"),
        "d": solve(
            family("heavy_rail_scissors_r300_1in9"),
            JunctionPlacement("scissors", "up", 750.0, "left", 1, "down"),
            tracks(),
            turnout_family=family(TURNOUT),
        ),
    }
    network = apply_junctions(station_network(), placements)
    assert validate(network) == []
    junction_nodes = [node for node in network.nodes if node.junction is not None]
    assert len(junction_nodes) == 1 + 2 + 1 + 5
    for node in junction_nodes:
        check_routes(network, node)


@pytest.mark.parametrize("kind", sorted(CASES))
def test_ids_are_stable_after_a_re_solve_with_an_unchanged_placement(kind):
    first = apply_junctions(station_network(), {"j1": solved(kind)})
    second = apply_junctions(station_network(), {"j1": solved(kind)})
    assert [link.id for link in first.links] == [link.id for link in second.links]
    assert [node.id for node in first.nodes] == [node.id for node in second.nodes]
    assert first == second
