"""T-146, Part A: `coypu-builder-mcp`, the MCP server that is a client of the IPC protocol (ADR 0010).

The tests run the server in process, with the SDK's in-process client, against a backend the test spawns
itself or serves in process. Discovery records live in a temporary runtime directory, so the user's running
backend is never attached to. They skip when the `mcp` extra is not installed.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

mcp = pytest.importorskip("mcp")
jsonschema = pytest.importorskip("jsonschema")

from mcp.shared.exceptions import MCPError  # noqa: E402
from websockets.asyncio.client import ClientConnection  # noqa: E402
from websockets.asyncio.client import connect as ws_connect  # noqa: E402

from coypu_kernel import __version__  # noqa: E402
from coypu_mcp import launcher, link, server, tools  # noqa: E402
from coypu_mcp.link import (  # noqa: E402
    REDACTOR,
    BackendError,
    BackendSession,
    LinkOptions,
    Mode,
    RedactingFilter,
    Reply,
)
from coypu_protocol import PROTOCOL_VERSION, discovery  # noqa: E402
from coypu_protocol.codec import decode_frame, encode_frame, pack_blobs  # noqa: E402
from coypu_protocol.discovery import DiscoveryRecord  # noqa: E402
from coypu_protocol.messages import METHODS, BlobRef, Envelope, Stability  # noqa: E402
from coypu_server.app import serve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
KRALUPY_COYPU = FIXTURES / "kralupy" / "kralupy_neratovice_092.coypu"
CRS = "EPSG:5514"

READ_NAMES = [
    "project_get",
    "source_list",
    "source_get",
    "run_list",
    "run_get",
    "alignment_ground_profile",
    "catalogue_vehicles",
    "crs_search",
    "import_formats",
    "import_inspect",
    "plugins_list",
    "view_screenshot",
    "project_open",
    "project_new",
]
WRITE_NAMES = [
    "project_save",
    "import_run",
    "import_landxml",
    "import_coypu",
    "source_update",
    "source_remove",
    "alignment_update",
    "alignment_envelope",
    "trainset_create",
]
NOT_EXPOSED = {
    "terrain.tiles",
    "terrain.tile",
    "imagery.tiles",
    "imagery.tile",
    "alignment.frame_table",
    "alignment.track_mesh",
}
RUN_GET_BLOBS = {"station", "speed", "accel", "f_traction", "f_braking", "f_resistance", "cant_deficiency"}


def _options(mode: Mode = Mode.SPAWN, scope: str = "read") -> LinkOptions:
    return LinkOptions(mode=mode, startup_timeout_s=60, request_timeout_s=120, stop_grace_s=10, scope=scope)


@pytest.fixture
def runtime_root(tmp_path, monkeypatch) -> Path:
    """The per-user runtime directory is a temporary one; spawned backends inherit the environment."""
    monkeypatch.delenv("COYPU_BUILDER_HOME", raising=False)
    for name in ("LOCALAPPDATA", "XDG_RUNTIME_DIR", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    return tmp_path


@pytest.fixture
def secrets_reset(monkeypatch) -> None:
    monkeypatch.setattr(REDACTOR, "_secrets", set())


@pytest.fixture
def sent(monkeypatch) -> list[str]:
    """The method of every protocol request the server sends to a backend, in order."""
    calls: list[str] = []
    original = link.BackendLink.request

    async def counting(self, method, params=None):
        calls.append(method)
        return await original(self, method, params)

    monkeypatch.setattr(link.BackendLink, "request", counting)
    return calls


@pytest.fixture
def restore_root_logging():
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


@asynccontextmanager
async def mcp_client(
    *, allow_writes: bool = False, mode: Mode = Mode.SPAWN
) -> AsyncIterator[tuple[mcp.Client, BackendSession]]:
    session = BackendSession(_options(mode, scope="full" if allow_writes else "read"))
    app = server.build_server(allow_writes=allow_writes, session=session)
    async with mcp.Client(app, raise_exceptions=True) as client:
        yield client, session


async def call(client: mcp.Client, name: str, arguments: dict[str, Any] | None = None):
    return await client.call_tool(name, arguments or {})


def text_of(result) -> str:
    return "".join(block.text for block in result.content if block.type == "text")


def body_of(result) -> dict[str, Any]:
    return json.loads(text_of(result))


async def new_project(session: BackendSession) -> dict[str, Any]:
    reply = await session.request("project.new", {"crs": CRS})
    return reply.result


def _record(pid: int, port: int) -> DiscoveryRecord:
    return DiscoveryRecord(
        port=port,
        pid=pid,
        protocol=str(PROTOCOL_VERSION),
        backend_version=__version__,
        token=secrets.token_urlsafe(32),
        started_at=datetime.now(UTC).isoformat(),
    )


def _dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def _closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _leaks(secret: str, text: str) -> bool:
    """True when any 12-character piece of `secret` appears in `text` (a substring of the token leaks too)."""
    window = 12
    return any(secret[i : i + window] in text for i in range(max(1, len(secret) - window + 1)))


# --- acceptance 1: tools listed --------------------------------------------------------------------


async def test_without_writes_the_list_is_exactly_the_read_table(runtime_root):
    async with mcp_client(allow_writes=False) as (client, _session):
        listed = await client.list_tools()
    names = [tool.name for tool in listed.tools]
    assert names == [spec.tool for spec in tools.READ_TOOLS]  # T-232: generated from the registry
    assert set(READ_NAMES) <= set(names)
    for tool in listed.tools:
        assert tool.annotations.read_only_hint is True, tool.name
        # project_open may fetch the project's online sources again, so it is open-world.
        assert tool.annotations.open_world_hint is (tool.name == "project_open"), tool.name
    project_get = next(tool for tool in listed.tools if tool.name == "project_get")
    assert project_get.input_schema == {"type": "object", "properties": {}}
    run_get = next(tool for tool in listed.tools if tool.name == "run_get")
    assert run_get.input_schema["required"] == ["run_id"]
    assert set(run_get.input_schema["properties"]) == {"run_id", "dt"}


async def test_with_writes_both_tables_are_listed_with_their_annotations(runtime_root):
    async with mcp_client(allow_writes=True) as (client, _session):
        listed = await client.list_tools()
    names = [tool.name for tool in listed.tools]
    assert names == [spec.tool for spec in tools.READ_TOOLS + tools.WRITE_TOOLS]
    assert set(READ_NAMES + WRITE_NAMES) <= set(names)
    by_name = {tool.name: tool for tool in listed.tools}
    for spec in tools.WRITE_TOOLS:
        assert by_name[spec.tool].annotations.read_only_hint is False, spec.tool
    assert by_name["source_remove"].annotations.destructive_hint is True
    for spec in tools.WRITE_TOOLS:
        if spec.tool not in tools.DESTRUCTIVE_WRITES:
            assert by_name[spec.tool].annotations.destructive_hint is not True, spec.tool


async def test_every_schema_is_valid_json_schema_and_has_no_reference(runtime_root):
    async with mcp_client(allow_writes=True) as (client, _session):
        listed = await client.list_tools()
    for tool in listed.tools:
        jsonschema.Draft202012Validator.check_schema(tool.input_schema)
        assert "$ref" not in json.dumps(tool.input_schema), tool.name
        assert "$defs" not in json.dumps(tool.input_schema), tool.name


def test_the_table_maps_to_the_protocol_and_says_when_a_method_is_experimental():
    by_method = {spec.name: spec for spec in METHODS}
    exposed = [spec.method for spec in tools.ALL_TOOLS]
    assert len(set(exposed)) == len(exposed)
    assert not set(exposed) & NOT_EXPOSED
    assert not {name for name in exposed if name.startswith("session.")}
    for spec in tools.ALL_TOOLS:
        assert spec.method in by_method, spec.tool
        assert spec.tool == spec.method.replace(".", "_") or spec.tool in tools.IMAGE_TOOLS, spec.tool
        assert by_method[spec.method].stability is Stability.EXPERIMENTAL, spec.tool
        assert spec.summary.endswith(tools.EXPERIMENTAL_SUFFIX), spec.tool
    assert set(READ_NAMES) <= {spec.tool for spec in tools.READ_TOOLS}
    assert set(WRITE_NAMES) <= {spec.tool for spec in tools.WRITE_TOOLS}
    assert all(spec.writes for spec in tools.WRITE_TOOLS)
    assert not any(spec.writes for spec in tools.READ_TOOLS)


# --- acceptance 2: reads ---------------------------------------------------------------------------


async def test_project_get_returns_the_project(runtime_root):
    async with mcp_client() as (client, session):
        created = await new_project(session)
        result = await call(client, "project_get")
    assert result.is_error is False
    body = body_of(result)
    assert body["project_id"] == created["project_id"]
    assert body["crs"] == CRS
    assert "blobs_omitted" not in body


async def test_project_open_works_without_the_flag_and_only_replaces_the_private_project(runtime_root, sent):
    async with mcp_client() as (client, session):
        created = await new_project(session)
        saved = runtime_root / "saved-project.coypub"
        await session.request("project.save", {"path": str(saved)})
        await new_project(session)
        before = len(sent)
        opened = await call(client, "project_open", {"path": str(saved)})
        assert len(sent) == before + 1
        listed = await call(client, "project_get")
    assert opened.is_error is False
    assert listed.is_error is False
    assert body_of(listed)["project_id"] == created["project_id"]


async def test_an_assistant_open_asks_for_read_only_and_takes_no_lock(runtime_root, monkeypatch):
    """ADR 0014 section 3: an assistant's open reads the file and takes no lock, so it never blocks the app.
    The server's own `project.open` request must say `read_only` true, and no lock file may appear beside
    the file."""
    requests: list[tuple[str, dict[str, Any]]] = []
    original = link.BackendLink.request

    async def recording(self, method, params=None):
        requests.append((method, dict(params or {})))
        return await original(self, method, params)

    monkeypatch.setattr(link.BackendLink, "request", recording)
    async with mcp_client() as (client, session):
        await new_project(session)
        saved = runtime_root / "saved-project.coypub"
        await session.request("project.save", {"path": str(saved)})
        await new_project(session)
        opened = await call(client, "project_open", {"path": str(saved)})
    assert opened.is_error is False
    (params,) = [sent_params for method, sent_params in requests if method == "project.open"]
    assert params["read_only"] is True
    assert not (runtime_root / "saved-project.coypub.lock").exists()


async def test_source_get_with_an_unknown_id_is_not_found(runtime_root):
    async with mcp_client() as (client, session):
        await new_project(session)
        result = await call(client, "source_get", {"source_id": "no-such-source"})
    assert result.is_error is True
    assert text_of(result).startswith("E_NOT_FOUND")


async def test_run_get_lists_its_blobs_and_sends_no_arrays(runtime_root):
    async with mcp_client() as (client, session):
        await new_project(session)
        await session.request("import.coypu", {"path": str(KRALUPY_COYPU)})
        runs = body_of(await call(client, "run_list"))["runs"]
        assert runs
        result = await call(client, "run_get", {"run_id": runs[0]["run_id"]})
    assert result.is_error is False
    body = body_of(result)
    listed = body["blobs_omitted"]
    assert {entry["name"] for entry in listed} == RUN_GET_BLOBS
    for entry in listed:
        assert set(entry) == {"name", "dtype", "shape", "bytes"}
        assert entry["bytes"] > 0
    assert "stops" in body
    assert not any(name in body for name in RUN_GET_BLOBS)


async def test_ground_profile_lists_its_arrays_and_returns_its_scalars(runtime_root):
    async with mcp_client() as (client, session):
        await new_project(session)
        imported = await session.request("import.landxml", {"path": str(KRALUPY_XML), "crs": CRS})
        alignment_id = imported.result["alignments"][0]["alignment_id"]
        result = await call(client, "alignment_ground_profile", {"alignment_id": alignment_id})
    assert result.is_error is False
    body = body_of(result)
    assert body["alignment_id"] == alignment_id
    assert isinstance(body["cut_volume_m3"], float)
    assert body["blobs_omitted"]
    assert all(not (isinstance(value, list) and len(value) > 50) for value in body.values())


async def test_an_unknown_tool_is_an_error_result(runtime_root):
    async with mcp_client() as (client, _session):
        result = await call(client, "no_such_tool")
    assert result.is_error is True
    assert "no_such_tool" in text_of(result)


# --- acceptance 3: validation before the backend ---------------------------------------------------


async def test_a_wrong_type_is_refused_before_the_backend_is_called(runtime_root, sent):
    async with mcp_client() as (client, session):
        await new_project(session)
        before = len(sent)
        result = await call(client, "run_get", {"run_id": 5})
        assert len(sent) == before
    assert result.is_error is True
    assert "run_id" in text_of(result)


async def test_a_missing_required_argument_is_refused_before_the_backend_is_called(runtime_root, sent):
    async with mcp_client() as (client, session):
        await new_project(session)
        before = len(sent)
        result = await call(client, "source_get", {})
        assert len(sent) == before
    assert result.is_error is True
    assert "source_id" in text_of(result)


def test_the_validator_names_each_field_and_accepts_a_valid_call():
    schema = tools.params_schema("run.get")
    assert tools.argument_problem(schema, {"run_id": "r1", "dt": 0.1}) is None
    problem = tools.argument_problem(schema, {"run_id": 5, "dt": "fast"})
    assert problem is not None
    assert "run_id" in problem
    assert "dt" in problem
    assert "run_id" in tools.argument_problem(schema, {})


# --- acceptance 4: writes gated --------------------------------------------------------------------


async def test_a_write_tool_without_the_flag_is_refused_and_the_backend_gets_nothing(runtime_root, sent):
    async with mcp_client(allow_writes=False) as (client, session):
        await new_project(session)
        before = len(sent)
        result = await call(client, "source_update", {"source_id": "x", "name": "y"})
        assert len(sent) == before
    assert result.is_error is True
    assert "--allow-writes" in text_of(result)


async def test_with_the_flag_a_synthetic_source_is_renamed_and_listed(runtime_root):
    pytest.importorskip("laspy")  # the LAS writer needs the gis extra
    from fixtures.synthetic.project_wire import LAS_BOX, _write_las
    from fixtures.synthetic.terrain import sample_irregular

    las = _write_las(runtime_root / "synthetic.las", sample_irregular(LAS_BOX, 8.0, seed=3))
    async with mcp_client(allow_writes=True) as (client, session):
        await new_project(session)
        imported = await session.request(
            "import.run",
            {
                "paths": [str(las)],
                "kind": "terrain",
                "settings": {"horizontal_crs": CRS},
                "name": "Synthetic",
            },
        )
        source_id = imported.result["source_id"]
        renamed = await call(client, "source_update", {"source_id": source_id, "name": "Renamed synthetic"})
        assert renamed.is_error is False
        listed = await call(client, "source_list")
    names = {source["id"]: source["name"] for source in body_of(listed)["sources"]}
    assert names[source_id] == "Renamed synthetic"


# --- acceptance 5: resources -----------------------------------------------------------------------


async def test_the_three_resources_list_and_read_as_json(runtime_root):
    async with mcp_client() as (client, session):
        await new_project(session)
        listed = await client.list_resources()
        assert [resource.uri for resource in listed.resources][:3] == [
            "coypu://project",
            "coypu://alignments",
            "coypu://sources",
        ]
        project = await client.read_resource("coypu://project")
        alignments = await client.read_resource("coypu://alignments")
        sources = await client.read_resource("coypu://sources")
    for result in (project, alignments, sources):
        content = result.contents[0]
        assert content.mime_type == "application/json"
        json.loads(content.text)
    assert json.loads(project.contents[0].text)["crs"] == CRS
    assert json.loads(alignments.contents[0].text) == []
    assert json.loads(sources.contents[0].text)["sources"] == []


async def test_an_unknown_resource_is_an_error(runtime_root):
    async with mcp_client() as (client, _session):
        with pytest.raises(MCPError):
            await client.read_resource("coypu://no-such-resource")


# --- acceptance 6: attach and spawn ----------------------------------------------------------------


async def test_attach_reads_the_discovery_record_and_connects_with_its_token(runtime_root):
    token = secrets.token_urlsafe(32)
    srv = await serve(host="127.0.0.1", port=0, token=token)
    try:
        port = srv.sockets[0].getsockname()[1]
        discovery.write_record(
            DiscoveryRecord(
                port=port,
                pid=os.getpid(),
                protocol=str(PROTOCOL_VERSION),
                backend_version=__version__,
                token=token,
                started_at=datetime.now(UTC).isoformat(),
            )
        )
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            created = await new_project(session)
            assert session.owner == "attached"
            assert session.spawned_pid() is None
            result = await call(client, "project_get")
        # no app is open, so the attached backend gives a private session, and the first result says so
        text = text_of(result)
        assert text.startswith(link.FALLBACK_NOTICE + "\n")
        assert json.loads(text[len(link.FALLBACK_NOTICE) + 1 :])["project_id"] == created["project_id"]
    finally:
        srv.close()
        await srv.wait_closed()
        discovery.remove_record(os.getpid())


async def test_a_record_naming_a_dead_pid_falls_back_to_spawning(runtime_root):
    discovery.write_record(_record(_dead_pid(), port=_closed_port()))
    async with mcp_client(mode=Mode.AUTO) as (_client, session):
        await new_project(session)
        assert session.owner == "spawned"
        pid = session.spawned_pid()
    assert pid is not None
    assert not discovery.pid_alive(pid)


async def test_a_record_naming_a_dead_port_falls_back_to_spawning(runtime_root):
    discovery.write_record(_record(os.getpid(), port=_closed_port()))
    async with mcp_client(mode=Mode.AUTO) as (_client, session):
        await new_project(session)
        assert session.owner == "spawned"
        pid = session.spawned_pid()
    assert pid is not None
    assert not discovery.pid_alive(pid)


def test_attach_without_a_record_fails_with_a_clear_message(runtime_root, capsys, restore_root_logging):
    assert server.main(["--attach"]) == 2
    err = capsys.readouterr().err
    assert "no running backend" in err
    assert "--attach" in err


async def test_attach_mode_refuses_a_request_when_nothing_answers(runtime_root):
    discovery.write_record(_record(os.getpid(), port=_closed_port()))
    async with mcp_client(mode=Mode.ATTACH) as (client, _session):
        result = await call(client, "project_get")
    assert result.is_error is True
    assert "no running backend" in text_of(result)


def test_attach_and_spawn_together_are_refused():
    with pytest.raises(SystemExit):
        server.build_parser().parse_args(["--attach", "--spawn"])


async def test_a_spawned_backend_is_gone_after_the_server_stops(runtime_root):
    async with mcp_client(mode=Mode.SPAWN) as (client, session):
        await new_project(session)
        pid = session.spawned_pid()
        assert pid is not None
        assert discovery.pid_alive(pid)
    assert not discovery.pid_alive(pid)


async def test_the_spawn_command_line_holds_no_token(runtime_root, monkeypatch):
    seen: list[tuple[str, ...]] = []
    original = link.asyncio.create_subprocess_exec

    async def recording(*args, **kwargs):
        seen.append(tuple(args))
        return await original(*args, **kwargs)

    monkeypatch.setattr(link.asyncio, "create_subprocess_exec", recording)
    async with mcp_client(mode=Mode.SPAWN) as (client, session):
        await new_project(session)
    assert seen == [link._spawn_command()]
    assert seen[0][-2:] == ("--exit-with-parent", str(os.getpid()))
    assert seen[0][1:3] == ("-P", "-m")  # the working directory stays off sys.path
    assert "--token" not in seen[0]


# --- acceptance 7: the token never leaks -----------------------------------------------------------


async def test_the_token_never_reaches_stderr_a_tool_result_or_a_resource(runtime_root, capfd, secrets_reset):
    texts: list[str] = []
    async with mcp_client(allow_writes=False) as (client, session):
        await new_project(session)
        spawned = session.spawned_pid()
        token = next(record.token for record in discovery.live_records() if record.pid == spawned)
        assert len(token) >= 43
        for name, arguments in (
            ("project_get", {}),
            ("source_get", {"source_id": "nope"}),
            ("source_update", {"source_id": "nope", "name": "x"}),
            ("run_get", {"run_id": 3}),
            ("catalogue_vehicles", {}),
        ):
            texts.append(text_of(await call(client, name, arguments)))
        for uri in ("coypu://project", "coypu://alignments", "coypu://sources"):
            texts.append((await client.read_resource(uri)).contents[0].text)
        texts.append(json.dumps([tool.name for tool in (await client.list_tools()).tools]))
    captured = capfd.readouterr()
    leaked = [_leaks(token, text) for text in [*texts, captured.out, captured.err]]
    assert not any(leaked)


async def test_a_backend_error_that_echoes_the_token_is_redacted(runtime_root, secrets_reset, monkeypatch):
    token = secrets.token_urlsafe(32)
    REDACTOR.add(token)

    async def echoing(self, method, params=None):
        raise BackendError(f"E_INTERNAL: the backend repeated {token}")

    monkeypatch.setattr(BackendSession, "request", echoing)
    async with mcp_client() as (client, session):
        result = await call(client, "project_get")
    assert result.is_error is True
    assert not _leaks(token, text_of(result))
    assert "E_INTERNAL" in text_of(result)


def test_the_redactor_replaces_every_secret_it_was_given():
    redactor = link.Redactor()
    first, second = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    redactor.add(first)
    redactor.add(second)
    text = f"a {first} b {second} c"
    assert first not in redactor.apply(text)
    assert second not in redactor.apply(text)
    assert redactor.apply("nothing secret") == "nothing secret"


def test_a_log_record_carrying_the_token_is_redacted(secrets_reset):
    token = secrets.token_urlsafe(32)
    REDACTOR.add(token)
    record = logging.LogRecord("coypu_mcp", logging.INFO, __file__, 1, "token is %s", (token,), None)
    assert RedactingFilter().filter(record) is True
    assert token not in record.getMessage()


# --- acceptance 8: the size cap --------------------------------------------------------------------


def test_cut_text_keeps_the_limit_and_says_how_much_it_left_out():
    text = "x" * (tools.RESULT_LIMIT + 5000)
    cut = tools.cut_text(text, "the `limit` argument")
    body, _, final = cut.partition("\n[cut: ")
    assert len(body) == tools.RESULT_LIMIT
    assert "5000 characters left out" in final
    assert "the `limit` argument" in final
    assert tools.cut_text("short", None) == "short"


async def test_a_tool_result_over_the_limit_is_cut_and_says_so(runtime_root, monkeypatch):
    huge = {"payload": "y" * (tools.RESULT_LIMIT + 1000)}

    async def big(self, method, params=None):
        return link.Reply(result=huge, blobs=())

    monkeypatch.setattr(BackendSession, "request", big)
    async with mcp_client() as (client, _session):
        result = await call(client, "project_get")
    text = text_of(result)
    assert result.is_error is False
    assert "characters left out; no argument narrows this result]" in text
    assert len(text.partition("\n[cut: ")[0]) == tools.RESULT_LIMIT


# --- acceptance 9: the docs ------------------------------------------------------------------------


def _mcp_doc() -> str:
    return (REPO_ROOT / "docs" / "mcp.md").read_text(encoding="utf-8")


def _json_blocks(text: str) -> list[str]:
    return re.findall(r"```json\n(.*?)```", text, flags=re.DOTALL)


def _sections(text: str) -> dict[str, str]:
    parts = re.split(r"^### ", text, flags=re.MULTILINE)
    return {part.splitlines()[0].strip(): part for part in parts[1:]}


def _server_entries(section: str) -> list[dict[str, Any]]:
    entries = []
    for block in _json_blocks(section):
        data = json.loads(block)
        entries.extend(data["mcpServers"].values())
    return entries


@pytest.mark.parametrize("heading", ["Claude Desktop", "Claude Code", "Google Antigravity"])
def test_each_client_section_has_a_working_mcpservers_entry(heading):
    sections = _sections(_mcp_doc())
    section = next(text for title, text in sections.items() if title.startswith(heading))
    entries = _server_entries(section)
    assert entries, heading
    for entry in entries:
        assert isinstance(entry["command"], str) and entry["command"]
        assert isinstance(entry["args"], list)
        assert all(isinstance(arg, str) for arg in entry["args"])
        assert "coypu-builder-mcp" in entry["args"]


def test_the_docs_give_a_claude_code_command_of_the_right_shape():
    commands = re.findall(r"^claude mcp add .*$", _mcp_doc(), flags=re.MULTILINE)
    assert commands
    for command in commands:
        assert re.fullmatch(r"claude mcp add --scope user \S+ -- \S.*", command), command
        assert "coypu-builder-mcp" in command


def test_every_client_entry_runs_the_frozen_lock_with_both_extras():
    sections = _sections(_mcp_doc())
    for heading in ("Claude Desktop", "Claude Code", "Google Antigravity"):
        section = next(text for title, text in sections.items() if title.startswith(heading))
        for entry in _server_entries(section):
            args = entry["args"]
            assert args[:2] == ["run", "--frozen"], heading
            assert [args[i + 1] for i, arg in enumerate(args) if arg == "--extra"] == ["gis", "mcp"], heading
    commands = re.findall(r"^claude mcp add .*$", _mcp_doc(), flags=re.MULTILINE)
    for command in commands:
        assert "uv run --frozen" in command and "--extra gis --extra mcp" in command, command


def test_the_docs_name_all_three_clients_the_writes_opt_in_and_the_visibility():
    text = _mcp_doc()
    for heading in ("Claude Desktop", "Claude Code", "Antigravity"):
        assert heading in text
    assert "--allow-writes" in text
    assert "--attach" in text and "--spawn" in text
    assert "project" in text.lower() and "data summar" in text.lower()


def test_the_docs_hold_no_local_path_and_no_drive_letter():
    text = _mcp_doc()
    assert not re.search(r"\b[A-Za-z]:[\\/]", text)
    assert not re.search(r"(?<![\w<])/(?:home|Users|mnt|srv)/", text)
    assert "<path to COYPU_Builder>" in text


def test_the_claude_code_section_also_has_its_command_line():
    sections = _sections(_mcp_doc())
    section = next(text for title, text in sections.items() if title.startswith("Claude Code"))
    pattern = r"^claude mcp add --scope user \S+ -- \S.*coypu-builder-mcp"
    assert re.search(pattern, section, flags=re.MULTILINE)


def test_the_docs_describe_the_experimental_tier_and_the_token():
    text = _mcp_doc()
    assert "experimental" in text.lower()
    assert "token" in text.lower()


# --- the tool table against the server's own configuration -----------------------------------------


def test_the_console_script_is_the_launcher_of_the_server():
    import tomllib

    data = tomllib.loads((BACKEND_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["scripts"]["coypu-builder-mcp"] == "coypu_builder.mcp_launcher:main"
    assert "mcp" in data["project"]["optional-dependencies"]
    from coypu_builder import mcp_launcher

    assert mcp_launcher.main.__module__ == "coypu_builder.mcp_launcher"


def test_main_with_an_unknown_option_is_refused():
    with pytest.raises(SystemExit):
        server.main(["--no-such-option"])


# --- the terminate signal --------------------------------------------------------------------------------


def _server_command() -> list[str]:
    script = Path(sys.executable).with_name(
        "coypu-builder-mcp.exe" if os.name == "nt" else "coypu-builder-mcp"
    )
    if script.exists():
        return [str(script), "--spawn"]
    return [sys.executable, "-m", "coypu_mcp.server", "--spawn"]


def _send_line(proc: subprocess.Popen, message: dict[str, Any]) -> None:
    proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
    proc.stdin.flush()


def _read_line(proc: subprocess.Popen) -> dict[str, Any]:
    return json.loads(proc.stdout.readline().decode("utf-8"))


def _gone_within(pid: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not discovery.pid_alive(pid):
            return True
        time.sleep(0.1)
    return not discovery.pid_alive(pid)


def test_the_terminate_signal_stops_a_spawned_server_and_its_backend(runtime_root):
    creation = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    proc = subprocess.Popen(
        _server_command(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=creation,
    )
    guard = threading.Timer(180, proc.kill)
    guard.start()
    backend: int | None = None
    try:
        _send_line(
            proc,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "0"},
                },
            },
        )
        assert _read_line(proc)["id"] == 1
        _send_line(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        _send_line(
            proc,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "project_get", "arguments": {}},
            },
        )
        assert _read_line(proc)["id"] == 2
        records = discovery.live_records()
        assert len(records) == 1
        backend = records[0].pid
        record_file = discovery.runtime_dir() / f"backend-{backend}.json"
        assert record_file.exists()

        if os.name == "nt":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=120)
        assert _gone_within(backend, 30.0), "the spawned backend outlived the terminated server"
        assert not record_file.exists()
    finally:
        guard.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=30)
        if backend is not None and discovery.pid_alive(backend):
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/PID", str(backend)], capture_output=True, check=False)
            else:
                os.kill(backend, signal.SIGKILL)


# --- fix round (T-146): cancellation, reconnects, redaction on every path, the gates, the docs ----------


class ScriptedSocket:
    """A stand-in for the WebSocket: the test queues the frames the backend would send."""

    def __init__(self) -> None:
        self.sent: list[Envelope] = []
        self.inbox: asyncio.Queue[bytes] = asyncio.Queue()
        self.closed = False

    async def send(self, frame: bytes) -> None:
        envelope, _tail = decode_frame(frame)
        self.sent.append(envelope)

    async def recv(self) -> bytes:
        return await self.inbox.get()

    async def close(self) -> None:
        self.closed = True


def _reply_frame(request_id: str, result: dict[str, Any] | None = None) -> bytes:
    return encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="res", result=result or {}))


async def _until(condition, seconds: float = 5.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the condition was never reached"
        await asyncio.sleep(0.01)


# decision 2: a cancelled request, a late reply, a reconnect


async def test_a_request_cancelled_mid_flight_leaves_the_link_usable_and_its_late_reply_is_skipped():
    socket = ScriptedSocket()
    backend_link = link.BackendLink(socket, request_timeout_s=30)
    first = asyncio.ensure_future(backend_link.request("project.get"))
    await _until(lambda: len(socket.sent) == 1)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    assert not backend_link.broken
    second = asyncio.ensure_future(backend_link.request("source.list"))
    await _until(lambda: len(socket.sent) == 2)
    socket.inbox.put_nowait(_reply_frame(socket.sent[0].id, {"late": True}))
    socket.inbox.put_nowait(_reply_frame(socket.sent[1].id, {"sources": []}))
    reply = await asyncio.wait_for(second, 5)
    assert reply.result == {"sources": []}
    assert not backend_link.broken


async def test_a_reply_to_a_request_never_sent_breaks_the_link():
    socket = ScriptedSocket()
    backend_link = link.BackendLink(socket, request_timeout_s=30)
    pending = asyncio.ensure_future(backend_link.request("project.get"))
    await _until(lambda: len(socket.sent) == 1)
    socket.inbox.put_nowait(_reply_frame("99"))
    with pytest.raises(BackendError, match="out of turn"):
        await asyncio.wait_for(pending, 5)
    assert backend_link.broken


async def test_the_first_tool_result_after_a_reconnect_begins_with_the_restart_sentence(monkeypatch):
    opened: list[ScriptedSocket] = []

    async def fake_connect(self):
        socket = ScriptedSocket()
        opened.append(socket)
        return link.BackendLink(socket, request_timeout_s=30)

    async def quick(self, method, params=None):
        return link.Reply(result={"method": method}, blobs=())

    monkeypatch.setattr(BackendSession, "_connect", fake_connect)
    monkeypatch.setattr(link.BackendLink, "request", quick)
    session = BackendSession(_options())
    first = await server.call_tool(session, False, "project_get", {})
    assert not text_of(first).startswith(link.RESTART_NOTICE)
    await (await session.link()).close()  # the connection breaks
    second = await server.call_tool(session, False, "project_get", {})
    third = await server.call_tool(session, False, "project_get", {})
    assert text_of(second).startswith(link.RESTART_NOTICE + "\n")
    assert json.loads(text_of(second)[len(link.RESTART_NOTICE) + 1 :]) == {"method": "project.get"}
    assert not text_of(third).startswith(link.RESTART_NOTICE)
    assert len(opened) == 2


async def test_a_cut_resource_is_served_as_plain_text_not_json(runtime_root, monkeypatch):
    huge = {"payload": "z" * (tools.RESULT_LIMIT + 10)}

    async def big(self, method, params=None):
        return link.Reply(result=huge, blobs=())

    monkeypatch.setattr(BackendSession, "request", big)
    async with mcp_client() as (client, _session):
        listed = await client.read_resource("coypu://project")
    content = listed.contents[0]
    assert content.mime_type == "text/plain"
    assert "characters left out" in content.text


async def test_the_handshake_has_its_own_thirty_second_limit(monkeypatch):
    assert link.HELLO_TIMEOUT_S == 30.0

    class SilentSocket(ScriptedSocket):
        async def recv(self) -> bytes:
            await asyncio.Event().wait()
            return b""

    async def silent_connect(*_args, **_kwargs):
        return SilentSocket()

    monkeypatch.setattr(link, "connect", silent_connect)
    monkeypatch.setattr(link, "HELLO_TIMEOUT_S", 0.05)
    with pytest.raises(BackendError, match="handshake"):
        await link.BackendLink.open(1, "not-a-real-token", request_timeout_s=600)


async def test_a_launcher_that_died_alone_still_stops_its_backend(runtime_root):
    backend = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    # On POSIX a zombie child still answers `kill(pid, 0)`, so a thread reaps the backend once it exits.
    reaper = threading.Thread(target=backend.wait, daemon=True)
    reaper.start()
    launcher_process = await asyncio.create_subprocess_exec(sys.executable, "-c", "pass")
    await launcher_process.wait()
    try:
        await link.stop_tree(launcher_process, 10, backend_pid=backend.pid)
        assert _gone_within(backend.pid, 30.0)
    finally:
        if backend.poll() is None:
            backend.kill()
        reaper.join(timeout=30)


# decision 3: redaction on the success path, on a resource and in a traceback


async def test_a_successful_tool_result_is_redacted(runtime_root, secrets_reset, monkeypatch):
    secret = secrets.token_urlsafe(32)
    REDACTOR.add(secret)

    async def leaking(self, method, params=None):
        return link.Reply(result={"note": f"the token is {secret}"}, blobs=())

    monkeypatch.setattr(BackendSession, "request", leaking)
    async with mcp_client() as (client, _session):
        result = await call(client, "project_get")
    text = text_of(result)
    assert result.is_error is False
    assert not _leaks(secret, text)
    assert REDACTOR.MARK in text


async def test_a_resource_is_redacted(runtime_root, secrets_reset, monkeypatch):
    secret = secrets.token_urlsafe(32)
    REDACTOR.add(secret)

    async def leaking(self, method, params=None):
        return link.Reply(result={"name": secret}, blobs=())

    monkeypatch.setattr(BackendSession, "request", leaking)
    async with mcp_client() as (client, _session):
        listed = await client.read_resource("coypu://project")
    text = listed.contents[0].text
    assert not _leaks(secret, text)
    assert REDACTOR.MARK in text


def test_a_traceback_carrying_the_token_is_redacted(secrets_reset):
    token = secrets.token_urlsafe(32)
    REDACTOR.add(token)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    handler.addFilter(RedactingFilter())
    logger = logging.Logger("coypu_test_redaction")
    logger.addHandler(handler)
    try:
        raise ValueError(f"the backend echoed {token}")
    except ValueError:
        logger.exception("the request failed")
    output = stream.getvalue()
    assert "ValueError" in output
    assert not _leaks(token, output)


def test_the_spawned_backend_never_shows_its_token_in_a_repr():
    secret = "a-token-that-must-stay-hidden"
    spawned = link.SpawnedBackend(process=None, port=1, token=secret, pid=2, drain=None)
    assert secret not in repr(spawned)


# decision 4: the provider arguments of import_inspect need the flag


async def test_import_inspect_with_a_provider_is_refused_without_the_flag(runtime_root, sent):
    async with mcp_client(allow_writes=False) as (client, session):
        await new_project(session)
        before = len(sent)
        refused = await call(client, "import_inspect", {"provider": "cuzk-dmr5g", "query": {}})
        assert len(sent) == before
    assert refused.is_error is True
    assert "--allow-writes" in text_of(refused)


async def test_import_inspect_of_a_file_needs_no_flag_and_a_provider_reaches_the_backend_with_it(
    runtime_root, sent
):
    async with mcp_client(allow_writes=False) as (client, _session):
        before = len(sent)
        inspected = await call(client, "import_inspect", {"path": str(KRALUPY_XML)})
        assert len(sent) == before + 1
    # The file's own answer may be an error (no reader takes a LandXML file for inspection); the gate is not.
    assert "--allow-writes" not in text_of(inspected)
    async with mcp_client(allow_writes=True) as (client, _session):
        before = len(sent)
        await call(client, "import_inspect", {"provider": "no-such-provider"})
        assert sent[before:] == ["import.inspect"]


# decision 7: the home folder, the names of later parts, the lock


def test_the_home_folder_is_scrubbed_only_as_a_whole_folder_name():
    assert tools.scrub_home({"p": "/base/me/x"}, "/base/me") == {"p": "~/x"}
    assert tools.scrub_home({"p": "\\base\\me\\x"}, "\\base\\me") == {"p": "~\\x"}
    assert tools.scrub_home({"p": "/base/meda"}, "/base/me") == {"p": "/base/meda"}
    assert tools.scrub_home({"p": 3}, "/base/me") == {"p": 3}


async def test_plugins_list_hides_the_home_folder(runtime_root, monkeypatch):
    home = str(Path.home())

    async def listing(self, method, params=None):
        return link.Reply(result={"plugins": [{"path": f"{home}{os.sep}plugin.py"}]}, blobs=())

    monkeypatch.setattr(BackendSession, "request", listing)
    async with mcp_client() as (client, _session):
        result = await call(client, "plugins_list")
    text = text_of(result)
    assert home not in text
    assert "~" in text


def test_no_user_facing_text_names_a_later_part():
    texts = [server.INSTRUCTIONS, _mcp_doc()] + [tools.describe(spec).description for spec in tools.ALL_TOOLS]
    assert not any("Part C" in text for text in texts)
    assert "project_open" in server.INSTRUCTIONS and "project_new" in server.INSTRUCTIONS


def test_the_docs_state_what_a_read_only_session_can_still_do():
    text = _mcp_doc()
    assert "What a read-only session can still do" in text
    for phrase in ("private store", "127.0.0.1", "allow-listed hosts", "absolute path"):
        assert phrase in text, phrase
    assert "--project option" not in text


def test_the_lock_persists_no_exclude_newer_option():
    assert "exclude-newer" not in (BACKEND_ROOT / "uv.lock").read_text(encoding="utf-8")


def test_without_the_extra_the_console_script_prints_one_line_and_exits_two():
    program = (
        "import sys\nsys.modules['mcp'] = None\nfrom coypu_mcp.launcher import main\nsys.exit(main([]))\n"
    )
    done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=120)
    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr.strip() == launcher.MISSING_EXTRA_LINE
    assert "Traceback" not in done.stderr


# --- T-146, Part C: the MCP link joins the app's session ---------------------------------------------


@asynccontextmanager
async def serving_backend(runtime_root: Path) -> AsyncIterator[tuple[int, str]]:
    """An in-process backend with a token, named by a discovery record, so an attached session finds it."""
    token = secrets.token_urlsafe(32)
    srv = await serve(host="127.0.0.1", port=0, token=token)
    port = srv.sockets[0].getsockname()[1]
    discovery.write_record(
        DiscoveryRecord(
            port=port,
            pid=os.getpid(),
            protocol=str(PROTOCOL_VERSION),
            backend_version=__version__,
            token=token,
            started_at=datetime.now(UTC).isoformat(),
        )
    )
    try:
        yield port, token
    finally:
        srv.close()
        await srv.wait_closed()
        discovery.remove_record(os.getpid())


async def _app_call(ws, request_id: str, method: str, params: dict[str, Any] | None = None) -> Envelope:
    await ws.send(
        encode_frame(Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params))
    )
    envelope, _tail = decode_frame(await asyncio.wait_for(ws.recv(), 10))
    return envelope


@asynccontextmanager
async def running_app(runtime_root: Path) -> AsyncIterator[tuple[ClientConnection, str]]:
    """A backend, and the app's own connection to it, which holds a new project. Yields the connection and the
    project's id."""
    async with serving_backend(runtime_root) as (port, token):
        app = await ws_connect(f"ws://127.0.0.1:{port}", max_size=None)
        try:
            hello = await _app_call(
                app,
                "1",
                "session.hello",
                {"client": "app-test", "client_version": "0", "token": token, "role": "app"},
            )
            assert hello.type == "res", hello.error
            created = await _app_call(app, "2", "project.new", {"crs": CRS})
            yield app, created.result["project_id"]
        finally:
            await app.close()


async def test_an_attached_session_joins_the_app_read_only(runtime_root):
    async with running_app(runtime_root) as (_app, project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            await call(client, "project_get")  # the first call joins the app's session
            assert session.joined is True
            assert body_of(await call(client, "project_get"))["project_id"] == project_id
            listed = {tool.name for tool in (await client.list_tools()).tools}
            assert session.joined is True
            assert listed == {spec.tool for spec in tools.visible_tools(False, joined=True)}
            assert "project_open" not in listed and "project_new" not in listed
            assert body_of(await call(client, "project_get"))["project_id"] == project_id


async def test_with_allow_writes_a_joined_session_replaces_the_app_project_through_the_tools(runtime_root):
    async with running_app(runtime_root) as (app, project_id):
        async with mcp_client(mode=Mode.ATTACH, allow_writes=True) as (client, session):
            await call(client, "project_get")  # the first call joins the app's session; the table follows it
            listed = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert {"project_open", "project_new", "project_save", "import_run"} <= set(listed)
            assert listed["project_new"].annotations.read_only_hint is False
            replaced = await call(client, "project_new", {"crs": CRS})
            assert not replaced.is_error
            new_id = body_of(replaced)["project_id"]
            assert new_id != project_id
            assert session.joined is True
            assert (await _app_call(app, "3", "project.get")).result["project_id"] == new_id


async def test_a_joined_session_refuses_the_project_replacing_tools_without_the_flag(runtime_root, sent):
    async with running_app(runtime_root) as (app, project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, _session):
            refused = await call(client, "project_new", {"crs": CRS})
            assert refused.is_error
            assert "--allow-writes" in text_of(refused)
            assert "project.new" not in sent
            assert (await _app_call(app, "3", "project.get")).result["project_id"] == project_id


async def test_the_fallback_to_a_private_session_is_said_once(runtime_root):
    async with serving_backend(runtime_root):
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            first = await call(client, "project_new", {"crs": CRS})
            second = await call(client, "project_get")
            assert session.joined is False
            assert text_of(first).startswith(link.FALLBACK_NOTICE + "\n")
            created = json.loads(text_of(first)[len(link.FALLBACK_NOTICE) + 1 :])
            assert not text_of(second).startswith(link.FALLBACK_NOTICE)
            assert body_of(second)["project_id"] == created["project_id"]


async def _open_app(port: int, token: str) -> tuple[ClientConnection, str]:
    """The app's own connection to a backend, holding a new project: the connection and the project's id."""
    app = await ws_connect(f"ws://127.0.0.1:{port}", max_size=None)
    try:
        hello = await _app_call(
            app,
            "1",
            "session.hello",
            {"client": "app-test", "client_version": "0", "token": token, "role": "app"},
        )
        assert hello.type == "res", hello.error
        created = await _app_call(app, "2", "project.new", {"crs": CRS})
        assert created.type == "res", created.error
    except BaseException:
        await app.close()
        raise
    return app, created.result["project_id"]


async def test_the_app_closing_its_session_is_said_once_and_the_session_goes_private(
    runtime_root, monkeypatch
):
    # The suite's `recv` hides events; this test needs the server's `session.ended`, so it reads them too.
    monkeypatch.setattr(ClientConnection, "recv", ClientConnection.recv_unfiltered)
    async with running_app(runtime_root) as (app, project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            assert body_of(await call(client, "project_get"))["project_id"] == project_id
            assert session.joined is True
            await app.close()
            await _until(lambda: not session.joined)
            failed = await call(client, "project_get")
            assert failed.is_error and "E_NO_SESSION" in text_of(failed)
            assert text_of(failed).startswith(link.APP_CLOSED_NOTICE + "\n")
            private = await call(client, "project_get")
            assert text_of(private).startswith(link.APP_ENDED_PRIVATE_NOTICE + "\n")
            assert session.joined is False
            later = await call(client, "project_get")
            for notice in (link.APP_CLOSED_NOTICE, link.APP_ENDED_PRIVATE_NOTICE, link.FALLBACK_NOTICE):
                assert not text_of(later).startswith(notice)


async def test_after_the_app_closes_project_new_is_not_refused_as_a_joined_session(runtime_root, monkeypatch):
    monkeypatch.setattr(ClientConnection, "recv", ClientConnection.recv_unfiltered)
    async with running_app(runtime_root) as (app, _project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            await call(client, "project_get")
            assert session.joined is True
            await app.close()
            await _until(lambda: not session.joined)
            listed = {tool.name for tool in (await client.list_tools()).tools}
            assert "project_new" in listed
            first = await call(client, "project_new", {"crs": CRS})
            assert first.is_error and "E_NO_SESSION" in text_of(first)
            assert "--allow-writes" not in text_of(first)
            assert text_of(first).startswith(link.APP_CLOSED_NOTICE + "\n")
            second = await call(client, "project_new", {"crs": CRS})
            assert not second.is_error
            assert text_of(second).startswith(link.APP_ENDED_PRIVATE_NOTICE + "\n")


async def test_after_the_app_closes_a_new_app_is_joined_and_the_notice_never_says_private(
    runtime_root, monkeypatch
):
    monkeypatch.setattr(ClientConnection, "recv", ClientConnection.recv_unfiltered)
    async with serving_backend(runtime_root) as (port, token):
        first_app, _first_id = await _open_app(port, token)
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            await call(client, "project_get")
            assert session.joined is True
            await first_app.close()
            await _until(lambda: not session.joined)
            second_app, second_id = await _open_app(port, token)
            try:
                failed = await call(client, "project_get")
                assert failed.is_error and text_of(failed).startswith(link.APP_CLOSED_NOTICE + "\n")
                joined = await call(client, "project_get")
                notice, body = text_of(joined).split("\n", 1)
                assert notice == link.APP_ENDED_JOINED_NOTICE
                assert "private" not in notice
                assert json.loads(body)["project_id"] == second_id
                assert session.joined is True
            finally:
                await second_app.close()


# --- T-146, Part C fix round: the link's reader, the session's end, the scopes, the notices ---------------


def _event(method: str, result: dict[str, Any]) -> bytes:
    return encode_frame(Envelope(v=PROTOCOL_VERSION, id="", type="evt", method=method, result=result))


async def test_a_session_ended_ends_a_waiting_request_at_once_with_no_session(monkeypatch):
    socket = ScriptedSocket()
    backend_link = link.BackendLink(socket, request_timeout_s=600)
    pending = asyncio.ensure_future(backend_link.request("project.get"))
    await _until(lambda: len(socket.sent) == 1)
    socket.inbox.put_nowait(_event("session.ended", {"reason": "app_closed"}))
    with pytest.raises(BackendError) as ended:
        await asyncio.wait_for(pending, 5)
    assert ended.value.code == "E_NO_SESSION"
    assert backend_link.app_ended is True
    assert backend_link.broken


async def test_a_joined_link_reads_its_events_while_idle_so_it_stays_connected():
    """The reader takes each `project.state` as it comes, while no request waits. The check is on the drain
    itself, through a scripted socket, so no socket buffer or machine speed decides the outcome."""
    socket = ScriptedSocket()
    backend_link = link.BackendLink(socket, request_timeout_s=30)
    for index in range(100):
        socket.inbox.put_nowait(_event("project.state", {"dirty": True, "sequence": index}))
    await _until(lambda: socket.inbox.empty())
    assert backend_link.broken is False
    pending = asyncio.ensure_future(backend_link.request("project.get"))
    await _until(lambda: len(socket.sent) == 1)
    socket.inbox.put_nowait(_reply_frame(socket.sent[0].id, {"project_id": "after-the-events"}))
    reply = await asyncio.wait_for(pending, 5)
    assert reply.result == {"project_id": "after-the-events"}
    assert backend_link.broken is False
    await backend_link.close()


async def test_a_read_joined_link_is_refused_a_write_by_the_backend_itself(runtime_root):
    async with running_app(runtime_root) as (_app, project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            await call(client, "project_get")
            joined = await session.link()
            assert joined.joined is True
            assert joined.scope == "read"  # the scope the link asked for, as the backend gave it back
            with pytest.raises(BackendError) as refused:
                await session.request("project.new", {"crs": CRS})
            assert refused.value.code == "E_FORBIDDEN"
            assert body_of(await call(client, "project_get"))["project_id"] == project_id


async def test_a_full_joined_link_is_allowed_a_write_when_the_server_allows_writes(runtime_root):
    async with running_app(runtime_root) as (_app, project_id):
        async with mcp_client(mode=Mode.ATTACH, allow_writes=True) as (client, session):
            await call(client, "project_get")
            assert (await session.link()).scope == "full"
            created = await session.request("project.new", {"crs": CRS})
            assert created.result["project_id"] != project_id


def test_build_server_refuses_a_session_whose_scope_is_not_the_flag():
    with pytest.raises(ValueError, match="scope"):
        server.build_server(allow_writes=True, session=BackendSession(_options(Mode.ATTACH, scope="read")))
    with pytest.raises(ValueError, match="scope"):
        server.build_server(allow_writes=False, session=BackendSession(_options(Mode.ATTACH, scope="full")))
    server.build_server(allow_writes=True, session=BackendSession(_options(Mode.ATTACH, scope="full")))


async def test_listing_tools_in_spawn_mode_starts_no_backend(runtime_root):
    async with mcp_client(mode=Mode.SPAWN) as (client, session):
        listed = await client.list_tools()
        assert {tool.name for tool in listed.tools} == {
            spec.tool for spec in tools.visible_tools(False, False)
        }
        assert session.owner is None
        assert session.spawned_pid() is None


async def test_a_reconnect_that_joins_again_says_so_and_never_says_private(runtime_root, monkeypatch):
    monkeypatch.setattr(ClientConnection, "recv", ClientConnection.recv_unfiltered)
    async with serving_backend(runtime_root) as (port, token):
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            first = await call(client, "project_get")
            assert text_of(first).startswith(link.FALLBACK_NOTICE + "\n")
            app = await ws_connect(f"ws://127.0.0.1:{port}", max_size=None)
            try:
                await _app_call(
                    app,
                    "1",
                    "session.hello",
                    {"client": "app-test", "client_version": "0", "token": token, "role": "app"},
                )
                assert (await _app_call(app, "2", "project.new", {"crs": CRS})).type == "res"
                await (await session.link()).close()  # the connection breaks: the next call reconnects
                second = await call(client, "project_get")
                text = text_of(second)
                assert text.startswith(link.JOINED_RESTART_NOTICE + "\n")
                assert link.FALLBACK_NOTICE not in text and link.RESTART_NOTICE not in text
                third = await call(client, "project_get")
                assert not text_of(third).startswith(link.JOINED_RESTART_NOTICE)
                assert not text_of(third).startswith(link.FALLBACK_NOTICE)
            finally:
                await app.close()


async def test_a_reconnect_leaves_the_old_reader_ended_and_starts_a_new_one(monkeypatch):
    opened: list[ScriptedSocket] = []

    async def fake_connect(self):
        socket = ScriptedSocket()
        opened.append(socket)
        return link.BackendLink(socket, request_timeout_s=30)

    monkeypatch.setattr(BackendSession, "_connect", fake_connect)
    session = BackendSession(_options())
    old = await session.link()
    old_reader = old._reader
    opened[0].inbox.put_nowait(_reply_frame("99"))  # out of turn: the connection ends
    await _until(lambda: old.broken)
    new = await session.link()
    assert new is not old
    assert old_reader.done()
    assert not new._reader.done()
    await session.close()
    assert new._reader.done()


async def test_the_link_logs_why_its_reader_ended_at_debug_and_never_the_frame(caplog):
    socket = ScriptedSocket()
    backend_link = link.BackendLink(socket, request_timeout_s=30)
    with caplog.at_level(logging.DEBUG, logger=link.log.name):
        pending = asyncio.ensure_future(backend_link.request("project.get"))
        await _until(lambda: len(socket.sent) == 1)
        socket.inbox.put_nowait(_reply_frame("99", {"marker": "LINK-MARKER-QQ"}))
        with pytest.raises(BackendError, match="out of turn"):
            await asyncio.wait_for(pending, 5)
    ended = [record.getMessage() for record in caplog.records if "reader ended" in record.getMessage()]
    assert len(ended) == 1
    assert "BackendError" in ended[0] and "out of turn" in ended[0]
    assert "LINK-MARKER-QQ" not in "".join(record.getMessage() for record in caplog.records)


async def test_a_reconnect_closes_the_old_socket(monkeypatch):
    opened: list[ScriptedSocket] = []

    async def fake_connect(self):
        socket = ScriptedSocket()
        opened.append(socket)
        return link.BackendLink(socket, request_timeout_s=30)

    monkeypatch.setattr(BackendSession, "_connect", fake_connect)
    session = BackendSession(_options())
    old = await session.link()
    opened[0].inbox.put_nowait(_reply_frame("99"))  # out of turn: the connection ends
    await _until(lambda: old.broken)
    assert opened[0].closed is False
    await session.link()
    assert opened[0].closed is True
    assert len(opened) == 2
    await session.close()


def test_the_default_link_scope_is_read_so_the_default_fails_closed():
    assert LinkOptions().scope == "read"


# --- T-146, Part B: the live screenshot through the MCP server ---------------------------------------

TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


async def _answer_capture(app: ClientConnection, png: bytes) -> dict[str, Any]:
    """The app's side of a capture: it reads the capture request, answers it with one part, and returns the
    request's fields."""
    while True:
        envelope, _tail = decode_frame(await asyncio.wait_for(app.recv_unfiltered(), 10))
        if envelope.type == "evt" and envelope.method == "view.capture_requested":
            break
    refs, tail = pack_blobs({"png": np.frombuffer(png, dtype=np.uint8)})
    params = {"request_id": envelope.result["request_id"], "part": 0, "parts": 1}
    answer = Envelope(
        v=PROTOCOL_VERSION, id="90", type="req", method="view.capture_result", params=params, blobs=refs
    )
    await app.send(encode_frame(answer, tail))
    return envelope.result


async def test_view_screenshot_without_an_app_is_an_error_that_says_so(runtime_root):
    async with serving_backend(runtime_root):
        async with mcp_client(mode=Mode.ATTACH) as (client, _session):
            result = await call(client, "view_screenshot", {"max_width": 800})
    assert result.is_error is True
    assert "no app is attached" in text_of(result)


async def test_view_screenshot_returns_the_apps_png_as_image_content(runtime_root):
    async with running_app(runtime_root) as (app, _project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, session):
            answering = asyncio.ensure_future(_answer_capture(app, TINY_PNG))
            result = await call(client, "view_screenshot", {"max_width": 800})
            await answering
    assert result.is_error is False
    (image,) = [block for block in result.content if block.type == "image"]
    assert image.mime_type == "image/png"
    assert base64.b64decode(image.data) == TINY_PNG
    assert body_of(result) == {"height": 1, "width": 1}


async def test_view_screenshot_refuses_a_wrong_argument_before_the_app_is_asked(runtime_root, sent):
    async with running_app(runtime_root) as (_app, _project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, _session):
            result = await call(client, "view_screenshot", {"max_width": "wide"})
    assert result.is_error is True
    assert "max_width" in text_of(result)
    assert "view.capture" not in sent


async def test_view_screenshot_passes_include_ui_on_to_the_app(runtime_root):
    async with running_app(runtime_root) as (app, _project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, _session):
            answering = asyncio.ensure_future(_answer_capture(app, TINY_PNG))
            result = await call(client, "view_screenshot", {"max_width": 800, "include_ui": True})
            request_fields = await answering
    assert result.is_error is False
    assert request_fields["include_ui"] is True
    assert request_fields["max_width"] == 800


async def test_view_screenshot_says_why_the_backend_cannot_be_reached(runtime_root):
    discovery.write_record(_record(os.getpid(), port=_closed_port()))
    async with mcp_client(mode=Mode.ATTACH) as (client, _session):
        result = await call(client, "view_screenshot", {"max_width": 800})
    assert result.is_error is True
    assert "no running backend" in text_of(result)
    assert "no app is attached" not in text_of(result)


def _screenshot_reply(size: int) -> Reply:
    ref = BlobRef(name="png", dtype="<u1", shape=(size,), offset=0, length=size)
    return Reply(result={"width": 1, "height": 1}, blobs=(ref,), tail=bytes(size))


def test_a_screenshot_over_sixteen_mebibytes_is_an_error_result():
    too_big = tools.IMAGE_LIMIT_BYTES + 1
    result = server._screenshot(_screenshot_reply(too_big))
    assert result.is_error is True


def test_a_screenshot_of_exactly_sixteen_mebibytes_is_image_content():
    result = server._screenshot(_screenshot_reply(tools.IMAGE_LIMIT_BYTES))
    assert result.is_error is False
    (image,) = [block for block in result.content if block.type == "image"]
    assert len(base64.b64decode(image.data)) == tools.IMAGE_LIMIT_BYTES


def test_the_screenshot_width_range_is_in_the_tool_schema():
    width = tools.params_schema("view.capture")["properties"]["max_width"]
    assert width["type"] == "integer"
    assert width["minimum"] == 320
    assert width["maximum"] == 3840


async def test_view_screenshot_refuses_a_width_out_of_range_before_the_app_is_asked(runtime_root, sent):
    async with running_app(runtime_root) as (_app, _project_id):
        async with mcp_client(mode=Mode.ATTACH) as (client, _session):
            result = await call(client, "view_screenshot", {"max_width": 4000})
    assert result.is_error is True
    assert "max_width" in text_of(result)
    assert "view.capture" not in sent
