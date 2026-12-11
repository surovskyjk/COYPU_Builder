"""T-166 Part B1: the undo journal is kept in the project file (schema 2), so it survives a save and a reopen,
and an undo stops at an entry the journal did not record as a command (the imports, until T-166 B2)."""

from __future__ import annotations

import hashlib
import sqlite3
import statistics
import time

import pytest
from websockets.asyncio.client import connect

from coypu_document import coypub, history
from coypu_document.store import StoredFile
from coypu_document.working_copy import WorkingCopy
from coypu_model.sources import FileOrigin
from fixtures.synthetic.project_wire import _document, _source_dataset
from test_commands_undo import (  # noqa: F401 (fixtures)
    _opened,
    edit_file,
    kralupy_with_snapshot_file,
    server,
    server_url,
)
from test_context_changes import (  # noqa: F401
    _call,
    _house,
    _houses,
    _import,
    _open,
    _three_houses,
    vector_readers,
)
from test_project_sources import isolated_providers  # noqa: F401 (the provider cache is private to the test)
from test_provider_overpass import overpass  # noqa: F401 (fixtures)


def _rows(path, table: str) -> int:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


async def test_the_journal_and_its_cursor_survive_a_save_and_a_reopen(server_url, edit_file):  # noqa: F811
    path, ids = edit_file
    async with _opened(server_url, path) as client:
        await client.ok("c1", "source.update", {"source_id": ids["source"], "name": "one"})
        await client.ok("c2", "alignment.update", {"alignment_id": ids["alignment"], "name": "two"})
        await client.ok("u", "history.undo")
        before = await client.ok("h1", "history.list")
        await client.ok("s", "project.save")
    assert _rows(path, "history") == len(before["entries"]) == 4
    async with _opened(server_url, path) as client:
        after = await client.ok("h2", "history.list")
        assert after == before
        await client.ok("r", "history.redo")
        redone = await client.ok("h3", "history.list")
        assert redone["cursor"] == 4
        assert all(entry["applied"] for entry in redone["entries"])


async def test_an_undo_stops_at_an_untracked_entry(server_url, edit_file):  # noqa: F811
    """An entry no command made (an import of a file from T-166 B1, before imports were commands) cannot be
    undone, and the journal stops there. The imports of this version are commands: see test_import_undo."""
    path, ids = edit_file
    holder = sqlite3.connect(path)
    holder.execute(
        "UPDATE history SET change_set = ? WHERE command = 'import.coypu'",
        (history.untracked_change_set("import.coypu"),),
    )
    holder.commit()
    holder.close()
    async with _opened(server_url, path) as client:
        await client.ok("c1", "source.update", {"source_id": ids["source"], "name": "one"})
        await client.ok("u1", "history.undo")  # undoes the one change: the cursor is now at the import
        reply, _ = await client.call("u2", "history.undo")  # the import was not a command
        assert reply.type == "err"
        assert reply.error.code == "E_BAD_PARAMS"
        assert "cannot be undone: it was not made by a command" in reply.error.message


async def test_the_change_report_of_a_reimport_is_kept_through_a_save_a_close_and_a_reopen(
    server_url,  # noqa: F811 (fixture)
    tmp_path,
    vector_readers,  # noqa: F811 (the vector readers the buildings import needs)
):
    """T-166 B1, item 5: import, change the file, re-import, save, close the project and reopen it.
    The report the re-import gave is the report the reopened project holds, and it is not shown as changed
    on the open."""
    target = tmp_path / "reports.coypub"
    async with connect(server_url) as ws:
        await _open(ws)
        first = await _import(ws, "i", "buildings", _three_houses(tmp_path, "a.geojson", (9.0, 9.0, 9.0)))
        source_id = first["source_id"]
        changed_file = _houses(
            tmp_path,
            "b.geojson",
            [_house("h0", 0, 12.0), _house("h1", 1, 9.0), _house("h2", 2, 9.0), _house("h3", 3, 9.0)],
        )
        reimported = await _import(ws, "r", "buildings", changed_file, source_id)
        report = reimported["changes"]
        assert (report["added_count"], report["changed_count"], report["removed_count"]) == (1, 1, 0)
        saved, _ = await _call(ws, "s", "project.save", {"path": str(target)})
        assert saved.type == "res", saved.error
        closed, _ = await _call(ws, "n", "project.new", {"crs": "EPSG:5514"})  # closes the project
        assert closed.type == "res", closed.error
        opened, _ = await _call(ws, "o", "project.open", {"path": str(target)})
        assert opened.type == "res", opened.error
        assert opened.result["dirty"] is False
        assert not [w for w in opened.result["warnings"] if "read differently" in w]
        kept, _ = await _call(ws, "c", "source.changes", {"source_id": source_id})
        assert kept.type == "res", kept.error
        assert kept.result["changes"] == report


# --- item 7: the cost of a save (reported with numbers; the 100 MB save is marked slow) --------------------

MB = 1024 * 1024


@pytest.mark.slow
def test_a_save_of_a_100_mb_project_takes_under_2_seconds(tmp_path):
    """T-166 B1, item 7: a project of 100 MB (one synthetic 100 MB source file, stored as an imported file is)
    is saved by copying its working copy with the backup API, synced and replaced atomically. Run it with
    `-m slow`; the time is printed."""
    bulk = tmp_path / "bulk.bin"
    block = bytes(range(256)) * (4 * 1024)  # 1 MiB of synthetic bytes
    with bulk.open("wb") as handle:
        for _ in range(100):
            handle.write(block)
    digest = hashlib.sha256(bulk.read_bytes()).hexdigest()
    origin = FileOrigin(("bulk.bin",), (digest,))
    stored = coypub.StoredSource(
        dataset=_source_dataset(origin, name="bulk"),
        files=(StoredFile(name="bulk.bin", sha256=digest, size=bulk.stat().st_size, path=bulk),),
    )
    project_file = tmp_path / "big.coypub"
    coypub.write_document(project_file, _document(name="big", sources={"s1": stored}))
    assert project_file.stat().st_size >= 100 * MB

    folder = tmp_path / "working"
    folder.mkdir()
    working = WorkingCopy.from_file(project_file, folder)
    target = tmp_path / "saved.coypub"
    started = time.perf_counter()
    working.publish(target, "big", coypub.now_iso())
    elapsed = time.perf_counter() - started
    working.remove()
    print(f"item 7: save of a {target.stat().st_size / MB:.0f} MB project took {elapsed:.2f} s")
    assert target.stat().st_size >= 100 * MB
    assert elapsed < 2.0


async def test_a_save_with_and_without_a_provider_snapshot_source_is_timed(
    server_url,  # noqa: F811 (fixture)
    edit_file,  # noqa: F811 (fixture)
    kralupy_with_snapshot_file,  # noqa: F811 (fixture)
):
    """T-166 B1, item 7: the cost of a save of the same Kralupy project with a terrain source, with and
    without an OSM snapshot source. Since T-166 B2 a snapshot's bodies are in the working copy, so both saves
    copy it as it is. The medians of five saves are printed; nothing is asserted but that each save succeeds
    (the budget is enforced by the save test of a 100 MB project holding a provider source, in
    `test_import_undo.py`)."""
    timings: dict[str, float] = {}
    for label, (path, _ids) in (
        ("without a snapshot", edit_file),
        ("with an OSM snapshot", kralupy_with_snapshot_file),
    ):
        saves = []
        async with _opened(server_url, path) as client:
            for index in range(5):
                started = time.perf_counter()
                await client.ok(f"s{index}", "project.save")
                saves.append(time.perf_counter() - started)
        timings[label] = statistics.median(saves)
    print(
        "item 7: save median of 5, "
        + ", ".join(f"{label} {seconds * 1000:.0f} ms" for label, seconds in timings.items())
    )
    assert set(timings) == {"without a snapshot", "with an OSM snapshot"}
