"""T-166 Part A review, item 12: the committed schema-1 file (`fixtures/schema1/phase1_kralupy.coypub`, made
by `tools/make_schema1_fixture.py` from commit 4f3a077) migrates to schema 2 with its Phase 1 rows unchanged,
its blobs byte-identical, its new entity columns null, and the schema's constraints in place.
The file is only read."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from coypu_document import migrations
from coypu_document.coypub import ProjectFileError
from coypu_document.working_copy import WorkingCopy

FIXTURE = Path(__file__).parent / "fixtures" / "schema1" / "phase1_kralupy.coypub"
PHASE1_TABLES = ("project", "entity", "blob", "source_dataset", "source_file")
NEW_ENTITY_COLUMNS = tuple(column.split()[0] for column in migrations.ENTITY_COLUMNS)


def _open_read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _migrated() -> sqlite3.Connection:
    """The fixture's rows in memory, upgraded by the migration chain: the copy the reader works on."""
    source = _open_read_only(FIXTURE)
    copy = sqlite3.connect(":memory:")
    try:
        source.backup(copy)
    finally:
        source.close()
    migrations.upgrade(copy, 1)
    return copy


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def _rows(conn: sqlite3.Connection, table: str, columns: list[str]) -> list:
    names = ", ".join(columns)
    return sorted(conn.execute(f"SELECT {names} FROM {table}").fetchall(), key=repr)


def test_the_committed_fixture_is_a_schema_1_file_with_the_phase1_rows():
    conn = _open_read_only(FIXTURE)
    try:
        assert conn.execute("SELECT schema_version FROM project").fetchone() == (1,)
        assert {
            table for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        } == set(PHASE1_TABLES)
        assert sorted(conn.execute("SELECT kind, id FROM entity").fetchall()) == sorted(
            [("alignment", "a1"), ("run", "r1"), ("trainset", "t1"), ("stops", "stops")]
        )
        assert conn.execute("SELECT count(*) FROM source_file").fetchone() == (1,)
    finally:
        conn.close()


def test_the_migration_leaves_every_new_entity_column_null_on_every_phase1_row():
    migrated = _migrated()
    try:
        assert len(NEW_ENTITY_COLUMNS) == 8
        rows = migrated.execute(f"SELECT {', '.join(NEW_ENTITY_COLUMNS)} FROM entity").fetchall()
        assert len(rows) == 4
        assert all(value is None for row in rows for value in row)
    finally:
        migrated.close()


def _phase1_view(conn: sqlite3.Connection, table: str, columns: list[str]) -> list:
    """The rows of a Phase 1 table as the migrated file holds them, put back the Phase 1 way: T-166 B2 moved
    a source's objects into `source_object` and each file's bytes into `file_body`, so these two tables are
    read back with them. Each JSON text is compared by its value."""
    if table == "source_dataset":
        rows = []
        for source_id, text in conn.execute("SELECT id, data FROM source_dataset"):
            value = json.loads(text)
            value["dataset"]["objects"] = [
                json.loads(data)
                for (data,) in conn.execute(
                    "SELECT data FROM source_object WHERE source_id = ? ORDER BY rowid", (source_id,)
                )
            ]
            rows.append((source_id, value))
        return sorted(rows, key=repr)
    if table == "source_file":
        names = ", ".join(f"f.{column}" if column == "data" else f"s.{column}" for column in columns)
        query = f"SELECT {names} FROM source_file s JOIN file_body f ON f.sha256 = s.body"
        return sorted(conn.execute(query).fetchall(), key=repr)
    return _rows(conn, table, columns)


def _phase1_rows(conn: sqlite3.Connection, table: str, columns: list[str]) -> list:
    """The rows of a Phase 1 table of the fixture itself, each JSON text read as its value."""
    if table == "source_dataset":
        rows = conn.execute("SELECT id, data FROM source_dataset").fetchall()
        return sorted(((source_id, json.loads(text)) for source_id, text in rows), key=repr)
    return _rows(conn, table, columns)


def test_every_phase1_table_round_trips_equal_after_migration():
    original = _open_read_only(FIXTURE)
    migrated = _migrated()
    try:
        for table in PHASE1_TABLES:
            columns = _columns(original, table)
            if table == "project":  # the schema version is what the migration moves
                columns = [column for column in columns if column != "schema_version"]
            assert _phase1_rows(original, table, columns) == _phase1_view(migrated, table, columns), table
        assert migrated.execute("SELECT schema_version FROM project").fetchone() == (2,)
    finally:
        original.close()
        migrated.close()


def test_the_blobs_are_byte_identical_after_migration():
    original = _open_read_only(FIXTURE)
    migrated = _migrated()
    try:
        before = {
            row[0]: hashlib.sha256(row[3]).hexdigest()
            for row in original.execute("SELECT id, dtype, shape, data FROM blob")
        }
        after = {
            row[0]: hashlib.sha256(row[3]).hexdigest()
            for row in migrated.execute("SELECT id, dtype, shape, data FROM blob")
        }
        assert before and before == after
    finally:
        original.close()
        migrated.close()


def test_a_migrated_file_refuses_a_second_preferred_variant():
    migrated = _migrated()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            migrated.execute(
                "INSERT INTO variant (id, name, preferred, parent_id, created, note)"
                " VALUES ('second', 'Other', 1, NULL, '2026-12-01T00:00:00+00:00', '')"
            )
    finally:
        migrated.close()


def test_a_migrated_file_refuses_a_bogus_entity_status():
    migrated = _migrated()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            migrated.execute(
                "INSERT INTO entity (id, kind, parent, data, status) "
                "VALUES ('x', 'alignment', NULL, '{}', 'bogus')"
            )
    finally:
        migrated.close()


def test_the_working_copy_of_the_fixture_is_migrated_and_the_source_file_is_kept(tmp_path):
    working = WorkingCopy.from_file(FIXTURE, tmp_path)
    try:
        conn = working.connect()
        try:
            assert conn.execute("SELECT schema_version FROM project").fetchone() == (2,)
            assert conn.execute("SELECT name FROM source_file").fetchall() == [("terrain.las",)]
        finally:
            conn.close()
    finally:
        working.remove()
    assert FIXTURE.exists()  # the user's file is only read


def test_a_failed_migration_step_names_the_step_and_leaves_the_file_unchanged(tmp_path, monkeypatch):
    before = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()

    def broken(conn):
        raise ValueError("boom")

    monkeypatch.setitem(migrations.MIGRATIONS, 1, broken)
    with pytest.raises(ProjectFileError) as refused:
        WorkingCopy.from_file(FIXTURE, tmp_path)
    assert str(refused.value) == (
        "could not upgrade 'phase1_kralupy.coypub' to this version (step 1): boom. The file was not changed."
    )
    assert "damaged" not in str(refused.value)
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == before
