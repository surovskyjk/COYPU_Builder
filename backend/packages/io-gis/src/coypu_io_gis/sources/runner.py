"""Inspect and import orchestration: CRS resolution, clip geometry, hashing, reconciliation (ADR 0009).

The flow is the one the ADR fixes: `inspect_source` reports what a source declares and proposes settings; the
caller confirms or overrides them; `run_import` resolves the coordinate transform from exactly those
settings, clips, reads, reconciles GUIDs against an earlier import when asked, and returns the
`SourceDataset` record with the payloads.
Nothing here touches the project or the wire format."""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import numpy as np

from coypu_document import cache as provider_cache
from coypu_document import codec as document_codec
from coypu_document.coypub import StoredReading, now_iso
from coypu_document.store import ProjectStore, StagedImport, StoredFile, aliased_inputs, oversize, quoted
from coypu_io_gis.envelope import EnvelopeOptions, GisExtraMissing, corridor_envelope, gis_extra_missing
from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_io_gis.providers import canonical_query, clip_from_query, fetch, is_snapshot
from coypu_io_gis.providers.fetch import CacheMiss, ServiceUnreachable
from coypu_io_gis.sources import payload_codec
from coypu_io_gis.sources.registry import (
    CrsTransform,
    ImportedObject,
    InspectReport,
    ReaderFailure,
    SourceProvider,
    SourceReader,
    known_digest,
    parse_scope,
    providers,
    reader_for,
    sha256_file,
)
from coypu_io_gis.sources.warned import as_ref, texts, warned
from coypu_io_gis.terrain.archive import extraction_scope, release
from coypu_kernel import __version__, datum
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.ids import EntityId, new_id
from coypu_kernel.messages import render
from coypu_kernel.terrain import TerrainGrid, TerrainPoints, TerrainTin
from coypu_kernel.terrain_surface import source_resolution_m
from coypu_model.context import CONTEXT_KINDS, ContextFeature, check_limits, classify, feature_hash
from coypu_model.context_models import ContextProduct
from coypu_model.sources import (
    MAX_REPORTED_CHANGES,
    Anchor,
    BBoxClip,
    ChangeReport,
    ClipRegion,
    FileOrigin,
    ImportSettings,
    ProviderOrigin,
    Reconciliation,
    SourceDataset,
    SourceKind,
    anchor_or_none,
    change_report,
    reconcile,
)
from coypu_protocol.messages import MessageRef

if TYPE_CHECKING:
    from pyproj import CRS, Transformer

_NOTES: ContextVar[list[MessageRef] | None] = ContextVar("import_notes", default=None)
_FETCH_NOTES: ContextVar[list[MessageRef] | None] = ContextVar("fetch_notes", default=None)
_IMPORT_KIND: ContextVar[SourceKind | None] = ContextVar("import_kind", default=None)
# The label of each embedded body of a snapshot read (T-156 A2), or None for a read that has no snapshot.
_BODY_LABELS: ContextVar[tuple[str, ...] | None] = ContextVar("snapshot_bodies", default=None)
# The Krovak variants whose positive-valued X/Y axes `resolve_coordinates` turns into East-North values; the
# resolved coordinates are then in the East-North twin of the declared CRS, which is what gets reprojected.
_KROVAK_EAST_NORTH = {5513: 5514, 2065: 5221, 8352: 8353}
UNKNOWN_LICENCE = "unknown"
# The world-file extensions GDAL reads beside an image, by the image's extension. Checked against GDAL through
# rasterio 1.5: `.jgw` and `.jpgw` apply to a `.jpg`, `.jpegw` only to a `.jpeg`, `.prj` is not read, and a
# `.tiff` takes `.tiffw` where a `.tif` takes `.tifw` (fourth review, V5).
WORLD_FILE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    ".jpg": ("jgw", "jpgw", "wld"),
    ".jpeg": ("jgw", "jpgw", "wld", "jpegw"),
    ".png": ("pgw", "pngw", "wld"),
    ".tif": ("tfw", "tifw", "wld"),
    ".tiff": ("tfw", "tiffw", "wld"),
}
# The GDAL driver each raster input is read with, by its lower-cased extension (fourth review, V1). With no
# driver GDAL picks one by content, so a stored file of another format (a VRT naming other rasters, a GeoTIFF
# in a `.png`) would be read as that format. A driver given by name refuses it instead.
RASTER_DRIVERS: dict[str, str] = {
    ".tif": "GTiff",
    ".tiff": "GTiff",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
}


class CrsRequired(Exception):
    """The source declares no CRS and the settings give none; the handler maps this to `E_CRS_REQUIRED`."""


class UnknownAlignment(LookupError):
    """A corridor clip names an alignment the project does not have."""


class NoAlignments(ValueError):
    """A corridor clip needs at least one alignment and the project has none."""


class SnapshotBodyUnreadable(ValueError):
    """An embedded body of a snapshot source that its reader cannot read. The message names the body by its
    index and kind only, never its text or a path (T-156 A2)."""


@dataclass(frozen=True)
class ImportOutcome:
    dataset: SourceDataset
    payloads: dict[EntityId, object]  # keyed by the object's GUID
    reconciliation: Reconciliation
    warnings: tuple[str, ...]
    resolution_m: float | None = None  # terrain: the finest declared resolution of the objects (T-133)
    cache_files: tuple[str, ...] = ()  # provider imports: the cache-relative files read (pinned when stored)
    files: tuple[StoredFile, ...] = ()  # file imports: the working copies, inputs first (T-145, A2)
    fetched_at: str | None = None  # provider imports: the newest recorded response time, UTC (T-156 A2)
    # the fingerprint of this parse and its products, for a source that embeds its data (T-181, F90)
    reading: StoredReading | None = None
    # the keyed form of each warning, parallel to `warnings` (T-250, F214); a plugin's sentence has no key
    warning_refs: tuple[MessageRef, ...] = ()


def raster_driver(path: Path) -> str:
    """The GDAL driver that reads the raster `path`: the one its extension names (`RASTER_DRIVERS`).

    Raises `ValueError` for an extension no raster driver is named for."""
    try:
        return RASTER_DRIVERS[path.suffix.lower()]
    except KeyError:
        raise ValueError(f"'{path.name}' is not a raster the project reads") from None


def companions_beside(path: Path) -> tuple[Path, ...]:
    """The files GDAL lists for a raster, less the input (re-review item 1).

    The list is GDAL's own, `rasterio` `dataset.files` (`GDALGetFileList`), read when the input is opened with
    its own driver, so no folder is listed.
    Staging checks each one: it must sit in the input's folder, begin with the input's stem, and have a stored
    type in `COMPANION_SUFFIXES`, or the import is refused.
    A file that is not a raster has none here: its reader reports that."""
    if path.suffix.lower() not in WORLD_FILE_EXTENSIONS:
        return ()
    try:
        import rasterio
    except ImportError:
        return ()
    try:
        with rasterio.open(path, driver=raster_driver(path)) as ds:
            listed = list(ds.files or ())
    except (OSError, rasterio.errors.RasterioError):
        return ()
    own = os.path.normcase(os.path.abspath(path))
    return tuple(Path(name) for name in listed if os.path.normcase(os.path.abspath(name)) != own)


def content_hash(path: Path) -> str:
    """The SHA-256 of a file and of the companion files beside it, so a changed world file, overview or mask
    counts as a changed object (review item 8 and re-review item 5)."""
    files = [path, *companions_beside(path)]
    return hashlib.sha256("".join(sha256_file(f) for f in files).encode("ascii")).hexdigest()


def _companions_of(reader: SourceReader) -> Callable[[Path], tuple[Path, ...]]:
    declared = getattr(reader, "companions", None)
    return (lambda path: tuple(declared(path))) if declared is not None else (lambda path: ())


def companions_for(format_id: str, path: Path) -> tuple[Path, ...]:
    """The files the reader `format_id` reads beside `path` now, for a check of a linked file (T-312)."""
    return _companions_of(reader_for(path, format_id=format_id))(path)


def note(message: str | MessageRef) -> None:
    """Called by a reader while it reads: a warning for the import in progress, for example why a file
    contributed no object. A built-in reader gives it keyed (`warned`, T-250); a plugin's bare sentence is
    kept with no key. Ignored outside an import."""
    _add_note(_NOTES.get(), message)


def _add_note(notes: list[MessageRef] | None, message: str | MessageRef) -> None:
    ref = as_ref(message)
    if notes is not None and all(held.message != ref.message for held in notes):
        notes.append(ref)


def import_kind() -> SourceKind | None:
    """The kind of the import in progress, or None outside one. A reader whose limits depend on the kind, such
    as OSM XML's, reads it here; the inspect of an import and its read both run under the same kind (T-150
    B)."""
    return _IMPORT_KIND.get()


@contextmanager
def _import_kind_scope(kind: SourceKind | None) -> Iterator[None]:
    token = _IMPORT_KIND.set(kind)
    try:
        yield
    finally:
        _IMPORT_KIND.reset(token)


def fetch_note(message: str | MessageRef) -> None:
    """Called by a provider while it fetches: a warning for the import in progress, for example a tile that
    was skipped, or what the data is. Keyed as `note` is.
    It is stored with the source.
    Ignored outside a provider import."""
    _add_note(_FETCH_NOTES.get(), message)


def _call_reader[T](label: str, call: Callable[[], T]) -> T:
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    try:
        return call()
    except (ValueError, OSError, ProjError, GisExtraMissing, CrsRequired, Cancelled):
        raise
    except Exception as exc:
        raise ReaderFailure(f"{label} failed: {type(exc).__name__}: {exc}") from exc


def _per_body[T](labels: tuple[str, ...] | None, index: int, call: Callable[[], T]) -> T:
    """`call`, which reads the embedded body `index` of a snapshot (T-156 A2). Any failure but a missing
    dependency becomes `SnapshotBodyUnreadable`, which names the body and never the exception's text, since a
    reader's message may quote the body. Outside a snapshot read, `call` runs as it is."""
    if labels is None:
        return call()
    try:
        return call()
    except GisExtraMissing:
        raise
    except Exception:
        raise SnapshotBodyUnreadable(f"{labels[index]} could not be read") from None


def _unique_keys(labels: tuple[str, ...] | None, index: int, body: list, keys: set[str]) -> None:
    """Refuses a snapshot body whose object key an earlier object already has: that body's failure, so it
    gets the same reason as any other unreadable body (T-156 A2 review, finding 7). Outside a snapshot read
    nothing is checked here: the import checks its keys whole."""
    if labels is None:
        return
    for item in body:
        key = getattr(item, "key", None)
        if isinstance(key, str):
            if key in keys:
                raise SnapshotBodyUnreadable(f"{labels[index]} could not be read")
            keys.add(key)


def as_paths(path: Path | str | Sequence[Path | str]) -> tuple[Path, ...]:
    """One path or a list of them as a tuple of distinct `Path`s. Raises `ValueError` for none or a repeat."""
    items = [Path(path)] if isinstance(path, (str, Path)) else [Path(p) for p in path]
    if not items:
        raise ValueError("no path given")
    seen: set[Path] = set()
    for item in items:
        if item in seen:
            raise ValueError(f"path '{item}' is given twice")
        seen.add(item)
    return tuple(items)


def reader_for_all(
    paths: Sequence[Path], format_id: str | None = None, kind: SourceKind | None = None
) -> SourceReader:
    """The one reader that fits every file; files that need different readers are refused.
    `kind` restricts the choice to readers of that kind (see `registry.reader_for`)."""
    readers = {id(r): r for r in (reader_for(p, format_id, kind) for p in paths)}
    if len(readers) > 1:
        names = ", ".join(sorted(r.format_id for r in readers.values()))
        raise ValueError(f"the files are of different formats ({names}); import one format at a time")
    return next(iter(readers.values()))


def inspect_source(
    path: Path | str | Sequence[Path | str], format_id: str | None = None, kind: SourceKind | None = None
) -> tuple[SourceReader, InspectReport]:
    """Pick the reader and ask it what the source holds.
    A source with no declared CRS gets a warning here, whatever the reader says, because import will refuse
    it unless the settings supply one.
    Several paths are one source: their counts are summed, their extents united, and files declaring
    different CRSs are reported with no declared CRS and a warning.
    `kind` picks among the readers of that kind."""
    paths = as_paths(path)
    reader = reader_for_all(paths, format_id, kind)
    if kind is not None and kind not in reader.kinds:
        raise ValueError(f"reader '{reader.format_id}' does not read {kind.value} sources")
    # the parse scope keeps the parse for the import that follows: an inspect then an import parse a file once
    # (T-163, F81), and the cache checks the file's size and mtime, so a changed file is parsed again
    # an inspect given its kind reads under it, as its import will, so the parse the import reuses is the same
    # parse (T-163, F81); the readers whose parse depends on the kind are the ones that read `import_kind`
    with extraction_scope(), parse_scope(), _import_kind_scope(kind):
        report = _merge_reports(paths, [_inspect(reader, p) for p in paths])
    # a reader of several kinds reports the kind asked for (T-150)
    if kind is not None and len(reader.kinds) > 1:
        report = replace(report, kind=kind)
    report = replace(report, warning_refs=warning_refs_of(report))
    if report.declared_crs is None:
        warning = render(GIS_MESSAGES, "import.no_crs", {})
        if warning not in report.warnings:
            report = replace(
                report,
                warnings=(*report.warnings, warning),
                warning_refs=(*warning_refs_of(report), _keyed("import.no_crs", warning)),
            )
    return reader, report


def _keyed(key: str, message: str, args: Mapping[str, str | int | float] | None = None) -> MessageRef:
    return MessageRef(key=key, args=dict(args or {}), message=message)


def warning_refs_of(report: InspectReport) -> tuple[MessageRef, ...]:
    """The keyed form of each warning of `report`, parallel to `warnings` (ADR 0019): the reader's own
    references when it gave one for each warning, else an unkeyed reference carrying the English of each."""
    if len(report.warning_refs) == len(report.warnings):
        return report.warning_refs
    return tuple(_keyed("", warning) for warning in report.warnings)


def _merge_reports(paths: Sequence[Path], reports: Sequence[InspectReport]) -> InspectReport:
    if len(reports) == 1:
        return reports[0]
    first = reports[0]
    declared = {r.declared_crs for r in reports}
    warnings: dict[str, list[str]] = {}
    refs: dict[str, MessageRef] = {}
    for path, report in zip(paths, reports, strict=True):
        for warning, ref in zip(report.warnings, warning_refs_of(report), strict=True):
            warnings.setdefault(warning, []).append(path.name)
            refs.setdefault(warning, ref)
    merged: list[str] = []
    merged_refs: list[MessageRef] = []
    for warning, names in warnings.items():
        if len(names) == len(reports):
            merged.append(warning)
            merged_refs.append(refs[warning])
        else:
            shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
            merged.append(f"{warning} [{shown}]")
            if refs[warning].key == "import.no_crs":
                merged_refs.append(_keyed("import.no_crs_files", merged[-1], {"files": shown}))
            else:  # the file's own warning, its files named in the English and in `files` (T-250)
                ref = refs[warning]
                merged_refs.append(_keyed(ref.key, merged[-1], {**ref.args, "files": shown}))
    declared_crs = first.declared_crs
    if len(declared) > 1:
        declared_crs = None
        listing = ", ".join(sorted(d if d is not None else "none" for d in declared))
        merged.append(render(GIS_MESSAGES, "import.crs_differs", {"listing": listing}))
        merged_refs.append(_keyed("import.crs_differs", merged[-1], {"listing": listing}))
    counts: dict[str, int] = {}
    for report in reports:
        for key, value in report.counts.items():
            counts[key] = counts.get(key, 0) + int(value)
    extents = [r.extent for r in reports if r.extent is not None]
    extent = (
        (
            min(e[0] for e in extents),
            min(e[1] for e in extents),
            max(e[2] for e in extents),
            max(e[3] for e in extents),
        )
        if extents
        else None
    )
    licences = {r.licence_hint for r in reports}
    suggested = first.suggested
    if suggested.horizontal_crs != declared_crs:
        suggested = replace(suggested, horizontal_crs=declared_crs)
    dtypes = {r.nodata_dtype for r in reports}
    schemas = {r.schema for r in reports}
    return InspectReport(
        first.format_id,
        first.kind,
        declared_crs,
        extent,
        counts,
        suggested,
        first.licence_hint if len(licences) == 1 else None,
        tuple(merged),
        nodata_dtype=first.nodata_dtype if len(dtypes) == 1 else None,
        warning_refs=tuple(merged_refs),
        schema=first.schema if len(schemas) == 1 else None,
        # several meshes are placed one by one; the user is asked for a point when any of them needs it
        place=next(
            (r.place for r in reports if r.place is not None and r.place.how == "insertion"), first.place
        ),
    )


def _inspect(reader: SourceReader, path: Path) -> InspectReport:
    report = _call_reader(f"reader '{reader.format_id}'", lambda: reader.inspect(path))
    if not isinstance(report, InspectReport) or not isinstance(report.kind, SourceKind):
        raise ReaderFailure(f"reader '{reader.format_id}' returned a malformed inspect report")
    return report


# --- coordinates -------------------------------------------------------------------------------------------


def _parse_crs(text: str, what: str) -> CRS:
    from pyproj import CRS
    from pyproj.exceptions import CRSError  # deferred, as in _call_reader

    try:
        return CRS.from_user_input(text)
    except CRSError as exc:
        raise ValueError(f"{what} '{text}' is not a coordinate reference system pyproj understands") from exc


def _horizontal(crs: CRS, what: str, warnings: list[MessageRef]) -> CRS:
    if crs.is_compound:
        warnings.append(warned("import.compound_crs", what=what))
        crs = crs.sub_crs_list[0]
    if not (crs.is_projected or crs.is_geographic) or len(crs.axis_info) != 2 or crs.is_vertical:
        raise ValueError(f"{what} must be a horizontal 2D CRS (projected or geographic)")
    return crs


def _crs_string(crs: CRS) -> str:
    epsg = crs.to_epsg()
    return f"EPSG:{epsg}" if epsg is not None else crs.to_wkt()


def _operation(
    source: CRS, target: CRS, probe: tuple[float, float] | None = None
) -> tuple[str, float | None]:
    """Description and stated accuracy [m] of the operation pyproj applies between two CRSs.

    pyproj's `Transformer.description` stays "unavailable until proj_trans is called" whenever several
    operations compete, so the applied one is identified instead: the one `datum.transformer` serves the point
    with, or the candidate in `TransformerGroup` that reproduces its result at `probe` (a point in the target
    CRS, normally where the project lies), or failing that at the centre of the target CRS's area of use."""
    from pyproj import Transformer
    from pyproj.transformer import TransformerGroup  # deferred, as in _call_reader

    chosen = datum.transformer(_crs_string(source), _crs_string(target))
    candidates = TransformerGroup(source, target, always_xy=True).transformers
    point = None
    if probe is not None:
        point = Transformer.from_crs(target, source, always_xy=True).transform(*probe)
    elif target.area_of_use is not None:
        area = target.area_of_use
        lon, lat = (area.west + area.east) / 2.0, (area.south + area.north) / 2.0
        point = Transformer.from_crs("EPSG:4326", source, always_xy=True).transform(lon, lat)
    if point is not None and np.all(np.isfinite(point)):
        if isinstance(chosen, datum.SplitTransformer):
            return _described(chosen.at(*point))
        found = datum.applied(chosen, candidates, point)
        if found is not None:
            return _described(found)
    if isinstance(chosen, datum.SplitTransformer):
        return _described(chosen.czech)
    return _described(candidates[0] if candidates else chosen)


def _described(operation: Transformer) -> tuple[str, float | None]:
    description = operation.description or "unnamed operation"
    accuracy = operation.accuracy
    return description, (float(accuracy) if accuracy is not None and accuracy >= 0.0 else None)


def resolve_transform(
    settings: ImportSettings,
    declared_crs: str | None,
    project_crs: ProjectCRS,
    probe: tuple[float, float] | None = None,
    native_order: str = "NE",
) -> CrsTransform:
    """The coordinate transform for these settings.

    The source CRS is `settings.horizontal_crs`, or failing that `declared_crs`; with neither, `CrsRequired`.
    `probe` is a project-CRS point where the project lies; the recorded operation is the one pyproj applies
    there. `native_order` ("NE" or "EN") is what `coordinate_order="auto"` means for the reader: LandXML is
    "NE", point-cloud and raster readers declare "EN" (a `native_order` attribute on the reader).
    `coordinate_order` is applied through `coypu_io_landxml/dialects.py`, the unit through `linear_unit_m`.
    The pyproj operation description and accuracy are recorded. Overriding a declared CRS is warned about."""
    chosen = settings.horizontal_crs or declared_crs
    if chosen is None:
        raise CrsRequired(
            "the source declares no coordinate reference system and the import settings give none; "
            "set horizontal_crs"
        )
    warnings: list[MessageRef] = []
    source = _horizontal(
        _parse_crs(chosen, "horizontal_crs" if settings.horizontal_crs else "declared CRS"),
        "the source CRS",
        warnings,
    )
    if settings.horizontal_crs is not None and declared_crs is not None:
        try:
            same = _parse_crs(declared_crs, "declared CRS") == _parse_crs(
                settings.horizontal_crs, "horizontal_crs"
            )
        except ValueError:
            same = False
            warnings.append(warned("import.declared_crs_unparsed", declared=declared_crs))
        if not same:
            warnings.append(
                warned("import.crs_overridden", chosen=settings.horizontal_crs, declared=declared_crs)
            )
    if settings.vertical_crs is not None:
        _parse_crs(settings.vertical_crs, "vertical_crs")

    from pyproj import CRS
    from pyproj.exceptions import ProjError  # deferred, as in _call_reader

    twin = _KROVAK_EAST_NORTH.get(source.to_epsg() or 0)
    source_crs = ProjectCRS(CRS.from_epsg(twin) if twin is not None else source)
    if source_crs == project_crs:
        description, accuracy = "none", 0.0
    else:
        try:
            description, accuracy = _operation(source_crs.crs, project_crs.crs, probe)
        except ProjError as exc:
            raise ValueError(
                f"cannot transform from {_crs_string(source)} to the project CRS: {exc}"
            ) from exc
    return CrsTransform(
        source_crs=source_crs,
        project_crs=project_crs,
        coordinate_order=settings.coordinate_order,
        linear_unit_m=settings.linear_unit_m,
        effective_crs=_crs_string(source),
        declared_crs=declared_crs,
        description=description,
        accuracy_m=None if accuracy is None else float(accuracy),
        warnings=texts(warnings),
        native_order=native_order,
        warning_refs=tuple(warnings),
    )


# --- clip --------------------------------------------------------------------------------------------------


def _shapely():
    try:
        return import_module("shapely")
    except ImportError as exc:
        raise gis_extra_missing("shapely") from exc


def clip_polygon(clip: ClipRegion | None, alignments: Mapping[str, Alignment]):
    """The clip as a shapely Polygon or MultiPolygon in the project CRS, or `None` for no clip.
    A corridor goes through the corridor envelope of T-138, so its geometry is the one the portal export
    shows."""
    if clip is None:
        return None
    if isinstance(clip, BBoxClip):
        return _shapely().box(clip.min_e, clip.min_n, clip.max_e, clip.max_n)
    if clip.alignment_ids:
        missing = [i for i in clip.alignment_ids if i not in alignments]
        if missing:
            raise UnknownAlignment(f"unknown alignment_id '{missing[0]}'")
        chosen = [alignments[i] for i in clip.alignment_ids]
    else:
        chosen = list(alignments.values())
    if not chosen:
        raise NoAlignments("a corridor clip needs at least one alignment, and the project has none")
    options = EnvelopeOptions(clip.buffer_m, station_from=clip.station_from, station_to=clip.station_to)
    return corridor_envelope(chosen, options)


# --- import ------------------------------------------------------------------------------------------------


def _probe(polygon, alignments: Mapping[str, Alignment]) -> tuple[float, float] | None:
    """A project-CRS point inside the area the import concerns: the clip's centroid, else the start of the
    first alignment, else nothing."""
    if polygon is not None:
        centre = polygon.representative_point()
        return float(centre.x), float(centre.y)
    for alignment in alignments.values():
        e, n = alignment.horizontal.point(np.array([alignment.station_start]))[0]
        return float(e), float(n)
    return None


def cast_nodata(value: float, dtype: str | None) -> float:
    """A confirmed nodata as a floating-point raster's own type (F51).
    Godot reads a float32 nodata as the neighbouring double and sends it back one ulp off, so it is cast to
    the file's sample type before it is compared with the cells, and recorded as cast.
    Integer sample types, unknown types and a cast that is not finite keep the value as confirmed."""
    if dtype is None:
        return float(value)
    try:
        sample = np.dtype(dtype)
    except TypeError:  # a rasterio type numpy does not know, such as complex_int16
        return float(value)
    if not np.issubdtype(sample, np.floating):
        return float(value)
    with np.errstate(over="ignore"):
        cast = float(sample.type(value))
    return cast if np.isfinite(cast) else float(value)


def _origin_refusal(previous: SourceDataset | None, provider_id: str | None) -> str | None:
    """Why a re-import of `previous` from this origin is refused, or None (T-156 A2, round 5b).

    A provider source re-imports only from its own provider, and a file source only from files. `provider_id`
    is None for a file import. The message names both kinds, and is refused before anything is read or
    staged."""
    if previous is None:
        return None
    origin = previous.origin
    if provider_id is None:
        if isinstance(origin, ProviderOrigin):
            return (
                f"reimport_of is a provider source ('{origin.provider_id}'); a file import cannot "
                "re-import it, since a provider source re-imports only from its provider"
            )
        return None
    if not isinstance(origin, ProviderOrigin):
        return (
            f"reimport_of is a file source; a provider import ('{provider_id}') cannot re-import it, "
            "since a file source re-imports only from files"
        )
    if origin.provider_id != provider_id:
        return (
            f"reimport_of is a provider source from '{origin.provider_id}'; it re-imports only from that "
            f"provider, not from '{provider_id}'"
        )
    return None


def _new_entity_id() -> EntityId:
    return new_id().hex


def run_import(
    path: Path | str | Sequence[Path | str],
    kind: SourceKind,
    settings: ImportSettings,
    project_crs: ProjectCRS,
    alignments: Mapping[str, Alignment],
    *,
    name: str | None = None,
    format_id: str | None = None,
    previous: SourceDataset | None = None,
    make_id: Callable[[], EntityId] = _new_entity_id,
    provider: tuple[str, str] | None = None,
    licence: str | None = None,
    attribution: str = "",
    store: ProjectStore | None = None,
    staged: StagedImport | None = None,
    token: CancelToken | None = None,
    taken_ids: Iterable[str] = (),
    linked: bool = False,
) -> ImportOutcome:
    """Import one source, a file or a list of files read by the same reader, with the confirmed `settings`.

    With `previous`, objects are matched to that import on their own keys, so matched objects keep their GUID
    and the dataset keeps its id; without it every GUID is new.
    `previous` must have the same kind and format.
    `provider = (provider_id, canonical query JSON)` records a `ProviderOrigin` (with the file hashes)
    instead of a `FileOrigin`, and `licence` / `attribution` are the provider's; see `run_provider_import`.
    A confirmed nodata of a floating-point raster is recorded as cast to its sample type when the files share
    one sample type (F51).
    Otherwise each file is masked with the value cast to its own type, and the confirmed value is recorded.

    With `store`, a file import first copies its inputs and their companions into the store and reads the
    copies; the outcome's `files` are the rows the project file keeps. With `linked` too, the files are read
    where they are, and the rows are links that no root and no place is given yet (T-312).
    With `staged` (a project being opened), the readers read those working copies, and `paths` only give the
    names and the origin.
    A source that embeds its data (a file import with a store, or a snapshot) gets the reading of this parse
    (T-181): its fingerprint, and its payloads encoded as products, unless they are too large to keep.
    `token` is checked before each file is read; a cancel raises `Cancelled`.
    A reader with `object_ids(source_id, key)` names the ids an added object may take, in order of preference
    (T-226: an IFC product's expanded GlobalId); the first that is not in `taken_ids` (the ids the project
    already uses) nor given to another object is taken, else a fresh one from `make_id`.
    Raises `ValueError` for bad input, `CrsRequired`, `UnknownAlignment`, `NoAlignments`, `GisExtraMissing`,
    `OSError` and `ReaderFailure`."""
    refusal = _origin_refusal(previous, None if provider is None else provider[0])
    if refusal is not None:
        raise ValueError(refusal)
    if staged is None:
        paths = as_paths(path)
        for item in paths:
            if not item.is_absolute():
                raise ValueError(f"path must be absolute, got '{item}'")
        reader = reader_for_all(paths, format_id, kind)
    else:
        # The recorded names, never the working copies, since two identical files share one copy.
        paths = tuple(Path(recorded) for recorded in staged.names)
        reader = reader_for_all(list(staged.read_paths), format_id, kind)
    if kind not in reader.kinds:
        raise ValueError(f"reader '{reader.format_id}' does not read {kind.value} sources")
    if settings.layers is not None and not getattr(reader, "has_layers", False):
        raise ValueError(f"layers applies to GeoPackage files only, not to '{reader.format_id}'")
    if previous is not None and (previous.kind != kind or previous.format_id != reader.format_id):
        raise ValueError(
            f"reimport_of is a {previous.kind.value} source read as '{previous.format_id}', "
            f"not {kind.value} as '{reader.format_id}'"
        )
    if staged is None and store is not None and provider is None:
        stage = store.stage_in_place if linked else store.stage
        staged = stage(paths, _companions_of(reader), reader.suffixes)
    try:
        return _import_read(
            paths,
            reader,
            kind,
            settings,
            project_crs,
            alignments,
            name=name,
            make_id=make_id,
            previous=previous,
            provider=provider,
            licence=licence,
            attribution=attribution,
            staged=staged,
            store=store,
            token=token,
            taken_ids=taken_ids,
        )
    except BaseException:
        if staged is not None:
            staged.discard_created()  # a failed import leaves no copy that no source uses
        raise


def _check_listed_files(aliases: Sequence[Path], staged: StagedImport) -> None:
    """Refuse a working copy whose GDAL list holds a file the project does not hold beside it (fourth review,
    V1, defence in depth).

    The driver pin refuses a file of another format, so this only catches a file a driver lists beside a copy
    that the store does not hold. The message names the recorded file, never a path."""
    for index, alias in enumerate(aliases):
        held = {alias.name.lower(), *(row.name.lower() for row in staged.files if row.companion_of == index)}
        folder = os.path.normcase(os.path.abspath(alias.parent))
        for listed in companions_beside(alias):
            in_folder = os.path.normcase(os.path.abspath(listed.parent)) == folder
            if not in_folder or listed.name.lower() not in held:
                raise ValueError(f"'{alias.name}' lists a file beside it that the project does not hold")


def _listing_keys(
    paths: Sequence[Path], digests: Sequence[str], staged: StagedImport | None, reader: SourceReader
) -> list[tuple[str, tuple[str, ...]]]:
    """The dedupe key of each listed position: its main file's digest, and the sorted digests of its companion
    files (T-156 A2, round 6). Two positions share one inspection and report only when both are equal, so a
    byte-identical GeoTIFF with a `.tfw` beside it is not taken for the one without. A staged import reads its
    companions from the staged rows; otherwise they are the reader's companions beside each path."""
    if staged is not None:
        beside: dict[int, list[str]] = {}
        for row in staged.files:
            if row.companion_of is not None:
                beside.setdefault(row.companion_of, []).append(row.sha256)
        companions = [tuple(sorted(beside.get(index, ()))) for index in range(len(digests))]
    else:
        declared = _companions_of(reader)
        companions = [tuple(sorted(sha256_file(companion) for companion in declared(path))) for path in paths]
    return list(zip(digests, companions, strict=True))


def _import_read(
    paths: tuple[Path, ...],
    reader: SourceReader,
    kind: SourceKind,
    settings: ImportSettings,
    project_crs: ProjectCRS,
    alignments: Mapping[str, Alignment],
    *,
    name: str | None,
    make_id: Callable[[], EntityId],
    previous: SourceDataset | None,
    provider: tuple[str, str] | None,
    licence: str | None,
    attribution: str,
    staged: StagedImport | None,
    store: ProjectStore | None,
    token: CancelToken | None = None,
    taken_ids: Iterable[str] = (),
) -> ImportOutcome:
    """The read, reconciliation and record of `run_import`, on the inputs or their working copies."""
    notes: list[MessageRef] = []
    shown = list(paths)  # for a staged import, the recorded names, never a folder
    labels = _BODY_LABELS.get()
    with (
        extraction_scope(),
        aliased_inputs(staged, store) as aliases,
        parse_scope(consume=True),  # an import is the last use of its inspect's parse (T-163, F81)
        _import_kind_scope(kind),
    ):
        read_paths = list(aliases) if aliases is not None else list(paths)
        if staged is not None and aliases is not None:
            _check_listed_files(aliases, staged)
        digests = staged.digests if staged is not None else tuple(sha256_file(p) for p in paths)
        for read_path, digest in zip(read_paths, digests, strict=True):
            known_digest(
                Path(read_path), digest
            )  # the parse of each file is keyed on this digest, not rehashed
        keys = _listing_keys(paths, digests, staged, reader)
        firsts: dict[tuple[str, tuple[str, ...]], int] = {}  # the first position of each distinct listing
        for index, key in enumerate(keys):
            firsts.setdefault(key, index)
        inspected = {
            key: _per_body(labels, index, lambda i=index: _inspect(reader, read_paths[i]))
            for key, index in firsts.items()
        }  # each distinct listing is inspected once: the same bytes and companions give the same report
        # one report per listed position, as the merge has always taken them: a repeat repeats its report
        report = _merge_reports(shown, [inspected[key] for key in keys])
        if settings.nodata is not None:
            settings = replace(settings, nodata=cast_nodata(settings.nodata, report.nodata_dtype))
        polygon = clip_polygon(settings.clip, alignments)
        transform = resolve_transform(
            settings,
            report.declared_crs,
            project_crs,
            _probe(polygon, alignments),
            native_order=getattr(reader, "native_order", "NE"),
        )

        def read_all() -> list[ImportedObject]:
            found: list[ImportedObject] = []
            keys: set[str] = set()
            parsed: dict[str, list[ImportedObject]] = {}  # the first parse of each distinct snapshot body
            for index, p in enumerate(read_paths):
                if token is not None:
                    token.check()  # between files: an open stays cancellable (T-181)
                digest = digests[index]
                repeat = labels is not None and digest in parsed  # a snapshot repeat: _unique_keys refuses it
                if repeat:
                    body = parsed[digest]
                else:
                    body = _per_body(
                        labels, index, lambda p=p: list(reader.read(p, settings, transform, polygon))
                    )
                    if labels is not None:  # outside a snapshot each file's objects take its own name
                        parsed[digest] = body
                _unique_keys(labels, index, body, keys)
                found.extend(body)
                release(p)
            return found

        notes_token = _NOTES.set(notes)
        try:
            objects = _call_reader(f"reader '{reader.format_id}'", read_all)
        finally:
            _NOTES.reset(notes_token)
    objects, dropped = _classified(objects, kind, _attribute_scheme(reader))
    if dropped:
        notes.append(warned("import.not_of_kind", count=dropped, kind=kind.value))
    hashes: dict[str, str] = {}
    payloads_by_key: dict[str, object] = {}
    for item in objects:
        if not (
            isinstance(getattr(item, "key", None), str)
            and isinstance(getattr(item, "content_hash", None), str)
            and hasattr(item, "payload")
        ):
            raise ReaderFailure(
                f"reader '{reader.format_id}' yielded {type(item).__name__}, not an ImportedObject "
                "with a string key and content_hash"
            )
        if item.key in hashes:
            raise ValueError(f"reader '{reader.format_id}' produced the object key '{item.key}' twice")
        hashes[item.key] = item.content_hash
        payloads_by_key[item.key] = item.payload

    object_ids = getattr(reader, "object_ids", None)
    if callable(object_ids):
        dataset_id = previous.id if previous is not None else make_id()
        key_id = _key_ids(object_ids, dataset_id, previous, taken_ids, make_id)
        reconciliation = reconcile(previous.objects if previous is not None else (), hashes, make_id, key_id)
    else:
        reconciliation = reconcile(previous.objects if previous is not None else (), hashes, make_id)
        dataset_id = previous.id if previous is not None else make_id()
    payloads = {record.id: payloads_by_key[record.key] for record in reconciliation.objects}
    dataset = SourceDataset(
        id=dataset_id,
        kind=kind,
        name=name or (previous.name if previous is not None else _default_name(paths)),
        format_id=reader.format_id,
        origin=(
            FileOrigin(paths=tuple(str(p) for p in paths), sha256=digests)
            if provider is None
            else ProviderOrigin(provider[0], provider[1], digests)
        ),
        settings=settings,
        declared_crs=report.declared_crs,
        effective_crs=transform.effective_crs,
        transformation=transform.description,
        transformation_accuracy_m=transform.accuracy_m,
        licence=licence or report.licence_hint or UNKNOWN_LICENCE,
        attribution=attribution,
        imported_at=now_iso(),  # the build's clock, when a recipe fixes it (`--time`, T-241)
        tool_version=f"coypu-builder {__version__}",
        objects=reconciliation.objects,
    )
    warnings = [*transform_refs(transform), *warning_refs_of(report), *notes]
    if not objects:
        warnings.append(warned("import.no_objects"))
    files = staged.files if staged is not None else ()
    limit = oversize(dataset.name, files) if files else None
    if limit is not None:
        warnings.append(warned("import.too_large_to_save", limit=limit))  # review decision 3
    terrain = [p for p in payloads_by_key.values() if isinstance(p, (TerrainPoints, TerrainGrid, TerrainTin))]
    resolution = source_resolution_m(terrain) if kind == SourceKind.TERRAIN and terrain else None
    reading: StoredReading | None = None
    snapshot = provider is not None and is_snapshot(find_provider(provider[0]))
    if staged is not None or snapshot:
        kept = staged.files if staged is not None else ()
        size = sum(f.size for f in kept) if staged is not None else sum(p.stat().st_size for p in paths)
        reading, note = make_reading(
            reader,
            kind,
            settings,
            project_crs,
            polygon,
            _attribute_scheme(reader),
            None if provider is None else provider[0],
            tuple(f.sha256 for f in kept) if staged is not None else digests,
            size,
            [(record.key, payloads_by_key[record.key]) for record in reconciliation.objects],
        )
        if note is not None:
            warnings.append(warned("import.reading_not_kept", name=quoted(dataset.name), reason=note))
    return ImportOutcome(
        dataset,
        payloads,
        reconciliation,
        texts(warnings),
        resolution,
        files=files,
        reading=reading,
        warning_refs=tuple(warnings),
    )


def transform_refs(transform: CrsTransform) -> tuple[MessageRef, ...]:
    """The keyed form of a transform's warnings: its own references when it gave one for each warning (the
    runner's do, T-250), else an unkeyed reference carrying the English of each."""
    if len(transform.warning_refs) == len(transform.warnings):
        return transform.warning_refs
    return tuple(as_ref(warning) for warning in transform.warnings)


def outcome_refs(outcome: ImportOutcome) -> tuple[MessageRef, ...]:
    """The keyed form of an outcome's warnings, parallel to `warnings` (T-250): its own references when it
    gave one for each warning, else an unkeyed reference carrying the English of each."""
    if len(outcome.warning_refs) == len(outcome.warnings):
        return outcome.warning_refs
    return tuple(as_ref(warning) for warning in outcome.warnings)


def _normal_id(value: str) -> str:
    """An id as 32 lower-case hex digits when it is a UUID in any spelling, else as given."""
    try:
        return UUID(str(value)).hex
    except ValueError:
        return str(value)


def _key_ids(
    object_ids: Callable[[str, str], Sequence[str]],
    source_id: EntityId,
    previous: SourceDataset | None,
    taken_ids: Iterable[str],
    make_id: Callable[[], EntityId],
) -> Callable[[str], EntityId]:
    """The id of each added object of a reader with `object_ids` (T-226, contract 4): its first candidate that
    no project entity, no object of the previous import and no object of this one holds, else `make_id()`."""
    used = {_normal_id(item) for item in taken_ids}
    used.add(_normal_id(source_id))
    if previous is not None:
        used.update(_normal_id(record.id) for record in previous.objects)

    def key_id(key: str) -> EntityId:
        for candidate in object_ids(source_id, key):
            normal = _normal_id(candidate)
            if normal not in used:
                used.add(normal)
                return candidate
        fresh = make_id()
        used.add(_normal_id(fresh))
        return fresh

    return key_id


def _attribute_scheme(reader: SourceReader) -> str | None:
    """The scheme that classifies what `reader` read: a provider's own when it names one (T-154, ZABAGED),
    else the reader's."""
    context = _PROVIDER_CONTEXT.get()
    if context is not None and context.attribute_scheme is not None:
        return context.attribute_scheme
    return getattr(reader, "attribute_scheme", None)


def _classified(objects: list, kind: SourceKind, scheme: str | None) -> tuple[list, int]:
    """Context features (T-150): the reader's attribute scheme gives each feature its subclass, and a feature
    the scheme does not place in `kind` is dropped and counted. The limits of `coypu_model/context.py` are
    checked on what is left. A reader without a scheme, or an object that is no context feature, is kept as it
    is."""
    if scheme is None:
        return objects, 0
    kept: list = []
    dropped = 0
    for item in objects:
        payload = getattr(item, "payload", None)
        if not isinstance(payload, ContextFeature):
            kept.append(item)
            continue
        subclass = classify(kind, payload, scheme)
        if subclass is None:
            dropped += 1
            continue
        feature = replace(payload, subclass=subclass)
        kept.append(ImportedObject(item.key, feature_hash(feature), feature))
    check_limits(
        [item.payload for item in kept if isinstance(getattr(item, "payload", None), ContextFeature)]
    )
    return kept, dropped


def _default_name(paths: Sequence[Path]) -> str:
    """The file's stem; for several files, the folder they share, else the first file's stem."""
    if len(paths) > 1 and len({p.parent for p in paths}) == 1 and paths[0].parent.name:
        return paths[0].parent.name
    return paths[0].stem


# --- providers (T-133)  ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProviderContext:
    """What a built-in provider needs from the project to turn a query into ground: the project CRS and the
    alignments a corridor clip is built around.
    Set for the duration of `inspect` and `fetch`."""

    project_crs: ProjectCRS
    alignments: Mapping[str, Alignment]
    kind: SourceKind | None = None  # the kind being imported or inspected; None = each kind (T-154)
    attribute_scheme: str | None = None  # the provider's own scheme for its features (T-154)
    refresh: bool = False  # a re-import: every cached page is fetched again (T-154)
    # The query as the client sent it, before `normalise_query`: a value the record must not keep (the
    # Overpass endpoint, T-154 C) reaches the provider here. Never in `repr`, so no log line prints it.
    sent_query: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def clip_polygon(self, clip: ClipRegion):
        """The clip as a shapely geometry in the project CRS (see `clip_polygon`)."""
        polygon = clip_polygon(clip, self.alignments)
        if polygon is None or polygon.is_empty:
            raise ValueError("the clip region is empty")
        return polygon


_PROVIDER_CONTEXT: ContextVar[ProviderContext | None] = ContextVar("provider_context", default=None)


def provider_context() -> ProviderContext:
    """The context of the provider call in progress. Raises `ValueError` outside one."""
    context = _PROVIDER_CONTEXT.get()
    if context is None:
        raise ValueError("a provider can only be used while a project import is running")
    return context


def find_provider(provider_id: str) -> SourceProvider:
    for provider in providers():
        if provider.provider_id == provider_id:
            return provider
    known = ", ".join(sorted(p.provider_id for p in providers())) or "none registered"
    raise ValueError(f"unknown provider '{provider_id}' (known: {known})")


def _normalised_query(provider: SourceProvider, query: Mapping[str, object]) -> dict[str, object]:
    """The query with the provider's defaults written out, so the recorded request reproduces the import.
    A provider without `normalise_query` keeps the query as given.
    It must be JSON."""
    normalise = getattr(provider, "normalise_query", None)
    result = dict(normalise(query) if normalise is not None else query)
    try:
        canonical_query(result)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"the provider query must be JSON: {exc}") from exc
    return result


def inspect_provider(
    provider_id: str,
    query: Mapping[str, object],
    project_crs: ProjectCRS,
    alignments: Mapping[str, Alignment],
    kind: SourceKind | None = None,
) -> tuple[SourceProvider, InspectReport]:
    """Ask a provider what its `query` selects: sheets or tiles, sizes, extent, warnings and the settings it
    proposes. With `kind`, the estimate is for that kind; without, for each kind the provider supplies.
    Network access happens here (index files, never the data), so call it off the event loop."""
    provider = find_provider(provider_id)
    normal = _normalised_query(provider, query)
    token = _PROVIDER_CONTEXT.set(ProviderContext(project_crs, alignments, kind, sent_query=query))
    try:
        report = _call_reader(f"provider '{provider_id}'", lambda: provider.inspect(normal))
    finally:
        _PROVIDER_CONTEXT.reset(token)
    if not isinstance(report, InspectReport) or not isinstance(report.kind, SourceKind):
        raise ReaderFailure(f"provider '{provider_id}' returned a malformed inspect report")
    return provider, report


def run_provider_import(
    provider_id: str,
    query: Mapping[str, object],
    kind: SourceKind,
    settings: ImportSettings,
    project_crs: ProjectCRS,
    alignments: Mapping[str, Alignment],
    *,
    name: str | None = None,
    format_id: str | None = None,
    previous: SourceDataset | None = None,
    make_id: Callable[[], EntityId] = _new_entity_id,
    cache_dir: Path | None = None,
    offline_sha256: tuple[str, ...] | None = None,
    token: CancelToken | None = None,
) -> ImportOutcome:
    """Import what a provider's `query` selects: `fetch` into the provider cache, then the ordinary readers
    and reconciliation of `run_import`.

    The dataset records a `ProviderOrigin` (provider id, canonical JSON of the query with its defaults written
    out, and the SHA-256 of every fetched file) and the provider's licence and attribution. When
    `settings.clip` is None the query's own clip is used, so the readers keep only what the query asked for.
    Re-importing with `previous` fetches every page again, replacing the cached ones, and reconciles on the
    objects' keys. The fetched files are pinned in the cache for the life of the source. Raises what
    `run_import` does, and `ValueError` for an unknown provider, kind or query, and for a `previous` whose
    origin is not this provider's (refused before anything is fetched)."""
    refusal = _origin_refusal(previous, provider_id)
    if refusal is not None:
        raise ValueError(refusal)
    provider = find_provider(provider_id)
    if kind not in provider.kinds:
        raise ValueError(f"provider '{provider_id}' does not supply {kind.value} sources")
    normal = _normalised_query(provider, query)
    if settings.clip is None and "clip" in normal:
        settings = replace(settings, clip=clip_from_query(normal, 250.0))
    if getattr(provider, "surface_model", False):  # the flag describes the data, not a choice (F57)
        settings = replace(settings, surface_model=True)
    directory = Path(cache_dir) if cache_dir is not None else provider_cache.provider_cache_dir(provider_id)
    cache = provider_cache.ProviderCache(directory)
    pending = f"pending:{uuid4().hex}"
    context = ProviderContext(
        project_crs,
        alignments,
        kind,
        getattr(provider, "attribute_scheme", None),
        refresh=previous is not None,
        sent_query=query,
    )
    context_token = _PROVIDER_CONTEXT.set(context)
    fetch_notes: list[MessageRef] = []
    note_token = _FETCH_NOTES.set(fetch_notes)
    try:
        try:
            with fetch.responses_read() as responses:
                fetched = _fetched(provider, provider_id, normal, directory, offline_sha256)
        finally:
            _FETCH_NOTES.reset(note_token)
        if not isinstance(fetched, (list, tuple)) or not fetched:
            raise ReaderFailure(f"provider '{provider_id}' fetched no files")
        paths = [Path(p) for p in fetched]
        files = [cache.relative(p) for p in paths]
        cache.pin(pending, files)
        outcome = run_import(
            paths,
            kind,
            settings,
            project_crs,
            alignments,
            name=name or (None if previous is not None else getattr(provider, "title", provider_id)),
            format_id=format_id or getattr(provider, "format_id", None),
            previous=previous,
            make_id=make_id,
            provider=(provider_id, canonical_query(normal)),
            licence=provider.licence,
            attribution=provider.attribution,
            token=token,
        )
        return replace(
            outcome,
            warnings=(*texts(fetch_notes), *outcome.warnings),
            warning_refs=(*fetch_notes, *outcome_refs(outcome)),
            cache_files=tuple(files),
            fetched_at=_newest_fetch(cache, responses or files),
        )
    finally:
        _PROVIDER_CONTEXT.reset(context_token)
        cache.unpin(pending)


def _fetched(
    provider: SourceProvider,
    provider_id: str,
    normal: Mapping[str, object],
    directory: Path,
    offline_sha256: tuple[str, ...] | None,
) -> Sequence[Path]:
    """The files of a provider import. An open that recorded the digests of the files it read
    (`offline_sha256`) takes those very files from the cache when it holds them all, each one verified, and
    asks the service nothing (T-302): a fetch would replace them by what the service publishes today. Only
    when the cache lacks one is the service asked, and when it cannot be reached (`ServiceUnreachable`: a
    connection error, a DNS failure, a timeout or a 5xx) the failure names what the cache lacks (F58). An
    import, and a provider without `cached`, always ask the service."""
    label = f"provider '{provider_id}'"
    cached = getattr(provider, "cached", None)
    missing: CacheMiss | None = None
    if offline_sha256 is not None and cached is not None:
        try:
            return _call_reader(label, lambda: cached(normal, directory, offline_sha256))
        except CacheMiss as miss:
            missing = miss
    try:
        return _call_reader(label, lambda: provider.fetch(normal, directory))
    except ServiceUnreachable:
        if missing is None:
            raise
        raise missing from None


def _newest_fetch(cache: provider_cache.ProviderCache, names: Sequence[str]) -> str | None:
    """The newest recorded fetch time of the cache entries `names`, as the cache's index records it (UTC, ISO
    8601, to the second), or None when none is recorded (T-156 A2). A provider import passes the responses
    its fetch read, or its files when it read none: a page reused from the cache keeps its own time, and the
    derived file the import rewrites does not stand for the responses."""
    listed = cache.entries()
    # a time the project reader would refuse (naive, another zone, malformed, or a day ahead) is not kept
    times = [
        listed[name].fetched_at
        for name in names
        if name in listed and provider_cache.fetched_at_ok(listed[name].fetched_at)
    ]
    return max(times) if times else None


def run_snapshot_import(
    provider_id: str,
    query: Mapping[str, object],
    kind: SourceKind,
    settings: ImportSettings,
    project_crs: ProjectCRS,
    alignments: Mapping[str, Alignment],
    *,
    staged: StagedImport,
    format_id: str,
    previous: SourceDataset,
    store: ProjectStore,
    fetched_at: str | None,
    token: CancelToken | None = None,
) -> ImportOutcome:
    """Read a snapshot source from its embedded bodies (T-156 A2): the provider's own reader, under the
    provider's context, on the working copies `staged` holds. Nothing is fetched. A body the reader cannot
    read fails with `SnapshotBodyUnreadable`, which names the body by index and kind. The objects are
    reconciled against `previous`, so their GUIDs stay. The outcome's cache files are the entries that hold
    the recorded digests, so the open can pin them."""
    provider = find_provider(provider_id)
    if kind not in provider.kinds:
        raise ValueError(f"provider '{provider_id}' does not supply {kind.value} sources")
    normal = _normalised_query(provider, query)
    labels = tuple(f"embedded body {index + 1} ({_kind_of(name)})" for index, name in enumerate(staged.names))
    context = ProviderContext(project_crs, alignments, kind, getattr(provider, "attribute_scheme", None))
    context_token = _PROVIDER_CONTEXT.set(context)
    labels_token = _BODY_LABELS.set(labels)
    try:
        outcome = run_import(
            list(staged.read_paths),
            kind,
            settings,
            project_crs,
            alignments,
            format_id=format_id,
            previous=previous,
            provider=(provider_id, canonical_query(normal)),
            licence=provider.licence,
            attribution=provider.attribution,
            store=store,
            staged=staged,
            token=token,
        )
    finally:
        _BODY_LABELS.reset(labels_token)
        _PROVIDER_CONTEXT.reset(context_token)
    files = snapshot_cache_files(provider_id, outcome.dataset.origin.sha256)
    return replace(outcome, cache_files=files, fetched_at=fetched_at)


def snapshot_cache_files(provider_id: str, digests: Sequence[str]) -> tuple[str, ...]:
    """The provider cache's entries that hold a snapshot's recorded digests, so an open can pin them; empty
    when the cache does not hold them all."""
    cache = provider_cache.ProviderCache(provider_cache.provider_cache_dir(provider_id))
    entries = cache.by_sha256(tuple(digests))
    return () if entries is None else tuple(entry.file for entry in entries)


def _kind_of(name: str) -> str:
    """A body's kind for a message: its extension without the dot, or "file" when it has none."""
    suffix = Path(name).suffix.lower().lstrip(".")
    return suffix or "file"


def pin_provider_source(outcome: ImportOutcome) -> None:
    """Pin the cache files of a provider import to its dataset, once the import is stored in a project.
    It runs on the event loop, never in the worker thread: a connection closed mid-import keeps no pin."""
    origin = outcome.dataset.origin
    if isinstance(origin, ProviderOrigin) and outcome.cache_files:
        directory = provider_cache.provider_cache_dir(origin.provider_id)
        provider_cache.ProviderCache(directory).pin(outcome.dataset.id, list(outcome.cache_files))


# --- the reading of a parse (T-181, F90) ------------------------------------------------------------------

READING_VERSION = 1
"""The runner's own part of every reading: the transform, the clip, the classification and the limits it
applies to what a reader yields. A reader's `READING_VERSION` is the reader's part. Bump either when it
changes what an import keeps, so a project opens by reading its files again."""
PRODUCTS_RATIO = 4
"""A source keeps products of at most this many times the size of its files, and of at most
`PRODUCTS_MAX_BYTES` in all."""
PRODUCTS_MAX_BYTES = 2 * 1024**3
PRODUCT_MAX_BYTES = 512 * 1024 * 1024
"""One product's bytes, well under SQLite's blob limit; a larger single payload keeps no products."""
UNREAD_SETTINGS = (
    "surface_model",
    "height_attribute",
    "floors_attribute",
    "near_band_m",
    "tree_spacing_m",
    "opacity",  # T-259: how an imagery source is drawn
)
"""The settings a reader does not read: they describe the data or how it is shown, so a change of one keeps
the parse. Every other setting, a new one included, is part of the options. A reader that reads one of them,
or leaves others unread, declares its own `UNREAD_SETTINGS` (the DXF reader, T-200)."""
_PRODUCT_TYPES: dict[SourceKind, frozenset[str]] = {
    SourceKind.TERRAIN: frozenset(
        {payload_codec.TERRAIN_POINTS, payload_codec.TERRAIN_GRID, payload_codec.TERRAIN_TIN}
    ),
    SourceKind.IMAGERY: frozenset({payload_codec.IMAGERY_RASTER}),
    **{kind: frozenset({payload_codec.CONTEXT_FEATURES}) for kind in CONTEXT_KINDS},
    SourceKind.BASEMAP: frozenset({payload_codec.BASEMAP_ITEMS}),
    SourceKind.MODELS: frozenset({payload_codec.CONTEXT_PRODUCTS}),
    SourceKind.POINTCLOUD: frozenset({payload_codec.POINT_CLOUD}),
    SourceKind.REALITY_MESH: frozenset({payload_codec.REALITY_MESH}),
}

NO_READING = "the project file keeps no stored reading of it"
READING_UNKNOWN = "its stored reading is of a form this version does not read"
READER_CHANGED = "its reader changed"
VERSION_CHANGED = "its reading version changed"
FILES_CHANGED = "its files changed"
OPTIONS_CHANGED = "its import options changed"
READING_DAMAGED = "its stored reading is damaged"
READ_AGAIN_WARNING = "'{name}' was read again: {reason}"
"""The open's sentence for a source read again although it embeds its data, with one of the reasons above."""
NOT_KEPT_WARNING = GIS_MESSAGES["import.reading_not_kept"]
TOO_LARGE_REASON = "its parse would take more than {ratio} times the size of its files, or more than {limit}"
NOT_KEEPABLE_REASON = "it holds a value the project file cannot keep"


def reading_version(reader: SourceReader) -> str | None:
    """The version of a reading by `reader`: the runner's and the reader's, or None for a reader without a
    `READING_VERSION` (a plugin's), whose sources keep no products."""
    version = getattr(reader, "READING_VERSION", None)
    if type(version) is not int:
        return None
    return f"{READING_VERSION}.{version}"


def _crs_key(crs: ProjectCRS) -> str:
    return f"EPSG:{crs.epsg}" if crs.epsg is not None else crs.crs.to_wkt()


def unread_settings(reader: SourceReader) -> tuple[str, ...]:
    """The settings `reader` does not read: its own `UNREAD_SETTINGS`, else the runner's."""
    unread = getattr(reader, "UNREAD_SETTINGS", UNREAD_SETTINGS)
    return tuple(unread) if isinstance(unread, tuple) else UNREAD_SETTINGS


def reading_options(
    kind: SourceKind,
    settings: ImportSettings,
    project_crs: ProjectCRS,
    polygon: object | None,
    scheme: str | None,
    provider_id: str | None,
    unread: Sequence[str] = UNREAD_SETTINGS,
) -> dict[str, Any]:
    """The import options that affect a parse, as JSON: the kind, the settings a reader reads (all but
    `unread`), the project's coordinate system, the clip as the read used it (its polygon's WKB digest, so a
    moved alignment changes a corridor clip), the attribute scheme, the provider and PROJ's version."""
    import pyproj

    encoded, _no_arrays = document_codec.encode(settings)
    if settings.up_axis is None:  # T-319: a reading from before the setting stays the same
        encoded.pop("up_axis", None)
    for name in unread:
        encoded.pop(name, None)
    clip = None
    if polygon is not None:
        clip = hashlib.sha256(_shapely().to_wkb(polygon)).hexdigest()
    return {
        "kind": kind.value,
        "settings": encoded,
        "crs": _crs_key(project_crs),
        "clip": clip,
        "scheme": scheme,
        "provider": provider_id,
        "proj": pyproj.proj_version_str,
    }


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def make_reading(
    reader: SourceReader,
    kind: SourceKind,
    settings: ImportSettings,
    project_crs: ProjectCRS,
    polygon: object | None,
    scheme: str | None,
    provider_id: str | None,
    files: Sequence[str],
    files_size: int,
    items: Sequence[tuple[str, object]],
) -> tuple[StoredReading | None, str | None]:
    """The reading of one parse (T-181): its record and its products, by blob id. `files` are the SHA-256
    of the source's stored files in their order, `files_size` their bytes, and `items` the payloads by object
    key in the record's order. Returns (None, None) for a reader or a payload type that keeps no products, and
    (None, reason) when the products would be too large or cannot be encoded; the source then reads again on
    open."""
    version = reading_version(reader)
    if version is None or any(payload_codec.payload_type(payload) is None for _key, payload in items):
        return None, None
    limit = min(PRODUCTS_RATIO * files_size, PRODUCTS_MAX_BYTES)
    too_large = TOO_LARGE_REASON.format(ratio=PRODUCTS_RATIO, limit="2 GiB")
    products: dict[str, bytes] = {}
    entries: list[dict[str, str]] = []
    total = 0
    try:
        for index, (product_type, batch) in enumerate(payload_codec.batches(items)):
            data = payload_codec.encode_product(product_type, batch)
            total += len(data)
            if total > limit or len(data) > PRODUCT_MAX_BYTES:
                return None, too_large
            blob = payload_codec.product_id(data)
            products[blob] = data
            entries.append({"key": f"{product_type}/{index}", "blob": blob, "type": product_type})
    except (TypeError, ValueError, OverflowError):
        return None, NOT_KEEPABLE_REASON
    record = {
        "reader": reader.format_id,
        "reading_version": version,
        "files": list(files),
        "options": reading_options(
            kind, settings, project_crs, polygon, scheme, provider_id, unread_settings(reader)
        ),
        "codec": payload_codec.CODEC,
        "products": entries,
    }
    try:
        text = json.dumps(record, ensure_ascii=False, allow_nan=False)
    except ValueError:  # a setting no project row could hold either
        return None, NOT_KEEPABLE_REASON
    return StoredReading(text, products), None


def reading_of(
    dataset: SourceDataset,
    payloads: Mapping[EntityId, object],
    files: Sequence[StoredFile],
    project_crs: ProjectCRS,
    alignments: Mapping[str, Alignment],
) -> StoredReading | None:
    """The reading of payloads a session holds (T-312), as the parse of the dataset's files made it: a linked
    source that is embedded gets it when this computer's cache no longer holds the products."""
    reader = reader_for(Path(dataset.name), format_id=dataset.format_id)
    reading, _note = make_reading(
        reader,
        dataset.kind,
        dataset.settings,
        project_crs,
        clip_polygon(dataset.settings.clip, alignments),
        _scheme_of(reader, None),
        None,
        tuple(file.sha256 for file in files),
        sum(file.size for file in files),
        [(record.key, payloads[record.id]) for record in dataset.objects],
    )
    return reading


def _scheme_of(reader: SourceReader, provider: SourceProvider | None) -> str | None:
    """The attribute scheme a read used: the provider's own when it names one, else the reader's, as
    `_attribute_scheme` finds it during the read."""
    scheme = None if provider is None else getattr(provider, "attribute_scheme", None)
    return scheme if scheme is not None else getattr(reader, "attribute_scheme", None)


def _record_products(record: dict[str, Any]) -> list[tuple[str, str]] | None:
    products = record.get("products")
    if not isinstance(products, list):
        return None
    listed: list[tuple[str, str]] = []
    for entry in products:
        if not isinstance(entry, dict):
            return None
        blob, product_type, key = entry.get("blob"), entry.get("type"), entry.get("key")
        if not (isinstance(blob, str) and isinstance(product_type, str) and isinstance(key, str)):
            return None
        listed.append((blob, product_type))
    return listed


def stored_payloads(
    reading: StoredReading | None,
    dataset: SourceDataset,
    files: Sequence[StoredFile],
    project_crs: ProjectCRS,
    alignments: Mapping[str, Alignment],
    *,
    token: CancelToken | None = None,
) -> tuple[dict[EntityId, object] | None, str | None]:
    """The payloads of a source from its stored reading, keyed by GUID as a parse keys them, with no parse
    (T-181); or None and the reason the source must be read again (one of the reasons above).

    The reading must match the current reader, its reading version, the stored files' SHA-256, the options
    and the codec. Each product must be held, be the content its id names, and pass the codec's checks; the
    products must hold each of the source's objects once, and no other. `token` is checked between products,
    and a cancel raises `Cancelled`. A source without a reading whose reader or kind keeps none (a plugin's
    reader) gives no reason: it is read again as before T-181."""
    if reading is None:
        try:
            reader = reader_for(Path(dataset.name), format_id=dataset.format_id)
        except ValueError:
            return None, None
        if reading_version(reader) is None or not _PRODUCT_TYPES.get(dataset.kind):
            return None, None
        return None, NO_READING
    try:
        record = json.loads(reading.text)
    except (TypeError, ValueError, RecursionError):
        return None, READING_DAMAGED
    if not isinstance(record, dict):
        return None, READING_DAMAGED
    codec_version = record.get("codec")
    if type(codec_version) is not int or codec_version != payload_codec.CODEC:
        return None, READING_UNKNOWN
    origin = dataset.origin
    try:
        provider = find_provider(origin.provider_id) if isinstance(origin, ProviderOrigin) else None
        reader = reader_for(Path(dataset.name), format_id=dataset.format_id)
    except ValueError:
        return None, READER_CHANGED
    if record.get("reader") != reader.format_id:
        return None, READER_CHANGED
    version = reading_version(reader)
    if version is None or record.get("reading_version") != version:
        return None, VERSION_CHANGED
    if record.get("files") != [file.sha256 for file in files]:
        return None, FILES_CHANGED
    polygon = clip_polygon(dataset.settings.clip, alignments)
    provider_id = None if provider is None else provider.provider_id
    options = reading_options(
        dataset.kind,
        dataset.settings,
        project_crs,
        polygon,
        _scheme_of(reader, provider),
        provider_id,
        unread_settings(reader),
    )
    if _canonical(record.get("options")) != _canonical(options):
        return None, OPTIONS_CHANGED
    listed = _record_products(record)
    if listed is None:
        return None, READING_DAMAGED
    allowed = _PRODUCT_TYPES.get(dataset.kind, frozenset())
    by_key: dict[str, object] = {}
    for blob, product_type in listed:
        if token is not None:
            token.check()  # between products: an open stays cancellable
        data = reading.products.get(blob)
        if product_type not in allowed or data is None or payload_codec.product_id(data) != blob:
            return None, READING_DAMAGED
        try:
            decoded = payload_codec.decode_product(data, product_type)
        except payload_codec.ProductRefused:
            return None, READING_DAMAGED
        for key, payload in decoded:
            if key in by_key:
                return None, READING_DAMAGED
            by_key[key] = payload
    if len(by_key) != len(dataset.objects) or any(record.key not in by_key for record in dataset.objects):
        return None, READING_DAMAGED
    return {record.id: by_key[record.key] for record in dataset.objects}, None


# --- change reports (T-156) ---------------------------------------------------------------------------

HeightAt = Callable[[np.ndarray, np.ndarray], np.ndarray]
"""The draped height at each (E, N) of two arrays, with NaN or the base height where no terrain covers it."""


def _centre(payload: object) -> tuple[float, float] | None:
    """The centre of a terrain object's extent in the project CRS; None for a payload with no extent."""
    if isinstance(payload, TerrainGrid):
        min_e, min_n, max_e, max_n = payload.bounds
    elif isinstance(payload, (TerrainPoints, TerrainTin)) and len(payload.points):
        low = payload.points[:, :2].min(axis=0)
        high = payload.points[:, :2].max(axis=0)
        min_e, min_n, max_e, max_n = float(low[0]), float(low[1]), float(high[0]), float(high[1])
    else:
        return None
    return (min_e + max_e) / 2.0, (min_n + max_n) / 2.0


OWN_SAMPLES = 16  # the samples whose median is a removed terrain object's height (round 2, finding 1)


def _place_of(payload: object) -> tuple[str | None, tuple[float, float] | None]:
    """One object's subclass and planar anchor: a context feature's anchor point, a terrain object's extent
    centre, (None, None) for a missing payload. It is called once for each object a report describes."""
    if payload is None:
        return None, None
    if isinstance(payload, ContextFeature):
        return payload.subclass, payload.anchor
    if isinstance(payload, ContextProduct):
        return payload.ifc_class, payload.anchor
    return "", _centre(payload)


_WINDOW_START = 2  # the first window around a grid's centre cell, in cells from it; each growth doubles it


def _point_median(points: np.ndarray, east: float, north: float) -> float:
    """The median height of the OWN_SAMPLES nearest points in plan that hold a finite height; NaN when none
    does. A point sheet or a TIN keeps its own array: nothing is copied, and a point without a height is
    skipped rather than taking a place among the nearest."""
    finite = np.isfinite(points[:, 2])
    usable = int(np.count_nonzero(finite))
    if usable == 0:
        return math.nan
    squared = (points[:, 0] - east) ** 2 + (points[:, 1] - north) ** 2
    if usable < len(points):
        squared = np.where(finite, squared, np.inf)
    count = min(OWN_SAMPLES, usable)
    nearest = np.argpartition(squared, count - 1)[:count]
    return float(np.nanmedian(points[nearest, 2]))


_BAND_CELLS = 1 << 20  # the cells of a window read at a time: bounds the memory of a grid read (T-156 A2)


def _grid_median(grid: TerrainGrid, east: float, north: float) -> float:
    return _grid_median_steps(grid, east, north)[0]


def _grid_median_steps(grid: TerrainGrid, east: float, north: float) -> tuple[float, int]:
    """The median height of the OWN_SAMPLES nearest finite cells of a grid, read from a window around the
    query point's cell and not from the whole grid, with the number of windows read. The window grows (radius
    2, 4, 8, ... cells, clamped to the grid) until it holds at least OWN_SAMPLES finite cells whose
    OWN_SAMPLES-th nearest distance is no more than the distance from the query to the window's nearest edge
    that lies inside the grid: then no cell outside the window is nearer, and the answer is exact. A window
    that covers the grid is exact at once. NaN when the grid holds no finite cell, which is reached in
    O(log) steps. The window is scanned in row bands, keeping only the OWN_SAMPLES nearest cells so far."""
    if not (math.isfinite(east) and math.isfinite(north)):
        return math.nan, 0
    rows, cols = grid.heights.shape
    column = min(max(math.floor((east - grid.origin_e) / grid.cell_e), 0), cols - 1)
    row = min(max(math.floor((grid.origin_n - north) / grid.cell_n), 0), rows - 1)
    half = _WINDOW_START
    steps = 0
    while True:
        steps += 1
        r0, r1 = max(0, row - half), min(rows - 1, row + half)
        c0, c1 = max(0, column - half), min(cols - 1, column + half)
        whole = (r0, r1, c0, c1) == (0, rows - 1, 0, cols - 1)
        squared, heights = _nearest_finite(grid, (r0, r1, c0, c1), east, north)
        found = squared.size
        if found and not whole and found < OWN_SAMPLES:
            half *= 2
            continue
        if not found:
            if whole:
                return math.nan, steps
            half *= 2
            continue
        if not whole:
            sixteenth = float(squared.max())
            sides = []
            if c0 > 0:
                sides.append(east - (grid.origin_e + c0 * grid.cell_e))
            if c1 < cols - 1:
                sides.append(grid.origin_e + (c1 + 1) * grid.cell_e - east)
            if r0 > 0:
                sides.append(grid.origin_n - r0 * grid.cell_n - north)
            if r1 < rows - 1:
                sides.append(north - (grid.origin_n - (r1 + 1) * grid.cell_n))
            if not math.sqrt(sixteenth) <= min(sides):
                half *= 2
                continue
        return float(np.nanmedian(heights)), steps


def _nearest_finite(
    grid: TerrainGrid, bounds: tuple[int, int, int, int], east: float, north: float
) -> tuple[np.ndarray, np.ndarray]:
    """The squared plan distances and the heights of the OWN_SAMPLES finite cells of `bounds` (rows r0..r1,
    columns c0..c1, inclusive) nearest to the query, found by scanning the window in row bands. Only the
    nearest so far are kept between bands, so the memory is bounded by the band, not by the window."""
    r0, r1, c0, c1 = bounds
    band = max(1, _BAND_CELLS // (c1 - c0 + 1))
    cell_east = grid.origin_e + (np.arange(c0, c1 + 1) + 0.5) * grid.cell_e
    best_squared = np.empty(0)
    best_heights = np.empty(0)
    for top in range(r0, r1 + 1, band):
        block = grid.heights[top : min(r1, top + band - 1) + 1, c0 : c1 + 1]
        found_rows, found_cols = np.nonzero(np.isfinite(block))
        if found_rows.size == 0:
            continue
        cell_north = grid.origin_n - (found_rows + (top + 0.5)) * grid.cell_n
        squared = (cell_east[found_cols] - east) ** 2 + (cell_north - north) ** 2
        squared = np.concatenate((best_squared, squared))
        heights = np.concatenate((best_heights, block[found_rows, found_cols]))
        if squared.size > OWN_SAMPLES:
            keep = np.argpartition(squared, OWN_SAMPLES - 1)[:OWN_SAMPLES]
            squared, heights = squared[keep], heights[keep]
        best_squared, best_heights = squared, heights
    return best_squared, best_heights


def _own_height_at(payload: object, height_at: HeightAt | None) -> HeightAt | None:
    """The height function of a removed object's anchor (F4, round 3). A removed terrain object's height is
    the median of its own OWN_SAMPLES nearest samples in plan, found inside the height function, so that
    nothing of the object is kept once its anchor is read. Where it holds no finite sample, the given function
    answers; where that is not finite either, the anchor is not known. Every other payload takes the given
    function."""
    if isinstance(payload, TerrainGrid):

        def own_median(east: float, north: float) -> float:
            return _grid_median(payload, east, north)

    elif isinstance(payload, (TerrainPoints, TerrainTin)):
        points = payload.points

        def own_median(east: float, north: float) -> float:
            return _point_median(points, east, north)

    else:
        return height_at

    def own_height(east: np.ndarray, north: np.ndarray) -> np.ndarray:
        east = np.asarray(east, dtype=np.float64)
        north = np.asarray(north, dtype=np.float64)
        if height_at is None:
            heights = np.full(east.shape, np.nan)
        else:
            heights = np.array(height_at(east, north), dtype=np.float64)  # a copy the loop may fill
        for index in range(len(east)):
            own = own_median(float(east[index]), float(north[index]))
            if math.isfinite(own):
                heights[index] = own
        return heights

    return own_height


def _described_objects(
    pending: Sequence[tuple[str, object, HeightAt | None]],
) -> dict[str, tuple[str | None, Anchor | None]]:
    """Each object's subclass and anchor. Each pending entry is the key, its payload, and the height function
    its anchor takes its height from. An anchor is the planar place at the height that function gives there;
    an object with no place, or no height function, gets no anchor. A missing payload gives (None, None)."""
    described: dict[str, tuple[str | None, Anchor | None]] = {}
    groups: dict[int, tuple[HeightAt, list[tuple[str, str | None, tuple[float, float]]]]] = {}
    for key, payload, height_at in pending:
        subclass, place = _place_of(payload)
        described[key] = (subclass, None)
        if place is not None and height_at is not None:
            groups.setdefault(id(height_at), (height_at, []))[1].append((key, subclass, place))
    for height_at, members in groups.values():
        east = np.array([place[0] for _key, _subclass, place in members], dtype=np.float64)
        north = np.array([place[1] for _key, _subclass, place in members], dtype=np.float64)
        heights = np.asarray(height_at(east, north), dtype=np.float64)
        for (key, subclass, _place), e, n, h in zip(members, east, north, heights, strict=True):
            if np.isfinite(h):  # a height that is not known leaves the object without an anchor
                described[key] = (subclass, anchor_or_none(float(e), float(n), float(h)))
    return described


def changes_of(
    outcome: ImportOutcome,
    previous: SourceDataset,
    previous_payloads: Mapping[EntityId, object],
    overrides: Iterable[EntityId],
    height_at: HeightAt | None = None,
) -> ChangeReport:
    """The change report of an import read against `previous` (T-156).

    `previous_payloads` are the previous import's payloads by GUID. A session that does not hold them (an
    open of a project file) passes none, and its removed objects then have no subclass or anchor.
    `overrides` are the GUIDs of the user's overrides on the source; those whose object is no longer in
    the new object list are orphaned."""
    reconciliation = outcome.reconciliation
    current = {record.key: record for record in outcome.dataset.objects}
    earlier = {record.key: record for record in previous.objects}
    # Only the listed entries are described (F5); `change_report` takes the counts from the whole lists.
    listed = MAX_REPORTED_CHANGES
    pending: list[tuple[str, object, HeightAt | None]] = [
        (key, outcome.payloads.get(current[key].id), height_at)
        for key in (*reconciliation.added[:listed], *reconciliation.changed[:listed])
    ]
    for key in reconciliation.removed[:listed]:
        payload = previous_payloads.get(earlier[key].id)
        pending.append((key, payload, _own_height_at(payload, height_at)))
    return change_report(reconciliation, previous.objects, _described_objects(pending), overrides)
