"""T-232 criteria 4, 6 and 7: authoring through the MCP server, its resources and its guide.

The flow is the guide's own examples: every fenced block marked `mcp-example` in
`coypu_mcp/guide/authoring.md` runs, in order, through the MCP server joined with `--allow-writes` to the
session of an app connection on an in-process backend. The history then shows each command with the origin
`mcp`, and one undo sent on the app's connection undoes the last of them. The resources are timed on the same
Kralupy session (`timing_budget.py`).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

mcp = pytest.importorskip("mcp")
pytest.importorskip("ifcopenshell")

from websockets.asyncio.client import ClientConnection  # noqa: E402
from websockets.asyncio.client import connect as ws_connect  # noqa: E402

from coypu_kernel import __version__  # noqa: E402
from coypu_mcp import resources, server, tools  # noqa: E402
from coypu_mcp.link import BackendSession, LinkOptions, Mode  # noqa: E402
from coypu_mcp.message_keys import MESSAGES  # noqa: E402
from coypu_protocol import PROTOCOL_VERSION, discovery  # noqa: E402
from coypu_protocol.codec import decode_frame, encode_frame  # noqa: E402
from coypu_protocol.discovery import DiscoveryRecord  # noqa: E402
from coypu_protocol.messages import Envelope  # noqa: E402
from coypu_server.app import serve  # noqa: E402
from coypu_server.commands import is_command  # noqa: E402
from timing_budget import assert_within_budget, measuring  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
GUIDE = Path(resources.__file__).parent / "guide" / "authoring.md"
CRS = "EPSG:5514"
FLOW_DEADLINE_S = 240.0  # a hang guard for the whole flow, not a budget: unscaled
RESOURCE_BUDGET_MS = 500.0  # criterion 6: each resource's median answer on the Kralupy session
RESOURCE_SAMPLES = 20
GUIDE_MAX_LINES = 400
# Names of products and organisations the guide must not hold (criterion 7). The repository's hygiene test
# has no such list, so it is kept here.
FOREIGN_NAMES = (
    "Godot",
    "Blender",
    "FFmpeg",
    "Claude",
    "Anthropic",
    "OpenAI",
    "Google",
    "Gemini",
    "Antigravity",
    "Microsoft",
    "Windows",
    "Linux",
    "macOS",
    "Esri",
    "ArcGIS",
    "QGIS",
    "Excel",
    "buildingSMART",
)
_EXAMPLE_BLOCK = re.compile(r"^```mcp-example\n(.*?)^```", re.MULTILINE | re.DOTALL)
_CALL = re.compile(r"^(?P<tool>[a-z_]+) (?P<arguments>\{.*\})(?: -> (?P<name>[a-z_]+))?$")
_ABSOLUTE = (re.compile(r"\b[A-Za-z]:[\\/]"), re.compile(r"(?<![\w<.])/(?:home|Users|mnt|srv|tmp|var)/"))


@dataclass(frozen=True)
class Call:
    tool: str
    arguments: dict[str, Any]
    name: str | None


def _guide() -> str:
    with open(GUIDE, encoding="utf-8", newline="") as handle:
        return handle.read()


def example_blocks(text: str) -> list[list[Call]]:
    """The guide's `mcp-example` blocks, each a list of calls: one per line, `tool {arguments} [-> name]`."""
    blocks = []
    for body in _EXAMPLE_BLOCK.findall(text):
        calls = []
        for line in body.strip().splitlines():
            match = _CALL.match(line.strip())
            assert match is not None, f"not an example call: {line!r}"
            calls.append(Call(match["tool"], json.loads(match["arguments"]), match["name"]))
        blocks.append(calls)
    return blocks


def _resolve(value: Any, results: dict[str, Any], places: dict[str, str]) -> Any:
    """`value` with each `$name.path` replaced by that field of a named result, and each placeholder in angle
    brackets by its value."""
    if isinstance(value, str):
        if value.startswith("$"):
            name, *path = value[1:].split(".")
            node = results[name]
            for part in path:
                node = node[int(part)] if part.isdigit() else node[part]
            return node
        for placeholder, replacement in places.items():
            value = value.replace(placeholder, replacement)
        return value
    if isinstance(value, dict):
        return {key: _resolve(item, results, places) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve(item, results, places) for item in value]
    return value


def _text(result) -> str:
    return "".join(block.text for block in result.content if block.type == "text")


@pytest.fixture
def runtime_root(tmp_path, monkeypatch) -> Path:
    """The per-user runtime directory is a temporary one, so only this test's backend is attached to."""
    monkeypatch.delenv("COYPU_BUILDER_HOME", raising=False)
    for name in ("LOCALAPPDATA", "XDG_RUNTIME_DIR", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    return tmp_path


async def _app_call(
    ws: ClientConnection, request_id: str, method: str, params: dict | None = None
) -> Envelope:
    envelope = Envelope(v=PROTOCOL_VERSION, id=request_id, type="req", method=method, params=params)
    await ws.send(encode_frame(envelope))
    reply, _tail = decode_frame(await asyncio.wait_for(ws.recv(), 30))
    return reply


@asynccontextmanager
async def joined_session(runtime_root: Path) -> AsyncIterator[tuple[ClientConnection, mcp.Client]]:
    """An in-process backend named by a discovery record, the app's connection to it holding a project, and
    the MCP server attached with --allow-writes, which joins the app's session."""
    token = secrets.token_urlsafe(32)
    backend = await serve(host="127.0.0.1", port=0, token=token)
    port = backend.sockets[0].getsockname()[1]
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
    app = await ws_connect(f"ws://127.0.0.1:{port}", max_size=None)
    try:
        hello = {"client": "app-test", "client_version": "0", "token": token, "role": "app"}
        assert (await _app_call(app, "hello", "session.hello", hello)).type == "res"
        assert (await _app_call(app, "new", "project.new", {"crs": CRS})).type == "res"
        options = LinkOptions(mode=Mode.ATTACH, startup_timeout_s=60, request_timeout_s=120, scope="full")
        session = BackendSession(options)
        async with mcp.Client(server.build_server(allow_writes=True, session=session)) as client:
            yield app, client
            assert session.joined
    finally:
        await app.close()
        backend.close()
        await backend.wait_closed()
        discovery.remove_record(os.getpid())


async def run_examples(client: mcp.Client, places: dict[str, str]) -> list[Call]:
    """Every call of the guide's examples, in order; each must succeed. Returns the calls."""
    results: dict[str, Any] = {}
    calls = [call for block in example_blocks(_guide()) for call in block]
    for call in calls:
        result = await client.call_tool(call.tool, _resolve(call.arguments, results, places))
        assert not result.is_error, f"{call.tool}: {_text(result)}"
        if call.name is not None:
            results[call.name] = json.loads(_text(result))
    return calls


def _places(tmp_path: Path) -> dict[str, str]:
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    return {"<a LandXML file>": str(KRALUPY_XML), "<an output folder>": str(out)}


async def _body(client: mcp.Client, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments or {})
    assert not result.is_error, _text(result)
    return json.loads(_text(result))


# --- criteria 4 and 7: the guide's examples are the authoring flow ----------------------------------------


async def test_the_guides_examples_author_the_project_through_mcp_and_the_app_undoes_the_last(
    runtime_root, tmp_path
):
    started = time.perf_counter()
    async with asyncio.timeout(FLOW_DEADLINE_S), joined_session(runtime_root) as (app, client):
        calls = await run_examples(client, _places(tmp_path))
        exported = tmp_path / "out" / "model.ifc"
        assert exported.stat().st_size > 0
        assert exported.read_bytes().startswith(b"ISO-10303-21;")
        assert (await _body(client, "junction_list"))["junctions"]

        history = await _body(client, "history_list")
        commands = [call for call in calls if is_command(tools.tool_named(call.tool).method)]
        assert len(commands) >= 7
        assert [entry["origin"] for entry in history["entries"]] == ["mcp"] * len(commands)
        assert history["cursor"] == history["entries"][-1]["seq"]
        assert commands[-1].tool == "junction_place"
        last = history["entries"][-1]

        undone = await _app_call(app, "undo", "history.undo")
        assert undone.type == "res", undone.error
        assert undone.result["cursor"] == last["seq"] - 1
        after = await _body(client, "history_list")
        assert [entry["applied"] for entry in after["entries"]][-2:] == [True, False]
        assert after["entries"][-1]["label"] == last["label"]
        assert (await _body(client, "junction_list"))["junctions"] == []
    print(f"the authoring flow took {time.perf_counter() - started:.1f} s")


def test_every_example_names_an_exposed_tool_and_the_flow_covers_the_spec():
    calls = [call for block in example_blocks(_guide()) for call in block]
    assert len(example_blocks(_guide())) >= 8
    for call in calls:
        assert tools.tool_named(call.tool) is not None, call.tool
    used = {call.tool for call in calls}
    flow = {"project_new", "design_derive", "section_assign", "generator_create", "junction_place"}
    assert flow | {"checks_run", "quantities_compute", "ifc_export", "design_create"} <= used


def test_the_guide_is_short_and_holds_no_absolute_path_and_no_foreign_name():
    text = _guide()
    assert len(text.splitlines()) <= GUIDE_MAX_LINES
    for pattern in _ABSOLUTE:
        assert not pattern.search(text), pattern.pattern
    for name in FOREIGN_NAMES:
        assert name.casefold() not in text.casefold(), name
    for heading in ("## The model", "## Positions", "## The workflow", "## Undo and the history"):
        assert heading in text
    assert "--allow-writes" in text and "absolute metres" in text and "E, N, H" in text


def test_the_guides_example_syntax_is_what_the_test_reads():
    calls = example_blocks('```mcp-example\nproject_get {} -> project\nrun_get {"run_id": "$a.b.0"}\n```\n')
    assert calls == [[Call("project_get", {}, "project"), Call("run_get", {"run_id": "$a.b.0"}, None)]]
    resolved = _resolve({"x": "$a.b.0", "p": "<dir>/f"}, {"a": {"b": ["id"]}}, {"<dir>": "/projects"})
    assert resolved == {"x": "id", "p": "/projects/f"}


# --- criterion 6: the resources -------------------------------------------------------------------------


async def test_each_resource_answers_on_the_kralupy_session_within_budget_and_quantities_go_stale(
    runtime_root, tmp_path
):
    async with asyncio.timeout(FLOW_DEADLINE_S), joined_session(runtime_root) as (_app, client):
        await run_examples(client, _places(tmp_path))
        listed = [resource.uri for resource in (await client.list_resources()).resources]
        assert listed == [spec.uri for spec in resources.RESOURCES]
        contents = {}
        for uri in listed:
            times: list[float] = []
            with measuring():
                for _ in range(RESOURCE_SAMPLES):
                    begin = time.perf_counter()
                    read = await client.read_resource(uri)
                    times.append((time.perf_counter() - begin) * 1000.0)
            assert_within_budget(times, RESOURCE_BUDGET_MS, f"resource {uri}")
            contents[uri] = read.contents[0]

        designs = json.loads(contents["coypu://designs"].text)
        assert len(designs) == 3
        for design in designs:
            assert {"id", "name", "mode", "station_start", "station_end", "length", "derived_tracks"} <= set(
                design
            )
        issues = json.loads(contents["coypu://issues"].text)
        assert issues["issues"] and all(issue["check"] and "args" in issue for issue in issues["issues"])
        quantities = json.loads(contents["coypu://quantities"].text)
        assert quantities["stale"] is False and quantities["keys"] == ["wbs:1"]
        assert contents["coypu://guide/authoring"].mime_type == "text/markdown"
        assert contents["coypu://guide/authoring"].text == _guide()

        await _body(client, "stage_create", {"name": "Stage 1"})
        again = await client.read_resource("coypu://quantities")
        assert json.loads(again.contents[0].text)["stale"] is True


async def test_the_resources_say_in_one_line_when_their_data_is_missing(runtime_root):
    async with asyncio.timeout(FLOW_DEADLINE_S), joined_session(runtime_root) as (_app, client):
        for uri, key in (
            ("coypu://issues", "mcp.resource.no_check_run"),
            ("coypu://quantities", "mcp.resource.no_quantities"),
        ):
            content = (await client.read_resource(uri)).contents[0]
            assert content.mime_type == "text/plain"
            assert content.text == MESSAGES[key]
            assert "\n" not in content.text
        assert json.loads((await client.read_resource("coypu://designs")).contents[0].text) == []


async def test_the_review_topics_resource_lists_the_open_topics_with_their_components(runtime_root):
    async with asyncio.timeout(FLOW_DEADLINE_S), joined_session(runtime_root) as (_app, client):
        imported = await _body(client, "import_landxml", {"path": str(KRALUPY_XML)})
        alignment_id = imported["alignments"][0]["alignment_id"]
        component = (await _body(client, "design_derive", {"alignment_id": alignment_id}))["design_id"]
        opened = await _body(
            client, "review_create", {"title": "Check the bridge", "components": [component]}
        )
        closed = await _body(client, "review_create", {"title": "Done", "status": "Closed"})
        await _body(client, "review_create", {"title": "Later", "status": "In progress", "priority": "High"})
        topics = json.loads((await client.read_resource("coypu://review-topics")).contents[0].text)
    by_title = {topic["title"]: topic for topic in topics}
    assert sorted(by_title) == ["Check the bridge", "Later"]
    first = by_title["Check the bridge"]
    assert first["id"] == opened["id"] and first["components"] == [component]
    assert set(first) == {"id", "guid", "title", "status", "priority", "components"}
    assert closed["id"] not in {topic["id"] for topic in topics}
    assert by_title["Later"]["status"] == "In progress" and by_title["Later"]["priority"] == "High"
