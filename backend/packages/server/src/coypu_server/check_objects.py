"""The objects the gauge and clash checks read (T-203), built from the document on the event loop.

- **A placed or generated object** is one `CheckObject` with a box per primitive of each item its definition
  flattens to: the item's local bounds (`PlacementCache.bounds`, kept by mesh key beside the mesh) placed by
  the object's pose (`placement_scene.poses`, the pose the scene draws). A generated object's `group` is its
  generator, so the outputs of one generator never clash with each other. An object whose origin lies on an
  attach point of another (within `CONTACT_M`), as attach snapping places it, names it in its `contacts`.
- **A platform** (the object of a platform rule, slot `platform@<design>`) is its section's extrusion profile
  swept over the stations the section covers (`systems.platform.extent`), so it follows the track's curve and
  cant as the section does.
- **A structure** is a swept profile over its range: a bridge its deck below the formation, a tunnel the ring
  between its inside profile (a cut-and-cover box's inner rectangle, T-257) and that profile pushed out by
  `TUNNEL_LINING_M`. A wall (laid out from the corridor and the ground), a culvert (across the track below
  the formation; an underpass is one) and an imported model are not checked.

The geometry of each row is kept in `ProjectState.check_memo`, by the row's text and the alignment it is
anchored on, so a run rebuilds only what changed. Station ranges are worked out per design when a check first
asks for them, and kept while that design's alignment is the same.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.checks.objects import (
    GENERATED,
    PLACED,
    PLATFORM,
    STRUCTURE,
    AlignmentStations,
    BoxArrays,
    CheckObject,
    LazyStations,
    SweptProfile,
    boxed,
    derived,
    hulls_of,
)
from coypu_design.checks.solids import Hull
from coypu_design.placement.assembly import Instance
from coypu_design.placement.item import Item
from coypu_design.placement.pose import as_matrix
from coypu_design.structures.family import deck_of, inner_profile
from coypu_design.systems import platform as platforms
from coypu_document.design_tables import DesignRow
from coypu_document.placement_rows import OBJECT_KIND, ObjectRecord
from coypu_document.structure_rows import STRUCTURE_KIND, StructureRecord
from coypu_kernel.geometry.alignment import Alignment
from coypu_model.anchor import LrsAnchor
from coypu_server import structure_scene
from coypu_server.errors import ProtocolError
from coypu_server.placement_scene import Library, alignment_of, objects_of, poses
from coypu_server.session import ProjectState

MEMO_KEY: Final = ("check objects",)
CONTACT_M: Final = 1e-3
JOINT_M: Final = 0.1
START: Final = "start"
END: Final = "end"
TUNNEL_LINING_M: Final = 0.4
PLATFORM_SLOT: Final = "platform@"
BRIDGE: Final = "bridge"
TUNNEL: Final = "tunnel"
FORMATION_DEPTH: Final = "formation_depth_m"
INSTANCES: Final = 4096
ON_TRACK_M: Final = 1.5  # an `on_track` item farther from the axis than this stands beside that track


@dataclass(frozen=True, eq=False)
class Built:
    """One row's geometry: its object (no contacts, no stations yet), its origin and its attach points in
    project coordinates (an object's; a structure has none), and for a bay of a row, an item with the attach
    points `start` and `end`, its definition with these two points."""

    obj: CheckObject
    origin: np.ndarray | None = None
    points: np.ndarray | None = None
    bay: tuple[str, np.ndarray, np.ndarray] | None = None


class ObjectCache:
    """The rows' geometry and the objects of the newest build, kept in the project's check memo. The live
    checks build on the event loop; a full run takes a detached copy (`detached`)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.rows: dict[str, tuple[RowKey, Built | None]] = {}
        self.final: dict[str, tuple[Built, frozenset[str], CheckObject]] = {}
        self.source = AlignmentStations({})
        self.last: dict[str, CheckObject] = {}
        self.contacts: dict[str, frozenset[str]] | None = None
        # Each flattened instance's boxes in its definition's frame: matrices, local centres, half extents
        # and each box's hull
        self.instances: dict[Instance, tuple[np.ndarray, np.ndarray, np.ndarray, list[Hull | None]]] = {}
        # The rows, the alignments and the design order of the newest build, and its objects
        self.built: (
            tuple[list[DesignRow], dict[str, Alignment], tuple[str, ...], tuple[CheckObject, ...]] | None
        )
        self.built = None


def cache_of(project: ProjectState) -> ObjectCache:
    found = project.check_memo.get(MEMO_KEY)
    if not isinstance(found, ObjectCache):
        found = ObjectCache()
        project.check_memo[MEMO_KEY] = found
    return found


def previous(project: ProjectState) -> Mapping[str, CheckObject]:
    """The objects of the newest build, by id (none before the first)."""
    return dict(cache_of(project).last)


# --- one row ------------------------------------------------------------------------------------------------


def _vec(values: np.ndarray) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


def _item(library: Library, item_hash: str) -> Item | None:
    record = library.record(item_hash)
    definition = None if record is None else library.parsed(record)
    return definition if isinstance(definition, Item) else None


def _instance_boxes(
    project: ProjectState, library: Library, instance: Instance
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[Hull | None]] | None:
    """An instance's boxes in its definition's frame, kept in the object cache: each box's matrix (the
    instance's transform, then its primitive's), its centre in that matrix's frame with its half extents, and
    its hull. None when its item or its model's blob is missing: not kept, so it is found once it is there."""
    from coypu_server import model_import  # it imports the commands, which import this module

    held = cache_of(project).instances.get(instance)
    if held is not None:
        return held
    item = _item(library, instance.item_hash)
    if item is None:
        return None
    key = project.placement.key_for(instance.item_hash, instance.parameters)
    try:
        bounds = project.placement.bounds(key, item, instance.parameters, model_import.loader(project))
    except ProtocolError:
        return None  # a model whose blob is missing: the object has none of its boxes
    lo = np.array([local.lo for local in bounds], dtype=np.float64).reshape(-1, 3)
    hi = np.array([local.hi for local in bounds], dtype=np.float64).reshape(-1, 3)
    matrices = np.array([as_matrix(local.transform) for local in bounds]).reshape(-1, 4, 4)
    found = (
        as_matrix(instance.local_transform),
        matrices,
        np.concatenate([(lo + hi) / 2.0, (hi - lo) / 2.0], 1),
        [local.hull for local in bounds],
    )
    instances = cache_of(project).instances
    if len(instances) >= INSTANCES:
        instances.clear()
    instances[instance] = found
    return found


def _on_track(library: Library, flat) -> bool:
    """Whether every item of a flattened definition that has a shape is meant to stand on the track."""
    items = [_item(library, instance.item_hash) for instance in flat.instances]
    shaped = [item for item in items if item is not None and item.shapes]
    return bool(shaped) and all(item.on_track for item in shaped)


def _flat_boxes(
    project: ProjectState, library: Library, flat
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """A flattened definition's boxes in its own frame: each box's matrix (B, 4, 4), its centre in that
    matrix's frame with its half extents (B, 6), and the hulls as `BoxArrays` holds them."""
    matrices: list[np.ndarray] = []
    extents: list[np.ndarray] = []
    hulls: list[Hull | None] = []
    for instance in flat.instances:
        found = _instance_boxes(project, library, instance)
        if found is not None and len(found[1]):
            matrices.append(found[0] @ found[1])
            extents.append(found[2])
            hulls.extend(found[3])
    if not matrices:
        return np.zeros((0, 4, 4)), np.zeros((0, 6)), None
    return np.concatenate(matrices), np.concatenate(extents), hulls_of(hulls)


def _boxes(
    matrices: np.ndarray, extents: np.ndarray, hulls: np.ndarray | None, world: np.ndarray
) -> list[BoxArrays]:
    """The boxes of `(matrices, extents)` placed by each pose of `world` (k, 4, 4), as `world_boxes` places
    bounds: one `BoxArrays` per pose."""
    placed = world[:, None, :, :] @ matrices[None, :, :, :]
    rotation = placed[..., :3, :3]
    centres = np.einsum("kbij,bj->kbi", rotation, extents[:, :3]) + placed[..., :3, 3]
    axes = np.swapaxes(rotation, -1, -2)
    half = extents[:, 3:]
    return [BoxArrays(centres[k], axes[k], half, hulls) for k in range(len(world))]


def _platform(library: Library, record: ObjectRecord, flat) -> SweptProfile | None:
    """A platform section as its extrusion's profile swept over the stations it covers; None when its
    definition is not one extrusion along its length."""
    placement = record.placement
    if not isinstance(placement, LrsAnchor) or len(flat.instances) != 1:
        return None
    instance = flat.instances[0]
    item = _item(library, instance.item_hash)
    if item is None:
        return None
    primitives = item.resolve(dict(instance.parameters)).primitives
    if len(primitives) != 1 or primitives[0].kind != "extrusion":
        return None
    primitive = primitives[0]
    matrix = as_matrix(instance.local_transform) @ as_matrix(primitive.transform)
    if abs(matrix[0, 0] - 1.0) > 1e-9:
        return None  # the extrusion does not run along the track
    side = 1.0 if math.cos(placement.heading_offset) >= 0.0 else -1.0
    polygon = []
    for u, v in primitive.profile:
        local = matrix @ np.array([0.0, u, v, 1.0])
        polygon.append((placement.y + side * float(local[1]), placement.z + float(local[2])))
    s_from, s_to = platforms.extent(placement, float(primitive.length))
    return SweptProfile(placement.alignment_id, s_from, s_to, tuple(polygon))


def _ring(inside: Sequence[tuple[float, float]], lining: float) -> tuple[tuple[float, float], ...]:
    """The ring between a closed profile and that profile pushed out by `lining` from its centroid, as one
    polygon joined at its first point (the even-odd rule leaves the inside out)."""
    points = np.asarray(inside, dtype=np.float64)
    centre = points.mean(axis=0)
    rel = points - centre
    length = np.linalg.norm(rel, axis=1, keepdims=True)
    outside = centre + rel * (1.0 + lining / np.maximum(length, 1e-9))
    ring = [*points, points[0], outside[0], *outside[:0:-1], outside[0]]
    return tuple((float(p[0]), float(p[1])) for p in ring)


def _structure(project: ProjectState, row: DesignRow, record: StructureRecord) -> Built | None:
    if not structure_scene.is_shown(record):
        return None
    try:
        both = structure_scene.placed(project, record)
    except ProtocolError:
        return None
    if both is None:
        return None  # an imported model
    entry, params = both
    family = entry.family
    if family.kind == BRIDGE and family.deck:
        depth = float(params.get(FORMATION_DEPTH, 0.0))
        polygon = tuple((float(y), float(z) - depth) for y, z in deck_of(family, params))
    elif family.kind == TUNNEL and inner_profile(family, params):
        polygon = _ring(inner_profile(family, params), TUNNEL_LINING_M)
    else:
        return None
    profile = SweptProfile(record.alignment_id, float(record.s_from), float(record.s_to), polygon)
    return Built(CheckObject(row.id, record.guid, STRUCTURE, family.kind, profile=profile))


# --- the build ----------------------------------------------------------------------------------------------


RowKey = tuple[str, Alignment | None]
"""What a row's geometry is built from: its text, and the alignment it is anchored on (compared by identity:
the evaluation cache gives a design's alignment again while the design is the same)."""


class _Anchors:
    """The alignment of each design objects are anchored on, the view's where it has one, each looked up
    once per build."""

    def __init__(self, project: ProjectState, alignments: Mapping[str, Alignment]) -> None:
        self.project = project
        self.found: dict[str, Alignment | None] = dict(alignments)

    def get(self, design_id: str) -> Alignment | None:
        if design_id not in self.found:
            self.found[design_id] = alignment_of(self.project, design_id)
        return self.found[design_id]


def _object_key(anchors: _Anchors, row: DesignRow, record: ObjectRecord) -> RowKey:
    placement = record.placement
    anchor = anchors.get(placement.alignment_id) if isinstance(placement, LrsAnchor) else None
    return (row.data, anchor)


def _attach(flat, world: np.ndarray) -> np.ndarray:
    """The attach points of a flattened definition placed by each pose of `world` (k, 4, 4): (k, P, 3)."""
    local = np.array([as_matrix(t) for t in flat.attach_points.values()]).reshape(-1, 4, 4)
    return (world[:, None, :, :] @ local[None, :, :, :])[..., :3, 3]


def _same(a: RowKey, b: RowKey) -> bool:
    return a[0] == b[0] and a[1] is b[1]


def _build_objects(
    project: ProjectState, rows: Sequence[tuple[DesignRow, ObjectRecord]]
) -> dict[str, Built | None]:
    library = Library(project)
    flats = []
    kept: list[tuple[DesignRow, ObjectRecord]] = []
    out: dict[str, Built | None] = {}
    for row, record in rows:
        try:
            flats.append(library.flattened(record.ref, record.refs, record.parameter_map()))
            kept.append((row, record))
        except ProtocolError:
            out[row.id] = None
    if not kept:
        return out
    world, ok = poses(
        project,
        [(record.placement, flat.root.follows) for (_row, record), flat in zip(kept, flats, strict=True)],
    )
    # The objects of one flattened definition are placed together, as most come from one generator.
    shared: dict[int, list[int]] = {}
    for index, ((row, record), flat) in enumerate(zip(kept, flats, strict=True)):
        out[row.id] = None
        if not ok[index]:
            continue
        profile = None
        if record.slot is not None and record.slot.startswith(PLATFORM_SLOT):
            profile = _platform(library, record, flat)
        if profile is None:
            shared.setdefault(id(flat), []).append(index)
            continue
        obj = CheckObject(row.id, record.guid, PLATFORM, flat.root.kind, record.generator, profile=profile)
        out[row.id] = Built(obj, world[index, :3, 3].copy(), _attach(flat, world[index : index + 1])[0])
    for indices in shared.values():
        flat = flats[indices[0]]
        matrices, extents, hulls = _flat_boxes(project, library, flat)
        if not len(matrices):
            continue
        group = world[indices]
        points = _attach(flat, group)
        on_track = _on_track(library, flat)
        names = list(flat.attach_points)
        ends = (names.index(START), names.index(END)) if START in names and END in names else None
        for k, (index, arrays) in enumerate(
            zip(indices, _boxes(matrices, extents, hulls, group), strict=True)
        ):
            row, record = kept[index]
            kind = PLACED if record.generator is None else GENERATED
            anchor = record.placement
            stands = on_track and isinstance(anchor, LrsAnchor) and abs(anchor.y) <= ON_TRACK_M
            fields = {
                "id": row.id,
                "guid": record.guid,
                "category": flat.root.kind,
                "group": record.generator,
                "role": (record.slot or "").partition("@")[0],
                "on_track": anchor.alignment_id if stands else None,
            }
            obj = boxed(arrays, kind=kind, **fields)
            bay = None if ends is None else (record.ref, points[k][ends[0]], points[k][ends[1]])
            out[row.id] = Built(obj, group[k, :3, 3].copy(), points[k], bay)
    return out


def boxes_of(project: ProjectState, rows: Sequence[tuple[DesignRow, ObjectRecord]]) -> dict[str, BoxArrays]:
    """The boxes of objects as the rows are now, for a command that runs before the checks do: those the
    checks hold where the row is unchanged, else built and not kept. An object with none is left out."""
    held = cache_of(project).rows
    anchors = _Anchors(project, {})
    found: dict[str, Built | None] = {}
    stale = []
    for row, record in rows:
        cached = held.get(row.id)
        if cached is not None and _same(cached[0], _object_key(anchors, row, record)):
            found[row.id] = cached[1]
        else:
            stale.append((row, record))
    found.update(_build_objects(project, stale))
    return {key: item.obj.arrays for key, item in found.items() if item is not None and item.obj.boxes}


def contacts_of(built: Mapping[str, Built]) -> dict[str, frozenset[str]]:
    """Each object's contacts: the objects one of whose attach points its origin lies on (within
    `CONTACT_M`), those whose origin lies on one of its attach points, and the next bays of its row: one
    definition's objects whose `start` lies within `JOINT_M` of its `end`, as two bays of a railing that share
    a post do (T-292)."""
    ids = list(built)
    point_owner: list[np.ndarray] = []
    points: list[np.ndarray] = []
    origin_owner: list[int] = []
    origins: list[np.ndarray] = []
    bays: dict[str, list[int]] = {}
    for index, object_id in enumerate(ids):
        item = built[object_id]
        if item.points is not None and len(item.points):
            points.append(item.points)
            point_owner.append(np.full(len(item.points), index))
        if item.origin is not None:
            origins.append(item.origin)
            origin_owner.append(index)
        if item.bay is not None:
            bays.setdefault(item.bay[0], []).append(index)
    pairs: list[tuple[int, int]] = []
    if points and origins:
        at_owner, owner = np.concatenate(point_owner), np.array(origin_owner)
        a, b = _near_pairs(np.array(origins), np.concatenate(points), CONTACT_M)
        pairs += zip(owner[a].tolist(), at_owner[b].tolist(), strict=True)
    for members in bays.values():
        ends = np.array([built[ids[index]].bay[1:] for index in members])  # type: ignore[index]
        a, b = _near_pairs(ends[:, 0], ends[:, 1], JOINT_M)
        pairs += [(members[x], members[y]) for x, y in zip(a.tolist(), b.tolist(), strict=True)]
    found: dict[str, set[str]] = {}
    for x, y in pairs:
        if x != y:
            found.setdefault(ids[x], set()).add(ids[y])
            found.setdefault(ids[y], set()).add(ids[x])
    return {object_id: frozenset(items) for object_id, items in found.items()}


def _near_pairs(origin: np.ndarray, at: np.ndarray, reach: float) -> tuple[np.ndarray, np.ndarray]:
    """The pairs of a point of `origin` and one of `at` within `reach`, as their indices."""
    # Candidates are the points in the origin's cell or one of its 26 neighbours, found by sorting the
    # points' cell keys: a key collision only adds a candidate, which the distance test then drops.
    at_keys = _cell_keys(np.floor(at / reach).astype(np.int64))
    order = np.argsort(at_keys, kind="stable")
    sorted_keys = at_keys[order]
    cells = np.floor(origin / reach).astype(np.int64)
    queries = np.concatenate([_cell_keys(cells + offset) for offset in _OFFSETS])
    lo = np.searchsorted(sorted_keys, queries, side="left")
    hi = np.searchsorted(sorted_keys, queries, side="right")
    counts = hi - lo
    pair_origin = np.repeat(np.tile(np.arange(len(origin)), len(_OFFSETS)), counts)
    within = np.arange(len(pair_origin)) - np.repeat(np.cumsum(counts) - counts, counts)
    candidates = order[np.repeat(lo, counts) + within]
    near = np.linalg.norm(at[candidates] - origin[pair_origin], axis=1) <= reach
    return pair_origin[near], candidates[near]


_OFFSETS: Final = tuple(
    np.array((dx, dy, dz), dtype=np.int64) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
)
_KEY_FACTORS: Final = np.array([1, 1 << 21, 1 << 42], dtype=np.uint64)


def _cell_keys(cells: np.ndarray) -> np.ndarray:
    """One key per integer cell (n, 3): the three coordinates mixed into 64 bits, wrapping on overflow."""
    return (cells.astype(np.uint64) * _KEY_FACTORS).sum(axis=-1, dtype=np.uint64).astype(np.int64)


def alignments_of(view) -> dict[str, Alignment]:
    """The alignment of each design of a check view that has one."""
    out: dict[str, Alignment] = {}
    for design_id in view.design_ids():
        ev = view.evaluation(design_id)
        if ev is not None:
            out[design_id] = ev.alignment
    return out


def objects(project: ProjectState, view) -> tuple[CheckObject, ...]:
    """The objects of the active variant for the checks, in id order: built where their row or their track
    changed since the last build, with station ranges on `view`'s designs worked out when first asked for.
    Call it on the event loop."""
    cache = cache_of(project)
    alignments = alignments_of(view)
    variant = project.active_variant_id()
    rows = [
        row
        for row in project.design.values()
        if row.variant_id == variant and row.kind in (OBJECT_KIND, STRUCTURE_KIND)
    ]
    with cache.lock:
        held = cache.built
        if (
            held is not None
            and len(held[0]) == len(rows)
            and all(a is b for a, b in zip(held[0], rows, strict=True))
            and held[1].keys() == alignments.keys()
            and all(held[1][d] is alignment for d, alignment in alignments.items())
            and held[2] == tuple(view.design_ids())
        ):
            return held[3]
        out = _objects(project, view, cache, alignments)
        cache.built = (rows, alignments, tuple(view.design_ids()), out)
        return out


def _objects(
    project: ProjectState, view, cache: ObjectCache, alignments: Mapping[str, Alignment]
) -> tuple[CheckObject, ...]:
    rows = objects_of(project)
    structures = structure_scene.structures_of(project)
    anchors = _Anchors(project, alignments)
    keys: dict[str, RowKey] = {}
    stale: list[tuple[DesignRow, ObjectRecord]] = []
    for row, record in rows:
        key = _object_key(anchors, row, record)
        keys[row.id] = key
        held = cache.rows.get(row.id)
        if held is None or not _same(held[0], key):
            stale.append((row, record))
    rebuilt = _build_objects(project, stale) if stale else {}
    for row, _record in stale:
        cache.rows[row.id] = (keys[row.id], rebuilt.get(row.id))
    for row, record in structures:
        key = (row.data, anchors.get(record.alignment_id))
        keys[row.id] = key
        held = cache.rows.get(row.id)
        if held is None or not _same(held[0], key):
            cache.rows[row.id] = (key, _structure(project, row, record))
            stale.append((row, record))  # type: ignore[arg-type]
    gone = set(cache.rows) - set(keys)
    for row_id in gone:
        del cache.rows[row_id]
    built = {row_id: held[1] for row_id, held in sorted(cache.rows.items()) if held[1] is not None}
    if stale or gone or cache.contacts is None:
        cache.contacts = contacts_of(built)
    contacts = cache.contacts
    changed = cache.source.rebind(alignments, list(view.design_ids()))
    out: list[CheckObject] = []
    final: dict[str, tuple[Built, frozenset[str], CheckObject]] = {}
    for row_id, item in built.items():
        touching = contacts.get(row_id, frozenset())
        held = cache.final.get(row_id)
        if held is not None and held[0] is item:
            lazy = held[2].stations
            assert isinstance(lazy, LazyStations)
            lazy.forget(changed)
            obj = held[2] if held[1] == touching else derived(held[2], contacts=touching)
        else:
            lazy = LazyStations(
                cache.source, item.obj.arrays if item.obj.boxes else None, item.obj.aabb, item.obj.profile
            )
            obj = derived(item.obj, contacts=touching, stations=lazy)
        final[row_id] = (item, touching, obj)
        out.append(obj)
    cache.final = final
    cache.last = {obj.id: obj for obj in out}
    return tuple(out)


def detached(items: Sequence[CheckObject], view) -> tuple[CheckObject, ...]:
    """The objects with station ranges of their own over `view`'s designs, for a run on a worker thread: the
    ranges the live builds worked out are copied where their design's alignment is the one `view` has."""
    alignments = alignments_of(view)
    source = AlignmentStations(alignments, list(view.design_ids()))
    out = []
    for obj in items:
        old = obj.stations
        lazy = LazyStations(source, obj.arrays if obj.boxes else None, obj.aabb, obj.profile)
        if isinstance(old, LazyStations) and isinstance(old.source, AlignmentStations):
            for design_id, found in list(old.found.items()):
                if old.source.alignments.get(design_id) is alignments.get(design_id) is not None:
                    lazy.found[design_id] = found
                    if design_id in old.centres:
                        lazy.centres[design_id] = old.centres[design_id]
        out.append(derived(obj, stations=lazy))
    return tuple(out)
