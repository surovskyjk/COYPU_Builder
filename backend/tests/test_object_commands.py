"""T-191, criteria 5 to 7 over the commands: every mutating placement method is one history entry that undoes
and redoes to the identical file; a deleted generated object stays deleted; a project saves and reopens
bit-identically without the catalogue; instance meshes are cached by item and parameters; refusals carry their
keys; and `object.place` plus `object.instances` over IPC stay within their budget."""

from __future__ import annotations

import math
import statistics
import time
from importlib import resources

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_design.placement import errors
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_catalogue, placement_scene
from coypu_server.app import serve
from coypu_server.context import tile_of
from coypu_server.session import Session
from fixtures.synthetic.placement import (
    BEND_PIS,
    bend_session,
    call,
    dump,
    instance_rows,
    ok,
    refused,
    rows_of,
    saved,
)
from fixtures.synthetic.project_wire import Client

PLACE_BUDGET_MS = 100.0

LAMP = """schema: coypu/item/1
name: lamp_post
kind: furniture
modes: [heavy_rail, light_rail_tram]
parameters:
  height: 5 m
geometry:
  - cylinder:
      radius: 0.1 m
      height: height
      segments: 12
  - box:
      size: [0.6 m, 0.2 m, 0.1 m]
    translation: [0.3, 0, height]
attach_points:
  head:
    translation: [0.6, 0, height]
anchoring: world
height_ref: ground
follows: level
licence: CC0-1.0
attribution: COYPU Builder project
"""


async def _project(tmp_path) -> tuple[Session, str, str]:
    session, design_id = await bend_session()
    path = tmp_path / "objects.coypub"
    await ok(session, "project.save", {"path": str(path)})
    return session, design_id, path


def _lrs(design_id: str, s: float, y: float = 3.0) -> dict:
    return {"kind": "lrs", "alignment_id": design_id, "s": s, "y": y}


def _array(design_id: str, s_to: float = 900.0) -> dict:
    return {
        "kind": "array",
        "alignment": design_id,
        "s_from": 0.0,
        "s_to": s_to,
        "spacing": 60.0,
        "offset_y": 3.0,
    }


async def _step(session: Session, path, method: str, params: dict) -> dict:
    """Run one command, then check that undo restores the file byte for byte and redo repeats it."""
    before = await saved(session, path)
    revision = session.project.revision
    reply = await ok(session, method, params)
    assert session.project.revision == revision + 1, method
    after = await saved(session, path)
    assert after != before, method
    await ok(session, "history.undo")
    assert await saved(session, path) == before, method
    await ok(session, "history.redo")
    assert await saved(session, path) == after, method
    return reply


async def test_every_placement_command_undoes_and_redoes_to_the_identical_file(tmp_path):
    session, design_id, path = await _project(tmp_path)
    imported = await _step(session, path, "catalogue.import", {"text": LAMP})
    assert list(imported["added"]) == [imported["sha256"]]
    lamp = await _step(
        session,
        path,
        "object.place",
        {"ref": "lamp_post", "placement": {"kind": "world", "e": 1.0, "n": 2.0, "h": 3.0}},
    )
    mast = await _step(
        session, path, "object.place", {"ref": "catenary_mast_assembly", "placement": _lrs(design_id, 500.0)}
    )
    await _step(session, path, "object.move", {"ids": [mast["object_id"]], "delta": {"ds": 12.5, "dy": 0.5}})
    await _step(
        session,
        path,
        "object.move",
        {"ids": [lamp["object_id"]], "placement": {"kind": "world", "e": 5.0, "n": 6.0, "h": 7.0}},
    )
    await _step(session, path, "object.set", {"id": lamp["object_id"], "parameters": {"height": 6.0}})
    generator = await _step(
        session, path, "generator.create", {"kind": "array", "ref": "signal_post", "spec": _array(design_id)}
    )
    await _step(
        session, path, "generator.set", {"id": generator["generator_id"], "spec": _array(design_id, 1500.0)}
    )
    slots = (await ok(session, "object.list", {"generator": generator["generator_id"]}))["objects"]
    await _step(session, path, "object.delete", {"ids": [slots[4]["id"]]})
    await _step(session, path, "generator.delete", {"id": generator["generator_id"]})
    await _step(session, path, "object.delete", {"ids": [lamp["object_id"], mast["object_id"]]})


async def test_an_import_of_a_held_definition_writes_nothing(tmp_path):
    session, _design_id, path = await _project(tmp_path)
    await ok(session, "catalogue.import", {"text": LAMP})
    before = await saved(session, path)
    again = await ok(session, "catalogue.import", {"text": LAMP})
    assert not again["added"]
    assert await saved(session, path) == before


async def test_the_catalogue_lists_the_project_first_and_filters():
    session, _design_id = await bend_session()
    await ok(session, "catalogue.import", {"text": LAMP})
    entries = (await ok(session, "catalogue.list", {}))["entries"]
    assert entries[0]["name"] == "lamp_post" and entries[0]["source"] == "project"
    starters = resources.files("coypu_design.placement").joinpath("catalogue").iterdir()
    assert len(entries) == 1 + sum(1 for file in starters if file.name.endswith(".yaml"))  # the lamp first
    trams = (await ok(session, "catalogue.list", {"mode": "light_rail_tram"}))["entries"]
    assert {"lamp_post", "tram_pole_bracket"} <= {entry["name"] for entry in trams}
    assert "trolleybus_pole" not in {entry["name"] for entry in trams}
    vegetation = (await ok(session, "catalogue.list", {"kind": "vegetation"}))["entries"]
    assert [entry["name"] for entry in vegetation] == [
        "tree_birch",
        "tree_lime",
        "tree_simple",
        "tree_spruce",
    ]
    lamp = entries[0]
    assert [(p["name"], p["dimension"], p["default"]) for p in lamp["parameters"]] == [
        ("height", "length", 5.0)
    ]


async def test_refusals_carry_their_keys():
    session, design_id = await bend_session()
    world = {"kind": "world", "e": 0.0, "n": 0.0, "h": 0.0}
    cases = [
        ("object.place", {"ref": "catenary_mast_h", "placement": world}, errors.ANCHORING),
        ("object.place", {"ref": "bench", "placement": _lrs(design_id, 10.0)}, errors.ANCHORING),
        ("object.place", {"ref": "no_such_item", "placement": world}, errors.UNKNOWN_REF),
        (
            "object.place",
            {"ref": "bollard", "placement": world, "parameters": {"nope": 1.0}},
            errors.UNKNOWN_PARAMETER,
        ),
        (
            "object.place",
            {"ref": "signal_post", "placement": _lrs("missing", 10.0)},
            errors.ALIGNMENT_MISSING,
        ),
        ("object.place", {"ref": "signal_post", "placement": _lrs(design_id, 1e6)}, errors.STATION_RANGE),
        ("object.move", {"ids": ["missing"], "delta": {"dy": 1.0}}, errors.UNKNOWN_OBJECT),
        ("object.get", {"id": "missing"}, errors.UNKNOWN_OBJECT),
        ("generator.set", {"id": "missing", "parameters": {}}, errors.UNKNOWN_GENERATOR),
        ("catalogue.import", {"text": "schema: coypu/item/1\nname: x\n"}, errors.DEFINITION),
    ]
    revision = session.project.revision
    for method, params, key in cases:
        error = await refused(session, method, params)
        assert error.key == key, (method, params, error.key)
    assert session.project.revision == revision
    bad = await refused(session, "object.place", {"ref": "bollard", "placement": {**world, "e": math.inf}})
    assert bad.code == ErrorCode.BAD_PARAMS


async def test_a_station_a_hair_past_either_end_is_placed_at_that_end_and_beyond_it_is_refused():
    """T-254 contract 11 (F281): a station up to 1e-6 m past a track's end, as a sum of lengths gives it,
    places the object at the end; one 2e-6 m past it is refused as before. `object.move` follows the same
    rule."""
    session, design_id = await bend_session()
    alignment = placement_scene.alignment_of(session.project, design_id)
    assert alignment is not None
    start, end = alignment.station_start, alignment.station_end
    for asked, placed in ((end + 5e-7, end), (start - 5e-7, start), (end, end)):
        reply = await ok(session, "object.place", {"ref": "signal_post", "placement": _lrs(design_id, asked)})
        held = await ok(session, "object.get", {"id": reply["object_id"]})
        assert held["object"]["placement"]["s"] == placed, (asked, held["object"]["placement"])
    revision = session.project.revision
    for beyond in (end + 2e-6, start - 2e-6):
        error = await refused(
            session, "object.place", {"ref": "signal_post", "placement": _lrs(design_id, beyond)}
        )
        assert error.key == errors.STATION_RANGE
    assert session.project.revision == revision
    moved = await ok(session, "object.move", {"ids": [reply["object_id"]], "delta": {"ds": 5e-7}})
    held = await ok(session, "object.get", {"id": moved["ids"][0]})
    assert held["object"]["placement"]["s"] == end
    error = await refused(session, "object.move", {"ids": [reply["object_id"]], "delta": {"ds": 2e-6}})
    assert error.key == errors.STATION_RANGE


async def test_a_project_reopens_bit_identically_without_the_catalogue(tmp_path, monkeypatch):
    """Criterion 6: a project with an imported item, a placed assembly and an array saves and reopens to the
    same tables, objects and instances with the built-in catalogue gone, since every definition an object
    names is in the file."""
    session, design_id, path = await _project(tmp_path)
    await ok(session, "catalogue.import", {"text": LAMP})
    await ok(
        session,
        "object.place",
        {"ref": "lamp_post", "placement": {"kind": "world", "e": 1.0, "n": 2.0, "h": 3.0}},
    )
    await ok(session, "object.place", {"ref": "catenary_mast_assembly", "placement": _lrs(design_id, 700.0)})
    await ok(session, "generator.create", {"kind": "array", "ref": "signal_post", "spec": _array(design_id)})
    first = await saved(session, path)
    listed = await ok(session, "object.list", {})
    instances, instance_blobs = await call(session, "object.instances", {})
    await ok(session, "project.save", {"path": str(tmp_path / "elsewhere.coypub")})

    monkeypatch.setattr(placement_catalogue, "_BUILTIN", {})
    assert placement_catalogue.builtin() == {}
    reopened = Session(session_id="reopen", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    assert await ok(reopened, "object.list", {}) == listed
    again, again_blobs = await call(reopened, "object.instances", {})
    assert again["groups"] == instances["groups"]
    assert again_blobs["transforms"].tobytes() == instance_blobs["transforms"].tobytes()
    for group in again["groups"]:
        mesh, blobs = await call(reopened, "object.mesh", {"key": group["mesh_key"]})
        assert mesh["vertex_count"] > 0 and len(blobs["positions"]) == mesh["vertex_count"]
    copy = tmp_path / "copy.coypub"
    await ok(reopened, "project.save", {"path": str(copy)})
    assert dump(copy) == first


async def test_instance_meshes_are_built_once_per_item_and_parameters(tmp_path):
    """Three masts share one mesh; a parameter change makes a second; undo finds the first again, built
    once."""
    session, design_id, _path = await _project(tmp_path)
    ids = [
        (await ok(session, "object.place", {"ref": "signal_post", "placement": _lrs(design_id, s)}))[
            "object_id"
        ]
        for s in (100.0, 200.0, 300.0)
    ]
    instances, blobs = await call(session, "object.instances", {})
    groups = instances["groups"]
    assert {group["mesh_key"] for group in groups} == {groups[0]["mesh_key"]}
    assert sorted((group["count"], len(group["object_ids"])) for group in groups) == [(1, 1), (2, 2)]
    assert rows_of(blobs).shape == (3, 3, 4)
    key = instances["groups"][0]["mesh_key"]
    cache = session.project.placement
    built = cache.built
    first, first_blobs = await call(session, "object.mesh", {"key": key})
    await call(session, "object.mesh", {"key": key})
    assert cache.built - built <= 1
    await ok(session, "object.set", {"id": ids[1], "parameters": {"height": 7.0}})
    changed, _ = await call(session, "object.instances", {})
    assert sum(group["count"] for group in changed["groups"]) == 3
    assert len({group["mesh_key"] for group in changed["groups"]}) == 2
    await ok(session, "history.undo")
    restored, _ = await call(session, "object.instances", {})
    assert restored["groups"][0]["mesh_key"] == key
    built = cache.built
    again, again_blobs = await call(session, "object.mesh", {"key": key})
    assert cache.built == built
    assert again == first
    assert again_blobs["positions"].tobytes() == first_blobs["positions"].tobytes()


async def test_instances_of_a_tile_hold_only_its_objects(tmp_path):
    session, design_id, _path = await _project(tmp_path)
    await ok(
        session,
        "object.place",
        {"ref": "bollard", "placement": {"kind": "world", "e": -740000.0, "n": -1040000.0, "h": 200.0}},
    )
    await ok(
        session,
        "object.place",
        {"ref": "bollard", "placement": {"kind": "world", "e": -739000.0, "n": -1040000.0, "h": 200.0}},
    )
    everything, _ = await call(session, "object.instances", {})
    assert sum(group["count"] for group in everything["groups"]) == 2
    tile, blobs = await call(session, "object.instances", {"tile": list(tile_of((-740000.0, -1040000.0)))})
    assert sum(group["count"] for group in tile["groups"]) == 1
    assert np.abs(instance_rows(tile, blobs)[0, :, 3]).max() < 1.0


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


async def test_place_and_instances_are_within_their_budget_over_ipc(server):
    """Criterion 7: `object.place` of a mast assembly then `object.instances` over the websocket, median of 20
    at most 100 ms."""
    port = server.sockets[0].getsockname()[1]
    async with connect(f"ws://127.0.0.1:{port}", max_size=None) as ws:
        client = Client(ws)
        await client.new_project()
        created = await client.ok(
            "d",
            "design.create",
            {
                "name": "Bend",
                "pis": [{"e": -740000.0 + e, "n": -1040000.0 + n, "radius": r} for e, n, r in BEND_PIS],
                "vpis": [{"station": 0.0, "height": 200.0}, {"station": 3000.0, "height": 200.0}],
            },
        )
        timings: list[float] = []
        for step in range(20):
            started = time.perf_counter()
            await client.ok(
                f"p{step}",
                "object.place",
                {
                    "ref": "catenary_mast_assembly",
                    "placement": _lrs(created["design_id"], 100.0 + 60.0 * step),
                },
            )
            reply, blobs = await client.call(f"i{step}", "object.instances", {})
            timings.append((time.perf_counter() - started) * 1000.0)
            assert reply.type == "res"
            assert sum(group["count"] for group in reply.result["groups"]) == 5 * (step + 1)
    median = statistics.median(timings)
    print(f"object.place + object.instances over IPC: median {median:.1f} ms, max {max(timings):.1f} ms")
    assert median <= PLACE_BUDGET_MS
