"""`history.export_recipe` (T-231 B): the applied history written as a build recipe `coypu/build/1`, ADR 0028.

Each history entry from 1 to the cursor becomes one step with the params the journal stored, so a build of the
recipe runs the same commands at the same history positions and, with the same seed, makes the same ids (I11).

- **Variants.** An entry records the variant it was made in. Where that differs from the variant the steps
  before left active, a `variant.activate` step comes first; it makes no entry, so the positions stay aligned.
- **Ids.** An id an earlier entry created (a row whose change set has no before-image) is written as a
  reference to that step, which gets `as: s<seq>`. A step that created one id is `$s<seq>`. A step that
  created several names each by the order the step made it, `$s<seq>#<n>` (`#<n>x` for an id in hex form); the
  order comes from the seeded id source (`ids.scoped_id`), so it is found only when the app is seeded, and an
  id it cannot name stays literal and is counted. A variant's copy of an earlier row is `$variant/$row`, and
  the Base variant, which no entry makes, is `$base`.
- **Files.** The file an import read is written beside the recipe from what the project keeps of it, under
  `files/<sha256>.<ext>`, and its `path` becomes `{file: ...}`: a LandXML import's text from the kept engine
  sources, another import's files from its source's bodies. A definition a command took as text is written the
  same way. An import whose file the project does not keep refuses the export (`recipe.file_unavailable`).
- **Refusals.** An untracked entry (one no command made, T-166 B1) refuses the export
  (`recipe.untracked_entry`).

The steps are written one per line, their params as JSON, which is YAML 1.2 flow and keeps every float exact.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Final

import msgspec

from coypu_document import design_tables, history, migrations, recorder
from coypu_document import engine_sources as kept_sources
from coypu_document.recorder import Change
from coypu_kernel import ids
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol.messages import ErrorCode
from coypu_protocol.messages_interop import HistoryExportRecipeParams, HistoryExportRecipeResult
from coypu_server import commands, handlers
from coypu_server.id_scope import REQUEST_PARAMS, scope_params
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.recipes.schema import BASE_SYMBOL, COPY_SEPARATOR, SCHEMA_ID, TEXT_PARAMETER
from coypu_server.session import Session

FILES_FOLDER: Final = "files"
SUFFIXES: Final = (".yaml", ".yml")
SYMBOL_PREFIX: Final = "s"
MINT_SEARCH_LIMIT: Final = 200_000
"""How many ids of one step are searched for the order of an id it made (`$s<seq>#<n>`)."""

_REFERENCEABLE: Final = frozenset(
    {recorder.ENTITY, recorder.SOURCE, recorder.VARIANT, recorder.STAGE, recorder.WBS}
)
"""The row groups whose key is an id a later command can name."""
_DEFINITION_TEXT: Final = re.compile(r"^schema:[ \t]*coypu/", re.MULTILINE)
_FILE_IMPORTS: Final = frozenset(commands.RECORDED_METHODS - {"source.remove"})
_LANDXML_IMPORT: Final = "import.landxml"
_FILE_NOT_KEPT: Final = frozenset({"material.import", "timetable.import"})  # the project keeps what they read
_VARIANT_CREATE: Final = "variant.create"


class BlobReader:
    """Reads the bytes an entry's after-image names: an array by its blob key, a file body by its digest."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def blob(self, key: str) -> bytes | None:
        row = self._conn.execute("SELECT data FROM blob WHERE id = ?", (key,)).fetchone()
        return None if row is None else bytes(row[0])

    def body(self, digest: str) -> bytes | None:
        row = self._conn.execute("SELECT data FROM file_body WHERE sha256 = ?", (digest,)).fetchone()
        return None if row is None else bytes(row[0])


@dataclass(frozen=True)
class Header:
    name: str
    crs: str
    base_point: tuple[float, float, float] | None  # None: `auto`


@dataclass
class _Creation:
    """The ids one entry created, and how its seeded ids were keyed, to find the order it made each in."""

    seq: int
    method: str
    scope: dict[str, Any]
    made: tuple[str, ...]
    variants: tuple[str, ...] = ()  # the variants it created, whose design rows are copies
    used: bool = False
    _order: dict[str, tuple[int, bool]] = field(default_factory=dict)
    _searched: int = 0

    def named(self) -> str | None:
        """The id `$s<seq>` names: the one id the entry made, or the variant a `variant.create` made (its
        reply's id)."""
        if len(self.made) == 1:
            return self.made[0]
        if self.method == _VARIANT_CREATE and len(self.variants) == 1:
            return self.variants[0]
        return None

    def order_of(self, ident: str, source: ids.SeededIdSource) -> tuple[int, bool] | None:
        """The index of `ident` among the ids this entry's command made, and whether it is in hex form; None
        when it is not among the first `MINT_SEARCH_LIMIT`."""
        while ident not in self._order and self._searched < MINT_SEARCH_LIMIT:
            made = ids.scoped_id(source, self.seq - 1, self.method, self.scope, self._searched)
            self._order.setdefault(str(made), (self._searched, False))
            self._order.setdefault(made.hex, (self._searched, True))
            self._searched += 1
        return self._order.get(ident)


@dataclass
class _Step:
    method: str
    params: dict[str, Any]
    seq: int | None  # the entry the step repeats; None for a variant's activation


@dataclass(frozen=True)
class Exported:
    text: str
    files: dict[str, bytes]  # path relative to the recipe's folder -> bytes
    entries: int
    steps: int
    literal_ids: int


def _is_id(text: str) -> bool:
    try:
        uuid.UUID(text)
    except ValueError:
        return False
    return len(text) in (32, 36)


def _method_params(entry: history.Entry) -> tuple[str, dict[str, Any]]:
    """The method and the params of an entry. A group's entry (an import of several parts, one method) holds a
    list of its parts' params, the request's own last."""
    params = json.loads(entry.params or "{}")
    if isinstance(params, list):
        params = json.loads(params[-1]) if params else {}
    method = entry.command.split(",")[-1]
    return method, dict(params)


def _created_keys(changes: Iterable[Change]) -> list[tuple[str, str]]:
    keys = (change.key for change in changes if not change.before and change.after)
    return [(group, ident) for group, ident in keys if group in _REFERENCEABLE and _is_id(ident)]


def _created(changes: Iterable[Change]) -> tuple[str, ...]:
    """The ids an entry created: the keys of the rows its change set adds (no before-image)."""
    return tuple(ident for _group, ident in _created_keys(changes))


def _image_value(change: Change, table: str, column: str) -> Any:
    for image_table, columns, values in change.after:
        if image_table == table and column in columns:
            return values[columns.index(column)]
    return None


class _Files:
    """The files written beside the recipe, by their relative path."""

    def __init__(self) -> None:
        self.written: dict[str, bytes] = {}

    def add(self, data: bytes, suffix: str, name: str | None = None) -> str:
        digest = hashlib.sha256(data).hexdigest()
        if name is None:
            relative = f"{FILES_FOLDER}/{digest}{suffix}"
        else:
            relative = f"{FILES_FOLDER}/{digest}/{PurePosixPath(name).name}"
        self.written[relative] = data
        return relative


def _landxml_file(
    entry: history.Entry, changes: tuple[Change, ...], reader: BlobReader, files: _Files
) -> str:
    """The LandXML text an import read, from the engine sources its change kept for its alignments."""
    kept = next((c for c in changes if c.key == (recorder.ENTITY, kept_sources.ROW_ID)), None)
    data = None if kept is None else _image_value(kept, "entity", "data")
    texts = {} if data is None else json.loads(data).get("texts", {})
    for alignment in _created(changes):
        blob = (texts.get(alignment) or {}).get("text")
        key = blob.get("$blob") if isinstance(blob, dict) else None
        body = None if not isinstance(key, str) else reader.blob(key)
        if body is not None:
            return files.add(body, ".xml")
    raise keyed(MESSAGES, "recipe.file_unavailable", seq=entry.seq, method=_LANDXML_IMPORT)


def _source_file(
    entry: history.Entry, method: str, changes: tuple[Change, ...], reader: BlobReader, files: _Files
) -> str:
    """The file an import of a source read, from the bodies its source keeps: the main file, and its
    companions beside it under their own names, so the reader finds them."""
    rows: list[tuple[int, str, str, int | None]] = []
    for change in changes:
        if change.key[0] != recorder.SOURCE_FILES:
            continue
        for table, columns, values in change.after:
            if table == "source_file":
                row = dict(zip(columns, values, strict=True))
                rows.append((int(row["ordinal"]), str(row["name"]), str(row["body"]), row["companion_of"]))
    rows.sort()
    bodies = [(name, reader.body(body)) for _ordinal, name, body, _companion in rows]
    if not bodies or any(data is None for _name, data in bodies):
        raise keyed(MESSAGES, "recipe.file_unavailable", seq=entry.seq, method=method)
    main_name, main_data = bodies[0]
    assert main_data is not None
    if len(bodies) == 1:
        return files.add(main_data, PurePosixPath(main_name).suffix.lower())
    folder_digest = hashlib.sha256(main_data).hexdigest()
    for name, data in bodies:
        assert data is not None
        files.written[f"{FILES_FOLDER}/{folder_digest}/{PurePosixPath(name).name}"] = data
    return f"{FILES_FOLDER}/{folder_digest}/{PurePosixPath(main_name).name}"


def _with_files(
    entry: history.Entry,
    method: str,
    params: dict[str, Any],
    changes: tuple[Change, ...],
    reader: BlobReader,
    files: _Files,
) -> dict[str, Any]:
    """The params with the files an import read and the definitions taken as text written beside the
    recipe."""
    result = dict(params)
    if method == _LANDXML_IMPORT:
        result["path"] = {"file": _landxml_file(entry, changes, reader, files)}
    elif method in _FILE_IMPORTS:
        result["path"] = {"file": _source_file(entry, method, changes, reader, files)}
    elif method in _FILE_NOT_KEPT:
        raise keyed(MESSAGES, "recipe.file_unavailable", seq=entry.seq, method=method)
    for name, value in params.items():
        if TEXT_PARAMETER.search(name) and isinstance(value, str) and _DEFINITION_TEXT.search(value):
            result[name] = {"file": files.add(value.encode("utf-8"), ".yaml")}
    return result


class _Ids:
    """The ids the entries created, and the references that name them in a later step."""

    def __init__(self, source: ids.IdSource, base_variant: str) -> None:
        self.source = source if isinstance(source, ids.SeededIdSource) else None
        self.base_variant = base_variant
        self.creations: dict[int, _Creation] = {}
        self.maker: dict[str, int] = {}
        self.literal: set[str] = set()
        self._copies: dict[str, dict[str, str]] = {}  # variant -> {copy id: the row it copies}

    def add(self, creation: _Creation) -> None:
        self.creations[creation.seq] = creation
        for ident in creation.made:
            self.maker[ident] = creation.seq

    def reference(self, ident: str) -> str:
        if ident == self.base_variant:
            return f"${BASE_SYMBOL}"
        seq = self.maker.get(ident)
        if seq is None:
            return ident
        creation = self.creations[seq]
        symbol = f"${SYMBOL_PREFIX}{seq}"
        if ident == creation.named():
            creation.used = True
            return symbol
        copy = self._copy_reference(creation, ident)
        if copy is not None:
            return copy
        found = None if self.source is None else creation.order_of(ident, self.source)
        if found is None:
            self.literal.add(ident)
            return ident
        creation.used = True
        index, hex_form = found
        return f"{symbol}#{index}{'x' if hex_form else ''}"

    def _copy_reference(self, creation: _Creation, ident: str) -> str | None:
        """`$variant/$row` for the copy, in a variant the entry made, of a row an earlier entry made: the
        copy's id is derived from the two (`design_tables.copy_id`), so it is named by them."""
        for variant in creation.variants:
            copies = self._copies.get(variant)
            if copies is None:
                earlier = (row for row, seq in self.maker.items() if seq < creation.seq)
                copies = {design_tables.copy_id(variant, row): row for row in earlier}
                self._copies[variant] = copies
            row = copies.get(ident)
            if row is None:
                continue
            parts = (self.reference(variant), self.reference(row))
            if all(part.startswith("$") for part in parts):
                return COPY_SEPARATOR.join(parts)
        return None

    def replace(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.reference(value)
        if isinstance(value, dict):
            if set(value) == {"file"}:
                return value
            return {key: self.replace(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.replace(item) for item in value]
        return value


def build_recipe(
    entries: Iterable[history.Entry],
    cursor: int,
    header: Header,
    base_variant: str,
    reader: BlobReader,
    source: ids.IdSource,
) -> Exported:
    """The recipe of the entries 1 to `cursor`, and the files it names. Raises a keyed `MessageError` for an
    untracked entry and for an import whose file the project does not keep."""
    applied = [entry for entry in entries if entry.seq <= cursor]
    for entry in applied:
        if entry.untracked:
            raise keyed(MESSAGES, "recipe.untracked_entry", seq=entry.seq)
    known = _Ids(source, base_variant)
    files = _Files()
    steps: list[_Step] = []
    active = base_variant
    for entry in applied:
        method, stored = _method_params(entry)
        changes = recorder.decode(entry.change_set)
        if entry.variant_id is not None and entry.variant_id != active:
            steps.append(_Step("variant.activate", {"id": known.replace(entry.variant_id)}, None))
            active = entry.variant_id
        params = {key: value for key, value in stored.items() if key not in REQUEST_PARAMS}
        params = known.replace(_with_files(entry, method, params, changes, reader, files))
        steps.append(_Step(method, params, entry.seq))
        keys = _created_keys(changes)
        variants = tuple(ident for group, ident in keys if group == recorder.VARIANT)
        made = tuple(ident for _group, ident in keys)
        known.add(_Creation(entry.seq, method, scope_params(method, stored), made, variants))
    symbols = {seq for seq, creation in known.creations.items() if creation.used}
    text = _text(header, steps, symbols, len(applied))
    return Exported(
        text=text,
        files=files.written,
        entries=len(applied),
        steps=len(steps),
        literal_ids=len(known.literal),
    )


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def _text(header: Header, steps: list[_Step], symbols: set[int], entries: int) -> str:
    lines = [
        f"# The applied history of {_json(header.name)}, entries 1 to {entries} (history.export_recipe).",
        f"schema: {SCHEMA_ID}",
        "project:",
        f"  name: {_json(header.name)}",
        f"  crs: {_json(header.crs)}",
        f"  base_point: {'auto' if header.base_point is None else _json(list(header.base_point))}",
        "steps:" if steps else "steps: []",
    ]
    for step in steps:
        lines.append(f"  - {step.method}: {_json(step.params)}")
        if step.seq is not None and step.seq in symbols:
            lines.append(f"    as: {SYMBOL_PREFIX}{step.seq}")
    return "\n".join(lines) + "\n"


def _place(text: str | None) -> tuple[float, float, float] | None:
    if not text:
        return None
    value = json.loads(text)
    return (float(value["easting"]), float(value["northing"]), float(value["height"]))


def header_of(conn: sqlite3.Connection, entries: Iterable[history.Entry]) -> Header:
    """The recipe's project: the name, and the coordinate system and base point the project had before its
    first entry (a later import may set them, and the build's import sets them again)."""
    name, crs, base = conn.execute("SELECT name, crs, base_point FROM project").fetchone()
    for entry in entries:
        if entry.untracked:
            continue
        place = next(
            (c for c in recorder.decode(entry.change_set) if c.key[0] == recorder.PROJECT and c.before), None
        )
        if place is not None:
            _table, columns, values = place.before[0]
            first = dict(zip(columns, values, strict=True))
            crs = first.get("crs") or crs
            base = first.get("base_point")
            break
    if not crs:
        raise keyed(MESSAGES, "recipe.no_crs")
    return Header(name=str(name), crs=str(crs), base_point=_place(base))


def write(target: Path, exported: Exported) -> None:
    """Writes the files beside the recipe, then the recipe, each beside its target and renamed into place, so
    a failure leaves no half-written file."""
    folder = target.parent
    for relative, data in exported.files.items():
        _replace(folder / relative, data)
    _replace(target, exported.text.encode("utf-8"))


def _replace(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _target(raw: str, overwrite: bool) -> Path:
    path = handlers._checked_output_path(raw)
    if path.suffix.lower() not in SUFFIXES:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "recipe.export_suffix", path=raw))
    if path.exists() and not overwrite:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "recipe.export_exists", path=raw))
    return path


def export(
    conn_of: Callable[[], sqlite3.Connection],
    target: Path,
    cursor: int,
    base_variant: str,
    source: ids.IdSource,
) -> Exported:
    """Blocking, on a worker thread: reads the working copy's journal, builds the recipe and writes it."""
    conn = conn_of()
    try:
        entries = history.entries(conn)
        applied = [entry for entry in entries if entry.seq <= cursor]
        exported = build_recipe(
            applied, cursor, header_of(conn, applied), base_variant, BlobReader(conn), source
        )
    finally:
        conn.close()
    try:
        write(target, exported)
    except OSError as exc:
        raise keyed(MESSAGES, "recipe.cannot_write", path=str(target), reason=str(exc)) from None
    return exported


async def handle_history_export_recipe(
    session: Session, params: dict[str, Any] | None
) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, HistoryExportRecipeParams)
    target = _target(req.path, req.overwrite)
    working = handlers._require_working(project)
    base_variant = migrations.base_variant_id(project.project_id)
    source = ids.active_source()
    try:
        exported = await handlers._offload(
            session, export, working.connect, target, project.history_cursor, base_variant, source
        )
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    result = HistoryExportRecipeResult(
        path=str(target),
        entries=exported.entries,
        steps=exported.steps,
        files=tuple(sorted(exported.files)),
        literal_ids=exported.literal_ids,
    )
    return msgspec.to_builtins(result), {}
