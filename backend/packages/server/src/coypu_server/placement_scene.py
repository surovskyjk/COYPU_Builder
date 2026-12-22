"""The placed objects of a project as the server serves them (T-191, ADR 0022): the definitions they name,
their world poses and their instance transforms.

A definition is found by its SHA-256 or its name: the project's own definitions first, then the built-in
catalogue. An object names its definition by hash and every definition its assembly names (`refs`), so it is
resolved from the project alone. An object is posed by its anchor: on its track (`lrs.frames`, by its item's
`follows`) or in the world. Its instances are its flattened items, each posed in the object's frame, sent as a
3 x 4 transform from the item's frame to Godot axes relative to the base point (float64 here, float32 on the
wire).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from coypu_design.alignment.alignment_design import Infeasible
from coypu_design.placement import errors
from coypu_design.placement import snap as snapping
from coypu_design.placement.assembly import Definitions, Flattened, flatten_full, is_sha256
from coypu_design.placement.errors import PlacementError
from coypu_design.placement.item import Item, ParamValue
from coypu_design.placement.pose import as_matrix, lrs_poses, world_pose
from coypu_document import placement_rows
from coypu_document.definitions import DefinitionRecord
from coypu_document.design_tables import DesignRow
from coypu_document.placement_rows import GeneratorRecord, ObjectRecord
from coypu_kernel.crs import BasePoint
from coypu_kernel.geometry.alignment import Alignment
from coypu_model.anchor import LrsAnchor, Placement, WorldAnchor
from coypu_protocol.messages import ErrorCode
from coypu_server import placement_catalogue as catalogue
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.session import ProjectState

GODOT_AXES = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])
"""(E, N, H) to Godot (x, y, z) = (E, H, −N)."""


def refusal(exc: PlacementError, code: ErrorCode = ErrorCode.BAD_PARAMS) -> ProtocolError:
    return ProtocolError(code, exc.message, key=exc.key, args=exc.args_map)


def refused(code: ErrorCode, key: str, message: str, **args: str | int | float) -> ProtocolError:
    return ProtocolError(code, message, key=key, args=args)


@dataclass(frozen=True)
class Placeable:
    """A definition ready to place: its hash, the definition, every definition record it needs (its own
    included) by hash, and the hash of every name its parts use."""

    sha256: str
    definition: Definitions
    records: Mapping[str, DefinitionRecord]
    refs: tuple[tuple[str, str], ...] = ()
    root: Item | None = None

    @property
    def kind(self) -> str:
        return "item" if isinstance(self.definition, Item) else "assembly"


@dataclass
class Library:
    """The definitions one project can place: its own, then the built-in catalogue."""

    project: ProjectState

    def record(self, sha256: str) -> DefinitionRecord | None:
        found = self.project.definitions.get(sha256)
        # a junction family (T-187) or an imported model (T-192) is not an item or an assembly to place
        if found is not None and found.kind in placement_rows.DEFINITION_KINDS:
            return found
        entry = catalogue.builtin().get(sha256)
        return None if entry is None else entry.record

    def named(self, kinds: Iterable[str], name: str) -> DefinitionRecord | None:
        kinds = tuple(kinds)
        own = sorted(
            (
                record
                for record in self.project.definitions.values()
                if record.name == name and record.kind in kinds
            ),
            key=lambda record: record.sha256,
        )
        if len(own) > 1:
            raise refused(
                ErrorCode.BAD_PARAMS,
                errors.AMBIGUOUS_NAME,
                f"the project holds {len(own)} definitions named '{name}': name one by its SHA-256",
                name=name,
            )
        if own:
            return own[0]
        for kind in kinds:
            entry = catalogue.builtin_by_name(kind, name)
            if entry is not None:
                return entry.record
        return None

    def parsed(self, record: DefinitionRecord) -> Definitions:
        entry = catalogue.builtin().get(record.sha256)
        if entry is not None:
            return entry.definition
        return self.project.placement.definition(
            record.sha256, lambda: catalogue.entry_of(record.text, record.name).definition
        )

    def placeable(self, ref: str, refs: Mapping[str, str] | None = None) -> Placeable:
        """The definition `ref` names, with everything its parts name. `refs` maps a part's name to the hash
        an object recorded, so an object resolves exactly what it was placed with. Cached by its inputs and
        the project's definitions, which are all a name can resolve to besides the built-in catalogue."""
        recorded = None if refs is None else tuple(sorted(refs.items()))
        key = (ref, recorded, frozenset(self.project.definitions))
        return self.project.placement.placeable(key, lambda: self._placeable(ref, refs))

    def _placeable(self, ref: str, refs: Mapping[str, str] | None) -> Placeable:
        top = self.record(ref) if is_sha256(ref) else self.named(("item", "assembly"), ref)
        if top is None:
            raise refused(
                ErrorCode.NOT_FOUND, errors.UNKNOWN_REF, f"no item or assembly is named '{ref}'", ref=ref
            )
        records: dict[str, DefinitionRecord] = {top.sha256: top}
        used: dict[str, str] = {}

        def resolve(kind: str, part_ref: str) -> tuple[str, Definitions]:
            if is_sha256(part_ref):
                found = self.record(part_ref)
            elif refs is not None and part_ref in refs:
                found = self.record(refs[part_ref])
            else:
                found = self.named((kind,), part_ref)
            if found is None or found.kind != kind:
                raise PlacementError(
                    errors.MISSING_PART, f"no {kind} is named '{part_ref}'", ref=part_ref, kind=kind
                )
            if not is_sha256(part_ref):
                used[part_ref] = found.sha256
            records[found.sha256] = found
            return found.sha256, self.parsed(found)

        definition = self.parsed(top)
        try:
            flat = flatten_full(definition, None, resolve)
        except PlacementError as exc:
            raise refusal(exc) from None
        return Placeable(top.sha256, definition, records, tuple(sorted(used.items())), flat.root)

    def flattened(
        self, sha256: str, refs: Sequence[tuple[str, str]], parameters: Mapping[str, ParamValue]
    ) -> Flattened:
        """A placed definition flattened for its parameters, cached by its inputs. Raises `ProtocolError`."""
        values = tuple(sorted((k, v if isinstance(v, str) else float(v)) for k, v in parameters.items()))
        key = (sha256, values, tuple(refs))

        def build() -> Flattened:
            record = self.record(sha256)
            if record is None:
                raise refused(
                    ErrorCode.NOT_FOUND,
                    errors.UNKNOWN_REF,
                    f"no definition has the hash '{sha256}'",
                    ref=sha256,
                )
            try:
                return flatten_full(self.parsed(record), dict(values), self._resolver(dict(refs)))
            except PlacementError as exc:
                raise refusal(exc) from None

        return self.project.placement.flattened(key, build)

    def _resolver(self, refs: Mapping[str, str]):
        def resolve(kind: str, part_ref: str) -> tuple[str, Definitions]:
            sha = part_ref if is_sha256(part_ref) else refs.get(part_ref)
            found = None if sha is None else self.record(sha)
            if found is None:
                found = self.named((kind,), part_ref)
            if found is None or found.kind != kind:
                raise PlacementError(errors.MISSING_PART, f"no {kind} is named '{part_ref}'", ref=part_ref)
            return found.sha256, self.parsed(found)

        return resolve


def alignment_of(project: ProjectState, design_id: str) -> Alignment | None:
    """The alignment of a design, in any variant; None when there is none or it cannot be built."""
    entry = project.design_entry(design_id)
    if entry is None:
        return None
    try:
        return evaluation_of(project.evaluations, design_id, entry.design).alignment
    except Infeasible:
        return None


def objects_of(project: ProjectState, variant_id: str | None = None) -> list[tuple[DesignRow, ObjectRecord]]:
    """The objects of a variant (the active one by default), by id."""
    variant = project.active_variant_id() if variant_id is None else variant_id
    rows = [
        (row_id, row)
        for row_id, row in project.design.items()
        if row.kind == placement_rows.OBJECT_KIND and row.variant_id == variant
    ]
    return [
        (row, placement_rows.object_of(row.data)) for _row_id, row in sorted(rows, key=lambda item: item[0])
    ]


def generators_of(
    project: ProjectState, variant_id: str | None = None
) -> list[tuple[DesignRow, GeneratorRecord]]:
    variant = project.active_variant_id() if variant_id is None else variant_id
    return [
        (row, placement_rows.generator_of(row.data))
        for row_id, row in sorted(project.design.items())
        if row.kind == placement_rows.GENERATOR_KIND and row.variant_id == variant
    ]


def poses(
    project: ProjectState, placements: Sequence[tuple[Placement, str]]
) -> tuple[np.ndarray, np.ndarray]:
    """The world pose (n, 4, 4) of each (placement, follows), in project coordinates, and whether it has one:
    an anchor on a track that is missing has none. The anchors on one track are posed together."""
    out = np.tile(np.eye(4), (len(placements), 1, 1))
    ok = np.ones(len(placements), dtype=bool)
    groups: dict[tuple[str, str], list[int]] = {}
    for index, (placement, follows) in enumerate(placements):
        if isinstance(placement, WorldAnchor):
            out[index] = world_pose(placement)
        else:
            groups.setdefault((placement.alignment_id, follows), []).append(index)
    for (alignment_id, follows), indices in groups.items():
        alignment = alignment_of(project, alignment_id)
        if alignment is None:
            ok[indices] = False
            continue
        anchors = [placements[i][0] for i in indices]
        assert all(isinstance(anchor, LrsAnchor) for anchor in anchors)
        s = np.clip([a.s for a in anchors], alignment.station_start, alignment.station_end)  # type: ignore[union-attr]
        out[indices] = lrs_poses(
            alignment,
            s,
            [a.y for a in anchors],  # type: ignore[union-attr]
            [a.z for a in anchors],  # type: ignore[union-attr]
            [a.heading_offset for a in anchors],  # type: ignore[union-attr]
            follows,
        )
    return out, ok


def godot_rows(world: np.ndarray, base: BasePoint, origins: np.ndarray | None = None) -> np.ndarray:
    """Transforms (n, 4, 4) in project coordinates as (n, 12) float32 rows of [R | t] in Godot axes, relative
    to the base point: `p_godot = R p_local + t`. With `origins` (n, 3) in Godot axes relative to the
    base point, the translation is relative to each row's origin instead, subtracted in float64 before
    the narrowing (T-233, ADR 0026 §3)."""
    world = np.asarray(world, dtype=np.float64).reshape(-1, 4, 4)
    rotation = GODOT_AXES @ world[:, :3, :3]
    translation = (world[:, :3, 3] - base.as_array()) @ GODOT_AXES.T
    if origins is not None:
        translation = translation - np.asarray(origins, dtype=np.float64).reshape(-1, 3)
    rows = np.concatenate([rotation, translation[:, :, None]], axis=2)
    return np.ascontiguousarray(rows.reshape(-1, 12), dtype="<f4")


@dataclass
class Scene:
    """The objects of a variant posed: each one's flattened definition and world pose, and the ids that have
    no pose (their track is missing)."""

    ids: list[str] = field(default_factory=list)
    flats: list[Flattened] = field(default_factory=list)
    worlds: list[np.ndarray] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def scene(project: ProjectState, objects: Sequence[tuple[DesignRow, ObjectRecord]]) -> Scene:
    library = Library(project)
    flats = [library.flattened(record.ref, record.refs, record.parameter_map()) for _row, record in objects]
    world, ok = poses(
        project,
        [(record.placement, flat.root.follows) for (_row, record), flat in zip(objects, flats, strict=True)],
    )
    result = Scene()
    for index, ((row, _record), flat) in enumerate(zip(objects, flats, strict=True)):
        if not ok[index]:
            result.skipped.append(row.id)
            continue
        result.ids.append(row.id)
        result.flats.append(flat)
        result.worlds.append(world[index])
    return result


def instance_matrices(flat: Flattened, world: np.ndarray) -> np.ndarray:
    locals_ = np.stack([as_matrix(instance.local_transform) for instance in flat.instances])
    return world[None, :, :] @ locals_


def mesh_keys(project: ProjectState, flat: Flattened) -> list[str]:
    return [project.placement.key_for(instance.item_hash, instance.parameters) for instance in flat.instances]


def attach_targets(project: ProjectState) -> list[snapping.AttachTarget]:
    """The attach points of the active variant's objects, in project coordinates."""
    posed = scene(project, objects_of(project))
    targets: list[snapping.AttachTarget] = []
    for object_id, flat, world in zip(posed.ids, posed.flats, posed.worlds, strict=True):
        for name, transform in sorted(flat.attach_points.items()):
            point = world @ as_matrix(transform)[:, 3]
            targets.append(
                snapping.AttachTarget(object_id, name, (float(point[0]), float(point[1]), float(point[2])))
            )
    return targets


def tracks(project: ProjectState) -> list[snapping.Track]:
    """The designs of the active variant an object can snap to."""
    variant = project.active_variant_id()
    found: list[snapping.Track] = []
    for design_id, entry in sorted(project.alignment_designs().items()):
        if entry.variant_id != variant:
            continue
        alignment = alignment_of(project, design_id)
        if alignment is not None:
            found.append(snapping.Track(design_id, alignment, project.placement.seed(design_id, alignment)))
    return found
