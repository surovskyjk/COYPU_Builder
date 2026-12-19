"""T-229 A (ADR 0013, ADR 0028 §5): each review command undoes and redoes to the same file and the same
memory. The topics survive a save and a reopen, are listed in every variant and never compared, and each
refusal is keyed and leaves the project as it was. The file is compared as the entity rows and the file bodies
it holds; the memory as `review.list` and `review.get` answer."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.client import connect

from coypu_io_bcf import BcfArchive, BcfComment, BcfTopic, write_bcf
from coypu_server.app import serve
from fixtures.synthetic.project_wire import Client

TABLES = ("entity", "file_body", "project_setting")
BCF_TOPIC = "5e0c7a2d-41b8-4f6a-9c3e-7d2a1b0f4e21"
BCF_COMMENT = "5e0c7a2d-41b8-4f6a-9c3e-7d2a1b0f4e22"
PIER = {
    "kind": "perspective",
    "position": [10.0, 2.0, 3.0],
    "direction": [0.0, 0.0, -1.0],
    "up": [0.0, 1.0, 0.0],
    "field_of_view": 60.0,
}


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
    path = tmp_path / "review.coypub"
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


async def _call(client: Client, request_id: str, method: str, params: dict[str, Any] | None = None):
    reply, _ = await client.call(request_id, method, params)
    assert reply.type == "res", reply.error
    return reply.result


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


async def _memory(client: Client) -> dict[str, Any]:
    listed = await _call(client, "rl", "review.list")
    return {
        "list": listed,
        "topics": {
            row["id"]: await _call(client, "rg", "review.get", {"id": row["id"]}) for row in listed["topics"]
        },
    }


async def _state(client: Client, path: Path) -> tuple[dict[str, list], dict[str, Any]]:
    await _call(client, "s", "project.save")
    return _dump(path), await _memory(client)


async def _base(client: Client) -> str:
    created = await _call(
        client,
        "c0",
        "review.create",
        {
            "title": "Clash at pier 3",
            "labels": ["structure"],
            "pin": [1.0, 2.0, 3.0],
            "viewpoint": {"camera": PIER},
        },
    )
    return created["id"]


CASES = [
    ("review.create", "create", lambda topic: {"title": "Cover check", "labels": ["cover"]}),
    (
        "review.update",
        "update",
        lambda topic: {"id": topic, "fields": {"status": "Closed", "title": "Resolved"}},
    ),
    (
        "review.comment",
        "comment",
        lambda topic: {"id": topic, "text": "Looks fine", "viewpoint": {"camera": PIER}},
    ),
    ("review.delete", "delete", lambda topic: {"ids": [topic]}),
]


@pytest.mark.parametrize(("method", "label", "params_of"), CASES, ids=[case[1] for case in CASES])
async def test_each_review_command_undoes_and_redoes_to_the_same_file_and_memory(
    server_url, project_file, method, label, params_of
):
    async with _session(server_url, project_file) as client:
        topic = await _base(client)
        before = await _state(client, project_file)
        await _call(client, "c", method, params_of(topic))
        after = await _state(client, project_file)
        assert after != before, f"{method} changed nothing"
        await _call(client, "u", "history.undo")
        assert await _state(client, project_file) == before
        await _call(client, "r", "history.redo")
        assert await _state(client, project_file) == after


async def test_topics_survive_a_save_and_a_reopen(server_url, project_file):
    async with _session(server_url, project_file) as client:
        topic = await _base(client)
        await _call(client, "k", "review.comment", {"id": topic, "text": "Reinforce the cover"})
        await _call(client, "s", "project.save")
        before = await _memory(client)
    async with _session(server_url, project_file) as client:
        assert await _memory(client) == before
        assert len(before["topics"][topic]["comments"]) == 1


async def test_a_comment_keeps_its_line_breaks(server_url, project_file):
    """F182 (T-230): the comment field is multi-line, and a BCF comment keeps its line breaks, so a comment
    may hold them; any other control character is still refused."""
    text = "First line\nSecond line\n\nAfter a gap"
    async with _session(server_url, project_file) as client:
        topic = await _base(client)
        await _call(client, "k", "review.comment", {"id": topic, "text": text})
        got = await _call(client, "g", "review.get", {"id": topic})
        assert got["comments"][-1]["text"] == text


async def test_a_comment_keeps_its_tabs(server_url, project_file):
    """F205 (T-248 contract 4): a tab is as harmless as a line break, so a comment may hold one. The comment
    is stored with it, through a save and a reopen, and read back with it."""
    text = "Pier\t3\tcover 35 mm\nPier\t4\tcover 40 mm"
    async with _session(server_url, project_file) as client:
        topic = await _base(client)
        await _call(client, "k", "review.comment", {"id": topic, "text": text})
        assert (await _call(client, "g", "review.get", {"id": topic}))["comments"][-1]["text"] == text
        await _call(client, "s", "project.save")
    async with _session(server_url, project_file) as client:
        assert (await _call(client, "g", "review.get", {"id": topic}))["comments"][-1]["text"] == text


async def test_an_imported_comment_with_a_tab_is_saved_again_unchanged(server_url, project_file, tmp_path):
    """F205: the text of a BCF comment that holds a tab, as the import keeps it, is a comment the app takes
    as it stands."""
    archive = BcfArchive(
        topics=(
            BcfTopic(
                guid=BCF_TOPIC,
                title="Drainage inlet",
                topic_type="Issue",
                status="Open",
                created="2026-12-11T10:00:00Z",
                created_author="outside@example.test",
                comments=(
                    BcfComment(
                        guid=BCF_COMMENT,
                        date="2026-12-11T10:05:00Z",
                        author="outside@example.test",
                        text="inlet\t12\nlevel\t180.25",
                    ),
                ),
            ),
        )
    )
    path = tmp_path / "outside.bcf"
    write_bcf(archive, path)
    async with _session(server_url, project_file) as client:
        await _call(client, "i", "review.import_bcf", {"path": str(path)})
        (row,) = (await _call(client, "l", "review.list"))["topics"]
        imported = (await _call(client, "g", "review.get", {"id": row["id"]}))["comments"][0]["text"]
        assert imported == "inlet\t12\nlevel\t180.25"
        await _call(client, "k", "review.comment", {"id": row["id"], "text": imported})
        comments = (await _call(client, "g", "review.get", {"id": row["id"]}))["comments"]
        assert [comment["text"] for comment in comments] == [imported, imported]


async def test_an_imported_description_with_lines_and_tabs_is_saved_again_unchanged(
    server_url, project_file, tmp_path
):
    """F215 (T-250 contract 3): a BCF import keeps a description's line breaks and tabs, so `review.update`
    checks a description with a comment's rule and saves such a description as it stands."""
    description = "Inlet\t12 is blocked\n\tlevel 180.25, see the photo"
    archive = BcfArchive(
        topics=(
            BcfTopic(
                guid=BCF_TOPIC,
                title="Drainage inlet",
                topic_type="Issue",
                status="Open",
                created="2026-12-11T10:00:00Z",
                created_author="outside@example.test",
                description=description,
            ),
        )
    )
    path = tmp_path / "outside.bcf"
    write_bcf(archive, path)
    async with _session(server_url, project_file) as client:
        await _call(client, "i", "review.import_bcf", {"path": str(path)})
        (row,) = (await _call(client, "l", "review.list"))["topics"]
        imported = (await _call(client, "g", "review.get", {"id": row["id"]}))["description"]
        assert imported == description
        await _call(client, "u", "review.update", {"id": row["id"], "fields": {"description": imported}})
        assert (await _call(client, "g2", "review.get", {"id": row["id"]}))["description"] == description
        created = await _call(client, "c", "review.create", {"title": "Copy", "description": imported})
        assert (await _call(client, "g3", "review.get", {"id": created["id"]}))["description"] == description


async def test_a_topic_is_listed_in_every_variant_and_never_compared(server_url, project_file):
    async with _session(server_url, project_file) as client:
        topic = await _base(client)
        other = (await _call(client, "v", "variant.create", {"name": "B"}))["id"]
        await _call(client, "a", "variant.activate", {"id": other})
        listed = await _call(client, "rl", "review.list")
        assert [row["id"] for row in listed["topics"]] == [topic]
        base = (await _call(client, "vl", "variant.list"))["variants"][0]["id"]
        compared = await _call(client, "cmp", "variant.compare", {"a": base, "b": other})
        assert topic not in json.dumps(compared)


async def test_list_filters_and_sorts_newest_first(server_url, project_file):
    async with _session(server_url, project_file) as client:
        first = (await _call(client, "c1", "review.create", {"title": "A", "labels": ["cover"]}))["id"]
        await _call(client, "c2", "review.create", {"title": "B", "labels": ["structure"]})
        await _call(client, "c3", "review.create", {"title": "C", "status": "Closed"})
        cover = await _call(client, "f1", "review.list", {"label": "cover"})
        assert [row["id"] for row in cover["topics"]] == [first]
        closed = await _call(client, "f2", "review.list", {"status": "Closed"})
        assert len(closed["topics"]) == 1
        everything = await _call(client, "all", "review.list")
        created = [
            (await _call(client, "g", "review.get", {"id": row["id"]}))["created"]
            for row in everything["topics"]
        ]
        assert created == sorted(created, reverse=True)


REFUSALS = [
    ("review.create", {"title": "   "}, "review.bad_title"),
    ("review.create", {"title": "X", "origin": "bcf"}, "review.origin_made_here"),
    ("review.create", {"title": "X", "components": ["not-an-id"]}, "review.id_not_entity"),
    (
        "review.create",
        {"title": "X", "viewpoint": {"camera": {**PIER, "field_of_view": None}}},
        "review.camera_form",
    ),
    (
        "review.create",
        {"title": "X", "viewpoint": {"camera": {**PIER, "direction": [0.0, 0.0, 0.0]}}},
        "review.camera_zero",
    ),
    ("review.create", {"title": "X", "labels": ["a"] * 40}, "review.bad_labels"),
    (
        "review.create",
        {"title": "X", "viewpoint": {"camera": PIER, "snapshot": "f" * 64}},
        "review.snapshot_unknown",
    ),
    ("review.comment", {"id": "TOPIC", "text": "   "}, "review.bad_text"),
    ("review.comment", {"id": "TOPIC", "text": "one\x07two"}, "review.bad_text"),
    ("review.comment", {"id": "TOPIC", "text": "one\r\ntwo"}, "review.bad_text"),
    ("review.comment", {"id": "TOPIC", "text": "one\x0btwo"}, "review.bad_text"),
    ("review.update", {"id": "TOPIC", "fields": {"title": "x\x07"}}, "review.bad_title"),
    ("review.update", {"id": "TOPIC", "fields": {"description": "one\x07two"}}, "review.bad_text"),
    ("review.update", {"id": "TOPIC", "fields": {"description": "one\r\ntwo"}}, "review.bad_text"),
    ("review.update", {"id": "TOPIC", "fields": {"description": "x" * 20000}}, "review.bad_description"),
    ("review.create", {"title": "X", "description": "one\x07two"}, "review.bad_text"),
    ("review.update", {"id": "missing", "fields": {}}, "review.id_not_entity"),
    ("review.update", {"id": "00000000-0000-4000-8000-000000000000", "fields": {}}, "review.unknown_topic"),
    ("review.delete", {"ids": []}, "review.no_ids"),
]


@pytest.mark.parametrize(("method", "params", "key"), REFUSALS, ids=[row[2] for row in REFUSALS])
async def test_a_refusal_is_keyed_and_leaves_the_project_as_it_was(
    server_url, project_file, method, params, key
):
    async with _session(server_url, project_file) as client:
        topic = await _base(client)
        params = json.loads(json.dumps(params).replace("TOPIC", topic))
        before = await _memory(client)
        reply, _ = await client.call("bad", method, params)
        assert reply.type == "err"
        assert reply.error.key == key, reply.error
        assert await _memory(client) == before


async def test_clearing_the_due_date_the_assignee_and_the_pin_undoes_and_redoes_byte_for_byte(
    server_url, project_file
):
    async with _session(server_url, project_file) as client:
        created = await _call(
            client,
            "c0",
            "review.create",
            {
                "title": "Clash",
                "assignee": "a@example.test",
                "due_date": "2027-01-15",
                "pin": [1.0, 2.0, 3.0],
            },
        )
        topic = created["id"]
        before = await _state(client, project_file)
        await _call(
            client,
            "clear",
            "review.update",
            {"id": topic, "fields": {"due_date": None, "assignee": None, "pin": None}},
        )
        after = await _state(client, project_file)
        cleared = await _call(client, "g", "review.get", {"id": topic})
        assert cleared["due_date"] is None and cleared["assignee"] is None and cleared["pin"] is None
        assert after != before
        await _call(client, "u", "history.undo")
        assert await _state(client, project_file) == before
        await _call(client, "r", "history.redo")
        assert await _state(client, project_file) == after


@pytest.mark.parametrize(
    "name", ["title", "topic_type", "status", "priority", "labels", "description", "stage"]
)
async def test_a_null_required_field_is_refused_with_its_key_and_the_project_is_unchanged(
    server_url, project_file, name
):
    async with _session(server_url, project_file) as client:
        topic = await _base(client)
        before = await _memory(client)
        reply, _ = await client.call("bad", "review.update", {"id": topic, "fields": {name: None}})
        assert reply.type == "err"
        assert reply.error.key == "review.field_required", reply.error
        assert reply.error.args == {"field": name}
        assert await _memory(client) == before
