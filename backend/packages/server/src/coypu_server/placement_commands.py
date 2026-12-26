"""The placement commands (T-191, ADR 0022): `catalogue.import`, `object.place`, `object.move`, `object.set`,
`object.delete`, `generator.create`, `generator.set` and `generator.delete`, and the follow that every design
command runs in the same history entry.

Objects and generators are design rows of the active variant (`placement_rows`). A command names the rows it
touched, and the definitions it added to the project, so `commands.run` records them in one entry and an undo
restores them byte for byte.

Follow (ADR 0022 §6): a design edit reports its changed spans. Every object anchored on an edited design is
remapped through its span (ADR 0015 §6); every array over it has its station range remapped, runs again on the
new track, and is matched with its objects by slot key, so a kept slot keeps its object, GUID and overrides.
An object whose station leaves its track is kept and flagged. A world-anchored object is never touched.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import msgspec
import numpy as np

from coypu_design.placement import errors, follow, generators
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.generators import ArraySpec, ScatterSpec, Slot, SpacingRow, Spec
from coypu_design.placement.item import LRS, WORLD, ParamValue
from coypu_design.systems.engine import RuleSpec
from coypu_document import placement_rows
from coypu_document.design_tables import DesignRow, status_after_edit
from coypu_document.placement_rows import (
    GENERATOR_KIND,
    OBJECT_KIND,
    OVERRIDE_PARAMETERS,
    OVERRIDE_PLACEMENT,
    GeneratorRecord,
    ObjectRecord,
)
from coypu_document.recorder import DEFINITION, ENTITY, RowKey
from coypu_kernel.ids import new_id
from coypu_model.anchor import LrsAnchor, Placement, WorldAnchor
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_catalogue as catalogue
from coypu_server.commands import CommandOutcome, SpanChange, command
from coypu_server.errors import ProtocolError
from coypu_server.placement_scene import Library, Placeable, alignment_of, mesh_keys, refusal, refused
from coypu_server.session import ProjectState, Session

NEW = "new"
EDGE_TOLERANCE_M = 1e-6
"""How far a remapped array end, or a placed object's station (F281), may lie past its track's end and still
be taken as the end."""


def rule_generators():
    """The rule generators (T-197), imported when first used: they build on this module."""
    from coypu_server import rule_generators as module

    return module


def place_labels():
    """The place labels (T-275), imported when first used: they follow a design as the objects do."""
    from coypu_server import label_commands as module

    return module


# --- wire and domain ----------------------------------------------------------------------------------------


def placement_of(dto: wire.PlacementDTO) -> Placement:
    if isinstance(dto, wire.LrsPlacementDTO):
        values = (dto.s, dto.y, dto.z, dto.heading_offset)
        anchor: Placement = LrsAnchor(dto.alignment_id, *(float(v) for v in values))
    else:
        values = (dto.e, dto.n, dto.h, dto.yaw)
        anchor = WorldAnchor(*(float(v) for v in values))
    if not all(math.isfinite(value) for value in values):
        raise refused(ErrorCode.BAD_PARAMS, errors.MOVE, "every placement value must be a finite number")
    return anchor


def placement_dto(placement: Placement) -> wire.PlacementDTO:
    if isinstance(placement, LrsAnchor):
        return wire.LrsPlacementDTO(
            placement.alignment_id, placement.s, placement.y, placement.z, placement.heading_offset
        )
    return wire.WorldPlacementDTO(placement.e, placement.n, placement.h, placement.yaw)


def spec_of(dto: wire.GeneratorSpecDTO) -> Spec:
    if isinstance(dto, wire.ArraySpecDTO):
        spacing: Any = (
            float(dto.spacing)
            if isinstance(dto.spacing, int | float)
            else tuple(SpacingRow(float(row.radius_min_m), float(row.spacing_m)) for row in dto.spacing)
        )
        return ArraySpec(
            dto.alignment,
            float(dto.s_from),
            float(dto.s_to),
            int(dto.side),
            float(dto.offset_y),
            float(dto.z),
            spacing,
        )
    return ScatterSpec(
        tuple((float(e), float(n)) for e, n in dto.polygon),
        float(dto.density_per_ha),
        float(dto.min_distance_m),
        int(dto.seed),
    )


def spec_dto(spec: Spec | RuleSpec) -> wire.GeneratorSpecDTO:
    if isinstance(spec, RuleSpec):
        tracks = tuple(wire.RuleTrackDTO(t.design, t.s_from, t.s_to) for t in spec.tracks)
        offsets = tuple(wire.RuleOffsetDTO(o.design, o.s_from, o.s_to, o.offset) for o in spec.offsets)
        inputs = wire.RuleInputsDTO(
            tracks,
            spec.side,
            spec.road,
            offsets,
            spec.avoid,
            spec.roles,
            dict(spec.places),
            spec.clearance,
            spec.protection,
            spec.deck_type,
            spec.station_name,
        )
        return wire.RuleSpecDTO(spec.rule, inputs)
    if isinstance(spec, ArraySpec):
        spacing: Any = (
            float(spec.spacing)
            if isinstance(spec.spacing, int | float)
            else tuple(wire.SpacingRowDTO(row.radius_min_m, row.spacing_m) for row in spec.spacing)
        )
        return wire.ArraySpecDTO(
            alignment=spec.alignment,
            s_from=spec.s_from,
            s_to=spec.s_to,
            spacing=spacing,
            side=spec.side,
            offset_y=spec.offset_y,
            z=spec.z,
        )
    return wire.ScatterSpecDTO(
        polygon=spec.polygon,
        density_per_ha=spec.density_per_ha,
        min_distance_m=spec.min_distance_m,
        seed=spec.seed,
    )


def parameters_of(raw: Mapping[str, ParamValue]) -> tuple[tuple[str, ParamValue], ...]:
    values = tuple(sorted((str(k), v if isinstance(v, str) else float(v)) for k, v in raw.items()))
    for name, value in values:
        if not isinstance(value, str) and not math.isfinite(value):
            raise refused(
                ErrorCode.BAD_PARAMS,
                errors.PARAMETER,
                f"the parameter '{name}' must be finite",
                parameter=name,
            )
    return values


# --- the project's objects and generators -------------------------------------------------------------------


def object_row(project: ProjectState, object_id: str) -> tuple[DesignRow, ObjectRecord]:
    row = project.design.get(object_id)
    if row is None or row.kind != OBJECT_KIND:
        raise refused(
            ErrorCode.NOT_FOUND, errors.UNKNOWN_OBJECT, f"unknown object '{object_id}'", id=object_id
        )
    if row.variant_id != project.active_variant_id():
        raise refused(
            ErrorCode.NOT_FOUND,
            errors.UNKNOWN_OBJECT,
            f"object '{object_id}' belongs to another variant: activate that variant to use it",
            id=object_id,
        )
    return row, placement_rows.object_of(row.data)


def generator_row(project: ProjectState, generator_id: str) -> tuple[DesignRow, GeneratorRecord]:
    row = project.design.get(generator_id)
    if row is None or row.kind != GENERATOR_KIND:
        raise refused(
            ErrorCode.NOT_FOUND,
            errors.UNKNOWN_GENERATOR,
            f"unknown generator '{generator_id}'",
            id=generator_id,
        )
    if row.variant_id != project.active_variant_id():
        raise refused(
            ErrorCode.NOT_FOUND,
            errors.UNKNOWN_GENERATOR,
            f"generator '{generator_id}' belongs to another variant: activate that variant to use it",
            id=generator_id,
        )
    return row, placement_rows.generator_of(row.data)


def outputs_of(project: ProjectState, generator_id: str) -> list[tuple[DesignRow, ObjectRecord]]:
    """The objects a generator made, by id."""
    return [
        (row, placement_rows.object_of(row.data))
        for _id, row in sorted(project.design.items())
        if row.kind == OBJECT_KIND and row.parent == generator_id
    ]


def _put(project: ProjectState, row: DesignRow, data: str, *, edited: bool = True) -> set[RowKey]:
    """Store a row with new data; nothing when the data is the same."""
    if row.data == data and row.id in project.design:
        return set()
    status = status_after_edit(row.status) if edited else row.status
    project.design[row.id] = replace(row, data=data, status=status)
    return {(ENTITY, row.id)}


def _new_row(project: ProjectState, kind: str, data: str, variant_id: str, parent: str | None) -> DesignRow:
    """A new row; an object a generator makes takes the generator's stage (T-265)."""
    owner = project.design.get(parent) if parent is not None else None
    row = DesignRow(
        id=str(new_id()),
        kind=kind,
        parent=parent,
        data=data,
        variant_id=variant_id,
        lineage=str(new_id()),
        status=NEW,
        stage_id=owner.stage_id if owner is not None and owner.kind == GENERATOR_KIND else None,
    )
    project.design[row.id] = row
    return row


def _drop(project: ProjectState, row_id: str) -> set[RowKey]:
    project.design.pop(row_id, None)
    return {(ENTITY, row_id)}


def add_definitions(project: ProjectState, placeable: Placeable) -> set[RowKey]:
    """The definitions an object needs, kept in the project; the groups of those it did not hold."""
    keys: set[RowKey] = set()
    for sha, record in sorted(placeable.records.items()):
        if sha not in project.definitions:
            project.definitions[sha] = record
            keys.add((DEFINITION, sha))
    return keys


def _flags(flags: Iterable[str], key: str, on: bool) -> tuple[str, ...]:
    held = set(flags)
    if on:
        held.add(key)
    else:
        held.discard(key)
    return tuple(sorted(held))


def _check_anchoring(placeable: Placeable, placement: Placement) -> None:
    assert placeable.root is not None
    anchoring = placeable.root.anchoring
    if anchoring == LRS and not isinstance(placement, LrsAnchor):
        raise refused(
            ErrorCode.BAD_PARAMS,
            errors.ANCHORING,
            f"'{placeable.definition.name}' is placed on a track: give an 'lrs' placement",
            anchoring=anchoring,
        )
    if anchoring == WORLD and not isinstance(placement, WorldAnchor):
        raise refused(
            ErrorCode.BAD_PARAMS,
            errors.ANCHORING,
            f"'{placeable.definition.name}' is placed in the world: give a 'world' placement",
            anchoring=anchoring,
        )


def _on_track(project: ProjectState, placement: Placement) -> Placement:
    """An LRS placement names a design of the active variant, at a station on it. A station up to
    `EDGE_TOLERANCE_M` past either end is placed at that end (F281); the placement is returned with it."""
    if not isinstance(placement, LrsAnchor):
        return placement
    entry = project.design_entry(placement.alignment_id)
    if entry is None or entry.variant_id != project.active_variant_id():
        raise refused(
            ErrorCode.NOT_FOUND,
            errors.ALIGNMENT_MISSING,
            f"no design '{placement.alignment_id}' in the active variant",
            alignment_id=placement.alignment_id,
        )
    alignment = alignment_of(project, placement.alignment_id)
    if alignment is None:
        raise refused(ErrorCode.BAD_PARAMS, errors.ALIGNMENT_MISSING, "the design cannot be built")
    start, end = alignment.station_start, alignment.station_end
    s = placement.s
    if start - EDGE_TOLERANCE_M <= s < start:
        s = start
    elif end < s <= end + EDGE_TOLERANCE_M:
        s = end
    if not (start <= s <= end):
        raise refused(
            ErrorCode.BAD_PARAMS,
            errors.STATION_RANGE,
            f"the station must lie from {start:.3f} to {end:.3f} m",
            start=start,
            end=end,
        )
    return placement if s == placement.s else replace(placement, s=s)


def _check_parameters(
    project: ProjectState, placeable: Placeable, parameters: Mapping[str, ParamValue]
) -> None:
    Library(project).flattened(placeable.sha256, placeable.refs, parameters)


# --- catalogue.import ---------------------------------------------------------------------------------------


@command("catalogue.import", wire.CatalogueImportParams, lambda req: "Import a catalogue definition")
def _catalogue_import(
    session: Session, project: ProjectState, req: wire.CatalogueImportParams
) -> CommandOutcome:
    """An item or an assembly kept in the project by its hash, with every definition its parts name; or a
    layout rule (T-197); or a structure family (T-257)."""
    from coypu_server import structure_commands

    if structure_commands.looks_like_family(req.text):
        return structure_commands.import_family(project, req.text)
    if rule_generators().looks_like_layout(req.text):
        rule_reply, rule_keys = rule_generators().import_rule(project, req.text)
        return msgspec.to_builtins(rule_reply), frozenset(rule_keys)
    try:
        entry = catalogue.entry_of(req.text, "import")
    except PlacementError as exc:
        raise refusal(exc) from None
    sha = entry.record.sha256
    held = sha in project.definitions
    project.definitions[sha] = entry.record
    try:
        placeable = Library(project).placeable(sha)
    except ProtocolError:
        if not held:
            project.definitions.pop(sha, None)
        raise
    keys = set() if held else {(DEFINITION, sha)}
    keys |= add_definitions(project, placeable)
    reply = wire.CatalogueImportResult(
        name=entry.record.name,
        definition=entry.record.kind,
        sha256=sha,
        revision=project.revision,
        added=tuple(sorted(identity for _group, identity in keys)),
    )
    return msgspec.to_builtins(reply), frozenset(keys)


def import_text(session: Session, project: ProjectState, text: str) -> CommandOutcome:
    """`catalogue.import` of a definition's text, for a command that writes one (`model.make_item`, T-192)."""
    return _catalogue_import(session, project, wire.CatalogueImportParams(text=text))


# --- objects ------------------------------------------------------------------------------------------------


@command("object.place", wire.ObjectPlaceParams, lambda req: f"Place {req.name or req.ref}")
def _object_place(session: Session, project: ProjectState, req: wire.ObjectPlaceParams) -> CommandOutcome:
    library = Library(project)
    placeable = library.placeable(req.ref)
    placement = placement_of(req.placement)
    _check_anchoring(placeable, placement)
    placement = _on_track(project, placement)
    parameters = parameters_of(req.parameters)
    flat = library.flattened(placeable.sha256, placeable.refs, dict(parameters))
    record = ObjectRecord(
        guid=str(new_id()),
        ref=placeable.sha256,
        ref_kind=placeable.kind,
        name=req.name or placeable.definition.name,
        placement=placement,
        parameters=parameters,
        refs=placeable.refs,
    )
    keys = add_definitions(project, placeable)
    row = _new_row(
        project, OBJECT_KIND, placement_rows.object_text(record), project.active_variant_id(), None
    )
    keys.add((ENTITY, row.id))
    reply = wire.ObjectPlaceResult(
        object_id=row.id,
        guid=record.guid,
        revision=project.revision,
        mesh_keys=tuple(mesh_keys(project, flat)),
    )
    return msgspec.to_builtins(reply), frozenset(keys)


def _moved(placement: Placement, delta: wire.MoveDeltaDTO) -> Placement:
    if isinstance(placement, LrsAnchor):
        return replace(
            placement,
            s=placement.s + delta.ds,
            y=placement.y + delta.dy,
            z=placement.z + delta.dz,
            heading_offset=placement.heading_offset + delta.dheading,
        )
    return replace(
        placement,
        e=placement.e + delta.de,
        n=placement.n + delta.dn,
        h=placement.h + delta.dh,
        yaw=placement.yaw + delta.dyaw,
    )


@command("object.move", wire.ObjectMoveParams, lambda req: f"Move {len(req.ids)} object(s)")
def _object_move(session: Session, project: ProjectState, req: wire.ObjectMoveParams) -> CommandOutcome:
    if (req.placement is None) == (req.delta is None):
        raise refused(ErrorCode.BAD_PARAMS, errors.MOVE, "give either a placement or a delta")
    if not req.ids:
        raise refused(ErrorCode.BAD_PARAMS, errors.MOVE, "ids must not be empty")
    library = Library(project)
    planned: list[tuple[DesignRow, ObjectRecord]] = []
    for object_id in dict.fromkeys(req.ids):
        row, record = object_row(project, object_id)
        if req.placement is not None:
            placement = placement_of(req.placement)
        else:
            assert req.delta is not None
            placement = _moved(record.placement, req.delta)
            values = (
                (placement.s, placement.y, placement.z, placement.heading_offset)
                if isinstance(placement, LrsAnchor)
                else (placement.e, placement.n, placement.h, placement.yaw)
            )
            if not all(math.isfinite(value) for value in values):
                raise refused(ErrorCode.BAD_PARAMS, errors.MOVE, "every delta value must be a finite number")
        placeable = library.placeable(record.ref, dict(record.refs))
        if not isinstance(
            placement, type(record.placement)
        ):  # T-286: a rule may stand a world item on a track
            _check_anchoring(placeable, placement)
        placement = _on_track(project, placement)
        overrides = record.overrides
        if record.generator is not None:
            overrides = tuple(sorted({*overrides, OVERRIDE_PLACEMENT}))
        flags = _flags(record.flags, errors.STATION_OUTSIDE, False)
        flags = _flags(flags, errors.ALIGNMENT_MISSING, False)
        planned.append((row, replace(record, placement=placement, overrides=overrides, flags=flags)))
    keys: set[RowKey] = set()
    platforms = rule_generators().platforms_under(project, (record for _row, record in planned))
    for row, record in planned:
        keys |= _put(project, row, placement_rows.object_text(record))
    keys |= rule_generators().follow_platforms(project, platforms)
    reply = wire.ObjectMoveResult(ids=tuple(row.id for row, _ in planned), revision=project.revision)
    return msgspec.to_builtins(reply), frozenset(keys)


@command("object.set", wire.ObjectSetParams, lambda req: "Set an object's parameters")
def _object_set(session: Session, project: ProjectState, req: wire.ObjectSetParams) -> CommandOutcome:
    row, record = object_row(project, req.id)
    parameters = parameters_of(req.parameters)
    flat = Library(project).flattened(record.ref, record.refs, dict(parameters))
    overrides = record.overrides
    if record.generator is not None:
        overrides = tuple(sorted({*overrides, OVERRIDE_PARAMETERS}))
    platforms = rule_generators().platforms_under(project, (record,))
    keys = _put(
        project, row, placement_rows.object_text(replace(record, parameters=parameters, overrides=overrides))
    )
    keys |= rule_generators().follow_platforms(project, platforms)
    reply = wire.ObjectSetResult(
        id=row.id, revision=project.revision, mesh_keys=tuple(mesh_keys(project, flat))
    )
    return msgspec.to_builtins(reply), frozenset(keys)


@command("object.delete", wire.ObjectDeleteParams, lambda req: f"Delete {len(req.ids)} object(s)")
def _object_delete(session: Session, project: ProjectState, req: wire.ObjectDeleteParams) -> CommandOutcome:
    """Delete objects; a generated one's slot is suppressed, so it stays deleted when its generator runs."""
    if not req.ids:
        raise refused(ErrorCode.BAD_PARAMS, errors.MOVE, "ids must not be empty")
    found = [object_row(project, object_id) for object_id in dict.fromkeys(req.ids)]
    keys: set[RowKey] = set()
    suppressed: list[str] = []
    by_generator: dict[str, set[str]] = {}
    platforms = rule_generators().platforms_under(project, (record for _row, record in found))
    for row, record in found:
        if record.generator is not None and record.slot is not None:
            by_generator.setdefault(record.generator, set()).add(record.slot)
        keys |= _drop(project, row.id)
    for generator_id, slots in sorted(by_generator.items()):
        generator = project.design.get(generator_id)
        if generator is None:
            continue
        held = placement_rows.generator_of(generator.data)
        updated = replace(held, suppressed=tuple(sorted({*held.suppressed, *slots})))
        keys |= _put(project, generator, placement_rows.generator_text(updated))
        suppressed.extend(f"{generator_id}:{slot}" for slot in sorted(slots))
    keys |= rule_generators().follow_platforms(project, platforms)
    reply = wire.ObjectDeleteResult(
        ids=tuple(row.id for row, _ in found), revision=project.revision, suppressed=tuple(suppressed)
    )
    return msgspec.to_builtins(reply), frozenset(keys)


# --- generators ---------------------------------------------------------------------------------------------


Heights = Callable[[np.ndarray, np.ndarray], np.ndarray]


@dataclass(frozen=True)
class GeneratorRequest:
    """A generator command with what its handler computed off the loop: the ground under a scatter's points,
    in their seeded order (empty for an array)."""

    params: Any
    heights: tuple[float, ...] = ()


def heights_of(values: Sequence[float]) -> Heights:
    array = np.asarray(values, dtype=np.float64)

    def heights(e: np.ndarray, n: np.ndarray) -> np.ndarray:
        if len(e) != len(array):
            return np.zeros(len(e))
        return array

    return heights


@dataclass(frozen=True)
class RunCounts:
    kept: int = 0
    updated: int = 0
    created: int = 0
    deleted: int = 0


def _check_generator(
    project: ProjectState, placeable: Placeable, spec: Spec, kind: str | None = None
) -> None:
    spec_kind = generators.ARRAY if isinstance(spec, ArraySpec) else generators.SCATTER
    if kind is not None and kind != spec_kind:
        raise refused(
            ErrorCode.BAD_PARAMS, errors.GENERATOR_KIND, f"kind is '{kind}' but the spec is '{spec_kind}'"
        )
    assert placeable.root is not None
    wanted = LRS if spec_kind == generators.ARRAY else WORLD
    if placeable.root.anchoring != wanted:
        raise refused(
            ErrorCode.BAD_PARAMS,
            errors.ANCHORING,
            f"an {spec_kind} places {'track' if wanted == LRS else 'world'} items; "
            f"'{placeable.definition.name}' is not one",
            anchoring=placeable.root.anchoring,
        )
    if isinstance(spec, ArraySpec):
        entry = project.design_entry(spec.alignment)
        if entry is None or entry.variant_id != project.active_variant_id():
            raise refused(
                ErrorCode.NOT_FOUND,
                errors.ALIGNMENT_MISSING,
                f"no design '{spec.alignment}' in the active variant",
                alignment_id=spec.alignment,
            )


def _normalized(project: ProjectState, spec: Spec) -> Spec:
    """An array's spec as it is kept (its spacing table sorted), checked against its track; a scatter's as
    it is."""
    if not isinstance(spec, ArraySpec):
        try:
            generators.check_scatter(spec)
        except PlacementError as exc:
            raise refusal(exc) from None
        return spec
    alignment = alignment_of(project, spec.alignment)
    if alignment is None:
        raise refused(ErrorCode.BAD_PARAMS, errors.ALIGNMENT_MISSING, "the array's design cannot be built")
    try:
        return generators.check_array(spec, alignment)
    except PlacementError as exc:
        raise refusal(exc) from None


def _slots(project: ProjectState, spec: Spec, heights: Heights | None) -> tuple[Slot, ...]:
    alignment = alignment_of(project, spec.alignment) if isinstance(spec, ArraySpec) else None
    try:
        return generators.run(spec, alignment=alignment, heights=heights)
    except PlacementError as exc:
        raise refusal(exc) from None


def regenerate(
    project: ProjectState,
    generator: DesignRow,
    record: GeneratorRecord,
    slots: Sequence[Slot],
    *,
    edited_generator: bool = True,
) -> tuple[set[RowKey], RunCounts]:
    """Store a generator and match its objects with `slots` by key: a kept slot keeps its object (its id,
    GUID and overrides), a slot that is gone loses it, a new slot gets a new object. A suppressed slot makes
    no object. An object whose placement or parameters were overridden keeps them."""
    keys = _put(project, generator, placement_rows.generator_text(record), edited=edited_generator)
    suppressed = set(record.suppressed)
    wanted = [slot for slot in slots if slot.key not in suppressed]
    previous = outputs_of(project, generator.id)
    held = {row.id: (row, rec) for row, rec in previous}
    existing = [
        generators.Existing(rec.slot or "", row.id, rec.placement)
        for row, rec in previous
        if rec.slot is not None
    ]
    plan = generators.match(existing, wanted)
    by_key = {slot.key: slot for slot in wanted}
    kept = 0
    for item in (*plan.keep, *(old for old, _slot in plan.update)):
        row, rec = held[item.object_id]
        slot = by_key[item.key]
        placement = rec.placement if OVERRIDE_PLACEMENT in rec.overrides else slot.placement
        parameters = rec.parameters if OVERRIDE_PARAMETERS in rec.overrides else record.parameters
        updated = replace(
            rec,
            ref=record.ref,
            ref_kind=record.ref_kind,
            refs=record.refs,
            placement=placement,
            parameters=parameters,
            flags=_flags(_flags(rec.flags, errors.STATION_OUTSIDE, False), errors.ALIGNMENT_MISSING, False),
        )
        written = _put(project, row, placement_rows.object_text(updated))
        kept += 0 if written else 1
        keys |= written
    rewritten = len(plan.keep) + len(plan.update) - kept
    counts = RunCounts(kept, rewritten, len(plan.create), len(plan.delete))
    for item in plan.delete:
        keys |= _drop(project, item.object_id)
    for slot in plan.create:
        new = ObjectRecord(
            guid=str(new_id()),
            ref=record.ref,
            ref_kind=record.ref_kind,
            name=record.name,
            placement=slot.placement,
            parameters=record.parameters,
            refs=record.refs,
            generator=generator.id,
            slot=slot.key,
        )
        row = _new_row(
            project, OBJECT_KIND, placement_rows.object_text(new), generator.variant_id, generator.id
        )
        keys.add((ENTITY, row.id))
    return keys, counts


def _run_reply(generator_id: str, project: ProjectState, counts: RunCounts) -> dict[str, Any]:
    reply = wire.GeneratorRunResult(
        generator_id=generator_id,
        revision=project.revision,
        kept=counts.kept,
        updated=counts.updated,
        created=counts.created,
        deleted=counts.deleted,
    )
    return msgspec.to_builtins(reply)


@dataclass(frozen=True)
class PreparedGenerator:
    """A new generator's inputs, checked, and the slots its run makes."""

    placeable: Placeable
    spec: Spec
    parameters: tuple[tuple[str, ParamValue], ...]
    slots: tuple[Slot, ...]


def prepare_generator(
    project: ProjectState,
    kind: str,
    ref: str,
    spec_dto: wire.GeneratorSpecDTO,
    raw_parameters: Mapping[str, ParamValue],
    heights: Sequence[float] = (),
) -> PreparedGenerator:
    """What `generator.create` makes, without writing anything: `generator.preview` runs the same steps
    (T-193), so a preview shows exactly the slots the command makes. A rule generator's spec (T-197) is not
    an array's or a scatter's: `generator.create` and `generator.preview` hand it to the rule generators
    before this (T-198)."""
    if isinstance(spec_dto, wire.RuleSpecDTO):
        raise refused(
            ErrorCode.BAD_PARAMS,
            errors.GENERATOR_KIND,
            "a rule generator's spec is run by its rule, not as an array or a scatter",
            kind=kind,
        )
    library = Library(project)
    placeable = library.placeable(ref)
    spec = spec_of(spec_dto)
    _check_generator(project, placeable, spec, kind)
    spec = _normalized(project, spec)
    parameters = parameters_of(raw_parameters)
    library.flattened(placeable.sha256, placeable.refs, dict(parameters))
    slots = _slots(project, spec, heights_of(heights) if heights else None)
    return PreparedGenerator(placeable, spec, parameters, slots)


def _generator_create_label(req: GeneratorRequest) -> str:
    """A rule generator has no `ref`: its label names its rule (F275)."""
    params: wire.GeneratorCreateParams = req.params
    if isinstance(params.spec, wire.RuleSpecDTO):
        return f"Create rule {params.spec.rule}"
    return f"Create {params.kind} of {params.ref}"


@command("generator.create", GeneratorRequest, _generator_create_label)
def _generator_create(session: Session, project: ProjectState, req: GeneratorRequest) -> CommandOutcome:
    params: wire.GeneratorCreateParams = req.params
    if isinstance(params.spec, wire.RuleSpecDTO):
        return rule_generators().create(project, params)
    prepared = prepare_generator(
        project, params.kind, params.ref, params.spec, params.parameters, req.heights
    )
    placeable, spec, parameters = prepared.placeable, prepared.spec, prepared.parameters
    record = GeneratorRecord(
        guid=str(new_id()),
        ref=placeable.sha256,
        ref_kind=placeable.kind,
        name=params.name or placeable.definition.name,
        spec=spec,
        parameters=parameters,
        refs=placeable.refs,
    )
    keys = add_definitions(project, placeable)
    row = _new_row(
        project, GENERATOR_KIND, placement_rows.generator_text(record), project.active_variant_id(), None
    )
    run_keys, counts = regenerate(project, row, record, prepared.slots, edited_generator=False)
    return _run_reply(row.id, project, counts), frozenset(keys | run_keys | {(ENTITY, row.id)})


@command("generator.set", GeneratorRequest, lambda req: "Change a generator")
def _generator_set(session: Session, project: ProjectState, req: GeneratorRequest) -> CommandOutcome:
    params: wire.GeneratorSetParams = req.params
    row, record = generator_row(project, params.id)
    if isinstance(record.spec, RuleSpec) or isinstance(params.spec, wire.RuleSpecDTO):
        return rule_generators().set_(project, row, record, params)
    library = Library(project)
    placeable = library.placeable(record.ref, dict(record.refs))
    spec = record.spec if params.spec is None else spec_of(params.spec)
    _check_generator(project, placeable, spec)
    spec = _normalized(project, spec)
    parameters = record.parameters if params.parameters is None else parameters_of(params.parameters)
    library.flattened(placeable.sha256, placeable.refs, dict(parameters))
    slots = _slots(project, spec, heights_of(req.heights) if req.heights else None)
    flags = _flags(record.flags, errors.ALIGNMENT_MISSING, False)
    updated = replace(record, spec=spec, parameters=parameters, flags=flags)
    keys, counts = regenerate(project, row, updated, slots)
    return _run_reply(row.id, project, counts), frozenset(keys)


@command("generator.rerun_outdated", wire.GeneratorRerunParams, lambda req: "Run the outdated rules again")
def _generator_rerun_outdated(
    session: Session, project: ProjectState, req: wire.GeneratorRerunParams
) -> CommandOutcome:
    from coypu_server import rule_surroundings  # it reads the rule generators, which import this module

    return rule_surroundings.rerun_outdated(project)


@command("generator.delete", wire.GeneratorDeleteParams, lambda req: "Delete a generator")
def _generator_delete(
    session: Session, project: ProjectState, req: wire.GeneratorDeleteParams
) -> CommandOutcome:
    row, record = generator_row(project, req.id)
    outputs = outputs_of(project, row.id)
    platforms = {row.id: rule_generators().platforms_of(project, row.id)}
    keys = _drop(project, row.id)
    for output, _rec in outputs:
        keys |= _drop(project, output.id)
    if isinstance(record.spec, RuleSpec):  # T-287: the name boards of a platform go with it
        keys |= rule_generators().rerun_signs_of(project, record)
    keys |= rule_generators().follow_platforms(project, platforms)
    reply = wire.GeneratorDeleteResult(generator_id=row.id, revision=project.revision, deleted=len(outputs))
    return msgspec.to_builtins(reply), frozenset(keys)


# --- follow -------------------------------------------------------------------------------------------------


def follow_spans(project: ProjectState, spans: Iterable[SpanChange]) -> set[RowKey]:
    """Every object and array on an edited design, carried through the edit (ADR 0022 §6). Call it after the
    designs are stored: the arrays run on the new tracks."""
    keys: set[RowKey] = set()
    changes = tuple(spans)
    for change in changes:
        span = follow.Span(change.alignment_id, change.before, change.delta)
        keys |= _follow_one(project, span)
    keys |= place_labels().follow_spans(project, changes)  # T-275
    return keys | rule_generators().follow_spans(project, changes)  # T-197: the rule generators run again


def _clamped(spec: ArraySpec, start: float, end: float) -> ArraySpec:
    """A remapped range that lies past its track's end by no more than rounding is taken as the end."""
    s_from, s_to = spec.s_from, spec.s_to
    if end < s_to <= end + EDGE_TOLERANCE_M:
        s_to = end
    if start - EDGE_TOLERANCE_M <= s_from < start:
        s_from = start
    return replace(spec, s_from=s_from, s_to=s_to)


def _follow_one(project: ProjectState, span: follow.Span) -> set[RowKey]:
    alignment = alignment_of(project, span.alignment_id)
    keys: set[RowKey] = set()
    rows = sorted(project.design.items())
    for _id, row in rows:
        if row.kind != OBJECT_KIND:
            continue
        record = placement_rows.object_of(row.data)
        placement = record.placement
        if not isinstance(placement, LrsAnchor) or placement.alignment_id != span.alignment_id:
            continue
        if record.generator is not None and OVERRIDE_PLACEMENT not in record.overrides:
            continue  # its generator places it
        moved = follow.follow_placement(placement, span)
        assert isinstance(moved, LrsAnchor)
        out = alignment is None or follow.outside(moved.s, alignment.station_start, alignment.station_end)
        updated = replace(record, placement=moved, flags=_flags(record.flags, errors.STATION_OUTSIDE, out))
        keys |= _put(project, row, placement_rows.object_text(updated))
    for _id, row in rows:
        if row.kind != GENERATOR_KIND:
            continue
        record_g = placement_rows.generator_of(row.data)
        spec = record_g.spec
        if not isinstance(spec, ArraySpec) or spec.alignment != span.alignment_id:
            continue
        remapped = follow.follow_spec(spec, span)
        assert isinstance(remapped, ArraySpec)
        if alignment is None:
            continue
        remapped = _clamped(remapped, alignment.station_start, alignment.station_end)
        try:
            slots = generators.run(remapped, alignment=alignment)
            flags = _flags(record_g.flags, errors.STATION_OUTSIDE, False)
        except PlacementError:
            slots = None
            flags = _flags(record_g.flags, errors.STATION_OUTSIDE, True)
        updated_g = replace(record_g, spec=remapped, flags=flags)
        if slots is None:
            keys |= _put(project, row, placement_rows.generator_text(updated_g))
            continue
        run_keys, _counts = regenerate(project, row, updated_g, slots)
        keys |= run_keys
    return keys


def detach_design(project: ProjectState, design_id: str) -> set[RowKey]:
    """The objects and arrays on a design that is deleted: kept, and flagged, so an undo finds them as they
    were and the user can move them."""
    keys: set[RowKey] = set()
    for _id, row in sorted(project.design.items()):
        if row.kind == OBJECT_KIND:
            record = placement_rows.object_of(row.data)
            placement = record.placement
            if isinstance(placement, LrsAnchor) and placement.alignment_id == design_id:
                flagged = replace(record, flags=_flags(record.flags, errors.ALIGNMENT_MISSING, True))
                keys |= _put(project, row, placement_rows.object_text(flagged), edited=False)
        elif row.kind == GENERATOR_KIND:
            record_g = placement_rows.generator_of(row.data)
            if isinstance(record_g.spec, ArraySpec) and record_g.spec.alignment == design_id:
                flagged_g = replace(record_g, flags=_flags(record_g.flags, errors.ALIGNMENT_MISSING, True))
                keys |= _put(project, row, placement_rows.generator_text(flagged_g), edited=False)
    keys |= place_labels().detach_design(project, design_id)  # T-275
    return keys | rule_generators().detach_design(project, design_id)  # T-197
