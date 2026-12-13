"""T-192, criteria 4 to 7 over the server: `model.import` in the killable worker, `model.make_item`, and the
blobs `object.mesh` serves.

The licence is required and checked before any work; a refused model stores nothing; the same model imported
twice stores nothing new; the job reports `reading` then `storing`, is cancelled within 0.5 s, and a worker
that dies leaves the project as it was. End to end, a model is imported, made an item and placed, and
`object.mesh` serves its blob unchanged through a save and a reopen.
"""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
import struct
import time
from pathlib import Path

import numpy as np
import pytest
from websockets.asyncio.client import connect

from coypu_io_gis import jobs
from coypu_io_model import errors, mesh_blob
from coypu_io_model.job import read_model
from coypu_protocol.codec import decode_frame
from coypu_protocol.messages import JOB_METHODS, ErrorCode
from coypu_server import model_import
from coypu_server.session import Session
from fixtures.synthetic.placement import call, dump, ok, refused, saved
from test_job_cancel import (  # noqa: F401
    HELLO,
    _child_pid,
    _gone_within,
    _ok,
    _reply,
    _send,
    parse_in_a_sleeping_child,  # noqa: F401
    server_url,
)

MODELS = Path(__file__).parent / "fixtures" / "models"
LICENCE = "CC0-1.0"
ATTRIBUTION = "COYPU Builder test fixture"
CANCEL_WITHIN_S = 0.5
CRASH = "coypu_io_gis.job_probes:exit_without_result"


def body(name: str, **extra) -> dict:
    return {"path": str(MODELS / name), "licence": LICENCE, "attribution": ATTRIBUTION, **extra}


def item_body(sha256: str, name: str = "tower", **extra) -> dict:
    return {
        "model": sha256,
        "name": name,
        "kind": "structure_part",
        "anchoring": "world",
        "height_ref": "ground",
        "licence": LICENCE,
        "attribution": ATTRIBUTION,
        **extra,
    }


async def project(tmp_path: Path) -> tuple[Session, Path]:
    session = Session(session_id="models", expected_token=None, hello_received=True)
    await ok(session, "project.new", {"crs": "EPSG:5514"})
    path = tmp_path / "models.coypub"
    await ok(session, "project.save", {"path": str(path)})
    return session, path


def blob_rows(session: Session) -> list[tuple[str, str]]:
    conn = sqlite3.connect(session.project.working.path)
    try:
        return sorted(conn.execute("SELECT id, dtype FROM blob WHERE id LIKE 'model:%'"))
    finally:
        conn.close()


def model_rows(session: Session) -> list:
    return [record for record in session.project.definitions.values() if record.kind == "model"]


async def unchanged(session: Session, path: Path, attempt) -> object:
    """Runs `attempt`, which must be refused, and checks that the project, its file and its working copy's
    model blobs are as they were."""
    before, revision = await saved(session, path), session.project.revision
    error = await attempt()
    assert session.project.revision == revision
    assert blob_rows(session) == [] and model_rows(session) == []
    assert await saved(session, path) == before
    return error


# --- criterion 4 (contract 4): the licence and the refusals store nothing -----------------------------------


@pytest.mark.parametrize(
    ("credit", "key"),
    [
        ({"licence": ""}, errors.LICENCE_REQUIRED),
        ({"licence": "   "}, errors.LICENCE_REQUIRED),
        ({"attribution": ""}, errors.ATTRIBUTION_REQUIRED),
        ({"licence": "x" * 81}, errors.CREDIT_TOO_LONG),
    ],
)
async def test_an_import_without_its_licence_or_attribution_is_refused_and_stores_nothing(
    tmp_path, monkeypatch, credit, key
):
    """The licence check comes before the worker: no child is started for a model without its credit."""
    session, path = await project(tmp_path)

    def no_worker(*_args, **_kwargs):
        raise AssertionError("the worker ran for a model without its credit")

    monkeypatch.setattr(jobs, "run_job", no_worker)
    error = await unchanged(
        session, path, lambda: refused(session, "model.import", body("box.gltf", **credit))
    )
    assert (error.code, error.key) == (ErrorCode.BAD_PARAMS, key)


async def test_an_import_with_no_licence_field_is_refused_with_its_key(tmp_path):
    session, path = await project(tmp_path)
    params = {"path": str(MODELS / "box.gltf"), "attribution": ATTRIBUTION}
    error = await unchanged(session, path, lambda: refused(session, "model.import", params))
    assert error.key == errors.LICENCE_REQUIRED


def _hostile(folder: Path, case: str) -> Path:
    if case == "truncated":
        target = folder / "cut.glb"
        target.write_bytes((MODELS / "box.glb").read_bytes()[:100])
        return target
    triangle = json.loads((MODELS / "strip.gltf").read_bytes())
    if case == "outside":
        (folder.parent / "outside.bin").write_bytes(bytes(256))
        triangle["buffers"][0]["uri"] = "../outside.bin"
    else:  # indices 0, 1 and 9 of the strip's five vertices, in a buffer of their own
        indices = struct.pack("<3I", 0, 1, 9)
        triangle["buffers"].append(
            {
                "byteLength": 12,
                "uri": "data:application/octet-stream;base64," + base64.b64encode(indices).decode(),
            }
        )
        triangle["bufferViews"].append({"buffer": len(triangle["buffers"]) - 1, "byteLength": 12})
        triangle["accessors"].append(
            {
                "bufferView": len(triangle["bufferViews"]) - 1,
                "componentType": 5125,
                "count": 3,
                "type": "SCALAR",
            }
        )
        primitive = triangle["meshes"][0]["primitives"][0]
        primitive["indices"] = len(triangle["accessors"]) - 1
        primitive["mode"] = 4
    target = folder / f"{case}.gltf"
    target.write_bytes(json.dumps(triangle).encode("utf-8"))
    return target


@pytest.mark.parametrize(
    ("case", "key"),
    [("truncated", errors.TRUNCATED), ("outside", errors.PATH_OUTSIDE), ("index", errors.INDEX_RANGE)],
)
async def test_a_hostile_file_is_refused_by_the_worker_with_its_key_and_stores_nothing(tmp_path, case, key):
    session, path = await project(tmp_path)
    folder = tmp_path / "model"
    folder.mkdir()
    hostile = _hostile(folder, case)
    params = {"path": str(hostile), "licence": LICENCE, "attribution": ATTRIBUTION}
    error = await unchanged(session, path, lambda: refused(session, "model.import", params))
    assert (error.code, error.key) == (ErrorCode.BAD_PARAMS, key)


@pytest.mark.parametrize(
    ("params", "code", "key"),
    [
        ({"path": "box.gltf"}, ErrorCode.BAD_PARAMS, errors.NOT_FOUND),
        ({"path": str(MODELS / "absent.gltf")}, ErrorCode.NOT_FOUND, errors.NOT_FOUND),
        ({"path": str(MODELS / "quad.mtl")}, ErrorCode.BAD_PARAMS, errors.FORMAT),
        ({"path": str(MODELS / "box.gltf"), "up_axis": "x"}, ErrorCode.BAD_PARAMS, errors.UP_AXIS),
        ({"path": str(MODELS / "box.gltf"), "unit": 0.0}, ErrorCode.BAD_PARAMS, errors.UNIT),
    ],
)
async def test_a_bad_path_format_or_axis_is_refused_with_its_key(tmp_path, params, code, key):
    session, path = await project(tmp_path)
    full = {"licence": LICENCE, "attribution": ATTRIBUTION, **params}
    error = await unchanged(session, path, lambda: refused(session, "model.import", full))
    assert (error.code, error.key) == (code, key)


# --- contract 5: a blob is stored once ----------------------------------------------------------------------


async def test_the_same_model_twice_stores_nothing_new_and_the_glb_is_the_same_model(tmp_path):
    session, path = await project(tmp_path)
    first = await ok(session, "model.import", body("box.gltf"))
    assert first["stored"] and first["triangle_count"] == 12 and first["name"] == "box"
    assert first["bounds_min"] == (-0.5, -0.5, -0.5) and first["bounds_max"] == (0.5, 0.5, 0.5)
    after_first, revision = await saved(session, path), session.project.revision
    for name in ("box.gltf", "box.glb"):
        again = await ok(session, "model.import", body(name))
        assert (again["sha256"], again["stored"], again["revision"]) == (first["sha256"], False, revision)
    assert session.project.revision == revision
    assert await saved(session, path) == after_first
    assert blob_rows(session) == [(model_import.blob_id(first["sha256"]), model_import.BLOB_DTYPE)]


async def test_an_import_is_one_history_entry_that_undoes_and_redoes(tmp_path):
    session, path = await project(tmp_path)
    before = await saved(session, path)
    imported = await ok(session, "model.import", body("hierarchy.gltf"))
    after = await saved(session, path)
    await ok(session, "history.undo")
    assert model_rows(session) == []
    assert (
        await refused(session, "model.make_item", item_body(imported["sha256"]))
    ).key == errors.UNKNOWN_MODEL
    undone = await saved(session, path)
    assert {table: rows for table, rows in undone.items() if table != "blob"} == {
        table: rows for table, rows in before.items() if table != "blob"
    }
    await ok(session, "history.redo")
    assert await saved(session, path) == after
    await ok(session, "model.make_item", item_body(imported["sha256"]))
    placed = await ok(
        session, "object.place", {"ref": "tower", "placement": {"kind": "world", "e": 0, "n": 0, "h": 0}}
    )
    mesh, _blobs = await call(session, "object.mesh", {"key": placed["mesh_keys"][0]})
    assert mesh["vertex_count"] == imported["vertex_count"]


# --- model.make_item ----------------------------------------------------------------------------------------


async def test_make_item_refuses_an_unknown_model_a_bad_field_and_a_missing_licence(tmp_path):
    session, path = await project(tmp_path)
    imported = await ok(session, "model.import", body("box.gltf"))
    before = await saved(session, path)
    revision = session.project.revision
    cases = [
        (item_body("0" * 64), errors.UNKNOWN_MODEL),
        (item_body(imported["sha256"], kind="castle"), errors.ITEM_FIELD),
        (item_body(imported["sha256"], anchoring="orbit"), errors.ITEM_FIELD),
        (item_body(imported["sha256"], modes=["hovercraft"]), errors.ITEM_FIELD),
        (item_body(imported["sha256"], licence=""), errors.LICENCE_REQUIRED),
        (item_body(imported["sha256"], attribution=""), errors.ATTRIBUTION_REQUIRED),
    ]
    for params, key in cases:
        assert (await refused(session, "model.make_item", params)).key == key, params
    bad_name = await refused(session, "model.make_item", item_body(imported["sha256"], name="Tower One"))
    assert bad_name.code == ErrorCode.BAD_PARAMS
    assert session.project.revision == revision
    assert await saved(session, path) == before


async def test_the_item_carries_the_licence_and_the_model_is_not_a_catalogue_entry(tmp_path):
    session, _path = await project(tmp_path)
    listed = len((await ok(session, "catalogue.list", {}))["entries"])
    imported = await ok(session, "model.import", body("box.gltf"))
    assert len((await ok(session, "catalogue.list", {}))["entries"]) == listed
    made = await ok(session, "model.make_item", item_body(imported["sha256"], licence="CC-BY-4.0"))
    entries = (await ok(session, "catalogue.list", {}))["entries"]
    entry = next(entry for entry in entries if entry["sha256"] == made["sha256"])
    assert (entry["name"], entry["licence"], entry["attribution"]) == ("tower", "CC-BY-4.0", ATTRIBUTION)
    text = session.project.definitions[made["sha256"]].text
    assert f'sha256: "{imported["sha256"]}"' in text
    # an object made from it names the item, whose definition carries the credit into the saved file
    placed = await ok(
        session, "object.place", {"ref": "tower", "placement": {"kind": "world", "e": 1, "n": 2, "h": 3}}
    )
    (listed_object,) = (await ok(session, "object.list", {}))["objects"]
    assert (listed_object["id"], listed_object["ref"]) == (placed["object_id"], made["sha256"])


# --- criterion 6: end to end --------------------------------------------------------------------------------


def _served_equals_blob(served: dict[str, np.ndarray], blob: mesh_blob.MeshBlob) -> None:
    assert served["positions"].tobytes() == blob.positions.tobytes()
    assert served["normals"].tobytes() == blob.normals.tobytes()
    # object.mesh winds clockwise from outside, as every primitive (T-191); the blob counter-clockwise
    np.testing.assert_array_equal(np.asarray(served["indices"]).reshape(-1, 3), blob.indices[:, [0, 2, 1]])
    np.testing.assert_array_equal(np.asarray(served["material"]), blob.material_index)


async def test_import_make_item_place_and_mesh_survive_a_save_and_a_reopen_bit_identically(tmp_path):
    session, path = await project(tmp_path)
    imported = await ok(session, "model.import", body("quad.obj"))
    blob = mesh_blob.decode(mesh_blob.encode(read_model(MODELS / "quad.obj")))
    assert blob.sha256 == imported["sha256"]
    await ok(session, "model.make_item", item_body(imported["sha256"], name="quad_model"))
    placed = await ok(
        session,
        "object.place",
        {"ref": "quad_model", "placement": {"kind": "world", "e": 5.0, "n": 6.0, "h": 7.0}},
    )
    key = placed["mesh_keys"][0]
    mesh, served = await call(session, "object.mesh", {"key": key})
    assert mesh["materials"] == ("red", "blue")
    assert mesh["colors"] == {"red": (1.0, 0.0, 0.0, 1.0), "blue": (0.0, 0.0, 1.0, 0.5)}
    _served_equals_blob(served, blob)
    first = await saved(session, path)

    reopened = Session(session_id="reopen", expected_token=None, hello_received=True)
    await ok(reopened, "project.open", {"path": str(path)})
    instances = (await ok(reopened, "object.instances", {}))["groups"]
    assert [group["mesh_key"] for group in instances] == [key]
    again, served_again = await call(reopened, "object.mesh", {"key": key})
    assert again == mesh
    _served_equals_blob(served_again, blob)
    copy = tmp_path / "copy.coypub"
    await ok(reopened, "project.save", {"path": str(copy)})
    assert dump(copy) == first
    conn = sqlite3.connect(f"{copy.resolve().as_uri()}?mode=ro", uri=True)
    try:
        (data,) = conn.execute(
            "SELECT data FROM blob WHERE id = ?", (model_import.blob_id(blob.sha256),)
        ).fetchone()
    finally:
        conn.close()
    assert bytes(data) == blob.data


async def test_a_held_model_whose_blob_is_gone_is_refused_with_its_key(tmp_path):
    session, _path = await project(tmp_path)
    imported = await ok(session, "model.import", body("box.gltf"))
    await ok(session, "model.make_item", item_body(imported["sha256"]))
    placed = await ok(
        session, "object.place", {"ref": "tower", "placement": {"kind": "world", "e": 0, "n": 0, "h": 0}}
    )
    conn = sqlite3.connect(session.project.working.path)
    try:
        conn.execute("DELETE FROM blob WHERE id = ?", (model_import.blob_id(imported["sha256"]),))
        conn.commit()
    finally:
        conn.close()
    session.project.placement = type(session.project.placement)()  # a cold cache, as after a reopen
    await ok(session, "object.instances", {})
    error = await refused(session, "object.mesh", {"key": placed["mesh_keys"][0]})
    assert (error.code, error.key) == (ErrorCode.NOT_FOUND, errors.MISSING_BLOB)


# --- criterion 5: the job -----------------------------------------------------------------------------------


def test_model_import_is_a_job():
    assert "model.import" in JOB_METHODS


async def test_the_import_reports_reading_then_storing_over_the_wire(server_url):  # noqa: F811
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "m", "model.import", body("hierarchy.gltf", job_id="model-1"))
        phases: list[str] = []
        async with asyncio.timeout(60):
            while True:
                envelope, _tail = decode_frame(await ws.recv_unfiltered())
                if envelope.type == "evt" and envelope.method == "job.progress":
                    assert envelope.result["job_id"] == "model-1"
                    phases.append(envelope.result["phase"])
                elif envelope.id == "m":
                    assert envelope.type == "res", envelope.error
                    result = envelope.result
                    break
    assert phases[0] == "reading" and "storing" in phases
    assert phases == sorted(phases, key=("reading", "storing").index)
    assert result["stored"] and result["triangle_count"] == 36 and "started_revision" in result


async def test_a_cancel_ends_the_import_and_its_child_within_half_a_second(
    server_url,  # noqa: F811
    parse_in_a_sleeping_child,  # noqa: F811
):
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _send(ws, "m", "model.import", body("box.gltf", job_id="model-1"))
        pid = await _child_pid(parse_in_a_sleeping_child)
        start = time.perf_counter()
        await _send(ws, "cancel", "job.cancel", {"job_id": "model-1"})
        cancel = await _reply(ws, "cancel")
        reply = await _reply(ws, "m")
        replied_s = time.perf_counter() - start
        gone_s = await _gone_within(pid, CANCEL_WITHIN_S)
        listed = await _ok(ws, "catalogue", "catalogue.list", {})
    assert cancel.result == {"cancelled": True}
    assert (reply.type, reply.error.code) == ("err", ErrorCode.CANCELLED)
    assert replied_s < CANCEL_WITHIN_S
    assert replied_s + gone_s < CANCEL_WITHIN_S + 0.1
    assert all(entry["source"] != "project" for entry in listed["entries"])
    print(f"\nmodel cancel latency: reply {replied_s * 1000:.0f} ms, child gone {gone_s * 1000:.0f} ms later")


async def test_a_worker_that_dies_is_an_error_and_the_project_is_intact(tmp_path, monkeypatch):
    session, path = await project(tmp_path)
    kept = await ok(session, "model.import", body("box.gltf"))
    before, revision = await saved(session, path), session.project.revision
    original = jobs.run_job

    def crashing(target, args, deadline_s, label=None, token=None):
        assert target == model_import.MODEL_IMPORT_TARGET
        return original(CRASH, (), deadline_s, label, token)

    monkeypatch.setattr(jobs, "run_job", crashing)
    error = await refused(session, "model.import", body("hierarchy.gltf"))
    assert (error.code, error.key) == (ErrorCode.INTERNAL, errors.WORKER_FAILED)
    assert session.project.revision == revision
    assert await saved(session, path) == before
    assert [record.name for record in model_rows(session)] == ["box"]
    monkeypatch.setattr(jobs, "run_job", original)
    again = await ok(session, "model.import", body("hierarchy.gltf"))
    assert again["stored"] and again["sha256"] != kept["sha256"]
