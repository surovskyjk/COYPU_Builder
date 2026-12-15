"""T-210 (ADR 0013): each WBS command undoes and redoes to the same file and the same memory. The file is
compared as the tables the WBS and the settings live in; the memory as `wbs.list` answers. The rows of a
table the file does not hold (`project_setting` before the first setting) are an empty list, so the
comparison holds for both."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client

TABLES = ("wbs", "project_setting", "definition")
EXAMPLE = (
    Path(__file__).resolve().parents[1] / "packages/design/src/coypu_design/wbs/catalogue/example_wbs.yaml"
)


@pytest.fixture
async def server():
    srv = await serve(host="127.0.0.1", port=0, allow_no_token=True)
    try:
        yield srv
    finally:
        srv.close()
        await srv.wait_closed()


@pytest.fixture
def server_url(server) -> str:
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


@pytest.fixture
async def project_file(server_url, tmp_path) -> Path:
    """A saved, empty project: each test edits it and reopens nothing."""
    path = tmp_path / "wbs.coypub"
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("s", "project.save", {"path": str(path)})
    return path


@asynccontextmanager
async def _session(server_url: str, path: Path) -> AsyncIterator[Client]:
    async with connect(server_url) as ws:
        client = Client(ws)
        await client.new_project()
        await client.ok("o", "project.open", {"path": str(path)})
        yield client


def _dump(path: Path) -> dict[str, list]:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        present = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        dump: dict[str, list] = {}
        for table in TABLES:
            if table not in present:
                dump[table] = []
                continue
            names = ", ".join(row[1] for row in conn.execute(f"PRAGMA table_info({table})"))
            dump[table] = sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)
        return dump
    finally:
        conn.close()


async def _state(client: Client, path: Path) -> tuple[dict[str, list], dict[str, Any]]:
    await client.ok("s", "project.save")
    listed = await client.ok("wl", "wbs.list")
    return _dump(path), {"nodes": listed["nodes"], "template": listed["template_hash"]}


async def _create_base(client: Client) -> dict[str, str]:
    """A tree of three nodes for the commands that change one: returns their ids."""
    earthworks = await client.ok("c1", "wbs.create", {"code": "1", "name": "Earthworks"})
    cut = await client.ok("c2", "wbs.create", {"code": "1.1", "name": "Cut", "parent_id": earthworks["id"]})
    track = await client.ok("c3", "wbs.create", {"code": "2", "name": "Track"})
    return {"earthworks": earthworks["id"], "cut": cut["id"], "track": track["id"]}


CASES = [
    ("wbs.create", "create", lambda ids: {"code": "9", "name": "Other"}),
    ("wbs.update", "update", lambda ids: {"id": ids["earthworks"], "code": "5", "name": "Ground"}),
    ("wbs.move", "move", lambda ids: {"id": ids["earthworks"], "code": "2.5", "parent_id": ids["track"]}),
    ("wbs.delete", "delete", lambda ids: {"id": ids["track"]}),
    ("wbs.apply_template", "apply", lambda ids: {"text": EXAMPLE.read_text(encoding="utf-8")}),
    ("project.set_setting", "setting", lambda ids: {"key": "wbs.active", "value": None}),
]


@pytest.mark.parametrize(("method", "label", "params_of"), CASES, ids=[case[1] for case in CASES])
async def test_each_wbs_command_undoes_and_redoes_to_the_same_file_and_memory(
    server_url, project_file, method, label, params_of
):
    async with _session(server_url, project_file) as client:
        ids = await _create_base(client)
        if method == "project.set_setting":
            await client.ok("d", "wbs.apply_template", {"text": EXAMPLE.read_text(encoding="utf-8")})
        before = await _state(client, project_file)
        await client.ok("c", method, params_of(ids))
        after = await _state(client, project_file)
        assert after != before, f"{method} changed nothing"
        await client.ok("u", "history.undo")
        assert await _state(client, project_file) == before
        await client.ok("r", "history.redo")
        assert await _state(client, project_file) == after
