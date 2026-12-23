"""The materials with textures as the project holds them (T-278), and the reads `material.list`,
`material.inspect` and `material.image`.

A material is a `definition` row of the kind `material`, whose canonical text names its images as
`texture:<sha256>`. Each image is a `blob` row of that id with the bytes the user's file had, its media type
as the dtype; Save's sweep keeps a blob while a definition or a history entry names it. The file's path is
never kept.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.materials import (
    KIND,
    ROLES,
    SURFACE_NAMES,
    ImageInfo,
    Material,
    MaterialDefinitionError,
    image_ref,
    inspect_image,
    load_material,
    role_of_name,
)
from coypu_design.materials.images import MAX_BYTES, SUFFIXES
from coypu_design.materials.schema import MAX_NAME_CHARS
from coypu_document import placement_rows
from coypu_document import settings as project_settings
from coypu_document.definitions import DefinitionRecord
from coypu_document.placement_rows import OBJECT_KIND
from coypu_document.working_copy import WorkingCopy
from coypu_kernel.messages import MessageError, keyed
from coypu_params.errors import DefinitionError
from coypu_protocol import messages_materials as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]

PART_BYTES: Final = 8 * 1024 * 1024
"""A reply frame holds at most 15 MiB, so a larger image comes in parts."""
MAX_MATERIALS: Final = 256


def refuse(status: ErrorCode, key: str, /, **args: Any) -> ProtocolError:
    """A refusal of the server's keyed sentences (`coypu_server.message_keys`)."""
    return refusal(status, keyed(MESSAGES, key, **args))


def of_definition(exc: DefinitionError) -> ProtocolError:
    """The wire refusal of a material that does not load."""
    if isinstance(exc, MaterialDefinitionError):
        return ProtocolError(ErrorCode.BAD_PARAMS, str(exc), key=exc.key, args=exc.message_args)
    return refuse(ErrorCode.BAD_PARAMS, "material.value", reason=exc.message)


# --- the project's materials --------------------------------------------------------------------------------


@lru_cache(maxsize=1024)
def loaded(text: str) -> Material:
    """The material a stored text holds. Materials are frozen, so one is shared."""
    return load_material(text)


def materials_of(project: ProjectState) -> dict[str, tuple[DefinitionRecord, Material]]:
    """The project's materials by their definition's SHA-256, in the order of their names."""
    rows = [record for record in project.definitions.values() if record.kind == KIND]
    rows.sort(key=lambda record: (record.name.casefold(), record.sha256))
    return {record.sha256: (record, loaded(record.text)) for record in rows}


def material_of(project: ProjectState, sha256: str) -> tuple[DefinitionRecord, Material]:
    record = project.definitions.get(sha256)
    if record is None or record.kind != KIND:
        raise refuse(ErrorCode.NOT_FOUND, "material.unknown", sha256=sha256[:64])
    return record, loaded(record.text)


def objects_with(project: ProjectState) -> Iterator[tuple[Any, placement_rows.ObjectRecord]]:
    """The object rows of every variant that hold a material of their own."""
    for row in list(project.design.values()):
        if row.kind == OBJECT_KIND and '"materials"' in row.data:
            record = placement_rows.object_of(row.data)
            if record.materials:
                yield row, record


# --- the images ---------------------------------------------------------------------------------------------


def write_images(working: WorkingCopy, images: Iterable[tuple[bytes, ImageInfo]]) -> None:
    """Blocking: the rows of the images in the working copy, each once by its content, in a transaction of
    their own. A command that then fails leaves rows nothing names, which the next save sweeps."""
    listed = list(images)
    if not listed:
        return
    conn = working.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            for data, info in listed:
                shape = json.dumps([info.height, info.width, len(data)])
                conn.execute(
                    "INSERT OR IGNORE INTO blob (id, dtype, shape, data) VALUES (?, ?, ?, ?)",
                    (image_ref(sha_of(data)), info.media_type, shape, data),
                )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def image_rows(working: WorkingCopy, shas: Iterable[str]) -> dict[str, tuple[ImageInfo, int]]:
    """The type, the dimensions and the length of the images of `shas` the working copy holds."""
    found: dict[str, tuple[ImageInfo, int]] = {}
    conn = working.connect()
    try:
        for sha in set(shas):
            row = conn.execute("SELECT dtype, shape FROM blob WHERE id = ?", (image_ref(sha),)).fetchone()
            if row is not None:
                height, width, length = json.loads(row[1])
                found[sha] = ImageInfo(str(row[0]), int(width), int(height)), int(length)
    finally:
        conn.close()
    return found


def read_image(working: WorkingCopy, sha256: str) -> tuple[bytes, ImageInfo] | None:
    """The bytes of the image `sha256` and what they are; None when the working copy does not hold them."""
    conn = working.connect()
    try:
        row = conn.execute(
            "SELECT dtype, shape, data FROM blob WHERE id = ?", (image_ref(sha256),)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    height, width, _length = json.loads(row[1])
    return bytes(row[2]), ImageInfo(str(row[0]), int(width), int(height))


def sha_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class FoundImage:
    role: str
    file: str
    data: bytes
    info: ImageInfo


@dataclass(frozen=True)
class FoundSet:
    name: str
    images: tuple[FoundImage, ...]  # in the order of `ROLES`
    ignored: tuple[str, ...]


def _read(path: Path) -> FoundImage:
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_BYTES + 1)
    except OSError as exc:
        raise refuse(
            ErrorCode.BAD_PARAMS, "material.cannot_read", name=path.name, reason=str(exc.strerror)
        ) from None
    try:
        info = inspect_image(data, path.name)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    return FoundImage(role_of_name(path.stem)[1] or "colour", path.name, data, info)


def _files_of(folder: Path) -> tuple[dict[str, Path], list[str]]:
    """The folder's own images by role, and the names of those whose names give none."""
    try:
        files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES)
    except OSError as exc:
        raise refuse(
            ErrorCode.BAD_PARAMS, "material.cannot_read", name=folder.name, reason=str(exc.strerror)
        ) from None
    if not files:
        raise refuse(ErrorCode.BAD_PARAMS, "material.no_images", name=folder.name)
    if len(files) == 1:
        return {role_of_name(files[0].stem)[1] or "colour": files[0]}, []
    roles: dict[str, Path] = {}
    ignored: list[str] = []
    for file in files:
        role = role_of_name(file.stem)[1]
        if role is None:
            ignored.append(file.name)
        elif role in roles:
            raise refuse(
                ErrorCode.BAD_PARAMS,
                "material.two_for_role",
                name=folder.name,
                role=role,
                first=roles[role].name,
                second=file.name,
            )
        else:
            roles[role] = file
    if not roles:
        raise refuse(ErrorCode.BAD_PARAMS, "material.no_role", name=folder.name)
    return roles, ignored


def _title(stem: str, folder: Path) -> str:
    """A material's name from its images' names, `red_brick_color` giving `red brick`."""
    base = role_of_name(stem)[0] or folder.name
    return " ".join(base.replace("_", " ").split())[:MAX_NAME_CHARS] or "material"


def read_set(text: str) -> FoundSet:
    """Blocking: the images at the absolute path `text`, a file or a folder, each checked."""
    path = Path(text)
    if not path.is_absolute():
        raise refuse(ErrorCode.BAD_PARAMS, "material.path_not_absolute", path=text)
    if path.is_dir():
        roles, ignored = _files_of(path)
    elif path.is_file():
        roles, ignored = {role_of_name(path.stem)[1] or "colour": path}, []
    else:
        raise refuse(ErrorCode.NOT_FOUND, "material.no_file", name=path.name)
    images = tuple(_read(roles[role]) for role in ROLES if role in roles)
    first = next(roles[role] for role in ROLES if role in roles)
    return FoundSet(_title(first.stem, first.parent), images, tuple(ignored))


# --- the reads ----------------------------------------------------------------------------------------------


def material_dto(
    record: DefinitionRecord,
    material: Material,
    images: Mapping[str, tuple[ImageInfo, int]],
    names: Iterable[str],
    objects: int,
) -> wire.MaterialDTO:
    listed = []
    for role in ROLES:
        sha = material.image_sha(role)
        held = None if sha is None else images.get(sha)
        if sha is not None and held is not None:
            info, length = held
            listed.append(wire.MaterialImageDTO(role, sha, info.media_type, info.width, info.height, length))
    return wire.MaterialDTO(
        sha256=record.sha256,
        name=material.name,
        base_colour=material.base_colour,
        roughness=material.roughness,
        metallic=material.metallic,
        opacity=material.opacity,
        glow=material.glow,
        size_m=material.size_m,
        mapping=material.mapping,
        licence=material.licence,
        source=material.source,
        images=tuple(listed),
        names=tuple(names),
        objects=objects,
    )


def handle_material_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    held = materials_of(project)
    overrides = project_settings.materials_map(project.settings)
    shas = {sha for _r, m in held.values() for role in ROLES if (sha := m.image_sha(role)) is not None}
    images = image_rows(project.working, shas) if shas and project.working is not None else {}
    objects = Counter(
        sha for _row, record in objects_with(project) for sha in {sha for _name, sha in record.materials}
    )
    listed = tuple(
        material_dto(
            record,
            material,
            images,
            sorted(name for name, used in overrides.items() if used == sha),
            objects.get(sha, 0),
        )
        for sha, (record, material) in held.items()
    )
    return (
        msgspec.to_builtins(wire.MaterialListResult(listed, overrides, SURFACE_NAMES, project.revision)),
        {},
    )


def handle_material_inspect(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    handlers._require_project(session)
    req = handlers._convert(params, wire.MaterialInspectParams)
    found = read_set(req.path)
    images = tuple(
        wire.MaterialFileDTO(
            item.role, item.file, item.info.media_type, item.info.width, item.info.height, len(item.data)
        )
        for item in found.images
    )
    return msgspec.to_builtins(wire.MaterialInspectResult(found.name, images, found.ignored)), {}


def handle_material_image(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.MaterialImageParams)
    named = any(
        material.image_sha(role) == req.sha256
        for _r, material in materials_of(project).values()
        for role in ROLES
    )
    held = read_image(project.working, req.sha256) if named and project.working is not None else None
    if held is None:
        raise refuse(ErrorCode.NOT_FOUND, "material.unknown_image", sha256=req.sha256[:64])
    data, info = held
    parts = max(1, -(-len(data) // PART_BYTES))
    if not 0 <= req.part < parts:
        raise refuse(ErrorCode.BAD_PARAMS, "material.image_part", part=req.part, parts=parts)
    piece = np.frombuffer(data[req.part * PART_BYTES : (req.part + 1) * PART_BYTES], dtype=np.uint8)
    result = wire.MaterialImageResult(req.sha256, info.media_type, info.width, info.height, req.part, parts)
    return msgspec.to_builtins(result), {"data": piece}
