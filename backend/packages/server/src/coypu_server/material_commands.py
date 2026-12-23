"""The commands of the materials with textures (T-278): `material.import`, `material.set`, `material.remove`,
`material.use` and `object.set_material`. Each is one undo step.

A definition's identity is its text's SHA-256, so changing a material makes another definition, and
`repoint` moves every use of the old one to it: the override map (the project setting `materials.map`) and
the objects' own materials, in every variant.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Final

import msgspec

from coypu_design.materials import KIND, Material, image_ref, load_material, material_text
from coypu_design.materials.definition import text_hash
from coypu_design.materials.schema import MAJOR, MAX_NAME_CHARS
from coypu_document import placement_rows
from coypu_document import settings as project_settings
from coypu_document.definitions import record_of
from coypu_document.recorder import DEFINITION, SETTING, RowKey
from coypu_params.errors import DefinitionError
from coypu_protocol import messages_materials as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers, material_views
from coypu_server import placement_commands as placement
from coypu_server.commands import CommandOutcome, command
from coypu_server.material_views import refuse
from coypu_server.session import ProjectState, Session

ALL_PARTS: Final = "*"


def _text_of(material: Material) -> str:
    """The canonical text of `material`, checked as any material's text is, so a value out of its range is
    refused."""
    text = material_text(material)
    try:
        load_material(text)
    except DefinitionError as exc:
        raise material_views.of_definition(exc) from exc
    return text


def add(project: ProjectState, material: Material, text: str) -> frozenset[RowKey]:
    """Keep the definition; the row it wrote, or none when the project holds it."""
    record = record_of(KIND, material.name, str(MAJOR), text)
    if record.sha256 in project.definitions:
        return frozenset()
    project.definitions[record.sha256] = record
    return frozenset({(DEFINITION, record.sha256)})


def drop(project: ProjectState, sha256: str) -> frozenset[RowKey]:
    if project.definitions.pop(sha256, None) is None:
        return frozenset()
    return frozenset({(DEFINITION, sha256)})


def _keep_map(project: ProjectState, overrides: dict[str, str]) -> set[RowKey]:
    text = project_settings.stored_text(project_settings.MATERIALS, overrides or None)
    if project.settings.get(project_settings.MATERIALS) == text:
        return set()
    if text is None:
        project.settings.pop(project_settings.MATERIALS, None)
    else:
        project.settings[project_settings.MATERIALS] = text
    return {(SETTING, project_settings.MATERIALS)}


def repoint(project: ProjectState, old: str, new: str | None) -> tuple[set[RowKey], list[str], int]:
    """Every use of the definition `old` names `new`, or goes away when it is None. The rows written, the
    material names moved, and how many objects."""
    overrides = project_settings.materials_map(project.settings)
    names = sorted(name for name, sha in overrides.items() if sha == old)
    for name in names:
        if new is None:
            del overrides[name]
        else:
            overrides[name] = new
    keys = _keep_map(project, overrides)
    count = 0
    for row, record in material_views.objects_with(project):
        if all(sha != old for _name, sha in record.materials):
            continue
        moved = tuple(
            (name, new if sha == old else sha)
            for name, sha in record.materials
            if sha != old or new is not None
        )
        changed = replace(record, materials=moved)
        keys |= placement._put(project, row, placement_rows.object_text(changed), edited=False)
        count += 1
    return keys, names, count


def _free_name(project: ProjectState, name: str) -> str:
    taken = {material.name for _record, material in material_views.materials_of(project).values()}
    if name not in taken:
        return name
    number = 2
    while True:
        suffix = f" {number}"
        candidate = name[: MAX_NAME_CHARS - len(suffix)] + suffix
        if candidate not in taken:
            return candidate
        number += 1


@command(
    "material.import", wire.MaterialImportParams, lambda req: "Import a material", private=frozenset({"path"})
)
def _material_import(
    session: Session, project: ProjectState, req: wire.MaterialImportParams
) -> CommandOutcome:
    working = handlers._require_working(project)
    found = material_views.read_set(req.path)
    roles = {image.role for image in found.images}
    roughness = req.roughness if req.roughness is not None else (1.0 if "roughness" in roles else 0.9)
    material = Material(
        name=req.name.strip() or found.name,
        licence=req.licence.strip(),
        source=req.source.strip(),
        base_colour=req.base_colour,
        roughness=roughness,
        metallic=req.metallic,
        opacity=req.opacity,
        glow=req.glow,
        images={image.role: image_ref(material_views.sha_of(image.data)) for image in found.images},
        size_m=req.size_m,
        mapping=req.mapping,
    )
    text = _text_of(material)
    keys: frozenset[RowKey] = frozenset()
    if text_hash(text) not in project.definitions:
        if len(material_views.materials_of(project)) >= material_views.MAX_MATERIALS:
            raise refuse(ErrorCode.BAD_PARAMS, "material.too_many", limit=material_views.MAX_MATERIALS)
        material = replace(material, name=_free_name(project, material.name))
        text = _text_of(material)
        material_views.write_images(working, ((image.data, image.info) for image in found.images))
        keys = add(project, material, text)
    result = wire.MaterialImportResult(text_hash(text), material.name, bool(keys), project.revision)
    return msgspec.to_builtins(result), keys


@command("material.set", wire.MaterialSetParams, lambda req: "Change a material")
def _material_set(session: Session, project: ProjectState, req: wire.MaterialSetParams) -> CommandOutcome:
    record, material = material_views.material_of(project, req.sha256)
    given = {
        field: value
        for field in ("base_colour", "roughness", "metallic", "opacity", "glow", "size_m", "mapping")
        if (value := getattr(req, field)) is not None
    }
    given |= {
        field: value.strip()
        for field in ("name", "licence", "source")
        if (value := getattr(req, field)) is not None
    }
    images = {role: ref for role, ref in material.images.items() if role not in req.drop_images}
    changed = replace(material, images=images, **given)
    if changed.name != material.name and _free_name(project, changed.name) != changed.name:
        raise refuse(ErrorCode.BAD_PARAMS, "material.name_taken", name=changed.name)
    text = _text_of(changed)
    sha = text_hash(text)
    keys: set[RowKey] = set()
    if sha != record.sha256:
        keys |= add(project, changed, text)
        keys |= repoint(project, record.sha256, sha)[0]
        keys |= drop(project, record.sha256)
    return msgspec.to_builtins(wire.MaterialSetResult(sha, project.revision)), frozenset(keys)


@command("material.remove", wire.MaterialRemoveParams, lambda req: "Remove a material")
def _material_remove(
    session: Session, project: ProjectState, req: wire.MaterialRemoveParams
) -> CommandOutcome:
    material_views.material_of(project, req.sha256)
    keys, names, count = repoint(project, req.sha256, None)
    keys |= drop(project, req.sha256)
    result = wire.MaterialRemoveResult(tuple(names), count, project.revision)
    return msgspec.to_builtins(result), frozenset(keys)


def _check_name(name: str) -> None:
    if project_settings.MATERIAL_NAME.fullmatch(name) is None:
        raise refuse(ErrorCode.BAD_PARAMS, "material.surface_name", name=name[:64])


@command("material.use", wire.MaterialUseParams, lambda req: f"Set the material of {req.name[:64]}")
def _material_use(session: Session, project: ProjectState, req: wire.MaterialUseParams) -> CommandOutcome:
    _check_name(req.name)
    overrides = project_settings.materials_map(project.settings)
    if req.sha256 is None:
        overrides.pop(req.name, None)
    else:
        material_views.material_of(project, req.sha256)
        overrides[req.name] = req.sha256
        if len(overrides) > project_settings.MAX_MATERIAL_NAMES:
            raise refuse(ErrorCode.BAD_PARAMS, "material.too_many", limit=project_settings.MAX_MATERIAL_NAMES)
    keys = _keep_map(project, overrides)
    return msgspec.to_builtins(wire.MaterialUseResult(overrides, project.revision)), frozenset(keys)


@command("object.set_material", wire.ObjectSetMaterialParams, lambda req: "Set an object's material")
def _object_set_material(
    session: Session, project: ProjectState, req: wire.ObjectSetMaterialParams
) -> CommandOutcome:
    if not req.ids:
        raise refuse(ErrorCode.BAD_PARAMS, "material.no_objects")
    _check_name(req.name)
    if req.sha256 is not None:
        material_views.material_of(project, req.sha256)
    rows = [placement.object_row(project, object_id) for object_id in dict.fromkeys(req.ids)]
    keys: set[RowKey] = set()
    changed: list[str] = []
    for row, record in rows:
        own = dict(record.materials)
        if req.name == ALL_PARTS:
            own.clear()
        own.pop(req.name, None)
        if req.sha256 is not None:
            own[req.name] = req.sha256
        updated = replace(record, materials=tuple(sorted(own.items())))
        written = placement._put(project, row, placement_rows.object_text(updated))
        if written:
            changed.append(row.id)
        keys |= written
    result = wire.ObjectSetMaterialResult(tuple(changed), project.revision)
    return msgspec.to_builtins(result), frozenset(keys)


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_material_import = _command_handler("material.import")
handle_material_set = _command_handler("material.set")
handle_material_remove = _command_handler("material.remove")
handle_material_use = _command_handler("material.use")
handle_object_set_material = _command_handler("object.set_material")
