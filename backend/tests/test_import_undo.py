"""T-166 Part B2 (ADR 0013, ADR 0014 §4): imports, re-imports and source removals are commands.

An undo of an import drops its source, its entities, its files in the working store, and the arrays and
file bodies it alone used (at the next save's sweep, once no history entry names them). A redo brings them
back byte for byte from the working copy, without reading the file the import read. A re-import's undo
brings back the earlier GUIDs, overrides and change report. A COYPU archive is one entry through
`commands.group`. The storage amendment's budgets (a source rename on 20,000 objects, an alignment rename's
change set, a save that holds a provider source) are measured here."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from coypu_document import coypub, recorder
from coypu_document.store import StoredFile
from coypu_document.working_copy import WorkingCopy
from coypu_model.sources import FileOrigin, ObjectRecord, ProviderOrigin, SourceKind
from coypu_server import commands, handlers
from fixtures.synthetic.project_wire import FIXTURES, KRALUPY_COYPU, _document, _source_dataset
from test_commands_undo import (  # noqa: F401 (fixtures)
    TABLES,
    _opened,
    kralupy_with_snapshot_file,
    server,
    server_url,
)
from test_context_changes import (
    TX,
    TY,
    _house,
    _houses,
    _three_houses,
    vector_readers,  # noqa: F401 (autouse: the buildings import needs its readers)
)
from test_document_edits import Wire
from test_project_sources import isolated_providers  # noqa: F401 (the provider cache is private to the test)
from test_provider_overpass import overpass  # noqa: F401 (fixtures)

KRALUPY_XML = FIXTURES / "kralupy" / "kralupy_neratovice_092.xml"
ROWS = tuple(table for table in TABLES if table not in ("blob", "file_body"))
"""The tables whose rows an undo puts back as they were. Arrays and bodies stay while a history entry
names them (Contract 7); the save's sweep drops them once none does."""
MB = 1024 * 1024


# --- helpers ----------------------------------------------------------------------------------------------


async def _new() -> Wire:
    wire = Wire()
    await wire.ok("project.new", {"crs": "EPSG:5514"})
    return wire


def _working_path(wire: Wire) -> Path:
    return wire.session.project.working.path


def _table_dump(path: Path, tables: tuple[str, ...]) -> dict[str, list]:
    """The rows of `tables`, sorted, and the project's place, as the database at `path` holds them now."""
    conn = sqlite3.connect(path)
    try:
        dump: dict[str, list] = {}
        for table in tables:
            dump[table] = sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)
        dump["place"] = list(conn.execute("SELECT crs, base_point FROM project").fetchall())
        return dump
    finally:
        conn.close()


def _working(wire: Wire, tables: tuple[str, ...] = ROWS) -> dict[str, list]:
    return _table_dump(_working_path(wire), tables)


def _names(path: Path, table: str, column: str) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        return {row[0] for row in conn.execute(f"SELECT {column} FROM {table}")}
    finally:
        conn.close()


def _journal(path: Path) -> list[tuple[str, str]]:
    """The command and the label of each entry of the history the database at `path` holds."""
    conn = sqlite3.connect(path)
    try:
        return list(conn.execute("SELECT command, label FROM history ORDER BY seq"))
    finally:
        conn.close()


def _last_change_set(path: Path) -> str:
    conn = sqlite3.connect(path)
    try:
        (text,) = conn.execute("SELECT change_set FROM history ORDER BY seq DESC LIMIT 1").fetchone()
        return text if isinstance(text, str) else bytes(text).decode("utf-8")
    finally:
        conn.close()


def _store_files(wire: Wire) -> list[str]:
    """The files of the working store, as paths relative to it."""
    folder = wire.session.project.store.files
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


async def _tile_ids(wire: Wire) -> list[str]:
    tile = await wire.ok("context.tile", {"kind": "buildings", "tx": TX, "ty": TY})
    return sorted(feature["id"] for feature in tile["features"])


async def _memory(wire: Wire) -> dict[str, Any]:
    """What the session shows: the project, its sources and their objects, and the overrides."""
    info = await wire.ok("project.get")
    drop = ("revision", "saved_revision", "dirty", "path", "name", "epoch", "saved_at", "warnings")
    listed = await wire.ok("source.list")
    overrides = await wire.ok("context.overrides", {"source_id": None})
    return {
        "project": {key: value for key, value in info.items() if key not in drop},
        "sources": sorted(listed["sources"], key=lambda item: item["id"]),
        "objects": await _tile_ids(wire),
        "overrides": sorted(overrides["overrides"], key=lambda item: item["object_id"]),
    }


async def _import_houses(wire: Wire, path: Path, reimport_of: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "settings": {"horizontal_crs": "EPSG:5514"},
        "kind": "buildings",
        "path": str(path),
    }
    if reimport_of is not None:
        body["reimport_of"] = reimport_of
    return await wire.ok("import.run", body)


def _dataset(origin, source_id: str, name: str, kind: SourceKind = SourceKind.TERRAIN):
    return replace(_source_dataset(origin, name=name), id=source_id, kind=kind)


# --- acceptance 4: an import's undo and redo ---------------------------------------------------------------


async def test_undoing_an_import_drops_its_source_entities_store_files_and_at_a_save_its_lone_blobs(tmp_path):
    wire = await _new()
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
    before_rows, before_store, before_memory = _working(wire), _store_files(wire), await _memory(wire)
    arrays_before = _names(_working_path(wire), "blob", "id")
    houses = await _import_houses(wire, _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0)))
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})  # shares every array
    assert len(_store_files(wire)) > len(before_store)
    bodies = _names(_working_path(wire), "file_body", "sha256")
    assert bodies  # the houses' file is in the working copy

    await wire.ok("history.undo")
    await wire.ok("history.undo")

    assert _working(wire) == before_rows
    assert _store_files(wire) == before_store  # the claims of the houses' group are gone with it
    assert await _memory(wire) == before_memory
    assert houses["source_id"] not in {item["id"] for item in (await wire.ok("source.list"))["sources"]}
    # the redo entries name the arrays and the body, so they stay until a new command drops those entries
    assert _names(_working_path(wire), "file_body", "sha256") == bodies
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "Renamed"})
    target = tmp_path / "saved.coypub"
    await wire.ok("project.save", {"path": str(target)})
    assert _names(target, "file_body", "sha256") == set()  # the houses' body was the undone import's alone
    assert _names(target, "blob", "id") == arrays_before  # the arrays the first alignment shares are kept


async def test_a_redo_of_an_import_is_byte_identical_and_does_not_read_the_imported_file(tmp_path):
    wire = await _new()
    original = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    await _import_houses(wire, original)
    after_rows = _working(wire, TABLES)
    after_store, after_memory = _store_files(wire), await _memory(wire)
    await wire.ok("history.undo")
    original.unlink()  # the redo reads the bodies the working copy keeps, never this file
    await wire.ok("history.redo")
    assert _working(wire, TABLES) == after_rows
    assert _store_files(wire) == after_store
    assert await _memory(wire) == after_memory


async def test_a_redo_after_a_save_and_a_reopen_rebuilds_the_source_from_the_kept_bodies(tmp_path):
    """The open replaces the project, so no entry of the session is left to put back: the source is read
    again from the bodies of the file, with the GUIDs it had."""
    wire = await _new()
    original = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    await _import_houses(wire, original)
    after_memory = await _memory(wire)
    await wire.ok("history.undo")
    target = tmp_path / "undone.coypub"
    await wire.ok("project.save", {"path": str(target)})
    original.unlink()
    await wire.ok("project.open", {"path": str(target)})
    undone_rows = _working(wire, TABLES)
    await wire.ok("history.redo")
    redone = await _memory(wire)
    assert redone["sources"] == after_memory["sources"]
    assert redone["objects"] == after_memory["objects"]  # the same GUIDs
    await wire.ok("history.undo")
    assert _working(wire, TABLES) == undone_rows


async def test_a_reimports_undo_restores_the_earlier_guids_overrides_and_report(tmp_path):
    wire = await _new()
    first = await _import_houses(wire, _three_houses(tmp_path, "v1.geojson", (8.0, 9.0, 10.0)))
    source_id = first["source_id"]
    second = _houses(
        tmp_path, "v2.geojson", [_house("h0", 0, 12.0), _house("h1", 1, 9.0), _house("h2", 2, 10.0)]
    )
    await _import_houses(wire, second, reimport_of=source_id)
    for object_id in await _tile_ids(wire):
        await wire.ok("context.override", {"object_id": object_id, "hidden": True, "note": object_id[:6]})
    report = (await wire.ok("source.changes", {"source_id": source_id}))["changes"]
    before_rows, before_memory = _working(wire), await _memory(wire)
    # h1 and h2 go, h3 comes, h0 changes
    third = _houses(tmp_path, "v3.geojson", [_house("h0", 0, 15.0), _house("h3", 3, 9.0)])
    reimported = await _import_houses(wire, third, reimport_of=source_id)
    after_rows, after_memory = _working(wire), await _memory(wire)
    assert after_memory["objects"] != before_memory["objects"]
    assert reimported["changes"] != report

    await wire.ok("history.undo")
    assert _working(wire) == before_rows
    assert await _memory(wire) == before_memory  # GUIDs and overrides
    assert (await wire.ok("source.changes", {"source_id": source_id}))["changes"] == report

    await wire.ok("history.redo")
    assert _working(wire) == after_rows
    assert await _memory(wire) == after_memory
    assert (await wire.ok("source.changes", {"source_id": source_id}))["changes"] == reimported["changes"]


async def test_undoing_a_source_removal_brings_back_the_source_its_objects_overrides_and_files(tmp_path):
    wire = await _new()
    houses = _three_houses(tmp_path, "houses.geojson", (8.0, 9.0, 10.0))
    source_id = (await _import_houses(wire, houses))["source_id"]
    object_id = (await _tile_ids(wire))[0]
    await wire.ok("context.override", {"object_id": object_id, "hidden": True})
    kept_rows, kept_store, kept_memory = _working(wire), _store_files(wire), await _memory(wire)
    removed = await wire.ok("source.remove", {"source_id": source_id})
    assert removed["source_id"] == source_id
    gone_rows, gone_memory = _working(wire), await _memory(wire)
    assert gone_memory["sources"] == [] and gone_memory["overrides"] == []
    assert _store_files(wire) == []
    houses.unlink()

    await wire.ok("history.undo")
    assert _working(wire) == kept_rows
    assert _store_files(wire) == kept_store
    assert await _memory(wire) == kept_memory
    await wire.ok("history.redo")
    assert _working(wire) == gone_rows
    assert await _memory(wire) == gone_memory


async def test_undo_of_the_first_landxml_import_puts_back_the_place_and_redo_sets_it_again():
    wire = await _new()
    empty_rows, empty_memory = _working(wire), await _memory(wire)
    assert empty_memory["project"]["base_point"] is None
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
    placed_rows, placed_memory = _working(wire), await _memory(wire)
    assert placed_memory["project"]["base_point"] is not None
    await wire.ok("history.undo")
    assert _working(wire) == empty_rows
    assert await _memory(wire) == empty_memory
    await wire.ok("history.redo")
    assert _working(wire) == placed_rows
    assert await _memory(wire) == placed_memory


# --- amendment item 4: a COYPU archive is one entry --------------------------------------------------------


async def test_a_coypu_archive_is_one_history_entry_with_one_undo():
    wire = await _new()
    empty_rows, empty_memory = _working(wire), await _memory(wire)
    imported = await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    assert imported["runs"] and imported["alignments"]
    full_rows, full_memory = _working(wire), await _memory(wire)
    assert _journal(_working_path(wire)) == [("import.coypu", "Import COYPU project")]
    await wire.ok("history.undo")
    assert _working(wire) == empty_rows
    assert await _memory(wire) == empty_memory
    await wire.ok("history.redo")
    assert _working(wire) == full_rows
    assert await _memory(wire) == full_memory


async def test_the_journal_of_an_import_keeps_no_local_path():
    """The saved file holds the journal, so an import's entry keeps what was asked, never where from."""
    wire = await _new()
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
    await wire.ok("import.coypu", {"path": str(KRALUPY_COYPU)})
    conn = sqlite3.connect(_working_path(wire))
    try:
        journal = conn.execute("SELECT command, params FROM history ORDER BY seq").fetchall()
    finally:
        conn.close()
    assert [command for command, _params in journal] == ["import.landxml", "import.coypu"]
    landxml, coypu = (json.loads(params) for _command, params in journal)
    assert landxml == {"crs": "EPSG:5514"}
    # a group keeps each part's parameters: alignments, stops, runs, kept engine sources (T-170 B2c)
    assert [json.loads(part) for part in coypu] == [{}, {}, {}, {}]
    for _command, params in journal:
        assert KRALUPY_XML.name not in params and KRALUPY_COYPU.name not in params


async def test_a_group_whose_last_part_fails_records_nothing_and_leaves_memory_as_the_working_copy(
    monkeypatch,
):
    """The alignments and the stops were joined to the group before the runs part failed: the group puts
    them back from the working copy, which still holds the state before the archive."""
    wire = await _new()
    empty_rows, empty_memory = _working(wire), await _memory(wire)

    def broken(*_args, **_kwargs):
        raise RuntimeError("the runs part failed")

    monkeypatch.setattr(handlers, "_run_summary", broken)
    reply, _blobs, _events = await wire.call("import.coypu", {"path": str(KRALUPY_COYPU)})
    assert reply.type == "err"
    assert _journal(_working_path(wire)) == []
    assert _working(wire) == empty_rows
    assert await _memory(wire) == empty_memory
    project = wire.session.project
    document = handlers._snapshot(project)
    assert recorder.make_changes(project.working.open(), document, handlers._memory_keys(document)) == ()


async def test_a_nested_group_joins_the_outer_one():
    wire = await _new()
    async with commands.group("outer"):
        async with commands.group("inner"):
            await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
        await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
    assert _journal(_working_path(wire)) == [("import.landxml", "outer")]
    assert len((await wire.ok("project.get"))["alignments"]) == 2
    await wire.ok("history.undo")
    assert (await wire.ok("project.get"))["alignments"] == []


def test_a_step_deletes_every_group_before_it_inserts_any(tmp_path):
    """A unique index that spans groups (T-167's one preferred variant) holds while a change moves a value
    from one group to another: `apply_all` deletes the rows of every group before it inserts any. Here two
    sources swap their names under a unique index on the name; applied one group at a time, the swap
    collides."""
    origin = FileOrigin((), ())
    first = coypub.StoredSource(_dataset(origin, "a", "First"))
    second = coypub.StoredSource(_dataset(origin, "b", "Second"))
    target = tmp_path / "swap.coypub"
    coypub.write_document(target, _document(sources={"a": first, "b": second}))
    swapped = [
        (
            (recorder.SOURCE, "a"),
            tuple(coypub.source_images("a", replace(first, dataset=_dataset(origin, "a", "Second")))),
        ),
        (
            (recorder.SOURCE, "b"),
            tuple(coypub.source_images("b", replace(second, dataset=_dataset(origin, "b", "First")))),
        ),
    ]
    conn = sqlite3.connect(target, isolation_level=None)
    try:
        conn.execute("CREATE UNIQUE INDEX one_name ON source_dataset (json_extract(data, '$.dataset.name'))")
        conn.execute("BEGIN")
        with pytest.raises(sqlite3.IntegrityError):
            for key, images in swapped:
                recorder.apply(conn, key, images)
        conn.execute("ROLLBACK")
        conn.execute("BEGIN")
        recorder.apply_all(conn, swapped)
        conn.execute("COMMIT")
        names = dict(conn.execute("SELECT id, json_extract(data, '$.dataset.name') FROM source_dataset"))
    finally:
        conn.close()
    assert names == {"a": "Second", "b": "First"}


# --- item 4: a body is keyed by the bytes stored -----------------------------------------------------------


def test_an_as_read_body_is_keyed_by_its_bytes_and_never_takes_the_genuine_body_of_its_digest(tmp_path):
    """Two sources: `genuine` holds bytes A under their digest; `as_read` declares the digest of A but holds
    bytes B, as a snapshot read from a provider that sent other bytes holds them. Each body is stored under
    the digest of the bytes written, so neither source reads the other's bytes, in either order."""
    genuine_bytes, read_bytes = b"genuine body\n" * 100, b"as-read body, other bytes\n" * 50
    genuine_digest = hashlib.sha256(genuine_bytes).hexdigest()
    read_digest = hashlib.sha256(read_bytes).hexdigest()
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    genuine_path, read_path = tmp_path / "a" / "data.json", tmp_path / "b" / "data.json"
    genuine_path.write_bytes(genuine_bytes)
    read_path.write_bytes(read_bytes)
    genuine = coypub.StoredSource(
        dataset=_dataset(FileOrigin(("data.json",), (genuine_digest,)), "g", "genuine"),
        files=(StoredFile("data.json", genuine_digest, len(genuine_bytes), path=genuine_path),),
    )
    as_read = coypub.StoredSource(
        dataset=_dataset(ProviderOrigin("osm-overpass", "{}", (genuine_digest,)), "r", "as read"),
        files=(StoredFile("data.json", genuine_digest, len(read_bytes), path=read_path, body=read_digest),),
    )
    for order, sources in (
        ("genuine first", {"g": genuine, "r": as_read}),
        ("as read first", {"r": as_read, "g": genuine}),
    ):
        target = tmp_path / f"{order}.coypub"
        coypub.write_document(target, _document(sources=sources))
        conn = sqlite3.connect(target)
        try:
            bodies = dict(conn.execute("SELECT sha256, data FROM file_body"))
            keys = dict(conn.execute("SELECT source_id, body FROM source_file"))
        finally:
            conn.close()
        assert {key: hashlib.sha256(data).hexdigest() for key, data in bodies.items()} == {
            genuine_digest: genuine_digest,
            read_digest: read_digest,
        }, order
        assert keys == {"g": genuine_digest, "r": read_digest}, order


def test_a_body_whose_bytes_are_not_its_key_is_refused(tmp_path):
    data = tmp_path / "data.json"
    data.write_bytes(b"one")
    wrong = StoredFile("data.json", hashlib.sha256(b"two").hexdigest(), 3, path=data)
    stored = coypub.StoredSource(
        dataset=_dataset(FileOrigin(("data.json",), (wrong.sha256,)), "w", "wrong"), files=(wrong,)
    )
    with pytest.raises(coypub.ProjectFileError, match="changed"):
        coypub.write_document(tmp_path / "wrong.coypub", _document(sources={"w": stored}))


# --- the storage amendment's budgets -----------------------------------------------------------------------


async def test_a_source_rename_on_20000_objects_commits_undoes_and_redoes_each_under_50_ms(tmp_path):
    """Amendment item 1: a source edit images one header row, never the objects. Medians of five."""
    objects = tuple(ObjectRecord(f"way/{n}", f"{n:032x}", f"{n:064x}") for n in range(20_000))
    dataset = _dataset(ProviderOrigin("osm-overpass", "{}", ()), "big", "buildings", SourceKind.BUILDINGS)
    path = tmp_path / "big.coypub"
    big = coypub.StoredSource(dataset=replace(dataset, objects=objects))
    coypub.write_document(path, _document(sources={"big": big}))
    wire = await _new()
    await wire.ok("project.open", {"path": str(path)})
    timings: dict[str, list[float]] = {"commit": [], "undo": [], "redo": []}
    for index in range(5):
        for label, method, params in (
            ("commit", "source.update", {"source_id": "big", "name": f"Renamed {index}"}),
            ("undo", "history.undo", None),
            ("redo", "history.redo", None),
        ):
            started = time.perf_counter()
            await wire.ok(method, params)
            timings[label].append(time.perf_counter() - started)
    medians = {label: statistics.median(values) for label, values in timings.items()}
    print(
        "source rename on 20,000 objects, median of 5: "
        + ", ".join(f"{label} {seconds * 1000:.1f} ms" for label, seconds in medians.items())
    )
    assert _journal(_working_path(wire))[-1][0] == "source.update"
    assert list(json.loads(_last_change_set(_working_path(wire)))) == ["source:big"]  # no object row
    assert all(seconds < 0.050 for seconds in medians.values()), medians


async def test_a_rename_of_the_kralupy_alignment_writes_a_change_set_under_2_kb():
    """Amendment item 2: the alignment's arrays and its geometry are named by their hash in the row images,
    never copied into the change set."""
    wire = await _new()
    await wire.ok("import.landxml", {"path": str(KRALUPY_XML), "crs": "EPSG:5514"})
    alignment_id = (await wire.ok("project.get"))["alignments"][0]["alignment_id"]
    await wire.ok("alignment.update", {"alignment_id": alignment_id, "name": "Renamed"})
    change_set = _last_change_set(_working_path(wire))
    size = len(change_set.encode("utf-8"))
    print(f"Kralupy alignment rename: change set of {size} bytes")
    assert size < 2048
    assert {name for name in _names(_working_path(wire), "blob", "id") if name in change_set}


async def test_a_save_writes_no_row_into_the_working_copy(
    server_url,  # noqa: F811
    kralupy_with_snapshot_file,  # noqa: F811
    monkeypatch,
):
    """Amendment item 3: a save of a project that holds a provider snapshot copies the working copy with
    the backup API; it never writes the copy again from memory."""
    path, ids = kralupy_with_snapshot_file
    writes: list[str] = []
    for name in ("insert_rows", "write_database"):
        real = getattr(coypub, name)

        def counted(*args, _real=real, _name=name, **kwargs):
            writes.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(coypub, name, counted)
    async with _opened(server_url, path) as client:
        await client.ok("c", "source.update", {"source_id": ids["snapshot"], "name": "renamed"})
        writes.clear()
        await client.ok("s", "project.save")
    assert writes == []


@pytest.mark.slow
def test_a_save_of_a_100_mb_project_holding_a_provider_source_takes_under_2_seconds(tmp_path):
    """Amendment item 3: the project of B1's item 7, with its 100 MB body held by a provider snapshot.
    Run it with `-m slow`; the time is printed."""
    bulk = tmp_path / "bulk.json"
    block = bytes(range(256)) * (4 * 1024)
    with bulk.open("wb") as handle:
        for _ in range(100):
            handle.write(block)
    digest = hashlib.sha256(bulk.read_bytes()).hexdigest()
    stored = coypub.StoredSource(
        dataset=_dataset(ProviderOrigin("osm-overpass", "{}", (digest,)), "s1", "snapshot"),
        files=(StoredFile(name="bulk.json", sha256=digest, size=bulk.stat().st_size, path=bulk),),
    )
    project_file = tmp_path / "big.coypub"
    coypub.write_document(project_file, _document(name="big", sources={"s1": stored}))
    folder = tmp_path / "working"
    folder.mkdir()
    working = WorkingCopy.from_file(project_file, folder)
    target = tmp_path / "saved.coypub"
    started = time.perf_counter()
    working.publish(target, "big", coypub.now_iso())
    elapsed = time.perf_counter() - started
    working.remove()
    print(f"save of a {target.stat().st_size / MB:.0f} MB project holding a provider source: {elapsed:.2f} s")
    assert target.stat().st_size >= 100 * MB
    assert elapsed < 2.0


async def test_undo_and_redo_of_the_kralupy_context_imports_take_under_1_second(
    server_url,  # noqa: F811
    kralupy_with_snapshot_file,  # noqa: F811
):
    """Acceptance 6: the OSM snapshot import, the COYPU archive and the terrain import of the Kralupy
    project are undone after a reopen, each under 1 s. Their redos are timed twice: in the same session,
    which puts back the entries the undos retired, and after a save and a reopen, where nothing is left to
    put back and each source is read again from the bodies the file keeps."""
    path, _ids = kralupy_with_snapshot_file
    commands_made = [command for command, _label in _journal(path)]
    assert commands_made == ["import.run", "import.coypu", "import.run"]
    timings: list[tuple[str, float]] = []
    async with _opened(server_url, path) as client:
        for index, command in enumerate(reversed(commands_made)):
            started = time.perf_counter()
            await client.ok(f"u{index}", "history.undo")
            timings.append((f"undo {command}", time.perf_counter() - started))
        await client.ok("s", "project.save")
        for index, command in enumerate(commands_made):
            started = time.perf_counter()
            await client.ok(f"r{index}", "history.redo")
            timings.append((f"redo {command}", time.perf_counter() - started))
    async with _opened(server_url, path) as client:  # the save above kept every entry undone
        for index, command in enumerate(commands_made):
            started = time.perf_counter()
            await client.ok(f"r{index}", "history.redo")
            timings.append((f"redo after a reopen {command}", time.perf_counter() - started))
    print(
        "Kralupy context imports: "
        + ", ".join(f"{label} {seconds * 1000:.0f} ms" for label, seconds in timings)
    )
    assert all(seconds < 1.0 for _label, seconds in timings), timings
