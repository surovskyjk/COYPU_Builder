"""T-166 Part A, acceptance criterion 1 and the version check: schema 2, its migration from schema 1,
and the reader's refusals. The Phase 1 layout is rebuilt in each test from the schema-1 DDL the Phase 1
writer used."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path

import pytest

from coypu_document import coypub, migrations
from coypu_document.store import StoredFile
from coypu_kinematics.run import Stop
from coypu_model.sources import FileOrigin, ImportSettings, ObjectRecord, SourceDataset, SourceKind

# The schema-1 DDL, as the Phase 1 writer (ADR 0005 addendum, T-145) created it. Frozen here on purpose.
V1_SCHEMA: tuple[str, ...] = (
    "CREATE TABLE project ( id TEXT NOT NULL, name TEXT NOT NULL, schema_version INTEGER NOT NULL, "
    "app TEXT NOT NULL, tool_version TEXT NOT NULL, crs TEXT, base_point TEXT, created_at TEXT NOT NULL, "
    "saved_at TEXT NOT NULL)",
    "CREATE TABLE entity ( id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, data TEXT NOT NULL)",
    "CREATE TABLE blob ( id TEXT PRIMARY KEY, dtype TEXT NOT NULL, shape TEXT NOT NULL, data BLOB NOT NULL)",
    "CREATE TABLE source_dataset (id TEXT PRIMARY KEY, data TEXT NOT NULL)",
    "CREATE TABLE source_file ( source_id TEXT NOT NULL, ordinal INTEGER NOT NULL, name TEXT NOT NULL, "
    "sha256 TEXT NOT NULL, size INTEGER NOT NULL, data BLOB NOT NULL, companion_of INTEGER NULL, "
    "PRIMARY KEY (source_id, ordinal))",
)
V1_TABLES = ("project", "entity", "blob", "source_dataset", "source_file")
V2_TABLES = (
    *V1_TABLES,
    *("variant", "history", "stage", "wbs", "ifc_map", "definition", "source_object", "file_body"),
)
DESIGN_KIND = "synthetic_design"  # a design entity kind the test adds to the registry; Phase 1 has none


def _document(**extra) -> coypub.ProjectDocument:
    values: dict = {
        "project_id": "p-schema2",
        "name": "schema",
        "created_at": "2026-12-01T00:00:00+00:00",
        "saved_at": None,
        "crs": None,
        "base_point": None,
        "alignments": {},
        "runs": {},
        "trainsets": {},
        "stops": (Stop(station_m=10.0, dwell_s=5.0),),
        "sources": {},
    }
    values.update(extra)
    return coypub.ProjectDocument(**values)


def _content(document: coypub.ProjectDocument) -> tuple:
    """Everything a save must keep, except the save time."""
    return (
        document.project_id,
        document.name,
        document.created_at,
        document.crs,
        document.base_point,
        document.stops,
        document.variants,
        document.revision,
        document.history_cursor,
        document.alignments,
        document.runs,
        document.trainsets,
        document.sources,
        document.overrides,
    )


def _phase1_file(
    path: Path, document: coypub.ProjectDocument, bodies: dict[str, bytes] | None = None
) -> None:
    """A schema-1 file with the rows of `document`: the Phase 1 layout, filled from a schema-2 write. A
    source's objects go back into its record, and each file's bytes into its row, as the Phase 1 writer
    kept them. `bodies` replaces the bytes of a file by its name, so a row can hold bytes its digest does not
    match."""
    staging = path.with_name(path.name + ".rows")
    coypub.write_document(staging, document)
    conn = sqlite3.connect(path)
    try:
        for statement in V1_SCHEMA:
            conn.execute(statement)
        conn.execute("ATTACH DATABASE ? AS rows", (str(staging),))
        for table in ("project", "entity", "blob"):
            names = ", ".join(row[1] for row in conn.execute(f"PRAGMA main.table_info({table})"))
            conn.execute(f"INSERT INTO main.{table} ({names}) SELECT {names} FROM rows.{table}")
        for source_id, text in conn.execute("SELECT id, data FROM rows.source_dataset").fetchall():
            value = json.loads(text)
            value["dataset"]["objects"] = [
                json.loads(record)
                for (record,) in conn.execute(
                    "SELECT data FROM rows.source_object WHERE source_id = ? ORDER BY rowid", (source_id,)
                )
            ]
            conn.execute(
                "INSERT INTO main.source_dataset (id, data) VALUES (?, ?)", (source_id, json.dumps(value))
            )
        conn.execute(
            "INSERT INTO main.source_file (source_id, ordinal, name, sha256, size, data, companion_of)"
            " SELECT f.source_id, f.ordinal, f.name, f.sha256, f.size, b.data, f.companion_of"
            " FROM rows.source_file f JOIN rows.file_body b ON b.sha256 = f.body"
        )
        for name, data in (bodies or {}).items():
            conn.execute("UPDATE main.source_file SET data = ? WHERE name = ?", (data, name))
        conn.execute("UPDATE main.project SET schema_version = 1")
        conn.commit()
        conn.execute("DETACH DATABASE rows")
    finally:
        conn.close()
    staging.unlink()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _columns(conn: sqlite3.Connection, table: str) -> list[tuple]:
    return [tuple(row[1:]) for row in conn.execute(f"PRAGMA table_info({table})")]


def _migrated_copy(path: Path) -> sqlite3.Connection:
    """The file's rows in memory, upgraded by the migration chain: the copy the reader works on."""
    source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    copy = sqlite3.connect(":memory:")
    try:
        source.backup(copy)
    finally:
        source.close()
    migrations.upgrade(copy, 1)
    return copy


# --- a fresh schema-2 file --------------------------------------------------------------------------------


def test_a_fresh_file_is_schema_2_with_the_base_variant_and_the_new_tables(tmp_path):
    target = tmp_path / "fresh.coypub"
    coypub.write_document(target, _document())
    conn = sqlite3.connect(target)
    try:
        header = conn.execute("SELECT schema_version, revision, history_cursor FROM project").fetchone()
        assert header == (2, 0, 0)
        variants = conn.execute("SELECT id, name, preferred, parent_id, note FROM variant").fetchall()
        assert variants == [(migrations.base_variant_id("p-schema2"), "Base", 1, None, "")]
        for table in ("history", "stage", "wbs", "ifc_map", "definition"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,), table
        rows = conn.execute(
            "SELECT kind, variant_id, lineage, status, stage_id, layer, wbs_id, provenance, props FROM entity"
        ).fetchall()
        assert rows and all(row[1:] == (None,) * 8 for row in rows)  # every Phase 1 row is context
    finally:
        conn.close()


def test_the_entity_table_has_the_adr_columns_and_a_status_check(tmp_path):
    target = tmp_path / "fresh.coypub"
    coypub.write_document(target, _document())
    conn = sqlite3.connect(target)
    try:
        names = [row[1] for row in conn.execute("PRAGMA table_info(entity)")]
        assert names == [
            "id",
            "kind",
            "parent",
            "data",
            "variant_id",
            "lineage",
            "status",
            "stage_id",
            "layer",
            "wbs_id",
            "provenance",
            "props",
        ]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO entity (id, kind, data, status) VALUES ('x', 'k', '{}', 'bogus')")
    finally:
        conn.close()


# --- the migration, criterion 1 ---------------------------------------------------------------------------


def test_a_phase1_file_migrates_to_the_same_tables_as_a_fresh_one(tmp_path):
    fresh = tmp_path / "fresh.coypub"
    phase1 = tmp_path / "phase1.coypub"
    coypub.write_document(fresh, _document())
    _phase1_file(phase1, _document())
    migrated = _migrated_copy(phase1)
    reference = sqlite3.connect(fresh)
    try:
        for table in V2_TABLES:
            assert _columns(migrated, table) == _columns(reference, table), table
    finally:
        migrated.close()
        reference.close()


def _source_document(tmp_path: Path, objects: int = 3) -> coypub.ProjectDocument:
    """A project with one file source: two files on disk, and `objects` object records."""
    files = []
    for name, data in (("terrain.las", b"las bytes"), ("terrain.prj", b"prj bytes")):
        disk = tmp_path / name
        disk.write_bytes(data)
        companion = None if name.endswith(".las") else 0
        files.append(StoredFile(name, hashlib.sha256(data).hexdigest(), len(data), companion, disk))
    dataset = SourceDataset(
        id="s1",
        kind=SourceKind.TERRAIN,
        name="terrain",
        format_id="las",
        origin=FileOrigin(paths=("terrain.las",), sha256=(files[0].sha256,)),
        settings=ImportSettings(horizontal_crs="EPSG:5514"),
        declared_crs="EPSG:5514",
        effective_crs="EPSG:5514",
        transformation="none",
        transformation_accuracy_m=None,
        licence="CC0",
        attribution="test",
        imported_at="2026-12-01T00:00:00+00:00",
        tool_version="0.1.0",
        objects=tuple(ObjectRecord(f"k{n}", f"o{n}", f"h{n}") for n in range(objects)),
    )
    return _document(sources={"s1": coypub.StoredSource(dataset, files=tuple(files))})


def _rows(conn: sqlite3.Connection, table: str) -> list[tuple]:
    return sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)


def test_a_phase1_source_migrates_to_the_rows_a_fresh_write_gives(tmp_path):
    """T-166 B2 (the amendment, item 1): the migration splits a source's record into its header and one
    row per object, and moves each file's bytes into `file_body` under their SHA-256, exactly as a fresh write
    lays them out."""
    fresh = tmp_path / "fresh.coypub"
    phase1 = tmp_path / "phase1.coypub"
    coypub.write_document(fresh, _source_document(tmp_path))
    _phase1_file(phase1, _source_document(tmp_path))
    migrated = _migrated_copy(phase1)
    reference = sqlite3.connect(fresh)
    try:
        for table in ("source_dataset", "source_object", "source_file", "file_body"):
            assert _rows(migrated, table) == _rows(reference, table), table
        assert len(_rows(migrated, "source_object")) == 3
        header = json.loads(migrated.execute("SELECT data FROM source_dataset").fetchone()[0])
        assert header["dataset"]["objects"] == []
    finally:
        migrated.close()
        reference.close()


def test_a_phase1_body_whose_bytes_differ_from_its_digest_is_keyed_by_its_bytes(tmp_path):
    """T-166 B2, item 4: a Phase 1 row whose bytes are not its recorded digest (a body kept as it was read) is
    moved under the digest of its bytes, so it can never stand for the bytes its recorded digest names."""
    phase1 = tmp_path / "phase1.coypub"
    other = b"prj bytez"  # the size of the recorded file, other bytes
    _phase1_file(phase1, _source_document(tmp_path), bodies={"terrain.prj": other})
    migrated = _migrated_copy(phase1)
    try:
        recorded, body = migrated.execute(
            "SELECT sha256, body FROM source_file WHERE name = 'terrain.prj'"
        ).fetchone()
        assert recorded == hashlib.sha256(b"prj bytes").hexdigest()
        assert body == hashlib.sha256(other).hexdigest()
        keys = {key: bytes(data) for key, data in migrated.execute("SELECT sha256, data FROM file_body")}
        assert keys[body] == other
        assert recorded not in keys
        assert all(hashlib.sha256(data).hexdigest() == key for key, data in keys.items())
    finally:
        migrated.close()


def test_a_phase1_file_opens_migrated_with_its_content_and_the_base_variant(tmp_path):
    target = tmp_path / "phase1.coypub"
    _phase1_file(target, _document())
    before = _sha(target)
    document = coypub.read_document(target)
    assert document.stops == (Stop(station_m=10.0, dwell_s=5.0),)
    assert [(v.id, v.name, v.preferred) for v in document.variants] == [
        (migrations.base_variant_id("p-schema2"), "Base", True)
    ]
    assert (document.revision, document.history_cursor) == (0, 0)
    assert _sha(target) == before  # the file on disk changes only when the user saves


def test_a_phase1_file_saved_again_reopens_with_equal_content_at_schema_2(tmp_path):
    original = tmp_path / "phase1.coypub"
    _phase1_file(original, _document())
    opened = coypub.read_document(original)
    saved = tmp_path / "saved.coypub"
    coypub.write_document(saved, opened)
    reopened = coypub.read_document(saved)
    assert _content(reopened) == _content(opened)
    conn = sqlite3.connect(saved)
    try:
        assert conn.execute("SELECT schema_version FROM project").fetchone() == (2,)
    finally:
        conn.close()


def test_a_migrated_base_variant_keeps_its_id_across_opens(tmp_path):
    target = tmp_path / "phase1.coypub"
    _phase1_file(target, _document())
    first = coypub.read_document(target).variants[0].id
    assert first == coypub.read_document(target).variants[0].id == migrations.base_variant_id("p-schema2")


# --- the design-row rule, the mutant target ---------------------------------------------------------------


def _phase1_file_with_row(tmp_path: Path, row_id: str, kind: str) -> Path:
    target = tmp_path / "design.coypub"
    _phase1_file(target, _document())
    conn = sqlite3.connect(target)
    conn.execute("INSERT INTO entity (id, kind, parent, data) VALUES (?, ?, NULL, '{}')", (row_id, kind))
    conn.commit()
    conn.close()
    return target


def test_a_design_row_gets_the_base_variant_and_status_existing_and_context_rows_get_neither(
    tmp_path, monkeypatch
):
    target = _phase1_file_with_row(tmp_path, "design-1", DESIGN_KIND)
    monkeypatch.setattr(migrations, "DESIGN_KINDS_AT_2", frozenset({DESIGN_KIND}))
    copy = _migrated_copy(target)
    try:
        design = copy.execute("SELECT variant_id, status FROM entity WHERE id = 'design-1'").fetchone()
        assert design == (migrations.base_variant_id("p-schema2"), "existing")
        context = copy.execute("SELECT variant_id, status FROM entity WHERE kind = 'stops'").fetchone()
        assert context == (None, None)
    finally:
        copy.close()


def test_a_row_the_migration_gives_a_variant_starts_its_own_lineage(tmp_path):
    target = _phase1_file_with_row(tmp_path, "design-7", "alignment_design")
    copy = _migrated_copy(target)
    try:
        row = copy.execute("SELECT variant_id, lineage, status FROM entity WHERE id = 'design-7'").fetchone()
        assert row == (migrations.base_variant_id("p-schema2"), "design-7", "existing")
        # every row the step gave a variant has a lineage, and it is the row's own id
        rows = copy.execute("SELECT id, lineage FROM entity WHERE variant_id IS NOT NULL").fetchall()
        assert rows == [("design-7", "design-7")]
        context = copy.execute("SELECT lineage FROM entity WHERE kind = 'stops'").fetchone()
        assert context == (None,)
    finally:
        copy.close()


def test_the_step_from_1_to_2_does_not_read_the_live_design_kinds(tmp_path, monkeypatch):
    """A design kind a later milestone adds to `DESIGN_KINDS` does not change what the frozen step does."""
    target = _phase1_file_with_row(tmp_path, "later-1", DESIGN_KIND)
    monkeypatch.setattr(migrations, "DESIGN_KINDS", frozenset({*migrations.DESIGN_KINDS, DESIGN_KIND}))
    copy = _migrated_copy(target)
    try:
        row = copy.execute("SELECT variant_id, lineage, status FROM entity WHERE id = 'later-1'").fetchone()
        assert row == (None, None, None)
    finally:
        copy.close()
    assert "alignment_design" in migrations.DESIGN_KINDS_AT_2
    assert DESIGN_KIND not in migrations.DESIGN_KINDS_AT_2


# --- the version check -------------------------------------------------------------------------------------


def test_a_version_1_app_refuses_a_version_2_file(tmp_path, monkeypatch):
    """The version 1 app's check is the same code with the version 1 constant: the file is refused."""
    target = tmp_path / "v2.coypub"
    coypub.write_document(target, _document())
    monkeypatch.setattr(migrations, "CURRENT_SCHEMA_VERSION", 1)
    message = "was made by a newer COYPU Builder (schema 2, this version reads up to 1)"
    with pytest.raises(coypub.ProjectFileError, match=re.escape(message)):
        coypub.read_document(target)


# --- the reader's checks on a schema-2 file ---------------------------------------------------------------


def test_a_schema_2_file_missing_a_schema_2_table_is_damaged(tmp_path):
    target = tmp_path / "v2.coypub"
    coypub.write_document(target, _document())
    conn = sqlite3.connect(target)
    conn.execute("DROP TABLE variant")
    conn.commit()
    conn.close()
    with pytest.raises(coypub.ProjectFileError, match="table 'variant' is missing"):
        coypub.read_document(target)


def test_a_schema_2_file_without_its_project_counters_is_damaged(tmp_path):
    target = tmp_path / "v2.coypub"
    coypub.write_document(target, _document())
    conn = sqlite3.connect(target)
    conn.execute("ALTER TABLE project DROP COLUMN history_cursor")
    conn.commit()
    conn.close()
    with pytest.raises(coypub.ProjectFileError, match="column 'project.history_cursor' is missing"):
        coypub.read_document(target)


def test_a_file_with_no_preferred_variant_is_damaged(tmp_path):
    target = tmp_path / "v2.coypub"
    coypub.write_document(target, _document())
    conn = sqlite3.connect(target)
    conn.execute("UPDATE variant SET preferred = 0")
    conn.commit()
    conn.close()
    with pytest.raises(coypub.ProjectFileError, match="exactly one variant must be preferred"):
        coypub.read_document(target)


# --- the writer ------------------------------------------------------------------------------------------


def test_the_counters_and_variants_of_a_document_round_trip(tmp_path):
    parent = migrations.base_variant_id("p-schema2")
    other = coypub.VariantRecord("v-2", "Option B", False, parent, "2026-12-02T00:00:00+00:00", "a note")
    base = coypub.base_variant("p-schema2", "2026-12-01T00:00:00+00:00")
    target = tmp_path / "counters.coypub"
    coypub.write_document(target, _document(variants=(base, other), revision=7, history_cursor=3))
    document = coypub.read_document(target)
    assert (document.revision, document.history_cursor) == (7, 3)
    assert document.variants == (base, other)


def test_a_document_with_no_preferred_variant_is_not_written(tmp_path):
    other = coypub.VariantRecord("v-2", "Option B", False, None, "2026-12-02T00:00:00+00:00", "")
    target = tmp_path / "refused.coypub"
    with pytest.raises(coypub.ProjectFileError, match="exactly one variant must be preferred"):
        coypub.write_document(target, _document(variants=(other,)))
    assert not target.exists()
    assert os.listdir(tmp_path) == []


def test_a_negative_revision_is_not_written(tmp_path):
    with pytest.raises(coypub.ProjectFileError, match="the revision must be a whole number"):
        coypub.write_document(tmp_path / "negative.coypub", _document(revision=-1))
