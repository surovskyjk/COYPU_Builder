"""The IFC export (ADR 0024 §1, §3, §9; T-222 contract 7): `export(view, path, options, token)` writes one
IFC 4.3
file from what an `IfcExportView` gives, and writes nothing to the document.

The products are created in a fixed order, by their container and then by GlobalId, so the STEP ids are the
same in
two exports of an unchanged project. The file goes to a temporary file beside the target, which is renamed on
success: a cancelled or failed export leaves nothing. An entity whose kind has no mapping row, and no item or
override that names a class, is counted as unmapped (`ifc.unmapped`); one whose class is known but whose
products
the export does not write yet is counted as deferred (`ifc.deferred`). Neither is left out without a word.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from coypu_io_ifc import alignment_export, mapping, schedule, schema_table, spatial
from coypu_io_ifc import terrain as terrain_module
from coypu_io_ifc.errors import MESSAGES, refuse
from coypu_io_ifc.guid import global_id
from coypu_io_ifc.psets import PropertyWriter
from coypu_io_ifc.view import EntityInfo, IfcExportView
from coypu_kernel.cancel import Cancelled, CancelToken

DEFAULT_APPLICATION: Final = "COYPU Builder"
SLEEPER_OPTIONS: Final = ("instances", "none")
DESIGN_KIND: Final = "alignment_design"


@dataclass(frozen=True)
class ExportOptions:
    """The options of an export.

    `terrain` (False) exports the terrain inside the corridor, widened by `terrain_buffer_m` (T-225).
    `sleepers`
    (`none`) exports the sleepers as instances (T-224). `time` fixes the header's time (ISO 8601) so two
    exports
    can be compared byte for byte; None takes the export time. `overwrite` replaces an existing file.
    `application` is named in the header.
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


@dataclass(frozen=True)
class Keyed:
    """A warning of the export: its key, its named values and its English sentence (ADR 0019)."""

    key: str
    args: dict[str, Any]
    message: str


@dataclass(frozen=True)
class ExportSummary:
    path: str
    bytes: int
    products: int
    unmapped: tuple[KindCount, ...] = ()
    deferred: tuple[KindCount, ...] = ()
    warnings: tuple[Keyed, ...] = ()
    cursor_revision: int = 0


@dataclass
class _Tally:
    unmapped: Counter = field(default_factory=Counter)
    deferred: Counter = field(default_factory=Counter)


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
    view: IfcExportView, path: Path, options: ExportOptions | None = None, token: CancelToken | None = None
) -> ExportSummary:
    """Writes the variant `view` reads to `path` (absolute, `.ifc`). Returns what it wrote; raises a keyed
    `MessageError` when the export is refused, and `Cancelled` when the token is cancelled first."""
    options = options or ExportOptions()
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
    skeleton = spatial.build(file, project, modes)
    writer = PropertyWriter(file, skeleton.project_id)
    tally = _Tally()
    designs = [entity for entity in entities if entity.kind == DESIGN_KIND]
    origin = project.base_point or (0.0, 0.0, 0.0)
    for entity in sorted(designs, key=lambda e: (_design_role(e), _part_gid(skeleton, e))):
        token.check()
        resolved = mapping.effective_class(
            entity.kind, _design_role(entity), entity.item_ifc, entity.override
        )
        if resolved is None:
            tally.unmapped[entity.kind] += 1
            continue
        ifc_class, predefined, _source = resolved
        design = replace(entity, reference_track=_reference_gid(entity.reference_track))
        part = _write_part(skeleton, writer, design, ifc_class, predefined, variant.name, revision)
        if design.alignment is not None:
            alignment_export.write_alignment(skeleton, design, design.alignment, part, origin)
    for entity in entities:
        if entity.kind == DESIGN_KIND:
            continue
        resolved = mapping.effective_class(entity.kind, entity.role, entity.item_ifc, entity.override)
        if resolved is None:
            tally.unmapped[entity.kind] += 1
        else:
            tally.deferred[entity.kind] += 1
    stages = tuple(sorted(view.stages(), key=lambda stage: (stage.order, stage.id)))
    if stages:
        token.check()
        schedule.write(skeleton, schedule.stage_works(file, stages, entities), stamp, variant.name)
    extra: list[Keyed] = []
    if options.terrain:
        token.check()
        tiles = view.terrain_tiles(options.terrain_buffer_m)
        if tiles is None:
            extra.append(Keyed("ifc.no_terrain", {}, MESSAGES["ifc.no_terrain"]))
        else:
            terrain_module.write(skeleton, tiles, origin)
    summary_warnings = (*_warnings(tally), *extra)
    products = len(file.by_type("IfcProduct"))
    written = _write(file, path, token)
    return ExportSummary(
        path=str(path),
        bytes=written,
        products=products,
        unmapped=tuple(KindCount(kind, count) for kind, count in sorted(tally.unmapped.items())),
        deferred=tuple(KindCount(kind, count) for kind, count in sorted(tally.deferred.items())),
        warnings=summary_warnings,
        cursor_revision=revision,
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


def _reference_gid(reference: str | None) -> str | None:
    """A derived track's reference, as the GlobalId of its design (COYPU_Design.ReferenceTrack)."""
    return None if reference is None else global_id(reference)


def _part_gid(skeleton: spatial.Skeleton, entity: EntityInfo) -> str:
    return skeleton.gid(f"part/track/{uuid.UUID(entity.id)}")


def _warnings(tally: _Tally) -> tuple[Keyed, ...]:
    found: list[Keyed] = []
    for key, counts in (("ifc.unmapped", tally.unmapped), ("ifc.deferred", tally.deferred)):
        for kind, count in sorted(counts.items()):
            args = {"count": count, "kind": kind}
            found.append(Keyed(key, args, MESSAGES[key].format(**args)))
    return tuple(found)


def _write(file: Any, path: Path, token: CancelToken) -> int:
    try:
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.stem + "-", suffix=".ifc.tmp")
    except OSError as exc:
        raise refuse("ifc.cannot_write", path=str(path), reason=str(exc)) from None
    os.close(handle)
    try:
        token.check()
        file.write(temporary)
        token.check()
        os.replace(temporary, path)
    except Cancelled:
        _discard(temporary)
        raise
    except OSError as exc:
        _discard(temporary)
        raise refuse("ifc.cannot_write", path=str(path), reason=str(exc)) from None
    except BaseException:
        _discard(temporary)
        raise
    return path.stat().st_size


def _discard(temporary: str) -> None:
    try:
        os.remove(temporary)
    except OSError:
        pass
