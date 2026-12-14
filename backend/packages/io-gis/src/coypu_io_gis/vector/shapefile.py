"""Shapefile reader (ESRI, read with pyshp): the records of a `.shp` as context features (T-150, Part B).

A `.shp` needs its `.dbf` beside it, which holds the attributes. Its `.shx`, `.prj` and `.cpg` are optional
companions. The `.prj` must be WKT; pyproj reads its coordinate reference system, and without one no CRS is
declared, so the runner refuses the import unless the settings give one. The `.cpg` names the encoding of the
attribute text. Without a usable `.cpg`, UTF-8 is tried and then cp1250, with a warning when the fallback is
used.

The file headers are untrusted, so they are checked before pyshp reads anything: the `.shx` size against the
shape count it declares, and every record's declared length against the bytes the `.shp` holds. The reader
opens the three files itself, so a refused file can be deleted at once. Records are counted against
`MAX_FEATURES` before any geometry is read; when the `.shp` and the `.dbf` disagree on their count, the
shorter is read. Null shapes and deleted records are skipped and counted. A multipatch file holds 3D solids,
which are refused. Rings nest by containment, not by orientation: a ring inside an even number of rings is an
exterior, one inside an odd number a hole. Keys are `record:<index>`, the record's position in the `.dbf`.

pyshp is imported when first used, so importing this module needs no GIS extra.
"""

from __future__ import annotations

import codecs
import re
import struct
import threading
import warnings
from collections.abc import Iterable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from importlib import import_module
from itertools import islice
from pathlib import Path
from types import ModuleType
from typing import Any, BinaryIO

import numpy as np

from coypu_io_gis.envelope import GisExtraMissing
from coypu_io_gis.sources.registry import (
    CrsTransform,
    ImportedObject,
    InspectReport,
    content_digest,
    parsed_once,
)
from coypu_io_gis.sources.runner import note
from coypu_io_gis.vector.features import (
    REPEATED_RING_REASON,
    RawFeature,
    build_features,
    canonical_ring,
    extent_of,
    host_of_holes,
    nesting_depths,
    nesting_limits,
    open_ring,
    raw_features_nbytes,
    signed_area,
    zero_area,
)
from coypu_kernel.cancel import Cancelled, CancelToken, DeadlineExceeded
from coypu_model import context
from coypu_model.context import CONTEXT_KINDS, GeometryType, clean_attributes, feature_hash
from coypu_model.sources import ImportSettings, SourceKind

FORMAT_ID = "shapefile"
SHP_FILE_CODE = 9994  # the big-endian file code that opens every `.shp`
COMPANIONS = (".dbf", ".shx", ".prj", ".cpg")
FALLBACK_ENCODING = "cp1250"
MAX_CPG_BYTES = 64
MAX_PRJ_BYTES = 64 * 1024
_HEADER_BYTES = 100
_RECORD_HEADER_BYTES = 8
_NULL = 0
_MULTIPATCH = 31
_SHOWN = 80
_ANSI = re.compile(r"ANSI\s+(\d+)$", re.IGNORECASE)
_WKT = re.compile(
    r"(PROJCS|GEOGCS|GEOCCS|COMPD_CS|VERT_CS|PROJCRS|GEOGCRS|GEODCRS|COMPOUNDCRS|BOUNDCRS|VERTCRS)\s*\[",
    re.IGNORECASE,
)
# The reasons a record or a part is skipped, each counted in one warning.
_NO_VERTICES = "a record with no vertices"
_NONFINITE = "a record with a non-finite coordinate"
_BROKEN_PART = "a part with fewer than two vertices, or part starts that do not run from 0"
_DEGENERATE_RING = "a ring with fewer than three vertices, or with zero area"
_ORPHAN_HOLE = "a hole that lies in no exterior ring"
# ESRI's shape type codes: the 2D, Z and M variants of each family read the same x and y.
_GEOMETRY_OF_SHAPE: dict[int, GeometryType] = {
    1: GeometryType.POINT,
    11: GeometryType.POINT,
    21: GeometryType.POINT,
    8: GeometryType.POINT,
    18: GeometryType.POINT,
    28: GeometryType.POINT,
    3: GeometryType.LINE,
    13: GeometryType.LINE,
    23: GeometryType.LINE,
    5: GeometryType.POLYGON,
    15: GeometryType.POLYGON,
    25: GeometryType.POLYGON,
}


_WARNINGS_LOCK = threading.Lock()


class _Refusal(ValueError):
    """A refusal of ours: a limit, a layout or a header that breaks the format. It passes through
    unchanged."""


class _Undecodable(Exception):
    """The attribute text does not decode in the encoding it was read with."""


@dataclass
class _Parsed:
    declared_crs: str | None
    raws: list[RawFeature] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    def cache_nbytes(self) -> int:
        """The size estimate of this parse for the parse cache (T-163, F81)."""
        return raw_features_nbytes(self.raws)


def _pyshp() -> ModuleType:
    try:
        return import_module("shapefile")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'pyshp' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


def _sibling(shp: Path, suffix: str) -> Path | None:
    """The file beside `shp` with `suffix`, in lower or upper case, when it exists."""
    for spelling in (suffix.lower(), suffix.upper()):
        candidate = shp.with_suffix(spelling)
        if candidate.is_file():
            return candidate
    return None


def _scrubbed(text: str, shp: Path) -> str:
    """An error or warning text from the library, with the folder of the file taken out of it."""
    for folder in (str(shp), shp.as_posix(), str(shp.parent), shp.parent.as_posix()):
        text = text.replace(folder, shp.name)
    return text[:_SHOWN]


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace").replace("\ufeff", "").strip()


def _cpg_encoding(cpg: Path, name: str, messages: list[str]) -> str | None:
    """The encoding a `.cpg` names, or None when it names none Python reads. `ANSI <n>` is code page `cp<n>`.
    A name of a non-text codec is refused; any other unknown name falls back with a warning naming the
    text."""
    size = cpg.stat().st_size
    if size > MAX_CPG_BYTES:
        raise _Refusal(
            f"the .cpg beside '{name}' is {size} bytes, more than the limit of {MAX_CPG_BYTES} bytes"
        )
    text = _text(cpg)
    if not text:
        return None
    match = _ANSI.match(text)
    candidate = f"cp{match.group(1)}" if match else text
    try:
        codecs.lookup(candidate)
    except LookupError:
        messages.append(
            f"the .cpg names '{text[:_SHOWN]}', which Python does not read: the attribute text is read as "
            f"UTF-8, then {FALLBACK_ENCODING}"
        )
        return None
    try:
        b" ".decode(candidate)
    except (LookupError, ValueError, TypeError):
        raise _Refusal(
            f"the .cpg beside '{name}' names '{text[:_SHOWN]}', which is not a text encoding"
        ) from None
    return candidate


def _declared_crs(prj: Path, name: str, messages: list[str]) -> str | None:
    """The CRS a `.prj` WKT names: its EPSG code when pyproj identifies one, else its WKT. A text that does
    not start with a WKT keyword is refused before pyproj reads it."""
    from pyproj import CRS
    from pyproj.exceptions import CRSError  # deferred: pyproj is slow to import at start-up

    size = prj.stat().st_size
    if size > MAX_PRJ_BYTES:
        raise _Refusal(
            f"the .prj beside '{name}' is {size} bytes, more than the limit of {MAX_PRJ_BYTES} bytes"
        )
    text = _text(prj)
    if _WKT.match(text) is None:
        raise _Refusal(f"the .prj beside '{name}' is not a WKT: its text does not start with a WKT keyword")
    try:
        crs = CRS.from_user_input(text)
    except (CRSError, ValueError):
        messages.append("the .prj names a coordinate reference system pyproj does not read; none is assumed")
        return None
    epsg = crs.to_epsg()
    return f"EPSG:{epsg}" if epsg is not None else crs.to_wkt()


def _size(handle: BinaryIO) -> int:
    handle.seek(0, 2)
    size = handle.tell()
    handle.seek(0)
    return size


def _check_record(shp: BinaryIO, name: str, start: int, words: int) -> None:
    """Refuse a record that is multipatch, that holds a shape type the reader does not know, or that is too
    short to hold one. The type is the first four bytes of the record's content. pyshp would fail on an
    unknown type with a message that names no record, so the walk refuses it first (T-150 B)."""
    if words < 2:
        raise _Refusal(f"'{name}' has a record at byte {start} too short to hold a shape type")
    shp.seek(start + _RECORD_HEADER_BYTES)
    code = struct.unpack("<i", shp.read(4))[0]
    if code == _MULTIPATCH:
        raise _Refusal(f"'{name}' holds multipatch shapes, which are 3D solids and are not read")
    if code != _NULL and code not in _GEOMETRY_OF_SHAPE:
        raise _Refusal(f"'{name}' has a record of unknown shape type {code}")


def _walk_shp(shp: BinaryIO, name: str, limit: int) -> int:
    """The records of a `.shp` without a `.shx`, walked from their headers up to `limit`; a length that
    overruns is refused."""
    size = _size(shp)
    count = 0
    position = _HEADER_BYTES
    while position < size and count < limit:
        shp.seek(position)
        head = shp.read(_RECORD_HEADER_BYTES)
        if len(head) < _RECORD_HEADER_BYTES:
            raise _Refusal(f"'{name}' ends inside a record header")
        _, words = struct.unpack(">ii", head)
        end = position + _RECORD_HEADER_BYTES + 2 * words
        if words < 0 or end > size:
            raise _Refusal(
                f"'{name}' has a record at byte {position} whose declared length overruns the file"
            )
        _check_record(shp, name, position, words)
        position = end
        count += 1
    return count


def _shx_shapes(shx: BinaryIO, name: str) -> int:
    """The shape count a `.shx` declares. Its size must be 100 plus 8 for each shape, and its header must
    declare that size (T-150, B3)."""
    shx_size = _size(shx)
    if shx_size < _HEADER_BYTES or (shx_size - _HEADER_BYTES) % 8:
        raise _Refusal(
            f"the .shx beside '{name}' is {shx_size} bytes, which is not 100 plus 8 for each shape"
        )
    shx.seek(24)
    declared = struct.unpack(">i", shx.read(4))[0] * 2
    if declared != shx_size:
        raise _Refusal(f"the .shx beside '{name}' declares {declared} bytes, but holds {shx_size}")
    return (shx_size - _HEADER_BYTES) // 8


def _walk_shx(shp: BinaryIO, shx: BinaryIO, name: str, count: int) -> None:
    """The first `count` records of a `.shp` listed by its `.shx`: each offset must lie past the file header,
    and each declared length must fit in the `.shp`. The record headers are read here, from the offsets the
    `.shx` gives (T-150, B3)."""
    shp_size = _size(shp)
    shx.seek(_HEADER_BYTES)
    entries = np.frombuffer(shx.read(8 * count), dtype=">i4").reshape(count, 2).tolist()
    for offset_words, length_words in entries:
        start = 2 * offset_words
        length = 2 * length_words
        if start < _HEADER_BYTES:
            raise _Refusal(f"'{name}' has a record at byte {start}, inside the .shp header")
        if length < 0 or start + _RECORD_HEADER_BYTES + length > shp_size:
            raise _Refusal(f"'{name}' has a record at byte {start} whose declared length overruns the file")
        shp.seek(start)
        head = shp.read(_RECORD_HEADER_BYTES)
        if len(head) < _RECORD_HEADER_BYTES:
            raise _Refusal(f"'{name}' has a record at byte {start} whose header is cut short")
        _, header_words = struct.unpack(">ii", head)
        if header_words < 0 or start + _RECORD_HEADER_BYTES + 2 * header_words > shp_size:
            raise _Refusal(f"'{name}' has a record at byte {start} whose declared length overruns the file")
        _check_record(shp, name, start, header_words)


def _dbf_records(dbf: BinaryIO, name: str) -> int:
    dbf.seek(0)
    head = dbf.read(32)
    if len(head) < 32:
        raise ValueError(f"'{name}' is not a readable shapefile: its .dbf is shorter than its header")
    return struct.unpack("<I", head[4:8])[0]


def _polygons(rings: list[np.ndarray]) -> tuple[list[list[np.ndarray]], list[str], bool]:
    """The polygons of one record: a ring inside an even number of rings is an exterior, one inside an odd
    number is a hole of the smallest exterior around it. Returns the polygons, one reason for each ring
    skipped, and whether a ring's orientation disagreed with its role under the ESRI convention (exteriors
    clockwise). A ring that repeats an earlier ring of the record, in any rotation or direction, is skipped
    with its reason (T-150 B, round 3 and 4)."""
    reasons: list[str] = []
    valid: list[np.ndarray] = []
    areas: list[float] = []
    seen: set[tuple[tuple[float, float], ...]] = set()
    for ring in (open_ring(ring)[0] for ring in rings):
        if len(ring) < 3:
            reasons.append(_DEGENERATE_RING)
            continue
        area = signed_area(ring)  # computed once per ring, and shared with the zero-area test below
        if zero_area(ring, area):
            reasons.append(_DEGENERATE_RING)
            continue
        key = canonical_ring(ring)
        if key in seen:
            reasons.append(REPEATED_RING_REASON)
            continue
        seen.add(key)
        valid.append(ring)
        areas.append(area)
    if not valid:
        return [], reasons, False
    depth = nesting_depths(valid)
    if depth is None:
        raise _Refusal(f"the rings of a record {nesting_limits()}")
    levels = depth.tolist()
    disagreed = any((area > 0) == (level % 2 == 0) for area, level in zip(areas, levels, strict=True))
    exterior_ids = [index for index, level in enumerate(levels) if level % 2 == 0]
    hole_ids = [index for index, level in enumerate(levels) if level % 2 == 1]
    exteriors = [valid[index] for index in exterior_ids]
    holes = [valid[index] for index in hole_ids]
    # The holes and exteriors are a subset of the rings whose nesting was just counted, so their candidate
    # pairs and contacts are a subset of its pairs, and the host stage cannot pass a limit. A None is still
    # the named refusal, never an unpacking error (T-150 B, round 3 and 4).
    found = host_of_holes(exteriors, [areas[index] for index in exterior_ids], holes)
    if found is None:
        raise _Refusal(f"the rings of a record {nesting_limits()}")
    hosts, orphans = found
    reasons.extend([_ORPHAN_HOLE] * len(orphans))
    polygons = [[ring, *(holes[hole] for hole in hosts[index])] for index, ring in enumerate(exteriors)]
    return polygons, reasons, disagreed


def _lines(points: np.ndarray, starts: list[int]) -> list[np.ndarray] | None:
    """The parts of a line or ring record, or None when its part starts are not an increasing run from 0."""
    bounds = [*starts, len(points)]
    if starts[0] != 0 or any(b <= a for a, b in zip(bounds, bounds[1:], strict=False)):
        return None
    return [points[a:b] for a, b in zip(bounds, bounds[1:], strict=False)]


def _check_vertices(count: int, total: int) -> int:
    """Refuse a feature or a source over the vertex limits, naming the limit; returns the new total."""
    if count > context.MAX_FEATURE_VERTICES:
        raise _Refusal(
            f"a feature has {count} vertices, more than the limit MAX_FEATURE_VERTICES = "
            f"{context.MAX_FEATURE_VERTICES}"
        )
    total += count
    if total > context.MAX_VERTICES:
        raise _Refusal(
            f"the source has {total} vertices, more than the limit MAX_VERTICES = {context.MAX_VERTICES}"
        )
    return total


def _feature(
    key: str, geometry: GeometryType, points: np.ndarray, starts: list[int]
) -> tuple[RawFeature | None, list[str], bool]:
    """The feature of one record, the reason for each of its parts that was skipped, and whether a ring's
    orientation disagreed with its role."""
    if geometry is GeometryType.POINT:
        return RawFeature(key, geometry, lines=[points[i : i + 1] for i in range(len(points))]), [], False
    parts = _lines(points, starts or [0])
    if parts is None:
        return None, [_BROKEN_PART], False
    if geometry is GeometryType.LINE:
        kept = [part for part in parts if len(part) >= 2]
        feature = RawFeature(key, geometry, lines=kept) if kept else None
        return feature, [_BROKEN_PART] * (len(parts) - len(kept)), False
    polygons, reasons, disagreed = _polygons(parts)
    feature = RawFeature(key, geometry, polygons=polygons) if polygons else None
    return feature, reasons, disagreed


def _tally(skips: dict[str, int], reasons: Iterable[str]) -> None:
    for reason in reasons:
        skips[reason] = skips.get(reason, 0) + 1


def _attribute(value: Any) -> Any:
    """A DBF date as its ISO text; other values as pyshp gives them."""
    return value.isoformat() if isinstance(value, (date, datetime)) else value


# records between two checks of the token while a shapefile is read (T-163, item 9)
_RECORDS_PER_DEADLINE_CHECK = 256


def _check_token(token: CancelToken) -> None:
    """Refuses a read whose deadline has passed, as a refusal of ours. A cancel is not a refusal: it passes
    as `Cancelled` (T-163)."""
    try:
        token.check()
    except DeadlineExceeded as exc:
        raise _Refusal(str(exc)) from None


def _records(
    reader: Any, shp: Path, count: int, declared: str | None, messages: list[str], token: CancelToken
) -> _Parsed:
    """The features of the first `count` records of an open reader. Each record's vertices are counted against
    the limits before its rings are built; the closing vertices of rings do not count (T-150 B)."""
    if reader.shapeType == _MULTIPATCH:  # the file header's type, before any shape is read
        raise _Refusal(f"'{shp.name}' holds multipatch shapes, which are 3D solids and are not read")
    parsed = _Parsed(declared_crs=declared, messages=messages)
    nulls = deleted = dropped = orientation = 0
    skips: dict[str, int] = {}
    vertices = 0
    shapes: Iterator[Any] = islice(reader.iterShapes(), count)
    rows = islice(reader.dbf_reader.iterRecords(deleted_as_None=True), count)
    for index, (shape, record) in enumerate(zip(shapes, rows, strict=True)):
        if index % _RECORDS_PER_DEADLINE_CHECK == 0:
            _check_token(token)
        if record is None:
            deleted += 1
            continue
        if shape is None or shape.shapeType == _NULL:
            nulls += 1
            continue
        geometry = _GEOMETRY_OF_SHAPE[shape.shapeType]
        points = np.asarray(shape.points, dtype=np.float64)
        if points.ndim != 2 or len(points) == 0:
            _tally(skips, [_NO_VERTICES])
            continue
        if not np.isfinite(points[:, :2]).all():
            _tally(skips, [_NONFINITE])
            continue
        vertices = _check_vertices(max(0, len(points) - len(shape.parts)), vertices)
        raw, reasons, disagreed = _feature(f"record:{index}", geometry, points[:, :2], list(shape.parts))
        _tally(skips, reasons)
        orientation += disagreed
        if raw is None:
            continue
        attributes, lost = clean_attributes({k: _attribute(v) for k, v in record.as_dict().items()})
        dropped += lost
        raw.attributes = attributes
        parsed.raws.append(raw)
        parsed.counts[geometry.value] = parsed.counts.get(geometry.value, 0) + 1
    if nulls:
        parsed.messages.append(f"{nulls} null shape(s) skipped")
    if deleted:
        parsed.messages.append(f"{deleted} deleted record(s) skipped")
    for reason, number in skips.items():
        parsed.messages.append(f"{number} skipped: {reason}")
    if orientation:
        parsed.messages.append(
            "ring orientation disagrees with its nesting in some records: rings are read by containment, "
            "so an exterior may run counter-clockwise"
        )
    if dropped:
        parsed.messages.append(
            f"{dropped} attribute value(s) dropped: nested or non-finite values, names over 64 characters, "
            "or attributes past the first 32 of a feature"
        )
    return parsed


@contextmanager
def _captured(messages: list[str], shp: Path) -> Iterator[None]:
    """Warnings from pyshp, recorded as notes without the folder of the file, and not printed. The capture is
    process-wide, and imports run in worker threads, so it holds a lock (T-150 B)."""
    with _WARNINGS_LOCK, warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        yield
    for item in caught:
        note_text = f"the reader reported: {_scrubbed(str(item.message), shp)}"
        if note_text not in messages:
            messages.append(note_text)


def _read(shp: Path, encoding: str, declared: str | None, messages: list[str], token: CancelToken) -> _Parsed:
    """The features read with `encoding`. The three files are opened here, so a refused file can be deleted at
    once. Text that does not decode raises `_Undecodable`."""
    pyshp = _pyshp()
    with ExitStack() as stack:
        shp_file = stack.enter_context(shp.open("rb"))
        shx_path = _sibling(shp, ".shx")
        shx_file = stack.enter_context(shx_path.open("rb")) if shx_path is not None else None
        dbf_path = _sibling(shp, ".dbf")
        dbf_file = stack.enter_context(dbf_path.open("rb")) if dbf_path is not None else None
        if dbf_file is None:
            raise _Refusal(
                f"'{shp.name}' has no .dbf beside it, and a shapefile needs one for its attributes"
            )
        records = _dbf_records(dbf_file, shp.name)
        shx_shapes = _shx_shapes(shx_file, shp.name) if shx_file is not None else None
        limit = records if shx_shapes is None else min(shx_shapes, records)
        if limit > context.MAX_FEATURES:  # counted from the headers, before any record is walked
            raise _Refusal(
                f"'{shp.name}' has {limit} records, more than the limit MAX_FEATURES = {context.MAX_FEATURES}"
            )
        if shx_shapes is None:
            # one shape past the records is walked, so a .shp with more shapes than records is seen (T-150 B)
            found = _walk_shp(shp_file, shp.name, limit + 1)
        else:
            _walk_shx(shp_file, shx_file, shp.name, limit)
            found = shx_shapes
        count = min(found, records)
        if shx_shapes is None and found > records:
            messages.append(
                f"the .shp holds more than {records} shape(s) and the .dbf {records} record(s): "
                f"the first {count} are read"
            )
        elif found != records:
            messages.append(
                f"the .shp holds {found} shape(s) and the .dbf {records} record(s): "
                f"the first {count} are read"
            )
        with _captured(messages, shp):
            try:
                reader = pyshp.Reader(
                    shp=shp_file,
                    shx=shx_file,
                    dbf=dbf_file,
                    encoding=encoding,
                    encodingErrors="strict",
                )
                with reader:
                    return _records(reader, shp, count, declared, messages, token)
            except (_Refusal, MemoryError, _Undecodable, Cancelled):
                raise
            except (UnicodeError, pyshp.DbfStringDataLoss):
                raise _Undecodable() from None
            except (
                Exception
            ) as exc:  # pyshp raises many types for a file it cannot read: all become one refusal
                if isinstance(exc, pyshp.dbfFileException) and "could not decode" in str(exc).lower():
                    raise _Undecodable() from None
                raise ValueError(
                    f"'{shp.name}' is not a readable shapefile: {_scrubbed(str(exc), shp)}"
                ) from None


def _parse_document(shp: Path, token: CancelToken | None = None) -> _Parsed:
    from coypu_io_gis.jobs import default_token  # deferred (ADR 0012)

    name = shp.name
    token = default_token(name) if token is None else token
    if _sibling(shp, ".dbf") is None:
        raise ValueError(f"'{name}' has no .dbf beside it, and a shapefile needs one for its attributes")
    messages: list[str] = []
    prj = _sibling(shp, ".prj")
    declared = _declared_crs(prj, name, messages) if prj is not None else None
    cpg = _sibling(shp, ".cpg")
    named = _cpg_encoding(cpg, name, messages) if cpg is not None else None
    try:
        return _read(shp, named or "utf-8", declared, list(messages), token)
    except _Undecodable:
        if named is not None:
            raise ValueError(
                f"the attribute text of '{name}' is not valid in the encoding its .cpg names"
            ) from None
    try:
        parsed = _read(shp, FALLBACK_ENCODING, declared, list(messages), token)
    except _Undecodable:
        raise ValueError(
            f"the attribute text of '{name}' is neither UTF-8 nor {FALLBACK_ENCODING}, and no .cpg names its "
            "encoding"
        ) from None
    parsed.messages.append(
        f"the attribute text is not UTF-8 and no .cpg names its encoding: it is read as {FALLBACK_ENCODING}"
    )
    return parsed


# the companions that make up a shapefile, in the fixed order of its key (T-163, round 2, item 1)
_COMPANIONS = (".shp", ".shx", ".dbf", ".prj", ".cpg")


def _parse_file(shp: Path, token: CancelToken | None = None) -> _Parsed:
    """The parsed file, keyed on content: the SHA-256 of the .shp and of each companion that is present, in
    the order of `_COMPANIONS`, so a file whose bytes change is parsed again even at the same size and mtime
    (T-163, round 2, item 1). Inside an import run the file is parsed once, though both its inspect and its
    read ask for it (T-150, F8)."""
    files = [shp, *(_sibling(shp, suffix) for suffix in _COMPANIONS[1:])]
    key = (FORMAT_ID, tuple(None if path is None else content_digest(path) for path in files))
    return parsed_once(key, lambda: _parse_document(shp, token))


class ShapefileReader:
    format_id = FORMAT_ID
    READING_VERSION = 1  # what this reader makes of a file; bump it when that changes (T-181)
    kinds = CONTEXT_KINDS
    suffixes = (".shp",)
    native_order = "EN"
    attribute_scheme = "none"

    def sniff(self, path: Path) -> bool:
        try:
            with Path(path).open("rb") as handle:
                head = handle.read(4)
        except OSError:
            return False
        return len(head) == 4 and struct.unpack(">i", head)[0] == SHP_FILE_CODE

    def companions(self, path: Path) -> tuple[Path, ...]:
        """The `.dbf`, `.shx`, `.prj` and `.cpg` beside the `.shp` that exist; the store copies them."""
        found = (_sibling(Path(path), suffix) for suffix in COMPANIONS)
        return tuple(companion for companion in found if companion is not None)

    def inspect(self, path: Path) -> InspectReport:
        from coypu_io_gis.jobs import default_token  # deferred (ADR 0012)

        token = default_token(Path(path).name)
        parsed = _parse_file(Path(path), token)
        warnings_out = tuple(parsed.messages)
        if not parsed.raws:
            warnings_out = (*warnings_out, "no feature of the file can be read")
        return InspectReport(
            format_id=FORMAT_ID,
            kind=SourceKind.BUILDINGS,
            declared_crs=parsed.declared_crs,
            extent=extent_of(parsed.raws),
            counts=parsed.counts,
            suggested=ImportSettings(horizontal_crs=parsed.declared_crs),
            licence_hint=None,
            warnings=warnings_out,
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        from coypu_io_gis.jobs import default_token  # deferred (ADR 0012)

        token = default_token(Path(path).name)
        parsed = _parse_file(Path(path), token)
        for message in parsed.messages:
            note(message)
        skipped: dict[str, int] = {}
        features = build_features(parsed.raws, transform, clip_polygon, skipped)
        for reason, count in skipped.items():
            note(f"{count} feature(s) skipped: a feature {reason}")
        return [ImportedObject(feature.key, feature_hash(feature), feature) for feature in features]
