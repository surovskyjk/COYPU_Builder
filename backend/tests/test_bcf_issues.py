"""T-229 B, acceptance 5 (contract B6, ADR 0028 §5, ADR 0021): check issues written as BCF topics by the
job `review.export_bcf`. On Kralupy's design with a radius issue, two exports give the same topic GUID, a
UUID v5 of the issue id; the topic's component GlobalIds are the IFC export's for the same design; its
default viewpoint looks at the issue's station range, whose midpoint is within 1° of the view axis. An
accepted issue is not open. The export follows ADR 0010's write rules, passes the schema check, and a
cancel leaves no file."""

from __future__ import annotations

import asyncio
import math
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_document import coypub
from coypu_io_bcf import check_archive, read_bcf
from coypu_io_ifc.guid import global_id
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import Envelope, ErrorCode
from coypu_server import review_bcf
from coypu_server.app import serve
from coypu_server.design_cache import evaluation_of
from coypu_server.review_bcf import ISSUE_NAMESPACE, from_file_camera
from test_checks_live import SHARP_PI, SHARP_RADIUS_M, _activate, _example_text, _kralupy, _set_radius
from test_document_edits import Wire

TIME = "2026-12-16T10:00:00"
AXIS_TOL_DEG = 1.0
HELLO = {"client": "pytest", "client_version": "0"}


async def _radius_issue(wire: Wire) -> tuple[str, dict[str, Any]]:
    """Kralupy derived, the example pack active, PI 4's radius set to 200 m, and a full check run: the design
    id and the radius issue."""
    design_id = await _kralupy(wire)
    await _activate(wire, _example_text())
    await wire.ok("design.edit", _set_radius(design_id, SHARP_PI, SHARP_RADIUS_M))
    await wire.ok("checks.run")
    issues = (await wire.ok("checks.issues", {"object": design_id}))["issues"]
    (issue,) = [item for item in issues if item["check"] == "radius.min" and item["args"]["pi"] == SHARP_PI]
    return design_id, issue


@pytest.fixture
async def radius_wire():
    wire = Wire()
    design_id, issue = await _radius_issue(wire)
    return wire, design_id, issue


async def _export(wire: Wire, path: Path, **params: Any) -> dict[str, Any]:
    return await wire.ok("review.export_bcf", {"path": str(path), **params})


def _topic(path: Path, guid: str):
    (topic,) = [item for item in read_bcf(path).topics if item.guid == guid]
    return topic


async def _error(wire: Wire, method: str, params: dict[str, Any]) -> tuple[str, str]:
    reply, _blobs, _events = await wire.call(method, params)
    assert reply.type == "err", reply
    return reply.error.code, reply.error.key


async def test_two_exports_give_the_issue_the_same_topic_guid(radius_wire, tmp_path):
    """Mutant: the topic GUID from a random UUID. It is `uuid5(ISSUE_NAMESPACE, issue id)` both times."""
    wire, _design_id, issue = radius_wire
    first, second = tmp_path / "first.bcf", tmp_path / "second.bcf"
    answer = await _export(wire, first, include_open_issues=True)
    await _export(wire, second, include_open_issues=True)
    expected = str(uuid.uuid5(ISSUE_NAMESPACE, issue["id"]))
    one, two = _topic(first, expected), _topic(second, expected)
    assert one.guid == two.guid == expected
    assert answer["issue_topics"] == len(read_bcf(first).topics) >= 1
    assert {item.guid for item in read_bcf(first).topics} == {item.guid for item in read_bcf(second).topics}
    assert one.title == issue["message"]
    assert (one.topic_type, one.status, one.priority) == ("Issue", "Open", "High")
    assert one.labels == (issue["family"],)


async def test_the_issue_topics_components_are_the_ifc_exports_global_ids(radius_wire, tmp_path):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    wire, design_id, issue = radius_wire
    bcf = tmp_path / "issues.bcf"
    ifc = tmp_path / "model.ifc"
    await _export(wire, bcf, issues=[issue["id"]])
    await wire.ok("ifc.export", {"path": str(ifc), "options": {"time": TIME}})
    topic = _topic(bcf, str(uuid.uuid5(ISSUE_NAMESPACE, issue["id"])))
    (viewpoint,) = topic.viewpoints
    assert viewpoint.snapshot is None
    mapping = (await wire.ok("ifc.mapping", {"ids": [design_id]}))["entries"]
    model = ifcopenshell.open(str(ifc))
    written = {product.GlobalId for product in model.by_type("IfcRoot")}
    assert viewpoint.selected == (mapping[0]["global_id"],) == (global_id(design_id),)
    assert set(viewpoint.selected) <= written
    alignments = {item.GlobalId for item in model.by_type("IfcAlignment")}
    assert set(viewpoint.selected) <= alignments


async def test_the_default_viewpoint_looks_at_the_issues_station_range(radius_wire, tmp_path):
    wire, design_id, issue = radius_wire
    path = tmp_path / "view.bcf"
    await _export(wire, path, issues=[issue["id"]])
    (viewpoint,) = _topic(path, str(uuid.uuid5(ISSUE_NAMESPACE, issue["id"]))).viewpoints
    project = wire.project
    camera = from_file_camera(viewpoint.camera, project.base_point)
    entry = project.design_entry(design_id)
    alignment = evaluation_of(project.evaluations, design_id, entry.design).alignment
    s_from, s_to = issue["s_from"], issue["s_to"]
    middle = 0.5 * (s_from + s_to)
    (e, n), h = alignment.horizontal.point([middle])[0], float(alignment.vertical.elevation([middle])[0])
    toward = (e - camera.position[0], n - camera.position[1], h - camera.position[2])
    length = math.sqrt(sum(value * value for value in toward))
    cosine = sum(a * b for a, b in zip(toward, camera.direction, strict=True)) / length
    assert math.degrees(math.acos(min(1.0, cosine))) <= AXIS_TOL_DEG
    (e0, n0), h0 = alignment.horizontal.point([s_from])[0], float(alignment.vertical.elevation([s_from])[0])
    assert math.hypot(camera.position[0] - e0, camera.position[1] - n0) == pytest.approx(50.0, abs=1e-6)
    assert camera.position[2] - h0 == pytest.approx(20.0, abs=1e-6)
    assert camera.kind == "perspective" and camera.field_of_view == pytest.approx(60.0)
    assert abs(sum(a * b for a, b in zip(camera.up, camera.direction, strict=True))) < 1e-9
    assert camera.up[2] > 0.0


async def test_an_accepted_issue_is_not_open_but_is_written_when_named(radius_wire, tmp_path):
    wire, _design_id, issue = radius_wire
    await wire.ok("checks.note", {"issue_id": issue["id"], "text": "fine", "accepted": True})
    guid = str(uuid.uuid5(ISSUE_NAMESPACE, issue["id"]))
    open_only = tmp_path / "open.bcf"
    await _export(wire, open_only, include_open_issues=True)
    assert guid not in {topic.guid for topic in read_bcf(open_only).topics}
    named = tmp_path / "named.bcf"
    answer = await _export(wire, named, issues=[issue["id"]], include_open_issues=True)
    assert guid in {topic.guid for topic in read_bcf(named).topics}
    assert answer["issue_topics"] == len(read_bcf(named).topics)


async def test_the_export_writes_the_projects_topics_and_passes_the_schema_check(radius_wire, tmp_path):
    wire, design_id, issue = radius_wire
    camera = {
        "kind": "perspective",
        "position": [-733100.0, -1024700.0, 190.0],
        "direction": [1.0, 0.0, 0.0],
        "up": [0.0, 0.0, 1.0],
        "field_of_view": 45.0,
    }
    with coypub.use_clock(lambda: datetime(2026, 12, 16, 9, 0, 0, tzinfo=UTC)):
        created = await wire.ok(
            "review.create",
            {"title": "Cover", "components": [design_id], "viewpoint": {"camera": camera}, "author": "a"},
        )
        await wire.ok("review.comment", {"id": created["id"], "text": "Look again", "author": "b"})
    path = tmp_path / "all.bcfzip"
    answer = await _export(wire, path, include_open_issues=True)
    assert check_archive(path) == ()
    assert answer["topics"] == 1 and answer["bytes"] == path.stat().st_size
    topic = _topic(path, created["id"])
    assert topic.title == "Cover" and topic.created_author == "a"
    assert topic.viewpoints[0].selected == (global_id(design_id),)
    assert topic.comments[0].text == "Look again" and topic.comments[0].author == "b"
    position = topic.viewpoints[0].camera.position
    base = wire.project.base_point
    assert position == (-733100.0 - base.easting, -1024700.0 - base.northing, 190.0 - base.height)
    only_issues = tmp_path / "issues.bcf"
    answer = await _export(wire, only_issues, topics=[], issues=[issue["id"]])
    assert (answer["topics"], answer["issue_topics"]) == (0, 1)


async def test_the_export_follows_the_write_rules(radius_wire, tmp_path):
    wire, _design_id, issue = radius_wire
    assert await _error(wire, "review.export_bcf", {"path": "relative.bcf"}) == (
        "E_BAD_PARAMS",
        "output.path_not_absolute",
    )
    assert await _error(wire, "review.export_bcf", {"path": str(tmp_path / "a.zip")}) == (
        "E_BAD_PARAMS",
        "review.bcf_suffix",
    )
    existing = tmp_path / "exists.bcf"
    existing.write_bytes(b"keep me")
    assert await _error(wire, "review.export_bcf", {"path": str(existing)}) == (
        "E_BAD_PARAMS",
        "review.bcf_overwrite_refused",
    )
    assert existing.read_bytes() == b"keep me"
    await _export(wire, existing, overwrite=True, include_open_issues=True)
    assert read_bcf(existing).topics
    assert not list(tmp_path.glob("*.part"))
    assert await _error(
        wire, "review.export_bcf", {"path": str(tmp_path / "x.bcf"), "issues": ["0" * 16]}
    ) == (
        "E_NOT_FOUND",
        "review.unknown_issue",
    )
    assert await _error(
        wire, "review.export_bcf", {"path": str(tmp_path / "y.bcf"), "topics": [str(uuid.UUID(int=7))]}
    ) == ("E_NOT_FOUND", "review.unknown_topic")
    assert issue["id"]


async def test_issues_need_a_check_run(tmp_path):
    wire = Wire()
    await _kralupy(wire)
    assert await _error(
        wire, "review.export_bcf", {"path": str(tmp_path / "z.bcf"), "include_open_issues": True}
    ) == ("E_NOT_FOUND", "review.no_check_run")
    answer = await wire.ok("review.export_bcf", {"path": str(tmp_path / "empty.bcf")})
    assert (answer["topics"], answer["issue_topics"]) == (0, 0)
    assert read_bcf(tmp_path / "empty.bcf").topics == ()


def test_the_namespace_is_fixed():
    """A second export names the same topic only while the namespace stays what it is."""
    assert review_bcf.issue_topic_guid("0123456789abcdef") == str(
        uuid.uuid5(uuid.UUID("a2c541c6-c411-4743-b9a2-41c4fb7a9cc2"), "0123456789abcdef")
    )


# --- the job over a real connection: a cancel leaves no file --------------------------------------------


@pytest.fixture
async def server_url():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


async def _send(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> None:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )


async def _reply(ws, request_id: str, timeout: float = 120.0) -> Envelope:
    async with asyncio.timeout(timeout):
        while True:
            envelope, _tail = decode_frame(await ws.recv())
            if envelope.id == request_id:
                return envelope


async def _ok(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    await _send(ws, request_id, method, params)
    reply = await _reply(ws, request_id)
    assert reply.type == "res", reply.error
    return reply.result


async def test_a_cancel_while_the_topics_are_built_leaves_no_file(server_url, tmp_path, monkeypatch):
    """The job is held at its first topic until the cancel is answered, then let go: it ends cancelled at
    its next check, and writes nothing."""
    out = tmp_path / "cancelled.bcf"
    reached = threading.Event()
    release = threading.Event()
    build = review_bcf.topic_to_bcf

    def held(*args: Any) -> Any:
        reached.set()
        assert release.wait(60), "the test never let the job go"
        return build(*args)

    monkeypatch.setattr(review_bcf, "topic_to_bcf", held)
    async with connect(server_url) as ws:
        await _ok(ws, "hello", "session.hello", HELLO)
        await _ok(ws, "new", "project.new", {"crs": "EPSG:5514"})
        await _ok(ws, "topic", "review.create", {"title": "Hold"})
        await _send(ws, "export", "review.export_bcf", {"path": str(out), "job_id": "bcf-1"})
        assert await asyncio.to_thread(reached.wait, 60), "the job never built a topic"
        await _send(ws, "cancel", "job.cancel", {"job_id": "bcf-1"})
        cancelled = await _reply(ws, "cancel")
        release.set()
        reply = await _reply(ws, "export")
    assert cancelled.type == "res" and cancelled.result == {"cancelled": True}
    assert reply.type == "err" and reply.error.code == ErrorCode.CANCELLED, reply
    assert not out.exists()
    assert not list(tmp_path.glob("*.part"))


# --- T-224 B, contract 8: an object's component is the GlobalId of its guid ------------------------------


async def _masts(wire: Wire, generator_id: str) -> dict[str, dict[str, Any]]:
    """The array's masts by slot, as `object.list` sends them."""
    objects = (await wire.ok("object.list", {"generator": generator_id}))["objects"]
    return {item["slot"]: item for item in objects}


async def test_an_objects_global_id_in_a_topic_is_the_ifc_files_and_survives_regenerating_its_array(tmp_path):
    """Mutant B: a BCF component's GlobalId taken from an object's id instead of its guid."""
    ifcopenshell = pytest.importorskip("ifcopenshell")
    from test_design_variants import SIMPLE

    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    design_id = (await wire.ok("design.create", {**SIMPLE, "name": "Main"}))["design_id"]
    spec = {"kind": "array", "alignment": design_id, "s_from": 100.0, "s_to": 600.0, "spacing": 50.0}
    made = await wire.ok(
        "generator.create", {"kind": "array", "ref": "catenary_mast_h", "spec": spec, "name": "masts"}
    )
    masts = await _masts(wire, made["generator_id"])
    slot, mast = sorted(masts.items())[2]
    assert uuid.UUID(mast["id"]) != uuid.UUID(mast["guid"])
    camera = {
        "kind": "perspective",
        "position": [0.0, -50.0, 20.0],
        "direction": [0.0, 1.0, 0.0],
        "up": [0.0, 0.0, 1.0],
        "field_of_view": 50.0,
    }
    topic = await wire.ok(
        "review.create",
        {
            "title": "Mast",
            "components": [mast["id"]],
            "viewpoint": {"camera": camera, "selected": [mast["id"]]},
        },
    )
    topic_guid = (await wire.ok("review.get", {"id": topic["id"]}))["guid"]

    async def exported(name: str) -> tuple[set[str], str]:
        bcf, ifc = tmp_path / f"{name}.bcf", tmp_path / f"{name}.ifc"
        await _export(wire, bcf)
        await wire.ok("ifc.export", {"path": str(ifc), "options": {"time": TIME}})
        (written,) = [item for item in read_bcf(bcf).topics if item.guid == topic_guid]
        model = ifcopenshell.open(str(ifc))
        (product,) = [
            item
            for item in model.by_type("IfcElement")
            if item.Name == mast["name"] and item.GlobalId in set(written.viewpoints[0].selected)
        ]
        return set(written.viewpoints[0].selected), product.GlobalId

    selected, in_file = await exported("before")
    assert selected == {in_file} == {global_id(mast["guid"])}
    mapping = (await wire.ok("ifc.mapping", {"ids": [mast["id"]]}))["entries"]
    assert mapping[0]["global_id"] == in_file
    await wire.ok("generator.set", {"id": made["generator_id"], "spec": {**spec, "s_to": 800.0}})
    after = await _masts(wire, made["generator_id"])
    assert after[slot]["guid"] == mast["guid"] and len(after) > len(masts)
    selected_after, in_file_after = await exported("after")
    assert selected_after == {in_file_after} == {in_file}
