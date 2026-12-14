"""GeoPackage reader: the feature tables of an OGC GeoPackage (SQLite), as context features (T-150).

The file is untrusted. It is opened read-only and immutable, through a `file:` URI with `mode=ro&immutable=1`,
so SQLite never writes to it and never trusts a journal beside it. Only the tables that `gpkg_contents` lists
as feature tables are read, and each name reaches SQL only as a quoted identifier, after it is found in
`sqlite_master`. The `gpkg_*` tables the reader queries must be tables, not views, so a view cannot run a
query of its own. Every SQLite statement runs under a deadline of `GPKG_DEADLINE_S` seconds, and no cell may
be larger than `GPKG_CELL_LIMIT` bytes.

Each geometry blob's GeoPackage header is checked (magic, version, flags, envelope) before its WKB is walked
by `coypu_io_gis/vector/wkb.py` and read by shapely. Coordinates are longitude and latitude in EPSG:4326 when
the layer
says so, and the native order is EN, as the coordinate-token rule of `coypu_io_landxml/dialects.py` takes it.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from coypu_document.coypub import configure_reader
from coypu_io_gis.sources.registry import (
    CrsTransform,
    ImportedObject,
    InspectReport,
    content_digest,
    parsed_once,
)
from coypu_io_gis.sources.runner import note
from coypu_io_gis.vector.features import (
    RawFeature,
    build_features,
    extent_of,
    raw_features_nbytes,
    raw_from_shapely,
    raw_pieces,
    shapely,
)
from coypu_io_gis.vector.wkb import check_wkb
from coypu_kernel.cancel import CancelToken, DeadlineExceeded
from coypu_model.buildings import suggested_attribute_names
from coypu_model.context import CONTEXT_KINDS, check_totals, clean_attributes, feature_hash
from coypu_model.sources import ImportSettings, SourceKind

FORMAT_ID = "gpkg"
SQLITE_MAGIC = b"SQLite format 3\x00"
GP_MAGIC = b"GP"
GP_EXTENDED_BIT = 0x20
GP_EMPTY_BIT = 0x10
GP_RESERVED_BITS = 0xC0
GP_ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}
GPKG_DEADLINE_S = 60  # per SQLite step: the time one statement may run before the read is refused
GPKG_CELL_LIMIT = 64 * 1024 * 1024  # the largest cell (a blob or a text) the reader accepts
_GPKG_TABLES = ("gpkg_contents", "gpkg_geometry_columns", "gpkg_spatial_ref_sys")
_PROGRESS_STEPS = 10_000  # SQLite instructions between two looks at the clock
_SHOWN = 80


@dataclass(frozen=True)
class _Layer:
    name: str
    srs_id: int | None
    geometry_column: str | None


class _Guard:
    """The deadline of one step of SQLite work: armed before each statement and each fetched row, so the time
    spent between two rows in Python is not counted. The read's token (T-163) stops SQLite too: its deadline
    or a cancel ends the statement at the next progress check, and the rows are checked against it as they
    come."""

    def __init__(self, name: str, token: CancelToken) -> None:
        self.name = name
        self.token = token
        self.started: float | None = None
        self.expired = False

    def arm(self) -> None:
        self.started = time.monotonic()

    def handler(self) -> int:
        stepped_too_long = self.started is not None and time.monotonic() - self.started > GPKG_DEADLINE_S
        if stepped_too_long or self.token.cancelled or self.token.expired():
            self.expired = True
            return 1
        return 0


class _Db:
    """A read-only connection and its deadline guard."""

    def __init__(self, connection: sqlite3.Connection, guard: _Guard) -> None:
        self._connection = connection
        self._guard = guard

    def all(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        self._guard.arm()
        return list(self._connection.execute(sql, params).fetchall())

    def stream(self, sql: str, params: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
        from coypu_io_gis.jobs import check_deadline  # deferred (ADR 0012)

        self._guard.arm()
        cursor = self._connection.execute(sql, params)
        while True:
            check_deadline(self._guard.token)
            self._guard.arm()
            row = cursor.fetchone()
            if row is None:
                return
            yield row


def gp_geometry(blob: bytes | bytearray | memoryview) -> tuple[bool, memoryview]:
    """The check of a GeoPackage geometry blob's header: `(empty, WKB)`, the WKB a view of the blob.

    Raises `ValueError` for a blob that does not start with the `GP` magic, has a version other than 0, sets a
    reserved or extended flag, names an envelope that does not exist, or is too short for its header."""
    if not isinstance(blob, (bytes, bytearray, memoryview)) or len(blob) < 8:
        raise ValueError("a geometry in the file is shorter than its GeoPackage header")
    view = memoryview(blob).cast("B")
    if bytes(view[:2]) != GP_MAGIC:
        raise ValueError("a geometry in the file does not start with the GeoPackage magic 'GP'")
    if view[2] != 0:
        raise ValueError(f"a geometry in the file has GeoPackage version {view[2]}, and only 0 is read")
    flags = view[3]
    if flags & GP_RESERVED_BITS:
        raise ValueError("a geometry in the file sets a reserved GeoPackage flag")
    if flags & GP_EXTENDED_BIT:
        raise ValueError("a geometry in the file uses an extended GeoPackage geometry, which is not read")
    envelope = (flags >> 1) & 0x07
    if envelope not in GP_ENVELOPE_BYTES:
        raise ValueError(f"a geometry in the file names envelope {envelope}, which does not exist")
    header = 8 + GP_ENVELOPE_BYTES[envelope]
    if len(view) <= header:
        raise ValueError("a geometry in the file has no well-known binary after its header")
    return bool(flags & GP_EMPTY_BIT), view[header:]


def _connect(path: Path) -> sqlite3.Connection:
    uri = Path(path).absolute().as_uri() + "?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def _refuse_expired(guard: _Guard) -> NoReturn:
    """The refusal of a read that the guard stopped: a cancel raises `Cancelled`, the read's own deadline its
    message, and a statement that ran past `GPKG_DEADLINE_S` the step's."""
    if guard.token.cancelled:
        guard.token.check()
    try:
        guard.token.check()
    except DeadlineExceeded as exc:
        raise ValueError(f"{exc}; the file may be crafted") from None
    raise ValueError(
        f"'{guard.name}' took longer than {GPKG_DEADLINE_S:g} s to read; the file may be crafted"
    )


@contextmanager
def _open(path: Path, token: CancelToken | None = None) -> Iterator[_Db]:
    """A read-only connection to the file, with the deadline, the cell limit and the reader's settings.
    The read takes `token` (T-163), by default `PARSE_DEADLINE_S` from the call. A SQLite failure is a
    `ValueError` that names the file; a deadline that expires says so, and a cancel raises `Cancelled`."""
    from coypu_io_gis.jobs import check_deadline, default_token  # deferred (ADR 0012)

    name = Path(path).name
    token = default_token(name) if token is None else token
    check_deadline(token)  # the start: refused before SQLite runs
    guard = _Guard(name, token)
    connection = _connect(path)
    try:
        connection.set_progress_handler(guard.handler, _PROGRESS_STEPS)
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, GPKG_CELL_LIMIT)
        configure_reader(connection)
        yield _Db(connection, guard)
    except sqlite3.Error as exc:
        if guard.expired:
            _refuse_expired(guard)
        if "too big" in str(exc):
            raise ValueError(
                f"'{name}' holds a cell larger than the limit of {GPKG_CELL_LIMIT} bytes (64 MiB)"
            ) from None
        raise ValueError(f"'{name}' is not a readable GeoPackage: {exc}") from None
    finally:
        connection.close()


def _quote(identifier: str) -> str:
    """A table or column name as an SQL identifier. The name came from the file, so it is quoted, never
    interpolated bare."""
    if "\x00" in identifier:
        raise ValueError("a name in the file holds a NUL character")
    return '"' + identifier.replace('"', '""') + '"'


def _table_names(db: _Db) -> set[str]:
    return {str(row[0]) for row in db.all("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _check_gpkg_tables(db: _Db) -> set[str]:
    """Refuses a file whose `gpkg_*` tables are views; returns the names of the tables of the file."""
    for name in _GPKG_TABLES:
        for (kind,) in db.all("SELECT type FROM sqlite_master WHERE name = ?", (name,)):
            if kind != "table":
                raise ValueError(f"'{name}' is a {kind} of the file, not a table, so the file is refused")
    return _table_names(db)


def _layers(db: _Db, tables: set[str]) -> list[_Layer]:
    """The feature tables of the file, by name, each with its SRS and geometry column."""
    if "gpkg_contents" not in tables:
        raise ValueError("it has no gpkg_contents table, so it is not a GeoPackage")
    contents = db.all(
        "SELECT table_name, srs_id FROM gpkg_contents WHERE data_type = 'features' ORDER BY table_name"
    )
    geometry: dict[str, str] = {}
    if "gpkg_geometry_columns" in tables:
        rows = db.all("SELECT table_name, column_name FROM gpkg_geometry_columns")
        geometry = {str(table): str(column) for table, column in rows}
    layers = []
    for table, srs_id in contents:
        if not isinstance(table, str) or table not in tables:
            continue
        layers.append(_Layer(table, srs_id if isinstance(srs_id, int) else None, geometry.get(table)))
    return layers


def _declared_crs(db: _Db, layer: _Layer, messages: list[str], tables: set[str]) -> str | None:
    from pyproj import CRS
    from pyproj.exceptions import CRSError  # deferred: pyproj is slow to import at start-up

    if layer.srs_id is None or "gpkg_spatial_ref_sys" not in tables:
        return None
    rows = db.all(
        "SELECT organization, organization_coordsys_id, definition "
        "FROM gpkg_spatial_ref_sys WHERE srs_id = ?",
        (layer.srs_id,),
    )
    if not rows:
        return None
    organization, code, definition = rows[0]
    if organization and code is not None and str(organization).upper() != "NONE":
        text = f"{organization}:{code}"
    elif definition and str(definition).lower() != "undefined":
        text = str(definition)
    else:
        return None
    try:
        CRS.from_user_input(text)
    except CRSError:
        messages.append(
            f"layer '{layer.name[:_SHOWN]}' declares a coordinate reference system pyproj does not read"
        )
        return None
    return text


def _columns(db: _Db, table: str) -> list[tuple[str, int]]:
    """The columns of a table with their position in its primary key (0 when they are not part of it)."""
    return [
        (str(name), int(pk)) for name, pk in db.all("SELECT name, pk FROM pragma_table_info(?)", (table,))
    ]


@dataclass
class _LayerRead:
    raws: list[RawFeature]
    counts: dict[str, int]
    empty: int = 0
    dropped: int = 0
    vertices: int = 0

    def cache_nbytes(self) -> int:
        """The size estimate of this parse for the parse cache (T-163, F81)."""
        return raw_features_nbytes(self.raws)


@dataclass
class _Read:
    raws: list[RawFeature]
    messages: list[str]
    counts: dict[str, int]


def _read_layer(db: _Db, layer: _Layer) -> _LayerRead:
    """One feature table, parsed. Its geometry column is read through the GP header and the WKB walk, and its
    running feature and vertex totals are checked against the limits as it goes."""
    columns = _columns(db, layer.name)
    names = [name for name, _ in columns]
    if layer.geometry_column not in names:
        raise _NoGeometry()
    key_columns = [name for _, name in sorted((pk, name) for name, pk in columns if pk)]
    key_list = ", ".join(_quote(name) for name in key_columns) if key_columns else "rowid"
    others = [name for name in names if name not in key_columns and name != layer.geometry_column]
    width = len(key_columns) or 1
    select = (
        f"SELECT {key_list}, {_quote(layer.geometry_column)}"
        + "".join(f", {_quote(name)}" for name in others)
        + f" FROM {_quote(layer.name)} ORDER BY {key_list}"
    )
    shown = layer.name[:_SHOWN]
    shp = shapely()
    result = _LayerRead(raws=[], counts={})
    for row in db.stream(select):
        key = ":".join(str(value) for value in row[:width])
        blob = row[width]
        if blob is None:
            result.empty += 1
            continue
        is_empty, wkb = gp_geometry(blob)
        if is_empty:
            result.empty += 1
            continue
        try:
            check_wkb(wkb)
        except ValueError as exc:
            raise ValueError(f"a geometry in layer '{shown}': {exc}") from None
        try:
            geometry = shp.from_wkb(bytes(wkb))
        except shp.errors.ShapelyError:
            raise ValueError(f"a geometry in layer '{shown}' is not well-formed WKB") from None
        attributes: dict[str, Any] = {}
        for name, value in zip(others, row[width + 1 :], strict=True):
            if isinstance(value, (bytes, bytearray, memoryview)):
                result.dropped += 1
            else:
                attributes[name] = value
        kept, lost = clean_attributes(attributes)
        result.dropped += lost
        raw = raw_from_shapely(f"{layer.name}:{key}", geometry, kept)
        if raw is None:
            result.empty += 1
            continue
        result.raws.append(raw)
        result.vertices += sum(len(piece) for piece in raw_pieces(raw))
        result.counts[raw.geometry.value] = result.counts.get(raw.geometry.value, 0) + 1
        check_totals(len(result.raws), result.vertices)
    return result


class _NoGeometry(Exception):
    """A feature table with no geometry column: it is not read."""


def _layer_count(db: _Db, layer: _Layer) -> int:
    return int(db.all(f"SELECT count(*) FROM {_quote(layer.name)}")[0][0])


def _features(db: _Db, path: Path, layers: list[_Layer], messages: list[str]) -> _Read:
    """Every feature of `layers`, parsed; each layer's count is kept under `layer:<name>`. The rows of every
    chosen layer are counted first, and the total is refused over `MAX_FEATURES` before any is read."""
    readable = [layer for layer in layers if layer.geometry_column is not None]
    check_totals(sum(_layer_count(db, layer) for layer in readable), 0)
    digest = content_digest(Path(path))
    wal = Path(f"{path}-wal")  # the reader's SQLite reads a write-ahead log beside the file, if there is one
    wal_digest = content_digest(wal) if wal.exists() else None
    raws: list[RawFeature] = []
    counts: dict[str, int] = {}
    empty = 0
    dropped = 0
    vertices = 0
    no_geometry: list[str] = [layer.name for layer in layers if layer.geometry_column is None]
    for layer in readable:
        key = (FORMAT_ID, digest, wal_digest, layer.name)
        try:
            found = parsed_once(key, lambda layer=layer: _read_layer(db, layer))
        except _NoGeometry:
            no_geometry.append(layer.name)
            continue
        raws.extend(found.raws)
        empty += found.empty
        dropped += found.dropped
        vertices += found.vertices
        for kind, count in found.counts.items():
            counts[kind] = counts.get(kind, 0) + count
        counts[f"layer:{layer.name}"] = len(found.raws)
        check_totals(len(raws), vertices)
    if no_geometry:
        messages.append(f"{len(no_geometry)} layer(s) have no geometry column and are not read")
    if empty:
        messages.append(f"{empty} feature(s) with no geometry, or an empty one, skipped")
    if dropped:
        messages.append(f"{dropped} attribute value(s) dropped: binary values, nested or over the limits")
    return _Read(raws, messages, counts)


class GeoPackageReader:
    format_id = FORMAT_ID
    READING_VERSION = 1  # what this reader makes of a file; bump it when that changes (T-181)
    kinds = CONTEXT_KINDS
    suffixes = (".gpkg",)
    native_order = "EN"
    attribute_scheme = "none"
    has_layers = True  # `ImportSettings.layers` applies to this reader

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                if handle.read(len(SQLITE_MAGIC)) != SQLITE_MAGIC:
                    return False
            with _open(path) as db:
                return "gpkg_contents" in _table_names(db)
        except (OSError, sqlite3.Error, ValueError):
            return False

    def inspect(self, path: Path) -> InspectReport:
        messages: list[str] = []
        with _open(path) as db:
            tables = _check_gpkg_tables(db)
            layers = _layers(db, tables)
            if not layers:
                raise ValueError(f"'{Path(path).name}' holds no feature layer")
            declared = [_declared_crs(db, layer, messages, tables) for layer in layers]
            read = _features(db, path, layers, messages)
        distinct = set(declared)
        crs: str | None = declared[0] if len(distinct) == 1 else None
        if len(distinct) > 1:
            listing = ", ".join(sorted(d if d is not None else "none" for d in distinct))
            messages.append(
                f"the layers declare different coordinate reference systems ({listing}); none is assumed"
            )
        if not read.raws:
            messages.append("no feature of the file can be read")
        height, floors = suggested_attribute_names(key for raw in read.raws for key in raw.attributes)
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BUILDINGS,
            declared_crs=crs,
            extent=extent_of(read.raws),
            counts=read.counts,
            suggested=ImportSettings(horizontal_crs=crs, height_attribute=height, floors_attribute=floors),
            licence_hint=None,
            warnings=tuple(messages),
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        messages: list[str] = []
        with _open(path) as db:
            tables = _check_gpkg_tables(db)
            layers = _layers(db, tables)
            if settings.layers is not None:
                names = {layer.name for layer in layers}
                unknown = [name for name in settings.layers if name not in names]
                if unknown:
                    raise ValueError(f"the file holds no feature layer named '{unknown[0][:_SHOWN]}'")
                layers = [layer for layer in layers if layer.name in settings.layers]
            read = _features(db, path, layers, messages)
        skipped: dict[str, int] = {}
        features = build_features(read.raws, transform, clip_polygon, skipped)
        for message in messages:
            note(message)
        for reason, count in skipped.items():
            note(f"{count} feature(s) skipped: a feature {reason}")
        return [ImportedObject(feature.key, feature_hash(feature), feature) for feature in features]
