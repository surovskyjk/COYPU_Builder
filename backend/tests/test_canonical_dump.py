"""T-231 B, contract 6 and the mutants "the history table in the dump" and "floats by `str` with rounding":
the canonical dump of a project file writes every table as JSON lines sorted by key, `entity.data` with sorted
keys, floats exactly and blobs by SHA-256, and leaves out the history and the volatile fields, so two files of
the same content give the same bytes."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from coypu_document.canonical import EXCLUDED_TABLES, VOLATILE_COLUMNS, VOLATILE_KEYS, dump
from coypu_kernel import ids
from coypu_server.inproc import InProcessSession

DESIGN = {
    "name": "a",
    "pis": [{"e": -1000, "n": -1000}, {"e": -1500, "n": -1000}, {"e": -1900, "n": -1300}],
    "vpis": [{"station": 0, "height": 200}, {"station": 400, "height": 210}, {"station": 700, "height": 205}],
}


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    """A small project file: a design, two edits and an undo, built under a seed."""
    path = tmp_path_factory.mktemp("canonical") / "built.coypub"
    with ids.use_id_source(ids.seeded_source("canonical")):
        session = InProcessSession()
        try:
            session.new_project(crs="EPSG:5514")
            design = session.call("design.create", DESIGN)["design_id"]
            edit = {"kind": "move_vpi", "index": 1, "height": 211.5}
            session.call("design.edit", {"design_id": design, "edit": edit})
            session.call("design.edit", {"design_id": design, "edit": {**edit, "height": 212.25}})
            session.call("history.undo", {})
            session.call("variant.create", {"name": "B"})
            session.save_as(str(path))
        finally:
            session.close()
    return path


def _copy(source: Path, folder: Path, name: str = "copy.coypub") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    shutil.copyfile(source, target)
    return target


def _execute(path: Path, *statements: tuple[str, tuple]) -> None:
    conn = sqlite3.connect(path)
    try:
        for sql, args in statements:
            conn.execute(sql, args)
        conn.commit()
    finally:
        conn.close()


def _lines(data: bytes) -> list[dict]:
    return [json.loads(line) for line in data.decode("utf-8").splitlines()]


def test_the_dump_is_json_lines_of_every_content_table_sorted_by_table_and_key(built):
    lines = _lines(dump(built))
    tables = [line["table"] for line in lines]
    assert tables == sorted(tables)
    conn = sqlite3.connect(built)
    try:
        names = {row[0] for row in conn.execute("select name from sqlite_master where type = 'table'")}
        entity_ids = sorted(row[0] for row in conn.execute("select id from entity"))
    finally:
        conn.close()
    assert set(tables) == {name for name in names if name not in EXCLUDED_TABLES and not _empty(built, name)}
    assert [line["row"]["id"] for line in lines if line["table"] == "entity"] == entity_ids


def _empty(path: Path, table: str) -> bool:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(f'select count(*) from "{table}"').fetchone()[0] == 0
    finally:
        conn.close()


def test_the_history_table_is_left_out(built, tmp_path):
    lines = _lines(dump(built))
    assert "history" not in {line["table"] for line in lines}
    other = _copy(built, tmp_path)
    _execute(other, ("delete from history where seq > 1", ()))
    assert dump(other) == dump(built)


def test_the_volatile_fields_are_left_out_and_nothing_else(built, tmp_path):
    other = _copy(built, tmp_path)
    _execute(
        other,
        ("update project set created_at = ?, saved_at = ?, revision = revision + 7", ("2001-01-01", "2002")),
        ("update variant set created = ?", ("1999-12-31T00:00:00+00:00",)),
    )
    assert dump(other) == dump(built)
    for table, columns in VOLATILE_COLUMNS.items():
        for line in _lines(dump(built)):
            if line["table"] == table:
                assert not columns & set(line["row"])
    changed = _copy(built, tmp_path / "changed")
    _execute(changed, ("update project set crs = ?", ("EPSG:4326",)))
    assert dump(changed) != dump(built)


def test_a_sources_fetch_time_is_left_out_and_its_other_keys_are_not(built, tmp_path):
    """T-242: a provider source's `fetched_at` is the time its files were fetched into the cache, which a
    build cannot fix, so two builds that fetched at different times give one dump."""
    assert VOLATILE_KEYS == {("source_dataset", "data"): frozenset({"fetched_at"})}
    dumps = []
    for index, (fetched, name) in enumerate(
        (
            ("2026-01-01T00:00:00+00:00", "a"),
            ("2026-06-30T12:34:56+00:00", "a"),
            ("2026-01-01T00:00:00+00:00", "b"),
        )
    ):
        other = _copy(built, tmp_path / str(index))
        data = json.dumps({"fetched_at": fetched, "name": name, "shown": True})
        _execute(other, ("insert into source_dataset (id, data) values (?, ?)", ("s1", data)))
        dumps.append(dump(other))
        (row,) = [line["row"] for line in _lines(dumps[-1]) if line["table"] == "source_dataset"]
        assert row["data"]["json"] == {"name": name, "shown": True}
    assert dumps[0] == dumps[1]
    assert dumps[0] != dumps[2]


def test_one_project_saved_under_two_file_names_gives_one_dump(tmp_path):
    """A save names the document after its file, which says where it was saved, not what was built."""
    first, second = tmp_path / "one" / "first.coypub", tmp_path / "two" / "second.coypub"
    first.parent.mkdir()
    second.parent.mkdir()
    with ids.use_id_source(ids.seeded_source("canonical")):
        session = InProcessSession()
        try:
            session.new_project(crs="EPSG:5514")
            session.call("design.create", DESIGN)
            session.save_as(str(first))
            session.save_as(str(second))
        finally:
            session.close()
    names = []
    for path in (first, second):
        conn = sqlite3.connect(path)
        try:
            names.append(conn.execute("select name from project").fetchone()[0])
        finally:
            conn.close()
    assert names == ["first", "second"]
    assert dump(first) == dump(second)


def test_entity_data_is_re_encoded_with_sorted_keys(built, tmp_path):
    other = _copy(built, tmp_path)
    conn = sqlite3.connect(other)
    try:
        rows = conn.execute("select id, data from entity").fetchall()
        for identity, data in rows:
            value = json.loads(data)
            reordered = dict(reversed(list(value.items()))) if isinstance(value, dict) else value
            conn.execute(
                "update entity set data = ? where id = ?", (json.dumps(reordered, indent=1), identity)
            )
        conn.commit()
    finally:
        conn.close()
    assert dump(other) == dump(built)


def test_rows_are_sorted_by_their_key_whatever_order_the_file_holds(built, tmp_path):
    other = _copy(built, tmp_path)
    conn = sqlite3.connect(other)
    try:
        rows = conn.execute("select * from entity").fetchall()
        conn.execute("delete from entity")
        conn.executemany(f"insert into entity values ({', '.join('?' * len(rows[0]))})", list(reversed(rows)))
        conn.commit()
    finally:
        conn.close()
    assert dump(other) == dump(built)


@pytest.mark.parametrize("value", [0.1 + 0.2, 1.0 / 3.0, 733000.123456789, 1e-17])
def test_a_float_is_written_exactly_so_its_last_bit_changes_the_dump(built, tmp_path, value):
    one = _copy(built, tmp_path / "one")
    two = _copy(built, tmp_path / "two")
    nudged = float.fromhex(value.hex()[:-1] + format((int(value.hex()[-1], 16) ^ 1), "x"))
    assert nudged != value
    for path, number in ((one, value), (two, nudged)):
        data = json.dumps({"x": number, "nested": [number]})
        _execute(path, ("update project set base_point = ?", (data,)))
    first, second = dump(one), dump(two)
    assert first != second
    project = next(line for line in _lines(first) if line["table"] == "project")
    assert project["row"]["base_point"]["json"]["x"] == value
    assert repr(value).encode() in first


def test_a_blob_and_a_file_body_are_written_as_their_sha256(built, tmp_path):
    other = _copy(built, tmp_path)
    array, body = bytes(range(256)) * 4, b"<LandXML/>\n"
    _execute(
        other,
        ("insert into blob (id, dtype, shape, data) values (?, ?, ?, ?)", ("arr:x", "|u1", "[1024]", array)),
        ("insert into file_body (sha256, size, data) values (?, ?, ?)", ("y", len(body), body)),
    )
    lines = _lines(dump(other))
    blob = next(line["row"] for line in lines if line["table"] == "blob")
    stored = next(line["row"] for line in lines if line["table"] == "file_body")
    assert blob["data"] == {"sha256": hashlib.sha256(array).hexdigest()}
    assert stored["data"] == {"sha256": hashlib.sha256(body).hexdigest()}
    assert array.hex().encode() not in dump(other)


def test_an_open_connection_dumps_the_same_bytes_as_the_path(built):
    conn = sqlite3.connect(built)
    try:
        assert dump(conn) == dump(built)
    finally:
        conn.close()
