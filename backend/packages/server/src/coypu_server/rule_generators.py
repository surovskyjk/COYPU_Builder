"""Rule generators (T-197, ADR 0022 §5): `generator.create` and `generator.set` with `kind: "rule"`,
`rule.list`, and the reruns a rule generator owes its inputs.

A rule generator names a layout rule (`coypu/layout/1`) by its SHA-256 and holds the user's inputs
(`RuleSpec`). Its run reads the designs it names, the active rule pack of the rule's mode (each limit the rule
reads, at the pack's top speed band) and its parameters, and gives an `ObjectSpec` per slot key. The objects
are matched by key, as T-191 matches an array's: a kept slot keeps its object, GUID and overrides, a new slot
gets a new object, a slot that is gone loses its object, and a suppressed slot makes none. Each object names
its own definition (the rule's role: a mast assembly, a contact wire, ...), recorded with its parts in the
generator's `refs` when it is made, so a reopen needs no catalogue.

A rule generator runs again in the same command when its inputs change:
- a design edit of a design it names: its ranges on that design are remapped through the span (ADR 0015 §6);
- a change of the active pack of its rule's mode (`rules.set_active`);
- a change of its parameters or inputs (`generator.set`);
- for the furniture of a platform (T-286): its platform made, set, moved or deleted (`follow_platforms`);
- for a signals rule, which reads the derived network of its mode (T-187): a junction of that mode placed, set
  or deleted, solved again inside a design edit, or flagged by a deleted track (`rerun_signals`);
- for a signs rule, which reads its designs' line speeds and the platforms on them (T-287): a line speed set
  or cleared, and a platform generator made, changed or deleted (`rerun_signs`). The signs generators run
  after every other one of a command but the furniture, so they read the platforms as that command leaves
  them, and the furniture keeps clear of the signs (T-292).

A rerun that the rule refuses (a pack that lacks a limit, a range now too short) keeps the objects and flags
the generator with the refusal's key; the next run that succeeds clears it. Creating or setting a generator
that the rule refuses is refused, and the project does not change.
"""

from __future__ import annotations

import math
import re
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from importlib import resources
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.checks.clearance import CLEARANCE
from coypu_design.checks.free_space import HALF_WIDTH, HEIGHT, LOW, STATION_WIDTH
from coypu_design.checks.platform_strip import SAFE_STRIP
from coypu_design.placement import errors, follow
from coypu_design.placement.assembly import is_sha256
from coypu_design.placement.item import LRS, Item
from coypu_design.rules.pack import RulePack
from coypu_design.structures.schema import WALL
from coypu_design.systems import CATALOGUE, free_space, layout
from coypu_design.systems import platform as platforms
from coypu_design.systems.engine import (
    LEFT,
    RIGHT,
    Beside,
    NotPlaced,
    ObjectSpec,
    Obstacle,
    OffsetRange,
    PlatformRange,
    PlatformSpan,
    RoleShape,
    RuleInputs,
    RuleRun,
    RuleSpec,
    TrackRange,
    run_rule,
    with_places,
)
from coypu_design.systems.layout import Layout, RuleError, load_layout
from coypu_design.systems.speeds import SpeedSection, speed_profile
from coypu_document import definitions, junction_rows, placement_rows
from coypu_document.definitions import DefinitionRecord
from coypu_document.design_tables import DesignRow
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
from coypu_model.anchor import LrsAnchor
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import check_view, junction_network, model_import, platform_obstacles
from coypu_server import placement_commands as placement
from coypu_server.commands import CommandOutcome, SpanChange
from coypu_server.errors import ProtocolError
from coypu_server.placement_scene import (
    Library,
    Placeable,
    alignment_of,
    godot_rows,
    instance_matrices,
    mesh_keys,
    poses,
    refusal,
    refused,
)
from coypu_server.placement_views import base_of, convert, require_project
from coypu_server.session import ProjectState, Session
from coypu_server.sources_wire import parameter_source

PACKAGE: Final = "coypu_design.systems"
KIND: Final = "rule"
DEFINITION_KIND: Final = layout.SCHEMA_KIND
DEFINITION_VERSION: Final = "1"
BUILTIN: Final = "builtin"
PROJECT: Final = "project"
RULE_FLAG_PREFIX: Final = "rule."
LAYOUT_SCHEMA: Final = re.compile(r"^schema:\s*coypu/layout/", re.MULTILINE)
PEEK_CHARS: Final = 4096
STRUCTURE_BAND_M: Final = 1.0e6
"""How far across the track a structure keeps a support off (T-264): the whole width, as a finite number."""
STANDING_M: Final = 2.6
"""The part of an item, from its foot up, that two items beside each other must not share (T-286): a lamp's
arm may reach over a bench."""

_PARSED: dict[str, Layout] = {}
_PARSED_LOCK = threading.Lock()


# --- the rules ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RuleEntry:
    record: DefinitionRecord
    layout: Layout


def record_of(text: str, rule: Layout) -> DefinitionRecord:
    return definitions.record_of(DEFINITION_KIND, rule.name, DEFINITION_VERSION, text)


@lru_cache(maxsize=1)
def builtin_rules() -> tuple[RuleEntry, ...]:
    """The example layout rules shipped in `coypu_design.systems/catalogue`, by file name."""
    folder = resources.files(PACKAGE) / CATALOGUE
    found: list[RuleEntry] = []
    for path in sorted(folder.iterdir(), key=lambda item: item.name):
        if not path.name.endswith(".yaml"):
            continue
        text = path.read_bytes().decode("utf-8")
        rule = load_layout(text, source=path.name)
        _remember(rule)
        found.append(RuleEntry(record_of(text, rule), rule))
    return tuple(found)


def _remember(rule: Layout) -> None:
    with _PARSED_LOCK:
        _PARSED[rule.sha256] = rule


def parsed(record: DefinitionRecord) -> Layout:
    """A layout record's rule, loaded once per hash."""
    with _PARSED_LOCK:
        found = _PARSED.get(record.sha256)
    if found is not None:
        return found
    try:
        rule = load_layout(record.text, source=record.name)
    except RuleError as exc:
        raise refusal(exc, ErrorCode.INTERNAL) from None
    _remember(rule)
    return rule


def looks_like_layout(text: str) -> bool:
    """Whether a definition's text declares `coypu/layout/...`, by its schema line (read without loading it,
    so a hostile file is refused by the layout loader with the layout's keys)."""
    return isinstance(text, str) and LAYOUT_SCHEMA.search(text[:PEEK_CHARS]) is not None


def rule_entry(project: ProjectState, ref: str) -> RuleEntry:
    """The layout rule `ref` names, by SHA-256 or by name: the project's own first, then the built-in ones."""
    own = [record for record in project.definitions.values() if record.kind == DEFINITION_KIND]
    if is_sha256(ref):
        for record in own:
            if record.sha256 == ref:
                return RuleEntry(record, parsed(record))
        for entry in builtin_rules():
            if entry.record.sha256 == ref:
                return entry
    else:
        named = sorted((record for record in own if record.name == ref), key=lambda record: record.sha256)
        if len(named) > 1:
            raise refused(
                ErrorCode.BAD_PARAMS,
                errors.AMBIGUOUS_NAME,
                f"the project holds {len(named)} layout rules named '{ref}': name one by its SHA-256",
                name=ref,
            )
        if named:
            return RuleEntry(named[0], parsed(named[0]))
        for entry in builtin_rules():
            if entry.layout.name == ref:
                return entry
    raise refused(ErrorCode.NOT_FOUND, layout.UNKNOWN_RULE, f"no layout rule is named '{ref}'", ref=ref)


def import_rule(project: ProjectState, text: str) -> tuple[wire.CatalogueImportResult, set[RowKey]]:
    """`catalogue.import` of a layout rule: loaded (refused with its `rule.*` key otherwise) and kept in the
    project by its hash."""
    try:
        rule = load_layout(text, source="import")
    except RuleError as exc:
        raise refusal(exc) from None
    record = record_of(text, rule)
    keys: set[RowKey] = set()
    if record.sha256 not in project.definitions:
        project.definitions[record.sha256] = record
        keys.add((DEFINITION, record.sha256))
    _remember(rule)
    reply = wire.CatalogueImportResult(
        name=rule.name,
        definition=DEFINITION_KIND,
        sha256=record.sha256,
        revision=project.revision,
        added=tuple(sorted(identity for _group, identity in keys)),
    )
    return reply, keys


# --- rule.list ----------------------------------------------------------------------------------------------


def rule_dto(rule: Layout, source: str) -> wire.RuleDTO:
    return wire.RuleDTO(
        name=rule.name,
        kind=rule.kind,
        mode=rule.mode,
        sha256=rule.sha256,
        source=source,
        available=rule.available,
        places=dict(rule.places),
        limits=rule.limits,
        parameters=tuple(
            wire.ParameterDTO(
                item.name,
                item.default,
                layout.DIMENSION_NAMES[item.dimension],
                item.text,
                parameter_source(rule.sources, item.name),
            )
            for item in rule.parameters
        ),
        licence=rule.licence,
        attribution=rule.attribution,
        description=rule.description,
        signal_type=rule.signal_type,
        optional=rule.optional,
        protection=rule.protection,
        deck_type=rule.deck_type,
    )


def handle_rule_list(
    session: Session, params: dict[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    project = require_project(session)
    req = convert(params, wire.RuleListParams)
    listed: list[wire.RuleDTO] = []
    seen: set[str] = set()
    own = sorted(
        (record for record in project.definitions.values() if record.kind == DEFINITION_KIND),
        key=lambda record: (record.name, record.sha256),
    )
    for record in own:
        listed.append(rule_dto(parsed(record), PROJECT))
        seen.add(record.sha256)
    for entry in builtin_rules():
        if entry.record.sha256 not in seen:
            listed.append(rule_dto(entry.layout, BUILTIN))
    kept = tuple(
        item
        for item in listed
        if (req.mode is None or item.mode == req.mode) and (req.kind is None or item.kind == req.kind)
    )
    return msgspec.to_builtins(wire.RuleListResult(rules=kept)), {}


# --- the spec on the wire -----------------------------------------------------------------------------------


def spec_of(dto: wire.RuleSpecDTO, rule_sha: str) -> RuleSpec:
    tracks = tuple(
        TrackRange(str(track.design), float(track.s_from), float(track.s_to)) for track in dto.inputs.tracks
    )
    for track in tracks:
        if not (math.isfinite(track.s_from) and math.isfinite(track.s_to)):
            raise refused(ErrorCode.BAD_PARAMS, layout.STATION_RANGE, "every station must be a finite number")
    offsets = tuple(
        OffsetRange(str(item.design), float(item.s_from), float(item.s_to), float(item.offset))
        for item in dto.inputs.offsets
    )
    for item in offsets:
        values = (item.s_from, item.s_to, item.offset)
        if not all(math.isfinite(value) for value in values) or item.s_from > item.s_to:
            raise refused(
                ErrorCode.BAD_PARAMS,
                layout.STATION_RANGE,
                "an offset range runs from s_from to s_to, finite numbers, with its finite offset",
                design=item.design,
            )
    clearance = dto.inputs.clearance
    if clearance is not None and not (math.isfinite(clearance) and clearance >= 0.0):
        raise refused(
            ErrorCode.BAD_PARAMS,
            layout.PARAMETER,
            "the clearance is a finite number of at least 0",
            parameter="clearance",
        )
    return RuleSpec(
        rule_sha,
        tracks,
        int(dto.inputs.side),
        dto.inputs.road,
        offsets,
        bool(dto.inputs.avoid),
        tuple(dict.fromkeys(str(role) for role in dto.inputs.roles)),
        tuple(sorted((str(role), str(ref)) for role, ref in dto.inputs.places.items())),
        None if clearance is None else float(clearance),
        str(dto.inputs.protection),
        str(dto.inputs.deck_type),
        dto.inputs.station_name.strip(),
    )


def effective(entry: RuleEntry, spec: RuleSpec) -> RuleEntry:
    """The entry with the spec's places over the rule's own (T-264)."""
    try:
        return replace(entry, layout=with_places(entry.layout, spec.places))
    except RuleError as exc:
        raise refusal(exc) from None


# --- a run --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Prepared:
    """A rule generator ready to run: its rule, the definition of each role, and the generator's refs."""

    entry: RuleEntry
    roles: Mapping[str, Placeable]
    refs: tuple[tuple[str, str], ...]


def prepare(project: ProjectState, entry: RuleEntry, refs: Mapping[str, str] | None) -> Prepared:
    """Resolve what each role places: by the hash `refs` recorded, else by its name now. Each must be placed
    on a track, except the furniture of a platform (T-286), which the rule stands on it."""
    library = Library(project)
    roles: dict[str, Placeable] = {}
    used: dict[str, str] = {}
    for role, ref in sorted(entry.layout.places.items()):
        target = ref if is_sha256(ref) or refs is None or ref not in refs else refs[ref]
        placeable = library.placeable(target, refs)
        assert placeable.root is not None
        if placeable.root.anchoring != LRS and entry.layout.kind != layout.PLATFORM_FURNITURE:
            raise refused(
                ErrorCode.BAD_PARAMS,
                errors.ANCHORING,
                f"the rule's '{role}' places '{placeable.definition.name}', which is not placed on a track",
                role=role,
            )
        roles[role] = placeable
        if not is_sha256(ref):
            used[ref] = placeable.sha256
        used.update(dict(placeable.refs))
    return Prepared(entry, roles, tuple(sorted(used.items())))


def role_parameters(roles: Mapping[str, Placeable] | None) -> dict[str, frozenset[str]]:
    """The parameters each role's definition declares (T-261), which a run passes it."""
    if roles is None:
        return {}
    return {
        role: frozenset(item.name for item in placeable.definition.parameters)
        for role, placeable in roles.items()
    }


def role_reaches(roles: Mapping[str, Placeable] | None) -> dict[str, float]:
    """The default `reach` of each role's definition that declares one (T-304). A definition that takes the
    `wire_offset` works its reach out of it, so it is left out."""
    reaches: dict[str, float] = {}
    for role, placeable in (roles or {}).items():
        declared = {item.name: item for item in placeable.definition.parameters}
        if "reach" in declared and "wire_offset" not in declared and not declared["reach"].is_text:
            reaches[role] = float(declared["reach"].default)
    return reaches


def role_texts(roles: Mapping[str, Placeable] | None) -> dict[str, dict[str, int]]:
    """The text parameters each role's definition declares, with their longest length (T-287)."""
    if roles is None:
        return {}
    return {
        role: {item.name: item.max_length for item in placeable.definition.parameters if item.is_text}
        for role, placeable in roles.items()
    }


def platform_spans(project: ProjectState, designs: Iterable[str]) -> tuple[PlatformSpan, ...]:
    """The platforms on `designs` (T-261): each object a platform rule placed there, by the station range its
    section covers, its edge, its back and its top. Its name is its generator's, unless that is only its
    rule's own (T-287)."""
    wanted = set(designs)
    kinds: dict[str, str | None] = {}
    found: list[PlatformSpan] = []
    for _id, row in sorted(project.design.items()):
        if row.kind != OBJECT_KIND:
            continue
        record = placement_rows.object_of(row.data)
        anchor = record.placement
        if record.generator is None or not isinstance(anchor, LrsAnchor) or anchor.alignment_id not in wanted:
            continue
        if record.generator not in kinds:
            kinds[record.generator] = _generator_kind(project, record.generator)
        if kinds[record.generator] != layout.PLATFORM:
            continue
        values = record.parameter_map()
        s_from, s_to = platforms.extent(anchor, float(values.get("length", 0.0)))
        sign = 1.0 if math.cos(anchor.heading_offset) >= 0.0 else -1.0
        back = anchor.y + sign * float(values.get("width", 0.0))
        name = _given_name(project, record.generator)
        found.append(PlatformSpan(anchor.alignment_id, s_from, s_to, anchor.y, back, anchor.z, name))
    return tuple(found)


def _given_name(project: ProjectState, generator_id: str) -> str:
    """The name someone gave a generator, or "" while it carries its rule's."""
    record = placement_rows.generator_of(project.design[generator_id].data)
    rule = project.definitions.get(record.ref)
    return "" if rule is not None and record.name == rule.name else record.name


def obstacles_of(project: ProjectState, designs: Iterable[str]) -> tuple[Obstacle, ...]:
    """What a support on `designs` avoids: the platforms (T-261), each over its station range and the band
    from its edge to its back, then the structures (T-264)."""
    wanted = set(designs)
    found = [
        Obstacle(item.design, item.s_from, item.s_to, item.y_edge, item.y_back, item.name)
        for item in platform_spans(project, wanted)
    ]
    return (*found, *structure_obstacles(project, wanted))


def platforms_of(project: ProjectState, generator_id: str) -> dict[str, PlatformRange]:
    """The platforms a generator placed (T-286), by design: empty when it is gone or places none."""
    if _generator_kind(project, generator_id) != layout.PLATFORM:
        return {}
    found: dict[str, PlatformRange] = {}
    for _row, record in placement.outputs_of(project, generator_id):
        anchor = record.placement
        if not isinstance(anchor, LrsAnchor):
            continue
        values = record.parameter_map()
        s_from, s_to = platforms.extent(anchor, float(values.get("length", 0.0)))
        side = LEFT if math.cos(anchor.heading_offset) >= 0.0 else RIGHT
        width = float(values.get("width", 0.0))
        found[anchor.alignment_id] = PlatformRange(
            anchor.alignment_id, side, s_from, s_to, side * anchor.y, anchor.z, width
        )
    return found


def platforms_under(project: ProjectState, records: Iterable[ObjectRecord]) -> dict[str, dict]:
    """The platforms of each generator that made one of `records`, for `follow_platforms` (T-286). Only a
    platform's own slot is looked at, so a move of anything else costs nothing."""
    held = {
        record.generator
        for record in records
        if record.generator is not None and (record.slot or "").startswith("platform@")
    }
    return {generator_id: platforms_of(project, generator_id) for generator_id in sorted(held)}


def _platforms_on(project: ProjectState, designs: Iterable[str]) -> tuple[PlatformRange, ...]:
    wanted = set(designs)
    found: list[PlatformRange] = []
    for row_id, row in sorted(project.design.items()):
        if row.kind == GENERATOR_KIND:
            placed = platforms_of(project, row_id)
            found.extend(item for design, item in sorted(placed.items()) if design in wanted)
    return tuple(found)


def shapes_of(
    project: ProjectState,
    roles: Mapping[str, Placeable],
    only: Iterable[str] | None = None,
    top: float = math.inf,
) -> dict[str, RoleShape]:
    """The shape of what each role (each of `only`, when given) places, with its own default parameters
    (T-286), from its meshes. Its `beside` goes from the top of rail up to `top` (T-304)."""
    library = Library(project)
    found: dict[str, RoleShape] = {}
    for role, placeable in roles.items():
        if only is not None and role not in only:
            continue
        flat = library.flattened(placeable.sha256, placeable.refs, {})
        parts, clipped = [], []
        for instance, key in zip(flat.instances, mesh_keys(project, flat), strict=True):
            record = library.record(instance.item_hash)
            assert record is not None
            item = library.parsed(record)
            assert isinstance(item, Item)
            mesh = project.placement.mesh(key, item, instance.parameters, model_import.loader(project))
            at = np.asarray(instance.local_transform, dtype=np.float64).reshape(4, 4)
            parts.append(mesh.positions.astype(np.float64) @ at[:3, :3].T + at[:3, 3])
            clipped.append(_between(parts[-1][mesh.indices.reshape(-1, 3)], 0.0, top))
        points = np.concatenate(parts)
        low, high = points.min(axis=0), points.max(axis=0)
        standing = points[points[:, 2] <= low[2] + STANDING_M]
        first, last = standing.min(axis=0), standing.max(axis=0)
        found[role] = RoleShape(
            flat.root.follows,
            *(float(value) for value in (low[0], high[0], low[1], high[1])),
            (float(first[0]), float(last[0]), float(first[1]), float(last[1])),
            _extent(np.concatenate(clipped)),
        )
    return found


def _between(triangles: np.ndarray, low: float, high: float) -> np.ndarray:
    """The corners of the parts of `triangles` (n, 3, 3) between two heights."""
    corners = triangles.reshape(-1, 3)
    found = [corners[(corners[:, 2] >= low) & (corners[:, 2] <= high)]]
    p, q = corners, np.roll(triangles, -1, axis=1).reshape(-1, 3)
    for level in (low, high):
        across = (p[:, 2] - level) * (q[:, 2] - level) < 0.0
        a, b = p[across], q[across]
        found.append(a + (b - a) * ((level - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None])
    return np.concatenate(found)


def _extent(points: np.ndarray) -> tuple[float, float, float, float, float, float] | None:
    if len(points) == 0:
        return None
    low, high = points.min(axis=0).tolist(), points.max(axis=0).tolist()
    return (low[0], high[0], low[1], high[1], low[2], high[2])


BESIDE_KINDS: Final = (*free_space.WAYSIDE, layout.CATENARY, layout.PLATFORM_FURNITURE)
"""The kinds whose objects keep clear of a track by the limits of `Beside`."""


def beside_of(project: ProjectState, rule: Layout, spec: RuleSpec, pack: RulePack | None) -> Beside | None:
    """What the active pack asks of the rule's objects beside a track (T-304), at the pack's top speed band;
    None when it gives neither a free space nor a safe strip and no platform lies near, which an object keeps
    off with every pack and with none (T-317). The station ranges and the tracks are those of the mode in the
    variant of the rule's designs; the platforms of a support those of its own designs, and of any other
    object those of every track of the variant."""
    if rule.kind not in BESIDE_KINDS:
        return None
    variant = next((project.design_entry(design).variant_id for design in spec.designs()), None)
    platforms: tuple[PlatformSpan, ...] = ()
    if rule.kind == layout.CATENARY:
        platforms = platform_spans(project, spec.designs())
    elif rule.kind in free_space.WAYSIDE:
        platforms = platform_spans(
            project,
            [key for key, entry in project.alignment_designs().items() if entry.variant_id == variant],
        )
    held = {item.design: alignment_of(project, item.design) for item in platforms}
    alone = Beside(platforms=platforms, tracks={k: v for k, v in held.items() if v is not None})
    if pack is None:
        return alone if platforms else None
    speed = pack.top_speed_kmh
    half, station, height, low, strip = (
        pack.limit(name, rule.mode, speed) for name in (HALF_WIDTH, STATION_WIDTH, HEIGHT, LOW, SAFE_STRIP)
    )
    if half is None and strip is None:
        return alone if platforms else None
    entries = {
        design_id: entry
        for design_id, entry in project.alignment_designs().items()
        if entry.variant_id == variant and str(entry.design.mode) == rule.mode
    }
    tracks = {design_id: alignment_of(project, design_id) for design_id in entries}
    return Beside(
        half,
        station,
        height,
        low or 0.0,
        pack.gauge(rule.mode, speed),
        pack.limit(CLEARANCE, rule.mode, speed) or 0.0,
        pack.widening_of(rule.mode, speed),
        strip,
        {design_id: tuple(entry.station_ranges) for design_id, entry in entries.items()},
        {design_id: alignment for design_id, alignment in tracks.items() if alignment is not None},
        platforms,
    )


def structure_obstacles(project: ProjectState, designs: Iterable[str]) -> tuple[Obstacle, ...]:
    """The structures on `designs` (T-264), each over its station range: a wall over its own side, from its
    face (`offset_m`, else the axis) outwards, a noise wall from its face to its back, and any other structure
    (a bridge, a tunnel, a culvert, an imported model) over the whole width of the track."""
    from coypu_server import structure_scene

    found: list[Obstacle] = []
    for design in sorted(set(designs)):
        for _row, record in structure_scene.structures_of(project, design):
            if not structure_scene.is_shown(record):
                continue
            y_from, y_to = -STRUCTURE_BAND_M, STRUCTURE_BAND_M
            try:
                both = structure_scene.placed(project, record)
            except ProtocolError:
                both = None
            if both is not None and both[0].family.kind == WALL:
                params = both[1]
                side = 1.0 if float(params.get("side", 1.0)) >= 0.0 else -1.0
                face = float(params.get("offset_m", 0.0))
                noise = "offset_m" in params
                back = face + float(params.get("thickness_m", 0.0)) if noise else STRUCTURE_BAND_M
                y_from, y_to = side * face, side * back
            found.append(Obstacle(design, record.s_from, record.s_to, y_from, y_to, record.name))
    return tuple(found)


def _generator_kind(project: ProjectState, generator_id: str) -> str | None:
    row = project.design.get(generator_id)
    if row is None or row.kind != GENERATOR_KIND:
        return None
    record = placement_rows.generator_of(row.data)
    found = project.definitions.get(record.ref)
    if found is None or found.kind != DEFINITION_KIND:
        return None
    return parsed(found).kind


def inputs_of(
    project: ProjectState,
    rule: Layout,
    spec: RuleSpec,
    parameters: Mapping[str, float],
    *,
    active_only: bool,
    roles: Mapping[str, Placeable] | None = None,
    generator: str | None = None,
) -> RuleInputs:
    """What a run reads: the designs the spec names (of the active variant when `active_only`), their modes,
    the active pack's value of each limit the rule reads, at the pack's top speed band, and for a signals rule
    the derived network of its mode. The network is derived from the rows as they are now, never from the
    cache, which is keyed by the revision and so cannot see what the command has changed so far. T-261: the
    parameters each role's definition takes, and the platforms a support avoids when the spec asks it to.
    T-287: for a signs rule, each design's speed profile and the platforms on them. T-292: for the furniture
    of a platform, what stands there already that `generator`, the one that runs, did not place."""
    alignments = {}
    modes = {}
    speeds: dict[str, tuple[SpeedSection, ...]] = {}
    signs = rule.kind == layout.SIGNS
    pack = check_view.active_packs(project).get(rule.mode)
    variant = project.active_variant_id()
    for design in spec.designs():
        entry = project.design_entry(design)
        if entry is None or (active_only and entry.variant_id != variant):
            raise refused(
                ErrorCode.NOT_FOUND,
                layout.TRACK_MISSING,
                f"no design '{design}' in the active variant",
                design=design,
            )
        alignment = alignment_of(project, design)
        if alignment is None:
            raise refused(
                ErrorCode.BAD_PARAMS,
                layout.TRACK_MISSING,
                f"the design '{design}' cannot be built",
                design=design,
            )
        alignments[design] = alignment
        modes[design] = str(entry.design.mode)
        if signs and pack is not None:
            speeds[design] = speed_profile(pack, rule.mode, alignment, entry.line_speed_kmh)
    names = (*rule.limits, layout.EQUIPMENT_DISTANCE) if rule.kind == layout.CROSSING else rule.limits
    limits = {
        name: None if pack is None else pack.limit(name, rule.mode, pack.top_speed_kmh) for name in names
    }
    network = junction_network.derive(project, rule.mode).network if rule.kind == layout.SIGNALS else None
    obstacles = obstacles_of(project, spec.designs()) if spec.avoid else ()
    furniture = rule.kind == layout.PLATFORM_FURNITURE
    beside = beside_of(project, rule, spec, pack)
    held = None if furniture else (*free_space.WAYSIDE.get(rule.kind, ()), "station_name", "mast")
    top = math.inf
    if beside is not None and beside.height is not None and rule.kind == layout.CATENARY:
        top = beside.height
    under = _platforms_on(project, spec.designs()) if furniture else ()
    return RuleInputs(
        spec,
        alignments,
        modes,
        limits,
        dict(parameters),
        network,
        role_parameters(roles),
        obstacles,
        under,
        shapes_of(project, roles, held, top) if roles and (furniture or beside is not None) else {},
        role_texts(roles),
        speeds,
        platform_spans(project, spec.designs()) if signs else (),
        platform_obstacles.standing_on(project, under, alignments, generator) if under else (),
        beside,
        role_reaches(roles),
    )


def run_of(
    project: ProjectState,
    rule: Layout,
    spec: RuleSpec,
    parameters: Mapping[str, float],
    *,
    active_only: bool = True,
    roles: Mapping[str, Placeable] | None = None,
    generator: str | None = None,
) -> RuleRun:
    """The rule's run on the project as it is now; a refusal is a `ProtocolError` with the rule's key."""
    inputs = inputs_of(
        project, rule, spec, parameters, active_only=active_only, roles=roles, generator=generator
    )
    try:
        return run_rule(rule, inputs)
    except RuleError as exc:
        raise refusal(exc) from None


@dataclass(frozen=True)
class Counts:
    kept: int = 0
    updated: int = 0
    created: int = 0
    deleted: int = 0


def _stamped(project: ProjectState, record: GeneratorRecord) -> GeneratorRecord:
    from coypu_server import rule_surroundings  # it reads this module

    return rule_surroundings.stamped(project, record)


def regenerate(
    project: ProjectState,
    generator: DesignRow,
    record: GeneratorRecord,
    run: RuleRun,
    roles: Mapping[str, Placeable],
    *,
    edited_generator: bool = True,
) -> tuple[set[RowKey], Counts]:
    """Store the generator and match its objects with the run's slots by key: a kept slot keeps its object
    (its id, GUID and overrides), a slot that is gone loses its object, a new slot gets a new one, and a
    suppressed slot makes none. Each object takes its role's definition and the run's placement and
    parameters, except a placement or parameters the user overrode."""
    record = _stamped(project, record)
    keys = placement._put(project, generator, placement_rows.generator_text(record), edited=edited_generator)
    suppressed = set(record.suppressed)
    previous = {rec.slot: (row, rec) for row, rec in placement.outputs_of(project, generator.id) if rec.slot}
    kept = updated = created = 0
    for key, spec in run.slots.items():
        if key in suppressed:
            continue
        chosen = roles[spec.role]
        found = previous.get(key)
        if found is None:
            new = _object(record, generator.id, key, spec, chosen)
            row = placement._new_row(
                project, OBJECT_KIND, placement_rows.object_text(new), generator.variant_id, generator.id
            )
            keys.add((ENTITY, row.id))
            created += 1
            continue
        row, rec = found
        placed = rec.placement if OVERRIDE_PLACEMENT in rec.overrides else spec.placement
        parameters = rec.parameters if OVERRIDE_PARAMETERS in rec.overrides else spec.parameters
        clean = placement._flags(rec.flags, errors.STATION_OUTSIDE, False)
        changed = replace(
            rec,
            ref=chosen.sha256,
            ref_kind=chosen.kind,
            refs=chosen.refs,
            placement=placed,
            parameters=parameters,
            flags=placement._flags(clean, errors.ALIGNMENT_MISSING, False),
            text=spec.text,
        )
        written = placement._put(project, row, placement_rows.object_text(changed))
        if written:
            updated += 1
            keys |= written
        else:
            kept += 1
    gone = [
        row.id for key, (row, _rec) in sorted(previous.items()) if key not in run.slots or key in suppressed
    ]
    for object_id in gone:
        keys |= placement._drop(project, object_id)
    return keys, Counts(kept, updated, created, len(gone))


def _object(record: GeneratorRecord, generator_id: str, key: str, spec: ObjectSpec, chosen: Placeable):
    return ObjectRecord(
        guid=str(new_id()),
        ref=chosen.sha256,
        ref_kind=chosen.kind,
        name=f"{record.name} {spec.role}",
        placement=spec.placement,
        parameters=spec.parameters,
        refs=chosen.refs,
        generator=generator_id,
        slot=key,
        text=spec.text,
    )


def _not_placed(run: RuleRun) -> tuple[wire.NotPlacedDTO, ...]:
    return _reports(run.not_placed)


def _reports(items: Iterable[NotPlaced]) -> tuple[wire.NotPlacedDTO, ...]:
    return tuple(
        wire.NotPlacedDTO(slot=item.slot, key=item.key, message=item.message, args=dict(item.args))
        for item in items
    )


def _reply(generator_id: str, project: ProjectState, counts: Counts, run: RuleRun) -> dict[str, Any]:
    reply = wire.GeneratorRunResult(
        generator_id=generator_id,
        revision=project.revision,
        kept=counts.kept,
        updated=counts.updated,
        created=counts.created,
        deleted=counts.deleted,
        not_placed=_not_placed(run),
        moved=_reports(run.moved),
    )
    return msgspec.to_builtins(reply)


def _add_definitions(project: ProjectState, prepared: Prepared) -> set[RowKey]:
    keys: set[RowKey] = set()
    record = prepared.entry.record
    if record.sha256 not in project.definitions:
        project.definitions[record.sha256] = record
        keys.add((DEFINITION, record.sha256))
    for placeable in prepared.roles.values():
        keys |= placement.add_definitions(project, placeable)
    return keys


def _parameters(rule: Layout, raw: Mapping[str, float]) -> tuple[tuple[str, float], ...]:
    values = placement.parameters_of(raw)
    try:
        rule.values(dict(values))
    except RuleError as exc:
        raise refusal(exc) from None
    return values


def _clear_rule_flags(flags: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(flag for flag in flags if not flag.startswith(RULE_FLAG_PREFIX)))


# --- generator.preview of a rule (T-198) --------------------------------------------------------------------


def preview_work(project: ProjectState, req: wire.GeneratorPreviewParams) -> tuple[dict[str, Any], dict]:
    """The ghost of a rule generator: the run `generator.create` would make for the same inputs, nothing
    written. It is prepared exactly as the create is, so a refusal carries the same key; each slot's instances
    are grouped by mesh key in slot order, and the places the rule could not fill come as `not_placed`."""
    dto = req.spec
    assert isinstance(dto, wire.RuleSpecDTO)
    if req.kind != KIND:
        raise refused(
            ErrorCode.BAD_PARAMS, errors.GENERATOR_KIND, f"kind is '{req.kind}' but the spec is 'rule'"
        )
    entry = rule_entry(project, dto.rule)
    if req.ref and req.ref not in (dto.rule, entry.record.sha256, entry.layout.name):
        raise refused(
            ErrorCode.BAD_PARAMS,
            layout.INPUTS,
            "a rule generator's ref is empty or names its rule",
            ref=req.ref,
        )
    spec = spec_of(dto, entry.record.sha256)
    parameters = _parameters(entry.layout, req.parameters)
    prepared = prepare(project, effective(entry, spec), None)
    run = run_of(project, entry.layout, spec, dict(parameters), roles=prepared.roles)
    library = Library(project)
    flats = [
        library.flattened(
            prepared.roles[item.role].sha256, prepared.roles[item.role].refs, dict(item.parameters)
        )
        for item in run.slots.values()
    ]
    world, ok = poses(
        project,
        [(item.placement, flat.root.follows) for item, flat in zip(run.slots.values(), flats, strict=True)],
    )
    by_key: dict[str, tuple[list[str], list[np.ndarray]]] = {}
    for index, (key, flat) in enumerate(zip(run.slots, flats, strict=True)):
        if not ok[index]:
            continue
        for mesh_key, matrix in zip(
            mesh_keys(project, flat), instance_matrices(flat, world[index]), strict=True
        ):
            held_slots, held = by_key.setdefault(mesh_key, ([], []))
            held_slots.append(key)
            held.append(matrix)
    groups: list[wire.SlotGroupDTO] = []
    stacked: list[np.ndarray] = []
    first = 0
    for mesh_key in sorted(by_key):
        held_slots, held = by_key[mesh_key]
        groups.append(
            wire.SlotGroupDTO(mesh_key=mesh_key, first=first, count=len(held), slots=tuple(held_slots))
        )
        stacked.extend(held)
        first += len(held)
    rows = godot_rows(np.stack(stacked), base_of(project)) if stacked else np.zeros((0, 12), dtype="<f4")
    reply = wire.GeneratorPreviewResult(
        seq=req.seq,
        slots=tuple(run.slots),
        groups=tuple(groups),
        not_placed=_not_placed(run),
        moved=_reports(run.moved),
    )
    return msgspec.to_builtins(reply), {"transforms": rows}


# --- the commands -------------------------------------------------------------------------------------------


def create(project: ProjectState, params: wire.GeneratorCreateParams) -> CommandOutcome:
    """`generator.create` of a rule: refused, with nothing changed, when the rule refuses its inputs."""
    dto = params.spec
    assert isinstance(dto, wire.RuleSpecDTO)
    if params.kind != KIND:
        raise refused(
            ErrorCode.BAD_PARAMS, errors.GENERATOR_KIND, f"kind is '{params.kind}' but the spec is 'rule'"
        )
    entry = rule_entry(project, dto.rule)
    if params.ref and params.ref not in (dto.rule, entry.record.sha256, entry.layout.name):
        raise refused(
            ErrorCode.BAD_PARAMS,
            layout.INPUTS,
            "a rule generator's ref is empty or names its rule",
            ref=params.ref,
        )
    spec = spec_of(dto, entry.record.sha256)
    parameters = _parameters(entry.layout, params.parameters)
    prepared = prepare(project, effective(entry, spec), None)
    run = run_of(project, entry.layout, spec, dict(parameters), roles=prepared.roles)
    keys = _add_definitions(project, prepared)
    record = GeneratorRecord(
        guid=str(new_id()),
        ref=entry.record.sha256,
        ref_kind=DEFINITION_KIND,
        name=params.name or entry.layout.name,
        spec=spec,
        parameters=parameters,
        refs=prepared.refs,
    )
    row = placement._new_row(
        project, GENERATOR_KIND, placement_rows.generator_text(record), project.active_variant_id(), None
    )
    run_keys, counts = regenerate(project, row, record, run, prepared.roles, edited_generator=False)
    keys |= rerun_signs_of(project, record)
    run_keys |= follow_platforms(project, {row.id: {}})
    return _reply(row.id, project, counts, run), frozenset(keys | run_keys | {(ENTITY, row.id)})


def set_(project: ProjectState, row: DesignRow, record: GeneratorRecord, params: wire.GeneratorSetParams):
    """`generator.set` of a rule generator: new parameters or inputs, or a new rule, run again and matched."""
    spec = record.spec
    if params.spec is not None and not isinstance(params.spec, wire.RuleSpecDTO):
        raise refused(ErrorCode.BAD_PARAMS, errors.GENERATOR_KIND, "a rule generator takes a 'rule' spec")
    if not isinstance(spec, RuleSpec):
        raise refused(ErrorCode.BAD_PARAMS, errors.GENERATOR_KIND, f"the generator is an {record.kind}")
    entry = rule_entry(project, spec.rule if params.spec is None else params.spec.rule)
    same_rule = entry.record.sha256 == record.ref
    if params.spec is not None:
        spec = spec_of(params.spec, entry.record.sha256)
    raw = dict(record.parameters) if params.parameters is None else params.parameters
    parameters = _parameters(entry.layout, raw)
    prepared = prepare(project, effective(entry, spec), dict(record.refs) if same_rule else None)
    run = run_of(project, entry.layout, spec, dict(parameters), roles=prepared.roles, generator=row.id)
    keys = _add_definitions(project, prepared)
    flags = _clear_rule_flags(placement._flags(record.flags, errors.ALIGNMENT_MISSING, False))
    updated = replace(
        record,
        ref=entry.record.sha256,
        spec=spec,
        parameters=parameters,
        refs=prepared.refs,
        flags=flags,
    )
    before = {row.id: platforms_of(project, row.id)}
    run_keys, counts = regenerate(project, row, updated, run, prepared.roles)
    keys |= rerun_signs_of(project, record, updated)
    run_keys |= follow_platforms(project, before)
    return _reply(row.id, project, counts, run), frozenset(keys | run_keys)


# --- the reruns ---------------------------------------------------------------------------------------------


def _rule_generators(project: ProjectState) -> list[tuple[DesignRow, GeneratorRecord]]:
    """The project's rule generators by id, those that read the platforms after the others, because a platform
    generator of the same command may have moved them: the signs (T-287), then the furniture (T-286), which
    keeps clear of what stands on its platform, the signs too (T-292)."""
    found = []
    for _id, row in sorted(project.design.items()):
        if row.kind != GENERATOR_KIND:
            continue
        record = placement_rows.generator_of(row.data)
        if isinstance(record.spec, RuleSpec):
            found.append((row, record))
    return sorted(found, key=lambda pair: _RUN_LAST.get(_kind_of(project, pair[1]) or "", 0))


_RUN_LAST: Final[Mapping[str, int]] = {layout.SIGNS: 1, layout.PLATFORM_FURNITURE: 2}


def _kind_of(project: ProjectState, record: GeneratorRecord) -> str | None:
    found = project.definitions.get(record.ref)
    return parsed(found).kind if found is not None and found.kind == DEFINITION_KIND else None


def _is_furniture(project: ProjectState, record: GeneratorRecord) -> bool:
    return _kind_of(project, record) == layout.PLATFORM_FURNITURE


def follow_platforms(project: ProjectState, before: Mapping[str, Mapping[str, PlatformRange]]) -> set[RowKey]:
    """The furniture of every platform of the generators in `before`, run again in the same command (T-286).
    `before` holds each generator's platforms as they were (`platforms_of`); the furniture whose range lay on
    one that moved away or changed its side goes with it. The furniture of a platform that is gone is kept and
    flagged, as every refused rerun is."""
    keys: set[RowKey] = set()
    for generator_id, held in before.items():
        now = platforms_of(project, generator_id)
        for row, record in _rule_generators(project):
            spec = record.spec
            assert isinstance(spec, RuleSpec)
            if not _is_furniture(project, record):
                continue
            moved = _with_platforms(spec, held, now)
            if moved is not None:
                keys |= rerun(project, row, replace(record, spec=moved))
    return keys


def _with_platforms(
    spec: RuleSpec, before: Mapping[str, PlatformRange], now: Mapping[str, PlatformRange]
) -> RuleSpec | None:
    """The furniture's spec after its platforms changed, or None when it stands on none of them."""

    def under(track: TrackRange, item: PlatformRange | None) -> bool:
        return item is not None and item.s_from < track.s_to and track.s_from < item.s_to

    touched = False
    side = spec.side
    tracks = []
    for track in spec.tracks:
        old, new = before.get(track.design), now.get(track.design)
        was = under(track, old) and old is not None and old.side == spec.side
        if was and new is not None:
            side = new.side
            if not under(track, new):
                track = replace(track, s_from=new.s_from, s_to=new.s_to)
        touched = touched or was or (under(track, new) and new is not None and new.side == spec.side)
        tracks.append(track)
    return replace(spec, side=side, tracks=tuple(tracks)) if touched else None


def rerun_furniture(project: ProjectState) -> set[RowKey]:
    """Every furniture generator, run again (T-286)."""
    found = [pair for pair in _rule_generators(project) if _is_furniture(project, pair[1])]
    keys: set[RowKey] = set()
    for row, record in found:
        keys |= rerun(project, row, record)
    return keys


def rerun(
    project: ProjectState, row: DesignRow, record: GeneratorRecord, *, only_changed: bool = False
) -> set[RowKey]:
    """Run a rule generator again on its stored spec: matched by slot when the rule accepts it; when it
    refuses, the objects are kept and the generator is flagged with the refusal's key. With `only_changed` a
    run that would place what stands there already writes nothing (T-304): the slots of a copied variant name
    the designs of the first, so a rerun would replace every object there."""
    assert isinstance(record.spec, RuleSpec)
    record_def = project.definitions.get(record.ref)
    if (
        record_def is not None
        and parsed(record_def).kind == layout.SIGNALS
        and row.variant_id != project.active_variant_id()
    ):
        return set()  # the derived network is the active variant's: another variant's signals wait for it
    try:
        if record_def is None:
            raise refused(ErrorCode.NOT_FOUND, layout.UNKNOWN_RULE, "the generator's rule is missing")
        entry = RuleEntry(record_def, parsed(record_def))
        prepared = prepare(project, effective(entry, record.spec), dict(record.refs))
        run = run_of(
            project,
            entry.layout,
            record.spec,
            dict(record.parameters),
            active_only=False,
            roles=prepared.roles,
            generator=row.id,
        )
    except ProtocolError as exc:
        flagged = replace(
            record, flags=tuple(sorted({*_clear_rule_flags(record.flags), exc.key or "rule.refused"}))
        )
        return placement._put(project, row, placement_rows.generator_text(flagged))
    clean = replace(record, flags=_clear_rule_flags(record.flags))
    if only_changed and clean.flags == record.flags and _placed_already(project, row, run):
        seen = placement_rows.generator_text(_stamped(project, record))
        return placement._put(project, row, seen, edited=False)
    keys, _counts = regenerate(project, row, clean, run, prepared.roles)
    return keys


def _placed_already(project: ProjectState, row: DesignRow, run: RuleRun) -> bool:
    """Whether the generator's objects are the run's: each role, placement, parameters and text, whatever the
    slots are called."""
    stands = [
        ((record.slot or "").split("@")[0], record.placement, record.parameters, record.text)
        for _output, record in placement.outputs_of(project, row.id)
    ]
    wanted = [
        (key.split("@")[0], item.placement, item.parameters, item.text) for key, item in run.slots.items()
    ]
    return sorted(map(repr, stands)) == sorted(map(repr, wanted))


def _remapped(project: ProjectState, spec: RuleSpec, span: follow.Span) -> RuleSpec:
    alignment = alignment_of(project, span.alignment_id)
    tracks = []
    for track in spec.tracks:
        if track.design != span.alignment_id:
            tracks.append(track)
            continue
        s_from, s_to = follow.remap(track.s_from, span), follow.remap(track.s_to, span)
        if alignment is not None:
            start, end = alignment.station_start, alignment.station_end
            if end < s_to <= end + placement.EDGE_TOLERANCE_M:
                s_to = end
            if start - placement.EDGE_TOLERANCE_M <= s_from < start:
                s_from = start
        tracks.append(replace(track, s_from=s_from, s_to=s_to))
    return replace(spec, tracks=tuple(tracks))


def follow_spans(project: ProjectState, spans: Iterable[SpanChange]) -> set[RowKey]:
    """Every rule generator that reads an edited design: its ranges on that design remapped through the span,
    then run again, in the same command (ADR 0022 §6)."""
    changes = [follow.Span(change.alignment_id, change.before, change.delta) for change in spans]
    if not changes:
        return set()
    keys: set[RowKey] = set()
    for row, record in _rule_generators(project):
        spec = record.spec
        assert isinstance(spec, RuleSpec)
        touched = [span for span in changes if span.alignment_id in spec.designs()]
        if not touched:
            continue
        for span in touched:
            spec = _remapped(project, spec, span)
        keys |= rerun(project, row, replace(record, spec=spec))
    return keys


def rerun_mode(project: ProjectState, mode: str) -> set[RowKey]:
    """Every rule generator whose rule serves `mode`, run again: the active pack of the mode changed."""
    keys: set[RowKey] = set()
    for row, record in _rule_generators(project):
        record_def = project.definitions.get(record.ref)
        if record_def is None or parsed(record_def).mode != mode:
            continue
        keys |= rerun(project, row, record)
    return keys


def rerun_signals(project: ProjectState, modes: Iterable[str], *, ran: Iterable[str] = ()) -> set[RowKey]:
    """Every signals generator of the active variant whose rule serves one of `modes`, run again in the same
    command: a junction of the mode changed, so the derived network did. A generator that reads a design in
    `ran` is left alone: `follow_spans` ran it on those designs' spans after the junctions were solved."""
    wanted = set(modes)
    if not wanted:
        return set()
    done = set(ran)
    variant = project.active_variant_id()
    keys: set[RowKey] = set()
    for row, record in _rule_generators(project):
        record_def = project.definitions.get(record.ref)
        if record_def is None or row.variant_id != variant:
            continue
        rule = parsed(record_def)
        spec = record.spec
        assert isinstance(spec, RuleSpec)
        if rule.kind != layout.SIGNALS or rule.mode not in wanted or done.intersection(spec.designs()):
            continue
        keys |= rerun(project, row, record)
    return keys


def rerun_signs(
    project: ProjectState, designs: Iterable[str], kinds: Iterable[str] = (layout.SIGNS,)
) -> set[RowKey]:
    """Every signs generator (each of `kinds`) that reads one of `designs`, run again in the same command
    (T-287): the design's line speed, a platform on it or its station ranges changed."""
    wanted = set(designs)
    keys: set[RowKey] = set()
    for row, record in _rule_generators(project):
        spec = record.spec
        assert isinstance(spec, RuleSpec)
        if wanted.intersection(spec.designs()) and _kind_of(project, record) in kinds:
            keys |= rerun(project, row, record, only_changed=True)
    return keys


def rerun_signs_of(project: ProjectState, *records: GeneratorRecord) -> set[RowKey]:
    """The signs and the catenary generators on the tracks of a platform generator that was made, changed or
    deleted (its record before and after); none for a generator of another kind."""
    designs: set[str] = set()
    for record in records:
        if isinstance(record.spec, RuleSpec) and _kind_of(project, record) == layout.PLATFORM:
            designs.update(record.spec.designs())
    return rerun_signs(project, designs, (layout.SIGNS, layout.CATENARY)) if designs else set()


def junction_modes(project: ProjectState, junction_ids: Iterable[str]) -> set[str]:
    """The modes of the junctions `junction_ids`: each one's main track's mode. A junction or a track that is
    gone has none."""
    found: set[str] = set()
    for junction_id in junction_ids:
        row = project.design.get(junction_id)
        if row is None or row.kind != junction_rows.JUNCTION_KIND:
            continue
        entry = project.design_entry(junction_rows.junction_of(row.data).placement.main)
        if entry is not None:
            found.add(str(entry.design.mode))
    return found


def detach_design(project: ProjectState, design_id: str) -> set[RowKey]:
    """Every rule generator that reads a deleted design: kept and flagged, so an undo finds it as it was."""
    keys: set[RowKey] = set()
    for row, record in _rule_generators(project):
        spec = record.spec
        assert isinstance(spec, RuleSpec)
        if design_id in spec.designs():
            flagged = replace(record, flags=placement._flags(record.flags, errors.ALIGNMENT_MISSING, True))
            keys |= placement._put(project, row, placement_rows.generator_text(flagged), edited=False)
    return keys
