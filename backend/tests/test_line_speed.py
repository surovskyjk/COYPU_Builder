"""T-190, the architect's decision 1: a design's line speed. `design.set_line_speed` stores it in the
design's row beside the design, as one undoable command; the checks read it as the design's speed, so with it
a curve can break `cant_deficiency.max`, which the speed a pack permits never does. A value at or below 0, or
above 400 km/h, is refused with its key.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_design.alignment.alignment_design import PI, VPI, AlignmentDesign
from coypu_document import design_codec
from coypu_document.design_codec import DesignCodecError, design_key
from coypu_kernel.modes import Mode
from coypu_server import design_commands
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client, _kralupy
from test_checks_live import _activate, _example_text
from test_checks_live import _kralupy as _kralupy_wire
from test_document_edits import Wire

TABLES = ("entity", "blob", "variant", "source_dataset", "source_file")
FAST_KMH = 150.0  # the 160 km/h band: 100 mm of deficiency, and Kralupy's curves need far more at this speed


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


def _dump(path: Path) -> dict[str, list]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        dump: dict[str, list] = {}
        for table in TABLES:
            names = ", ".join(row[1] for row in conn.execute(f"PRAGMA table_info({table})"))
            dump[table] = sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)
        return dump
    finally:
        conn.close()


async def _saved(client: Client, path: Path) -> dict[str, list]:
    await client.ok("save", "project.save", {"path": str(path)})
    return _dump(path)


def _deficiency(reply: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in reply["checks"]["issues_in_span"] if item["check"] == "cant_deficiency.max"]


async def test_set_undo_and_redo_give_byte_identical_files(server, tmp_path):
    port = server.sockets[0].getsockname()[1]
    path = tmp_path / "speed.coypub"
    async with connect(f"ws://127.0.0.1:{port}") as ws:
        client = Client(ws)
        await client.new_project()
        await _kralupy(client)
        alignment_id = (await client.ok("g", "project.get"))["alignments"][0]["alignment_id"]
        design_id = (await client.ok("d", "design.derive", {"alignment_id": alignment_id}))["design_id"]
        before = await _saved(client, path)
        reply = await client.ok(
            "s", "design.set_line_speed", {"design_id": design_id, "line_speed_kmh": FAST_KMH}
        )
        assert reply["line_speed_kmh"] == FAST_KMH
        after = await _saved(client, path)
        assert after != before
        assert (await client.ok("get", "design.get", {"design_id": design_id}))["line_speed_kmh"] == FAST_KMH
        await client.ok("u", "history.undo")
        assert await _saved(client, path) == before
        assert (await client.ok("get2", "design.get", {"design_id": design_id}))["line_speed_kmh"] is None
        await client.ok("r", "history.redo")
        assert await _saved(client, path) == after
        cleared = await client.ok(
            "c", "design.set_line_speed", {"design_id": design_id, "line_speed_kmh": None}
        )
        assert cleared["line_speed_kmh"] is None
        assert await _saved(client, path) == before


@pytest.mark.parametrize("value", [0.0, -5.0, 400.5])
async def test_a_speed_at_or_below_zero_or_above_400_is_refused_with_its_key(value):
    wire = Wire()
    design_id = await _kralupy_wire(wire)
    revision = wire.project.revision
    reply, _blobs, _events = await wire.call(
        "design.set_line_speed", {"design_id": design_id, "line_speed_kmh": value}
    )
    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
    assert reply.error.key == design_commands.LINE_SPEED_REFUSED_KEY
    assert reply.error.args == {"value": value, "max": 400.0}
    assert wire.project.revision == revision
    assert wire.project.design_entry(design_id).line_speed_kmh is None


async def test_the_top_speed_is_accepted_and_an_unchanged_speed_records_nothing():
    wire = Wire()
    design_id = await _kralupy_wire(wire)
    await wire.ok("design.set_line_speed", {"design_id": design_id, "line_speed_kmh": 400.0})
    revision = wire.project.revision
    await wire.ok("design.set_line_speed", {"design_id": design_id, "line_speed_kmh": 400.0})
    assert wire.project.revision == revision


async def test_a_line_speed_breaks_the_cant_deficiency_live_and_clearing_it_removes_the_issue():
    wire = Wire()
    design_id = await _kralupy_wire(wire)
    await _activate(wire, _example_text())
    await wire.ok("checks.run")
    permitted = await wire.ok("checks.issues", {"object": design_id})
    assert not [item for item in permitted["issues"] if item["check"] == "cant_deficiency.max"]
    fast = await wire.ok("design.set_line_speed", {"design_id": design_id, "line_speed_kmh": FAST_KMH})
    found = _deficiency(fast)
    assert found, "a line speed of 150 km/h must break the 100 mm deficiency on Kralupy's curves"
    for issue in found:
        assert issue["args"]["speed_kmh"] == FAST_KMH
        assert issue["value"] > issue["limit"] == 100.0
        assert issue["args"]["design"] == design_id
    await wire.ok("checks.run")
    full = await wire.ok("checks.issues", {"object": design_id})
    assert {item["id"] for item in found} <= {item["id"] for item in full["issues"]}
    cleared = await wire.ok("design.set_line_speed", {"design_id": design_id, "line_speed_kmh": None})
    assert _deficiency(cleared) == []
    await wire.ok("checks.run")
    after = await wire.ok("checks.issues", {"object": design_id})
    assert not [item for item in after["issues"] if item["check"] == "cant_deficiency.max"]


async def test_an_edit_keeps_the_line_speed_and_the_speed_leaves_the_design_key_alone():
    wire = Wire()
    design_id = await _kralupy_wire(wire)
    key = wire.project.design_entry(design_id).key
    await wire.ok("design.set_line_speed", {"design_id": design_id, "line_speed_kmh": 90.0})
    entry = wire.project.design_entry(design_id)
    assert entry.key == key == design_key(entry.design)
    design = await wire.ok("design.get", {"design_id": design_id})
    edit = {"kind": "set_radius", "index": 4, "radius": float(design["pis"][4]["radius"]) + 10.0}
    await wire.ok("design.edit", {"design_id": design_id, "edit": edit})
    assert wire.project.design_entry(design_id).line_speed_kmh == 90.0


async def test_a_variant_copy_and_the_hooks_of_an_edit_keep_the_line_speed():
    """Integration 7: the line speed lives in the design's row beside the section regions and the junction
    records, so a variant copy carries it to the copy and the store of an edit keeps it with the rest."""
    wire = Wire()
    design_id = await _kralupy_wire(wire)
    await wire.ok("design.set_line_speed", {"design_id": design_id, "line_speed_kmh": 90.0})
    lineage = wire.project.design_entry(design_id).lineage
    variant = (await wire.ok("variant.create", {"name": "B"}))["id"]
    await wire.ok("variant.activate", {"id": variant})
    (copy,) = (
        design
        for design, entry in wire.project.alignment_designs().items()
        if entry.lineage == lineage and entry.variant_id == variant
    )
    assert copy != design_id
    assert wire.project.design_entry(copy).line_speed_kmh == 90.0
    design = await wire.ok("design.get", {"design_id": copy})
    assert design["line_speed_kmh"] == 90.0
    edit = {"kind": "set_radius", "index": 4, "radius": float(design["pis"][4]["radius"]) + 10.0}
    await wire.ok("design.edit", {"design_id": copy, "edit": edit})
    assert wire.project.design_entry(copy).line_speed_kmh == 90.0


def test_the_codec_writes_the_speed_only_when_there_is_one_and_reads_it_back():
    wire_design = _example_design()
    plain = design_codec.data_text(wire_design, None)
    assert "line_speed_kmh" not in plain
    assert design_codec.line_speed_from_text(plain) is None
    text = design_codec.data_text(wire_design, None, line_speed_kmh=120.0)
    assert design_codec.line_speed_from_text(text) == 120.0
    assert design_codec.data_from_text(text, wire_design.id)[0] == wire_design
    with pytest.raises(DesignCodecError):
        design_codec.line_speed_from_text(text.replace("120.0", '"fast"'))


def _example_design() -> AlignmentDesign:
    return AlignmentDesign(
        id="d",
        name="d",
        mode=Mode.HEAVY_RAIL,
        station_start=0.0,
        pis=(PI(0.0, 0.0, None), PI(500.0, 0.0, 600.0), PI(1000.0, 300.0, None)),
        vpis=(VPI(0.0, 200.0), VPI(1000.0, 201.0)),
    )
