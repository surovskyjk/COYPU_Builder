"""The `.coypub` project file: its SQLite schema, the atomic writer and the validating reader (ADR 0005
addendum, T-145).
One file is one SQLite database.

This module writes whole files and reads them; the server decides what to save and what an opened file means
for the session.
Writes go to a temporary file beside the target, in rollback-journal mode, are fsynced, and replace the
target with `os.replace`.
A failure removes the temporary file and leaves the target as it was.
Reads open the file read-only and check it before anything is decoded.
An older file is upgraded in a copy beside the working store (or in the system's temporary folder without
one), so the file on disk changes only when the user saves.
The files an import embedded are streamed into the working store on open, in chunks, and checked against
their SHA-256 as they are written (A2 decisions 3 and 4)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from coypu_builder import __version__
from coypu_builder.domain.context import CONTEXT_KINDS, ObjectOverride, refused_character
from coypu_builder.domain.crs import BasePoint, ProjectCRS
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.kinematics.run import KinematicsRun, Stop
from coypu_builder.domain.model.trainset import Trainset
from coypu_builder.domain.sources import (
    MAX_REPORTED_CHANGES,
    BBoxClip,
    ChangeReport,
    CorridorClip,
    FileOrigin,
    ProviderOrigin,
    SourceDataset,
    SourceKind,
)
from coypu_builder.io.project import codec, migrations
from coypu_builder.io.project import store as project_store
from coypu_builder.io.project.migrations import MigrationError
from coypu_builder.io.project.store import DATA_STEM, ProjectStore, StoredFile, quoted
from coypu_builder.io.providers import cache as provider_cache
from coypu_builder.io.sources import registry

APP_ID = "coypu-builder"
SUFFIX = ".coypub"
REQUIRED_TABLES = ("project", "entity", "blob", "source_dataset", "source_file")
STOPS_ROW_ID = "stops"
MAX_JSON_DEPTH = 64
MAX_SOURCES = 256  # a file with more sources is refused, so a crafted file cannot cause many provider fetches
OVERRIDE_KIND = (
    "context_override"  # the entity kind of an object override: its id is the object's GUID (T-156)
)
MAX_OVERRIDE_ROWS = 100_000  # the rest of a file's override rows are dropped with one warning
MAX_OVERRIDE_ROW_BYTES = (
    2_048  # a row's JSON; a valid one is a few hundred bytes (its note is 200 characters)
)
OVERRIDE_FIELDS = frozenset({"hidden", "height_m", "note"})
OVERRIDE_ID_BYTES = 256  # an override's object id and source id are read up to this many bytes (F2)
WARNINGS_PER_REASON = 20  # the lines a reason gets in a warning list; the rest become one summary line (F1)
REPORT_COUNT_MAX = 10**9  # the largest count a stored change report may hold (F8)
ANCHOR_MAX_M = (
    1e8  # the largest coordinate an anchor may hold: a float32 wire value stays finite (round 2, item 4)
)
_SHA256 = re.compile(r"[0-9a-f]{64}")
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
    " size INTEGER NOT NULL, data BLOB NOT NULL, companion_of INTEGER NULL,"
    " PRIMARY KEY (source_id, ordinal))",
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
    files: tuple[StoredFile, ...] = ()  # a file source's inputs, then their companions (A2 decision 1)
    shown: bool = True  # False while the user hides the source (T-157); a file without the key shows it
    changes: ChangeReport | None = None  # the source's last change report (T-156); None when it has none


@dataclass(frozen=True)
class ProjectDocument:
    """A project as the file holds it: plain domain values, keyed by their ids. `overrides` are the object
    overrides by object GUID; `override_warnings` name the rows that were dropped on read (T-156)."""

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
    overrides: dict[str, ObjectOverride] = field(default_factory=dict)
    override_warnings: tuple[str, ...] = ()
    report_warnings: tuple[str, ...] = ()  # the stored change reports the reader dropped (F8)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _crs_text(crs: ProjectCRS | None) -> str | None:
    if crs is None:
        return None
    epsg = crs.epsg
    return f"EPSG:{epsg}" if epsg is not None else crs.crs.to_wkt()


def _insert(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> None:
    conn.execute(sql, params)


def _names_only(dataset: SourceDataset) -> SourceDataset:
    """The dataset as the file holds it: a file origin keeps each file's name, never its folder (A2 decision
    7).
    The session keeps the full paths."""
    origin = dataset.origin
    if not isinstance(origin, FileOrigin):
        return dataset
    names = tuple(project_store.base_name(path) for path in origin.paths)
    return replace(dataset, origin=FileOrigin(paths=names, sha256=origin.sha256))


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


def _insert_file(conn: sqlite3.Connection, source_id: str, ordinal: int, file: StoredFile) -> None:
    """One embedded file, streamed from its working copy into the row's blob (A2 decision 4).

    The copy must still be the bytes that were imported, or the save is not written."""
    if file.path is None:
        raise ProjectFileError(f"'{file.name}' has no working copy to save")
    limit = project_store.oversize(file.name, (file,))
    if limit is not None:
        raise ProjectFileError(f"could not save: {limit}")
    cursor = conn.execute(
        "INSERT INTO source_file (source_id, ordinal, name, sha256, size, data, companion_of)"
        " VALUES (?, ?, ?, ?, ?, zeroblob(?), ?)",
        (source_id, ordinal, file.name, file.sha256, file.size, file.size, file.companion_of),
    )
    digest = hashlib.sha256()
    written = 0
    with conn.blobopen("source_file", "data", cursor.lastrowid) as blob:
        for chunk in project_store.file_chunks(file.path):
            digest.update(chunk)
            written += len(chunk)
            blob.write(chunk)
    if written != file.size or digest.hexdigest() != file.sha256:
        raise ProjectFileError(
            f"'{file.name}' changed in the working store since it was imported; the save was not written"
        )


def _insert_rows(conn: sqlite3.Connection, document: ProjectDocument, saved_at: str) -> None:
    if len(document.sources) > MAX_SOURCES:  # refused before any row is written (re-review item 3)
        raise ProjectFileError(f"could not save: a project file holds at most {MAX_SOURCES} sources")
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
        dataset_value = _names_only(stored.dataset)
        dataset, dataset_blobs = codec.encode(dataset_value, prefix=f"{source_id}/")
        clip, clip_blobs = codec.encode(dataset_value.settings.clip, prefix=f"{source_id}/clip/")
        changes, changes_blobs = codec.encode(stored.changes, prefix=f"{source_id}/changes/")
        if dataset_blobs or clip_blobs or changes_blobs:
            raise TypeError("a source record holds no arrays")
        data = {
            "dataset": dataset,
            "warnings": list(stored.warnings),
            "resolution_m": stored.resolution_m,
            "shown": stored.shown,
        }
        data["clip"] = clip
        data["changes"] = changes
        _insert(
            conn,
            "INSERT INTO source_dataset (id, data) VALUES (?, ?)",
            (source_id, json.dumps(data, ensure_ascii=False)),
        )
        for ordinal, file in enumerate(stored.files):
            _insert_file(conn, source_id, ordinal, file)
    for object_id, override in document.overrides.items():
        data = {"hidden": override.hidden, "height_m": override.height_m, "note": override.note}
        _entity_row(conn, object_id, OVERRIDE_KIND, override.source_id, data, {})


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
    """`os.replace`, retried while another program holds the target.
    The error names the target only, never the temporary file."""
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
    """Write `document` to `path` atomically and return the `saved_at` time it records.
    `path` must be absolute and its folder must exist (the caller checks both).
    On any failure the temporary file is removed and the previous file at `path`, if any, is untouched."""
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
    """True when the brackets of a JSON text nest deeper than MAX_JSON_DEPTH.
    Brackets inside strings, escaped quotes included, do not count.
    One pass, one counter, and it stops as soon as the limit is passed."""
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
    # The override rows are not read here: `_decode_overrides` reads them, and drops a damaged row (F2).
    rows = conn.execute("SELECT id, kind, parent, data FROM entity WHERE kind <> ?", (OVERRIDE_KIND,))
    for row_id, kind, parent, text in rows.fetchall():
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


def _file_row(name: str, source_id: Any, ordinal: Any, file_name: Any, sha: Any, size: Any, companion: Any):
    """One `source_file` row's metadata, checked before anything is extracted. The bytes are not read here."""
    if (
        not isinstance(source_id, str)
        or type(ordinal) is not int
        or ordinal < 0
        or not isinstance(file_name, str)
        or not isinstance(sha, str)
        or not _SHA256.fullmatch(sha)
        or type(size) is not int
        or size < 0
        or not (companion is None or (type(companion) is int and companion >= 0))
    ):
        raise _damaged(name, "source_file", "a file row is not valid")
    return source_id, ordinal, StoredFile(file_name, sha, size, companion)


def _decode_file_rows(conn: sqlite3.Connection, name: str) -> dict[str, tuple[StoredFile, ...]]:
    """The metadata of every embedded file, by source.

    A file made before `companion_of` existed has no companions, since the A1 writer embedded none."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(source_file)")}
    companion = "companion_of" if "companion_of" in columns else "NULL"
    rows = conn.execute(
        f"SELECT source_id, ordinal, name, sha256, size, {companion} FROM source_file"
        " ORDER BY source_id, ordinal"
    ).fetchall()
    grouped: dict[str, list[StoredFile]] = {}
    for row in rows:
        source_id, ordinal, stored = _file_row(name, *row)
        files = grouped.setdefault(source_id, [])
        if ordinal != len(files):
            raise _damaged(name, "source_file", "the file rows are out of order")
        files.append(stored)
    return {source_id: tuple(files) for source_id, files in grouped.items()}


def _reader_name_usable(format_id: str) -> bool:
    """A reader's name is at most 80 printable characters (re-review item 2): anything longer is crafted
    text."""
    return len(format_id) <= 80 and format_id.isprintable()


def _reader_named(format_id: str):
    """The registered reader `format_id` names, or None when it is not installed."""
    for reader in registry.readers():
        if reader.format_id == format_id:
            return reader
    return None


def _check_caps(conn: sqlite3.Connection, name: str) -> None:
    """The caps of a crafted file, checked before any row's metadata is read (review decision 12).

    A file holds at most 256 sources.
    Each source holds at most the file and byte caps of a saved file (ADR 0010).
    COUNT and SUM give the totals, so no metadata is read first."""
    sources = conn.execute("SELECT COUNT(*) FROM source_dataset").fetchone()[0]
    if sources > MAX_SOURCES:
        raise _damaged(name, "source_dataset", f"a project file holds at most {MAX_SOURCES} sources")
    for count, total in conn.execute(
        "SELECT COUNT(*), SUM(size) FROM source_file GROUP BY source_id"
    ).fetchall():
        if count > project_store.MAX_FILES_PER_SOURCE:
            raise _damaged(
                name,
                "source_file",
                f"a source holds more than {project_store.MAX_FILES_PER_SOURCE} files; refused",
            )
        if total is not None and total > project_store.MAX_SOURCE_BYTES:
            raise _damaged(name, "source_file", "a source holds more than 4 GiB of embedded bytes; refused")


def _check_source_files(name: str, dataset: SourceDataset, files: tuple[StoredFile, ...]) -> None:
    """The file rows of one source must be its origin's files, in its order.

    Each companion lies beside its input.

    An input's type must be on the allow-list or declared by its reader.
    A companion's type must come from the table for its input (review decisions 4 and 6).
    Checked before any byte is extracted (A2 decisions 1 and 3, and ADR 0010)."""
    if not files:
        return  # a source without rows opens unavailable, with a warning (A2 decision 6), not a refusal
    origin = dataset.origin
    if not isinstance(origin, FileOrigin):
        raise _damaged(name, "source_file", "a provider source holds files")
    inputs = len(origin.paths)
    if len(files) < inputs or len(origin.sha256) != inputs:
        raise _damaged(name, "source_file", "the files do not match the source's origin")
    reader = _reader_named(dataset.format_id)
    declared = () if reader is None else tuple(reader.suffixes)
    input_suffixes: list[str] = []
    beside: dict[int, list[str]] = {}
    for index, file in enumerate(files):
        if not project_store.safe_name(file.name):
            raise _damaged(name, "source_file", "a file name is not usable")
        if index < inputs:
            matches = (
                file.companion_of is None
                and file.name == project_store.base_name(origin.paths[index])
                and file.sha256 == origin.sha256[index]
            )
            if not matches:
                raise _damaged(name, "source_file", "the files do not match the source's origin")
            suffix = project_store.member_suffix(
                file.name, file.name, is_input=True, reader_suffixes=declared
            )
            if suffix is None:
                if reader is None:
                    raise ProjectFileError(
                        f"'{quoted(dataset.name)}' needs the reader '{quoted(dataset.format_id)}', "
                        "which is not installed"
                    )
                raise _damaged(name, "source_file", "a file has a type the project does not read")
            input_suffixes.append(suffix)
        else:
            if file.companion_of is None or not 0 <= file.companion_of < inputs:
                raise _damaged(name, "source_file", "a companion file does not sit beside an input file")
            suffix = project_store.member_suffix(files[file.companion_of].name, file.name, is_input=False)
            if suffix is None:
                raise _damaged(
                    name,
                    "source_file",
                    "a companion file does not sit beside its input file, or has a type the project does not"
                    " read",
                )
            beside.setdefault(file.companion_of, []).append(suffix)
    for index, suffix in enumerate(input_suffixes):
        if project_store.clashing([suffix, *beside.get(index, [])]):
            raise _damaged(name, "source_file", "two files beside an input file have the same type")


class _ReportRefused(Exception):
    """A stored change report the reader drops. Its message is the reason."""


def _checked_report(raw: Any) -> ChangeReport:
    """A stored change report, checked before it is kept (F8): lists within the limit, counts whole numbers
    from 0 to REPORT_COUNT_MAX, anchors of three finite numbers, and text ids and subclasses."""
    try:
        report = codec.decode(ChangeReport, raw)
    except Exception:  # the codec's own refusal is not shown: its text may echo the file
        raise _ReportRefused("it does not read as a change report") from None
    lists = (report.added, report.changed, report.removed)
    if any(len(items) > MAX_REPORTED_CHANGES for items in (*lists, report.orphaned_overrides)):
        raise _ReportRefused("a list is longer than the limit")
    counts = (report.added_count, report.changed_count, report.removed_count, report.unchanged_count)
    if not all(
        type(count) is int and 0 <= count <= REPORT_COUNT_MAX for count in (*counts, report.orphaned_count)
    ):
        raise _ReportRefused(f"a count is not a whole number from 0 to {REPORT_COUNT_MAX}")
    if type(report.truncated) is not bool:
        raise _ReportRefused("its truncated flag is not true or false")
    for item in (*report.added, *report.changed, *report.removed):
        if not isinstance(item.key, str) or not isinstance(item.id, str):
            raise _ReportRefused("an object's key or id is not text")
        if item.subclass is not None and not isinstance(item.subclass, str):
            raise _ReportRefused("an object's subclass is not text")
        if item.anchor is not None and not all(
            math.isfinite(value) and abs(value) <= ANCHOR_MAX_M for value in item.anchor
        ):
            raise _ReportRefused(f"an anchor is not three finite numbers of at most {ANCHOR_MAX_M:g} m")
    if not all(isinstance(identifier, str) for identifier in report.orphaned_overrides):
        raise _ReportRefused("an orphaned override is not text")
    return report


class _OverrideRow(Exception):
    """A `context_override` row the reader drops. Its message is the reason, never the row's text."""


def shown_id(object_id: Any) -> str:
    """An object's GUID as a warning names it: at most 80 printable characters."""
    text = object_id if isinstance(object_id, str) else ""
    return text[:80] if text.isprintable() else "(not printable)"


class BoundedWarnings:
    """Warnings with at most WARNINGS_PER_REASON lines for each reason. A further row with the same reason is
    counted, and one summary line closes that reason: a crafted file cannot make the warnings of an open large
    (F1). `noun` names what was dropped, in the summary line."""

    def __init__(self, noun: str) -> None:
        self._noun = noun
        self._lines: list[str] = []
        self._kept: dict[str, int] = {}
        self._more: dict[str, int] = {}

    def add(self, reason: str, line: str) -> None:
        kept = self._kept.get(reason, 0)
        if kept < WARNINGS_PER_REASON:
            self._kept[reason] = kept + 1
            self._lines.append(line)
        else:
            self._more[reason] = self._more.get(reason, 0) + 1

    def lines(self) -> tuple[str, ...]:
        summaries = tuple(
            f"and {count} more {self._noun} are dropped: {reason}" for reason, count in self._more.items()
        )
        return (*self._lines, *summaries)


def _column(raw: Any, limit: int, what: str) -> str:
    """One column of an override row, as strict UTF-8 and at most `limit` bytes (F2). A longer value is not
    read past its bound, and a value that is not text makes the row a damaged one."""
    if not isinstance(raw, (bytes, bytearray)):
        raise _OverrideRow("the row is not a valid override")
    if len(raw) > limit:
        raise _OverrideRow(f"its {what} is too large")
    try:
        return bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        raise _OverrideRow("the row is not valid text") from None


def _shown_raw_id(raw: Any) -> str:
    """An override's object id as a warning names it, decoded with replacement for bytes that are not text."""
    if not isinstance(raw, (bytes, bytearray)):
        return "(not printable)"
    return shown_id(bytes(raw[: OVERRIDE_ID_BYTES + 1]).decode("utf-8", errors="replace"))


def _override_row(object_id: str, parent: str, text: str, sources: dict[str, StoredSource]) -> ObjectOverride:
    """One override row, checked as `ObjectOverride` checks it: the exact fields, a context source, a height
    only for a building, a note of plain text, and the value ranges. The JSON has the file's own limits."""
    if _json_too_deep(text):
        raise _OverrideRow("its data nests too deeply")
    try:
        value = json.loads(text, parse_constant=_no_nan)
    except _NonFinite:
        raise _OverrideRow("a number is not finite") from None
    except (TypeError, ValueError, RecursionError):
        raise _OverrideRow("its data is not valid JSON") from None
    if not isinstance(value, dict) or set(value) != OVERRIDE_FIELDS:
        raise _OverrideRow("its fields are not the override's fields")
    if not isinstance(parent, str) or parent not in sources:
        raise _OverrideRow("its source is not in the project")
    kind = sources[parent].dataset.kind
    if kind not in CONTEXT_KINDS:
        raise _OverrideRow("its source is not a context source")
    height = value["height_m"]
    if height is not None and kind is not SourceKind.BUILDINGS:
        raise _OverrideRow("only a building takes a height")
    note = value["note"]
    if isinstance(note, str) and any(refused_character(character) for character in note):
        raise _OverrideRow("its note holds a control, line or bidirectional control character")
    try:
        return ObjectOverride(object_id, parent, value["hidden"], height, note)
    except (TypeError, ValueError, OverflowError):
        raise _OverrideRow("a value is out of range") from None


def _decode_overrides(
    conn: sqlite3.Connection, sources: dict[str, StoredSource]
) -> tuple[dict[str, ObjectOverride], tuple[str, ...]]:
    """The object overrides of the file, by object GUID, and the warnings for the rows dropped (T-156).

    At most MAX_OVERRIDE_ROWS rows are read, one at a time, and each column only up to its bound (F2): a
    damaged row costs its own warning and nothing more, and never fails the open. A row that sets every field
    to its default is no override, so it is skipped without a warning (F11). The warnings are bounded (F1)."""
    cursor = conn.execute(
        "SELECT substr(CAST(id AS BLOB), 1, ?), substr(CAST(parent AS BLOB), 1, ?), "
        "substr(CAST(data AS BLOB), 1, ?) FROM entity WHERE kind = ? LIMIT ?",
        (
            OVERRIDE_ID_BYTES + 1,
            OVERRIDE_ID_BYTES + 1,
            MAX_OVERRIDE_ROW_BYTES + 1,
            OVERRIDE_KIND,
            MAX_OVERRIDE_ROWS + 1,
        ),
    )
    dropped = BoundedWarnings("context overrides")
    notes: list[str] = []
    overrides: dict[str, ObjectOverride] = {}
    read = 0
    for raw_id, raw_parent, raw_text in cursor:
        read += 1
        if read > MAX_OVERRIDE_ROWS:
            notes.append(
                f"the file holds more than {MAX_OVERRIDE_ROWS} context overrides; the rest are dropped"
            )
            break
        label = _shown_raw_id(raw_id)
        try:
            object_id = _column(raw_id, OVERRIDE_ID_BYTES, "object id")
            parent = _column(raw_parent, OVERRIDE_ID_BYTES, "source id")
            text = _column(raw_text, MAX_OVERRIDE_ROW_BYTES, "data")
            override = _override_row(object_id, parent, text, sources)
        except _OverrideRow as exc:
            reason = str(exc)
            dropped.add(reason, f"a context override of object '{label}' is dropped: {reason}")
            continue
        except Exception:  # a crafted row must never fail the open, whatever it makes the checks raise
            dropped.add("not valid", f"a context override of object '{label}' is dropped: not valid")
            continue
        if not override.is_default:
            overrides[override.object_id] = override
    return overrides, (*notes, *dropped.lines())


def _decode_sources(
    conn: sqlite3.Connection,
    name: str,
    blobs: dict[str, np.ndarray],
    file_rows: dict[str, tuple[StoredFile, ...]],
) -> tuple[dict[str, StoredSource], tuple[str, ...]]:
    """The sources of the file, and the warnings for each stored change report that is dropped (F8). A dropped
    report leaves its source with no last report, and the open goes on."""
    sources: dict[str, StoredSource] = {}
    report_warnings: list[str] = []
    for source_id, text in conn.execute("SELECT id, data FROM source_dataset").fetchall():
        data = _parse_json(name, "source_dataset", text)
        with _refusing(name, "source_dataset"):
            dataset = codec.decode(SourceDataset, data["dataset"], blobs)
            clip = None if data["clip"] is None else codec.decode(ClipRegion, data["clip"], blobs)
            resolution = data["resolution_m"]
            resolution = None if resolution is None else float(resolution)
            warnings = _strings(data["warnings"])
            shown = data.get("shown", True)  # a file from before T-157 has no key: every source is shown
        raw_report = data.get("changes")  # a file from before T-156 has no key: no report
        changes: ChangeReport | None = None
        if raw_report is not None:
            try:
                changes = _checked_report(raw_report)
            except _ReportRefused as exc:
                report_warnings.append(f"the change report of '{quoted(dataset.name)}' is dropped: {exc}")
        if not isinstance(shown, bool):
            raise _damaged(name, "source_dataset", "a source's shown flag is not true or false")
        if dataset.id != source_id or dataset.settings.clip != clip:
            raise _damaged(name, "source_dataset", "a source record does not match its own settings")
        if not _reader_name_usable(dataset.format_id):
            raise _damaged(name, "source_dataset", "a reader name is not usable")
        if isinstance(dataset.origin, ProviderOrigin):
            try:
                provider_cache.provider_cache_dir(dataset.origin.provider_id)
            except ValueError:
                raise _damaged(name, "source_dataset", "a provider id is not usable") from None
        files = file_rows.get(source_id, ())
        _check_source_files(name, dataset, files)
        sources[source_id] = StoredSource(dataset, warnings, resolution, files, shown, changes)
    if set(file_rows) - set(sources):
        raise _damaged(name, "source_file", "a file belongs to a source the file does not hold")
    return sources, tuple(report_warnings)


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
    _check_caps(conn, name)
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
    file_rows = _decode_file_rows(conn, name)
    sources, report_warnings = _decode_sources(conn, name, blobs, file_rows)
    overrides, override_warnings = _decode_overrides(conn, sources)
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
        overrides=overrides,
        override_warnings=override_warnings,
        report_warnings=report_warnings,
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


@contextmanager
def _migrated_copy(source: sqlite3.Connection, version: int, name: str, store: ProjectStore | None):
    """A copy of the file, upgraded to the current schema, in a temporary file.

    The copy lies beside the working store, or in the system's temporary folder when there is no store.
    A2 decision 5 asks for a copy on disk.
    It is deleted when the read ends, whether it worked or not, and the file on disk is never changed."""
    holder = (
        tempfile.TemporaryDirectory(prefix="coypub-migrate-") if store is None else nullcontext(store.root)
    )
    with holder as folder:
        copy_path = Path(folder) / f"migrate-{uuid.uuid4().hex}.coypub"
        try:
            copy = sqlite3.connect(copy_path)
            try:
                configure_reader(copy)
                source.backup(copy)
                try:
                    migrations.upgrade(copy, version)
                except MigrationError as exc:
                    raise ProjectFileError(f"'{name}' cannot be upgraded: {exc}") from None
                yield copy
            finally:
                copy.close()
        finally:
            _remove_leftovers(copy_path)


def _blob_chunks(blob: sqlite3.Blob) -> Iterator[bytes]:
    while chunk := blob.read(project_store.CHUNK):
        yield chunk


def _extract_member(
    conn: sqlite3.Connection,
    name: str,
    source_id: str,
    position: int,
    member: StoredFile,
    target: Path,
) -> tuple[str, int]:
    """Stream one embedded file into `target`, hashing it.
    It must be the size and the hash its row records."""
    row = conn.execute(
        "SELECT rowid FROM source_file WHERE source_id = ? AND ordinal = ?", (source_id, position)
    ).fetchone()
    if row is None:
        raise _damaged(name, "source_file", "a file row is missing")
    with conn.blobopen("source_file", "data", row[0], readonly=True) as blob:
        if len(blob) != member.size:
            raise _damaged(name, "source_file", f"file {position + 1} is not the size its row records")
        try:
            digest, size = project_store.write_hashed(_blob_chunks(blob), target)
        except OSError as exc:
            raise OSError(
                f"could not copy '{quoted(member.name)}' into the project's working store: "
                f"{exc.strerror or exc}"
            ) from exc
    if digest != member.sha256 or size != member.size:
        raise _damaged(
            name, "source_file", f"the stored bytes of file {position + 1} do not match its SHA-256"
        )
    return digest, size


def _extract_group(
    conn: sqlite3.Connection,
    name: str,
    source_id: str,
    files: tuple[StoredFile, ...],
    index: int,
    members: list[int],
    store: ProjectStore,
    declared: tuple[str, ...],
) -> tuple[Path, list[tuple[int, str]]]:
    """Extract one input and its companions into one group.
    Returns the group's folder and each member's position and stored extension."""
    input_name = files[index].name
    staging = store.new_staging()
    pairs: list[tuple[int, str, str, int]] = []  # position, stored extension, SHA-256, size
    try:
        for position in members:
            member = files[position]
            is_input = position == index
            suffix = project_store.member_suffix(
                input_name, member.name, is_input=is_input, reader_suffixes=declared
            )
            if suffix is None:
                raise _damaged(name, "source_file", "a file has a type the project does not read")
            digest, size = _extract_member(
                conn, name, source_id, position, member, staging / f"{DATA_STEM}{suffix}"
            )
            pairs.append((position, suffix, digest, size))
        folder, _made = store.commit(staging, [(digest, suffix, size) for _p, suffix, digest, size in pairs])
    finally:
        project_store.drop_folder(staging)
    return folder, [(position, suffix) for position, suffix, _digest, _size in pairs]


def _extract_source(
    conn: sqlite3.Connection,
    name: str,
    source_id: str,
    files: tuple[StoredFile, ...],
    store: ProjectStore,
    declared: tuple[str, ...],
) -> tuple[StoredFile, ...]:
    """Extract one source's files into the store, one group per input with its companions (A2 decision 2)."""
    placed: list[StoredFile | None] = [None] * len(files)
    for index, input_file in enumerate(files):
        if input_file.companion_of is not None:
            continue
        members = [index] + [p for p, f in enumerate(files) if f.companion_of == index]
        folder, stored_members = _extract_group(conn, name, source_id, files, index, members, store, declared)
        for position, suffix in stored_members:
            path = folder / f"{DATA_STEM}{suffix}"
            store.record(path, files[position].name)
            placed[position] = replace(files[position], path=path)
    if any(file is None for file in placed):
        raise _damaged(name, "source_file", "a file has no group")
    return tuple(file for file in placed if file is not None)


def _extract_document(
    conn: sqlite3.Connection, name: str, document: ProjectDocument, store: ProjectStore
) -> ProjectDocument:
    sources: dict[str, StoredSource] = {}
    for source_id, stored in document.sources.items():
        if stored.files:
            reader = _reader_named(stored.dataset.format_id)
            declared = () if reader is None else tuple(reader.suffixes)
            files = _extract_source(conn, name, source_id, stored.files, store, declared)
            stored = replace(stored, files=files)
        sources[source_id] = stored
    return replace(document, sources=sources)


def _read_connection(conn: sqlite3.Connection, name: str, store: ProjectStore | None) -> ProjectDocument:
    document = _decode_document(conn, name)
    if store is None or not any(stored.files for stored in document.sources.values()):
        return document
    return _extract_document(conn, name, document, store)


def read_document(path: Path, store: ProjectStore | None = None) -> ProjectDocument:
    """Read and validate the project file at `path` (absolute, existing).

    Raises `ProjectFileError` with the reason when the file is not a readable COYPU Builder project.
    The file on disk is never modified.
    With `store`, the files the project embeds are extracted into it.
    Each file's `path` is then its working copy.
    Without a store, the files keep only their metadata (`path` None)."""
    name = path.name
    try:
        source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise ProjectFileError(f"'{name}' cannot be opened: {exc}") from exc
    try:
        configure_reader(source)
        version = _check_file(source, name)
        if version < migrations.CURRENT_SCHEMA_VERSION:
            with _migrated_copy(source, version, name, store) as copy:
                return _read_connection(copy, name, store)
        return _read_connection(source, name, store)
    except sqlite3.DatabaseError:
        raise ProjectFileError(f"'{name}' is damaged: SQLite could not read it") from None
    finally:
        source.close()
