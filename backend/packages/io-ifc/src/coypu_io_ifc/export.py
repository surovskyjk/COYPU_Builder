"""The IFC export (ADR 0024 §1, §3, §9; T-222 contract 7): `export(view, path, options, token)` writes one IFC
4.3 file from what an `IfcExportView` gives, and writes nothing to the document.

The products are created in a fixed order, by their container and then by GlobalId, so the STEP ids are the
same in two exports of an unchanged project. The file goes to a temporary file beside the target, which is
renamed on success: a cancelled or failed export leaves nothing. An entity whose kind has no mapping row, and
no item or override that names a class, is counted as unmapped (`ifc.unmapped`); one whose class is known but
whose products the export does not write yet is counted as deferred (`ifc.deferred`). Neither is left out
without a word. A generator is no product: the objects it generated are written, and it is not counted.

The report's notes are infos, not warnings (T-265): the sheets and sheet sets, which have no IFC class, are
left out and named once (`ifc.drawings_skipped`, drawings go to PDF and DXF), and the alignment segments under
1 mm merged into a neighbour are counted (`ifc.merged_segments`).

T-224 B adds the placed objects (`elements_objects`), the structures (`elements_structures`) and the quantity
sets (`quantity_sets`), each in a stage of its own. An object with no pose and a structure that was not laid
out are counted as deferred. A view without `item_meshes` or `quantities` (one written before T-224 B) writes
its objects without bodies and no quantity sets.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import numpy as np

from coypu_io_ifc import (
    alignment_export,
    elements_junction,
    elements_objects,
    elements_structures,
    elements_track,
    mapping,
    payload,
    quantity_sets,
    schedule,
    schema_table,
    spatial,
    stages,
)
from coypu_io_ifc import terrain as terrain_module
from coypu_io_ifc.errors import MESSAGES, refuse
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.psets import PropertyWriter
from coypu_io_ifc.view import EntityInfo, IfcExportView, TrackPiece
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError

DEFAULT_APPLICATION: Final = "COYPU Builder"
SLEEPER_OPTIONS: Final = ("instances", "none")
DESIGN_KIND: Final = "alignment_design"
JUNCTION_KIND: Final = "junction"
OBJECT_KIND: Final = "object"
GENERATOR_KIND: Final = "generator"
STRUCTURE_KIND: Final = "structure"
BODY_KINDS: Final = frozenset({STRUCTURE_KIND, *elements_structures.CABLE_KINDS})
DRAWING_KINDS: Final = frozenset({"sheet", "sheet_set"})
"""The drawing entities: no IFC class, left out with a note (T-265)."""
MAX_IDS: Final = 100
"""How many entities a warning names (T-291)."""


@dataclass(frozen=True)
class ExportOptions:
    """The options of an export.

    `terrain` (False) exports the terrain inside the corridor, widened by `terrain_buffer_m` (T-225).
    `sleepers` (`none`) exports the sleepers as instances (T-224). `time` fixes the header's time (ISO 8601)
    so two exports can be compared byte for byte; None takes the export time. `overwrite` replaces an existing
    file. `application` is named in the header.
    """

    terrain: bool = False
    sleepers: str = "none"
    time: str | None = None
    overwrite: bool = False
    application: str = DEFAULT_APPLICATION
    terrain_buffer_m: float = terrain_module.DEFAULT_BUFFER_M

    def __post_init__(self) -> None:
        if self.sleepers not in SLEEPER_OPTIONS:
            raise refuse("ifc.bad_option", option="sleepers", value=self.sleepers)
        if not terrain_module.buffer_ok(self.terrain_buffer_m):
            raise refuse("ifc.bad_option", option="terrain_buffer_m", value=self.terrain_buffer_m)
        if self.time is not None:
            try:
                datetime.fromisoformat(self.time)
            except ValueError:
                raise refuse("ifc.bad_option", option="time", value=self.time) from None


@dataclass(frozen=True)
class KindCount:
    kind: str
    count: int
    ids: tuple[str, ...] = ()  # the first `MAX_IDS` of the entities (T-291)


@dataclass(frozen=True)
class Keyed:
    """A warning of the export: its key, its named values and its English sentence (ADR 0019), and the first
    `MAX_IDS` of the entities it is about (T-291)."""

    key: str
    args: dict[str, Any]
    message: str
    ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExportSummary:
    path: str
    bytes: int
    products: int
    unmapped: tuple[KindCount, ...] = ()
    deferred: tuple[KindCount, ...] = ()
    warnings: tuple[Keyed, ...] = ()
    cursor_revision: int = 0
    notes: tuple[Keyed, ...] = ()  # infos (T-265)


@dataclass
class _Tally:
    unmapped: dict[str, list[str]] = field(default_factory=dict)  # the ids of the entities, by kind
    deferred: dict[str, list[str]] = field(default_factory=dict)
    drawings: int = 0
    merged: int = 0


def _miss(missed: dict[str, list[str]], entity: EntityInfo) -> None:
    missed.setdefault(entity.kind, []).append(entity.id)


def _kinds(missed: dict[str, list[str]]) -> tuple[KindCount, ...]:
    return tuple(KindCount(kind, len(ids), tuple(ids[:MAX_IDS])) for kind, ids in sorted(missed.items()))


def _ifcopenshell() -> Any:
    try:
        import ifcopenshell
    except ImportError:
        raise refuse("ifc.unavailable") from None
    return ifcopenshell


def _check_path(path: Path, overwrite: bool) -> None:
    if not path.is_absolute():
        raise refuse("ifc.path_not_absolute", path=str(path))
    if path.suffix.lower() != ".ifc":
        raise refuse("ifc.path_suffix", path=str(path))
    if path.exists() and not overwrite:
        raise refuse("ifc.overwrite_refused", path=str(path))


def _time_text(options: ExportOptions) -> str:
    if options.time is not None:
        return options.time
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S")


def _design_role(entity: EntityInfo) -> str:
    return "carriageway" if entity.mode in spatial.ROAD_MODES else "track"


def export(
    view: IfcExportView,
    path: Path,
    options: ExportOptions | None = None,
    token: CancelToken | None = None,
    temporary: Path | None = None,
) -> ExportSummary:
    """Writes the variant `view` reads to `path` (absolute, `.ifc`). Returns what it wrote; raises a keyed
    `MessageError` when the export is refused, and `Cancelled` when the token is cancelled first. The file is
    written to `temporary` (beside `path`; the caller names it and can remove it after a cancel) and renamed
    to `path` on success. Without one, a temporary name is made beside `path`. The time of each stage goes
    to the stage clock in effect (`stages.recording`, T-247)."""
    options = options or ExportOptions()
    clock = stages.current()
    token = token or CancelToken()
    ifcopenshell = _ifcopenshell()
    _check_path(path, options.overwrite)
    project = view.project()
    if project.crs_code is None:
        raise refuse("ifc.no_crs")
    variant = view.variant()
    revision = view.cursor_revision()
    entities = tuple(view.entities())
    token.check()
    stamp = _time_text(options)
    file = spatial.new_file(ifcopenshell, options.application, stamp, path.name)
    modes = {entity.mode for entity in entities if entity.kind == DESIGN_KIND and entity.mode}
    if any(entity.kind == JUNCTION_KIND for entity in entities):
        modes.add("heavy_rail")
    skeleton = spatial.build(file, project, modes)
    writer = PropertyWriter(file, skeleton.project_id)
    tally = _Tally()
    designs = [entity for entity in entities if entity.kind == DESIGN_KIND]
    origin = project.base_point or (0.0, 0.0, 0.0)
    base = np.array(origin, dtype=np.float64)
    sleepers = options.sleepers == "instances"
    ground = elements_track.Ground(skeleton)
    products: dict[str, Any] = {}
    curves: dict[str, Any] = {}
    ranges: dict[str, list[quantity_sets.PieceRange]] = {}
    for entity in sorted(designs, key=lambda e: (_design_role(e), _part_gid(skeleton, e))):
        token.check()
        resolved = mapping.effective_class(
            entity.kind, _design_role(entity), entity.item_ifc, entity.override
        )
        if resolved is None:
            _miss(tally.unmapped, entity)
            continue
        ifc_class, predefined, _source = resolved
        design = replace(entity, reference_track=_reference_gid(entity.reference_track))
        part = _write_part(skeleton, writer, design, ifc_class, predefined, variant.name, revision)
        key = str(uuid.UUID(entity.id))
        products[key] = part
        if design.alignment is not None:
            with clock.stage(stages.ALIGNMENTS):
                aligned = alignment_export.write_alignment(skeleton, design, design.alignment, part, origin)
                tally.merged += alignment_export.merged_segments(design.alignment, origin)
            curves[key] = _curve_3d(aligned)
        for kind, pieces in ((stages.RAILS, design.track_pieces), (stages.CORRIDOR, design.corridor_pieces)):
            if pieces is None:
                continue
            build = stages.build_stage(design.id, kind)
            started, built = time.perf_counter(), clock.spent(build)
            stream = clock.timed(build, pieces())
            if kind == stages.CORRIDOR:
                stream = _noting(stream, ranges.setdefault(key, []))
            elements_track.write_track(skeleton, design, part, stream, base, sleepers, writer, ground)
            spent = time.perf_counter() - started - (clock.spent(build) - built)
            clock.add(stages.entities_stage(design.id, kind), spent)
    meshes = view.item_meshes() if hasattr(view, "item_meshes") else {}
    objects = elements_objects.ObjectWriter(skeleton, writer, base, meshes, curves, variant.name, revision)
    structures = elements_structures.StructureWriter(skeleton, writer, base, variant.name, revision, ground)
    for entity in entities:
        if entity.kind in (DESIGN_KIND, GENERATOR_KIND):
            continue
        if entity.kind in DRAWING_KINDS:
            tally.drawings += 1
            continue
        token.check()
        if entity.kind == OBJECT_KIND:
            _write_object(entity, objects, products, tally, clock)
            continue
        resolved = mapping.effective_class(entity.kind, entity.role, entity.item_ifc, entity.override)
        if resolved is None:
            _miss(tally.unmapped, entity)
        elif entity.kind == JUNCTION_KIND and entity.junction_part is not None:
            written, _object = mapping.written_type(resolved[0], resolved[1])
            with clock.stage(stages.JUNCTIONS):
                elements_junction.write_junction(
                    skeleton, entity, entity.junction_part(), resolved[0], written, base, writer
                )
            products[str(uuid.UUID(entity.id))] = file.by_guid(global_id(entity.id))
        elif entity.kind in BODY_KINDS and entity.structure_bodies is not None:
            with clock.stage(stages.STRUCTURES):
                bodies = entity.structure_bodies()
                product = structures.write(entity, bodies, (resolved[0], resolved[1]))
            if product is None:
                _miss(tally.deferred, entity)
            else:
                products[str(uuid.UUID(entity.id))] = product
        else:
            _miss(tally.deferred, entity)
    extra: list[Keyed] = []
    if hasattr(view, "quantities"):
        token.check()
        with clock.stage(stages.QUANTITIES):
            result = view.quantities()
            if result is None:
                args = {"variant": variant.name}
                extra.append(Keyed("ifc.no_quantities", args, MESSAGES["ifc.no_quantities"].format(**args)))
            else:
                quantity_sets.write(skeleton, result, products, ranges)
    stage_infos = tuple(sorted(view.stages(), key=lambda stage: (stage.order, stage.id)))
    if stage_infos:
        token.check()
        with clock.stage(stages.SCHEDULE):
            schedule.write(skeleton, schedule.stage_works(file, stage_infos, entities), stamp, variant.name)
    if options.terrain:
        token.check()
        tiles = view.terrain_tiles(options.terrain_buffer_m)
        if tiles is None:
            extra.append(Keyed("ifc.no_terrain", {}, MESSAGES["ifc.no_terrain"]))
        else:
            with clock.stage(stages.TERRAIN):
                terrain_module.write(skeleton, tiles, origin)
    summary_warnings = (*_warnings(tally), *extra)
    products = len(file.by_type("IfcProduct"))
    with clock.stage(stages.WRITE):
        written = _write(file, path, token, temporary)
    return ExportSummary(
        path=str(path),
        bytes=written,
        products=products,
        unmapped=_kinds(tally.unmapped),
        deferred=_kinds(tally.deferred),
        warnings=summary_warnings,
        cursor_revision=revision,
        notes=_notes(tally),
    )


def _write_part(
    skeleton: spatial.Skeleton,
    writer: PropertyWriter,
    entity: EntityInfo,
    ifc_class: str,
    predefined: str | None,
    variant_name: str,
    revision: int,
) -> Any:
    if not schema_table.is_product_class(ifc_class):
        raise refuse("ifc.not_product", ifc_class=ifc_class)
    written, object_type = mapping.written_type(ifc_class, predefined)
    part = spatial.add_part(skeleton, entity.id, ifc_class, written, entity.name)
    if object_type is not None:
        part.ObjectType = object_type
    writer.attach(part, entity, ifc_class, written, variant_name, revision)
    return part


def _write_object(
    entity: EntityInfo,
    objects: elements_objects.ObjectWriter,
    products: dict[str, Any],
    tally: _Tally,
    clock: stages.StageClock,
) -> None:
    resolved = mapping.object_class(entity.role, entity.item_ifc, entity.override)
    if resolved is None:
        _miss(tally.unmapped, entity)
        return
    if not schema_table.is_product_class(resolved[0]):
        raise refuse("ifc.not_product", ifc_class=resolved[0])
    with clock.stage(stages.OBJECTS):
        product = objects.write(entity, resolved[0], resolved[1])
    if product is None:
        _miss(tally.deferred, entity)
    else:
        products[str(uuid.UUID(entity.id))] = product


def _curve_3d(alignment: Any) -> Any | None:
    """The 3D curve of an exported alignment: the item of its `Curve3D` representation."""
    shape = alignment.Representation
    for representation in () if shape is None else shape.Representations:
        if representation.RepresentationType == "Curve3D" and representation.Items:
            return representation.Items[0]
    return None


def _noting(pieces: Iterable[TrackPiece], into: list[quantity_sets.PieceRange]) -> Iterator[TrackPiece]:
    """The pieces as they come, each one's key and range noted in `into` for the quantity sets."""
    for piece in pieces:
        into.append(quantity_sets.PieceRange(piece.key, float(piece.station_from), float(piece.station_to)))
        yield piece


def _reference_gid(reference: str | None) -> str | None:
    """A derived track's reference, as the GlobalId of its design (COYPU_Design.ReferenceTrack)."""
    return None if reference is None else global_id(reference)


def _part_gid(skeleton: spatial.Skeleton, entity: EntityInfo) -> str:
    return skeleton.gid(f"part/track/{uuid.UUID(entity.id)}")


def _warnings(tally: _Tally) -> tuple[Keyed, ...]:
    found: list[Keyed] = []
    for key, counts in (("ifc.unmapped", tally.unmapped), ("ifc.deferred", tally.deferred)):
        for missed in _kinds(counts):
            args = {"count": missed.count, "kind": missed.kind.replace("_", " ")}
            found.append(Keyed(key, args, MESSAGES[key].format(**args), missed.ids))
    return tuple(found)


def _notes(tally: _Tally) -> tuple[Keyed, ...]:
    found: list[Keyed] = []
    for key, count in (("ifc.drawings_skipped", tally.drawings), ("ifc.merged_segments", tally.merged)):
        if count:
            args = {"count": count}
            found.append(Keyed(key, args, MESSAGES[key].format(**args)))
    return tuple(found)


def _keyed_json(items: Iterable[Keyed]) -> list[dict[str, Any]]:
    return [
        {
            "key": w.key,
            "args": {k: _plain(v) for k, v in w.args.items()},
            "message": w.message,
            "ids": list(w.ids),
        }
        for w in items
    ]


def _write(file: Any, path: Path, token: CancelToken, temporary: Path | None = None) -> int:
    if temporary is None:
        try:
            handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.stem + "-", suffix=".ifc.tmp")
        except OSError as exc:
            raise refuse("ifc.cannot_write", path=str(path), reason=str(exc)) from None
        os.close(handle)
        temporary = Path(name)
    try:
        token.check()
        file.write(str(temporary))
        token.check()
        os.replace(temporary, path)
    except Cancelled:
        _discard(str(temporary))
        raise
    except OSError as exc:
        _discard(str(temporary))
        raise refuse("ifc.cannot_write", path=str(path), reason=str(exc)) from None
    except BaseException:
        _discard(str(temporary))
        raise
    return path.stat().st_size


def _discard(temporary: str) -> None:
    try:
        os.remove(temporary)
    except OSError:
        pass


EXPORT_JOB_TARGET: Final = "coypu_io_ifc.export:export_job"
"""The module-level target the server gives `coypu_io_gis.jobs.run_job` for an export (ADR 0003 addendum)."""


def _plain(value: Any) -> Any:
    return value if value is None or isinstance(value, str | int | float | bool) else str(value)


def export_job(snapshot: str, path: str, temporary: str, options: ExportOptions) -> str:
    """The export as a child-process job (T-224 A round 3). It writes `temporary` beside `path` and renames it
    on success; the caller removes `temporary` after a cancel. Returns a JSON report: the summary, or the
    keyed refusal, which the parent re-raises (a `MessageError` is a `ValueError`, and a child's `ValueError`
    would lose its key)."""
    clock = stages.StageClock()
    idle, _peak = stages.memory_bytes()
    with clock.stage(stages.READ):
        view = payload.read(Path(snapshot))
    try:
        with stages.recording(clock):
            summary = export(view, Path(path), options, CancelToken(), Path(temporary))
    except MessageError as exc:
        refusal = {"key": exc.key, "args": {k: _plain(v) for k, v in exc.message_args.items()}}
        return json.dumps({"refused": {**refusal, "message": exc.message}}, allow_nan=False)
    finally:
        stages.write_log(clock, idle)
    report = {
        "path": summary.path,
        "bytes": summary.bytes,
        "products": summary.products,
        "unmapped": [[k.kind, k.count, list(k.ids)] for k in summary.unmapped],
        "deferred": [[k.kind, k.count, list(k.ids)] for k in summary.deferred],
        "warnings": _keyed_json(summary.warnings),
        "notes": _keyed_json(summary.notes),
        "cursor_revision": summary.cursor_revision,
    }
    return json.dumps({"summary": report}, allow_nan=False)


def _kind_count(kind: object, count: Any, ids: Sequence[object] = ()) -> KindCount:
    return KindCount(str(kind), int(count), tuple(str(item) for item in ids))


def _keyed(data: Mapping[str, Any]) -> Keyed:
    ids = tuple(str(item) for item in data.get("ids", ()))
    return Keyed(str(data["key"]), dict(data["args"]), str(data["message"]), ids)


def decode_report(text: object) -> ExportSummary:
    """The summary of an `export_job` report. The parent checks every field it reads, and re-raises a refusal
    as the keyed `MessageError` it was."""
    try:
        data = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise refuse("ifc.report_malformed")
    if "refused" in data:
        refused = data["refused"]
        if not (isinstance(refused, dict) and isinstance(refused.get("key"), str)):
            raise refuse("ifc.report_malformed")
        raise MessageError(refused["key"], dict(refused.get("args", {})), str(refused.get("message", "")))
    report = data.get("summary")
    if not isinstance(report, dict):
        raise refuse("ifc.report_malformed")
    try:
        pairs = [_kind_count(*item) for item in report["unmapped"]]
        deferred = [_kind_count(*item) for item in report["deferred"]]
        warnings = tuple(_keyed(w) for w in report["warnings"])
        notes = tuple(_keyed(w) for w in report.get("notes", ()))
        return ExportSummary(
            path=str(report["path"]),
            bytes=int(report["bytes"]),
            products=int(report["products"]),
            unmapped=tuple(pairs),
            deferred=tuple(deferred),
            warnings=warnings,
            cursor_revision=int(report["cursor_revision"]),
            notes=notes,
        )
    except (KeyError, TypeError, ValueError):
        raise refuse("ifc.report_malformed") from None
