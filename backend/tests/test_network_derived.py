"""T-187 criterion 6: the derived network (`network.get`, `topology.validate`).

A station loop of four designs on Kralupy: the main track `A`, its T-178 parallel `P` at 4.0 m, a crossover
between them at one end of the loop, and at the other end a turnout on each track whose diverging legs a third
design `S` joins; a fourth design `R` runs on from the end of `A`. The network has the node degrees and the
routes its junctions need, its free ends are buffer stops, its joined ends connections, and `validate` has
nothing to say. A gap of 2 mm between two ends is reported and not joined."""

from __future__ import annotations

import math

import numpy as np

from coypu_kernel.lrs import project_xy
from coypu_model.network import Link, Network, Node
from coypu_server import junction_core, junction_network
from coypu_server.session import Session
from fixtures.synthetic.junctions import heading_on, kralupy_tracks, place, point_on, station_end
from fixtures.synthetic.placement import kralupy, ok, refused

CROSSOVER = "heavy_rail_crossover_r300_1in9"
TURNOUT = "heavy_rail_turnout_r300_1in9"
CROSSOVER_AT = 1500.0
TURNOUT_AT = 3000.0
EXTENSION_M = 100.0


def _project(session: Session):
    project = session.project
    assert project is not None
    return project


def _end(session: Session, design: str) -> tuple[np.ndarray, float]:
    """The (E, N) point and heading at a design's end."""
    end = station_end(session, design)
    e, n, _h = point_on(session, design, end)
    return np.array([e, n]), heading_on(session, design, end)


def _diverging(placed: dict) -> str:
    (leg,) = placed["legs"].values()
    return leg


async def _straight(session: Session, start: np.ndarray, end: np.ndarray, height: float, **extra) -> str:
    length = float(np.hypot(*(end - start)))
    created = await ok(
        session,
        "design.create",
        {
            "name": extra.pop("name", "Straight"),
            "mode": "heavy_rail",
            "pis": [{"e": float(start[0]), "n": float(start[1])}, {"e": float(end[0]), "n": float(end[1])}],
            "vpis": [{"station": 0.0, "height": height}, {"station": length, "height": height}],
            **extra,
        },
    )
    return created["design_id"]


async def _facing_turnout(session: Session, parallel: str, first_leg: str) -> dict:
    """A turnout on the parallel, facing back towards the main track, whose diverging leg ends on the line the
    first turnout's diverging leg ends on: moved along the parallel until it does."""
    project = _project(session)
    p1, heading = _end(session, first_leg)
    along = np.array([math.cos(heading), math.sin(heading)])
    guess = p1 + 30.0 * along
    alignment = junction_core.evaluation(project, project.design_entry(parallel)).alignment
    station = float(project_xy(alignment, guess[None, :])[0][0]) + 30.0
    placed = await place(session, TURNOUT, parallel, station, hand="left", direction=-1)
    for _ in range(3):
        p2, _ = _end(session, _diverging(placed))
        miss = _cross(along, p2 - p1)
        tangent = heading_on(session, parallel, station)
        rate = _cross(along, np.array([math.cos(tangent), math.sin(tangent)]))
        station -= miss / rate
        await ok(session, "junction.set", {"id": placed["junction_id"], "station": station})
    p2, _ = _end(session, _diverging(placed))
    assert abs(_cross(along, p2 - p1)) < 1e-9
    return placed


async def _station_loop(tmp_path) -> tuple[Session, dict[str, str], dict[str, dict]]:
    session, a, p = await kralupy_tracks(tmp_path / "loop.coypub")
    crossover = await place(session, CROSSOVER, a, CROSSOVER_AT, hand="left", second=p)
    first = await place(session, TURNOUT, a, TURNOUT_AT, hand="left")
    second = await _facing_turnout(session, p, _diverging(first))
    leg_1, leg_2 = _diverging(first), _diverging(second)
    start, _ = _end(session, leg_1)
    end, _ = _end(session, leg_2)
    height = point_on(session, leg_1, station_end(session, leg_1))[2]
    s = await _straight(session, start, end, height, name="S", continues={"leg": leg_1, "end": "end"})
    a_end, a_heading = _end(session, a)
    r = await _straight(
        session,
        a_end,
        a_end + EXTENSION_M * np.array([math.cos(a_heading), math.sin(a_heading)]),
        point_on(session, a, station_end(session, a))[2],
        name="R",
    )
    designs = {"A": a, "P": p, "S": s, "R": r}
    junctions = {"crossover": crossover, "first": first, "second": second}
    return session, designs, junctions


def _cross(a: np.ndarray, b: np.ndarray) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


def _degrees(network: dict) -> dict[str, int]:
    degree = {node["id"]: 0 for node in network["nodes"]}
    for link in network["links"]:
        degree[link["start_node"]] += 1
        degree[link["end_node"]] += 1
    return degree


async def test_a_station_loop_gives_the_degrees_and_routes_its_junctions_need(tmp_path):
    session, designs, junctions = await _station_loop(tmp_path)
    network = await ok(session, "network.get", {"mode": "heavy_rail"})
    validation = await ok(session, "topology.validate", {"mode": "heavy_rail"})
    assert validation["warning_refs"] == () and validation["warnings"] == (), validation["warnings"]

    nodes = {node["id"]: node for node in network["nodes"]}
    degree = _degrees(network)
    turnouts = [node for node in nodes.values() if node["kind"] == "turnout"]
    assert len(turnouts) == 4  # two in the crossover, one on each track at the other end
    for node in turnouts:
        assert degree[node["id"]] == 3, node["id"]
        assert len(node["routes"]) == 2, node["id"]
        assert node["junction"] in {placed["junction_id"] for placed in junctions.values()}
    links = {link["id"]: link for link in network["links"]}
    for node in turnouts:
        for route in node["routes"]:
            for link_id, end in (
                (route["from_link"], route["from_end"]),
                (route["to_link"], route["to_end"]),
            ):
                link = links[link_id]
                assert link["start_node" if end == "start" else "end_node"] == node["id"]

    connections = {node_id for node_id, node in nodes.items() if node["kind"] == "connection"}
    buffers = {node_id for node_id, node in nodes.items() if node["kind"] == "buffer_stop"}
    assert all(degree[node] == 2 for node in connections)
    assert all(degree[node] == 1 for node in buffers)
    assert set(degree.values()) == {1, 2, 3}
    a, p, s, r = designs["A"], designs["P"], designs["S"], designs["R"]
    assert {f"{a}/start", f"{p}/start", f"{p}/end", f"{r}/end"} == buffers
    # S joins the two diverging legs; R runs on from A
    joined = {
        frozenset(link["alignment_id"] for link in network["links"] if node in _ends(link))
        for node in connections
    }
    first_leg, second_leg = (next(iter(junctions[k]["legs"].values())) for k in ("first", "second"))
    assert joined == {frozenset({a, r}), frozenset({first_leg, s}), frozenset({second_leg, s})}

    # every design of the loop is a link or is cut into links, end to end
    for design in (a, p, s, r):
        pieces = sorted(
            (link["s_start"], link["s_end"]) for link in network["links"] if link["alignment_id"] == design
        )
        assert pieces[0][0] == 0.0 or design in (a, p)
        assert all(pieces[k][1] == pieces[k + 1][0] for k in range(len(pieces) - 1))


def _ends(link: dict) -> tuple[str, str]:
    return link["start_node"], link["end_node"]


async def test_a_gap_of_two_millimetres_is_reported_and_not_joined(tmp_path):
    session, a, p = await kralupy_tracks(tmp_path / "k.coypub")
    end, heading = _end(session, p)
    along = np.array([math.cos(heading), math.sin(heading)])
    height = point_on(session, p, station_end(session, p))[2]
    gap = await _straight(session, end + 0.002 * along, end + EXTENSION_M * along, height, name="Gap")
    network = await ok(session, "network.get", {"mode": "heavy_rail"})
    nodes = {node["id"]: node for node in network["nodes"]}
    assert nodes[f"{p}/end"]["kind"] == "buffer_stop"
    assert nodes[f"{gap}/start"]["kind"] == "buffer_stop"
    assert not any(node["kind"] == "connection" for node in nodes.values())
    validation = await ok(session, "topology.validate", {"mode": "heavy_rail"})
    warnings = validation["warning_refs"]
    assert [w["key"] for w in warnings] == ["topology.ends_not_joined"]
    assert validation["warnings"] == (warnings[0]["message"],)
    (warning,) = warnings
    assert warning["node_id"] in {f"{p}/end", f"{gap}/start"}
    assert abs(warning["args"]["gap_m"] - 0.002) < 1e-9
    assert "2" in warning["message"]

    touching = await _straight(session, end, end + EXTENSION_M * along, height, name="Touching")
    network = await ok(session, "network.get", {"mode": "heavy_rail"})
    nodes = {node["id"]: node for node in network["nodes"]}
    joined = [node for node in nodes.values() if node["kind"] == "connection"]
    assert len(joined) == 1 and joined[0]["id"] in {f"{p}/end", f"{touching}/start"}
    assert a  # the main track is untouched


async def test_the_network_is_cached_by_revision_and_never_served_stale(tmp_path):
    session, design = (await kralupy_tracks(tmp_path / "k.coypub"))[:2]
    project = _project(session)
    first = await ok(session, "network.get", {"mode": "heavy_rail"})
    builds = project.junctions.network_builds
    again = await ok(session, "network.get", {"mode": "heavy_rail"})
    assert again == first
    assert project.junctions.network_builds == builds  # same revision: not derived again
    await ok(session, "topology.validate", {"mode": "heavy_rail"})
    assert project.junctions.network_builds == builds

    placed = await place(session, TURNOUT, design, TURNOUT_AT, hand="left")
    after = await ok(session, "network.get", {"mode": "heavy_rail"})
    assert after["revision"] > first["revision"]
    assert project.junctions.network_builds == builds + 1
    assert any(node.get("junction") == placed["junction_id"] for node in after["nodes"])

    await ok(session, "history.undo")
    undone = await ok(session, "network.get", {"mode": "heavy_rail"})
    assert not any(node.get("junction") == placed["junction_id"] for node in undone["nodes"])
    assert {n["id"] for n in undone["nodes"]} == {n["id"] for n in first["nodes"]}

    tram = await ok(session, "network.get", {"mode": "light_rail_tram"})
    assert tram["nodes"] == () and tram["links"] == ()


async def test_an_unknown_mode_is_refused_with_its_key(tmp_path):
    session, _design = await kralupy(tmp_path / "k.coypub")
    error = await refused(session, "network.get", {"mode": "hovercraft"})
    assert error.key == "topology.unknown_mode"
    error = await refused(session, "topology.validate", {"mode": "hovercraft"})
    assert error.key == "topology.unknown_mode"


# --- the validation sentences, keyed ----------------------------------------------------------------------


def test_each_graph_sentence_gets_its_key_and_arguments():
    cases = {
        "duplicate entity id: node a/start": ("topology.duplicate_id", ("a/start",), "a/start", None),
        "duplicate entity id: link a": ("topology.duplicate_id", ("a",), None, "a"),
        "link a has a dangling start node x": ("topology.dangling_start", ("a", "x"), None, "a"),
        "link a has a dangling end node x": ("topology.dangling_end", ("a", "x"), None, "a"),
        "link a has a zero-length station range": ("topology.zero_length", ("a",), None, "a"),
        "node j/turnout has degree 3 but no junction is declared": (
            "topology.undeclared_junction",
            ("j/turnout", 3),
            "j/turnout",
            None,
        ),
        "node j/turnout is a turnout but has degree 2, expected 3": (
            "topology.degree_mismatch",
            ("j/turnout", "turnout", 2, 3),
            "j/turnout",
            None,
        ),
        "node j/slip is a slip but has degree 5, expected at least 4": (
            "topology.degree_mismatch",
            ("j/slip", "slip", 5, 4),
            "j/slip",
            None,
        ),
    }
    for sentence, (key, values, node, link) in cases.items():
        issue = junction_network.keyed(sentence)
        assert (issue.key, issue.values, issue.node_id, issue.link_id) == (key, values, node, link), sentence
        assert issue.dto().message  # every key has its sentence
    unknown = junction_network.keyed("something new the graph says")
    assert (unknown.key, unknown.values) == ("topology.issue", ("something new the graph says",))


async def test_a_link_outside_its_design_is_reported(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    derived = junction_network.derive(_project(session), "heavy_rail")
    assert junction_network.validate(derived) == ()
    (link,) = derived.network.links
    end = derived.alignments[design].station_end
    stretched = Link(link.id, link.alignment_id, link.start_node, link.end_node, link.s_start, end + 5.0)
    nodes: tuple[Node, ...] = derived.network.nodes
    network = Network(derived.network.id, derived.network.mode, nodes, (stretched,))
    issues = junction_network.validate(junction_network.DerivedNetwork(network, derived.alignments))
    assert [issue.key for issue in issues] == ["topology.station_outside"]
    assert issues[0].link_id == link.id
