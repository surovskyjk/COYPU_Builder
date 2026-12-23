"""The place labels' reads (T-275): `label.list`, `label.model` and `label.names`.

A label's place is computed when it is listed, from its design's current geometry, so a label on a design
always stands where the design is. `label.model` names what the model holds without storing anything: the
client chooses which of the names to show. All positions are float64 in Godot axes relative to the base point.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import Any

import msgspec
import numpy as np

from coypu_design.place_label import KIND, LrsAnchor, PlaceLabel, label_data
from coypu_design.systems import platform
from coypu_document import label_rows, placement_rows
from coypu_document.design_tables import DesignRow
from coypu_document.label_rows import LabelRecord
from coypu_document.structure_rows import StructureRecord
from coypu_kernel.crs import BasePoint, points_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_kernel.messages import keyed
from coypu_model.context import ContextFeature
from coypu_model.sources import SourceKind
from coypu_protocol import messages_labels as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers, junction_core, placement_scene, structure_scene
from coypu_server.message_keys import MESSAGES, refusal, refusal_of
from coypu_server.session import ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
MARK_STEP_M = 100.0
"""`label.model` gives a row at every whole multiple of this."""
MAX_NAMES = 3000
NAME_CELL_M = 800.0
"""A name shared by many near features is given once in a square cell of this edge."""
NAME_KEYS = ("name", "jmeno", "nazev")
"""The attributes that hold a context feature's name, lower case, in order of preference."""
NAMED_KINDS = (SourceKind.WATER, SourceKind.BUILDINGS)
PLATFORM_SLOT = "platform@"
DECK_SLOT = "deck@"


def base_of(project: ProjectState) -> BasePoint:
    return project.base_point or BasePoint(0.0, 0.0, 0.0)


def label_row(project: ProjectState, label_id: str) -> tuple[DesignRow, LabelRecord]:
    """The row and the record of a label of the active variant; refused with `place_label.unknown`."""
    row = project.design.get(label_id)
    if row is None or row.kind != KIND or row.variant_id != project.active_variant_id():
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "place_label.unknown", id=label_id))
    try:
        return row, label_rows.record_of(row.data)
    except ValueError as exc:
        raise refusal_of(ErrorCode.INTERNAL, exc) from exc


def labels_of(project: ProjectState) -> list[tuple[DesignRow, LabelRecord]]:
    """The active variant's labels, by id. A row that does not read is left out."""
    variant = project.active_variant_id()
    found = []
    for _id, row in sorted(project.design.items()):
        if row.kind != KIND or row.variant_id != variant:
            continue
        try:
            found.append((row, label_rows.record_of(row.data)))
        except ValueError:
            continue
    return found


def _godot(points: np.ndarray, base: BasePoint) -> np.ndarray:
    return points_to_godot(np.asarray(points, dtype=np.float64).reshape(-1, 3), base, dtype=np.float64)


def _triple(point: Sequence[float]) -> tuple[float, float, float]:
    return (float(point[0]), float(point[1]), float(point[2]))


def track_points(alignment: Alignment, s: Sequence[float], y: Sequence[float], z: Sequence[float]):
    """The places (n, 3) at stations, offsets and heights above the top of rail, upright: a label is read off
    the plan, so cant does not move it. A station past an end of the track is taken at that end."""
    stations = np.clip(np.asarray(s, dtype=np.float64), alignment.station_start, alignment.station_end)
    if len(stations) == 0:
        return np.zeros((0, 3))
    fr = frames(alignment, stations)
    points = fr.origin.copy()
    points[:, 0] -= np.sin(fr.heading) * np.asarray(y, dtype=np.float64)
    points[:, 1] += np.cos(fr.heading) * np.asarray(y, dtype=np.float64)
    points[:, 2] += np.asarray(z, dtype=np.float64)
    return points


def positions_of(project: ProjectState, labels: Sequence[PlaceLabel]) -> list[np.ndarray | None]:
    """The place (E, N, H) of each label's anchor, None where its design is gone. The labels of one design are
    computed together."""
    out: list[np.ndarray | None] = [None] * len(labels)
    on_design: dict[str, list[int]] = {}
    for index, label in enumerate(labels):
        anchor = label.anchor
        if isinstance(anchor, LrsAnchor):
            on_design.setdefault(str(anchor.alignment_id), []).append(index)
        else:
            out[index] = np.array([anchor.e, anchor.n, anchor.h], dtype=np.float64)
    for design_id, indices in on_design.items():
        alignment = placement_scene.alignment_of(project, design_id)
        if alignment is None:
            continue
        anchors: list[Any] = [labels[index].anchor for index in indices]
        points = track_points(
            alignment, [a.s for a in anchors], [a.y for a in anchors], [a.z for a in anchors]
        )
        for index, point in zip(indices, points, strict=True):
            out[index] = point
    return out


def handle_label_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    found = labels_of(project)
    base = base_of(project)
    places = positions_of(project, [record.label for _row, record in found])
    entries = tuple(
        wire.LabelEntryDTO(
            id=row.id,
            label=msgspec.convert(label_data(record.label), type=wire.PlaceLabelDTO),
            position=None if place is None else _triple(_godot(place, base)[0]),
            flags=record.flags,
        )
        for (row, record), place in zip(found, places, strict=True)
    )
    return msgspec.to_builtins(wire.LabelListResult(revision=project.revision, labels=entries)), {}


# --- label.model --------------------------------------------------------------------------------------------


def marks(alignment: Alignment) -> np.ndarray:
    """The whole multiples of `MARK_STEP_M` on the alignment, its ends included."""
    first = np.ceil(alignment.station_start / MARK_STEP_M - 1e-9)
    last = np.floor(alignment.station_end / MARK_STEP_M + 1e-9)
    return np.arange(first, last + 1.0) * MARK_STEP_M


def _tracks(project: ProjectState) -> Iterable[tuple[str, str, Alignment, bool]]:
    """The designs of the active variant that are no junction's leg, then the imported alignments."""
    for design_id, entry in junction_core.active_designs(project).items():
        if entry.generated is not None:
            continue
        alignment = placement_scene.alignment_of(project, design_id)
        if alignment is not None:
            yield design_id, entry.design.name, alignment, True
    for alignment_id, imported in project.alignments.items():
        yield alignment_id, imported.alignment.name, imported.alignment, False


def _structures(project: ProjectState) -> Iterable[tuple[str, str, StructureRecord]]:
    """The shown structures, `(id, the family's kind or "", record)`, no name where it is the family's."""
    for row, record in structure_scene.structures_of(project):
        if structure_scene.is_shown(record):
            entry = structure_scene.family_of(project, record)
            if entry is not None and record.name == entry.family.name:
                record = replace(record, name="")
            yield row.id, "" if entry is None else entry.family.kind, record


def _named(project: ProjectState) -> Iterable[tuple[str, str, str, str, float, float, float]]:
    """`(id, kind, name, design id, s, y, z)` of the active variant's junctions, platforms and crossings."""
    for junction_id, (_row, junction) in junction_core.rows(project).items():
        family = junction_core.family_by_hash(project, junction.family_hash)
        name = "" if family is None else family.family.name
        yield junction_id, "junction", name, junction.placement.main, junction.placement.station, 0.0, 0.0
    designs = junction_core.active_designs(project)
    for row, item in placement_scene.objects_of(project):
        anchor = item.placement
        if item.slot is None or not isinstance(anchor, LrsAnchor):
            continue
        if item.slot.startswith(PLATFORM_SLOT):
            low, high = platform.extent(anchor, item.parameter_map().get("length", 0.0))
            owner = project.design.get(item.generator or "")
            name = item.name if owner is None else placement_rows.generator_of(owner.data).name
            yield row.id, "platform", name, str(anchor.alignment_id), (low + high) / 2.0, anchor.y, anchor.z
        elif item.slot.startswith(DECK_SLOT):
            road = designs.get(item.slot.partition("+")[2])
            name = item.name if road is None else road.design.name
            yield row.id, "crossing", name, str(anchor.alignment_id), anchor.s, 0.0, 0.0


def handle_label_model(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    base = base_of(project)
    tracks: list[wire.ModelTrackDTO] = []
    stations: list[np.ndarray] = []
    points: list[np.ndarray] = []
    first = 0
    for track_id, name, alignment, design in _tracks(project):
        s = marks(alignment)
        zero = np.zeros(len(s))
        tracks.append(wire.ModelTrackDTO(id=track_id, name=name, first=first, count=len(s), design=design))
        stations.append(s)
        points.append(track_points(alignment, s, zero, zero))
        first += len(s)
    places: list[wire.ModelPlaceDTO] = []

    def add(entity_id: str, kind: str, name: str, design_id: str, s: float, y=0.0, z=0.0, of="") -> None:
        alignment = placement_scene.alignment_of(project, design_id)
        if alignment is not None:
            place = _triple(_godot(track_points(alignment, [s], [y], [z]), base)[0])
            places.append(wire.ModelPlaceDTO(entity_id, kind, name, design_id, float(s), place, of))

    for entity_id, family_kind, record in _structures(project):
        middle = (record.s_from + record.s_to) / 2.0
        add(entity_id, "structure", record.name, record.alignment_id, middle, of=family_kind)
    for named in _named(project):
        add(*named)
    result = wire.LabelModelResult(revision=project.revision, tracks=tuple(tracks), places=tuple(places))
    blobs = {
        "station": np.concatenate([np.zeros(0), *stations]),
        "point": np.ascontiguousarray(_godot(np.concatenate([np.zeros((0, 3)), *points]), base)),
    }
    return msgspec.to_builtins(result), blobs


# --- label.names --------------------------------------------------------------------------------------------


def name_of(feature: ContextFeature) -> str:
    """The feature's own name, from the first of `NAME_KEYS` it has, or ""."""
    held = {key.lower(): value for key, value in feature.attributes.items() if key.lower() in NAME_KEYS}
    for key in NAME_KEYS:
        value = held.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def context_names(project: ProjectState) -> tuple[list[tuple[str, str, str, float, float]], bool]:
    """`(id, kind, name, E, N)` of the shown sources' named features, one of each name in a cell of
    `NAME_CELL_M`, and whether there were more than `MAX_NAMES`."""
    found: list[tuple[str, str, str, float, float]] = []
    seen: set[tuple[str, str, int, int]] = set()
    for entry in project.sources.values():
        kind = entry.dataset.kind
        if kind not in NAMED_KINDS or not entry.available or not entry.shown:
            continue
        for record in entry.dataset.objects:
            feature = entry.payloads.get(record.id)
            if not isinstance(feature, ContextFeature):
                continue
            name = name_of(feature)
            if not name:
                continue
            override = entry.overrides.get(str(record.id))
            if override is not None and override.hidden:
                continue
            e, n = feature.anchor
            cell = (kind.value, name, int(e // NAME_CELL_M), int(n // NAME_CELL_M))
            if cell in seen:
                continue
            if len(found) >= MAX_NAMES:
                return found, True
            seen.add(cell)
            found.append((str(record.id), kind.value, name, float(e), float(n)))
    return found, False


async def ground_under(
    session: Session, project: ProjectState, points: Sequence[tuple[float, float]]
) -> np.ndarray:
    """The bare-ground height under each point, NaN where no terrain lies."""
    missing = np.full(len(points), np.nan)
    if not points or not handlers._terrain_snapshot(project):
        return missing
    stack = (await handlers._ensure_terrain(session, project)).stack
    if stack is None or not stack.surfaces:
        return missing
    plan = np.asarray(points, dtype=np.float64)
    heights, _source = await handlers._offload(
        session, lambda: stack.heights_and_source(plan[:, 0], plan[:, 1], bare_ground=True)
    )
    return np.asarray(heights, dtype=np.float64)


async def handle_label_names(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    found, truncated = context_names(project)
    heights = await ground_under(session, project, [(e, n) for *_rest, e, n in found])
    base = base_of(project)
    points = np.array([[e, n, 0.0] for *_rest, e, n in found], dtype=np.float64).reshape(-1, 3)
    points[:, 2] = np.where(np.isfinite(heights), heights, base.height)
    places = _godot(points, base)
    names = tuple(
        wire.ContextNameDTO(id=item, kind=kind, name=name, position=_triple(place))
        for (item, kind, name, _e, _n), place in zip(found, places, strict=True)
    )
    return msgspec.to_builtins(wire.LabelNamesResult(names=names, truncated=truncated)), {}
