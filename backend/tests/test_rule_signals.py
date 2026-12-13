"""T-197 Part B, contract item 6 and criterion 5: signals by rule.

The pure rule on a synthetic network over the bend's R 500 curve: a signal per facing route of a turnout,
`approach_distance_m` back from the toe along the track (never as a chord), on the driver's side, keyed
`signal@<node>:<k>`; one that would fall before its track's start is not placed, with its key. Then on T-187's
station loop (a crossover and two turnouts on Kralupy): one signal per facing route at the approach distance
along its track, with slot keys and GUIDs stable across re-solves; and the reruns a junction change owes the
signals: `junction.place`, `junction.set`, `junction.delete`, and a junction flagged by a design edit, each in
its own command, and each undone byte for byte."""

from __future__ import annotations

import math
from importlib import resources

import numpy as np
import pytest

from coypu_design.systems import RuleInputs, RuleSpec, TrackRange, load_layout, run_rule
from coypu_design.systems.layout import (
    APPROACH_DISTANCE,
    INPUTS,
    LIMIT_MISSING,
    SIGNAL_BEFORE_START,
    RuleError,
)
from coypu_kernel.modes import Mode
from coypu_model.network import Junction, JunctionKind, Link, Network, Node
from coypu_server import junction_network
from coypu_server.session import Session
from fixtures.synthetic.junctions import kralupy_tracks, place
from fixtures.synthetic.placement import bend_design, ok, saved
from fixtures.synthetic.systems import (
    activate,
    design,
    example_pack_text,
    new_project,
    objects,
    rule_params,
)
from test_network_derived import CROSSOVER, TURNOUT, TURNOUT_AT, _station_loop

APPROACH_M = 200.0  # signals.approach_distance_m of the example heavy-rail pack
OFFSET_M = 2.0  # the example rule's offset
CURVE = (2876.9738235682544, 3269.6729052669784)  # the bend's R 500 arc
DESIGN = "bend"


def _rule():
    text = (resources.files("coypu_design.systems") / "catalogue" / "example_signals.yaml").read_bytes()
    return load_layout(text.decode(), source="example_signals")


def _turnout(toe: float, sigma: int, node: str = "j/turnout", design: str = DESIGN, end: float = 4000.0):
    """A turnout on `design` at `toe`, its toe facing a train that runs in the direction `sigma`: the links
    either side of it, its diverging leg, and its two routes from the toe, as T-187 derives them."""
    before = Link(f"{design}@{node}/in", design, f"{design}/start", node, 0.0, toe)
    after = Link(f"{design}@{node}", design, node, f"{design}/end", toe, end)
    leg = Link(f"{node}/diverging", "leg", node, f"{node}/diverging/end", 0.0, 60.0)
    entry = (before.id, "end") if sigma > 0 else (after.id, "start")
    far = (after.id, "start") if sigma > 0 else (before.id, "end")
    routes = ((entry, far), (entry, (leg.id, "start")))
    nodes = (
        Node(f"{design}/start", (0.0, 0.0, 0.0), Junction(JunctionKind.BUFFER_STOP)),
        Node(node, (1.0, 1.0, 0.0), Junction(JunctionKind.TURNOUT, {"junction": "j", "routes": routes})),
        Node(f"{design}/end", (2.0, 2.0, 0.0), Junction(JunctionKind.BUFFER_STOP)),
        Node(f"{node}/diverging/end", (3.0, 3.0, 0.0), Junction(JunctionKind.BUFFER_STOP)),
    )
    return nodes, (before, after, leg)


def _network(*parts) -> Network:
    nodes = tuple(node for part in parts for node in part[0])
    links = tuple(link for part in parts for link in part[1])
    return Network("network/heavy_rail", Mode.HEAVY_RAIL, nodes, links)


def _run(network, *, side=1, ranges=((0.0, None),), limits=None):
    _design, evaluation = bend_design()
    alignment = evaluation.alignment
    tracks = tuple(
        TrackRange(DESIGN, s_from, alignment.station_end if s_to is None else s_to) for s_from, s_to in ranges
    )
    spec = RuleSpec("r", tracks, side)
    inputs = RuleInputs(
        spec,
        {DESIGN: alignment},
        {DESIGN: "heavy_rail"},
        {APPROACH_DISTANCE: APPROACH_M} if limits is None else limits,
        {},
        network,
    )
    return run_rule(_rule(), inputs), alignment


def test_the_signals_example_loads_and_is_available():
    rule = _rule()
    assert rule.available is True
    assert rule.limits == (APPROACH_DISTANCE,)
    assert rule.places == {"signal": "signal_post"}
    assert {item.name: item.default for item in rule.parameters} == {"offset": OFFSET_M}


def test_each_facing_route_gets_a_signal_the_approach_distance_back_along_the_curve():
    """Criterion 5 and the fifth mutant: the toe at 3200 m lies in the R 500 arc, so 200 m back along the
    track (3000 m) and 200 m back as a chord differ by more than a metre; the signal stands at the former."""
    toe = 3200.0
    run, alignment = _run(_network(_turnout(toe, 1)))
    assert run.not_placed == []
    assert sorted(run.slots) == ["signal@j/turnout:0", "signal@j/turnout:1"]
    for spec in run.slots.values():
        anchor = spec.placement
        assert spec.role == "signal" and spec.ref == "signal_post" and spec.parameters == ()
        assert anchor.alignment_id == DESIGN
        assert abs((toe - anchor.s) - APPROACH_M) <= 1e-9
        assert (anchor.y, anchor.z, anchor.heading_offset) == (OFFSET_M, 0.0, 0.0)
        assert CURVE[0] < anchor.s < toe < CURVE[1]
        a, b = alignment.horizontal.point(np.array([anchor.s, toe]))
        chord = float(np.hypot(*(b - a)))
        assert APPROACH_M - chord > 1.0  # along the track, not a chord


def test_a_run_is_deterministic_and_its_keys_name_node_and_route():
    network = _network(_turnout(3200.0, 1), _turnout(1000.0, -1, node="k/turnout"))
    first, _alignment = _run(network)
    again, _alignment = _run(network)
    assert first == again
    assert sorted(first.slots) == [
        "signal@j/turnout:0",
        "signal@j/turnout:1",
        "signal@k/turnout:0",
        "signal@k/turnout:1",
    ]


def test_against_the_stations_the_signal_stands_beyond_the_toe_on_the_drivers_side():
    """A toe facing a train that runs towards decreasing stations: the signal is 200 m further along the
    stations, turned by pi, and the rule's side is the driver's, so on the right it is on the track's left."""
    toe = 2950.0
    run, alignment = _run(_network(_turnout(toe, -1)), side=-1)
    assert len(run.slots) == 2
    for spec in run.slots.values():
        anchor = spec.placement
        assert abs((anchor.s - toe) - APPROACH_M) <= 1e-9
        assert anchor.y == OFFSET_M  # right of a driver running against the stations: the track's left
        assert anchor.heading_offset == math.pi
        a, b = alignment.horizontal.point(np.array([toe, anchor.s]))
        assert APPROACH_M - float(np.hypot(*(b - a))) > 1.0
    left, _alignment = _run(_network(_turnout(toe, -1)), side=1)
    assert {spec.placement.y for spec in left.slots.values()} == {-OFFSET_M}


def test_a_signal_before_its_tracks_start_is_not_placed_with_its_key():
    run, _alignment = _run(_network(_turnout(150.0, 1)))
    assert run.slots == {}
    assert [(item.slot, item.key) for item in run.not_placed] == [
        ("signal@j/turnout:0", SIGNAL_BEFORE_START),
        ("signal@j/turnout:1", SIGNAL_BEFORE_START),
    ]
    first = run.not_placed[0]
    assert first.args["design"] == DESIGN
    assert abs(first.args["station"] - (150.0 - APPROACH_M)) <= 1e-9
    assert first.args["start"] == 0.0


def test_a_toe_at_the_tracks_start_with_no_link_behind_it_is_not_placed():
    """T-187 names the toe side `(design, "before")` when no link lies behind the toe: the signal would
    stand 200 m before the start."""
    node = "j/turnout"
    after = Link(f"{DESIGN}@{node}", DESIGN, node, f"{DESIGN}/end", 0.0, 4000.0)
    leg = Link(f"{node}/diverging", "leg", node, f"{node}/diverging/end", 0.0, 60.0)
    entry = (DESIGN, "before")
    routes = ((entry, (after.id, "start")), (entry, (leg.id, "start")))
    nodes = (Node(node, (0.0, 0.0, 0.0), Junction(JunctionKind.TURNOUT, {"routes": routes})),)
    run, _alignment = _run(Network("n", Mode.HEAVY_RAIL, nodes, (after, leg)))
    assert run.slots == {}
    assert {item.key for item in run.not_placed} == {SIGNAL_BEFORE_START}
    assert all(abs(item.args["station"] + APPROACH_M) <= 1e-9 for item in run.not_placed)


def test_only_turnouts_on_the_ranges_are_signalled():
    """A diamond has no points, a buffer stop and a connection are no junctions, and a turnout whose toe lies
    outside every range, or on a design the spec does not name, gets no signal."""
    crossing = Node(
        "x/crossing",
        (0.0, 0.0, 0.0),
        Junction(JunctionKind.CROSSING, {"routes": (((f"{DESIGN}@x", "end"), (f"{DESIGN}@y", "start")),)}),
    )
    other = _turnout(500.0, 1, node="o/turnout", design="elsewhere")
    network = _network(
        _turnout(3200.0, 1),
        _turnout(1000.0, 1, node="k/turnout"),
        ((crossing,), ()),
        other,
    )
    run, _alignment = _run(network, ranges=((2000.0, 3500.0),))
    assert sorted(run.slots) == ["signal@j/turnout:0", "signal@j/turnout:1"]
    assert run.not_placed == []
    on_edge, _alignment = _run(network, ranges=((1000.0, 1500.0),))
    assert sorted(on_edge.slots) == ["signal@k/turnout:0", "signal@k/turnout:1"]


def test_a_run_without_the_network_or_the_limit_is_refused():
    with pytest.raises(RuleError) as caught:
        _run(None)
    assert caught.value.key == INPUTS
    with pytest.raises(RuleError) as caught:
        _run(_network(_turnout(3200.0, 1)), limits={})
    assert caught.value.key == LIMIT_MISSING
    assert caught.value.args_map["name"] == APPROACH_DISTANCE


# --- in the project: T-187's station loop ---------------------------------------------------------------


def _network_of(session: Session) -> Network:
    return junction_network.derive(session.project, "heavy_rail").network


def _expected(network: Network, designs: set[str]) -> dict[str, tuple[str, float, int, float]]:
    """Each facing route's slot key -> (design, toe station, direction to the toe, the link's far station),
    read from the network: a route's first link end is the toe side."""
    links = {link.id: link for link in network.links}
    found = {}
    for node in network.nodes:
        if node.junction is None or node.junction.kind is not JunctionKind.TURNOUT:
            continue
        for k, ((link_id, end), _exit) in enumerate(node.junction.properties["routes"]):
            link = links[link_id]
            if link.alignment_id not in designs:
                continue
            toe, far = (link.s_end, link.s_start) if end == "end" else (link.s_start, link.s_end)
            found[f"signal@{node.id}:{k}"] = (link.alignment_id, toe, 1 if toe >= far else -1, far)
    return found


async def _signalled_loop(tmp_path):
    session, designs, junctions = await _station_loop(tmp_path)
    await activate(session, "heavy_rail")
    a, p = designs["A"], designs["P"]
    tracks = []
    for design_id in (a, p):
        alignment = junction_network.derive(session.project, "heavy_rail").alignments[design_id]
        tracks.append((design_id, alignment.station_start, alignment.station_end))
    created = await ok(session, "generator.create", rule_params("example_signals", tracks))
    return session, designs, junctions, created


async def test_the_station_loop_gets_one_signal_per_facing_route_at_the_approach_distance(tmp_path):
    """Criterion 5: the crossover's two turnouts and the two turnouts at the other end, two routes each, all
    from the toe: eight signals, each 200 m back from its toe along its own track (1e-9), on the toe side of
    the route's first link, on the driver's left."""
    session, designs, _junctions, created = await _signalled_loop(tmp_path)
    expected = _expected(_network_of(session), {designs["A"], designs["P"]})
    assert len(expected) == 8
    assert created["not_placed"] == ()
    found = objects(session, created["generator_id"])
    assert set(found) == set(expected)
    assert created["created"] == 8
    directions = set()
    for key, (design_id, toe, sigma, far) in expected.items():
        place_ = found[key]["placement"]
        assert place_["alignment_id"] == design_id
        assert abs(abs(place_["s"] - toe) - APPROACH_M) <= 1e-9, key
        assert abs((toe - place_["s"]) - sigma * APPROACH_M) <= 1e-9, key
        assert min(toe, far) <= place_["s"] <= max(toe, far)  # on the route's first link: the toe side
        assert place_["y"] == sigma * OFFSET_M
        assert place_["heading_offset"] == (0.0 if sigma > 0 else math.pi)
        directions.add(sigma)
    assert directions == {1, -1}  # the loop has toes facing both ways


async def test_slot_keys_and_guids_are_stable_across_a_re_solve(tmp_path):
    """Criterion 5: a rerun re-derives the network, re-solving every junction; with the placements unchanged
    every slot keeps its key, object and GUID. A turnout moved 20 m and moved back is the same placement
    again: its signals moved with it, and came back with their GUIDs."""
    session, _designs, junctions, created = await _signalled_loop(tmp_path)
    generator_id = created["generator_id"]
    before = objects(session, generator_id)
    rerun = await ok(session, "generator.set", {"id": generator_id, "parameters": {}})
    assert (rerun["kept"], rerun["created"], rerun["deleted"]) == (8, 0, 0)
    assert objects(session, generator_id) == before

    first = junctions["first"]["junction_id"]
    node = f"{first}/turnout"
    moved = await ok(session, "junction.set", {"id": first, "station": TURNOUT_AT + 20.0})
    assert moved["revision"] == rerun["revision"] + 1  # the signals ran in the junction's own command
    shifted = objects(session, generator_id)
    assert set(shifted) == set(before)
    for key, item in before.items():
        assert shifted[key]["guid"] == item["guid"]
        delta = shifted[key]["placement"]["s"] - item["placement"]["s"]
        assert abs(delta - (20.0 if key.startswith(f"signal@{node}:") else 0.0)) <= 1e-9, key
    await ok(session, "junction.set", {"id": first, "station": TURNOUT_AT})
    assert objects(session, generator_id) == before


async def test_placing_a_junction_reruns_the_signals_in_its_own_command_and_undo_restores_the_file(tmp_path):
    session, designs, _junctions, created = await _signalled_loop(tmp_path)
    path = tmp_path / "loop.coypub"
    generator_id = created["generator_id"]
    before = objects(session, generator_id)
    file_before = await saved(session, path)
    revision = session.project.revision

    placed = await place(session, TURNOUT, designs["A"], 2200.0, hand="right")
    assert session.project.revision == revision + 1
    node = f"{placed['junction_id']}/turnout"
    after = objects(session, generator_id)
    new = sorted(set(after) - set(before))
    assert new == [f"signal@{node}:0", f"signal@{node}:1"]
    assert all(abs(after[key]["placement"]["s"] - (2200.0 - APPROACH_M)) <= 1e-9 for key in new)
    assert all(after[key]["guid"] == item["guid"] for key, item in before.items())
    await ok(session, "history.undo")
    assert objects(session, generator_id) == before
    assert await saved(session, path) == file_before


async def test_deleting_a_junction_drops_its_signals_in_its_own_command(tmp_path):
    session, _designs, junctions, created = await _signalled_loop(tmp_path)
    path = tmp_path / "loop.coypub"
    generator_id = created["generator_id"]
    before = objects(session, generator_id)
    file_before = await saved(session, path)
    revision = session.project.revision
    crossover = junctions["crossover"]["junction_id"]
    await ok(session, "junction.delete", {"id": crossover})
    assert session.project.revision == revision + 1
    after = objects(session, generator_id)
    gone = sorted(set(before) - set(after))
    assert len(gone) == 4 and all(key.startswith(f"signal@{crossover}/") for key in gone)
    assert all(after[key]["guid"] == before[key]["guid"] for key in after)
    await ok(session, "history.undo")
    assert objects(session, generator_id) == before
    assert await saved(session, path) == file_before


async def _crossed_pair():
    """X and Y, two straights 4 m apart, a crossover from X to Y at 600 m, and a signals generator that reads
    only Y: the signals of the crossover's turnout on Y."""
    session = await new_project()
    await activate(session, "heavy_rail")
    x = await design(session, "X", [(0.0, 0.0, None), (1200.0, 0.0, None)], "heavy_rail")
    y = await design(session, "Y", [(0.0, 4.0, None), (1200.0, 4.0, None)], "heavy_rail")
    crossover = (await place(session, CROSSOVER, x, 600.0, hand="left", second=y))["junction_id"]
    created = await ok(session, "generator.create", rule_params("example_signals", [(y, 0.0, 1200.0)]))
    generator_id = created["generator_id"]
    found = objects(session, generator_id)
    assert len(found) == 2 and all(key.startswith(f"signal@{crossover}/") for key in found)
    assert all(item["placement"]["alignment_id"] == y for item in found.values())
    return session, x, y, generator_id


async def test_a_design_edit_that_flags_a_crossover_reruns_the_signals_of_the_other_track(tmp_path):
    """The follow of a design edit: the generator reads only Y, which the edit does not touch. Dragging X's
    end PI aside makes the tracks no longer parallel, so the crossover is solved again inside the edit and
    flagged: the derived network loses its nodes, and the signals of its turnout on Y go in the same command.
    One undo restores the file."""
    session, x, _y, generator_id = await _crossed_pair()
    path = tmp_path / "xy.coypub"
    before = objects(session, generator_id)
    file_before = await saved(session, path)
    revision = session.project.revision
    pis = (await ok(session, "design.get", {"design_id": x}))["pis"]
    edit = {"kind": "move_pi", "index": len(pis) - 1, "e": pis[-1]["e"], "n": pis[-1]["n"] + 5.0}
    await ok(session, "design.edit", {"design_id": x, "edit": edit})
    assert session.project.revision == revision + 1
    assert objects(session, generator_id) == {}
    await ok(session, "history.undo")
    assert objects(session, generator_id) == before
    assert await saved(session, path) == file_before


async def test_deleting_the_crossovers_main_track_drops_the_signals_on_the_other(tmp_path):
    """`design.delete` of X flags the crossover (`junction.track_missing`): its turnout on Y leaves the
    network and its signals go in the same command; one undo restores the file."""
    session, x, _y, generator_id = await _crossed_pair()
    path = tmp_path / "xy.coypub"
    before = objects(session, generator_id)
    file_before = await saved(session, path)
    await ok(session, "design.delete", {"design_id": x})
    assert objects(session, generator_id) == {}
    await ok(session, "history.undo")
    assert objects(session, generator_id) == before
    assert await saved(session, path) == file_before


async def test_a_pack_change_moves_the_signals_and_leaves_another_variants_alone():
    """`rules.set_active` reruns every rule of the mode; a signals generator of a variant that is not active
    is left as it is, since the derived network is the active variant's."""
    session, _x, _y, generator_id = await _crossed_pair()
    before = objects(session, generator_id)
    text = example_pack_text("example_heavy_rail.yaml")
    text = text.replace("name: example heavy rail", "name: shorter approach")
    text = text.replace("signals.approach_distance_m: 200 m", "signals.approach_distance_m: 150 m")
    imported = await ok(session, "rules.import", {"text": text})
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})
    moved = objects(session, generator_id)
    assert set(moved) == set(before)
    for key, item in before.items():
        assert moved[key]["guid"] == item["guid"]
        assert abs(abs(moved[key]["placement"]["s"] - item["placement"]["s"]) - 50.0) <= 1e-9

    await activate(session, "heavy_rail")
    original = objects(session, generator_id)
    assert original == before
    first = session.project.active_variant_id()
    other = (await ok(session, "variant.create", {"name": "B"}))["id"]
    await ok(session, "variant.activate", {"id": other})
    await ok(session, "rules.set_active", {"mode": "heavy_rail", "hash": imported["hash"]})
    await ok(session, "variant.activate", {"id": first})
    assert objects(session, generator_id) == original


async def test_a_signals_generator_on_kralupy_without_junctions_places_nothing(tmp_path):
    session, a, _p = await kralupy_tracks(tmp_path / "k.coypub")
    await activate(session, "heavy_rail")
    alignment = junction_network.derive(session.project, "heavy_rail").alignments[a]
    created = await ok(
        session,
        "generator.create",
        rule_params("example_signals", [(a, alignment.station_start, alignment.station_end)]),
    )
    assert (created["created"], created["not_placed"]) == (0, ())
    assert objects(session, created["generator_id"]) == {}
