"""T-146, Part C: a connection may join the app's session under a scope (ADR 0010 decision 3).

The app connection (`role: "app"`) owns the session. A joined connection (`join: "app"`) shares its project; a
`scope: "read"` connection is refused every method that changes state with E_FORBIDDEN. Writes of every
connection of one session run in one order. When the app connection closes, its joined connections get
`session.ended` and then E_NO_SESSION.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import secrets
import threading
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, ConnectionClosedOK

from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.codec import decode_frame, encode_frame
from coypu_protocol.messages import METHODS, Envelope, ErrorCode
from coypu_server import app as server_app
from coypu_server import handlers
from coypu_server.app import serve
from coypu_server.session import Connection, ProjectState, Session, SessionHub
from fixtures.synthetic.project_wire import LAS_BOX, _write_las
from fixtures.synthetic.terrain import sample_irregular
from timing_budget import assert_within_budget

KRALUPY_XML = Path(__file__).parent / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
TIMEOUT_S = 10.0
PING_MS = 250.0  # the app's ping while another connection holds its frames back; about 20 ms on a quiet PC
TOKEN = secrets.token_urlsafe(32)


@pytest.fixture
async def server_url() -> AsyncIterator[str]:
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
async def token_url() -> AsyncIterator[str]:
    srv = await serve(host="127.0.0.1", port=0, token=TOKEN)
    try:
        yield f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
    finally:
        srv.close()
        await srv.wait_closed()


@dataclass
class Link:
    """One WebSocket, with its events kept apart from its replies."""

    ws: Any
    hello: dict[str, Any] = field(default_factory=dict)
    events: list[Envelope] = field(default_factory=list)
    _count: int = 0

    async def call(self, method: str, params: dict[str, Any] | None = None, project: str = "") -> Envelope:
        self._count += 1
        request_id = str(self._count)
        frame = Envelope(
            v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params, project=project
        )
        await self.ws.send(encode_frame(frame))
        return await self.reply(request_id)

    async def reply(self, request_id: str) -> Envelope:
        while True:
            envelope = await self._next()
            if envelope.type == "evt":
                self.events.append(envelope)
            elif envelope.id == request_id:
                return envelope

    async def event(self, method: str) -> Envelope:
        """The first event named `method`, taken from those already read or from the next ones."""
        for index, envelope in enumerate(self.events):
            if envelope.method == method:
                return self.events.pop(index)
        while True:
            envelope = await self._next()
            if envelope.type == "evt":
                if envelope.method == method:
                    return envelope
                self.events.append(envelope)

    async def _next(self) -> Envelope:
        """The next frame, events included: the suite's `recv` hides `project.state`, and these tests
        need it."""
        receive = getattr(self.ws, "recv_unfiltered", self.ws.recv)
        envelope, _tail = decode_frame(await asyncio.wait_for(receive(), TIMEOUT_S))
        return envelope


def _code(reply: Envelope) -> str:
    assert reply.type == "err", reply.result
    return reply.error.code


async def _hello(url: str, params: dict[str, Any], stack: list, token: str = "") -> Envelope:
    """Open a connection and send its hello. Returns the reply and keeps the link in `stack` for cleanup."""
    ws = await connect(url, max_size=None)
    stack.append(ws)
    link = Link(ws)
    reply = await link.call(
        "session.hello", {"client": "pytest", "client_version": "0", "token": token, **params}
    )
    link.hello = reply.result
    stack.append(link)
    return reply


async def _connect(url: str, params: dict[str, Any], stack: list, token: str = "") -> Link:
    reply = await _hello(url, params, stack, token)
    assert reply.type == "res", reply.error
    return stack[-1]


async def _app(url: str, stack: list) -> Link:
    link = await _connect(url, {"role": "app"}, stack)
    assert link.hello["joined"] is False and link.hello["scope"] == "full"
    assert (await link.call("project.new", {"crs": "EPSG:5514"})).type == "res"
    return link


async def _dirty_event(link: Link) -> Envelope:
    """The next `project.state` that reports unsaved changes."""
    while True:
        event = await link.event("project.state")
        if event.result["dirty"]:
            return event


async def _close_all(stack: list) -> None:
    for item in stack:
        if isinstance(item, Link):
            continue
        await item.close()


async def _until(condition, seconds: float = 5.0) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.01)


# --- acceptance 1: a joined connection sees the app's project; read scope refuses writes ------------------


async def test_a_joined_connection_sees_the_project_and_a_read_scope_refuses_writes(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        before = (await app.call("project.get")).result
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        assert read.hello["joined"] is True and read.hello["scope"] == "read"
        assert read.hello["session_id"] == app.hello["session_id"]

        seen = await read.call("project.get")
        assert seen.result["project_id"] == before["project_id"]
        assert (await read.call("source.list")).type == "res"

        refused = await read.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        assert _code(refused) == ErrorCode.FORBIDDEN.value
        assert (await app.call("project.get")).result["dirty"] is False

        writes = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        landed = await writes.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        assert landed.type == "res", landed.error
        # every connection of the session gets the change, the read one too; earlier events (the new
        # project's)
        # are skipped
        assert (await _dirty_event(app)).result["dirty"] is True
        assert (await app.call("project.get")).result["dirty"] is True
        assert (await _dirty_event(read)).result["dirty"] is True
    finally:
        await _close_all(stack)


async def test_a_change_meant_for_one_project_never_lands_in_another(server_url, tmp_path):
    """T-323: the app's command was on its way when an assistant opened another project."""
    stack: list = []
    setting = {"key": "rules.date", "value": "2026-01-01"}
    try:
        app = await _app(server_url, stack)
        meant = (await app.call("project.get")).result["project_id"]
        own = str(tmp_path / "own.coypub")
        assert (await app.call("project.save", {"path": own})).type == "res"
        assert (await app.call("project.set_setting", setting, project=meant)).type == "res"
        assert (await app.call("project.save", {"path": own})).type == "res"

        other = await _connect(server_url, {"join": "app"}, stack)
        assert (await other.call("project.new", {"crs": "EPSG:5514"})).type == "res"
        before = (await other.call("project.get")).result
        refused = await app.call("project.set_setting", setting, project=meant)
        assert _code(refused) == ErrorCode.NO_PROJECT.value
        assert refused.error.key == "project.another_open"
        after = (await other.call("project.get")).result
        assert after["project_id"] != meant
        assert after["revision"] == before["revision"] and after["dirty"] is False

        # a read and opening a project do not look at it, and a request that names none goes to the open one
        assert (await app.call("project.get", project=meant)).result["project_id"] == after["project_id"]
        assert (await app.call("project.set_setting", setting)).type == "res"
        assert (await app.call("project.open", {"path": own}, project=after["project_id"])).type == "res"
        assert (await app.call("project.set_setting", setting, project=meant)).type == "res"
    finally:
        await _close_all(stack)


async def test_a_read_scope_refuses_a_state_change_and_still_answers_its_reads(server_url):
    stack: list = []
    try:
        await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        refused = await read.call("project.new", {"crs": "EPSG:32633"})
        assert _code(refused) == ErrorCode.FORBIDDEN.value
        assert "read-only" in refused.error.message
        assert (await read.call("project.get")).result["crs"] == "EPSG:5514"
        assert (await read.call("session.ping", {})).type == "res"
    finally:
        await _close_all(stack)


# --- acceptance 2: one write order per session; a connection still reads its own writes ---------------------


async def test_writes_of_two_connections_run_one_after_the_other_in_arrival_order(server_url, monkeypatch):
    order: list[tuple[str, str]] = []
    real_new = handlers.handle_project_new

    async def slow_new(session, params):
        crs = params["crs"]
        order.append(("start", crs))
        await asyncio.sleep(0.3)
        order.append(("end", crs))
        return real_new(session, params)

    monkeypatch.setitem(handlers.DISPATCH, "project.new", slow_new)
    stack: list = []
    try:
        app = await _connect(server_url, {"role": "app"}, stack)
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        await app.ws.send(
            encode_frame(
                Envelope(
                    v=PROTOCOL_VERSION, id="a", type="req", method="project.new", params={"crs": "EPSG:5514"}
                )
            )
        )
        await _until(lambda: ("start", "EPSG:5514") in order)
        # a read of the other connection is not held by the write in progress
        began = asyncio.get_running_loop().time()
        refused = await writer.call("project.get")
        assert _code(refused) == ErrorCode.NO_PROJECT.value
        assert asyncio.get_running_loop().time() - began < 0.25
        assert ("end", "EPSG:5514") not in order
        # a write of the other connection waits for the first one to finish
        reply = await writer.call("project.new", {"crs": "EPSG:32633"})
        assert reply.type == "res", reply.error
        assert order == [
            ("start", "EPSG:5514"),
            ("end", "EPSG:5514"),
            ("start", "EPSG:32633"),
            ("end", "EPSG:32633"),
        ]
        assert (await app.reply("a")).type == "res"
    finally:
        await _close_all(stack)


async def test_a_connection_reads_its_own_write_made_beside_another_connections_write(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        landed = await writer.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        assert landed.type == "res", landed.error
        alignments = (await writer.call("project.get")).result["alignments"]
        assert alignments
        assert (await app.call("project.get")).result["alignments"] == alignments
    finally:
        await _close_all(stack)


# --- acceptance 3: the hello's refusals --------------------------------------------------------------------


async def test_a_second_app_hello_is_bad_params(server_url):
    stack: list = []
    try:
        await _connect(server_url, {"role": "app"}, stack)
        second = await _hello(server_url, {"role": "app"}, stack)
        assert _code(second) == ErrorCode.BAD_PARAMS.value
    finally:
        await _close_all(stack)


async def test_a_join_with_no_app_session_is_not_found(server_url):
    stack: list = []
    try:
        missing = await _hello(server_url, {"join": "app"}, stack)
        assert _code(missing) == ErrorCode.NOT_FOUND.value
    finally:
        await _close_all(stack)


async def test_role_and_join_together_and_a_bad_scope_are_bad_params(server_url):
    stack: list = []
    try:
        await _connect(server_url, {"role": "app"}, stack)
        for params in (
            {"role": "app", "join": "app"},
            {"join": "app", "scope": "write"},
            {"role": "app", "scope": "read"},
        ):
            assert _code(await _hello(server_url, params, stack)) == ErrorCode.BAD_PARAMS.value, params
    finally:
        await _close_all(stack)


async def test_a_join_is_refused_with_a_wrong_token_before_the_app_is_looked_up(token_url):
    stack: list = []
    try:
        wrong = await _hello(token_url, {"join": "app"}, stack, token="not-the-token")
        assert _code(wrong) == ErrorCode.UNAUTHORIZED.value
        right = await _hello(token_url, {"join": "app"}, stack, token=TOKEN)
        assert _code(right) == ErrorCode.NOT_FOUND.value
    finally:
        await _close_all(stack)


# --- acceptance 4: the app's closing ends its session -------------------------------------------------------


async def test_when_the_app_closes_joined_connections_get_session_ended_then_no_session(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        assert (await read.call("project.get")).type == "res"
        await app.ws.close()
        ended = await read.event("session.ended")
        assert ended.result == {"reason": "app_closed"} and ended.id == ""
        assert _code(await read.call("project.get")) == ErrorCode.NO_SESSION.value
        assert _code(await read.call("project.new", {"crs": "EPSG:32633"})) == ErrorCode.NO_SESSION.value
        assert (await read.call("session.ping", {})).type == "res"
    finally:
        await _close_all(stack)


async def test_a_joined_connection_that_closes_leaves_the_app_session_working(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        joined = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        await joined.ws.close()
        assert (await app.call("project.get")).type == "res"
        again = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        assert (await again.call("project.get")).type == "res"
    finally:
        await _close_all(stack)


async def test_the_app_role_is_free_again_once_the_app_has_closed(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        await app.ws.close()
        successor: Envelope | None = None
        for _ in range(200):
            successor = await _hello(server_url, {"role": "app"}, stack)
            if successor.type == "res":
                break
            await asyncio.sleep(0.02)
        assert successor is not None and successor.type == "res"
    finally:
        await _close_all(stack)


# --- item 1: a cancelled queued write keeps its place in the write order ------------------------------------


def _req(request_id: str, method: str, params: dict[str, Any] | None = None) -> bytes:
    return encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))


async def test_a_cancelled_queued_write_does_not_let_the_next_write_start_early(server_url, monkeypatch):
    order: list[tuple[str, str]] = []
    real_new = handlers.handle_project_new

    async def slow_new(session, params):
        crs = params["crs"]
        order.append(("start", crs))
        if crs == "EPSG:5514":
            await asyncio.sleep(0.6)
        order.append(("end", crs))
        return real_new(session, params)

    monkeypatch.setitem(handlers.DISPATCH, "project.new", slow_new)
    stack: list = []
    try:
        app = await _connect(server_url, {"role": "app"}, stack)
        second = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        await app.ws.send(_req("w1", "project.new", {"crs": "EPSG:5514"}))  # runs for 0.6 s
        await _until(lambda: ("start", "EPSG:5514") in order)
        await second.ws.send(_req("w2", "project.new", {"crs": "EPSG:32633"}))  # queued behind w1
        await app.ws.send(_req("w3", "project.new", {"crs": "EPSG:3857"}))  # queued behind w2
        await asyncio.sleep(0.05)
        await second.ws.close()  # w2 is cancelled while it still waits
        assert (await app.reply("w3")).type == "res"
        assert order == [
            ("start", "EPSG:5514"),
            ("end", "EPSG:5514"),
            ("start", "EPSG:3857"),
            ("end", "EPSG:3857"),
        ]
    finally:
        await _close_all(stack)


# --- item 2: a joined request in flight when the app closes is answered, and its handler is cancelled -------


async def test_a_joined_request_in_flight_when_the_app_closes_gets_session_ended_then_no_session(
    server_url, monkeypatch
):
    real_get = handlers.handle_project_get
    cancelled: list[str] = []

    async def slow_get(session, params):
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.append("project.get")
            raise
        return real_get(session, params)

    stack: list = []
    try:
        app = await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        monkeypatch.setitem(handlers.DISPATCH, "project.get", slow_get)
        await read.ws.send(_req("g1", "project.get"))
        await asyncio.sleep(0.1)
        await app.ws.close()
        seen: list[Envelope] = []
        while not (seen and seen[-1].id == "g1"):
            seen.append(await read._next())
        ended = [index for index, frame in enumerate(seen) if frame.method == "session.ended"]
        assert ended and ended[0] < len(seen) - 1
        answer = seen[-1]
        assert answer.type == "err" and answer.error.code == ErrorCode.NO_SESSION.value
        await asyncio.sleep(0.05)
        assert cancelled == ["project.get"]
        assert _code(await read.call("project.get")) == ErrorCode.NO_SESSION.value
    finally:
        await _close_all(stack)


# --- item 3: a joined connection that stops reading is closed with 1013 and the app is not stalled ----------


async def test_a_joined_connection_that_never_reads_is_closed_with_1013_and_the_app_keeps_working(
    server_url, made_connections
):
    """The joined connection's socket holds every frame back, so each change of the app queues one more
    `project.state` for it. It is closed with 1013 once its queue holds JOINED_SEND_QUEUE frames: that takes
    65 changes, whatever the socket buffers of the machine are. The app's pings are answered meanwhile."""
    stack: list = []
    try:
        app = await _app(server_url, stack)
        joined = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        silent = made_connections[-1]
        hold_socket = asyncio.Event()
        real_send = silent.ws.send

        async def held_send(frame: bytes) -> None:
            await hold_socket.wait()
            await real_send(frame)

        silent.ws.send = held_send
        silent.ws.close_timeout = 0.2  # the close reply waits behind a reader that stopped (round 2)
        changes = 0
        pings_ms: list[float] = []
        try:
            while not silent.overflowed:
                assert changes < server_app.JOINED_SEND_QUEUE + 10, "the silent connection was never closed"
                changes += 1
                await app.ws.send(_req(f"n{changes}", "project.new", {"crs": "EPSG:5514"}))
                began = asyncio.get_running_loop().time()
                assert (await app.call("session.ping", {"client_time_ms": 1})).type == "res"
                pings_ms.append((asyncio.get_running_loop().time() - began) * 1000.0)
            assert_within_budget(pings_ms, PING_MS, "a ping beside a connection that never reads")
            assert silent not in silent.session.members
        finally:
            hold_socket.set()
        with pytest.raises(ConnectionClosed) as closed:
            async with asyncio.timeout(TIMEOUT_S):
                while True:
                    await joined.ws.recv()
        assert closed.value.rcvd is not None and closed.value.rcvd.code == 1013
        assert (await app.call("project.get")).type == "res"
    finally:
        await _close_all(stack)


# --- item 5: a read connection is refused what the rule names, and nothing else -----------------------------


ALWAYS_ANSWERED = frozenset({"session.hello", "session.ping"})
# Refused every connection but the app's, by its own rule (T-146, Part B): E_FORBIDDEN for a read one too.
APP_ONLY = frozenset(
    {"view.capture_result", "project.close", "recovery.list", "recovery.open", "recovery.delete"}  # T-326
)
READ_SCOPE_ALLOWED = frozenset(
    {
        "session.hello",
        "session.ping",
        "job.cancel",  # T-163 Part B: a connection cancels only its own requests
        "context.mesh",
        "context.tile",
        "context.tiles",
        "basemap.get",
        "project.get",
        "project.file_state",  # T-342: it reads the project's own file only
        "source.list",
        "source.get",
        "source.changes",
        "reference.list",  # T-312: `reference.roots` is the one read that answers folders of this computer
        "reference.check",
        "reference.roots",
        "context.overrides",
        "history.list",
        "ifc.classes",  # T-222: the IFC class table, read only
        "ifc.mapping",  # T-222: an entity's IFC class and GlobalId, read only
        "ifc.validate",  # T-222: reads a file and writes nothing
        "plugins.list",
        "crs.search",
        "import.formats",
        "alignment.list",
        "alignment.get",
        "alignment.frame_table",
        "alignment.track_mesh",
        "alignment.ground_profile",
        "alignment.bands",
        "design.get",
        "design.preview",
        "design.reference_station",
        "design.parallel_default",
        "terrain.tiles",
        "terrain.tile",
        "imagery.tiles",
        "imagery.tile",
        "run.list",
        "run.get",
        "kinematics.compute",  # T-170 B2: derived runs, never journalled; the document is not changed
        "speeds.get",  # T-170 B2
        "catalogue.vehicles",
        "trainset.get",
        "import.inspect",
        "catalogue.inspect_pack",  # T-261: a pack's summary, read from its files, never changed
        "view.capture",
        "variant.list",
        "wbs.list",  # T-210: the WBS tree is read, never changed
        "wbs.effective",  # T-210
        "sheet_set.list",  # T-215 B: the sheet sets of a variant, read only
        "sheet.get",  # T-215 B: one sheet and its viewports, read only
        "drawing.templates",  # T-215 B: the built-in and held definitions, read only
        "drawing.font",  # T-215 B: the bundled font bytes, read only
        "drawing.compose",  # T-215 B: a composition reads the document and writes nothing
        "drawing.pick",  # T-216 B: the anchor at a paper point, read from the cached composition
        "review.list",  # T-229 A: the review topics are read, never changed
        "review.get",  # T-229 A
        "review.snapshot",  # T-229 A
        "scene.sun",  # T-234: the sun of the project's place, read only
        "camera_path.list",  # T-235 B: the camera paths are read, never changed
        "camera_path.bake",  # T-235 B: a path's pose table, read only
        "run_plan.list",  # T-295: the service plans and their tracks are read, never changed
        "run_plan.tracks",
        "timetable.list",  # T-311: the timetables are read, checked and proposed, never changed
        "timetable.get",
        "timetable.running_times",
        "timetable.generate",
        "timetable.make_blocks",
        "timetable.check",
        "label.list",  # T-275: the place labels and the model's own names are read, never changed
        "label.model",
        "label.names",
        "coypu.scenarios",  # T-255: the archive's scenario matrix beside the computed runs, read only
        "export.model_dxf_layers",  # T-283: the layers a model DXF can hold, a fixed table
        "dxf.preview",  # T-283: a drawing read as `import.inspect` reads it, changing nothing
        "dxf.placement",  # T-283: the move of a drawing by picked points, computed and not applied
        "dxf.files",  # T-283: whether the files of the DXF sources changed on disk, read only
        "dxf.line_at",  # T-283: how a drawn line reads as a design, read only
        "corridor.solids",  # T-322: the volumes of a corridor's solids, read only
        "section.targets",  # T-260: what a section region can aim at, read only
        "alignment.paved_widths",  # T-265: a street's carriageway, read only
        "crossing.candidates",  # T-280: where the roads cross the tracks, read only
        "crossing.sight",  # T-280: a level crossing's sight triangles, read only
        "project.map_scale",  # T-309: map and ground lengths at a point, read only
        "design.setting_out",  # T-309: the setting-out table, computed and not written
        "checks.report",  # T-293: the rows of the newest check run, read only
        "design.fit_points",  # T-299: what a drawing makes before it is a design, read only
        "rules.details",  # T-266: a rule pack's limits and outlines with their sources, read only
        "catalogue.bundled_packs",  # T-266: the catalogue packs shipped with the application, read only
        "material.list",  # T-278: the materials, their images, and the files a new one would take
        "material.inspect",
        "material.image",
        "variant.compare",
        "entity.props_schema",
        "entity.get",
        "stage.list",
        "template.list",
        "section.list",  # T-179: the reads, and a build, which keeps a result and changes no document state
        "section.get_text",  # T-180: a section's text and its parameters
        "corridor.build",
        "corridor.section",
        "corridor.surface_mesh",
        "corridor.volumes",
        "catalogue.list",  # T-191: the placement reads
        "object.preview",
        "object.list",
        "object.get",
        "object.mesh",
        "object.instances",
        "structure.list",  # T-195: the structure reads
        "structure.get",
        "structure.preview",
        "structure.mesh",
        "cable.list",  # T-282: the cable reads
        "cable.scene",
        "drainage.list",  # T-330: the drainage reads
        "drainage.scene",
        "drainage.preview",
        "pointcloud.list",  # T-314: the point cloud reads; the display tiles are this computer's cache
        "pointcloud.tiles",
        "pointcloud.tile",
        "pointcloud.section",
        "pointcloud.pick",
        "realitymesh.list",  # T-319: the reads of the photogrammetric meshes
        "realitymesh.tiles",
        "realitymesh.tile",
        "realitymesh.pick",
        "rules.list",
        "checks.run",
        "checks.issues",
        "quantities.compute",  # T-211 B: a derived result held in the project, the document is not changed
        "quantities.get",  # T-211 B: the grouping of that result, read only
        "quantities.compare",  # T-212 B: two held results side by side, read only
        "pricelist.list",  # T-212: the price lists are read, never changed
        "estimate.get",  # T-212: a held result priced, read only
        "junction.families",  # T-187: the junction reads
        "junction.preview",
        "junction.list",
        "junction.get",
        "junction.mesh",
        "network.get",
        "topology.validate",
        "rule.list",
        "generator.preview",  # T-193: the array and scatter ghosts
        "generator.mesh",  # T-198: a platform's swept mesh, read as junction.mesh is
        "assembly.preview",  # T-194: the assembly editor reads and writes only texts it is sent
        "assembly.edit",
        "assembly.format",
        "measure.points",  # T-202: the measure tool measures and snaps, and changes nothing
    }
)


def _refused_to_read_by_the_rule(spec, params: dict[str, Any] | None) -> bool:
    if spec.name in ALWAYS_ANSWERED:
        return False
    if spec.name in APP_ONLY:
        return True
    if spec.mutates or "file_write" in spec.effects or "process_run" in spec.effects:
        return True
    return "network" in spec.effects and isinstance(params, dict) and params.get("provider") is not None


def test_every_method_has_a_read_scope_decision():
    refused = {
        spec.name
        for spec in METHODS
        if (
            (spec.mutates or "file_write" in spec.effects or "process_run" in spec.effects)
            and spec.name not in ALWAYS_ANSWERED
        )
        or spec.name in APP_ONLY
    }
    allowed = {spec.name for spec in METHODS} - refused
    assert allowed == READ_SCOPE_ALLOWED


@pytest.mark.parametrize("spec", METHODS, ids=lambda spec: spec.name)
async def test_a_read_connection_is_refused_each_method_exactly_as_the_rule_says(server_url, spec):
    if spec.name == "view.capture":
        pytest.skip("the app must answer it: test_view_capture.py covers a read connection's capture")
    stack: list = []
    try:
        await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        reply = await read.call(spec.name)
        refused = _refused_to_read_by_the_rule(spec, None)
        if refused:
            assert _code(reply) == ErrorCode.FORBIDDEN.value, spec.name
        else:
            assert not (reply.type == "err" and reply.error.code == ErrorCode.FORBIDDEN.value), spec.name
    finally:
        await _close_all(stack)


async def test_a_read_connection_is_refused_a_network_import_only_when_it_names_a_provider(server_url):
    stack: list = []
    try:
        await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        online = await read.call("import.inspect", {"provider": "cuzk-dmr5g", "query": {}})
        assert _code(online) == ErrorCode.FORBIDDEN.value
        local = await read.call("import.inspect", {"path": str(KRALUPY_XML)})
        assert not (local.type == "err" and local.error.code == ErrorCode.FORBIDDEN.value)
    finally:
        await _close_all(stack)


async def test_a_read_connection_may_not_make_the_backend_run_a_program(server_url, monkeypatch, tmp_path):
    """T-236 A: `render.status` runs the program its `blender_path` or `ffmpeg_path` names, with `--version`,
    and the render jobs run Blender or FFmpeg (`process_run`). A read connection is refused all three before
    anything is looked for, and a full connection is answered."""
    from coypu_server import render_commands

    looked: list[str | None] = []

    def find(explicit):
        looked.append(explicit)
        return render_commands.discovery.BlenderInfo(found=False, path=None, version=None, supported=False)

    monkeypatch.setattr(render_commands, "find_blender", find)
    monkeypatch.setattr(render_commands, "find_ffmpeg", lambda explicit: find(explicit))
    program = str(tmp_path / "anywhere" / "blender")
    calls = {
        "render.status": {"blender_path": program, "ffmpeg_path": program},
        "render.offline": {"spec": {"outputs": []}, "blender_path": program},
        "render.encode": {"frames_dir": str(tmp_path), "fps": 30, "path": str(tmp_path / "v.mp4")},
    }
    stack: list = []
    try:
        await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        for method, params in calls.items():
            refused = await read.call(method, params)
            assert _code(refused) == ErrorCode.FORBIDDEN.value, method
        status = await read.call("render.status", {"blender_path": program})
        assert status.error.key == "session.read_only_runs_program"
        assert status.error.args == {"method": "render.status"}
        assert looked == []
        full = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        answered = await full.call("render.status", {"blender_path": program})
        assert answered.type == "res", answered.error
        assert looked[0] == program
    finally:
        await _close_all(stack)


# --- M10: a repeat hello cannot change a connection's scope -------------------------------------------------


async def test_a_repeat_hello_cannot_raise_a_read_connection_to_full(server_url):
    stack: list = []
    try:
        await _app(server_url, stack)
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        escalated = await read.call(
            "session.hello", {"client": "pytest", "client_version": "0", "join": "app", "scope": "full"}
        )
        assert _code(escalated) == ErrorCode.BAD_PARAMS.value
        assert _code(await read.call("project.new", {"crs": "EPSG:32633"})) == ErrorCode.FORBIDDEN.value
        same = await read.call(
            "session.hello", {"client": "pytest", "client_version": "0", "join": "app", "scope": "read"}
        )
        assert same.type == "res" and same.result["scope"] == "read"
    finally:
        await _close_all(stack)


# --- M15 and M13: what the app's end releases, and what a joined connection's end leaves alone --------------


@pytest.fixture
def hubs(monkeypatch) -> list:
    """Every hub `serve` makes is recorded, so a test can reach the app's connection and its session."""
    made: list = []
    base = server_app.SessionHub

    class RecordingHub(base):
        def __init__(self) -> None:
            super().__init__()
            made.append(self)

    monkeypatch.setattr(server_app, "SessionHub", RecordingHub)
    return made


async def test_when_the_app_closes_its_session_drops_its_project(hubs, server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        app_session = hubs[-1].app.session
        read = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        assert app_session.project is not None
        await app.ws.close()
        await read.event("session.ended")
        assert app_session.project is None and app_session.ended is True
        assert hubs[-1].app is None
    finally:
        await _close_all(stack)


async def test_a_joined_connection_that_closes_leaves_the_app_project_store_held(
    hubs, server_url, tmp_path, project_stores_in_tmp
):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        las = _write_las(tmp_path / "kept.las", sample_irregular(LAS_BOX, 8.0, seed=3))
        landed = await app.call(
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "Kept",
            },
        )
        assert landed.type == "res", landed.error
        store = hubs[-1].app.session.project.store
        assert store is not None
        reader = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        await reader.ws.close()
        await asyncio.sleep(0.05)
        assert hubs[-1].app.session.project.store is store
        assert store.files.is_dir()
        saved = tmp_path / "after.coypub"
        assert (await app.call("project.save", {"path": str(saved)})).type == "res"
        assert saved.is_file()
    finally:
        await _close_all(stack)


# --- the reply guard: a change that leaves no project sends no state event ----------------------------------


async def test_a_change_that_leaves_no_project_sends_no_state_event(monkeypatch):
    session = Session(
        session_id="t", expected_token=None, hello_received=True, project=ProjectState("before")
    )
    conn = Connection(ws=None, session=session)  # type: ignore[arg-type]
    session.members = {conn}

    def vanish(target, params):
        target.project = None
        return {}, {}

    monkeypatch.setitem(handlers.DISPATCH, "project.new", vanish)
    await server_app._reply(
        conn, session, Envelope(v=PROTOCOL_VERSION, id="1", type="req", method="project.new")
    )
    frames = [decode_frame(conn.outbox.get_nowait())[0] for _ in range(conn.outbox.qsize())]
    assert [frame.type for frame in frames] == ["res"]


# --- item 6: a full joined connection's writes are the app's; a read one's are refused ---------------------


async def test_a_joined_write_renames_an_alignment_and_a_source_the_app_sees(
    server_url, tmp_path, project_stores_in_tmp
):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        landed = await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        assert landed.type == "res", landed.error
        alignment_id = landed.result["alignments"][0]["alignment_id"]
        las = _write_las(tmp_path / "joined.las", sample_irregular(LAS_BOX, 8.0, seed=3))
        imported = await app.call(
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": "EPSG:5514"},
                "name": "Terrain",
            },
        )
        assert imported.type == "res", imported.error
        source_id = imported.result["source_id"]

        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        renamed = await writer.call("alignment.update", {"alignment_id": alignment_id, "name": "Joined name"})
        assert renamed.type == "res", renamed.error
        named = await writer.call("source.update", {"source_id": source_id, "name": "Joined terrain"})
        assert named.type == "res", named.error

        seen = (await app.call("project.get")).result
        assert [item["name"] for item in seen["alignments"] if item["alignment_id"] == alignment_id] == [
            "Joined name"
        ]
        listed = (await app.call("source.list")).result["sources"]
        assert [item["name"] for item in listed if item["id"] == source_id] == ["Joined terrain"]

        reader = await _connect(server_url, {"join": "app", "scope": "read"}, stack)
        refused = await reader.call("alignment.update", {"alignment_id": alignment_id, "name": "Read name"})
        assert _code(refused) == ErrorCode.FORBIDDEN.value
        refused_source = await reader.call("source.update", {"source_id": source_id, "name": "Read terrain"})
        assert _code(refused_source) == ErrorCode.FORBIDDEN.value
        assert (await app.call("project.get")).result["alignments"][0]["name"] == "Joined name"
    finally:
        await _close_all(stack)


# --- round 2, item 1: a joined close or overflow keeps a started write's place in the order -----------------


@pytest.fixture
def made_connections(monkeypatch) -> list:
    """Every connection the server makes is recorded, so a test can reach its outbox, socket and writer."""
    made: list = []
    base = server_app.Connection

    class RecordingConnection(base):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            made.append(self)

    monkeypatch.setattr(server_app, "Connection", RecordingConnection)
    return made


@pytest.mark.parametrize("how", ["close", "overflow"])
async def test_a_joined_close_or_overflow_keeps_a_started_write_in_the_order_until_its_handler_returns(
    server_url, monkeypatch, made_connections, how
):
    """The joined connection's write is started: its handler waits in a worker thread that the test controls.
    Then the joined connection closes, or overflows, and the app writes. The app's write must not start before
    the thread is released."""
    release = threading.Event()
    hold_socket = asyncio.Event()  # the joined socket never drains in the overflow variant
    order: list[tuple[str, str]] = []
    real_new = handlers.handle_project_new

    async def held_new(session, params):
        crs = params["crs"]
        order.append(("start", crs))
        if crs == "EPSG:32633":
            await asyncio.to_thread(release.wait)
        order.append(("end", crs))
        return real_new(session, params)

    stack: list = []
    try:
        app = await _app(server_url, stack)
        monkeypatch.setitem(handlers.DISPATCH, "project.new", held_new)
        joined = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        server_side = made_connections[-1]
        if how == "overflow":
            real_send = server_side.ws.send

            async def held_send(frame: bytes) -> None:
                await hold_socket.wait()
                await real_send(frame)

            server_side.ws.send = held_send
            # After an overflow the reader stops, so the client's pings still in flight stay unread, and its
            # close reply waits behind them until websockets' close timeout. This test measures the write
            # order, not that wait.
            server_side.ws.close_timeout = 0.2
        await joined.ws.send(_req("j", "project.new", {"crs": "EPSG:32633"}))
        await _until(lambda: ("start", "EPSG:32633") in order)
        if how == "close":
            await joined.ws.close()
        else:
            for index in range(100):
                await joined.ws.send(_req(f"p{index}", "session.ping", {"client_time_ms": 1}))
            await _until(lambda: server_side.overflowed)
        await _until(lambda: server_side not in server_side.session.members)
        await app.ws.send(_req("a", "project.new", {"crs": "EPSG:5514"}))
        await asyncio.sleep(0.3)
        assert order == [("start", "EPSG:32633")]
        release.set()
        assert (await app.reply("a")).type == "res"
        assert order == [
            ("start", "EPSG:32633"),
            ("end", "EPSG:32633"),
            ("start", "EPSG:5514"),
            ("end", "EPSG:5514"),
        ]
    finally:
        release.set()
        hold_socket.set()
        await _close_all(stack)


def test_a_frame_sent_to_a_closed_connection_is_dropped():
    conn = Connection(ws=None, session=Session(session_id="t", expected_token=None))  # type: ignore[arg-type]
    conn.closed = True
    server_app._send(conn, b"reply of a write that ran on past its connection")
    assert conn.outbox.qsize() == 0


# --- round 2, item 2: an unbounded connection that does not read stops the backend reading it ---------------


async def test_a_private_connection_that_never_reads_stops_the_backend_reading(server_url, made_connections):
    """The socket of the private connection holds every frame back. The backend stops reading at the
    high-water mark, so the outbox stays within one frame of it. Once the client reads, every ping is answered
    in order."""
    stack: list = []
    try:
        client = await _connect(server_url, {}, stack)
        conn = made_connections[-1]
        hold_socket = asyncio.Event()
        real_send = conn.ws.send

        async def held_send(frame: bytes) -> None:
            await hold_socket.wait()
            await real_send(frame)

        conn.ws.send = held_send

        async def send_all() -> None:
            for index in range(2000):
                await client.ws.send(_req(str(index), "session.ping", {"client_time_ms": index}))

        sender = asyncio.ensure_future(send_all())
        try:
            await _until(lambda: conn.outbox.qsize() >= server_app.SEND_HIGH_WATER)
            await asyncio.sleep(0.3)
            held = conn.outbox.qsize()
            assert server_app.SEND_HIGH_WATER <= held <= server_app.SEND_HIGH_WATER + 1
            await asyncio.sleep(0.3)
            assert conn.outbox.qsize() == held
            hold_socket.set()
            ids = [(await client._next()).id for _ in range(2000)]
            assert ids == [str(index) for index in range(2000)]
            await asyncio.wait_for(sender, TIMEOUT_S)
        finally:
            hold_socket.set()
            sender.cancel()
    finally:
        await _close_all(stack)


async def test_a_reader_is_not_held_by_a_full_outbox_whose_writer_has_ended():
    conn = Connection(ws=None, session=Session(session_id="t", expected_token=None))  # type: ignore[arg-type]
    for _ in range(server_app.SEND_HIGH_WATER + 10):
        conn.outbox.put_nowait(b"x")
    conn.writer = asyncio.ensure_future(asyncio.sleep(0))
    await conn.writer
    await asyncio.wait_for(server_app._pause_reads(conn), 1)


# --- round 2, item 3: the read loop stops at an overflow ----------------------------------------------------


class _FakeSocket:
    """A socket the test scripts: `recv` returns the frames in order, then closes. `send` waits for `hold`,
    as a socket that is not drained does."""

    def __init__(self, frames: list[bytes]) -> None:
        self._frames = list(frames)
        self.hold = asyncio.Event()
        self.closed: list[int] = []

    async def recv(self) -> bytes:
        if not self._frames:
            raise ConnectionClosedOK(None, None)
        return self._frames.pop(0)

    async def send(self, frame: bytes) -> None:
        await self.hold.wait()

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append(code)


async def test_a_frame_that_arrives_after_the_overflow_is_not_routed():
    app_session = Session(session_id="app", expected_token=None)
    hub = SessionHub()
    hub.app = Connection(ws=None, session=app_session)  # type: ignore[arg-type]
    frames = [
        _req(
            "h",
            "session.hello",
            {"client": "pytest", "client_version": "0", "join": "app", "scope": "full"},
        )
    ]
    frames += [_req(f"p{index}", "session.ping", {"client_time_ms": 1}) for index in range(100)]
    frames.append(_req("w", "project.new", {"crs": "EPSG:5514"}))
    socket = _FakeSocket(frames)
    try:
        await server_app._handle_connection(socket, None, hub)  # type: ignore[arg-type]
    finally:
        socket.hold.set()
    assert socket.closed == [server_app.OVERFLOW_CLOSE_CODE]
    assert app_session.project is None


# --- round 2, item 3: the writer's unexpected error is logged once, at warning ------------------------------


async def test_an_unexpected_send_error_is_logged_once_at_warning_without_the_frame(caplog):
    class RefusingSocket:
        async def send(self, frame: bytes) -> None:
            raise RuntimeError("the socket refused the write")

    class ClosedSocket:
        async def send(self, frame: bytes) -> None:
            raise ConnectionClosedOK(None, None)

    for socket in (RefusingSocket(), ClosedSocket()):
        conn = Connection(ws=socket, session=Session(session_id="t", expected_token=None))  # type: ignore[arg-type]
        conn.outbox.put_nowait(b"frame-with-the-marker-XYZ")
        with caplog.at_level(logging.WARNING, logger=server_app.log.name):
            await server_app._write_frames(conn)
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    text = warnings[0].getMessage()
    assert "RuntimeError" in text and "the socket refused the write" in text
    assert "marker" not in text and "\n" not in text


# --- round 3, item 1: a writer that fails closes its connection, and takes no more frames -------------------


async def test_a_failing_writer_closes_its_socket_with_1011_and_drops_later_frames():
    class RefusingSocket:
        def __init__(self) -> None:
            self.closed: list[int] = []

        async def send(self, frame: bytes) -> None:
            raise RuntimeError("the socket refused the write")

        async def close(self, code: int = 1000, reason: str = "") -> None:
            self.closed.append(code)

    socket = RefusingSocket()
    conn = Connection(ws=socket, session=Session(session_id="t", expected_token=None))  # type: ignore[arg-type]
    conn.outbox.put_nowait(b"frame")
    await server_app._write_frames(conn)
    assert socket.closed == [1011]
    assert conn.closed is True
    queued = conn.outbox.qsize()
    server_app._send(conn, b"a later frame")
    assert conn.outbox.qsize() == queued


async def test_a_frame_is_dropped_once_the_writer_has_ended():
    conn = Connection(ws=None, session=Session(session_id="t", expected_token=None))  # type: ignore[arg-type]
    conn.writer = asyncio.ensure_future(asyncio.sleep(0))
    await conn.writer
    server_app._send(conn, b"after the writer ended")
    assert conn.outbox.qsize() == 0


async def test_a_connection_whose_send_fails_is_closed_with_1011_and_takes_no_more_frames(
    server_url, made_connections
):
    stack: list = []
    try:
        client = await _connect(server_url, {}, stack)
        conn = made_connections[-1]
        real_send = conn.ws.send
        sends = 0

        async def failing_send(frame: bytes) -> None:
            nonlocal sends
            sends += 1
            if sends == 3:
                raise RuntimeError("the socket refused the write")
            await real_send(frame)

        conn.ws.send = failing_send
        for index in range(50):
            await client.ws.send(_req(str(index), "session.ping", {"client_time_ms": index}))
        answered: list[str] = []
        with pytest.raises(ConnectionClosed) as closed:
            async with asyncio.timeout(TIMEOUT_S):
                while True:
                    answered.append((await client._next()).id)
        assert closed.value.rcvd is not None and closed.value.rcvd.code == 1011
        assert answered == ["0", "1"]
        queued = conn.outbox.qsize()
        server_app._send(conn, b"late")
        assert conn.outbox.qsize() == queued
    finally:
        await _close_all(stack)


# --- round 3, item 4: the surviving mutants of round 2 ---------------------------------------


class _FeedSocket:
    """A socket the test feeds: `recv` returns the frames put in `inbox`, and ends at None. `send` never
    completes, as a socket that is not drained does not."""

    def __init__(self) -> None:
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.closed: list[int] = []

    async def recv(self) -> bytes:
        frame = await self.inbox.get()
        if frame is None:
            raise ConnectionClosedOK(None, None)
        return frame

    async def send(self, frame: bytes) -> None:
        await asyncio.Event().wait()

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append(code)


async def test_a_frame_in_flight_when_another_connection_overflows_this_one_is_not_routed():
    """Another connection's broadcast overflows this joined connection while its reader waits in `recv`. The
    frame that arrives next is not routed: a write would otherwise run on a connection that is closing."""
    app_session = Session(session_id="app", expected_token=None, hello_received=True)
    hub = SessionHub()
    hub.app = Connection(ws=None, session=app_session)  # type: ignore[arg-type]
    socket = _FeedSocket()
    handler = asyncio.ensure_future(server_app._handle_connection(socket, None, hub))  # type: ignore[arg-type]
    hello = {"client": "pytest", "client_version": "0", "join": "app", "scope": "full"}
    socket.inbox.put_nowait(_req("h", "session.hello", hello))
    await _until(lambda: len(app_session.members) == 1)
    (joined,) = app_session.members
    server_app._overflow(joined)
    socket.inbox.put_nowait(_req("w", "project.new", {"crs": "EPSG:5514"}))
    socket.inbox.put_nowait(None)
    await asyncio.wait_for(handler, TIMEOUT_S)
    assert app_session.project is None
    assert socket.closed == [server_app.OVERFLOW_CLOSE_CODE]


class _PeerGoneSocket:
    """`recv` serves the frames in order, then ends. `send` waits for `hold`, then finds the peer gone."""

    def __init__(self, frames: list[bytes]) -> None:
        self._frames = list(frames)
        self.hold = asyncio.Event()

    async def recv(self) -> bytes:
        if not self._frames:
            raise ConnectionClosedOK(None, None)
        return self._frames.pop(0)

    async def send(self, frame: bytes) -> None:
        await self.hold.wait()
        raise ConnectionClosedOK(None, None)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        pass


async def test_a_reader_paused_at_the_high_water_mark_ends_when_the_writer_ends(made_connections):
    frames = [_req("h", "session.hello", {"client": "pytest", "client_version": "0"})]
    frames += [
        _req(f"p{index}", "session.ping", {"client_time_ms": index})
        for index in range(2 * server_app.SEND_HIGH_WATER)
    ]
    socket = _PeerGoneSocket(frames)
    handler = asyncio.ensure_future(server_app._handle_connection(socket, None, SessionHub()))  # type: ignore[arg-type]
    try:
        await _until(lambda: len(made_connections) > 0)
        conn = made_connections[-1]
        await _until(lambda: conn.outbox.qsize() >= server_app.SEND_HIGH_WATER)
        await asyncio.sleep(0.05)
        assert not handler.done(), "the reader was not paused at the high-water mark"
        socket.hold.set()
        await asyncio.wait_for(handler, TIMEOUT_S)
    finally:
        socket.hold.set()
        handler.cancel()


async def test_a_joined_outbox_holds_exactly_joined_send_queue_frames_and_the_next_one_closes_it():
    class CloseRecordingSocket:
        def __init__(self) -> None:
            self.closed: list[int] = []

        async def close(self, code: int = 1000, reason: str = "") -> None:
            self.closed.append(code)

    socket = CloseRecordingSocket()
    conn = Connection(
        ws=socket,  # type: ignore[arg-type]
        session=Session(session_id="t", expected_token=None),
        send_limit=server_app.JOINED_SEND_QUEUE,
    )
    for _ in range(server_app.JOINED_SEND_QUEUE):
        server_app._send(conn, b"frame")
    assert conn.outbox.qsize() == server_app.JOINED_SEND_QUEUE
    assert not conn.overflowed
    server_app._send(conn, b"one frame too many")
    assert conn.overflowed
    await conn.closing
    assert socket.closed == [server_app.OVERFLOW_CLOSE_CODE]


# --- F70: the app is told of a joined connection's change, and the change raises the revision --------------


async def _state_event(link: Link, *, by_you: bool, revision: int | None = None) -> Envelope:
    """The next `project.state` with `by_you`, and with `revision` when one is named."""
    while True:
        event = await link.event("project.state")
        if event.result["by_you"] is by_you and (
            revision is None or event.result["session_revision"] == revision
        ):
            return event


async def test_a_joined_change_is_announced_by_you_false_to_the_app_and_true_to_its_writer(
    server_url, tmp_path, project_stores_in_tmp
):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        assert (await _state_event(app, by_you=True, revision=1)).result["session_revision"] == 1
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)

        imported = await writer.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        assert imported.type == "res", imported.error

        seen_by_app = await _state_event(app, by_you=False, revision=2)
        seen_by_writer = await _state_event(writer, by_you=True, revision=2)
        assert seen_by_app.result["project_id"] == seen_by_writer.result["project_id"]
        assert seen_by_app.result["dirty"] is True and seen_by_writer.result["dirty"] is True
    finally:
        await _close_all(stack)


async def test_a_failed_change_raises_no_revision(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        first = await _state_event(app, by_you=True, revision=1)
        assert first.result["session_revision"] == 1

        failed = await app.call("alignment.update", {"alignment_id": "no-such-alignment", "name": "x"})
        assert failed.type == "err"

        assert (await app.call("project.new", {"crs": "EPSG:5514"})).type == "res"
        # The next event is the one of the change that completed: a new project, the second revision. A failed
        # request that raised a revision would have sent an event first, for the old project.
        after = await _state_event(app, by_you=True)
        assert after.result["project_id"] != first.result["project_id"]
        assert after.result["session_revision"] == 2
    finally:
        await _close_all(stack)


# --- F70, fix round: a joined open or new is refused over unsaved work; a change reaches each member once ---

UNSAVED_REFUSAL = "the app's project has unsaved changes; save it in the app, then ask again"


def _import_request(request_id: str) -> bytes:
    return _req(request_id, "import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})


async def _joined_changes(link: Link) -> list[Envelope]:
    """The `project.state` events `link` has read. A ping reads every event queued before it."""
    await link.call("session.ping", {})
    return [envelope for envelope in link.events if envelope.method == "project.state"]


async def test_a_joined_open_is_refused_while_the_app_project_has_unsaved_changes(server_url, tmp_path):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        target = tmp_path / "kept.coypub"
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"
        assert (await app.call("project.save", {"path": str(target)})).type == "res"
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"
        before = (await app.call("project.get")).result
        assert before["dirty"] is True
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        app.events.clear()
        writer.events.clear()

        refused = await writer.call("project.open", {"path": str(target)})

        assert _code(refused) == ErrorCode.BUSY.value
        assert refused.error.message == UNSAVED_REFUSAL
        assert (await app.call("project.get")).result == before  # the project is as it was
        assert await _joined_changes(app) == []  # a refusal sends no `project.state`, to either member
        assert await _joined_changes(writer) == []
    finally:
        await _close_all(stack)


async def test_a_joined_new_is_refused_while_the_app_project_has_unsaved_changes(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"
        before = (await app.call("project.get")).result
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)

        refused = await writer.call("project.new", {"crs": "EPSG:32633"})

        assert _code(refused) == ErrorCode.BUSY.value
        assert (await app.call("project.get")).result == before
    finally:
        await _close_all(stack)


async def test_a_joined_open_over_a_clean_project_goes_ahead_and_the_app_is_told_by_you_false(
    server_url, tmp_path
):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        target = tmp_path / "other.coypub"
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"
        assert (await app.call("project.save", {"path": str(target)})).type == "res"
        replaced = await app.call("project.new", {"crs": "EPSG:5514"})
        assert replaced.type == "res" and (await app.call("project.get")).result["dirty"] is False
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)

        opened = await writer.call("project.open", {"path": str(target)})

        assert opened.type == "res", opened.error
        seen_by_app = await _state_event(app, by_you=False)
        seen_by_writer = await _state_event(writer, by_you=True)
        assert (
            seen_by_app.result["project_id"] == opened.result["project_id"] != replaced.result["project_id"]
        )
        assert seen_by_app.result["dirty"] is False
        assert seen_by_writer.result["project_id"] == opened.result["project_id"]
    finally:
        await _close_all(stack)


async def test_a_joined_open_queued_behind_the_apps_write_that_dirties_the_project_is_refused_at_its_turn(
    server_url, tmp_path, monkeypatch
):
    order: list[str] = []
    real_import = handlers.DISPATCH["import.landxml"]

    async def slow_import(session, params):
        order.append("import")
        await asyncio.sleep(0.3)
        outcome = real_import(session, params)
        return await outcome if inspect.isawaitable(outcome) else outcome

    monkeypatch.setitem(handlers.DISPATCH, "import.landxml", slow_import)
    stack: list = []
    try:
        app = await _app(server_url, stack)
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        await app.ws.send(_import_request("imp"))
        await _until(lambda: order == ["import"])
        # clean on arrival, dirty at its turn: a check made on arrival would let it reach the handler
        await writer.ws.send(_req("open", "project.open", {"path": str(tmp_path / "never.coypub")}))

        refused = await writer.reply("open")

        assert _code(refused) == ErrorCode.BUSY.value
        assert (await app.reply("imp")).type == "res"
        assert (await app.call("project.get")).result["dirty"] is True
    finally:
        await _close_all(stack)


async def test_a_failed_import_that_changed_a_dirty_project_tells_the_app(server_url, monkeypatch):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"
        assert (await _state_event(app, by_you=True, revision=2)).result["dirty"] is True
        real_import = handlers.DISPATCH["import.landxml"]

        async def partial_import(session, params):
            outcome = real_import(session, params)
            if inspect.isawaitable(outcome):
                await outcome
            raise handlers.ProtocolError(ErrorCode.BAD_PARAMS, "the import stopped after its change")

        monkeypatch.setitem(handlers.DISPATCH, "import.landxml", partial_import)
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)

        failed = await writer.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})

        assert _code(failed) == ErrorCode.BAD_PARAMS.value
        seen_by_app = await _state_event(app, by_you=False, revision=3)
        assert seen_by_app.result["dirty"] is True
    finally:
        await _close_all(stack)


async def test_a_failure_with_no_change_into_a_dirty_project_raises_no_revision(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"
        first = await _state_event(app, by_you=True, revision=2)
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)

        failed = await writer.call("alignment.update", {"alignment_id": "no-such-alignment", "name": "x"})
        assert failed.type == "err"

        assert (await app.call("project.new", {"crs": "EPSG:5514"})).type == "res"
        after = await _state_event(app, by_you=True)
        assert after.result["project_id"] != first.result["project_id"]
        assert after.result["session_revision"] == 3
    finally:
        await _close_all(stack)


async def test_an_app_change_is_announced_by_you_false_to_a_joined_connection(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"

        seen_by_writer = await _state_event(writer, by_you=False, revision=2)
        assert seen_by_writer.result["dirty"] is True
    finally:
        await _close_all(stack)


async def test_each_change_reaches_each_member_exactly_once(server_url, tmp_path):
    stack: list = []
    try:
        app = await _app(server_url, stack)  # revision 1
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"
        assert (await writer.call("project.save", {"path": str(tmp_path / "once.coypub")})).type == "res"
        assert (await app.call("project.new", {"crs": "EPSG:5514"})).type == "res"

        app_changes = await _joined_changes(app)
        writer_changes = await _joined_changes(writer)

        # the app's changes are its `by_you` copies, and the writer's save is the app's `by_you` false copy
        assert [(e.result["session_revision"], e.result["by_you"]) for e in app_changes] == [
            (1, True),
            (2, True),
            (3, False),
            (4, True),
        ]
        assert [(e.result["session_revision"], e.result["by_you"]) for e in writer_changes] == [
            (2, False),
            (3, True),
            (4, False),
        ]
    finally:
        await _close_all(stack)


async def test_a_document_change_is_own_only_in_the_copy_of_the_connection_that_made_it(server_url, tmp_path):
    """T-166 B1, decision 1: `own` is true in the requester's copy and false in every other member's copy."""
    stack: list = []
    try:
        app = await _app(server_url, stack)
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        imported = await writer.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        assert imported.type == "res", imported.error
        await app.call("session.ping", {})
        await writer.call("session.ping", {})
        app_copies = [e for e in app.events if e.method == "document.changed"]
        writer_copies = [e for e in writer.events if e.method == "document.changed"]
        assert [e.result["own"] for e in writer_copies] == [True]
        assert [e.result["own"] for e in app_copies] == [False]
    finally:
        await _close_all(stack)


# --- F72: the epoch rises on a completed open or new, and on nothing else ---------------------------------


async def _epoch_of(link: Link) -> int:
    reply = await link.call("project.get")
    assert reply.type == "res", reply.error
    return reply.result["epoch"]


async def test_the_epoch_rises_on_a_completed_new_and_open_and_on_nothing_else(server_url, tmp_path):
    target = tmp_path / "epoch.coypub"
    stack: list = []
    try:
        app = await _app(server_url, stack)  # project.new: the first epoch
        assert await _epoch_of(app) == 1
        assert (await _state_event(app, by_you=True)).result["epoch"] == 1

        saved = await app.call("project.save", {"path": str(target)})
        assert saved.type == "res" and saved.result["epoch"] == 1
        assert await _epoch_of(app) == 1

        imported = await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        assert imported.type == "res", imported.error
        assert await _epoch_of(app) == 1

        not_a_project = tmp_path / "not-a-project.coypub"
        not_a_project.write_bytes(b"not a SQLite file")
        refused = await app.call("project.open", {"path": str(not_a_project)})
        assert refused.type == "err"
        missing = await app.call("project.open", {"path": str(tmp_path / "missing.coypub")})
        assert missing.type == "err"
        assert await _epoch_of(app) == 1

        bad_new = await app.call("project.new", {"crs": 5})
        assert bad_new.type == "err"
        assert await _epoch_of(app) == 1

        opened = await app.call("project.open", {"path": str(target)})
        assert opened.type == "res" and opened.result["epoch"] == 2
        assert await _epoch_of(app) == 2
        announced = await _state_event(app, by_you=True, revision=4)
        assert announced.result["epoch"] == 2 and announced.result["path"] == str(target)
    finally:
        await _close_all(stack)


async def test_a_joined_new_raises_the_epoch_and_the_app_is_told_by_you_false(server_url):
    stack: list = []
    try:
        app = await _app(server_url, stack)  # epoch 1
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        created = await writer.call("project.new", {"crs": "EPSG:5514"})
        assert created.type == "res", created.error
        assert created.result["epoch"] == 2
        seen_by_app = await _state_event(app, by_you=False)
        assert seen_by_app.result["epoch"] == 2
        assert seen_by_app.result["project_id"] == created.result["project_id"]
    finally:
        await _close_all(stack)


async def test_a_joined_open_of_the_same_project_raises_the_epoch_and_the_app_is_told(server_url, tmp_path):
    target = tmp_path / "same-project.coypub"
    stack: list = []
    try:
        app = await _app(server_url, stack)  # epoch 1
        # the app's project is clean after the save, so the joined open may go ahead
        assert (await app.call("project.save", {"path": str(target)})).type == "res"
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)

        opened = await writer.call("project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert opened.result["epoch"] == 2

        seen_by_app = await _state_event(app, by_you=False)
        assert seen_by_app.result["epoch"] == 2
        assert seen_by_app.result["project_id"] == opened.result["project_id"]
        assert seen_by_app.result["path"] == str(target)
        seen_by_writer = await _state_event(writer, by_you=True)
        assert seen_by_writer.result["epoch"] == 2
    finally:
        await _close_all(stack)


async def test_a_refused_joined_open_raises_no_epoch(server_url, tmp_path):
    target = tmp_path / "refused.coypub"
    stack: list = []
    try:
        app = await _app(server_url, stack)  # epoch 1
        assert (await app.call("project.save", {"path": str(target)})).type == "res"
        assert (
            await app.call("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        ).type == "res"  # the app's project is unsaved now
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)

        refused = await writer.call("project.open", {"path": str(target)})
        assert _code(refused) == ErrorCode.BUSY.value
        assert await _epoch_of(app) == 1
    finally:
        await _close_all(stack)


async def test_a_joined_save_to_a_new_path_keeps_the_epoch_and_the_app_is_told_at_it(server_url, tmp_path):
    target = tmp_path / "joined-save.coypub"
    stack: list = []
    try:
        app = await _app(server_url, stack)  # epoch 1
        writer = await _connect(server_url, {"join": "app", "scope": "full"}, stack)
        saved = await writer.call("project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        assert saved.result["epoch"] == 1
        seen_by_app = await _state_event(app, by_you=False)
        assert seen_by_app.result["epoch"] == 1
        assert seen_by_app.result["path"] == str(target)
    finally:
        await _close_all(stack)
