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
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from coypu_design.alignment.alignment_design import AlignmentDesign, ChainageBreak
from coypu_design.alignment.parallel import DerivedTrack
from coypu_design.cost.schema import KIND as PRICELIST_KIND
from coypu_design.materials.schema import KIND as MATERIAL_KIND
from coypu_design.wbs.schema import KIND as WBS_KIND
from coypu_document import (
    cable_rows,  # T-282: the cable routes and the cables
    camera_path_rows,  # noqa: F401  (T-235 B: registers the camera path's design table)
    codec,
    design_codec,
    drainage_rows,  # T-330: the drainage's nodes and links
    junction_rows,
    label_rows,  # noqa: F401  (T-275: registers the place label's design table)
    links,
    migrations,
    placement_rows,
    review_rows,
    run_plan_rows,  # noqa: F401  (T-295: registers the service plan's design table)
    sheet_rows,
    structure_rows,
    timetable_rows,  # noqa: F401  (T-311: registers the timetable's design table)
)
from coypu_document import cache as provider_cache
from coypu_document import engine_sources as kept_sources
from coypu_document import store as project_store
from coypu_document.definitions import DefinitionRecord
from coypu_document.design_tables import DesignRow
from coypu_document.links import SourceInfo, info_field_error
from coypu_document.migrations import MigrationError
from coypu_document.readers import NO_READERS, ReaderCatalogue
from coypu_document.store import DATA_STEM, ProjectStore, StoredFile, quoted
from coypu_kernel import __version__
from coypu_kernel.crs import BasePoint, ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kinematics.run import KinematicsRun, Stop
from coypu_kinematics.trainset_def import Trainset
from coypu_model.context import ObjectOverride, refused_character
from coypu_model.context_models import CONTEXT_OBJECT_KINDS
from coypu_model.review import ReviewTopic
from coypu_model.sources import (
    ANCHOR_MAX_M,
    MAX_REPORTED_CHANGES,
    BBoxClip,
    ChangedObject,
    ChangeReport,
    CorridorClip,
    FileOrigin,
    ObjectRecord,
    ProviderOrigin,
    SourceDataset,
    SourceKind,
    anchor_or_none,
)

APP_ID = "coypu-builder"
SUFFIX = ".coypub"
REQUIRED_TABLES = ("project", "entity", "blob", "source_dataset", "source_file")
STOPS_ROW_ID = "stops"
RULES_KIND = "rules_setting"  # the entity kind of the project's rule-pack setting (T-189, ADR 0021 §1)
RULES_ROW_ID = "rules_setting"  # its one row
ISSUE_NOTE_KIND = "issue_note"  # the entity kind of a note on a check's issue (T-189, ADR 0021 §3)
ISSUE_NOTE_PREFIX = "issue_note:"  # an issue note's row id is this prefix and the issue's id
MAX_ISSUE_NOTE_CHARS = 2_000  # the longest note a user can write on an issue
MAX_RULE_PACKS = 256  # the most rule packs a project names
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
FETCHED_AT_SLACK = provider_cache.FETCHED_AT_SLACK  # a fetch time may run this far ahead of the clock
_BODY_NAME = re.compile(r"body([1-9][0-9]{0,5})(\.[a-z0-9]{1,16})", re.ASCII)  # a snapshot's body, exactly
REPORT_COUNT_MAX = 10**9  # the largest count a stored change report may hold (F8)
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SHA256_TOKEN = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
ClipRegion = CorridorClip | BBoxClip
FILE_BODY_TABLE = "file_body"  # the bytes of an embedded file or a snapshot, by SHA-256 (ADR 0014 §4)

REQUIRED_TABLES_V2 = (
    "variant",
    "history",
    "stage",
    "wbs",
    "ifc_map",
    "definition",
    "source_object",
    "file_body",
)  # schema 2 (ADR 0014 §4, and T-166 B2)
_PROJECT_TABLE = (
    "CREATE TABLE project ("
    " id TEXT NOT NULL, name TEXT NOT NULL, schema_version INTEGER NOT NULL, app TEXT NOT NULL,"
    " tool_version TEXT NOT NULL, crs TEXT, base_point TEXT, created_at TEXT NOT NULL,"
    " saved_at TEXT NOT NULL, " + ", ".join(migrations.PROJECT_COLUMNS) + ")"
)
_ENTITY_TABLE = (
    "CREATE TABLE entity ( id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, data TEXT NOT NULL, "
    + ", ".join(migrations.ENTITY_COLUMNS)
    + ")"
)
SCHEMA: tuple[str, ...] = (
    _PROJECT_TABLE,
    _ENTITY_TABLE,
    "CREATE TABLE blob ( id TEXT PRIMARY KEY, dtype TEXT NOT NULL, shape TEXT NOT NULL, data BLOB NOT NULL)",
    "CREATE TABLE source_dataset (id TEXT PRIMARY KEY, data TEXT NOT NULL)",
    migrations.SOURCE_FILE_TABLE_3,
    *migrations.NEW_TABLES,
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
    ifc_global_id: str | None = None  # the GlobalId of the IfcAlignment it was imported from (T-223 B)
    chainage_breaks: tuple[ChainageBreak, ...] = ()  # the station equations of its file (T-309)


@dataclass(frozen=True)
class StoredRun:
    run: KinematicsRun
    source: str
    alignment_id: str | None = None  # an alignment, or a design (T-173)
    trainset_id: str | None = None
    attached_key: str | None = None  # the design's content key when the run was attached (T-173)


_PRODUCT_ID = re.compile(r"arr:[0-9a-f]{64}", re.ASCII)


@dataclass(frozen=True)
class StoredReading:
    """A source's reading record (T-181, F90): the fingerprint of the parse that made its payloads, and the
    blob ids of the products that hold them. `text` is the JSON object the source row keeps under `reading`.
    `products` are the bytes this value holds, by blob id: those a parse has just made (written beside the
    commit that records them) or those an open read from the file; empty when the working copy holds them.
    The record's meaning is the reader's (`coypu_io_gis.sources.runner`); this module only keeps it."""

    text: str
    products: Mapping[str, bytes] = field(default_factory=dict, compare=False)

    def product_ids(self) -> tuple[str, ...]:
        """The blob ids the record names, in its order; a value that is not a blob id is left out."""
        try:
            record = json.loads(self.text)
            listed = record.get("products") if isinstance(record, dict) else None
        except (TypeError, ValueError, RecursionError):
            return ()
        if not isinstance(listed, list):
            return ()
        ids = (item.get("blob") for item in listed if isinstance(item, dict))
        return tuple(dict.fromkeys(i for i in ids if isinstance(i, str) and _PRODUCT_ID.fullmatch(i)))

    def bare(self) -> StoredReading:
        """The record without the bytes: what a session keeps once the working copy holds them."""
        return self if not self.products else StoredReading(self.text)


@dataclass(frozen=True)
class StoredSource:
    dataset: SourceDataset
    warnings: tuple[str, ...] = ()
    resolution_m: float | None = None
    files: tuple[StoredFile, ...] = ()  # a file source's inputs, then their companions (A2 decision 1)
    shown: bool = True  # False while the user hides the source (T-157); a file without the key shows it
    changes: ChangeReport | None = None  # the source's last change report (T-156); None when it has none
    fetched_at: str | None = None  # a snapshot source: the newest response time of its bodies, UTC (T-156 A2)
    damage: str | None = None  # a snapshot source whose embedded body does not match its digest, on read (A2)
    # True when the save writes the source as it was read: its records, origin and bodies, unchecked (fix 2)
    as_read: bool = False
    # the fingerprint and products of its last parse (T-181); a linked source's products are in this
    # computer's reading cache, never in the project (`readings.py`, T-312)
    reading: StoredReading | None = None
    info: SourceInfo = SourceInfo()  # the fields of a common data environment (T-312)

    @property
    def linked(self) -> bool:
        """Whether the source's files are links (T-312): they all are, or none is."""
        return bool(self.files) and all(file.linked for file in self.files)


@dataclass(frozen=True)
class StoredDesign:
    """An alignment design read from its design row (T-173, ADR 0015, ADR 0014 §5): the design and its
    derivation report (the row's `data`), the imported alignment it was derived from (its `provenance`), and
    the row's `variant_id`, `lineage` and `status`. The row itself is a `DesignRow` of
    `ProjectDocument.design`; this is its decoded view (`stored_design`, `alignment_design_row`). A derived
    parallel track (T-178) also holds its `derived` record, which names its reference by lineage. A design
    with a line speed (T-190) holds it in km/h."""

    design: AlignmentDesign
    source_alignment_id: str | None = None
    derivation: Mapping[str, Any] | None = None
    variant_id: str | None = None
    lineage: str | None = None
    status: str = "new"
    derived: DerivedTrack | None = None
    section_regions: tuple[design_codec.RegionRecord, ...] = ()
    # A junction's generated leg, and a design that continues from a leg's end (T-187, ADR 0020 §3)
    generated: design_codec.Generated | None = None
    continues: design_codec.Continues | None = None
    line_speed_kmh: float | None = None
    # A track category and the ranges that lie in a station (T-285)
    category: str | None = None
    station_ranges: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True)
class VariantRecord:
    """One row of the `variant` table (ADR 0014 §4). Exactly one variant of a project is preferred."""

    id: str
    name: str
    preferred: bool
    parent_id: str | None
    created: str
    note: str


SECTION_DEFINITION_KIND = "section"  # a section assembly a design uses (T-179)
DOCUMENT_DEFINITION_KINDS = (
    frozenset({SECTION_DEFINITION_KIND, junction_rows.FAMILY_KIND, placement_rows.MODEL_KIND})
    | placement_rows.DEFINITION_KINDS
    | structure_rows.DEFINITION_KINDS
    | cable_rows.DEFINITION_KINDS
    | drainage_rows.DEFINITION_KINDS
    | sheet_rows.DEFINITION_KINDS
    | {WBS_KIND, PRICELIST_KIND, MATERIAL_KIND}
)
"""The kinds of `definition` row the document holds and the commands record (ADR 0014 §4): the sections the
designs use (T-179), the junction families the junctions name (T-187), the items and assemblies the placed
objects name (T-191), the layout rules the rule generators name (T-197), the imported models (T-192), the
structure families (T-195), the cable route types (T-282), the drainage parts (T-330), the WBS templates the
project applied (T-210), the drawing definitions the sheets name (T-215 B: `sheet`, `drawing_style`,
`drawing_set`), the price lists the project embeds (T-212) and the materials (T-278). A rule pack's row
(T-189) is written outside the commands, once by its content, and read from the working copy; the document
leaves it in the table untouched."""
MAX_DEFINITIONS = 1024
MAX_DEFINITION_BYTES = 1024 * 1024  # the definition loader's own cap (`coypu_params.loader.MAX_BYTES`)


@dataclass(frozen=True)
class IfcMapRecord:
    """One row of the `ifc_map` table (ADR 0014 §4, amended by ADR 0024 §3 and §4).

    It holds the IFC class and predefined type the user set for one entity. `global_id` is the GlobalId the
    export writes for the entity, stored when the override is set, so the column is never null: an object's
    comes from its `guid`, any other entity's from its id (F216, T-250). A document written before T-250 may
    hold an object's id-based GlobalId here; it is not rewritten, and the export never reads the column.
    `exported_at` is no longer written: an export does not change the document.
    """

    entity_id: str
    ifc_class: str
    predefined_type: str | None
    global_id: str


@dataclass(frozen=True)
class StageRecord:
    """One row of the `stage` table (ADR 0014 §4, D52): a construction stage with its planned dates (ISO
    `YYYY-MM-DD`, or null). `order` is its place in the list."""

    id: str
    name: str
    order: int
    planned_start: str | None
    planned_end: str | None
    note: str


@dataclass(frozen=True)
class WbsRecord:
    """One row of the `wbs` table (ADR 0027 §6): a node of the work breakdown structure. `parent_id` is None
    for a top node. The tree is shared by every variant, so its rows are context rows."""

    id: str
    parent_id: str | None
    code: str
    name: str


def base_variant(project_id: str, created: str) -> VariantRecord:
    """The Base variant of a project: the preferred one, written when a project has no other variant."""
    return VariantRecord(
        id=migrations.base_variant_id(project_id),
        name=migrations.BASE_VARIANT_NAME,
        preferred=True,
        parent_id=None,
        created=created,
        note="",
    )


@dataclass(frozen=True)
class RulesSetting:
    """The project's rule packs (T-189, ADR 0021 §1): the hashes of the packs it holds, in the order they were
    added, and the active pack of each mode, as (mode, hash) pairs by mode. Each pack's text is in the
    `definition` table, by its hash."""

    packs: tuple[str, ...] = ()
    active: tuple[tuple[str, str], ...] = ()

    @property
    def is_default(self) -> bool:
        return not self.packs and not self.active

    def active_hash(self, mode: str) -> str | None:
        return dict(self.active).get(mode)


@dataclass(frozen=True)
class IssueNote:
    """A user's note on a check's issue (T-189, ADR 0021 §3), keyed by the issue's stable id, so it outlives
    the issue's regeneration."""

    issue_id: str
    text: str
    accepted: bool


def issue_note_row_id(issue_id: str) -> str:
    return ISSUE_NOTE_PREFIX + issue_id


@dataclass(frozen=True)
class ProjectDocument:
    """A project as the file holds it: plain domain values, keyed by their ids. `overrides` are the object
    overrides by object GUID; `override_warnings` name the rows that were dropped on read (T-156).
    `variants` is empty for a project with no variant of its own: the file then holds the Base variant alone.
    `revision` and `history_cursor` are the schema-2 counters of the project row (ADR 0014 §4)."""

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
    variants: tuple[VariantRecord, ...] = ()
    revision: int = 0
    history_cursor: int = 0
    # The design rows (entity rows with a variant, T-167) by id, and the construction stages in order (D52).
    # An alignment design is one of these rows (T-173): `alignment_designs` decodes them.
    design: dict[str, DesignRow] = field(default_factory=dict)
    stages: tuple[StageRecord, ...] = ()
    # The work breakdown structure (T-210, ADR 0027 §6): its nodes in the file's order, and the project
    # settings by key, as canonical JSON text (`settings.py`). A setting that is not set has no entry.
    wbs: tuple[WbsRecord, ...] = ()
    settings: dict[str, str] = field(default_factory=dict)
    # The definitions of `DOCUMENT_DEFINITION_KINDS` the file holds, by the SHA-256 of their text: the
    # sections the designs use (T-179) and the items and assemblies the placed objects and generators name
    # (T-191), so a reopen needs no installed catalogue.
    definitions: dict[str, DefinitionRecord] = field(default_factory=dict)
    # The rule packs and the notes on issues (T-189): context rows, one for the setting and one per note.
    rules: RulesSetting = field(default_factory=RulesSetting)
    issue_notes: dict[str, IssueNote] = field(default_factory=dict)
    # COYPU's own inputs the imports kept for `kinematics.compute` (T-170 B2c): one context row; None when the
    # project keeps none, so a project that never imported one writes no row.
    engine_sources: kept_sources.StoredEngineSources | None = None
    # The IFC class overrides of the entities (ADR 0024 §3), by entity id: one `ifc_map` row each.
    ifc_map: dict[str, IfcMapRecord] = field(default_factory=dict)
    # The review topics (T-229 A, ADR 0028 §5): context rows shared by every variant, by entity id. The PNG
    # snapshots they name are in `review_snapshots` by SHA-256: each one a `file_body` row.
    review_topics: dict[str, ReviewTopic] = field(default_factory=dict)
    review_snapshots: dict[str, bytes] = field(default_factory=dict, repr=False)

    def alignment_designs(self) -> dict[str, StoredDesign]:
        """The alignment designs among the design rows, decoded, by id."""
        return {
            row_id: stored_design(row)
            for row_id, row in self.design.items()
            if row.kind == migrations.ALIGNMENT_DESIGN_KIND
        }


_CLOCK: ContextVar[Callable[[], datetime] | None] = ContextVar("coypub_clock", default=None)
"""A fixed clock for the dates a document holds (ADR 0028 §2, the CLI's `--time`); None reads the system
clock."""


def now_iso() -> str:
    clock = _CLOCK.get()
    moment = datetime.now(UTC) if clock is None else clock()
    return moment.isoformat(timespec="seconds")


@contextmanager
def use_clock(clock: Callable[[], datetime] | None) -> Iterator[None]:
    token = _CLOCK.set(clock)
    try:
        yield
    finally:
        _CLOCK.reset(token)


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


# the record a source's row holds, for a step that compares memory with it (T-166 B2)
names_only = _names_only


RowImage = tuple[str, tuple[str, ...], tuple[Any, ...]]
"""One row as a file holds it: its table, its column names and its values, in the same order (T-166 B1)."""


def _image(table: str, row: dict[str, Any]) -> RowImage:
    return table, tuple(row), tuple(row.values())


def emit_rows(conn: sqlite3.Connection, images: Iterable[RowImage]) -> None:
    """Insert each row image into `conn`, in order. A blob is named by its content, so a blob already held is
    kept as it is (T-166 B2): the same array under two entities, or again after an undo, is one row."""
    for table, columns, values in images:
        placeholders = ", ".join("?" for _ in columns)
        names = ", ".join(f'"{column}"' for column in columns)  # quoted: `order` is a keyword (stage table)
        # a blob and a definition are named by their content: one already held is the same row
        verb = "INSERT OR IGNORE" if table in ("blob", "definition", FILE_BODY_TABLE) else "INSERT"
        if table == migrations.PROJECT_SETTING_TABLE:
            ensure_setting_table(conn)
        _insert(conn, f"{verb} INTO {table} ({names}) VALUES ({placeholders})", values)


def review_images(topic: ReviewTopic, bodies: Mapping[str, bytes]) -> list[RowImage]:
    """A review topic's row, and the `file_body` row of each snapshot it names that `bodies` holds (T-229 A).
    A snapshot that is already in the file is not written again: `emit_rows` keeps the first row."""
    images = [
        _image(
            "entity",
            {"id": topic.id, "kind": review_rows.KIND, "parent": None, "data": review_rows.topic_text(topic)},
        )
    ]
    for sha256 in review_rows.snapshot_hashes(topic):
        data = bodies.get(sha256)
        if data is not None:
            images.append(_image(FILE_BODY_TABLE, {"sha256": sha256, "size": len(data), "data": data}))
    return images


def _entity_images(
    row_id: str,
    kind: str,
    parent: str | None,
    data: Any,
    blobs: dict[str, np.ndarray],
) -> list[RowImage]:
    images = [
        _image(
            "entity",
            {"id": row_id, "kind": kind, "parent": parent, "data": json.dumps(data, ensure_ascii=False)},
        )
    ]
    for blob_id, arr in blobs.items():
        images.append(
            _image(
                "blob",
                {
                    "id": blob_id,
                    "dtype": arr.dtype.str,
                    "shape": json.dumps(list(arr.shape)),
                    "data": arr.tobytes(),
                },
            )
        )
    return images


def source_file_images(source_id: str, files: tuple[StoredFile, ...]) -> list[RowImage]:
    """The `source_file` rows of one source: each file's name, digest, size, companion link and body key, in
    its order. The bytes are not in them: `write_body` keeps them in `file_body`, under the SHA-256 of the
    bytes (T-166 B2). A linked file has no body key, but the place to look for it (T-312)."""
    return [
        _image(
            "source_file",
            {
                "source_id": source_id,
                "ordinal": ordinal,
                "name": file.name,
                "sha256": file.sha256,
                "size": file.size,
                "companion_of": file.companion_of,
                "body": None if file.linked else file.body_key,
                "storage": "linked" if file.linked else "embedded",
                "root": file.root if file.linked else None,
                "path": file.link if file.linked else None,
            },
        )
        for ordinal, file in enumerate(files)
    ]


def write_body(conn: sqlite3.Connection, file: StoredFile, *, working: bool = False) -> None:
    """Keeps the bytes of one embedded file in `file_body`, streamed from its working copy in chunks, unless
    the database holds them already (T-166 B2: a key names one body, so an undone import's redo and a second
    source of the same bytes find it).

    The key is the SHA-256 of the bytes written, computed as they are written: a write whose bytes do not hash
    to the key the file's row names (`StoredFile.body_key`) is refused, so a key never names other bytes.
    For a file whose bytes are its recorded digest the key is that digest; a snapshot body kept as it was read
    carries the digest of its actual bytes in `body` (T-156 A2, fix round 2). A file that changed in the
    working store since it was imported is refused the same way. A working copy keeps no bytes of an oversize
    file: the save refuses that file before any write (`handlers._refuse_oversize`). A linked file has no
    bytes in the project (T-312), so nothing is written for it."""
    if file.linked:
        return
    if file.path is None:
        raise ProjectFileError(f"'{file.name}' has no working copy to save")
    key = file.body_key
    if conn.execute("SELECT 1 FROM file_body WHERE sha256 = ?", (key,)).fetchone() is not None:
        return
    limit = project_store.oversize(file.name, (file,))
    if limit is not None:
        if not working:
            raise ProjectFileError(f"could not save: {limit}")
        return
    cursor = conn.execute(
        "INSERT INTO file_body (sha256, size, data) VALUES (?, ?, zeroblob(?))", (key, file.size, file.size)
    )
    digest = hashlib.sha256()
    written = 0
    with conn.blobopen("file_body", "data", cursor.lastrowid) as blob:
        for chunk in project_store.file_chunks(file.path):
            written += len(chunk)
            if written > file.size:
                break
            digest.update(chunk)
            blob.write(chunk)
    if written != file.size or digest.hexdigest() != key:
        raise ProjectFileError(
            f"'{file.name}' changed in the working store since it was imported, so it was not written"
        )


def body_name(index: int, suffix: str) -> str:
    """The name a snapshot's body is saved under: its place in the read order and its type (T-156 A2)."""
    return f"body{index + 1}{suffix}"


def _body_kind(name: str) -> str:
    return Path(name).suffix.lower().lstrip(".") or "file"


def _fetched_at_ok(value: Any) -> bool:
    """A provider source's fetch time, by the check every intake and the writer share (T-156 A2, fix 4)."""
    return provider_cache.fetched_at_ok(value)


def declared_suffixes(provider_id: str, readers: ReaderCatalogue) -> tuple[str, ...]:
    """The suffixes the provider's own reader declares for its bodies (T-156 A2, fix round 2: never the format
    the file names). Empty when no registered provider has the id."""
    installed = readers.declared(readers.provider_format(provider_id) or "")
    return () if installed is None else installed


def _count(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ProjectFileError(f"could not save: the {name} must be a whole number of at least 0")
    return value


def variant_images(document: ProjectDocument) -> list[RowImage]:
    """The variant rows. A project with none of its own holds the Base variant alone (ADR 0014 §4)."""
    variants = document.variants or (base_variant(document.project_id, document.created_at),)
    if sum(1 for variant in variants if variant.preferred) != 1:
        raise ProjectFileError("could not save: exactly one variant must be preferred")
    return [variant_image(variant) for variant in variants]


def variant_image(variant: VariantRecord) -> RowImage:
    return _image(
        "variant",
        {
            "id": variant.id,
            "name": variant.name,
            "preferred": 1 if variant.preferred else 0,
            "parent_id": variant.parent_id,
            "created": variant.created,
            "note": variant.note,
        },
    )


def stage_images(stages: Iterable[StageRecord]) -> list[RowImage]:
    return [
        _image(
            "stage",
            {
                "id": stage.id,
                "name": stage.name,
                "order": stage.order,
                "planned_start": stage.planned_start,
                "planned_end": stage.planned_end,
                "note": stage.note,
            },
        )
        for stage in stages
    ]


def ifc_map_images(records: Iterable[IfcMapRecord]) -> list[RowImage]:
    """The `ifc_map` rows of `records`; `exported_at` is written as null (ADR 0024 §4)."""
    return [
        _image(
            "ifc_map",
            {
                "entity_id": record.entity_id,
                "ifc_class": record.ifc_class,
                "predefined_type": record.predefined_type,
                "global_id": record.global_id,
                "exported_at": None,
            },
        )
        for record in records
    ]


WBS_COLUMNS = ("id", "parent_id", "code", "name")
SETTING_COLUMNS = ("key", "value")


def wbs_image(record: WbsRecord) -> RowImage:
    return "wbs", WBS_COLUMNS, (record.id, record.parent_id, record.code, record.name)


def wbs_images(nodes: Iterable[WbsRecord]) -> list[RowImage]:
    return [wbs_image(node) for node in nodes]


def setting_image(key: str, text: str) -> RowImage:
    """A `project_setting` row: the key and the canonical JSON text of its value (`settings.py`)."""
    return migrations.PROJECT_SETTING_TABLE, SETTING_COLUMNS, (key, text)


def setting_images(values: Mapping[str, str]) -> list[RowImage]:
    return [setting_image(key, text) for key, text in values.items()]


def has_table(conn: sqlite3.Connection, name: str) -> bool:
    found = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,))
    return found.fetchone() is not None


def ensure_setting_table(conn: sqlite3.Connection) -> None:
    """Creates `project_setting` when a setting is written into a project that has none yet (T-210)."""
    conn.execute(migrations.PROJECT_SETTING_TABLE_SQL)


def drop_setting_table_if_empty(conn: sqlite3.Connection) -> None:
    """Drops `project_setting` when it holds no row, so a project with no setting holds no such table: the
    state of a project is the same whether its last setting was set or undone (T-210)."""
    if not has_table(conn, migrations.PROJECT_SETTING_TABLE):
        return
    if conn.execute(f"SELECT COUNT(*) FROM {migrations.PROJECT_SETTING_TABLE}").fetchone()[0] == 0:
        conn.execute(f"DROP TABLE {migrations.PROJECT_SETTING_TABLE}")


def _base_point_text(document: ProjectDocument) -> str | None:
    base = document.base_point
    if base is None:
        return None
    return json.dumps({"easting": base.easting, "northing": base.northing, "height": base.height})


DEFINITION_COLUMNS = ("sha256", "kind", "name", "version", "media_type", "text")


def definition_image(record: DefinitionRecord) -> RowImage:
    """A `definition` row: a section's (T-179), an item's or an assembly's (T-191) text by its SHA-256."""
    values = (record.sha256, record.kind, record.name, record.version, record.media_type, record.text)
    return "definition", DEFINITION_COLUMNS, values


def place_image(document: ProjectDocument) -> RowImage:
    """The project's coordinate system and base point, the part of the `project` row a command changes
    (T-166 B2: an import sets them, and its undo puts them back). The identity, the save time and the counters
    are not in it."""
    return _image("project", {"crs": _crs_text(document.crs), "base_point": _base_point_text(document)})


def project_image(document: ProjectDocument, saved_at: str) -> RowImage:
    """The one `project` row: identity, the base point, the saved time and the schema-2 counters."""
    return _image(
        "project",
        {
            "id": document.project_id,
            "name": document.name,
            "schema_version": migrations.CURRENT_SCHEMA_VERSION,
            "app": APP_ID,
            "tool_version": __version__,
            "crs": _crs_text(document.crs),
            "base_point": _base_point_text(document),
            "created_at": document.created_at,
            "saved_at": saved_at,
            "revision": _count(document.revision, "revision"),
            "history_cursor": _count(document.history_cursor, "history_cursor"),
        },
    )


def alignment_images(alignment_id: str, stored: StoredAlignment) -> list[RowImage]:
    encoded, blobs = codec.encode(stored.alignment, split=True)
    data = {
        "alignment": encoded,
        "warnings": list(stored.warnings),
        "profile_idealised": stored.profile_idealised,
    }
    if stored.ifc_global_id is not None:  # only an IFC import writes it, so other rows keep their bytes
        data["ifc_global_id"] = stored.ifc_global_id
    if stored.chainage_breaks:  # as above
        data["chainage_breaks"] = design_codec.breaks_to_builtin(stored.chainage_breaks)
    return _entity_images(alignment_id, "alignment", None, data, blobs)


def run_images(run_id: str, stored: StoredRun) -> list[RowImage]:
    encoded, blobs = codec.encode(stored.run, split=True)
    data = {"run": encoded, "source": stored.source, "trainset_id": stored.trainset_id}
    if stored.attached_key is not None:  # written only for a run attached to a design (T-173)
        data["attached_key"] = stored.attached_key
    return _entity_images(run_id, "run", stored.alignment_id, data, blobs)


def trainset_images(trainset_id: str, trainset: Trainset) -> list[RowImage]:
    encoded, blobs = codec.encode(trainset, split=True)
    return _entity_images(trainset_id, "trainset", None, encoded, blobs)


def stops_images(stops: tuple[Stop, ...]) -> list[RowImage]:
    encoded_stops, stop_blobs = codec.encode(stops)
    return _entity_images(STOPS_ROW_ID, "stops", None, encoded_stops, stop_blobs)


def source_images(source_id: str, stored: StoredSource) -> list[RowImage]:
    """The `source_dataset` row of one source: its header, which is its record without its objects (T-166 B2),
    with its settings, clip, report and flags. The objects and the files have rows of their own, so an edit of
    the header (a rename, the shown flag) images this one row, whatever the object count."""
    header = replace(_names_only(stored.dataset), objects=())
    dataset_value, resolution = _storable_numbers(header, stored.resolution_m)
    _check_storable_source(source_id, dataset_value, stored)
    dataset, dataset_blobs = codec.encode(dataset_value)
    clip, clip_blobs = codec.encode(dataset_value.settings.clip)
    changes, changes_blobs = codec.encode(_storable_report(stored.changes))
    if dataset_blobs or clip_blobs or changes_blobs:
        raise TypeError("a source record holds no arrays")
    data = {
        "dataset": dataset,
        "warnings": list(stored.warnings),
        "resolution_m": resolution,
        "shown": stored.shown,
    }
    data["clip"] = clip
    data["changes"] = changes
    # advisory (fix round 5): a time the reader would not accept is written as null, never refused
    kept = stored.fetched_at if stored.fetched_at is not None and _fetched_at_ok(stored.fetched_at) else None
    data["fetched_at"] = kept  # a file from before T-156 A2 has no key: no time
    if stored.reading is not None:
        data["reading"] = json.loads(stored.reading.text)
    if stored.info != SourceInfo():  # a source without any field keeps the row it always had (T-312)
        data["info"] = asdict(stored.info)
    images = [_image("source_dataset", {"id": source_id, "data": json.dumps(data, ensure_ascii=False)})]
    return images if stored.linked else images + product_images(stored.reading)


def product_images(reading: StoredReading | None) -> list[RowImage]:
    """The `blob` rows of the products `reading` holds the bytes of (T-181): each a `|u1` array named by its
    content, so the commit that records the reading writes them beside it, and the sweep keeps each while a
    row or a change set names it."""
    if reading is None:
        return []
    return [
        _image("blob", {"id": blob_id, "dtype": "|u1", "shape": json.dumps([len(data)]), "data": data})
        for blob_id, data in reading.products.items()
    ]


def source_object_images(source_id: str, dataset: SourceDataset) -> list[RowImage]:
    """One `source_object` row per object record, in the record's order (the table's rowid keeps that
    order)."""
    images: list[RowImage] = []
    for record in dataset.objects:
        encoded, _no_arrays = codec.encode(record)
        images.append(
            _image(
                "source_object",
                {
                    "source_id": source_id,
                    "key": record.key,
                    "guid": record.id,
                    "data": json.dumps(encoded, ensure_ascii=False),
                },
            )
        )
    return images


def override_images(object_id: str, override: ObjectOverride) -> list[RowImage]:
    data = {"hidden": override.hidden, "height_m": override.height_m, "note": override.note}
    return _entity_images(object_id, OVERRIDE_KIND, override.source_id, data, {})


def rules_images(setting: RulesSetting) -> list[RowImage]:
    """The rule-pack setting's row; none while it is the default (no pack), so older files read the same."""
    if setting.is_default:
        return []
    data = {"packs": list(setting.packs), "active": dict(setting.active)}
    return _entity_images(RULES_ROW_ID, RULES_KIND, None, data, {})


def engine_sources_images(stored: kept_sources.StoredEngineSources) -> list[RowImage]:
    """The `engine_sources` row (T-170 B2c): its record, and each kept text and the other inputs as `|u1`
    blobs named by their content, so a change set names them and never carries them."""
    data, blobs = kept_sources.encode(stored)
    return _entity_images(kept_sources.ROW_ID, kept_sources.KIND, None, data, blobs)


def issue_note_images(note: IssueNote) -> list[RowImage]:
    data = {"issue_id": note.issue_id, "text": note.text, "accepted": note.accepted}
    return _entity_images(issue_note_row_id(note.issue_id), ISSUE_NOTE_KIND, None, data, {})


def _digest(value: Any) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise TypeError("a SHA-256 digest is needed")
    return value


def _rules_setting(data: Any) -> RulesSetting:
    if not isinstance(data, dict) or set(data) != {"packs", "active"}:
        raise TypeError("the rule-pack setting's fields are not valid")
    packs = data["packs"]
    active = data["active"]
    if not isinstance(packs, list) or len(packs) > MAX_RULE_PACKS or not isinstance(active, dict):
        raise TypeError("the rule-pack setting is not valid")
    digests = tuple(_digest(item) for item in packs)
    if len(set(digests)) != len(digests):
        raise TypeError("the rule-pack setting names a pack twice")
    pairs = tuple(sorted((_text(mode), _digest(digest)) for mode, digest in active.items()))
    if any(digest not in digests for _mode, digest in pairs):
        raise TypeError("an active rule pack is not one of the project's packs")
    return RulesSetting(digests, pairs)


def _issue_note(row_id: str, data: Any) -> IssueNote:
    if not isinstance(data, dict) or set(data) != {"issue_id", "text", "accepted"}:
        raise TypeError("an issue note's fields are not valid")
    note = IssueNote(_text(data["issue_id"]), _text(data["text"]), _flag(data["accepted"]))
    if row_id != issue_note_row_id(note.issue_id) or len(note.text) > MAX_ISSUE_NOTE_CHARS:
        raise TypeError("an issue note is not valid")
    return note


def alignment_design_row(design_id: str, stored: StoredDesign) -> DesignRow:
    """The design row of an alignment design (T-173 in T-167's design rows, ADR 0014 §5): an `entity` row of
    kind `alignment_design` whose `data` holds the design and its derivation report, and whose `provenance`
    names the imported alignment it was derived from. Stage, layer, WBS and props start empty."""
    if stored.status not in migrations.STATUSES:
        raise ProjectFileError(f"design '{design_id}' has the status {stored.status!r}")
    if stored.variant_id is None or stored.lineage is None:
        raise ProjectFileError(f"design '{design_id}' needs a variant and a lineage")
    return DesignRow(
        id=design_id,
        kind=migrations.ALIGNMENT_DESIGN_KIND,
        parent=None,
        data=design_codec.data_text(
            stored.design,
            stored.derivation,
            stored.derived,
            stored.section_regions,
            generated=stored.generated,
            continues=stored.continues,
            line_speed_kmh=stored.line_speed_kmh,
            category=stored.category,
            station_ranges=stored.station_ranges,
        ),
        variant_id=stored.variant_id,
        lineage=stored.lineage,
        status=stored.status,
        provenance=design_codec.provenance_text(stored.source_alignment_id),
    )


def stored_design(row: DesignRow) -> StoredDesign:
    """The alignment design a design row holds. Raises `design_codec.DesignCodecError` naming the rule when
    the row does not hold one."""
    if row.kind != migrations.ALIGNMENT_DESIGN_KIND:
        raise design_codec.DesignCodecError(f"row '{row.id}' is a '{row.kind}', not an alignment design")
    if row.status not in migrations.STATUSES:
        raise design_codec.DesignCodecError(f"design '{row.id}' has the status {row.status!r}")
    design, derivation = design_codec.data_from_text(row.data, row.id)
    return StoredDesign(
        design=design,
        source_alignment_id=design_codec.source_from_provenance(row.provenance),
        derivation=derivation,
        variant_id=row.variant_id,
        lineage=row.lineage,
        status=row.status,
        derived=design_codec.derived_from_text(row.data),
        section_regions=design_codec.regions_from_text(row.data),
        generated=design_codec.generated_from_text(row.data),
        continues=design_codec.continues_from_text(row.data),
        line_speed_kmh=design_codec.line_speed_from_text(row.data),
        category=design_codec.category_from_text(row.data),
        station_ranges=design_codec.station_ranges_from_text(row.data),
    )


def _check_alignment_designs(
    name: str, design: Mapping[str, DesignRow], alignments: Mapping[str, Any]
) -> None:
    """Every alignment design among the design rows holds a valid design, and the imported alignment it names
    is in the file. Refused, not guessed, when one does not."""
    for row_id, row in design.items():
        if row.kind != migrations.ALIGNMENT_DESIGN_KIND:
            continue
        try:
            stored = stored_design(row)
        except (design_codec.DesignCodecError, ValueError) as exc:
            raise _damaged(name, "entity", f"design '{row_id}': {exc}") from None
        if stored.source_alignment_id is not None and stored.source_alignment_id not in alignments:
            raise _damaged(name, "entity", f"design '{row_id}' refers to a source the file does not hold")


def _insert_rows(
    conn: sqlite3.Connection, document: ProjectDocument, saved_at: str, *, working: bool = False
) -> None:
    """The rows of `document`. A save's rows are refused before any is written when the file cannot hold them
    (the source count and the file sizes, re-review item 3); a working copy takes them all, and the save
    refuses them instead (`handlers._refuse_oversize`)."""
    if not working and len(document.sources) > MAX_SOURCES:
        raise ProjectFileError(f"could not save: a project file holds at most {MAX_SOURCES} sources")
    emit_rows(conn, [project_image(document, saved_at)])
    emit_rows(conn, variant_images(document))
    emit_rows(conn, stage_images(document.stages))
    emit_rows(conn, ifc_map_images(document.ifc_map[key] for key in sorted(document.ifc_map)))
    emit_rows(conn, wbs_images(document.wbs))
    emit_rows(conn, setting_images(document.settings))
    for alignment_id, stored in document.alignments.items():
        emit_rows(conn, alignment_images(alignment_id, stored))
    for run_id, stored in document.runs.items():
        emit_rows(conn, run_images(run_id, stored))
    for trainset_id, trainset in document.trainsets.items():
        emit_rows(conn, trainset_images(trainset_id, trainset))
    emit_rows(conn, stops_images(document.stops))
    for design_row in document.design.values():
        emit_rows(conn, [design_row.image()])
    for source_id, stored in document.sources.items():
        emit_rows(conn, source_images(source_id, stored))
        emit_rows(conn, source_object_images(source_id, stored.dataset))
        emit_rows(conn, source_file_images(source_id, stored.files))
        for file in stored.files:
            write_body(conn, file, working=working)
    for object_id, override in document.overrides.items():
        emit_rows(conn, override_images(object_id, override))
    for record in document.definitions.values():
        emit_rows(conn, [definition_image(record)])
    emit_rows(conn, rules_images(document.rules))
    for note in document.issue_notes.values():
        emit_rows(conn, issue_note_images(note))
    if document.engine_sources is not None:
        emit_rows(conn, engine_sources_images(document.engine_sources))
    for topic in document.review_topics.values():
        emit_rows(conn, review_images(topic, document.review_snapshots))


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
    for leftover in (
        temporary,
        temporary.with_name(temporary.name + "-journal"),
        temporary.with_name(temporary.name + "-wal"),
        temporary.with_name(temporary.name + "-shm"),
    ):
        try:
            leftover.unlink(missing_ok=True)
        except OSError:
            pass


def _sync(path: Path) -> None:
    with path.open("r+b") as handle:
        os.fsync(handle.fileno())


def _replace(temporary: Path, path: Path, before_try: Callable[[], None] | None = None) -> None:
    """`os.replace`, retried while another program holds the target. `before_try` runs right before each
    attempt, and what it raises ends the save (T-342).
    The error names the target only, never the temporary file."""
    delays = list(_REPLACE_RETRY_DELAYS_S)
    while True:
        try:
            if before_try is not None:
                before_try()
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
    except UnicodeEncodeError as exc:  # a lone surrogate the file cannot store: the backstop of the intake
        _remove_leftovers(temporary)
        raise ProjectFileError(
            f"could not save: {unstorable_field(document)} holds a character the file cannot store"
        ) from exc
    except BaseException:
        _remove_leftovers(temporary)
        raise
    return saved_at


def _lone_surrogate(text: object) -> bool:
    return isinstance(text, str) and any(0xD800 <= ord(ch) <= 0xDFFF for ch in text)


def unstorable_field(document: ProjectDocument) -> str:
    """Names the first field of the document that holds a lone surrogate. The text itself is never shown."""
    if _lone_surrogate(document.name):
        return "the project name"
    for stored in document.sources.values():
        dataset = stored.dataset
        if _lone_surrogate(dataset.name):
            return "a source's name"
        if _lone_surrogate(dataset.attribution) or _lone_surrogate(dataset.licence):
            return "a source's attribution or licence"
        if any(_lone_surrogate(record.key) for record in dataset.objects):
            return "an object's key"
        if any(_lone_surrogate(path) for path in getattr(dataset.origin, "paths", ())):
            return "a file name"
        if any(_lone_surrogate(warning) for warning in stored.warnings):
            return "a source's warning"
        if any(_lone_surrogate(file.name) for file in stored.files):
            return "a file name"
    for override in document.overrides.values():
        if _lone_surrogate(override.note):
            return "an override's note"
    return "a text field"


def _check_storable_source(source_id: str, dataset: SourceDataset, stored: StoredSource) -> None:
    """Refuses, before any row of the source is written, what the reader would refuse on open: a record held
    under another id, or more digests than a source may list (round 5 audit). A non-finite optional number is
    not refused: it is written as null (round 5b), see `_storable_numbers`."""
    name = quoted(dataset.name)
    if dataset.id != source_id:
        raise ProjectFileError(f"could not save: '{name}' is not stored under its own id")
    # a file source's digests are its files, counted by the save's own refusal and the reader's row count; a
    # provider source with no rows is the case the writer alone can see (round 5 audit)
    if (
        isinstance(dataset.origin, ProviderOrigin)
        and len(dataset.origin.sha256) > project_store.MAX_FILES_PER_SOURCE
    ):
        raise ProjectFileError(
            f"could not save: '{name}' lists more than {project_store.MAX_FILES_PER_SOURCE} digests"
        )


def _storable_object(item: ChangedObject) -> ChangedObject:
    """An object of a change report as the file holds it: an anchor the reader would refuse is written as
    none, by the rule the import applies (`anchor_or_none`, round 6)."""
    if item.anchor is None:
        return item
    anchor = anchor_or_none(*item.anchor)
    return item if anchor == item.anchor else replace(item, anchor=anchor)


def _storable_report(report: ChangeReport | None) -> ChangeReport | None:
    """The change report as the file holds it: each anchor the reader would refuse is written as none, so the
    report is kept and the file still opens (round 6)."""
    if report is None:
        return None
    return replace(
        report,
        added=tuple(_storable_object(item) for item in report.added),
        changed=tuple(_storable_object(item) for item in report.changed),
        removed=tuple(_storable_object(item) for item in report.removed),
    )


def _finite_or_none(number: float | None) -> float | None:
    return number if number is None or math.isfinite(number) else None


def _storable_numbers(dataset: SourceDataset, resolution: float | None) -> tuple[SourceDataset, float | None]:
    """The dataset and resolution as the file holds them. A non-finite optional number is written as null,
    because the reader reads it as none and warns, and a save must never fail for it (T-156 A2, round 5b)."""
    accuracy = dataset.transformation_accuracy_m
    if accuracy is not None and not math.isfinite(accuracy):
        dataset = replace(dataset, transformation_accuracy_m=None)
    return dataset, _finite_or_none(resolution)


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


_OPTIONAL_NUMBERS = ("resolution_m", "transformation_accuracy_m")


def _overflows(value: Any) -> bool:
    """Whether `value` is an integer too large for a float, such as a 400-digit number: json reads it, and
    float() refuses it (round 6)."""
    if type(value) is not int:
        return False
    try:
        float(value)
    except OverflowError:
        return True
    return False


class _NanToken:
    """A NaN token in a source row, held until the row's optional numbers are known."""

    __slots__ = ()


_NAN_TOKEN = _NanToken()


def _source_constant(token: str) -> object:
    return _NAN_TOKEN if token == "NaN" else float(token)


def _refuse_nan_tokens(value: object) -> None:
    """Refuses a NaN token that is still in the row: one that is not the value of an optional number."""
    stack = [value]
    while stack:
        item = stack.pop()
        if item is _NAN_TOKEN:
            raise _NonFinite("NaN")
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def _parse_source_row(name: str, text: Any) -> tuple[Any, tuple[str, ...]]:
    """A source row's JSON, and the names of its optional numbers that are not finite (T-156 A2, round 5b).

    A NaN or ±Infinity value of `resolution_m` or `transformation_accuracy_m` reads as None, and its name is
    returned so the open can warn. A NaN anywhere else refuses the row, as every other row does."""
    if _json_too_deep(text):
        raise _damaged(name, "source_dataset", "the data nests too deeply")
    cleared: list[str] = []

    def keep_finite(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        row: dict[str, Any] = {}
        for key, value in pairs:
            if key in _OPTIONAL_NUMBERS and (
                value is _NAN_TOKEN
                or (type(value) is float and not math.isfinite(value))
                or _overflows(value)
            ):
                cleared.append(key)
                value = None
            elif key == "fetched_at" and value is not None and not isinstance(value, str):
                value = (
                    math.nan
                )  # any value that is not a time: read as none with the fetch-time warning (round 6)
            row[key] = value
        return row

    try:
        data = json.loads(text, parse_constant=_source_constant, object_pairs_hook=keep_finite)
        _refuse_nan_tokens(data)
    except _NonFinite:
        raise _damaged(name, "source_dataset", "a number is not finite") from None
    except RecursionError:
        raise _damaged(name, "source_dataset", "the data nests too deeply") from None
    except (TypeError, ValueError):
        raise _damaged(name, "source_dataset", "a row is not valid JSON") from None
    return data, tuple(cleared)


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("text is needed")
    return value


def _optional_text(value: Any) -> str | None:
    return None if value is None else _text(value)


def _flag(value: Any) -> bool:
    if type(value) is not bool:
        raise TypeError("a flag is needed")
    return value


def _strings(values: Any) -> tuple[str, ...]:
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise TypeError("a list of text is needed")
    return tuple(values)


def _blob_array(name: str, dtype: Any, shape_text: Any, data: Any) -> np.ndarray:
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
    return arr


def _read_blobs(conn: sqlite3.Connection, name: str) -> dict[str, np.ndarray]:
    """The arrays the entity rows name, checked; a source row holds none (`source_images`). A source's stored
    products (T-181) are blobs too, but no entity names them: they are read, and checked, only with their
    source."""
    texts = [
        text
        for (text,) in conn.execute("SELECT data FROM entity WHERE kind <> ?", (OVERRIDE_KIND,)).fetchall()
    ]
    return read_referenced_blobs(conn, name, texts)


def _decode_entities(
    conn: sqlite3.Connection, name: str, blobs: dict[str, np.ndarray], design_ids: Collection[str]
):
    """The context entities. A run's parent is an imported alignment or an alignment design, one of
    `design_ids` (T-173)."""
    alignments: dict[str, StoredAlignment] = {}
    runs_raw: list[tuple[str, str | None, Any]] = []
    trainsets: dict[str, Trainset] = {}
    stops: tuple[Stop, ...] = ()
    rules = RulesSetting()
    notes: dict[str, IssueNote] = {}
    kept: kept_sources.StoredEngineSources | None = None
    reviews: dict[str, ReviewTopic] = {}
    # The override rows are not read here: `_decode_overrides` reads them, and drops a damaged row (F2).
    rows = conn.execute(
        "SELECT id, kind, parent, data FROM entity WHERE kind <> ? AND variant_id IS NULL", (OVERRIDE_KIND,)
    )
    for row_id, kind, parent, text in rows.fetchall():
        data = _parse_json(name, "entity", text)
        with _refusing(name, "entity"):
            if kind == "alignment":
                alignments[row_id] = StoredAlignment(
                    codec.decode(Alignment, data["alignment"], blobs),
                    _strings(data["warnings"]),
                    _flag(data["profile_idealised"]),
                    _optional_text(data.get("ifc_global_id")),
                    design_codec.breaks_from_builtin(data.get("chainage_breaks", [])),
                )
            elif kind == "run":
                runs_raw.append((row_id, parent, data))
            elif kind == "trainset":
                trainsets[row_id] = codec.decode(Trainset, data, blobs)
            elif kind == "stops":
                stops = codec.decode(tuple[Stop, ...], data, blobs)
            elif kind == RULES_KIND and row_id == RULES_ROW_ID:
                rules = _rules_setting(data)
            elif kind == ISSUE_NOTE_KIND:
                notes[row_id] = _issue_note(row_id, data)
            elif kind == kept_sources.KIND and row_id == kept_sources.ROW_ID:
                kept = kept_sources.decode(data, blobs)
            elif kind == review_rows.KIND:
                reviews[row_id] = review_rows.topic_of(row_id, data)
    runs: dict[str, StoredRun] = {}
    for run_id, parent, data in runs_raw:
        with _refusing(name, "entity"):
            run = codec.decode(KinematicsRun, data["run"], blobs)
            source = _text(data["source"])
            trainset_id = data["trainset_id"]
            if trainset_id is not None:
                trainset_id = _text(trainset_id)
            attached_key = data.get("attached_key")
            if attached_key is not None:
                attached_key = _text(attached_key)
        if parent is not None and parent not in alignments and parent not in design_ids:
            raise _damaged(name, "entity", "a run refers to an alignment or design the file does not hold")
        if trainset_id is not None and trainset_id not in trainsets:
            raise _damaged(name, "entity", "a run refers to a trainset the file does not hold")
        runs[run_id] = StoredRun(run, source, parent, trainset_id, attached_key)
    return alignments, runs, trainsets, stops, rules, notes, kept, reviews


def _review_bodies(
    conn: sqlite3.Connection, name: str, topics: Mapping[str, ReviewTopic]
) -> dict[str, bytes]:
    """The snapshot bodies a file's review topics name, and those its history names (T-229 A): a redo of a
    command that added a topic the file no longer holds needs its bytes too. A history entry names a snapshot
    only when its change set mentions a review topic, so only those entries are scanned for digests."""
    wanted: set[str] = set()
    for topic in topics.values():
        wanted.update(review_rows.snapshot_hashes(topic))
    for (text,) in conn.execute(
        "SELECT change_set FROM history WHERE instr(change_set, ?) > 0", (review_rows.KIND,)
    ).fetchall():
        wanted.update(_SHA256_TOKEN.findall(text))
    bodies: dict[str, bytes] = {}
    for sha256 in sorted(wanted):
        row = conn.execute(f"SELECT data FROM {FILE_BODY_TABLE} WHERE sha256 = ?", (sha256,)).fetchone()
        if row is not None:
            bodies[sha256] = bytes(row[0])
    for topic in topics.values():
        if any(sha256 not in bodies for sha256 in review_rows.snapshot_hashes(topic)):
            raise _damaged(name, FILE_BODY_TABLE, "a snapshot of a review topic has no body in the file")
    return bodies


_FILE_COLUMNS = "source_id, ordinal, name, sha256, size, companion_of, body, storage, root, path"


def _file_row(
    name: str,
    source_id: Any,
    ordinal: Any,
    file_name: Any,
    sha: Any,
    size: Any,
    companion: Any,
    body: Any,
    storage: Any,
    root: Any,
    link: Any,
):
    """One `source_file` row's metadata, checked before anything is extracted. The bytes are not read here.
    A link's text is checked here too (T-312): one that no user's file could have is damage, as an unusable
    file name is. Whether it may be followed is decided where it becomes a path (`links.py`)."""
    linked = storage == "linked"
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
        or storage not in ("embedded", "linked")
        or (body is not None if linked else not isinstance(body, str) or not _SHA256.fullmatch(body))
        or (not linked and (root is not None or link is not None))
    ):
        raise _damaged(name, "source_file", "a file row is not valid")
    if not linked:
        kept = None if body == sha else body
        return source_id, ordinal, StoredFile(file_name, sha, size, companion, body=kept)
    if not links.link_ok(root, link):
        raise _damaged(name, "source_file", "a link is not usable")
    return source_id, ordinal, StoredFile(file_name, sha, size, companion, linked=True, root=root, link=link)


def read_file_rows(conn: sqlite3.Connection, name: str, source_id: str) -> tuple[StoredFile, ...]:
    """The metadata of one source's embedded files, in their order (T-166 B2: a step reads one source's
    rows)."""
    rows = conn.execute(
        f"SELECT {_FILE_COLUMNS} FROM source_file WHERE source_id = ? ORDER BY ordinal",
        (source_id,),
    ).fetchall()
    files: list[StoredFile] = []
    for row in rows:
        _source, ordinal, stored = _file_row(name, *row)
        if ordinal != len(files):
            raise _damaged(name, "source_file", "the file rows are out of order")
        files.append(stored)
    return tuple(files)


def _decode_file_rows(conn: sqlite3.Connection, name: str) -> dict[str, tuple[StoredFile, ...]]:
    """The metadata of every embedded file, by source. A file made before `companion_of` existed was given the
    column, empty, by the migration (T-166 B2), since the A1 writer embedded no companions."""
    rows = conn.execute(f"SELECT {_FILE_COLUMNS} FROM source_file ORDER BY source_id, ordinal").fetchall()
    grouped: dict[str, list[StoredFile]] = {}
    for row in rows:
        source_id, ordinal, stored = _file_row(name, *row)
        files = grouped.setdefault(source_id, [])
        if ordinal != len(files):
            raise _damaged(name, "source_file", "the file rows are out of order")
        files.append(stored)
    return {source_id: tuple(files) for source_id, files in grouped.items()}


def _check_caps(conn: sqlite3.Connection, name: str) -> None:
    """The caps of a crafted file, checked before any row's metadata is read (review decision 12).

    A file holds at most 256 sources.
    Each source holds at most the file and byte caps of a saved file (ADR 0010).
    COUNT and SUM give the totals, so no metadata is read first."""
    sources = conn.execute("SELECT COUNT(*) FROM source_dataset").fetchone()[0]
    if sources > MAX_SOURCES:
        raise _damaged(name, "source_dataset", f"a project file holds at most {MAX_SOURCES} sources")
    for count, total in conn.execute(
        "SELECT COUNT(*), SUM(CASE WHEN body IS NULL THEN 0 ELSE size END) FROM source_file"
        " GROUP BY source_id"
    ).fetchall():
        if count > project_store.MAX_FILES_PER_SOURCE:
            raise _damaged(
                name,
                "source_file",
                f"a source holds more than {project_store.MAX_FILES_PER_SOURCE} files; refused",
            )
        if total is not None and total > project_store.MAX_SOURCE_BYTES:
            raise _damaged(name, "source_file", "a source holds more than 4 GiB of embedded bytes; refused")


def _check_body_files(
    name: str,
    dataset: SourceDataset,
    origin: ProviderOrigin,
    files: tuple[StoredFile, ...],
    readers: ReaderCatalogue,
) -> None:
    """The rows of a snapshot source are its recorded bodies, one per digest, in the order they were read,
    with no companions (T-156 A2). Each row's SHA-256 is the digest it was read under; its bytes are checked
    when they are extracted."""
    if len(files) != len(origin.sha256):
        raise _damaged(name, "source_file", "the bodies do not match the source's origin")
    declared = declared_suffixes(origin.provider_id, readers)  # the provider's reader, not the file's
    for index, file in enumerate(files):
        if not project_store.safe_name(file.name) or file.companion_of is not None:
            raise _damaged(name, "source_file", "a body is not usable")
        if file.sha256 != origin.sha256[index]:
            raise _damaged(name, "source_file", "the bodies do not match the source's origin")
        match = _BODY_NAME.fullmatch(file.name)
        if match is None or int(match.group(1)) != index + 1:
            raise _damaged(name, "source_file", "a body is not named for its place in the read order")
        if project_store.member_suffix(file.name, file.name, is_input=True, reader_suffixes=declared) is None:
            raise _damaged(name, "source_file", "a body has a type the project does not read")


def _check_source_files(
    name: str, dataset: SourceDataset, files: tuple[StoredFile, ...], readers: ReaderCatalogue
) -> None:
    """The file rows of one source must be its origin's files, in its order.

    Each companion lies beside its input.

    An input's type must be on the allow-list or declared by its reader.
    A companion's type must come from the table for its input (review decisions 4 and 6).
    Checked before any byte is extracted (A2 decisions 1 and 3, and ADR 0010)."""
    if not files:
        return  # a source without rows opens unavailable, with a warning (A2 decision 6), not a refusal
    origin = dataset.origin
    if any(file.linked for file in files) and not all(file.linked for file in files):
        raise _damaged(name, "source_file", "a source holds some of its files and links the others")
    if isinstance(origin, ProviderOrigin):
        if files[0].linked:
            raise _damaged(name, "source_file", "the bodies of an online source cannot be links")
        _check_body_files(name, dataset, origin, files, readers)
        return
    if not isinstance(origin, FileOrigin):
        raise _damaged(name, "source_file", "a source holds files its origin does not name")
    inputs = len(origin.paths)
    if len(files) < inputs or len(origin.sha256) != inputs:
        raise _damaged(name, "source_file", "the files do not match the source's origin")
    installed = readers.declared(dataset.format_id)
    declared = () if installed is None else installed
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
                if installed is None:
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
    if kind not in CONTEXT_OBJECT_KINDS:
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


def _decode_source_row(
    name: str,
    source_id: str,
    text: Any,
    blobs: dict[str, np.ndarray],
    files: tuple[StoredFile, ...],
    objects: tuple[ObjectRecord, ...],
    readers: ReaderCatalogue,
    advisory: BoundedWarnings,
    report_warnings: list[str],
) -> StoredSource:
    """One `source_dataset` row with its object rows and files, checked and decoded (T-166 B1: also used to
    decode a single row on undo). Its advisory notes go to `advisory`, and a dropped change report to
    `report_warnings`."""
    data, cleared = _parse_source_row(name, text)
    with _refusing(name, "source_dataset"):
        dataset = codec.decode(SourceDataset, data["dataset"], blobs)
    if dataset.objects:
        raise _damaged(name, "source_dataset", "a source header holds object records")
    dataset = replace(dataset, objects=objects)
    with _refusing(name, "source_dataset"):
        clip = None if data["clip"] is None else codec.decode(ClipRegion, data["clip"], blobs)
        resolution = data["resolution_m"]
        resolution = None if resolution is None else float(resolution)
        warnings = _strings(data["warnings"])
        shown = data.get("shown", True)  # a file from before T-157 has no key: every source is shown
    for field_name in cleared:  # advisory (round 5b): a non-finite optional number is read as none
        advisory.add(
            "a number is not finite",
            f"the {field_name} of '{quoted(dataset.name)}' is not kept: it is not a finite number",
        )
    raw_report = data.get("changes")  # a file from before T-156 has no key: no report
    changes: ChangeReport | None = None
    if raw_report is not None:
        try:
            changes = _checked_report(raw_report)
        except _ReportRefused as exc:
            report_warnings.append(f"the change report of '{quoted(dataset.name)}' is dropped: {exc}")
    if not isinstance(shown, bool):
        raise _damaged(name, "source_dataset", "a source's shown flag is not true or false")
    if len(dataset.origin.sha256) > project_store.MAX_FILES_PER_SOURCE:
        # the digest list is bounded after the decode, before any digest is used (fix round 5)
        raise _damaged(
            name,
            "source_dataset",
            f"a source lists more than {project_store.MAX_FILES_PER_SOURCE} digests",
        )
    fetched_at = data.get("fetched_at")
    if fetched_at is not None and not _fetched_at_ok(fetched_at):
        # advisory: a time this build does not accept (naive, malformed, not text, or ahead of the clock)
        advisory.add(
            "a fetch time is not kept",
            f"the fetch time of '{quoted(dataset.name)}' is not kept: it is not a time this build accepts",
        )
        fetched_at = None
    if dataset.id != source_id or dataset.settings.clip != clip:
        raise _damaged(name, "source_dataset", "a source record does not match its own settings")
    if not readers.usable(dataset.format_id):
        raise _damaged(name, "source_dataset", "a reader name is not usable")
    if isinstance(dataset.origin, ProviderOrigin):
        try:
            provider_cache.provider_cache_dir(dataset.origin.provider_id)
        except ValueError:
            raise _damaged(name, "source_dataset", "a provider id is not usable") from None
    _check_source_files(name, dataset, files, readers)
    # a reading the reader cannot use is never damage: the source is read again (T-181)
    raw_reading = data.get("reading")
    reading = None
    if isinstance(raw_reading, dict):
        reading = StoredReading(json.dumps(raw_reading, ensure_ascii=False))
    info = _source_info(data.get("info"))
    if info is None:
        advisory.add(
            "container fields are not kept",
            f"the container fields of '{quoted(dataset.name)}' are not kept: they are not valid",
        )
        info = SourceInfo()
    return StoredSource(
        dataset, warnings, resolution, files, shown, changes, fetched_at, reading=reading, info=info
    )


def _source_info(raw: Any) -> SourceInfo | None:
    """The container fields of a source row (T-312), or None when they are not ones this build writes. A field
    this build does not know is left out."""
    if raw is None:
        return SourceInfo()
    if not isinstance(raw, dict):
        return None
    info = SourceInfo(**{item.name: raw.get(item.name, "") for item in fields(SourceInfo)})
    return info if info_field_error(info) is None else None


def with_products(conn: sqlite3.Connection, stored: StoredSource) -> StoredSource:
    """`stored` with the bytes of the products its reading names, as `conn` holds them (T-181). A product
    that is missing, or not a `|u1` blob of its stated length, is left out; the reader then reads the
    source again, so the open never fails on it."""
    if stored.reading is None:
        return stored
    reading = StoredReading(stored.reading.text, products_of(conn, stored.reading))
    return replace(stored, reading=reading)


def products_of(conn: sqlite3.Connection, reading: StoredReading) -> dict[str, bytes]:
    """The products of `reading` that `conn` holds, by blob id."""
    products: dict[str, bytes] = {}
    for blob_id in reading.product_ids():
        row = conn.execute("SELECT dtype, shape, data FROM blob WHERE id = ?", (blob_id,)).fetchone()
        if row is None:
            continue
        dtype, shape, data = row
        if dtype == "|u1" and isinstance(data, bytes) and shape == json.dumps([len(data)]):
            products[blob_id] = data
    return products


_PLAIN_TEXT = r'"([^"\\\x00-\x1f]*)"'  # a JSON string with no escape: its text is its value
_PLAIN_RECORD = re.compile(
    rf'\{{"\$type": "ObjectRecord", "key": {_PLAIN_TEXT}, "id": {_PLAIN_TEXT}, '
    rf'"content_hash": {_PLAIN_TEXT}\}}'
)


def _plain_object_record(text: Any) -> ObjectRecord | None:
    """The record of an object row written exactly as the writer writes it, with no escape in its strings
    (T-181: an open of a source of many objects reads them in a fraction of the general decode's time), or
    None for any other row, which the general decode then reads or refuses. Such a text is valid JSON of
    three strings, so the general decode would give the same record."""
    match = _PLAIN_RECORD.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        return None
    key, guid, digest = match.groups()
    return ObjectRecord(key=key, id=guid, content_hash=digest)


def read_objects(conn: sqlite3.Connection, name: str, source_id: str) -> tuple[ObjectRecord, ...]:
    """The object records of one source, in their stored order. A row whose key or id is not its record's is
    damaged."""
    records: list[ObjectRecord] = []
    rows = conn.execute(
        "SELECT key, guid, data FROM source_object WHERE source_id = ? ORDER BY rowid", (source_id,)
    ).fetchall()
    for key, guid, text in rows:
        record = _plain_object_record(text)
        if record is None:
            value = _parse_json(name, "source_object", text)
            with _refusing(name, "source_object"):
                record = codec.decode(ObjectRecord, value)
        if record.key != key or record.id != guid:
            raise _damaged(name, "source_object", "an object row does not match its record")
        records.append(record)
    return tuple(records)


def _decode_sources(
    conn: sqlite3.Connection,
    name: str,
    blobs: dict[str, np.ndarray],
    file_rows: dict[str, tuple[StoredFile, ...]],
    readers: ReaderCatalogue,
) -> tuple[dict[str, StoredSource], tuple[str, ...]]:
    """The sources of the file, and the warnings for each stored change report that is dropped (F8). A dropped
    report leaves its source with no last report, and the open goes on."""
    sources: dict[str, StoredSource] = {}
    report_warnings: list[str] = []
    advisory = BoundedWarnings("source warnings")  # the advisory numbers and times, bounded (round 6)
    for source_id, text in conn.execute("SELECT id, data FROM source_dataset").fetchall():
        files = file_rows.get(source_id, ())
        objects = read_objects(conn, name, source_id)
        stored = _decode_source_row(
            name, source_id, text, blobs, files, objects, readers, advisory, report_warnings
        )
        sources[source_id] = with_products(conn, stored)
    if set(file_rows) - set(sources):
        raise _damaged(name, "source_file", "a file belongs to a source the file does not hold")
    if conn.execute(
        "SELECT COUNT(*) FROM source_object WHERE source_id NOT IN (SELECT id FROM source_dataset)"
    ).fetchone()[0]:
        raise _damaged(name, "source_object", "an object belongs to a source the file does not hold")
    report_warnings.extend(advisory.lines())
    return sources, tuple(report_warnings)


def _project_row(conn: sqlite3.Connection, name: str) -> tuple:
    rows = conn.execute(
        "SELECT id, name, crs, base_point, created_at, saved_at, revision, history_cursor FROM project"
    ).fetchall()
    if len(rows) != 1:
        raise _damaged(name, "project", "the table must hold exactly one row")
    return rows[0]


def _decode_count(name: str, table: str, value: Any, what: str) -> int:
    if type(value) is not int or value < 0:
        raise _damaged(name, table, f"the {what} is not a whole number of at least 0")
    return value


def _decode_design(conn: sqlite3.Connection, name: str) -> dict[str, DesignRow]:
    """The design rows: the entity rows that name a variant (T-167). A row keeps its JSON text, which the
    design registry reads. Its lineage, status and props are checked here, so a damaged row refuses the
    file."""
    rows = conn.execute(
        "SELECT id, kind, parent, data, variant_id, lineage, status, stage_id,"
        " layer, wbs_id, provenance, props FROM entity WHERE variant_id IS NOT NULL"
    ).fetchall()
    design: dict[str, DesignRow] = {}
    for row in rows:
        row_id, kind, parent, text, variant_id, lineage, status = row[:7]
        stage_id, layer, wbs_id, provenance, props = row[7:]
        with _refusing(name, "entity"):
            _text(row_id)
            _text(kind)
            _text(variant_id)
            _text(lineage)
            if parent is not None:
                _text(parent)
        _parse_json(name, "entity", text)
        if status is not None and status not in migrations.STATUSES:
            raise _damaged(name, "entity", "a design row holds an unknown status")
        if props is not None:
            _parse_json(name, "entity", props)
        design[row_id] = DesignRow(
            id=row_id,
            kind=kind,
            parent=parent,
            data=text,
            variant_id=variant_id,
            lineage=lineage,
            status=status,
            stage_id=stage_id,
            layer=layer,
            wbs_id=wbs_id,
            provenance=provenance,
            props=props,
        )
    return design


def _decode_stages(conn: sqlite3.Connection, name: str) -> tuple[StageRecord, ...]:
    rows = conn.execute('SELECT id, name, "order", planned_start, planned_end, note FROM stage').fetchall()
    stages: list[StageRecord] = []
    for row_id, row_name, order, start, end, note in rows:
        if type(order) is not int:
            raise _damaged(name, "stage", "an order is not a whole number")
        with _refusing(name, "stage"):
            _text(row_id)
            _text(row_name)
            _text(note)
            if start is not None:
                _text(start)
            if end is not None:
                _text(end)
        stages.append(StageRecord(row_id, row_name, order, start, end, note))
    return tuple(sorted(stages, key=lambda stage: (stage.order, stage.id)))


def _decode_ifc_map(conn: sqlite3.Connection, name: str) -> dict[str, IfcMapRecord]:
    rows = conn.execute("SELECT entity_id, ifc_class, predefined_type, global_id FROM ifc_map").fetchall()
    records: dict[str, IfcMapRecord] = {}
    for entity_id, ifc_class, predefined_type, global_id in rows:
        with _refusing(name, "ifc_map"):
            _text(entity_id)
            _text(ifc_class)
            _text(global_id)
            if predefined_type is not None:
                _text(predefined_type)
        records[entity_id] = IfcMapRecord(entity_id, ifc_class, predefined_type, global_id)
    return records


def read_ifc_map(conn: sqlite3.Connection, entity_id: str) -> IfcMapRecord | None:
    """One `ifc_map` row, or None when it is absent (the undo of an override's creation)."""
    row = conn.execute(
        "SELECT entity_id, ifc_class, predefined_type, global_id FROM ifc_map WHERE entity_id = ?",
        (entity_id,),
    ).fetchone()
    return None if row is None else IfcMapRecord(*row)


def read_variant(conn: sqlite3.Connection, variant_id: str) -> VariantRecord | None:
    """One `variant` row, or None when it is absent (the undo of a variant's creation)."""
    row = conn.execute(
        "SELECT id, name, preferred, parent_id, created, note FROM variant WHERE id = ?", (variant_id,)
    ).fetchone()
    return None if row is None else VariantRecord(row[0], row[1], row[2] == 1, row[3], row[4], row[5])


def read_stage(conn: sqlite3.Connection, stage_id: str) -> StageRecord | None:
    """One `stage` row, or None when it is absent (the undo of a stage's creation)."""
    row = conn.execute(
        'SELECT id, name, "order", planned_start, planned_end, note FROM stage WHERE id = ?', (stage_id,)
    ).fetchone()
    return None if row is None else StageRecord(*row)


def _decode_wbs(conn: sqlite3.Connection, name: str) -> tuple[WbsRecord, ...]:
    """The `wbs` rows in their stored order. A file from before T-210 holds none."""
    if not has_table(conn, "wbs"):
        return ()
    rows = conn.execute("SELECT id, parent_id, code, name FROM wbs ORDER BY rowid").fetchall()
    nodes: list[WbsRecord] = []
    for row_id, parent_id, code, row_name in rows:
        with _refusing(name, "wbs"):
            _text(row_id)
            _text(code)
            _text(row_name)
            if parent_id is not None:
                _text(parent_id)
        nodes.append(WbsRecord(row_id, parent_id, code, row_name))
    return tuple(nodes)


def read_wbs(conn: sqlite3.Connection, node_id: str) -> WbsRecord | None:
    """One `wbs` row, or None when it is absent (the undo of a node's creation)."""
    row = conn.execute("SELECT id, parent_id, code, name FROM wbs WHERE id = ?", (node_id,)).fetchone()
    return None if row is None else WbsRecord(*row)


def read_setting(conn: sqlite3.Connection, key: str) -> str | None:
    """The stored text of one setting, or None when it is not set (or the project holds no settings table)."""
    if not has_table(conn, migrations.PROJECT_SETTING_TABLE):
        return None
    row = conn.execute(
        f"SELECT value FROM {migrations.PROJECT_SETTING_TABLE} WHERE key = ?", (key,)
    ).fetchone()
    return None if row is None else row[0]


def _decode_settings(conn: sqlite3.Connection, name: str) -> dict[str, str]:
    """The project settings, by key. A file without the settings table has none."""
    if not has_table(conn, migrations.PROJECT_SETTING_TABLE):
        return {}
    values: dict[str, str] = {}
    for key, text in conn.execute(
        f"SELECT key, value FROM {migrations.PROJECT_SETTING_TABLE} ORDER BY key"
    ).fetchall():
        with _refusing(name, migrations.PROJECT_SETTING_TABLE):
            _text(key)
            _text(text)
        values[key] = text
    return values


def _decode_variants(conn: sqlite3.Connection, name: str) -> tuple[VariantRecord, ...]:
    rows = conn.execute("SELECT id, name, preferred, parent_id, created, note FROM variant").fetchall()
    variants: list[VariantRecord] = []
    for row_id, row_name, preferred, parent_id, created, note in rows:
        if type(preferred) is not int or preferred not in (0, 1):
            raise _damaged(name, "variant", "a preferred flag is not 0 or 1")
        with _refusing(name, "variant"):
            _text(row_id)
            _text(row_name)
            _text(created)
            _text(note)
            if parent_id is not None:
                _text(parent_id)
        variants.append(VariantRecord(row_id, row_name, preferred == 1, parent_id, created, note))
    if sum(1 for variant in variants if variant.preferred) != 1:
        raise _damaged(name, "variant", "exactly one variant must be preferred")
    return tuple(variants)


def decode_place(name: str, crs_text: Any, base_text: Any) -> tuple[ProjectCRS | None, BasePoint | None]:
    """The project's coordinate system and base point, as the project row holds them (T-166 B2)."""
    return _decode_crs(name, crs_text), _decode_base_point(name, base_text)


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


def _decode_document(conn: sqlite3.Connection, name: str, readers: ReaderCatalogue) -> ProjectDocument:
    project_id, row_name, crs_text, base_text, created_at, saved_at, revision, cursor = _project_row(
        conn, name
    )
    _check_caps(conn, name)
    revision = _decode_count(name, "project", revision, "revision")
    cursor = _decode_count(name, "project", cursor, "history cursor")
    variants = _decode_variants(conn, name)
    stages = _decode_stages(conn, name)
    ifc_map = _decode_ifc_map(conn, name)
    wbs = _decode_wbs(conn, name)
    project_settings = _decode_settings(conn, name)
    with _refusing(name, "project"):
        _text(project_id)
        _text(row_name)
        _text(created_at)
        if saved_at is not None:
            _text(saved_at)
    crs = _decode_crs(name, crs_text)
    base = _decode_base_point(name, base_text)
    blobs = _read_blobs(conn, name)
    design = _decode_design(conn, name)
    alignment_design_ids = {
        row_id for row_id, row in design.items() if row.kind == migrations.ALIGNMENT_DESIGN_KIND
    }
    alignments, runs, trainsets, stops, rules, notes, kept, reviews = _decode_entities(
        conn, name, blobs, alignment_design_ids
    )
    snapshots = _review_bodies(conn, name, reviews)
    _check_alignment_designs(name, design, alignments)
    file_rows = _decode_file_rows(conn, name)
    sources, report_warnings = _decode_sources(conn, name, blobs, file_rows, readers)
    overrides, override_warnings = _decode_overrides(conn, sources)
    definitions = _decode_definitions(conn, name)
    _check_placement_rows(name, design, definitions)
    _check_junction_rows(name, design, definitions)
    _check_sheet_rows(name, design, definitions)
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
        variants=variants,
        revision=revision,
        history_cursor=cursor,
        design=design,
        stages=stages,
        wbs=wbs,
        settings=project_settings,
        definitions=definitions,
        rules=rules,
        issue_notes=notes,
        engine_sources=kept,
        ifc_map=ifc_map,
        review_topics=reviews,
        review_snapshots=snapshots,
    )


def read_definition(conn: sqlite3.Connection, sha256: str) -> DefinitionRecord | None:
    """One `definition` row of a kind the document holds (`DOCUMENT_DEFINITION_KINDS`), or None when the table
    holds none with this digest: the undo of the command that added it."""
    row = conn.execute(
        "SELECT sha256, kind, name, version, media_type, text FROM definition WHERE sha256 = ?", (sha256,)
    ).fetchone()
    if row is None or row[1] not in DOCUMENT_DEFINITION_KINDS:
        return None
    return DefinitionRecord(*row)


def _check_placement_rows(
    name: str, design: Mapping[str, DesignRow], definitions: Mapping[str, DefinitionRecord]
) -> None:
    """Every object, generator and structure row decodes, and every definition it names is in the file (T-191,
    T-195)."""
    for row_id, row in design.items():
        if row.kind in structure_rows.STRUCTURE_KINDS:
            try:
                structure = structure_rows.structure_of(row.data)
            except structure_rows.StructureRowError as exc:
                raise _damaged(name, "entity", f"{row.kind} '{row_id}': {exc}") from None
            if any(sha not in definitions for sha in structure_rows.named_hashes(structure)):
                raise _damaged(
                    name, "entity", f"{row.kind} '{row_id}' names a definition the file does not hold"
                )
            continue
        if row.kind in cable_rows.CABLE_KINDS or row.kind in drainage_rows.DRAINAGE_KINDS:
            rows = cable_rows if row.kind in cable_rows.CABLE_KINDS else drainage_rows
            try:
                hashes = rows.named_hashes(row)
            except ValueError as exc:
                raise _damaged(name, "entity", f"{row.kind} '{row_id}': {exc}") from None
            if any(sha not in definitions for sha in hashes):
                raise _damaged(
                    name, "entity", f"{row.kind} '{row_id}' names a definition the file does not hold"
                )
            continue
        if row.kind not in placement_rows.PLACEMENT_KINDS:
            continue
        try:
            record = placement_rows.record_of(row)
        except placement_rows.PlacementRowError as exc:
            raise _damaged(name, "entity", f"{row.kind} '{row_id}': {exc}") from None
        missing = sorted(sha for sha in placement_rows.named_hashes(record) if sha not in definitions)
        if missing:
            raise _damaged(name, "entity", f"{row.kind} '{row_id}' names a definition the file does not hold")


def _check_junction_rows(
    name: str, design: Mapping[str, DesignRow], definitions: Mapping[str, DefinitionRecord]
) -> None:
    """Every junction row decodes, and the families it names are in the file (T-187), so a reopen solves it
    with no catalogue installed."""
    for row_id, row in design.items():
        if row.kind != junction_rows.JUNCTION_KIND:
            continue
        try:
            record = junction_rows.junction_of(row.data)
        except junction_rows.JunctionRowError as exc:
            raise _damaged(name, "entity", f"junction '{row_id}': {exc}") from None
        if any(sha not in definitions for sha in junction_rows.named_hashes(record)):
            raise _damaged(name, "entity", f"junction '{row_id}' names a family the file does not hold")


def _check_sheet_rows(
    name: str, design: Mapping[str, DesignRow], definitions: Mapping[str, DefinitionRecord]
) -> None:
    """Every sheet row decodes, and the template and style it names are in the file (T-215 B)."""
    for row_id, row in design.items():
        if row.kind != sheet_rows.SHEET_KIND:
            continue
        try:
            record = sheet_rows.sheet_of(row.data)
        except sheet_rows.SheetRowError as exc:
            raise _damaged(name, "entity", f"sheet '{row_id}': {exc}") from None
        if any(sha not in definitions for sha in sheet_rows.named_hashes(record)):
            raise _damaged(name, "entity", f"sheet '{row_id}' names a definition the file does not hold")


def _decode_definitions(conn: sqlite3.Connection, name: str) -> dict[str, DefinitionRecord]:
    """The definitions of `DOCUMENT_DEFINITION_KINDS`: sections (T-179), junction families (T-187), items,
    assemblies (T-191), layout rules (T-197) and imported models (T-192). A file holds at most
    `MAX_DEFINITIONS` rows of any kind, each at most 1 MiB, and each row's digest must be the SHA-256 of its
    text, so a reopen sweeps and places exactly what was saved."""
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "definition" not in tables:
        return {}
    count = conn.execute("SELECT COUNT(*) FROM definition").fetchone()[0]
    if count > MAX_DEFINITIONS:
        raise _damaged(name, "definition", f"a project file holds at most {MAX_DEFINITIONS} definitions")
    kinds = tuple(sorted(DOCUMENT_DEFINITION_KINDS))
    rows = conn.execute(
        "SELECT sha256, kind, name, version, media_type, text FROM definition"
        f" WHERE kind IN ({', '.join('?' for _ in kinds)}) ORDER BY sha256",
        kinds,
    ).fetchall()
    found: dict[str, DefinitionRecord] = {}
    for row in rows:
        with _refusing(name, "definition"):
            for value in (row[0], row[1], row[2], row[4], row[5]):
                _text(value)
            if row[3] is not None:
                _text(row[3])
        record = DefinitionRecord(*row)
        if len(record.text.encode("utf-8")) > MAX_DEFINITION_BYTES:
            raise _damaged(name, "definition", f"definition '{record.name}' is larger than 1 MiB")
        if hashlib.sha256(record.text.encode("utf-8")).hexdigest() != record.sha256:
            raise _damaged(name, "definition", f"definition '{record.name}' does not match its SHA-256")
        found[record.sha256] = record
    return found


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
    if version >= 2:
        for table in REQUIRED_TABLES_V2:
            if table not in tables:
                raise ProjectFileError(f"'{name}' is damaged: table '{table}' is missing")
        for column in ("revision", "history_cursor"):
            if column not in columns:
                raise ProjectFileError(f"'{name}' is damaged: column 'project.{column}' is missing")
        held = {row[1] for row in conn.execute("PRAGMA table_info(source_file)")}
        for column in ("body", *(("storage", "root", "path") if version >= 3 else ())):  # T-312
            if column not in held:
                raise ProjectFileError(f"'{name}' is damaged: column 'source_file.{column}' is missing")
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
                    raise ProjectFileError(migrations.upgrade_refusal(name, exc)) from None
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
    snapshot: bool = False,
) -> tuple[str, int, bool]:
    """Stream one embedded file into `target`, hashing it. It must be the size its row records. Its hash must
    be the one its row records, or the file is refused. A snapshot body whose hash differs is kept as it was
    read instead: the caller reports its source as damaged (T-156 A2, fix round 2). Returns the digest, the
    size and whether the hash matched."""
    row = conn.execute("SELECT rowid FROM file_body WHERE sha256 = ?", (member.body_key,)).fetchone()
    if row is None:
        raise _damaged(name, "file_body", f"file {position + 1} has no body in the file")
    with conn.blobopen("file_body", "data", row[0], readonly=True) as blob:
        if len(blob) != member.size:
            raise _damaged(name, "source_file", f"file {position + 1} is not the size its row records")
        try:
            digest, size = project_store.write_hashed(_blob_chunks(blob), target)
        except OSError as exc:
            raise OSError(
                f"could not copy '{quoted(member.name)}' into the project's working store: "
                f"{exc.strerror or exc}"
            ) from exc
    matches = digest == member.sha256 and size == member.size
    if not matches and not snapshot:
        raise _damaged(
            name, "source_file", f"the stored bytes of file {position + 1} do not match its SHA-256"
        )
    return digest, size, matches


def body_to_file(conn: sqlite3.Connection, file: StoredFile, target: Path) -> bool:
    """Writes the bytes the project holds with the recorded content of `file` to the new file `target`. False
    when it holds none that fit (T-312)."""
    member = replace(file, linked=False, body=None)
    try:
        _extract_member(conn, file.name, "", 0, member, target)
    except ProjectFileError:
        target.unlink(missing_ok=True)
        return False
    return True


def _extract_group(
    conn: sqlite3.Connection,
    name: str,
    source_id: str,
    files: tuple[StoredFile, ...],
    index: int,
    members: list[int],
    store: ProjectStore,
    declared: tuple[str, ...],
    snapshot: bool = False,
) -> tuple[Path, list[tuple[int, str, str]], bool]:
    """Extract one input and its companions into one group. Returns the group's folder, each member's
    position, stored extension and the SHA-256 of its bytes, and whether every member's hash matched its
    row."""
    input_name = files[index].name
    staging = store.new_staging()
    pairs: list[tuple[int, str, str, int]] = []  # position, stored extension, SHA-256, size
    intact = True
    try:
        for position in members:
            member = files[position]
            is_input = position == index
            suffix = project_store.member_suffix(
                input_name, member.name, is_input=is_input, reader_suffixes=declared
            )
            if suffix is None:
                raise _damaged(name, "source_file", "a file has a type the project does not read")
            digest, size, matches = _extract_member(
                conn, name, source_id, position, member, staging / f"{DATA_STEM}{suffix}", snapshot
            )
            pairs.append((position, suffix, digest, size))
            intact = intact and matches
        folder, _made = store.commit(staging, [(digest, suffix, size) for _p, suffix, digest, size in pairs])
    finally:
        project_store.drop_folder(staging)
    return folder, [(position, suffix, digest) for position, suffix, digest, _size in pairs], intact


def _extract_source(
    conn: sqlite3.Connection,
    name: str,
    source_id: str,
    files: tuple[StoredFile, ...],
    store: ProjectStore,
    declared: tuple[str, ...],
    snapshot: bool = False,
) -> tuple[tuple[StoredFile, ...], str | None]:
    """Extract one source's files into the store, one group per input with its companions (A2 decision 2). For
    a snapshot, a body whose bytes are not its digest is kept in the store as it was read, so the source can
    be written back as it was read, and the reason of the first such body is returned, naming it by its place
    and type (T-156 A2, fix round 2). The reader is not run on it: the source opens unavailable."""
    placed: list[StoredFile | None] = [None] * len(files)
    damage: str | None = None
    for index, input_file in enumerate(files):
        if input_file.companion_of is not None:
            continue
        members = [index] + [p for p, f in enumerate(files) if f.companion_of == index]
        folder, stored_members, intact = _extract_group(
            conn, name, source_id, files, index, members, store, declared, snapshot
        )
        if not intact and damage is None:
            damage = f"embedded body {index + 1} ({_body_kind(input_file.name)}) does not match its SHA-256"
        for position, suffix, digest in stored_members:
            path = folder / f"{DATA_STEM}{suffix}"
            store.record(path, files[position].name)
            # a body kept as it was read names its own bytes, so it is written back under their digest
            # (T-166 B2)
            body = None if digest == files[position].sha256 else digest
            placed[position] = replace(files[position], path=path, body=body)
    if any(file is None for file in placed):
        raise _damaged(name, "source_file", "a file has no group")
    return tuple(file for file in placed if file is not None), damage


extract_stored_files = _extract_source  # a step extracts one source's files as a read does (T-166 B2)


def _extract_document(
    conn: sqlite3.Connection,
    name: str,
    document: ProjectDocument,
    store: ProjectStore,
    readers: ReaderCatalogue,
) -> ProjectDocument:
    sources: dict[str, StoredSource] = {}
    for source_id, stored in document.sources.items():
        if stored.files and not stored.linked:
            installed = readers.declared(stored.dataset.format_id)
            declared = () if installed is None else installed
            snapshot = isinstance(stored.dataset.origin, ProviderOrigin)
            files, damage = _extract_source(conn, name, source_id, stored.files, store, declared, snapshot)
            stored = replace(stored, files=files, damage=damage)
        sources[source_id] = stored
    return replace(document, sources=sources)


def _read_connection(
    conn: sqlite3.Connection, name: str, store: ProjectStore | None, readers: ReaderCatalogue
) -> ProjectDocument:
    document = _decode_document(conn, name, readers)
    if store is None or not any(stored.files for stored in document.sources.values()):
        return document
    return _extract_document(conn, name, document, store, readers)


def read_document(
    path: Path,
    store: ProjectStore | None = None,
    *,
    readers: ReaderCatalogue = NO_READERS,
    name: str | None = None,
) -> ProjectDocument:
    """Read and validate the project file at `path` (absolute, existing).

    Raises `ProjectFileError` with the reason when the file is not a readable COYPU Builder project. The file
    on disk is never modified. `name` is the file's name for the messages (default: `path`'s own name; a
    working copy passes the user's file name). With `store`, the files the project embeds are extracted into
    it. Each file's `path` is then its working copy. Without a store, the files keep only their metadata
    (`path` None)."""
    name = path.name if name is None else name
    try:
        source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise ProjectFileError(f"'{name}' cannot be opened: {exc}") from exc
    try:
        configure_reader(source)
        version = _check_file(source, name)
        if version < migrations.CURRENT_SCHEMA_VERSION:
            with _migrated_copy(source, version, name, store) as copy:
                return _read_connection(copy, name, store, readers)
        return _read_connection(source, name, store, readers)
    except sqlite3.DatabaseError:
        raise ProjectFileError(f"'{name}' is damaged: SQLite could not read it") from None
    finally:
        source.close()


def check_schema(conn: sqlite3.Connection, name: str) -> int:
    """The checks a file passes before it is read or migrated, and its schema version (T-166 B1)."""
    return _check_file(conn, name)


def read_entity(conn: sqlite3.Connection, row_id: str) -> tuple[str, str | None, str] | None:
    """The kind, parent and JSON text of one `entity` row, or None when the row is absent (T-166 B1)."""
    return conn.execute("SELECT kind, parent, data FROM entity WHERE id = ?", (row_id,)).fetchone()


def read_referenced_blobs(conn: sqlite3.Connection, name: str, texts: Iterable[str]) -> dict[str, np.ndarray]:
    """The arrays that the JSON `texts` refer to, checked as `read_document` checks them (T-166 B2: a row
    names its arrays by content, so the ids come from the row, not from a prefix). A nested object stored as a
    blob of its own names more blobs inside it, so those are read too."""
    wanted: set[str] = set()
    documents: set[str] = set()
    for text in texts:
        arrays_named, documents_named = codec.references(_parse_json(name, "entity", text))
        wanted |= arrays_named | documents_named
        documents |= documents_named
    arrays: dict[str, np.ndarray] = {}
    while wanted - arrays.keys():
        missing = tuple(wanted - arrays.keys())
        marks = ", ".join("?" for _ in missing)
        rows = conn.execute(
            f"SELECT id, dtype, shape, data FROM blob WHERE id IN ({marks})", missing
        ).fetchall()
        read = {blob_id: _blob_array(name, dtype, shape, data) for blob_id, dtype, shape, data in rows}
        if set(read) != set(missing):
            raise _damaged(name, "blob", "a row names an array the file does not hold")
        arrays.update(read)
        for blob_id in documents & set(missing):
            with _refusing(name, "blob"):
                arrays_named, documents_named = codec.references(codec.document_json(read[blob_id]))
            wanted |= arrays_named | documents_named
            documents |= documents_named
    return arrays


def decode_entity(
    name: str,
    row_id: str,
    kind: str,
    parent: str | None,
    text: str,
    blobs: dict[str, np.ndarray],
    sources: Mapping[str, Any],
) -> Any:
    """One entity row as the value the session holds: an alignment, a trainset, a run, the stops, an object
    override, the rule-pack setting or an issue note.
    `sources`
    maps each source id to an object with a `dataset`, for an override's kind check (T-166 B1)."""
    if kind == OVERRIDE_KIND:
        try:
            return _override_row(row_id, parent or "", text, sources)
        except _OverrideRow as exc:
            raise _damaged(name, "entity", str(exc)) from None
    data = _parse_json(name, "entity", text)
    with _refusing(name, "entity"):
        if kind == "alignment":
            return StoredAlignment(
                codec.decode(Alignment, data["alignment"], blobs),
                _strings(data["warnings"]),
                _flag(data["profile_idealised"]),
                _optional_text(data.get("ifc_global_id")),
                design_codec.breaks_from_builtin(data.get("chainage_breaks", [])),
            )
        if kind == "trainset":
            return codec.decode(Trainset, data, blobs)
        if kind == "run":  # an imported run, or one a design or variant delete detached (T-173)
            trainset_id = data["trainset_id"]
            attached_key = data.get("attached_key")
            return StoredRun(
                codec.decode(KinematicsRun, data["run"], blobs),
                _text(data["source"]),
                parent,
                None if trainset_id is None else _text(trainset_id),
                None if attached_key is None else _text(attached_key),
            )
        if kind == "stops":
            return codec.decode(tuple[Stop, ...], data, blobs)
        if kind == RULES_KIND and row_id == RULES_ROW_ID:
            return _rules_setting(data)
        if kind == ISSUE_NOTE_KIND:
            return _issue_note(row_id, data)
        if kind == kept_sources.KIND and row_id == kept_sources.ROW_ID:
            return kept_sources.decode(data, blobs)
        if kind == review_rows.KIND:
            return review_rows.topic_of(row_id, data)
    raise _damaged(name, "entity", f"a row of kind '{kind}' is not one this build edits")


write_database = _write_database  # the working copy's writers (T-166 B1, `working_copy`)
insert_rows = _insert_rows
sync_file = _sync
replace_file = _replace
remove_leftovers = _remove_leftovers


def decode_source(
    name: str,
    source_id: str,
    text: str,
    objects: tuple[ObjectRecord, ...],
    files: tuple[StoredFile, ...],
    readers: ReaderCatalogue,
) -> StoredSource:
    """One `source_dataset` header as the value the session holds, with its objects and files given
    (T-166 B1)."""
    return _decode_source_row(
        name, source_id, text, {}, files, objects, readers, BoundedWarnings("source warnings"), []
    )
