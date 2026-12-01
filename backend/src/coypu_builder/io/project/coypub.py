"""The `.coypub` project file: its SQLite schema, the atomic writer and the validating reader (ADR 0005
addendum, T-145). One file is one SQLite database. This module writes whole files and reads them; the
server decides what to save and what an opened file means for the session.

Writes go to a temporary file beside the target, in rollback-journal mode, are fsynced, and replace the target
with `os.replace`. A failure removes the temporary file and leaves the target as it was.

Reads open the file read-only, check it before anything is decoded, and copy it into memory before
migrating, so the file on disk changes only when the user saves.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from coypu_builder import __version__
from coypu_builder.domain.crs import BasePoint, ProjectCRS
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.kinematics.run import KinematicsRun, Stop
from coypu_builder.domain.model.trainset import Trainset
from coypu_builder.domain.sources import BBoxClip, CorridorClip, ProviderOrigin, SourceDataset
from coypu_builder.io.project import codec, migrations
from coypu_builder.io.project.migrations import MigrationError
from coypu_builder.io.providers import cache as provider_cache

APP_ID = "coypu-builder"
SUFFIX = ".coypub"
REQUIRED_TABLES = ("project", "entity", "blob", "source_dataset", "source_file")
STOPS_ROW_ID = "stops"
MAX_JSON_DEPTH = 64
ClipRegion = CorridorClip | BBoxClip

SCHEMA: tuple[str, ...] = (
    "CREATE TABLE project ("
    " id TEXT NOT NULL, name TEXT NOT NULL, schema_version INTEGER NOT NULL, app TEXT NOT NULL,"
    " tool_version TEXT NOT NULL, crs TEXT, base_point TEXT, created_at TEXT NOT NULL,"
    " saved_at TEXT NOT NULL)",
    "CREATE TABLE entity ( id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, data TEXT NOT NULL)",
    "CREATE TABLE blob ( id TEXT PRIMARY KEY, dtype TEXT NOT NULL, shape TEXT NOT NULL, data BLOB NOT NULL)",
    "CREATE TABLE source_dataset (id TEXT PRIMARY KEY, data TEXT NOT NULL)",
    "CREATE TABLE source_file ("
    " source_id TEXT NOT NULL, ordinal INTEGER NOT NULL, name TEXT NOT NULL, sha256 TEXT NOT NULL,"
    " size INTEGER NOT NULL, data BLOB NOT NULL, PRIMARY KEY (source_id, ordinal))",
)


class ProjectFileError(ValueError):
    """A project file that cannot be read or written. The message names the file and the table."""


class ProjectFileLocked(ProjectFileError):
    """The target is held by another program, even after the retries of `_replace`."""


_REPLACE_RETRY_DELAYS_S: tuple[float, ...] = (0.25, 0.25, 0.5)
"""Waits before each retry of a replace that is refused with a PermissionError: about one second in all."""


@dataclass(frozen=True)
class StoredAlignment:
    alignment: Alignment
    warnings: tuple[str, ...] = ()
    profile_idealised: bool = False


@dataclass(frozen=True)
class StoredRun:
    run: KinematicsRun
    source: str
    alignment_id: str | None = None
    trainset_id: str | None = None


@dataclass(frozen=True)
class StoredSource:
    dataset: SourceDataset
    warnings: tuple[str, ...] = ()
    resolution_m: float | None = None


@dataclass(frozen=True)
class ProjectDocument:
    """A project as the file holds it: plain domain values, keyed by their ids."""

    project_id: str
    name: str
    created_at: str
    saved_at: str | None
    crs: ProjectCRS | None
    base_point: BasePoint | None
    alignments: dict[str, StoredAlignment]
    runs: dict[str, StoredRun]
    trainsets: dict[str, Trainset]
    stops: tuple[Stop, ...]
    sources: dict[str, StoredSource]


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _crs_text(crs: ProjectCRS | None) -> str | None:
    if crs is None:
        return None
    epsg = crs.epsg
    return f"EPSG:{epsg}" if epsg is not None else crs.crs.to_wkt()


def _insert(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> None:
    conn.execute(sql, params)


def _entity_row(
    conn: sqlite3.Connection,
    row_id: str,
    kind: str,
    parent: str | None,
    data: Any,
    blobs: dict[str, np.ndarray],
) -> None:
    _insert(
        conn,
        "INSERT INTO entity (id, kind, parent, data) VALUES (?, ?, ?, ?)",
        (row_id, kind, parent, json.dumps(data, ensure_ascii=False)),
    )
    for blob_id, arr in blobs.items():
        _insert(
            conn,
            "INSERT INTO blob (id, dtype, shape, data) VALUES (?, ?, ?, ?)",
            (blob_id, arr.dtype.str, json.dumps(list(arr.shape)), arr.tobytes()),
        )


def _insert_rows(conn: sqlite3.Connection, document: ProjectDocument, saved_at: str) -> None:
    base = document.base_point
    base_json = (
        None if base is None else {"easting": base.easting, "northing": base.northing, "height": base.height}
    )
    _insert(
        conn,
        "INSERT INTO project (id, name, schema_version, app, tool_version, crs, base_point, created_at,"
        " saved_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            document.project_id,
            document.name,
            migrations.CURRENT_SCHEMA_VERSION,
            APP_ID,
            __version__,
            _crs_text(document.crs),
            None if base_json is None else json.dumps(base_json),
            document.created_at,
            saved_at,
        ),
    )
    for alignment_id, stored in document.alignments.items():
        encoded, blobs = codec.encode(stored.alignment, prefix=f"{alignment_id}/")
        data = {
            "alignment": encoded,
            "warnings": list(stored.warnings),
            "profile_idealised": stored.profile_idealised,
        }
        _entity_row(conn, alignment_id, "alignment", None, data, blobs)
    for run_id, stored in document.runs.items():
        encoded, blobs = codec.encode(stored.run, prefix=f"{run_id}/")
        data = {"run": encoded, "source": stored.source, "trainset_id": stored.trainset_id}
        _entity_row(conn, run_id, "run", stored.alignment_id, data, blobs)
    for trainset_id, trainset in document.trainsets.items():
        encoded, blobs = codec.encode(trainset, prefix=f"{trainset_id}/")
        _entity_row(conn, trainset_id, "trainset", None, encoded, blobs)
    encoded_stops, stop_blobs = codec.encode(document.stops, prefix=f"{STOPS_ROW_ID}/")
    _entity_row(conn, STOPS_ROW_ID, "stops", None, encoded_stops, stop_blobs)
    for source_id, stored in document.sources.items():
        dataset, dataset_blobs = codec.encode(stored.dataset, prefix=f"{source_id}/")
        clip, clip_blobs = codec.encode(stored.dataset.settings.clip, prefix=f"{source_id}/clip/")
        if dataset_blobs or clip_blobs:
            raise TypeError("a source record holds no arrays")
        data = {"dataset": dataset, "warnings": list(stored.warnings), "resolution_m": stored.resolution_m}
        data["clip"] = clip
        _insert(
            conn,
            "INSERT INTO source_dataset (id, data) VALUES (?, ?)",
            (source_id, json.dumps(data, ensure_ascii=False)),
        )


def _write_database(target: Path, document: ProjectDocument, saved_at: str) -> None:
    conn = sqlite3.connect(target, isolation_level=None)  # explicit transactions below
    try:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("BEGIN")
        for statement in SCHEMA:
            conn.execute(statement)
        _insert_rows(conn, document, saved_at)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _remove_leftovers(temporary: Path) -> None:
    for leftover in (temporary, temporary.with_name(temporary.name + "-journal")):
        try:
            leftover.unlink(missing_ok=True)
        except OSError:
            pass


def _sync(path: Path) -> None:
    with path.open("r+b") as handle:
        os.fsync(handle.fileno())


def _replace(temporary: Path, path: Path) -> None:
    """`os.replace`, retried while another program holds the target. The error names the target only, never
    the temporary file."""
    delays = list(_REPLACE_RETRY_DELAYS_S)
    while True:
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if not delays:
                raise ProjectFileLocked(
                    f"could not save '{path.name}': the file is in use by another program"
                ) from None
            time.sleep(delays.pop(0))


def write_document(path: Path, document: ProjectDocument) -> str:
    """Write `document` to `path` atomically and return the `saved_at` time it records. `path` must be
    absolute and its folder must exist (the caller checks both). On any failure the temporary file is
    removed and the previous file at `path`, if any, is untouched."""
    saved_at = now_iso()
    temporary = path.with_name(f"{path.name}.tmp-{uuid.uuid4().hex[:12]}")
    try:
        _write_database(temporary, document, saved_at)
        _sync(temporary)
        _replace(temporary, path)
    except BaseException:
        _remove_leftovers(temporary)
        raise
    return saved_at


def _not_a_project(name: str, reason: str) -> ProjectFileError:
    return ProjectFileError(f"'{name}' is not a COYPU Builder project file ({reason})")


def _damaged(name: str, table: str, reason: str) -> ProjectFileError:
    return ProjectFileError(f"'{name}' is damaged in table '{table}': {reason}")


def configure_reader(conn: sqlite3.Connection) -> None:
    """The settings every connection of the reader uses: no trusted schema, and SQLite's defensive mode where
    the interpreter exposes it (Python 3.12 and later)."""
    conn.execute("PRAGMA trusted_schema=OFF")
    if hasattr(conn, "setconfig"):
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)


class _NonFinite(ValueError):
    """A NaN token in a row."""


def _no_nan(token: str) -> float:
    """`parse_constant`: NaN is refused everywhere. ±Infinity is a float, which domain values may hold."""
    if token == "NaN":
        raise _NonFinite(token)
    return float(token)


def _plain_reason(exc: BaseException) -> str:
    """The reason a crafted row gives, as a plain sentence. Never the row's content."""
    if isinstance(exc, codec.CodecError):
        return str(exc)
    if isinstance(exc, _NonFinite):
        return "a number is not finite"
    if isinstance(exc, RecursionError):
        return "the data nests too deeply"
    if isinstance(exc, OverflowError):
        return "a number is out of range"
    if isinstance(exc, KeyError):
        return "a required field is missing"
    if isinstance(exc, TypeError):
        return "a value has the wrong type"
    return "a value is not valid"


@contextmanager
def _refusing(name: str, table: str) -> Iterator[None]:
    """Whatever a crafted row makes the decoder raise, the file is refused with a plain reason."""
    try:
        yield
    except ProjectFileError:
        raise
    except Exception as exc:
        raise _damaged(name, table, _plain_reason(exc)) from None


def _json_too_deep(text: Any) -> bool:
    """True when the brackets of a JSON text nest deeper than MAX_JSON_DEPTH. Brackets inside strings, escaped
    quotes included, do not count. One pass, one counter, and it stops as soon as the limit is passed."""
    if isinstance(text, str):
        opens, closes, quote, escape = "[{", "]}", '"', "\\"
    elif isinstance(text, (bytes, bytearray)):
        opens, closes, quote, escape = b"[{", b"]}", 0x22, 0x5C
    else:
        return False
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == escape:
                escaped = True
            elif char == quote:
                in_string = False
        elif char == quote:
            in_string = True
        elif char in opens:
            depth += 1
            if depth > MAX_JSON_DEPTH:
                return True
        elif char in closes:
            depth -= 1
    return False


def _parse_json(name: str, table: str, text: Any) -> Any:
    if _json_too_deep(text):
        raise _damaged(name, table, "the data nests too deeply")
    try:
        return json.loads(text, parse_constant=_no_nan)
    except _NonFinite:
        raise _damaged(name, table, "a number is not finite") from None
    except RecursionError:
        raise _damaged(name, table, "the data nests too deeply") from None
    except (TypeError, ValueError):
        raise _damaged(name, table, "a row is not valid JSON") from None


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("text is needed")
    return value


def _flag(value: Any) -> bool:
    if type(value) is not bool:
        raise TypeError("a flag is needed")
    return value


def _strings(values: Any) -> tuple[str, ...]:
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise TypeError("a list of text is needed")
    return tuple(values)


def _read_blobs(conn: sqlite3.Connection, name: str) -> dict[str, np.ndarray]:
    blobs: dict[str, np.ndarray] = {}
    for blob_id, dtype, shape_text, data in conn.execute(
        "SELECT id, dtype, shape, data FROM blob"
    ).fetchall():
        if dtype not in codec.ARRAY_DTYPES or not isinstance(data, bytes):
            raise _damaged(name, "blob", "an array has an unsupported dtype or no bytes")
        shape = _parse_json(name, "blob", shape_text)
        if not (isinstance(shape, list) and all(type(n) is int and n >= 0 for n in shape)):
            raise _damaged(name, "blob", "an array has no valid shape")
        # Python integers: the product cannot overflow or wrap; nothing is reshaped before the lengths agree.
        count = math.prod(shape)
        if len(data) != count * np.dtype(dtype).itemsize:
            raise _damaged(name, "blob", "an array's bytes do not match its shape")
        arr = np.frombuffer(data, dtype=dtype).reshape(shape).copy()
        if arr.dtype.kind == "f" and bool(np.isnan(arr).any()):
            raise _damaged(name, "blob", "an array holds NaN")
        blobs[blob_id] = arr
    return blobs


def _decode_entities(conn: sqlite3.Connection, name: str, blobs: dict[str, np.ndarray]):
    alignments: dict[str, StoredAlignment] = {}
    runs_raw: list[tuple[str, str | None, Any]] = []
    trainsets: dict[str, Trainset] = {}
    stops: tuple[Stop, ...] = ()
    for row_id, kind, parent, text in conn.execute("SELECT id, kind, parent, data FROM entity").fetchall():
        data = _parse_json(name, "entity", text)
        with _refusing(name, "entity"):
            if kind == "alignment":
                alignments[row_id] = StoredAlignment(
                    codec.decode(Alignment, data["alignment"], blobs),
                    _strings(data["warnings"]),
                    _flag(data["profile_idealised"]),
                )
            elif kind == "run":
                runs_raw.append((row_id, parent, data))
            elif kind == "trainset":
                trainsets[row_id] = codec.decode(Trainset, data, blobs)
            elif kind == "stops":
                stops = codec.decode(tuple[Stop, ...], data, blobs)
    runs: dict[str, StoredRun] = {}
    for run_id, parent, data in runs_raw:
        with _refusing(name, "entity"):
            run = codec.decode(KinematicsRun, data["run"], blobs)
            source = _text(data["source"])
            trainset_id = data["trainset_id"]
            if trainset_id is not None:
                trainset_id = _text(trainset_id)
        if parent is not None and parent not in alignments:
            raise _damaged(name, "entity", "a run refers to an alignment the file does not hold")
        if trainset_id is not None and trainset_id not in trainsets:
            raise _damaged(name, "entity", "a run refers to a trainset the file does not hold")
        runs[run_id] = StoredRun(run, source, parent, trainset_id)
    return alignments, runs, trainsets, stops


def _decode_sources(
    conn: sqlite3.Connection, name: str, blobs: dict[str, np.ndarray]
) -> dict[str, StoredSource]:
    sources: dict[str, StoredSource] = {}
    for source_id, text in conn.execute("SELECT id, data FROM source_dataset").fetchall():
        data = _parse_json(name, "source_dataset", text)
        with _refusing(name, "source_dataset"):
            dataset = codec.decode(SourceDataset, data["dataset"], blobs)
            clip = None if data["clip"] is None else codec.decode(ClipRegion, data["clip"], blobs)
            resolution = data["resolution_m"]
            resolution = None if resolution is None else float(resolution)
            warnings = _strings(data["warnings"])
        if dataset.id != source_id or dataset.settings.clip != clip:
            raise _damaged(name, "source_dataset", "a source record does not match its own settings")
        if isinstance(dataset.origin, ProviderOrigin):
            try:
                provider_cache.provider_cache_dir(dataset.origin.provider_id)
            except ValueError:
                raise _damaged(name, "source_dataset", "a provider id is not usable") from None
        sources[source_id] = StoredSource(dataset, warnings, resolution)
    return sources


def _project_row(conn: sqlite3.Connection, name: str) -> tuple:
    rows = conn.execute("SELECT id, name, crs, base_point, created_at, saved_at FROM project").fetchall()
    if len(rows) != 1:
        raise _damaged(name, "project", "the table must hold exactly one row")
    return rows[0]


def _decode_crs(name: str, text: Any) -> ProjectCRS | None:
    if text is None:
        return None
    try:
        return ProjectCRS(_text(text))
    except Exception:  # pyproj's message would echo the text; the reason stays plain
        raise _damaged(name, "project", "the coordinate system is not valid") from None


def _decode_base_point(name: str, text: Any) -> BasePoint | None:
    if text is None:
        return None
    value = _parse_json(name, "project", text)
    if not isinstance(value, dict):
        raise _damaged(name, "project", "the base point is not valid")
    numbers: list[float] = []
    for key in ("easting", "northing", "height"):
        number = value.get(key)
        if type(number) not in (int, float):
            raise _damaged(name, "project", "the base point is not valid")
        if not math.isfinite(number):
            raise _damaged(name, "project", "the base point is not finite")
        numbers.append(float(number))
    return BasePoint(*numbers)


def _decode_document(conn: sqlite3.Connection, name: str) -> ProjectDocument:
    project_id, row_name, crs_text, base_text, created_at, saved_at = _project_row(conn, name)
    with _refusing(name, "project"):
        _text(project_id)
        _text(row_name)
        _text(created_at)
        if saved_at is not None:
            _text(saved_at)
    crs = _decode_crs(name, crs_text)
    base = _decode_base_point(name, base_text)
    blobs = _read_blobs(conn, name)
    alignments, runs, trainsets, stops = _decode_entities(conn, name, blobs)
    sources = _decode_sources(conn, name, blobs)
    return ProjectDocument(
        project_id=project_id,
        name=row_name,
        created_at=created_at,
        saved_at=saved_at,
        crs=crs,
        base_point=base,
        alignments=alignments,
        runs=runs,
        trainsets=trainsets,
        stops=stops,
        sources=sources,
    )


def _check_file(conn: sqlite3.Connection, name: str) -> int:
    """The checks that come before anything is decoded. Returns the file's schema version."""
    try:
        check = conn.execute("PRAGMA quick_check").fetchall()
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.DatabaseError as exc:
        if "not a database" in str(exc):
            raise _not_a_project(name, "it is not an SQLite database") from None
        raise ProjectFileError(f"'{name}' is damaged: SQLite could not read it") from None
    if check != [("ok",)]:
        first_line = str(check[0][0]).splitlines()[0][:80]
        raise ProjectFileError(f"'{name}' is damaged: SQLite reports '{first_line}'")
    if "project" not in tables:
        raise _not_a_project(name, "it has no project table")
    for table in REQUIRED_TABLES:
        if table not in tables:
            raise ProjectFileError(f"'{name}' is damaged: table '{table}' is missing")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(project)")}
    if "app" not in columns:
        raise _not_a_project(name, "no app is recorded")
    rows = conn.execute("SELECT app, schema_version FROM project").fetchall()
    if len(rows) != 1:
        raise _damaged(name, "project", "the table must hold exactly one row")
    app, version = rows[0]
    if app is None:
        raise _not_a_project(name, "no app is recorded")
    if app != APP_ID:
        raise _not_a_project(name, "another application wrote it")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ProjectFileError(f"'{name}' is damaged: its schema version is not valid")
    if version > migrations.CURRENT_SCHEMA_VERSION:
        raise ProjectFileError(
            f"'{name}' was made by a newer COYPU Builder (schema {version}, this version reads up to "
            f"{migrations.CURRENT_SCHEMA_VERSION})"
        )
    return version


def _copy_to_memory(source: sqlite3.Connection) -> sqlite3.Connection:
    """A copy of the file in memory, made only when the file needs a migration: the copy is upgraded and the
    file on disk never is."""
    memory = sqlite3.connect(":memory:")
    configure_reader(memory)
    source.backup(memory)
    return memory


def _read_migrated(source: sqlite3.Connection, version: int, name: str) -> ProjectDocument:
    memory = _copy_to_memory(source)
    try:
        try:
            migrations.upgrade(memory, version)
        except MigrationError as exc:
            raise ProjectFileError(f"'{name}' cannot be upgraded: {exc}") from None
        return _decode_document(memory, name)
    finally:
        memory.close()


def read_document(path: Path) -> ProjectDocument:
    """Read and validate the project file at `path` (absolute, existing). Raises `ProjectFileError` with
    the reason when the file is not a readable COYPU Builder project; the file on disk is never modified."""
    name = path.name
    try:
        source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise ProjectFileError(f"'{name}' cannot be opened: {exc}") from exc
    try:
        configure_reader(source)
        version = _check_file(source, name)
        if version < migrations.CURRENT_SCHEMA_VERSION:
            return _read_migrated(source, version, name)
        return _decode_document(source, name)
    except sqlite3.DatabaseError:
        raise ProjectFileError(f"'{name}' is damaged: SQLite could not read it") from None
    finally:
        source.close()
