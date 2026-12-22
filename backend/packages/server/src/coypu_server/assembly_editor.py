"""The assembly editor's reads (T-194, ADR 0022 §3): `assembly.preview`, `assembly.edit` and
`assembly.format`.

The editor holds no geometry and changes nothing in the project. It sends an assembly's text, and the server
reads it (`coypu_design.placement.assembly_text`), flattens it against the project's definitions and the
built-in catalogue, and returns what the editor draws: each item instance with its mesh key and its transform,
and each attach point's frame, about the assembly's origin in Godot axes. Saving is `catalogue.import` of the
canonical text, one history entry.

A text is read once: the reading of a text is kept by its SHA-256, so the preview that follows an edit, or a
preview with other parameters, does not read it again.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Mapping
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.placement import assembly_text, errors
from coypu_design.placement.assembly import Definitions, Flattened, flatten_full, is_sha256
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import ParamValue, text_hash
from coypu_document.definitions import DefinitionRecord
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server.errors import ProtocolError
from coypu_server.placement_scene import GODOT_AXES, Library
from coypu_server.placement_views import convert, require_project
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, np.ndarray]]
PARSED_CACHE: Final = 32

_LOCK = threading.Lock()
_PARSED: OrderedDict[str, assembly_text.Parsed | PlacementError] = OrderedDict()


def _keep(sha: str, reading: assembly_text.Parsed | PlacementError) -> None:
    with _LOCK:
        _PARSED[sha] = reading
        _PARSED.move_to_end(sha)
        while len(_PARSED) > PARSED_CACHE:
            _PARSED.popitem(last=False)


def parsed_of(text: str) -> assembly_text.Parsed:
    """The reading of `text`, kept by its hash. Raises its `PlacementError`."""
    sha = text_hash(text)
    with _LOCK:
        found = _PARSED.get(sha)
        if found is not None:
            _PARSED.move_to_end(sha)
    if found is None:
        try:
            found = assembly_text.parse(text)
        except PlacementError as exc:
            found = exc
        _keep(sha, found)
    if isinstance(found, PlacementError):
        raise found
    return found


def resolver(library: Library, parsed: assembly_text.Parsed):
    """Each part's definition: the project's own, then the built-in catalogue, by name or SHA-256. A part
    that names the edited assembly itself names the text being edited, so it is a cycle."""

    def resolve(kind: str, ref: str) -> tuple[str, Definitions]:
        own = parsed.assembly
        if own is not None and kind == "assembly" and ref == parsed.name:
            return own.sha256, own
        try:
            found: DefinitionRecord | None = (
                library.record(ref) if is_sha256(ref) else library.named((kind,), ref)
            )
        except ProtocolError as exc:
            raise PlacementError(exc.key or errors.MISSING_PART, exc.message, **exc.message_args) from None
        if found is None or found.kind != kind:
            raise PlacementError(errors.MISSING_PART, f"no {kind} is named '{ref}'", ref=ref, kind=kind)
        return found.sha256, library.parsed(found)

    return resolve


def flattened(
    project: ProjectState, parsed: assembly_text.Parsed, parameters: Mapping[str, ParamValue]
) -> Flattened:
    """The text's assembly flattened for its own `parameters`. Raises `PlacementError`."""
    assert parsed.assembly is not None
    return flatten_full(parsed.assembly, dict(parameters), resolver(Library(project), parsed))


def godot_frames(transforms: list[tuple[float, ...]]) -> np.ndarray:
    """Transforms (16 values row by row, in the assembly's frame) as (n, 12) float32 rows [R | t] in Godot
    axes about the assembly's origin."""
    if not transforms:
        return np.zeros((0, 12), dtype="<f4")
    matrices = np.asarray(transforms, dtype=np.float64).reshape(-1, 4, 4)
    rotation = GODOT_AXES @ matrices[:, :3, :3]
    translation = matrices[:, :3, 3] @ GODOT_AXES.T
    rows = np.concatenate([rotation, translation[:, :, None]], axis=2).reshape(-1, 12)
    return np.ascontiguousarray(rows, dtype="<f4")


def refusal_dto(parsed: assembly_text.Parsed | None, exc: PlacementError) -> wire.AssemblyRefusalDTO:
    line, column = assembly_text.refusal_position(parsed, exc)
    return wire.AssemblyRefusalDTO(
        key=exc.key, message=exc.message, line=line, column=column, args=exc.args_map
    )


def _refused(parsed: assembly_text.Parsed | None, exc: PlacementError) -> ProtocolError:
    refusal = refusal_dto(parsed, exc)
    args = dict(exc.args_map)
    if refusal.line:
        args.setdefault("line", refusal.line)
        args.setdefault("column", refusal.column)
    return ProtocolError(ErrorCode.BAD_PARAMS, exc.message, key=exc.key, args=args)


def _values(pairs: tuple[tuple[str, str], ...]) -> tuple[wire.AssemblyValueDTO, ...]:
    return tuple(wire.AssemblyValueDTO(name, text) for name, text in pairs)


def _parts(parsed: assembly_text.Parsed) -> tuple[wire.AssemblyPartDTO, ...]:
    return tuple(
        wire.AssemblyPartDTO(
            name=view.name,
            ref_kind=view.ref_kind,
            ref=view.ref,
            parent=view.parent,
            parent_point=view.parent_point,
            own_point=view.own_point,
            rotation_deg=view.rotation_deg,
            parameters=_values(view.parameters),
            line=view.line,
        )
        for view in parsed.parts
    )


def preview_work(project: ProjectState, req: wire.AssemblyPreviewParams) -> HandlerResult:
    """What the editor draws of a text: its parts, its instances and its attach frames, or its first
    refusal. Nothing is changed."""
    empty = {"transforms": np.zeros((0, 12), dtype="<f4"), "points": np.zeros((0, 12), dtype="<f4")}
    parsed: assembly_text.Parsed | None = None
    try:
        parsed = parsed_of(req.text)
        flat = None if parsed.assembly is None else flattened(project, parsed, req.parameters)
    except PlacementError as exc:
        reply = wire.AssemblyPreviewResult(
            seq=req.seq,
            name="" if parsed is None else parsed.name,
            parameters=() if parsed is None else _values(parsed.parameters),
            parts=() if parsed is None else _parts(parsed),
            refusal=refusal_dto(parsed, exc),
        )
        return msgspec.to_builtins(reply), empty
    if flat is None:
        reply = wire.AssemblyPreviewResult(
            seq=req.seq, name=parsed.name, parameters=_values(parsed.parameters), parts=_parts(parsed)
        )
        return msgspec.to_builtins(reply), empty
    instances = tuple(
        wire.AssemblyInstanceDTO(
            part=instance.part,
            item=instance.item_hash,
            mesh_key=project.placement.key_for(instance.item_hash, instance.parameters),
        )
        for instance in flat.instances
    )
    names = tuple(sorted(flat.attach_points))
    reply = wire.AssemblyPreviewResult(
        seq=req.seq,
        name=parsed.name,
        parameters=_values(parsed.parameters),
        parts=_parts(parsed),
        instances=instances,
        points=names,
    )
    blobs = {
        "transforms": godot_frames([instance.local_transform for instance in flat.instances]),
        "points": godot_frames([flat.attach_points[name] for name in names]),
    }
    return msgspec.to_builtins(reply), blobs


def _op_of(library: Library, dto: wire.AssemblyEditOpDTO) -> assembly_text.Edit:
    if isinstance(dto, wire.AddPartOpDTO):
        record = (
            library.record(dto.ref) if is_sha256(dto.ref) else library.named(("item", "assembly"), dto.ref)
        )
        if record is None:
            raise ProtocolError(
                ErrorCode.NOT_FOUND,
                f"no item or assembly is named '{dto.ref}'",
                key=errors.UNKNOWN_REF,
                args={"ref": dto.ref},
            )
        return assembly_text.AddPart(
            ref=dto.ref,
            ref_kind=record.kind,
            parent=dto.parent,
            parent_point=dto.parent_point,
            own_point=dto.own_point,
            name=dto.name,
            default_name=record.name,
        )
    if isinstance(dto, wire.RemovePartOpDTO):
        return assembly_text.RemovePart(dto.name)
    if isinstance(dto, wire.SetRotationOpDTO):
        return assembly_text.SetRotation(dto.name, float(dto.about_deg))
    if isinstance(dto, wire.SetParameterOpDTO):
        return assembly_text.SetParameter(dto.name, dto.key, dto.value)
    return assembly_text.Rename(dto.name, dto.to)


def handle_assembly_edit(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """One structured edit of a text: the new text, validated and flattened, or the refusal with its key.
    Nothing in the project changes."""
    project = require_project(session)
    req = convert(params, wire.AssemblyEditParams)
    op = _op_of(Library(project), req.op)
    parsed: assembly_text.Parsed | None = None
    try:
        text, parsed = assembly_text.edit(req.text, op)
        if parsed.assembly is not None:
            flattened(project, parsed, {})
    except PlacementError as exc:
        raise _refused(parsed, exc) from None
    _keep(text_hash(text), parsed)
    return msgspec.to_builtins(wire.AssemblyTextResult(text=text, sha256=text_hash(text))), {}


def handle_assembly_format(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The canonical text of an assembly. Pure: it needs a session, not a project."""
    if not session.hello_received:
        raise ProtocolError(ErrorCode.NO_SESSION, "session.hello must be sent first")
    req = convert(params, wire.AssemblyFormatParams)
    try:
        text = assembly_text.format_text(req.text)
    except PlacementError as exc:
        raise _refused(None, exc) from None
    return msgspec.to_builtins(wire.AssemblyTextResult(text=text, sha256=text_hash(text))), {}
