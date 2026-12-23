"""T-156, Part A1: the change report of a re-import, the open-time reconcile of a context file, and the user's
per-object overrides (hidden, a building's height, a note). Synthetic data only: every file is written by the
test, and the project file is written and edited by the test.
"""

from __future__ import annotations

import asyncio
import json
import math
import sqlite3
import struct
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import laspy
import msgspec
import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_document import coypub
from coypu_io_gis.sources import registry, runner
from coypu_io_gis.terrain import register_builtin_readers
from coypu_io_gis.vector import register_vector_readers
from coypu_kernel.terrain import TerrainGrid, TerrainPoints, TerrainTin
from coypu_model.context import ObjectOverride, refused_character
from coypu_model.sources import (
    MAX_REPORTED_CHANGES,
    ChangedObject,
    FileOrigin,
    ObjectRecord,
    ProviderOrigin,
    Reconciliation,
    SourceKind,
    change_report,
)
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame, unpack_blob
from coypu_protocol.messages import METHODS, Envelope, ImportRunResult
from coypu_server import context as context_module
from coypu_server import handlers
from coypu_server.app import serve
from coypu_server.handlers import _reads_differently
from fixtures.synthetic.vector import write_geojson

TX, TY = -1458, -2004  # the tile of the houses below: 512 m square, Křovák East North
E0, N0 = 512.0 * TX, 512.0 * TY


@pytest.fixture(autouse=True)
def vector_readers(monkeypatch):
    monkeypatch.setattr(registry, "_READERS", {})
    register_builtin_readers()
    register_vector_readers()


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def _call(ws, request_id: str, method: str, params: dict[str, Any] | None = None):
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )
    while True:
        frame = await asyncio.wait_for(ws.recv(), 10.0)
        envelope, tail = decode_frame(frame)
        if envelope.type == "evt":
            continue
        assert envelope.id == request_id, f"the reply to {request_id} carries the id {envelope.id}"
        return envelope, tail


async def _open(ws) -> None:
    await _call(ws, "h", "session.hello", {"client": "pytest", "client_version": "0"})
    reply, _ = await _call(ws, "p", "project.new", {"crs": "EPSG:5514"})
    assert reply.type == "res", reply.error


async def _import(ws, request_id: str, kind: str, path: Path, reimport_of: str | None = None) -> dict:
    body: dict[str, Any] = {
        "settings": {"horizontal_crs": "EPSG:5514"},
        "kind": kind,
        "path": str(path),
    }
    if reimport_of is not None:
        body["reimport_of"] = reimport_of
    reply, _ = await _call(ws, request_id, "import.run", body)
    assert reply.type == "res", reply.error
    return reply.result


def _house(name: str, index: int, height: float) -> dict[str, Any]:
    e, n = E0 + 40.0 + 60.0 * index, N0 + 40.0
    ring = [[e, n], [e + 20.0, n], [e + 20.0, n + 20.0], [e, n + 20.0], [e, n]]
    return {
        "type": "Feature",
        "id": name,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {"building": "yes", "height": height},
    }


def _houses(tmp_path: Path, name: str, houses: list[dict[str, Any]]) -> Path:
    return write_geojson(tmp_path / name, {"type": "FeatureCollection", "features": houses})


def _three_houses(tmp_path: Path, name: str, heights: tuple[float, float, float]) -> Path:
    return _houses(tmp_path, name, [_house(f"h{i}", i, heights[i]) for i in range(3)])


def _water(tmp_path: Path) -> Path:
    line = {
        "type": "Feature",
        "id": "river",
        "geometry": {
            "type": "LineString",
            "coordinates": [[E0 + 50.0, N0 + 200.0], [E0 + 200.0, N0 + 200.0]],
        },
        "properties": {"waterway": "river"},
    }
    return write_geojson(tmp_path / "water.geojson", {"type": "FeatureCollection", "features": [line]})


async def _tile_polygon_ids(ws, kind: str = "buildings") -> list[str]:
    listed, _ = await _call(ws, "tl", "context.tile", {"kind": kind, "tx": TX, "ty": TY})
    assert listed.type == "res", listed.error
    return [feature["id"] for feature in listed.result["features"] if feature["geometry"] == "polygon"]


async def _mesh_objects(ws) -> dict[str, dict[str, Any]]:
    reply, _ = await _call(ws, "m", "context.mesh", {"kind": "buildings", "tx": TX, "ty": TY})
    assert reply.type == "res", reply.error
    return {summary["id"]: summary for summary in reply.result["objects"]}


async def _overrides(ws, source_id: str | None = None) -> dict[str, dict[str, Any]]:
    reply, _ = await _call(ws, "ov", "context.overrides", {"source_id": source_id})
    assert reply.type == "res", reply.error
    return {item["object_id"]: item for item in reply.result["overrides"]}


async def _set_override(ws, object_id: str, **fields: Any):
    return await _call(ws, "so", "context.override", {"object_id": object_id, **fields})


def _reclassified(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every building is classified as a house, where the file read under the scheme "none" as ''. The
    re-read of the file then differs from the stored objects, through their subclass and content hash."""
    original = runner.classify

    def classify_as_house(kind, feature, scheme):
        if kind is SourceKind.BUILDINGS:
            return "house"
        return original(kind, feature, scheme)

    monkeypatch.setattr(runner, "classify", classify_as_house)


# --- the change report (criterion 1) -----------------------------------------------------------------------


def _record(key: str) -> ObjectRecord:
    return ObjectRecord(key, f"id-{key}", "hash")


def test_the_change_report_counts_every_object_and_caps_each_list_at_the_limit():
    added = [f"a{i}" for i in range(MAX_REPORTED_CHANGES + 1)]
    objects = tuple(_record(key) for key in added) + (_record("c0"), _record("c1"))
    reconciliation = Reconciliation(
        added=tuple(added),
        changed=("c0", "c1"),
        unchanged=("u0", "u1", "u2"),
        removed=("gone",),
        objects=objects,
    )
    previous = (_record("gone"), _record("c0"), _record("c1"))
    report = change_report(reconciliation, previous, {})
    assert (report.added_count, report.changed_count, report.removed_count) == (
        MAX_REPORTED_CHANGES + 1,
        2,
        1,
    )
    assert report.unchanged_count == 3
    assert len(report.added) == MAX_REPORTED_CHANGES
    assert len(report.changed) == 2 and len(report.removed) == 1
    assert report.truncated is True


def test_a_report_of_exactly_the_limit_is_not_truncated():
    added = [f"a{i}" for i in range(MAX_REPORTED_CHANGES)]
    reconciliation = Reconciliation(
        added=tuple(added),
        changed=(),
        unchanged=(),
        removed=(),
        objects=tuple(_record(key) for key in added),
    )
    report = change_report(reconciliation, (), {})
    assert len(report.added) == MAX_REPORTED_CHANGES
    assert (report.added_count, report.truncated) == (MAX_REPORTED_CHANGES, False)


def test_a_removed_object_takes_its_guid_subclass_and_anchor_from_the_previous_import():
    previous = (_record("gone"),)
    reconciliation = Reconciliation(added=(), changed=(), unchanged=(), removed=("gone",), objects=())
    with_details = change_report(reconciliation, previous, {"gone": ("house", (1.0, 2.0, 3.0))})
    assert with_details.removed == (ChangedObject("gone", "id-gone", "house", (1.0, 2.0, 3.0)),)
    without = change_report(reconciliation, previous, {})
    assert without.removed == (ChangedObject("gone", "id-gone", None, None),)


def test_an_override_is_orphaned_only_when_its_object_is_not_in_the_new_list():
    objects = (_record("kept"),)
    reconciliation = Reconciliation(added=(), changed=(), unchanged=("kept",), removed=(), objects=objects)
    report = change_report(reconciliation, objects, {}, ["id-kept", "id-gone", "id-gone"])
    assert report.orphaned_overrides == ("id-gone",)
    assert report.truncated is False


def test_the_three_methods_and_the_import_result_carry_the_change_report():
    by_name = {spec.name: spec for spec in METHODS}
    assert by_name["source.changes"].mutates is False
    assert by_name["context.override"].mutates is True
    assert by_name["context.overrides"].mutates is False
    assert "changes" in {field.name for field in msgspec.structs.fields(ImportRunResult)}


# --- the open-time reconcile of a context file (criterion 2) -----------------------------------------------


async def test_an_open_that_reads_a_context_file_differently_warns_stores_the_report_and_leaves_it_unsaved(
    server_url, tmp_path, monkeypatch
):
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    houses = _three_houses(tmp_path, "houses.geojson", (9.0, 9.0, 9.0))
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i", "buildings", houses)
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        _reclassified(monkeypatch)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert opened.result["dirty"] is True
        expected = (
            "'houses' was read differently by this version: 0 added, 3 changed, 0 removed. "
            "See its changes in the Layers panel."
        )
        assert expected in opened.result["warnings"]
        changes, _ = await _call(ws, "c", "source.changes", {"source_id": imported["source_id"]})
        assert changes.type == "res", changes.error
        report = changes.result["changes"]
        assert (report["added_count"], report["changed_count"], report["removed_count"]) == (0, 3, 0)
        assert {item["subclass"] for item in report["changed"]} == {"house"}
        assert report["truncated"] is False
        # the stored report survives a save and an open that reads the file the same way
        resaved, _ = await _call(ws, "s2", "project.save", {"path": str(target)})
        assert resaved.type == "res", resaved.error
        reopened, _ = await _call(ws, "o2", "project.open", {"path": str(target)})
        assert reopened.type == "res", reopened.error
        assert reopened.result["dirty"] is False
        assert expected not in reopened.result["warnings"]
        kept, _ = await _call(ws, "c2", "source.changes", {"source_id": imported["source_id"]})
        assert kept.result["changes"]["changed_count"] == 3


async def test_an_open_that_reads_a_context_file_the_same_way_is_silent(server_url, tmp_path):
    houses = _three_houses(tmp_path, "houses.geojson", (9.0, 9.0, 9.0))
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i", "buildings", houses)
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert opened.result["warnings"] == []
        assert opened.result["dirty"] is False
        changes, _ = await _call(ws, "c", "source.changes", {"source_id": imported["source_id"]})
        assert changes.result["changes"] is None


# --- the overrides (criterion 5) ---------------------------------------------------------------------------


async def test_a_hidden_building_is_absent_from_its_tile_and_its_context_mesh(server_url, tmp_path):
    houses = _three_houses(tmp_path, "houses.geojson", (9.0, 9.0, 9.0))
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i", "buildings", houses)
        assert imported["source_id"]
        ids = await _tile_polygon_ids(ws)
        assert len(ids) == 3
        assert set(await _mesh_objects(ws)) == set(ids)
        hidden, _ = await _set_override(ws, ids[0], hidden=True)
        assert hidden.type == "res", hidden.error
        assert set(await _mesh_objects(ws)) == set(ids[1:])
        assert await _tile_polygon_ids(ws) == ids[1:]


async def test_a_height_override_replaces_the_height_and_keeps_the_computed_one_in_the_summary(
    server_url, tmp_path
):
    houses = _three_houses(tmp_path, "houses.geojson", (9.0, 9.0, 9.0))
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", houses)
        ids = await _tile_polygon_ids(ws)
        before = await _mesh_objects(ws)
        assert "computed_height_m" not in before[ids[0]]
        set_height, _ = await _set_override(ws, ids[0], height_m=20.0)
        assert set_height.type == "res", set_height.error
        after = await _mesh_objects(ws)
        summary = after[ids[0]]
        assert summary["height_m"] == pytest.approx(20.0)
        assert summary["height_rule"] == "user"
        assert summary["computed_height_m"] == pytest.approx(9.0)
        assert summary["computed_rule"] == before[ids[0]]["height_rule"]
        assert "computed_height_m" not in after[ids[1]]


async def test_overrides_survive_save_and_open_and_a_hidden_object_stays_hidden(server_url, tmp_path):
    houses = _three_houses(tmp_path, "houses.geojson", (9.0, 9.0, 9.0))
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i", "buildings", houses)
        ids = await _tile_polygon_ids(ws)
        await _set_override(ws, ids[0], hidden=True, note="a shed")
        await _set_override(ws, ids[1], height_m=15.0)
        before = await _overrides(ws, imported["source_id"])
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        after = await _overrides(ws)
        assert after == before
        assert after[ids[0]]["hidden"] is True and after[ids[0]]["note"] == "a shed"
        assert after[ids[1]]["height_m"] == pytest.approx(15.0)
        assert set(await _tile_polygon_ids(ws)) == set(ids[1:])


async def test_a_reimport_orphans_the_override_of_a_removed_object_and_keeps_a_changed_one(
    server_url, tmp_path
):
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        source_id = first["source_id"]
        # every house changes height once, which reports each house's key with its GUID
        learned = await _import(
            ws, "r0", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), source_id
        )
        guid = {item["key"]: item["id"] for item in learned["changes"]["changed"]}
        assert set(guid) == {"h0", "h1", "h2"}
        await _set_override(ws, guid["h0"], hidden=True)
        await _set_override(ws, guid["h1"], height_m=15.0)
        # h0 is removed, h1 changes, h2 is kept as it was
        rebuilt = _houses(tmp_path, "c.geojson", [_house("h1", 1, 12.0), _house("h2", 2, 10.0)])
        result = await _import(ws, "r1", "buildings", rebuilt, source_id)
        report = result["changes"]
        assert (report["removed_count"], report["changed_count"]) == (1, 1)
        assert [item["id"] for item in report["removed"]] == [guid["h0"]]
        assert [item["id"] for item in report["changed"]] == [guid["h1"]]
        assert report["orphaned_overrides"] == [guid["h0"]]
        listed = await _overrides(ws, source_id)
        assert set(listed) == {guid["h1"]}
        assert listed[guid["h1"]]["height_m"] == pytest.approx(15.0)
        stored, _ = await _call(ws, "c", "source.changes", {"source_id": source_id})
        assert stored.result["changes"]["orphaned_overrides"] == [guid["h0"]]


async def test_an_open_that_reads_a_context_file_differently_orphans_the_override_of_a_removed_object(
    server_url, tmp_path, monkeypatch
):
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        source_id = first["source_id"]
        learned = await _import(
            ws, "r0", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), source_id
        )
        guid = {item["key"]: item["id"] for item in learned["changes"]["changed"]}
        await _set_override(ws, guid["h2"], hidden=True)
        await _set_override(ws, guid["h1"], height_m=15.0)
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    original = runner.classify

    def without_h2(kind, feature, scheme):
        if feature.key == "h2":  # the file no longer holds this house: it is read as removed
            return None
        return original(kind, feature, scheme)

    monkeypatch.setattr(runner, "classify", without_h2)
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert opened.result["dirty"] is True
        expected = (
            "'a' was read differently by this version: 0 added, 0 changed, 1 removed. "
            "See its changes in the Layers panel."
        )
        assert expected in opened.result["warnings"]
        stored, _ = await _call(ws, "c", "source.changes", {"source_id": source_id})
        report = stored.result["changes"]
        assert [item["id"] for item in report["removed"]] == [guid["h2"]]
        assert report["orphaned_overrides"] == [guid["h2"]]
        listed = await _overrides(ws)
        assert set(listed) == {guid["h1"]}
        assert listed[guid["h1"]]["height_m"] == pytest.approx(15.0)


async def test_a_height_override_on_a_non_building_is_refused_with_bad_params(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "water", _water(tmp_path))
        listed, _ = await _call(ws, "tl", "context.tile", {"kind": "water", "tx": TX, "ty": TY})
        assert listed.type == "res", listed.error
        river = listed.result["features"][0]["id"]
        reply, _ = await _set_override(ws, river, height_m=5.0)
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")


async def test_crafted_override_rows_are_dropped_with_one_warning_each_and_the_open_succeeds(
    server_url, tmp_path
):
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        water = await _import(ws, "w", "water", _water(tmp_path))
        ids = await _tile_polygon_ids(ws)
        await _set_override(ws, ids[0], hidden=True)
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    building, water_id = imported["source_id"], water["source_id"]
    valid = {"hidden": False, "height_m": None, "note": ""}
    crafted = [
        ("crafted-json", building, "not json", "its data is not valid JSON"),
        ("crafted-extra", building, json.dumps({**valid, "extra": 1}), "its fields are not"),
        ("crafted-type", building, json.dumps({**valid, "hidden": "yes"}), "a value is out of range"),
        ("crafted-range", building, json.dumps({**valid, "height_m": 9999.0}), "a value is out of range"),
        ("crafted-nan", building, '{"hidden": false, "height_m": NaN, "note": ""}', "a number is not finite"),
        ("crafted-size", building, json.dumps({**valid, "note": "x" * 2100}), "its data is too large"),
        ("crafted-source", "no-such-source", json.dumps(valid), "its source is not in the project"),
        (
            "crafted-height-water",
            water_id,
            json.dumps({**valid, "height_m": 5.0}),
            "only a building takes a height",
        ),
    ]
    with sqlite3.connect(target) as conn:
        for object_id, parent, data, _reason in crafted:
            conn.execute(
                "INSERT INTO entity (id, kind, parent, data) VALUES (?, ?, ?, ?)",
                (object_id, coypub.OVERRIDE_KIND, parent, data),
            )
        conn.execute(
            "INSERT INTO entity (id, kind, parent, data) VALUES (?, ?, ?, ?)",
            ("crafted-ghost", coypub.OVERRIDE_KIND, building, json.dumps({**valid, "hidden": True})),
        )
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        warnings = opened.result["warnings"]
        for object_id, _parent, _data, reason in crafted:
            dropped = [warning for warning in warnings if f"'{object_id}'" in warning]
            assert len(dropped) == 1, (object_id, dropped)
            assert "is dropped" in dropped[0] and reason in dropped[0], (object_id, dropped)
        ghost = [warning for warning in warnings if "'crafted-ghost'" in warning]
        assert len(ghost) == 1 and "names no object of" in ghost[0]
        assert {item["object_id"] for item in (await _overrides(ws)).values()} == {ids[0]}


async def test_a_wrong_value_in_a_context_override_is_refused_before_anything_changes(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        too_tall, _ = await _set_override(ws, ids[0], height_m=9999.0)
        assert (too_tall.type, too_tall.error.code) == ("err", "E_BAD_PARAMS")
        too_long, _ = await _set_override(ws, ids[0], note="x" * 201)
        assert (too_long.type, too_long.error.code) == ("err", "E_BAD_PARAMS")
        unknown, _ = await _set_override(ws, "no-such-object", hidden=True)
        assert (unknown.type, unknown.error.code) == ("err", "E_NOT_FOUND")
        assert await _overrides(ws) == {}


# --- the bounds of the reader ------------------------------------------------------------------------------


def test_the_override_row_cap_is_one_hundred_thousand_rows():
    assert coypub.MAX_OVERRIDE_ROWS == 100_000


def test_rows_past_the_cap_are_not_read_and_one_warning_says_so(monkeypatch):
    monkeypatch.setattr(coypub, "MAX_OVERRIDE_ROWS", 2)
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE entity (id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, data TEXT NOT NULL)"
    )
    for object_id in ("row-1", "row-2", "row-3"):
        conn.execute(
            "INSERT INTO entity (id, kind, parent, data) VALUES (?, ?, ?, ?)",
            (object_id, coypub.OVERRIDE_KIND, "missing", "{}"),
        )
    overrides, warnings = coypub._decode_overrides(conn, {})
    assert overrides == {}
    assert warnings[0] == "the file holds more than 2 context overrides; the rest are dropped"
    assert not any("'row-3'" in warning for warning in warnings)
    assert sum("'row-1'" in warning for warning in warnings) == 1
    assert sum("'row-2'" in warning for warning in warnings) == 1
    conn.close()


VALID_OVERRIDE = json.dumps({"hidden": True, "height_m": None, "note": ""})


def _memory_entities(rows) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE entity (id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, data TEXT NOT NULL)"
    )
    conn.executemany(
        "INSERT INTO entity (id, kind, parent, data) VALUES (?, ?, ?, ?)",
        [(object_id, coypub.OVERRIDE_KIND, parent, data) for object_id, parent, data in rows],
    )
    return conn


def _insert_rows(target: Path, rows: list[tuple[Any, Any, Any]]) -> None:
    conn = sqlite3.connect(target)
    try:
        with conn:
            conn.executemany(
                "INSERT INTO entity (id, kind, parent, data) VALUES (?, ?, ?, ?)",
                [(object_id, coypub.OVERRIDE_KIND, parent, data) for object_id, parent, data in rows],
            )
    finally:
        conn.close()


async def _saved_with_one_override(server_url, tmp_path: Path) -> tuple[Path, str, list[str]]:
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        imported = await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        await _set_override(ws, ids[0], hidden=True)
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    return target, imported["source_id"], ids


async def _call_sized(ws, request_id: str, method: str, params: dict[str, Any] | None = None):
    """A call's reply, its tail, and the size of its whole frame in bytes."""
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )
    while True:
        frame = await asyncio.wait_for(ws.recv(), 10.0)
        envelope, tail = decode_frame(frame)
        if envelope.type == "evt":
            continue
        assert envelope.id == request_id, f"the reply to {request_id} carries the id {envelope.id}"
        return envelope, tail, len(frame)


async def _reply_to(ws, request_id: str):
    while True:
        envelope, tail = decode_frame(await asyncio.wait_for(ws.recv(), 10.0))
        if envelope.type != "evt":
            assert envelope.id == request_id, f"the reply to {request_id} carries the id {envelope.id}"
            return envelope, tail


async def _tile_polygons(ws) -> list[dict[str, Any]]:
    listed, _ = await _call(ws, "tl", "context.tile", {"kind": "buildings", "tx": TX, "ty": TY})
    assert listed.type == "res", listed.error
    return [feature for feature in listed.result["features"] if feature["geometry"] == "polygon"]


# --- the change report: every list is cut at the limit and counted whole (A2, A2b, A2c, A3) ----------------


def _reconciled(added=(), changed=(), removed=(), objects=()) -> Reconciliation:
    return Reconciliation(
        added=tuple(added),
        changed=tuple(changed),
        unchanged=(),
        removed=tuple(removed),
        objects=tuple(objects),
    )


@pytest.mark.parametrize("list_name", ["changed", "removed", "orphaned"])
def test_a_list_of_more_than_the_limit_is_cut_and_counted_whole(list_name):
    keys = [f"k{i}" for i in range(MAX_REPORTED_CHANGES + 1)]
    records = tuple(_record(key) for key in keys)
    if list_name == "changed":
        reconciliation = _reconciled(changed=keys, objects=records)
        overrides = ()
    elif list_name == "removed":
        reconciliation = _reconciled(removed=keys)
        overrides = ()
    else:
        reconciliation = _reconciled()
        overrides = [f"gone-{i}" for i in range(MAX_REPORTED_CHANGES + 1)]
    report = change_report(reconciliation, records, {}, overrides)
    listed = {"changed": report.changed, "removed": report.removed, "orphaned": report.orphaned_overrides}
    counts = {
        "changed": report.changed_count,
        "removed": report.removed_count,
        "orphaned": report.orphaned_count,
    }
    assert len(listed[list_name]) == MAX_REPORTED_CHANGES
    assert counts[list_name] == MAX_REPORTED_CHANGES + 1
    assert report.truncated is True


@pytest.mark.parametrize("list_name", ["changed", "removed", "orphaned"])
def test_a_report_truncates_when_only_one_other_list_is_past_the_limit(list_name):
    keys = [f"k{i}" for i in range(MAX_REPORTED_CHANGES + 1)]
    records = tuple(_record(key) for key in keys)
    if list_name == "changed":
        reconciliation = _reconciled(changed=keys, objects=records)
        overrides = ()
    elif list_name == "removed":
        reconciliation = _reconciled(removed=keys)
        overrides = ()
    else:
        reconciliation = _reconciled()
        overrides = [f"gone-{i}" for i in range(MAX_REPORTED_CHANGES + 1)]
    assert change_report(reconciliation, records, {}, overrides).truncated is True


# --- the change report of a re-import is described for at most the limit (F5) ------------------------------


def test_a_re_import_describes_at_most_the_limit_of_changed_objects(monkeypatch):
    count = MAX_REPORTED_CHANGES + 500
    keys = [f"c{i}" for i in range(count)]
    current = tuple(ObjectRecord(key, f"id-{key}", "new") for key in keys)
    earlier = tuple(ObjectRecord(key, f"id-{key}", "old") for key in keys)
    outcome = runner.ImportOutcome(
        dataset=SimpleNamespace(objects=current),
        payloads={},
        reconciliation=_reconciled(changed=keys, objects=current),
        warnings=(),
    )
    calls: list[object] = []
    original = runner._place_of

    def counting(payload):
        calls.append(payload)
        return original(payload)

    monkeypatch.setattr(runner, "_place_of", counting)
    report = runner.changes_of(outcome, SimpleNamespace(objects=earlier), {}, ())
    assert len(calls) == MAX_REPORTED_CHANGES
    assert (report.changed_count, len(report.changed), report.truncated) == (
        count,
        MAX_REPORTED_CHANGES,
        True,
    )


# --- the reader's bounds: warnings, bounded reads and the rows it drops (F1, F2, F9, F11) -----------------


def test_a_hundred_thousand_rows_naming_no_object_give_a_bounded_list_of_warnings():
    conn = _memory_entities((f"ghost-{i}", "no-such-source", VALID_OVERRIDE) for i in range(100_000))
    try:
        overrides, warnings = coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    assert overrides == {}
    assert len(warnings) <= 22
    assert warnings[-1] == "and 99980 more context overrides are dropped: its source is not in the project"


def test_twenty_five_rows_for_one_reason_name_twenty_objects_and_one_line_counts_the_rest():
    conn = _memory_entities((f"ghost-{i}", "no-such-source", VALID_OVERRIDE) for i in range(25))
    try:
        _overrides_read, warnings = coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    named = [warning for warning in warnings if warning.startswith("a context override of object '")]
    assert len(named) == 20
    assert all("is dropped: its source is not in the project" in warning for warning in named)
    assert warnings[-1] == "and 5 more context overrides are dropped: its source is not in the project"
    assert len(warnings) == 21


def test_forty_rows_of_five_megabytes_are_each_dropped_as_too_large():
    big = "x" * 5_000_000
    conn = _memory_entities((f"big-{i}", "no-such-source", big) for i in range(40))
    try:
        overrides, warnings = coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    assert overrides == {}
    assert len(warnings) == 21
    assert all("is dropped: its data is too large" in warning for warning in warnings[:20])
    assert warnings[-1] == "and 20 more context overrides are dropped: its data is too large"


def test_the_reader_reads_each_column_only_up_to_its_bound(monkeypatch):
    read: dict[str, list[int]] = {}
    original = coypub._column

    def recording(raw, limit, what):
        read.setdefault(what, []).append(len(raw))
        return original(raw, limit, what)

    monkeypatch.setattr(coypub, "_column", recording)
    big = "x" * 5_000_000
    conn = _memory_entities((f"big-{i}", "no-such-source", big) for i in range(3))
    try:
        coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    assert max(read["data"]) == coypub.MAX_OVERRIDE_ROW_BYTES + 1
    assert max(read["object id"]) <= coypub.OVERRIDE_ID_BYTES + 1
    assert max(read["source id"]) <= coypub.OVERRIDE_ID_BYTES + 1


async def test_a_hundred_thousand_crafted_rows_open_with_a_bounded_reply(server_url, tmp_path):
    target, _source_id, _ids = await _saved_with_one_override(server_url, tmp_path)
    _insert_rows(target, [(f"ghost-{i}", "no-such-source", VALID_OVERRIDE) for i in range(100_000)])
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _tail, size = await _call_sized(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        overrides = [warning for warning in opened.result["warnings"] if "context override" in warning]
        assert len(overrides) <= 22
        assert size < 1024 * 1024


async def test_unknown_overrides_of_one_source_are_warned_in_a_bounded_list(server_url, tmp_path):
    target, source_id, ids = await _saved_with_one_override(server_url, tmp_path)
    _insert_rows(target, [(f"ghost-{i}", source_id, VALID_OVERRIDE) for i in range(25)])
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        warnings = opened.result["warnings"]
        named = [warning for warning in warnings if warning.startswith("a context override of object '")]
        assert len(named) == 20 and len(warnings) == 21
        assert warnings[-1].startswith("and 5 more context overrides are dropped: names no object of '")


@pytest.mark.parametrize("damaged", ["id", "parent", "data"])
async def test_a_row_that_is_not_valid_text_costs_one_warning_and_the_open_goes_on(
    server_url, tmp_path, damaged
):
    target, source_id, ids = await _saved_with_one_override(server_url, tmp_path)
    bad = b"\xff\xfe"
    row_id = bad if damaged == "id" else b"crafted-row"
    parent = bad if damaged == "parent" else source_id.encode()
    data = b'{"hidden": ' + bad + b"}" if damaged == "data" else VALID_OVERRIDE.encode()
    _insert_rows(target, [(row_id, parent, data)])
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        warnings = opened.result["warnings"]
        assert len(warnings) == 1, warnings
        assert "is dropped: the row is not valid text" in warnings[0]
        assert set(await _overrides(ws)) == {ids[0]}
        assert set(await _tile_polygon_ids(ws)) == set(ids[1:])


@pytest.mark.parametrize("note", ["a\u202eb", "first\nsecond"])
async def test_a_note_holding_a_refused_character_costs_its_row_and_one_warning(server_url, tmp_path, note):
    target, source_id, ids = await _saved_with_one_override(server_url, tmp_path)
    row = json.dumps({"hidden": False, "height_m": None, "note": note})
    _insert_rows(target, [("crafted-note", source_id, row)])
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        warnings = opened.result["warnings"]
        assert len(warnings) == 1, warnings
        assert "a context override of object 'crafted-note' is dropped" in warnings[0]
        assert "holds a control, line or bidirectional control character" in warnings[0]
        assert set(await _overrides(ws)) == {ids[0]}


async def test_an_override_row_that_sets_every_field_to_its_default_is_skipped_silently(server_url, tmp_path):
    target, source_id, ids = await _saved_with_one_override(server_url, tmp_path)
    row = json.dumps({"hidden": False, "height_m": None, "note": ""})
    _insert_rows(target, [("crafted-default", source_id, row)])
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert opened.result["warnings"] == []
        assert set(await _overrides(ws)) == {ids[0]}


async def test_a_crafted_row_naming_a_terrain_source_is_dropped_with_its_reason(server_url, tmp_path):
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        terrain = await _import(ws, "t", "terrain", _ground(tmp_path / "ground.las", E0, N0, 200))
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    _insert_rows(target, [("crafted-terrain", terrain["source_id"], VALID_OVERRIDE)])
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        dropped = [warning for warning in opened.result["warnings"] if "'crafted-terrain'" in warning]
        assert len(dropped) == 1
        assert "is dropped: its source is not a context source" in dropped[0]


# --- the writer's cap (F3) and the checks of a new override (B9b, D6, D7, D8, F13) --------------------------


async def test_the_writer_refuses_a_new_override_past_the_reader_cap_and_keeps_the_others(
    server_url, tmp_path, monkeypatch
):
    monkeypatch.setattr(coypub, "MAX_OVERRIDE_ROWS", 2)
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        first, _ = await _set_override(ws, ids[0], hidden=True)
        second, _ = await _set_override(ws, ids[1], hidden=True)
        assert first.type == second.type == "res", (first.error, second.error)
        third, _ = await _set_override(ws, ids[2], hidden=True)
        assert (third.type, third.error.code) == ("err", "E_BAD_PARAMS")
        assert "2 context overrides" in third.error.message
        changed, _ = await _set_override(ws, ids[1], height_m=15.0)
        assert changed.type == "res", changed.error
        cleared, _ = await _set_override(ws, ids[0])
        assert cleared.type == "res", cleared.error
        accepted, _ = await _set_override(ws, ids[2], hidden=True)
        assert accepted.type == "res", accepted.error
        assert set(await _overrides(ws)) == {ids[1], ids[2]}


async def test_an_override_height_outside_the_building_range_is_refused(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        for height in (1.0, 401.0):
            reply, _ = await _set_override(ws, ids[0], height_m=height)
            assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS"), height
        assert await _overrides(ws) == {}


async def test_an_override_height_beyond_a_float_is_refused_with_bad_params(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        huge = "1" + "0" * 400
        header = (
            f'{{"v": {PROTOCOL_VERSION}, "id": "huge", "type": "req", "method": "context.override", '
            f'"params": {{"object_id": "{ids[0]}", "height_m": {huge}}}}}'
        )
        raw = header.encode()
        await ws.send(struct.pack("<I", len(raw)) + raw)
        reply, _ = await _reply_to(ws, "huge")
        assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS")
        assert await _overrides(ws) == {}


async def test_an_override_note_is_stripped_and_a_control_line_or_bidi_character_is_refused(
    server_url, tmp_path
):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        stored, _ = await _set_override(ws, ids[0], note="  a shed\t")
        assert stored.type == "res", stored.error
        assert stored.result["override"]["note"] == "a shed"
        for note in ("a\nb", "a\u202eb", "a\u2028b"):
            refused, _ = await _set_override(ws, ids[1], note=note)
            assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS"), repr(note)
        assert set(await _overrides(ws)) == {ids[0]}


async def test_an_override_at_its_defaults_clears_the_object_and_says_so(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        await _set_override(ws, ids[0], hidden=True)
        cleared, _ = await _set_override(ws, ids[0])
        assert cleared.type == "res", cleared.error
        assert cleared.result["override"] is None
        assert await _overrides(ws) == {}


async def test_an_override_marks_the_project_changed(server_url, tmp_path):
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        clean, _ = await _call(ws, "g", "project.get")
        assert clean.result["dirty"] is False
        await _set_override(ws, ids[0], hidden=True)
        dirty, _ = await _call(ws, "g2", "project.get")
        assert dirty.result["dirty"] is True


async def test_the_overrides_of_one_source_are_listed_alone(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i1", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        second = await _import(ws, "i2", "buildings", _houses(tmp_path, "b.geojson", [_house("x", 3, 9.0)]))
        owner = {feature["source_id"]: feature["id"] for feature in await _tile_polygons(ws)}
        await _set_override(ws, owner[first["source_id"]], hidden=True)
        await _set_override(ws, owner[second["source_id"]], hidden=True)
        assert set(await _overrides(ws, first["source_id"])) == {owner[first["source_id"]]}
        assert set(await _overrides(ws, second["source_id"])) == {owner[second["source_id"]]}
        assert set(await _overrides(ws)) == set(owner.values())


def test_the_test_only_helpers_are_not_in_production():
    assert not hasattr(context_module, "items_of")
    assert not hasattr(context_module, "context_items")


# --- the open-time reconcile of a context file: its warnings and its anchors (C4, C5, C6, F4, F8, A6) -----


def test_a_context_file_read_differently_is_a_reread_for_the_open_only_when_it_has_changes():
    context = SimpleNamespace(dataset=SimpleNamespace(kind=SourceKind.BUILDINGS, origin=FileOrigin((), ())))
    added = _outcome(added=("k",))
    assert _reads_differently(context, added) is True
    assert _reads_differently(context, _outcome()) is False


def test_a_terrain_file_keeps_the_open_behaviour_it_had_before_t156():
    terrain = SimpleNamespace(dataset=SimpleNamespace(kind=SourceKind.TERRAIN, origin=FileOrigin((), ())))
    assert _reads_differently(terrain, _outcome(added=("k",))) is False


def test_a_provider_source_keeps_the_open_behaviour_it_had_before_t156():
    provider = SimpleNamespace(
        dataset=SimpleNamespace(kind=SourceKind.BUILDINGS, origin=ProviderOrigin("cuzk", "{}", ()))
    )
    assert _reads_differently(provider, _outcome(added=("k",))) is False


def _outcome(added=()):
    return SimpleNamespace(reconciliation=_reconciled(added=added))


async def test_an_open_that_reads_a_context_file_differently_raises_no_reread_warning(
    server_url, tmp_path, monkeypatch
):
    monkeypatch.setattr(handlers, "stored_payloads", lambda *args, **kwargs: (None, None))  # T-181: re-read
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "houses.geojson", (9.0, 9.0, 9.0)))
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    _reclassified(monkeypatch)
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert any("was read differently by this version" in text for text in opened.result["warnings"])
        assert not any("this version of the program reads" in text for text in opened.result["warnings"])


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        (lambda c: c["changed"][0].__setitem__("anchor", [math.inf, 0.0, 0.0]), "three finite numbers"),
        (lambda c: c["changed"][0].__setitem__("anchor", [1e300, 0.0, 0.0]), "three finite numbers"),
        (lambda c: c["changed"][0].__setitem__("anchor", [-1e300, 0.0, 0.0]), "three finite numbers"),
        (
            lambda c: c["changed"][0].__setitem__("anchor", [math.nextafter(1e8, math.inf), 0.0, 0.0]),
            "three finite numbers",
        ),
        (lambda c: c.__setitem__("orphaned_overrides", ["x"] * 2001), "a list is longer than the limit"),
        (lambda c: c.__setitem__("changed", "nonsense"), "it does not read as a change report"),
        (lambda c: c.__setitem__("added_count", -1), "a count is not a whole number"),
        (lambda c: c.__setitem__("removed_count", 10**30), "a count is not a whole number"),
        (lambda c: c.__setitem__("changed", c["changed"] * 700), "a list is longer than the limit"),
    ],
)
async def test_a_stored_change_report_that_fails_its_checks_is_dropped_with_one_warning(
    server_url, tmp_path, edit, reason
):
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        await _import(
            ws, "r", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), first["source_id"]
        )
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    _edit_stored_report(target, edit)
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        dropped = [text for text in opened.result["warnings"] if text.startswith("the change report of")]
        assert len(dropped) == 1 and reason in dropped[0], dropped
        stored, _ = await _call(ws, "c", "source.changes", {"source_id": first["source_id"]})
        assert stored.type == "res", stored.error
        assert stored.result["changes"] is None


def _edit_stored_report(target: Path, edit) -> None:
    conn = sqlite3.connect(target)
    try:
        with conn:
            for source_id, text in conn.execute("SELECT id, data FROM source_dataset").fetchall():
                data = json.loads(text)
                edit(data["changes"])
                conn.execute("UPDATE source_dataset SET data = ? WHERE id = ?", (json.dumps(data), source_id))
    finally:
        conn.close()


# --- the anchors of a terrain re-import: the z sign, the height under the object, the centre (A4-A7) -------


BASE_HEIGHT = 100.0


def _plane(east, north):
    return 200.0 + 0.05 * (east - E0) + 0.02 * (north - N0)


def _ground(path: Path, east0: float, north0: float, size: float) -> Path:
    grid = np.arange(0.0, size + 1, 4.0)
    es, ns = np.meshgrid(east0 + grid, north0 + grid)
    east, north = es.ravel(), ns.ravel()
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-6] * 3
    header.offsets = [float(np.round(east.mean())), float(np.round(north.mean())), 150.0]
    data = laspy.LasData(header)
    data.x, data.y, data.z = east, north, _plane(east, north)
    data.write(path)
    return path


def _scattered(path: Path, east0: float, north0: float, size: float, seed: int) -> tuple[Path, np.ndarray]:
    """The sheet of `_ground` with its interior points moved by up to a metre, so that no two points are
    equidistant from the centre of the sheet and the median of its sixteen nearest points is one number.
    The boundary stays where it was, so the sheet's centre stays where it was."""
    grid = np.arange(0.0, size + 1, 4.0)
    es, ns = np.meshgrid(east0 + grid, north0 + grid)
    east, north = es.ravel().copy(), ns.ravel().copy()
    inside = (east > east0) & (east < east0 + size) & (north > north0) & (north < north0 + size)
    rng = np.random.default_rng(seed)
    east[inside] += rng.uniform(-1.0, 1.0, int(inside.sum()))
    north[inside] += rng.uniform(-1.0, 1.0, int(inside.sum()))
    header = laspy.LasHeader(point_format=6, version="1.4")
    header.scales = [1e-6] * 3
    header.offsets = [float(np.round(east.mean())), float(np.round(north.mean())), 150.0]
    data = laspy.LasData(header)
    data.x, data.y, data.z = east, north, _plane(east, north)
    data.write(path)
    return path, np.column_stack([east, north])


def _sixteen_nearest_median(points: np.ndarray, centre_e: float, centre_n: float) -> float:
    nearest = np.argsort((points[:, 0] - centre_e) ** 2 + (points[:, 1] - centre_n) ** 2)[:16]
    return float(np.median(_plane(points[nearest, 0], points[nearest, 1])))


async def test_a_re_import_of_terrain_anchors_the_removed_and_added_sheets_at_their_own_heights(
    server_url, tmp_path
):
    async with connect(server_url) as ws:
        await _open(ws)
        await _call(
            ws,
            "b",
            "project.new",
            {
                "crs": "EPSG:5514",
                "base_point": {"easting": E0, "northing": N0, "height": BASE_HEIGHT},
            },
        )
        sheet_a, points_a = _scattered(tmp_path / "sheet_a.las", E0, N0, 200, seed=5)
        first = await _import(ws, "t0", "terrain", sheet_a)
        result = await _import(
            ws,
            "t1",
            "terrain",
            _ground(tmp_path / "sheet_b.las", E0 + 300, N0 + 100, 100),
            first["source_id"],
        )
        report = result["changes"]
        assert (report["added_count"], report["removed_count"]) == (1, 1)
        removed, added = report["removed"][0], report["added"][0]
        assert removed["key"] == "sheet_a" and added["key"] == "sheet_b"
        assert removed["anchor"][0] == pytest.approx(100.0, abs=1e-3)
        # the median of the 16 nearest points of the sheet, not the plane at its centre
        expected = _sixteen_nearest_median(points_a, E0 + 100.0, N0 + 100.0) - BASE_HEIGHT
        assert removed["anchor"][1] == pytest.approx(expected, abs=1e-3)
        assert removed["anchor"][2] == pytest.approx(-100.0, abs=1e-3)
        assert added["anchor"] == pytest.approx([350.0, 120.5, -150.0], abs=1e-3)


async def test_a_changed_building_is_anchored_at_the_terrain_height_under_it(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        await _call(
            ws,
            "b",
            "project.new",
            {
                "crs": "EPSG:5514",
                "base_point": {"easting": E0, "northing": N0, "height": BASE_HEIGHT},
            },
        )
        await _import(ws, "t", "terrain", _ground(tmp_path / "ground.las", E0, N0, 200))
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        result = await _import(
            ws, "r", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), first["source_id"]
        )
        changed = result["changes"]["changed"]
        assert len(changed) == 3
        for item in changed:
            east, height, north_negative = item["anchor"]
            expected = _plane(E0 + east, N0 - north_negative) - BASE_HEIGHT
            assert height == pytest.approx(expected, abs=1e-3)


async def test_an_object_of_a_terrain_source_takes_no_override(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "t0", "terrain", _ground(tmp_path / "sheet_a.las", E0, N0, 200))
        result = await _import(
            ws,
            "t1",
            "terrain",
            _ground(tmp_path / "sheet_b.las", E0 + 300, N0 + 100, 100),
            first["source_id"],
        )
        object_id = result["changes"]["added"][0]["id"]
        refused, _ = await _set_override(ws, object_id, hidden=True)
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        assert "takes no override" in refused.error.message


# --- the roof of an overridden building in the mesh (E1) ---------------------------------------------------


async def _mesh_reply(ws, request_id: str):
    reply, tail = await _call(ws, request_id, "context.mesh", {"kind": "buildings", "tx": TX, "ty": TY})
    assert reply.type == "res", reply.error
    return reply, tail


def _roof_heights(reply, tail) -> dict[str, float]:
    blobs = {blob.name: unpack_blob(tail, blob).tobytes() for blob in reply.blobs}
    positions = np.frombuffer(blobs["roofs.positions"], dtype="<f4").reshape(-1, 3)
    indices = np.frombuffer(blobs["roofs.indices"], dtype="<u4")
    ranges = np.frombuffer(blobs["roofs.object_ranges"], dtype="<i4")
    heights: dict[str, float] = {}
    for index, summary in enumerate(reply.result["objects"]):
        corners = indices[ranges[index] : ranges[index + 1]]
        heights[summary["id"]] = float(positions[corners, 1].max()) - summary["foot_y"]
    return heights


async def test_a_height_override_raises_the_roof_the_mesh_draws(server_url, tmp_path):
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        before, before_tail = await _mesh_reply(ws, "a")
        assert _roof_heights(before, before_tail)[ids[0]] == pytest.approx(9.0, abs=1e-3)
        set_height, _ = await _set_override(ws, ids[0], height_m=20.0)
        assert set_height.type == "res", set_height.error
        after, after_tail = await _mesh_reply(ws, "b")
        heights = _roof_heights(after, after_tail)
        assert heights[ids[0]] == pytest.approx(20.0, abs=1e-3)
        assert heights[ids[1]] == pytest.approx(9.0, abs=1e-3)


# --- the ids a warning echoes (B14, B14b) ------------------------------------------------------------------


def test_a_warning_names_at_most_eighty_characters_of_an_object_id():
    assert coypub.shown_id("a" * 100) == "a" * 80


def test_an_object_id_holding_a_non_printable_character_is_not_echoed():
    assert coypub.shown_id("ab\x07c") == "(not printable)"
    assert coypub.shown_id("ab\nc") == "(not printable)"


# --- a removed terrain object's height: the median of its own nearest samples (round 2, finding 1) ----------


def _no_height(east, north):
    return np.full(len(east), np.nan)


def _removed_anchor(payload, height_at, key: str = "gone"):
    record = ObjectRecord(key, f"id-{key}", "hash")
    outcome = runner.ImportOutcome(
        dataset=SimpleNamespace(objects=()),
        payloads={},
        reconciliation=_reconciled(removed=(key,)),
        warnings=(),
    )
    report = runner.changes_of(
        outcome, SimpleNamespace(objects=(record,)), {record.id: payload}, (), height_at
    )
    return report.removed[0].anchor


def test_a_removed_terrain_object_builds_no_triangulation(monkeypatch):
    from scipy import spatial  # tin_from_points imports Delaunay from here at call time (T-201)

    rng = np.random.default_rng(7)
    points = np.column_stack([rng.uniform(0, 100, 5000), rng.uniform(0, 100, 5000), rng.uniform(0, 10, 5000)])
    built: list[int] = []
    original = spatial.Delaunay

    def counting(*args, **kwargs):
        built.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(spatial, "Delaunay", counting)
    anchor = _removed_anchor(TerrainPoints(points, None), lambda e, n: np.full(len(e), 0.0))
    assert anchor is not None
    assert built == []


def test_a_removed_point_sheet_takes_the_median_of_its_sixteen_nearest_points_in_plan():
    rng = np.random.default_rng(11)
    points = np.column_stack([rng.uniform(0, 100, 300), rng.uniform(0, 100, 300), rng.uniform(0, 10, 300)])
    centre = (points[:, :2].min(axis=0) + points[:, :2].max(axis=0)) / 2.0
    planar = np.hypot(points[:, 0] - centre[0], points[:, 1] - centre[1])
    expected = float(np.median(points[np.argsort(planar)[:16], 2]))
    anchor = _removed_anchor(TerrainPoints(points, None), _no_height)
    assert anchor == pytest.approx((float(centre[0]), float(centre[1]), expected), abs=1e-9)


def test_a_removed_grid_takes_the_median_of_its_nearest_finite_cells():
    heights = np.arange(100, dtype=np.float64).reshape(10, 10)
    heights[0, 0] = np.nan  # nodata is left out of the samples
    grid = TerrainGrid(origin_e=0.0, origin_n=100.0, cell_e=1.0, cell_n=1.0, heights=heights)
    rows, cols = np.nonzero(np.isfinite(heights))
    east, north = cols + 0.5, 100.0 - (rows + 0.5)
    planar = np.hypot(east - 5.0, north - 95.0)
    expected = float(np.median(heights[rows, cols][np.argsort(planar)[:16]]))
    anchor = _removed_anchor(grid, _no_height)
    assert anchor == pytest.approx((5.0, 95.0, expected), abs=1e-9)


def test_a_removed_grid_with_no_finite_cell_takes_the_height_of_the_stack():
    grid = TerrainGrid(origin_e=0.0, origin_n=100.0, cell_e=1.0, cell_n=1.0, heights=np.full((4, 4), np.nan))
    anchor = _removed_anchor(grid, lambda e, n: np.full(len(e), 42.0))
    assert anchor is not None and anchor[2] == pytest.approx(42.0)


def test_a_removed_object_with_no_height_from_either_source_has_no_anchor():
    grid = TerrainGrid(origin_e=0.0, origin_n=100.0, cell_e=1.0, cell_n=1.0, heights=np.full((4, 4), np.nan))
    assert _removed_anchor(grid, _no_height) is None
    assert _removed_anchor(grid, None) is None


def _nearest_median(points: np.ndarray, centre: tuple[float, float]) -> float:
    planar = np.hypot(points[:, 0] - centre[0], points[:, 1] - centre[1])
    return float(np.median(points[np.argsort(planar)[:16], 2]))


def _scattered_grid(seed: int, nodata_share: float) -> TerrainGrid:
    """A 60 x 50 grid with `nodata_share` of its cells nodata, a block of nodata in the north-west corner and
    one in the middle, so that a window near them has to grow before it holds sixteen finite cells."""
    rng = np.random.default_rng(seed)
    heights = rng.uniform(0.0, 100.0, (60, 50))
    heights[rng.uniform(size=heights.shape) < nodata_share] = np.nan
    heights[:8, :8] = np.nan
    heights[40:52, 30:45] = np.nan
    return TerrainGrid(origin_e=1000.0, origin_n=2000.0, cell_e=2.0, cell_n=1.5, heights=heights)


def _brute_grid_median(grid: TerrainGrid, east: float, north: float) -> float:
    rows, cols = np.nonzero(np.isfinite(grid.heights))
    cell_east = grid.origin_e + (cols + 0.5) * grid.cell_e
    cell_north = grid.origin_n - (rows + 0.5) * grid.cell_n
    nearest = np.argsort((cell_east - east) ** 2 + (cell_north - north) ** 2)[:16]
    return float(np.median(grid.heights[rows[nearest], cols[nearest]]))


@pytest.mark.parametrize(("seed", "nodata_share"), [(3, 0.3), (7, 0.6)])
def test_the_window_of_a_grid_gives_the_brute_force_sixteen_nearest_cells(seed, nodata_share):
    grid = _scattered_grid(seed, nodata_share)
    rows, cols = grid.heights.shape
    # generic offsets inside cells: no two cells are equidistant from a query, so the answer is one number
    edges = [(0.0137, 25.5271), (59.9137, 49.9271), (0.0371, 0.0219), (30.2137, 0.0219), (0.4137, 0.6271)]
    rng = np.random.default_rng(4)
    queries = edges + [(rng.uniform(0, rows), rng.uniform(0, cols)) for _ in range(400)]
    for row, col in queries:
        east = grid.origin_e + col * grid.cell_e
        north = grid.origin_n - row * grid.cell_n
        assert runner._grid_median(grid, east, north) == pytest.approx(
            _brute_grid_median(grid, east, north), abs=1e-9
        ), (row, col)


def test_a_window_is_grown_when_its_sixteenth_cell_lies_beyond_its_nearest_edge():
    """Only the sixteen nearest cells of a 5 x 5 window are finite, and every cell outside the window is. The
    sixteenth cell lies beyond the window's west edge, so the window must grow: a window that stopped at its
    edge distance would miss the outside cell that is nearer (round 3)."""
    rng = np.random.default_rng(9)
    heights = rng.uniform(0.0, 100.0, (20, 20))
    x, y = 9.02, -1.1
    window = [(r, c) for r in range(0, 4) for c in range(7, 12)]
    nearest = sorted(window, key=lambda rc: math.hypot(rc[1] + 0.5 - x, -(rc[0] + 0.5) - y))[:16]
    for rc in window:
        if rc not in nearest:
            heights[rc] = np.nan
    grid = TerrainGrid(origin_e=0.0, origin_n=0.0, cell_e=1.0, cell_n=1.0, heights=heights)
    assert runner._grid_median(grid, x, y) == pytest.approx(_brute_grid_median(grid, x, y), abs=1e-9)


def test_a_removed_point_sheet_skips_a_point_with_no_height_and_takes_the_nearest_finite_ones():
    rng = np.random.default_rng(13)
    points = np.column_stack([rng.uniform(0, 100, 200), rng.uniform(0, 100, 200), rng.uniform(0, 10, 200)])
    centre = (points[:, :2].min(axis=0) + points[:, :2].max(axis=0)) / 2.0
    planar = np.hypot(points[:, 0] - centre[0], points[:, 1] - centre[1])
    points[np.argsort(planar)[:5], 2] = np.nan  # the five nearest points have no height
    finite = points[np.isfinite(points[:, 2])]
    expected = _nearest_median(finite, (float(centre[0]), float(centre[1])))
    anchor = _removed_anchor(TerrainPoints(points, None), _no_height)
    assert anchor == pytest.approx((float(centre[0]), float(centre[1]), expected), abs=1e-9)


def test_a_removed_point_sheet_with_no_finite_height_takes_the_height_of_the_stack():
    points = np.column_stack([np.linspace(0, 10, 20), np.linspace(0, 10, 20), np.full(20, np.nan)])
    anchor = _removed_anchor(TerrainPoints(points, None), lambda e, n: np.full(len(e), 42.0))
    assert anchor is not None and anchor[2] == pytest.approx(42.0)


def test_a_removed_point_sheet_of_fewer_than_sixteen_points_takes_the_median_of_all_of_them():
    points = np.array([[0.0, 0.0, 3.0], [10.0, 0.0, 9.0], [0.0, 10.0, 4.0]])
    anchor = _removed_anchor(TerrainPoints(points, None), _no_height)
    assert anchor == pytest.approx((5.0, 5.0, 4.0), abs=1e-9)


def test_a_removed_tin_takes_the_median_of_its_sixteen_nearest_vertices():
    rng = np.random.default_rng(17)
    points = np.column_stack([rng.uniform(0, 100, 40), rng.uniform(0, 100, 40), rng.uniform(0, 10, 40)])
    tin = TerrainTin(points, np.zeros((0, 3), dtype=np.int32))
    centre = (points[:, :2].min(axis=0) + points[:, :2].max(axis=0)) / 2.0
    expected = _nearest_median(points, (float(centre[0]), float(centre[1])))
    anchor = _removed_anchor(tin, _no_height)
    assert anchor == pytest.approx((float(centre[0]), float(centre[1]), expected), abs=1e-9)


# --- the describe bound covers every list (F5a, F5c) -------------------------------------------------------


@pytest.mark.parametrize("list_name", ["added", "removed"])
def test_a_re_import_describes_at_most_the_limit_of_added_and_removed_objects(monkeypatch, list_name):
    count = MAX_REPORTED_CHANGES + 500
    keys = [f"k{i}" for i in range(count)]
    records = tuple(ObjectRecord(key, f"id-{key}", "hash") for key in keys)
    if list_name == "added":
        outcome = runner.ImportOutcome(
            dataset=SimpleNamespace(objects=records),
            payloads={},
            reconciliation=_reconciled(added=keys, objects=records),
            warnings=(),
        )
        previous = SimpleNamespace(objects=())
    else:
        outcome = runner.ImportOutcome(
            dataset=SimpleNamespace(objects=()),
            payloads={},
            reconciliation=_reconciled(removed=keys),
            warnings=(),
        )
        previous = SimpleNamespace(objects=records)
    calls: list[object] = []
    original = runner._place_of

    def counting(payload):
        calls.append(payload)
        return original(payload)

    monkeypatch.setattr(runner, "_place_of", counting)
    report = runner.changes_of(outcome, previous, {}, ())
    assert len(calls) == MAX_REPORTED_CHANGES
    listed = report.added if list_name == "added" else report.removed
    counts = report.added_count if list_name == "added" else report.removed_count
    assert (counts, len(listed), report.truncated) == (count, MAX_REPORTED_CHANGES, True)


# --- the reader's checks and bounds (N2a, N2d2, N2d3, N5b, N9, N10) ----------------------------------------


def test_the_reader_reads_each_column_through_substr_with_its_bound():
    conn = _memory_entities([("row-1", "parent", VALID_OVERRIDE)])
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    try:
        coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    text = " ".join(statements)
    assert f"substr(CAST(id AS BLOB), 1, {coypub.OVERRIDE_ID_BYTES + 1})" in text
    assert f"substr(CAST(parent AS BLOB), 1, {coypub.OVERRIDE_ID_BYTES + 1})" in text
    assert f"substr(CAST(data AS BLOB), 1, {coypub.MAX_OVERRIDE_ROW_BYTES + 1})" in text


def test_a_256_byte_id_is_read_and_257_bytes_is_too_large():
    fits, too_long = "x" * 256, "x" * 257
    conn = _memory_entities(
        [(fits, "no-such-source", VALID_OVERRIDE), (too_long, "no-such-source", VALID_OVERRIDE)]
    )
    try:
        _overrides, warnings = coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    assert sum("its object id is too large" in warning for warning in warnings) == 1
    assert sum("its source is not in the project" in warning for warning in warnings) == 1


def test_a_2048_byte_data_is_read_and_2049_bytes_is_too_large():
    padded = VALID_OVERRIDE + " " * (
        coypub.MAX_OVERRIDE_ROW_BYTES - len(VALID_OVERRIDE)
    )  # JSON allows spaces
    conn = _memory_entities([("fits", "no-such-source", padded), ("too-big", "no-such-source", padded + " ")])
    try:
        _overrides, warnings = coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    assert sum("its data is too large" in warning for warning in warnings) == 1
    assert sum("its source is not in the project" in warning for warning in warnings) == 1
    assert any("'fits'" in warning and "its source is not in the project" in warning for warning in warnings)


@pytest.mark.parametrize("character", ["\u2066", "\u2067", "\u2068", "\u2069"])
def test_an_isolate_control_is_a_refused_character_in_a_note(character):
    assert refused_character(character)
    with pytest.raises(ValueError, match="bidirectional control character"):
        ObjectOverride("object", "source", note=f"a{character}b")


def test_a_row_whose_check_raises_an_unexpected_error_is_dropped_as_not_valid(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(coypub, "_override_row", broken)
    conn = _memory_entities([("row-1", "parent", VALID_OVERRIDE)])
    try:
        overrides, warnings = coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    assert overrides == {}
    assert warnings == ("a context override of object 'row-1' is dropped: not valid",)


async def _accepted_report_case(server_url, tmp_path, edit):
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        await _import(
            ws, "r", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), first["source_id"]
        )
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    _edit_stored_report(target, edit)
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert not any(text.startswith("the change report of") for text in opened.result["warnings"])
        stored, _ = await _call(ws, "c", "source.changes", {"source_id": first["source_id"]})
        return stored.result["changes"]


async def test_a_stored_count_of_exactly_the_limit_is_kept(server_url, tmp_path):
    changes = await _accepted_report_case(server_url, tmp_path, lambda c: c.__setitem__("added_count", 10**9))
    assert changes is not None and changes["added_count"] == 10**9


@pytest.mark.parametrize("east", [1e8, -1e8])
async def test_an_anchor_of_exactly_the_magnitude_limit_is_kept(server_url, tmp_path, east):
    changes = await _accepted_report_case(
        server_url, tmp_path, lambda c: c["changed"][0].__setitem__("anchor", [east, 0.0, 0.0])
    )
    assert changes is not None and changes["changed"][0]["anchor"] == [east, 0.0, 0.0]


async def test_a_stored_report_refused_by_the_codec_gives_one_warning(server_url, tmp_path):
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        await _import(
            ws, "r", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), first["source_id"]
        )
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    _edit_stored_report(target, lambda c: c.__setitem__("changed", {"not": "a list"}))
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        dropped = [text for text in opened.result["warnings"] if text.startswith("the change report of")]
        assert len(dropped) == 1, dropped


async def test_a_stored_nan_anchor_refuses_the_whole_file(server_url, tmp_path):
    target = tmp_path / "project.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        await _import(
            ws, "r", "buildings", _three_houses(tmp_path, "b.geojson", (10.0, 10.0, 10.0)), first["source_id"]
        )
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
    _edit_stored_report(target, lambda c: c["changed"][0].__setitem__("anchor", [math.nan, 0.0, 0.0]))
    async with connect(server_url) as ws:
        await _open(ws)
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "err", "a NaN token refuses the whole file, as the reader does for every row"


async def test_the_writer_cap_counts_the_overrides_of_every_source(server_url, tmp_path, monkeypatch):
    monkeypatch.setattr(coypub, "MAX_OVERRIDE_ROWS", 2)
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i1", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        second = await _import(
            ws, "i2", "buildings", _houses(tmp_path, "b.geojson", [_house("x", 3, 9.0), _house("y", 4, 9.0)])
        )
        features = await _tile_polygons(ws)
        in_first = [f["id"] for f in features if f["source_id"] == first["source_id"]]
        in_second = [f["id"] for f in features if f["source_id"] == second["source_id"]]
        assert len(in_first) == 3 and len(in_second) == 2
        assert (await _set_override(ws, in_first[0], hidden=True))[0].type == "res"
        assert (await _set_override(ws, in_second[0], hidden=True))[0].type == "res"
        third, _ = await _set_override(ws, in_first[1], hidden=True)
        assert (third.type, third.error.code) == ("err", "E_BAD_PARAMS")
        assert "2 context overrides" in third.error.message


async def test_an_all_defaults_call_at_the_cap_is_accepted_and_creates_nothing(
    server_url, tmp_path, monkeypatch
):
    monkeypatch.setattr(coypub, "MAX_OVERRIDE_ROWS", 2)
    async with connect(server_url) as ws:
        await _open(ws)
        await _import(ws, "i", "buildings", _three_houses(tmp_path, "h.geojson", (9.0, 9.0, 9.0)))
        ids = await _tile_polygon_ids(ws)
        await _set_override(ws, ids[0], hidden=True)
        await _set_override(ws, ids[1], hidden=True)
        cleared, _ = await _set_override(ws, ids[2])
        assert cleared.type == "res", cleared.error
        assert cleared.result["override"] is None
        assert set(await _overrides(ws)) == {ids[0], ids[1]}


def test_the_label_of_an_id_that_is_not_valid_text_shows_the_replaced_text():
    assert coypub._shown_raw_id(b"ab\xff") == "ab�"
    conn = _memory_entities([(b"ab\xff", "parent", VALID_OVERRIDE)])
    try:
        _overrides, warnings = coypub._decode_overrides(conn, {})
    finally:
        conn.close()
    assert warnings == ("a context override of object 'ab�' is dropped: the row is not valid text",)
