"""Imported 3D models (T-192, ADR 0022 §2): the work of `model.import`, the `model.make_item` command, and the
mesh blobs `object.mesh` serves.

A model is read in the killable worker (`coypu_io_gis.jobs.run_job`, T-163) by `coypu_io_model.job`, which
returns its mesh blob. The parent checks the blob in full before it keeps it. The blob is stored once, by its
SHA-256, as a `blob` row `model:<sha256>` of the working copy; a `definition` row of the kind `model` names it
with its licence and attribution (canonical JSON), so the blob is kept by the save's sweep, recorded in the
history as one entry, and read back when the project reopens. Importing the same file twice with the same
licence and attribution gives the same rows, so nothing new is stored.

`model.make_item` writes an `item/1` text whose geometry is the model, and keeps it as `catalogue.import`
does.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_design.placement.item import ANCHORINGS, HEIGHT_REFS, ITEM_KINDS, MODES
from coypu_document.definitions import DefinitionRecord, record_of
from coypu_document.placement_rows import MODEL_KIND, canonical
from coypu_document.working_copy import WorkingCopy
from coypu_io_gis.sources.registry import ReaderFailure
from coypu_io_model import errors as model_errors
from coypu_io_model import ifc_elements, mesh_blob
from coypu_io_model.errors import ModelError
from coypu_io_model.job import format_of
from coypu_io_model.mesh_blob import MeshBlob
from coypu_kernel.cancel import PARSE_DEADLINE_S
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_commands
from coypu_server.commands import CommandOutcome, command
from coypu_server.errors import ProtocolError
from coypu_server.placement_cache import ModelLoader
from coypu_server.session import ProjectState, Session

MODEL_IMPORT_TARGET: Final = "coypu_io_model.job:import_blob"
BLOB_PREFIX: Final = "model:"
BLOB_DTYPE: Final = "coypu.mesh/1"
MODEL_SCHEMA: Final = "coypu/model/1"
MANIFEST_MEDIA_TYPE: Final = "application/json"
MANIFEST_VERSION: Final = "1"
MAX_LICENCE: Final = 80  # the item schema's caps (`coypu/item/1`)
MAX_ATTRIBUTION: Final = 400
_NAME_CHARACTERS: Final = re.compile(r"[^a-z0-9_]+")


def blob_id(sha256: str) -> str:
    return BLOB_PREFIX + sha256


def refusal(exc: ModelError) -> ProtocolError:
    code = ErrorCode.NOT_FOUND if exc.key == model_errors.NOT_FOUND else ErrorCode.BAD_PARAMS
    return ProtocolError(code, exc.message, key=exc.key, args=exc.args_map)


def credit(licence: str, attribution: str) -> tuple[str, str]:
    """The licence and the attribution, both required (D46)."""
    licence, attribution = licence.strip(), attribution.strip()
    if not licence:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, "a model needs its licence", key=model_errors.LICENCE_REQUIRED
        )
    if not attribution:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, "a model needs its attribution", key=model_errors.ATTRIBUTION_REQUIRED
        )
    if len(licence) > MAX_LICENCE or len(attribution) > MAX_ATTRIBUTION:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"a licence has at most {MAX_LICENCE} characters and an attribution {MAX_ATTRIBUTION}",
            key=model_errors.CREDIT_TOO_LONG,
            args={"licence_limit": MAX_LICENCE, "attribution_limit": MAX_ATTRIBUTION},
        )
    return licence, attribution


def model_path(text: str) -> Path:
    """The model's file: an absolute path to a file of a format the import reads."""
    path = Path(text)
    if not path.is_absolute():
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, "the model's path must be absolute", key=model_errors.NOT_FOUND
        )
    if not path.is_file():
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            f"no such file: '{path.name}'",
            key=model_errors.NOT_FOUND,
            args={"name": path.name},
        )
    try:
        format_of(path)
    except ModelError as exc:
        raise refusal(exc) from None
    return path


def model_name(path: Path) -> str:
    """A model's name from its file's stem, in the names' alphabet (`^[a-z_][a-z0-9_]{0,63}$`)."""
    name = _NAME_CHARACTERS.sub("_", path.stem.lower()).strip("_") or "model"
    if name[0].isdigit():
        name = "_" + name
    return name[:64]


def parse_in_worker(path: Path, req: wire.ModelImportParams) -> bytes:
    """Blocking: the model's mesh blob, read in a child process under the current job's token. A refusal of
    the reader keeps its key; a child that fails or ends without a result is `model.worker_failed`."""
    args = (str(path), req.up_axis, req.unit, req.ifc_guid, tuple(req.ifc_classes))
    try:
        from coypu_io_gis import jobs  # deferred: numpy costs about a second at start-up (ADR 0012)

        result = jobs.run_job(MODEL_IMPORT_TARGET, args, PARSE_DEADLINE_S, path.name)
    except ReaderFailure as exc:
        raise ProtocolError(
            ErrorCode.INTERNAL,
            f"the import of '{path.name}' failed in its worker: {exc}",
            key=model_errors.WORKER_FAILED,
            args={"name": path.name},
        ) from exc
    except ValueError as exc:
        refused = model_errors.refusal_of(str(exc))
        if refused is not None:
            raise refusal(refused) from exc
        raise ProtocolError(
            ErrorCode.BAD_PARAMS, str(exc), key=model_errors.READ_FAILED, args={"name": path.name}
        ) from exc
    if not isinstance(result, bytes):
        raise ProtocolError(
            ErrorCode.INTERNAL,
            f"the import of '{path.name}' returned no mesh blob",
            key=model_errors.WORKER_FAILED,
            args={"name": path.name},
        )
    return result


def checked(data: bytes) -> MeshBlob:
    """The blob a worker returned, every part checked."""
    try:
        return mesh_blob.decode(data)
    except ModelError as exc:
        raise ProtocolError(
            ErrorCode.INTERNAL,
            f"the worker returned a mesh blob that is not valid: {exc.message}",
            key=exc.key,
        ) from None


def manifest(blob: MeshBlob, name: str, licence: str, attribution: str) -> DefinitionRecord:
    """The `definition` row that names a model's blob: canonical JSON, so the same model with the same credit
    is the same row."""
    low, high = blob.bounds
    text = canonical(
        {
            "schema": MODEL_SCHEMA,
            "blob": blob_id(blob.sha256),
            "sha256": blob.sha256,
            "triangles": blob.triangle_count,
            "vertices": blob.vertex_count,
            "bounds": [list(low), list(high)],
            "materials": [{"name": m.name, "rgba": list(m.rgba)} for m in blob.materials],
            "licence": licence,
            "attribution": attribution,
        }
    )
    return record_of(MODEL_KIND, name, MANIFEST_VERSION, text, media_type=MANIFEST_MEDIA_TYPE)


def manifest_value(record: DefinitionRecord) -> dict[str, Any] | None:
    try:
        value = json.loads(record.text)
    except ValueError:
        return None
    if (
        not isinstance(value, dict)
        or value.get("schema") != MODEL_SCHEMA
        or not isinstance(value.get("sha256"), str)
    ):
        return None
    return value


def models_of(project: ProjectState) -> dict[str, DefinitionRecord]:
    """The project's imported models by their blob's SHA-256 (the first manifest by digest when the same
    model was imported with another credit)."""
    found: dict[str, DefinitionRecord] = {}
    for _sha, record in sorted(project.definitions.items()):
        if record.kind != MODEL_KIND:
            continue
        value = manifest_value(record)
        if value is not None:
            found.setdefault(value["sha256"], record)
    return found


def write_blob(working: WorkingCopy, blob: MeshBlob) -> None:
    """Blocking: the blob's row in the working copy, written once by its content in its own transaction. A
    command that then fails leaves a row nothing names, which the next save sweeps."""
    conn = working.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(
                "INSERT OR IGNORE INTO blob (id, dtype, shape, data) VALUES (?, ?, ?, ?)",
                (blob_id(blob.sha256), BLOB_DTYPE, json.dumps([len(blob.data)]), blob.data),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def read_blob(working: WorkingCopy, sha256: str) -> MeshBlob | None:
    """The blob of `sha256` as the working copy holds it; None when it holds none, or bytes that are not that
    blob."""
    conn: sqlite3.Connection = working.connect()
    try:
        row = conn.execute("SELECT dtype, data FROM blob WHERE id = ?", (blob_id(sha256),)).fetchone()
    finally:
        conn.close()
    if row is None or row[0] != BLOB_DTYPE or not isinstance(row[1], bytes):
        return None
    data = bytes(row[1])
    if hashlib.sha256(data).hexdigest() != sha256:
        return None
    try:
        return mesh_blob.decode(data)
    except ModelError:
        return None


def loader(project: ProjectState) -> ModelLoader:
    """The blobs `object.mesh` serves: the cache's, else the working copy's."""

    def load(sha256: str) -> MeshBlob:
        def read() -> MeshBlob:
            blob = None if project.working is None else read_blob(project.working, sha256)
            if blob is None:
                raise ProtocolError(
                    ErrorCode.NOT_FOUND,
                    f"the project does not hold the model '{sha256}'",
                    key=model_errors.MISSING_BLOB,
                    args={"sha256": sha256},
                )
            return blob

        return project.placement.model(sha256, read)

    return load


def import_result(blob: MeshBlob, record: DefinitionRecord, stored: bool, revision: int, kind: str) -> dict:
    low, high = blob.bounds
    elements = ifc_elements.element_names(blob.materials) if kind == "ifc" else ()
    result = wire.ModelImportResult(
        sha256=blob.sha256,
        name=record.name,
        triangle_count=blob.triangle_count,
        vertex_count=blob.vertex_count,
        bounds_min=low,
        bounds_max=high,
        materials=tuple(wire.ModelMaterialDTO(m.name, m.rgba) for m in blob.materials),
        stored=stored,
        revision=revision,
        elements=tuple(wire.ModelElementDTO(guid, ifc_class) for guid, ifc_class in elements),
    )
    return msgspec.to_builtins(result)


# --- model.make_item ----------------------------------------------------------------------------------------


def _scalar(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def item_text(req: wire.ModelMakeItemParams, licence: str, attribution: str) -> str:
    """The `item/1` text of a model: every value written as a quoted scalar, so no value can add a key."""
    modes = req.modes or MODES
    lines = [
        "schema: coypu/item/1",
        f"name: {_scalar(req.name)}",
        f"kind: {_scalar(req.kind)}",
        f"modes: [{', '.join(_scalar(mode) for mode in modes)}]",
        "geometry:",
        "  - model:",
        f"      sha256: {_scalar(req.model)}",
        f"anchoring: {_scalar(req.anchoring)}",
        f"height_ref: {_scalar(req.height_ref)}",
        f"follows: {_scalar(req.follows)}",
        f"licence: {_scalar(licence)}",
        f"attribution: {_scalar(attribution)}",
    ]
    return "\n".join(lines) + "\n"


def _choice(value: str, allowed: tuple[str, ...], what: str) -> None:
    if value not in allowed:
        raise ProtocolError(
            ErrorCode.BAD_PARAMS,
            f"the item's {what} must be one of {', '.join(allowed)}, got '{value}'",
            key=model_errors.ITEM_FIELD,
            args={"field": what, "value": value[:64]},
        )


@command("model.make_item", wire.ModelMakeItemParams, lambda req: f"Make the item {req.name} of a model")
def _make_item(session: Session, project: ProjectState, req: wire.ModelMakeItemParams) -> CommandOutcome:
    licence, attribution = credit(req.licence, req.attribution)
    if req.model not in models_of(project):
        raise ProtocolError(
            ErrorCode.NOT_FOUND,
            f"the project holds no imported model '{req.model}'",
            key=model_errors.UNKNOWN_MODEL,
            args={"sha256": req.model[:64]},
        )
    _choice(req.kind, ITEM_KINDS, "kind")
    _choice(req.anchoring, ANCHORINGS, "anchoring")
    _choice(req.height_ref, HEIGHT_REFS, "height_ref")
    for mode in req.modes:
        _choice(mode, MODES, "mode")
    return placement_commands.import_text(session, project, item_text(req, licence, attribution))
