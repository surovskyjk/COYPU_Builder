"""T-187: junctions in the document and their commands (ADR 0020).

Criterion 1 (the P3.M0 exit): every built-in heavy-rail and tram family is placed on the design derived from
Kralupy (crossovers and scissors between it and its T-178 parallel at 4.0 m, diamonds and slips over a
synthetic crossing design); each gives its legs and nodes, `topology.validate` has nothing to say, one undo
restores the file byte for byte and one redo brings the junction back. Also the architect's two decisions (a
symmetrical turnout sits at its track's end; tracks are keyed by the document's design ids), the locks
(criterion 3), the ghost budget (criterion 4), persistence (criterion 7) and hostile input (criterion 8)."""

from __future__ import annotations

import asyncio
import math
import statistics
import time
from dataclasses import replace

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.junctions import leg_keys
from coypu_document import junction_rows
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.lrs import to_xyz
from coypu_server import design_commands, junction_core
from coypu_server.app import serve
from coypu_server.session import Session
from fixtures.synthetic.junctions import (
    HEAVY_CROSSING_DEG,
    SPACING_M,
    STRAIGHT_STATION,
    TRAM_CROSSING_DEG,
    crossing_design,
    kralupy_tracks,
    place,
    point_on,
    save_dump,
    station_end,
)
from fixtures.synthetic.placement import call, dump, kralupy, ok, refused
from fixtures.synthetic.project_wire import KRALUPY_COYPU, Client
from timing_budget import assert_within_budget, measuring

TURNOUT = "heavy_rail_turnout_r500_1in12"
SCISSORS = "heavy_rail_scissors_r300_1in9"
PREVIEW_RUNS = 100
TURNOUT_PREVIEW_MS = 10.0
SCISSORS_PREVIEW_MS = 25.0
PLACE_BUDGET_MS = 300.0


def _project(session: Session):
    project = session.project
    assert project is not None
    return project


async def _families(session: Session) -> list[dict]:
    return list((await ok(session, "junction.families"))["families"])


def _placement_of(family: dict, design: str, parallel: str, crossing: str, end: float) -> dict:
    kind = family["kind"]
    if kind == "turnout":
        return {"main": design, "station": STRAIGHT_STATION, "hand": "left"}
    if kind == "symmetrical_turnout":
        return {"main": design, "station": end}
    if kind in ("crossover", "scissors"):
        return {"main": design, "station": STRAIGHT_STATION, "hand": "left", "second": parallel}
    return {"main": design, "station": STRAIGHT_STATION, "second": crossing}


async def _tram_tracks(session: Session, design: str) -> tuple[str, str]:
    """A tram twin of the design (the same plan, in mode light_rail_tram) and its parallel track: a tram
    junction takes only designs of the tram mode (T-206)."""
    source = await ok(session, "design.get", {"design_id": design})
    twin = await ok(
        session,
        "design.create",
        {"name": "Tram twin", "mode": "light_rail_tram", "pis": source["pis"], "vpis": source["vpis"]},
    )
    parallel = await ok(
        session,
        "design.add_parallel",
        {
            "reference_id": twin["design_id"],
            "side": 1,
            "rule": {"d": SPACING_M},
            "name": "Tram twin parallel",
        },
    )
    return twin["design_id"], parallel["design_id"]


async def test_every_builtin_family_places_on_kralupy(tmp_path):
    path = tmp_path / "kralupy.coypub"
    session, design, parallel = await kralupy_tracks(path)
    heavy = (
        design,
        parallel,
        await crossing_design(session, design, STRAIGHT_STATION, HEAVY_CROSSING_DEG),
        station_end(session, design),
    )
    tram_design, tram_parallel = await _tram_tracks(session, design)
    tram = (
        tram_design,
        tram_parallel,
        await crossing_design(
            session, tram_design, STRAIGHT_STATION, TRAM_CROSSING_DEG, mode="light_rail_tram"
        ),
        station_end(session, tram_design),
    )
    before = await save_dump(session, path)
    families = await _families(session)
    assert len(families) == 14
    kinds = {family["kind"] for family in families}
    assert kinds == {
        "turnout",
        "symmetrical_turnout",
        "crossover",
        "scissors",
        "diamond",
        "single_slip",
        "double_slip",
    }
    for family in families:
        cursor = (await ok(session, "history.list"))["cursor"]
        is_tram = family["name"].startswith("tram")
        mode = "light_rail_tram" if is_tram else "heavy_rail"
        placement = _placement_of(family, *(tram if is_tram else heavy))
        placed = await ok(session, "junction.place", {"family": family["name"], "placement": placement})
        assert placed["status"] == "ok", family["name"]
        assert placed["node_ids"], family["name"]
        assert bool(placed["legs"]) == (family["kind"] != "diamond"), family["name"]  # a diamond has none
        for key, leg_id in placed["legs"].items():
            leg = await ok(session, "design.get", {"design_id": leg_id})
            assert leg["generated"] == {"junction": placed["junction_id"], "role": key}
        history = await ok(session, "history.list")
        assert history["cursor"] == cursor + 1
        assert history["entries"][-1]["label"].startswith("Place junction")
        validation = await ok(session, "topology.validate", {"mode": mode})
        assert validation["warning_refs"] == (), (family["name"], validation["warning_refs"])
        network = await ok(session, "network.get", {"mode": mode})
        node_ids = {node["id"] for node in network["nodes"]}
        assert set(placed["node_ids"]) <= node_ids, family["name"]
        after = await save_dump(session, path)
        await ok(session, "history.undo")
        assert await save_dump(session, path) == before, family["name"]
        await ok(session, "history.redo")
        assert await save_dump(session, path) == after, family["name"]
        await ok(session, "history.undo")


async def test_a_crossover_between_a_design_and_its_parallel_keys_both_by_design_id(tmp_path):
    """A parallel derived without an id of its own carries its reference's `Design.id` (T-178's
    `derive_parallel_full`); the junction names both tracks by their row ids, so the crossover solves and its
    two turnouts cut two distinct tracks (architect decision 2)."""
    session, design, parallel = await kralupy_tracks(tmp_path / "k.coypub")
    project = _project(session)
    entry = project.design_entry(parallel)
    same_id = replace(entry.design, id=project.design_entry(design).design.id)
    design_commands.store_entry(project, entry, same_id, entry.status)
    assert project.design_entry(parallel).design.id == project.design_entry(design).design.id
    placed = await place(
        session, "heavy_rail_crossover_r300_1in9", design, STRAIGHT_STATION, hand="left", second=parallel
    )
    network = await ok(session, "network.get", {"mode": "heavy_rail"})
    turnouts = [node for node in network["nodes"] if node["junction"] == placed["junction_id"]]
    assert len(turnouts) == 2
    by_node: dict[str, set[str]] = {}
    for link in network["links"]:
        for end in (link["start_node"], link["end_node"]):
            by_node.setdefault(end, set()).add(link["alignment_id"])
    tracks = [by_node[node["id"]] - set(placed["legs"].values()) for node in turnouts]
    assert {frozenset(track) for track in tracks} == {frozenset({design}), frozenset({parallel})}
    assert (await ok(session, "topology.validate", {"mode": "heavy_rail"}))["warnings"] == ()


async def test_a_symmetrical_turnout_sits_at_its_track_end(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    end = station_end(session, design)
    before = await save_dump(session, path)
    error = await refused(
        session,
        "junction.place",
        {"family": "heavy_rail_symmetrical_r500_1in9", "placement": {"main": design, "station": end - 10.0}},
    )
    assert error.key == "junction.symmetrical_not_at_track_end"
    assert error.message_args == {"station": end - 10.0, "track_end": end}
    assert await save_dump(session, path) == before
    placed = await place(session, "heavy_rail_symmetrical_r500_1in9", design, end - 0.0005)
    assert placed["station"] == end
    assert set(placed["legs"]) == {"left", "right"} or len(placed["legs"]) == 2
    for leg_id in placed["legs"].values():
        leg = await ok(session, "design.get", {"design_id": leg_id})
        start = (leg["pis"][0]["e"], leg["pis"][0]["n"])
        e, n, _h = point_on(session, design, end)
        assert math.hypot(start[0] - e, start[1] - n) < 1e-6


def _shorten_last(info: dict, by: float) -> dict:
    """An edit moving the last PI back along the last straight: the track ends `by` metres earlier."""
    last = len(info["pis"]) - 1
    pi, previous = info["pis"][last], info["pis"][last - 1]
    length = math.hypot(pi["e"] - previous["e"], pi["n"] - previous["n"])
    ue, un = (pi["e"] - previous["e"]) / length, (pi["n"] - previous["n"]) / length
    return {"kind": "move_pi", "index": last, "e": pi["e"] - by * ue, "n": pi["n"] - by * un}


async def test_a_symmetrical_turnout_follows_its_track_end_and_is_flagged_off_it(tmp_path):
    """The remap of ADR 0015 §6 carries a station at the track's end to the new end, so an edit keeps the
    turnout there; a turnout whose station is not at the end is flagged with the decision's key."""
    session, design = await kralupy(tmp_path / "k.coypub")
    info = await ok(session, "design.get", {"design_id": design})
    placed = await place(session, "heavy_rail_symmetrical_r500_1in9", design, station_end(session, design))
    await ok(session, "design.edit", {"design_id": design, "edit": _shorten_last(info, 5.0)})
    got = (await ok(session, "junction.get", {"id": placed["junction_id"]}))["junction"]
    assert got["status"] == "ok"
    assert got["placement"]["station"] == pytest.approx(station_end(session, design), abs=1e-9)
    project = _project(session)
    row, record = junction_core.row_of(project, placed["junction_id"])
    off = replace(record, placement=replace(record.placement, station=record.placement.station - 10.0))
    project.design[row.id] = replace(row, data=junction_rows.junction_text(off))
    info = await ok(session, "design.get", {"design_id": design})
    await ok(session, "design.edit", {"design_id": design, "edit": _shorten_last(info, 1.0)})
    got = (await ok(session, "junction.get", {"id": placed["junction_id"]}))["junction"]
    assert got["status"] == "flagged"
    assert got["reason"]["key"] == "junction.symmetrical_not_at_track_end"
    assert set(got["reason"]["args"]) == {"station", "track_end"}
    assert got["legs"] == placed["legs"]


# --- locks (criterion 3) ------------------------------------------------------------------------------------


async def test_a_generated_leg_is_locked_by_its_junction(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    before = await save_dump(session, path)
    leg = await ok(session, "design.get", {"design_id": leg_id})
    move = {"kind": "move_pi", "index": 1, "e": leg["pis"][1]["e"] + 1.0, "n": leg["pis"][1]["n"]}
    for method, params in (
        ("design.edit", {"design_id": leg_id, "edit": move}),
        ("design.edit", {"design_id": leg_id, "edit": {"kind": "move_vpi", "index": 1, "height": 300.0}}),
        ("design.delete", {"design_id": leg_id}),
    ):
        error = await refused(session, method, params)
        assert error.key == "design.locked_by_junction"
        assert error.message_args == {"junction": placed["junction_id"], "design": leg_id}
    assert await save_dump(session, path) == before


async def test_a_design_continues_from_a_leg_end(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    e, n, h = point_on(session, leg_id, station_end(session, leg_id))
    project = _project(session)
    alignment = junction_core.evaluation(project, project.design_entry(leg_id)).alignment
    heading = float(alignment.horizontal.heading(np.array([alignment.station_end]))[0])
    far = (e + 200.0 * math.cos(heading), n + 200.0 * math.sin(heading))
    params = {
        "name": "Siding",
        "pis": [{"e": e, "n": n}, {"e": far[0], "n": far[1]}],
        "vpis": [{"station": 0.0, "height": h}, {"station": 200.0, "height": h}],
        "continues": {"leg": leg_id, "end": "end"},
    }
    created = await ok(session, "design.create", params)
    got = await ok(session, "design.get", {"design_id": created["design_id"]})
    assert got["continues"] == {"leg": leg_id, "end": "end", "flag": None}
    away = dict(params, pis=[{"e": e + 0.01, "n": n}, {"e": far[0], "n": far[1]}])
    assert (await refused(session, "design.create", away)).key == "design.continues_not_at_leg_end"
    unknown = dict(params, continues={"leg": design, "end": "end"})
    assert (await refused(session, "design.create", unknown)).key == "design.continues_unknown_leg"


async def test_deleting_a_junction_detaches_its_continuations(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    end = station_end(session, leg_id)
    e, n, h = point_on(session, leg_id, end)
    e2, n2, _ = point_on(session, leg_id, end - 10.0)
    scale = 200.0 / math.hypot(e - e2, n - n2)
    created = await ok(
        session,
        "design.create",
        {
            "name": "Siding",
            "pis": [{"e": e, "n": n}, {"e": e + (e - e2) * scale, "n": n + (n - n2) * scale}],
            "vpis": [{"station": 0.0, "height": h}, {"station": 200.0, "height": h}],
            "continues": {"leg": leg_id, "end": "end"},
        },
    )
    before = await save_dump(session, path)
    deleted = await ok(session, "junction.delete", {"id": placed["junction_id"]})
    assert deleted["deleted_legs"] == (leg_id,)
    assert deleted["detached"] == (created["design_id"],)
    assert [w["key"] for w in deleted["warning_refs"]] == ["junction.continuation_detached"]
    assert deleted["warnings"] == tuple(w["message"] for w in deleted["warning_refs"])
    assert (await ok(session, "design.get", {"design_id": created["design_id"]}))["continues"] is None
    assert (await refused(session, "design.get", {"design_id": leg_id})).code is not None
    assert (await ok(session, "junction.list"))["junctions"] == ()
    await ok(session, "history.undo")
    assert await save_dump(session, path) == before


async def test_deleting_a_junction_flags_a_structure_on_its_leg_and_an_undo_restores_both(tmp_path):
    """Integration 8 (T-187 with T-195): a leg dropped with its junction keeps the structures on it, flagged,
    as `design.delete` does; on `junction.set` the leg keeps its own stations, so a structure on it stays."""
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    wall = {"alignment_id": leg_id, "s_from": 5.0, "s_to": 15.0, "family": "retaining_wall_l"}
    await ok(session, "structure.place", wall)
    await ok(session, "junction.set", {"id": placed["junction_id"], "station": STRAIGHT_STATION + 25.0})
    (kept,) = (await ok(session, "structure.list"))["structures"]
    assert (kept["s_from"], kept["s_to"], kept["flags"]) == (5.0, 15.0, ())
    before = await save_dump(session, path)
    await ok(session, "junction.delete", {"id": placed["junction_id"]})
    (flagged,) = (await ok(session, "structure.list"))["structures"]
    assert "structure.alignment_missing" in flagged["flags"]
    await ok(session, "history.undo")
    assert await save_dump(session, path) == before


async def test_junction_set_keeps_its_leg_ids_and_refuses_another_kind(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    moved = await ok(
        session, "junction.set", {"id": placed["junction_id"], "station": STRAIGHT_STATION + 25.0}
    )
    assert moved["legs"] == placed["legs"]
    got = (await ok(session, "junction.get", {"id": placed["junction_id"]}))["junction"]
    assert got["placement"]["station"] == STRAIGHT_STATION + 25.0
    assert got["extent"][0]["station_start"] == STRAIGHT_STATION + 25.0
    before = await save_dump(session, path)
    error = await refused(session, "junction.set", {"id": placed["junction_id"], "family": SCISSORS})
    assert error.key == "junction.kind_mismatch"
    assert await save_dump(session, path) == before


# --- the ghost (criterion 4) --------------------------------------------------------------------------------


async def _preview_ms(session: Session, family: str, placement: dict, first_seq: int) -> list[float]:
    times = []
    for seq in range(PREVIEW_RUNS):
        moved = dict(placement, station=placement["station"] + 0.01 * seq)
        started = time.perf_counter()
        reply, blobs = await call(
            session, "junction.preview", {"family": family, "placement": moved, "seq": first_seq + seq}
        )
        times.append((time.perf_counter() - started) * 1000.0)
        assert reply["feasible"], reply
        assert len(blobs["bearer_quads"]) == 4 * reply["bearer_count"]
    return times


async def test_the_ghost_budget_in_process(tmp_path):
    session, design, parallel = await kralupy_tracks(tmp_path / "k.coypub")
    with measuring():
        turnout = await _preview_ms(session, TURNOUT, {"main": design, "station": STRAIGHT_STATION}, 1000)
        scissors = await _preview_ms(
            session, SCISSORS, {"main": design, "station": STRAIGHT_STATION, "second": parallel}, 2000
        )
    print(f"turnout preview: median {statistics.median(turnout):.2f} ms")
    print(f"scissors preview: median {statistics.median(scissors):.2f} ms")
    assert_within_budget(turnout, TURNOUT_PREVIEW_MS, "turnout preview", inclusive=True)
    assert_within_budget(scissors, SCISSORS_PREVIEW_MS, "scissors preview", inclusive=True)


async def test_a_preview_gives_points_per_metre_and_its_refusal(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    reply, blobs = await call(
        session,
        "junction.preview",
        {"family": TURNOUT, "placement": {"main": design, "station": STRAIGHT_STATION}, "seq": 1},
    )
    assert reply["feasible"] and reply["seq"] == 1
    (leg,) = reply["legs"]
    reach = reply["extent"][0]["station_end"] - STRAIGHT_STATION  # the leg is no longer than the extent
    assert 2 <= leg["count"] <= math.floor(reach) + 1  # at most one point per metre
    assert blobs["leg_points"].dtype == np.float32 and len(blobs["leg_points"]) == leg["count"]
    assert len(blobs["rail_points"]) == sum(rail["count"] for rail in reply["rails"])
    refusal, empty = await call(
        session,
        "junction.preview",
        {"family": TURNOUT, "placement": {"main": design, "station": 18180.0}, "seq": 2},
    )
    assert refusal["feasible"] is False
    assert refusal["key"] == "junction.outside_track"
    assert set(refusal["args"]) == {"track", "lo", "hi"}
    assert len(empty["leg_points"]) == 0


async def test_an_older_preview_is_superseded(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    project = _project(session)
    params = {"family": TURNOUT, "placement": {"main": design, "station": STRAIGHT_STATION}}
    await project.junctions.preview_lock.acquire()
    first = asyncio.ensure_future(call(session, "junction.preview", dict(params, seq=1)))
    second = asyncio.ensure_future(call(session, "junction.preview", dict(params, seq=2)))
    await asyncio.sleep(0)
    project.junctions.preview_lock.release()
    (old, _), (new, _) = await asyncio.gather(first, second)
    assert old["superseded"] is True and old["seq"] == 1
    assert new["superseded"] is False and new["feasible"] is True


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def test_placing_a_junction_with_its_meshes_over_ipc(server_url):
    """`junction.place` with the junction's mesh and the main track's touched chunk, over a loopback socket,
    within 300 ms on Kralupy."""
    async with connect(server_url, max_size=None) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("i", "import.coypu", {"path": str(KRALUPY_COYPU), "profile_idealised": False})
        info = await client.ok("g", "project.get")
        design = (
            await client.ok("d", "design.derive", {"alignment_id": info["alignments"][0]["alignment_id"]})
        )["design_id"]
        await client.ok("m", "alignment.track_mesh", {"alignment_id": design})
        times = []
        for step in range(5):
            station = STRAIGHT_STATION + 100.0 * step
            started = time.perf_counter()
            placed = await client.ok(
                f"p{step}",
                "junction.place",
                {"family": TURNOUT, "placement": {"main": design, "station": station}},
            )
            await client.ok(f"j{step}", "junction.mesh", {"id": placed["junction_id"]})
            listed = await client.ok(
                f"l{step}", "alignment.track_mesh", {"alignment_id": design, "metadata_only": True}
            )
            touched = sorted(
                {
                    chunk["chunk_index"]
                    for chunk in listed["chunks"]
                    if chunk["station_start"] < station + 51.0 and chunk["station_end"] > station
                }
            )
            reply, blobs = await client.call(
                f"c{step}", "alignment.track_mesh", {"alignment_id": design, "chunk_indices": touched}
            )
            times.append((time.perf_counter() - started) * 1000.0)
            assert reply.type == "res" and blobs
    print(f"place with meshes over IPC: median {statistics.median(times):.2f} ms, max {max(times):.2f} ms")
    assert statistics.median(times) <= PLACE_BUDGET_MS


# --- persistence (criterion 7) ------------------------------------------------------------------------------


async def test_a_reopened_project_solves_its_junctions_from_its_own_families(tmp_path, monkeypatch):
    path = tmp_path / "k.coypub"
    session, design, parallel = await kralupy_tracks(path)
    turnout = await place(session, TURNOUT, design, STRAIGHT_STATION)
    scissors = await place(session, SCISSORS, design, 3000.0, second=parallel)
    project = _project(session)
    solved = {
        junction_id: junction_core.solve_record(project, junction_id, record)
        for junction_id, (_row, record) in junction_core.rows(project).items()
    }
    _, mesh_before = await call(session, "junction.mesh", {"id": turnout["junction_id"]})
    await ok(session, "project.save", {"path": str(path)})
    saved = dump(path)
    assert sum(1 for row in saved["definition"] if "junction" in row) >= 3  # the families and the turnout's
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    monkeypatch.setattr(junction_core, "_BUILTIN", {})
    reopened = Session(session_id="reopened", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    again = _project(reopened)
    assert {f["source"] for f in (await ok(reopened, "junction.families"))["families"]} == {"project"}
    for junction_id, before in solved.items():
        _row, record = junction_core.row_of(again, junction_id)
        after = junction_core.solve_record(again, junction_id, record)
        assert after.solution.components == before.solution.components
        for key, leg_id in record.legs:
            stored = again.design_entry(leg_id).design
            fresh = dict(zip(leg_keys(after.solution.legs), after.solution.legs, strict=True))[key].design
            assert stored == fresh.__class__(**{**fresh.__dict__, "id": leg_id})
    _, mesh_after = await call(reopened, "junction.mesh", {"id": turnout["junction_id"]})
    for name, array in mesh_before.items():
        assert np.array_equal(array, mesh_after[name]), name
    assert scissors["junction_id"] in {j["id"] for j in (await ok(reopened, "junction.list"))["junctions"]}


# --- hostile input (criterion 8) ----------------------------------------------------------------------------

LONG_TURNOUT = """\
# Synthetic example for a test: a turnout with a long b, so its diverging leg runs well past its crossing.
schema: coypu/junction/1
name: test_turnout_long_leg
kind: turnout
mode: heavy_rail
gauge_m: 1.435
radius_m: 500
crossing_ratio: 12
a_m: 21
b_m: 90
switch_length_m: 15
bearer:
  spacing_m: 0.6
  width_m: 0.26
  overhang_m: 0.5
  length_step_m: 0.1
  max_length_m: 6.0
rail:
  head_width_m: 0.07
  name: test_rail
  nose_offset_m: 0.1
  flangeway_m: 0.04
  check_length_m: 6.0
"""


async def test_hostile_requests_are_refused_with_their_keys_and_change_nothing(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    before = await save_dump(session, path)
    cases = [
        ({"family": "0" * 64, "placement": {"main": design, "station": 2000.0}}, "junction.unknown_family"),
        ({"family": TURNOUT, "placement": {"main": design, "station": 18180.0}}, "junction.outside_track"),
        ({"family": TURNOUT, "placement": {"main": design, "station": -500.0}}, "junction.outside_track"),
        (
            {"family": "heavy_rail_crossover_r300_1in9", "placement": {"main": design, "station": 2000.0}},
            "junction.track_missing",
        ),
        (
            {
                "family": "heavy_rail_crossover_r300_1in9",
                "placement": {"main": design, "station": 2000.0, "second": "no-such-design"},
            },
            "junction.track_missing",
        ),
        (
            {"family": TURNOUT, "placement": {"main": "no-such-design", "station": 2000.0}},
            "junction.track_missing",
        ),
        (
            {"family": TURNOUT, "placement": {"main": design, "station": 2000.0, "hand": "up"}},
            "junction.bad_hand",
        ),
    ]
    for params, key in cases:
        error = await refused(session, "junction.place", params)
        assert error.key == key, (params, error.key, error)
    lines = ['a0: &a0 ["x", "x"]'] + [f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]" for i in range(1, 30)]
    bomb = LONG_TURNOUT + "\n".join(lines) + "\n"
    error = await refused(session, "junction.family_import", {"text": bomb})
    assert error.key == "family.definition"
    assert set(error.message_args) == {"line", "column", "message"}
    assert await save_dump(session, path) == before


async def test_a_turnout_on_a_leg_is_placed_beyond_its_junction_and_refused_inside(tmp_path):
    path = tmp_path / "k.coypub"
    session, design = await kralupy(path)
    imported = await ok(session, "junction.family_import", {"text": LONG_TURNOUT})
    assert imported["added"] is True
    placed = await place(session, imported["sha256"], design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    project = _project(session)
    start, end = junction_core.occupied_on_leg(project, placed["junction_id"], leg_id)
    length = station_end(session, leg_id)
    assert start == 0.0 and 30.0 < end < length - 30.0
    before = await save_dump(session, path)
    error = await refused(
        session,
        "junction.place",
        {"family": "heavy_rail_turnout_r300_1in9", "placement": {"main": leg_id, "station": end - 5.0}},
    )
    assert error.key == "junction.inside_junction"
    assert error.message_args["junction"] == placed["junction_id"]
    assert await save_dump(session, path) == before
    beyond = await place(session, "heavy_rail_turnout_r300_1in9", leg_id, end + 5.0)
    assert beyond["status"] == "ok"
    assert (await ok(session, "topology.validate", {"mode": "heavy_rail"}))["warnings"] == ()


async def test_a_diverging_leg_exports_to_landxml_and_reads_back(tmp_path):
    session, design = await kralupy(tmp_path / "k.coypub")
    placed = await place(session, TURNOUT, design, STRAIGHT_STATION)
    leg_id = placed["legs"]["diverging"]
    out = tmp_path / "leg.xml"
    await ok(session, "design.export_landxml", {"design_ids": [leg_id], "path": str(out)})
    (raw,) = read_landxml(out)
    read = to_alignment(raw, ProjectCRS("EPSG:5514")).alignment
    project = _project(session)
    leg = junction_core.evaluation(project, project.design_entry(leg_id)).alignment
    assert read.station_end - read.station_start == pytest.approx(
        leg.station_end - leg.station_start, abs=1e-6
    )
    stations = np.linspace(leg.station_start, leg.station_end, 25)
    ours = to_xyz(leg, stations)
    theirs = to_xyz(read, stations - leg.station_start + read.station_start)
    assert np.max(np.linalg.norm(ours[:, :2] - theirs[:, :2], axis=1)) < 1e-3
    e, n, _h = point_on(session, design, STRAIGHT_STATION)
    assert math.hypot(ours[0, 0] - e, ours[0, 1] - n) < 1e-6


def test_the_junction_rows_round_trip():
    from coypu_design.junctions import JunctionPlacement

    record = junction_rows.JunctionRecord(
        family_hash="a" * 64,
        placement=JunctionPlacement("crossover", "m", 12.5, "right", -1, "s"),
        status="flagged",
        reason=("junction.tracks_too_close", (3.5, 4.0)),
        legs=(("connecting", "leg"),),
        node_ids=("j/turnout", "j/turnout_2"),
        extent=(("m", 1.0, 2.0), ("s", 1.5, 2.5)),
        turnout_hash="b" * 64,
    )
    text = junction_rows.junction_text(record)
    assert junction_rows.junction_of(text) == record
    assert junction_rows.junction_text(junction_rows.junction_of(text)) == text
