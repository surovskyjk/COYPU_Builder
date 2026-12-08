"""Inspect and import orchestration: CRS resolution, clip geometry, hashing, reconciliation (ADR 0009).

The flow is the one the ADR fixes: `inspect_source` reports what a source declares and proposes settings; the
caller confirms or overrides them; `run_import` resolves the coordinate transform from exactly those
settings, clips, reads, reconciles GUIDs against an earlier import when asked, and returns the
`SourceDataset` record with the payloads.
Nothing here touches the project or the wire format."""

from __future__ import annotations

import hashlib
import math
import os
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError, ProjError
from pyproj.transformer import TransformerGroup

from coypu_builder import __version__
from coypu_builder.domain.context import ContextFeature, check_limits, classify, feature_hash
from coypu_builder.domain.crs import ProjectCRS
from coypu_builder.domain.geometry.alignment import Alignment
from coypu_builder.domain.model.ids import EntityId, new_id
from coypu_builder.domain.sources import (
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
    change_report,
    reconcile,
)
from coypu_builder.domain.terrain import TerrainGrid, TerrainPoints, TerrainTin
from coypu_builder.domain.terrain_surface import source_resolution_m
from coypu_builder.io.gis.envelope import EnvelopeOptions, GisExtraMissing, corridor_envelope
from coypu_builder.io.project.store import (
    ProjectStore,
    StagedImport,
    StoredFile,
    aliased_inputs,
    oversize,
)
from coypu_builder.io.providers import cache as provider_cache
from coypu_builder.io.providers import canonical_query, clip_from_query
from coypu_builder.io.sources.registry import (
    CrsTransform,
    ImportedObject,
    InspectReport,
    ReaderFailure,
    SourceProvider,
    SourceReader,
    parse_scope,
    providers,
    reader_for,
)
from coypu_builder.io.terrain.archive import extraction_scope, release

_HASH_CHUNK = 1 << 20
_NOTES: ContextVar[list[str] | None] = ContextVar("import_notes", default=None)
_FETCH_NOTES: ContextVar[list[str] | None] = ContextVar("fetch_notes", default=None)
_IMPORT_KIND: ContextVar[SourceKind | None] = ContextVar("import_kind", default=None)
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
# The start of the warning `inspect_source` adds to a source with no declared CRS. Clients match this prefix,
# not the whole sentence, so the wording after it can change.
NO_CRS_WARNING_PREFIX = "the source declares no coordinate reference system"


class CrsRequired(Exception):
    """The source declares no CRS and the settings give none; the handler maps this to `E_CRS_REQUIRED`."""


class UnknownAlignment(LookupError):
    """A corridor clip names an alignment the project does not have."""


class NoAlignments(ValueError):
    """A corridor clip needs at least one alignment and the project has none."""


@dataclass(frozen=True)
class ImportOutcome:
    dataset: SourceDataset
    payloads: dict[EntityId, object]  # keyed by the object's GUID
    reconciliation: Reconciliation
    warnings: tuple[str, ...]
    resolution_m: float | None = None  # terrain: the finest declared resolution of the objects (T-133)
    cache_files: tuple[str, ...] = ()  # provider imports: the cache-relative files read (pinned when stored)
    files: tuple[StoredFile, ...] = ()  # file imports: the working copies, inputs first (T-145, A2)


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


def note(message: str) -> None:
    """Called by a reader while it reads: a warning for the import in progress, for example why a file
    contributed no object.
    Ignored outside an import."""
    notes = _NOTES.get()
    if notes is not None and message not in notes:
        notes.append(message)


def import_kind() -> SourceKind | None:
    """The kind of the import in progress, or None outside one. A reader whose limits depend on the kind, such
    as OSM XML's, reads it here; the inspect of an import and its read both run under the same kind (T-150
    B)."""
    return _IMPORT_KIND.get()


@contextmanager
def _import_kind_scope(kind: SourceKind) -> Iterator[None]:
    token = _IMPORT_KIND.set(kind)
    try:
        yield
    finally:
        _IMPORT_KIND.reset(token)


def fetch_note(message: str) -> None:
    """Called by a provider while it fetches: a warning for the import in progress, for example a tile that
    was skipped, or what the data is.
    It is stored with the source.
    Ignored outside a provider import."""
    notes = _FETCH_NOTES.get()
    if notes is not None and message not in notes:
        notes.append(message)


def _call_reader[T](label: str, call: Callable[[], T]) -> T:
    try:
        return call()
    except (ValueError, OSError, ProjError, GisExtraMissing, CrsRequired):
        raise
    except Exception as exc:
        raise ReaderFailure(f"{label} failed: {type(exc).__name__}: {exc}") from exc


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
    with extraction_scope():
        report = _merge_reports(paths, [_inspect(reader, p) for p in paths])
    # a reader of several kinds reports the kind asked for (T-150)
    if kind is not None and len(reader.kinds) > 1:
        report = replace(report, kind=kind)
    if report.declared_crs is None:
        warning = f"{NO_CRS_WARNING_PREFIX}; choose one in the import settings, it will not be guessed"
        if warning not in report.warnings:
            report = replace(report, warnings=(*report.warnings, warning))
    return reader, report


def _merge_reports(paths: Sequence[Path], reports: Sequence[InspectReport]) -> InspectReport:
    if len(reports) == 1:
        return reports[0]
    first = reports[0]
    declared = {r.declared_crs for r in reports}
    warnings: dict[str, list[str]] = {}
    for path, report in zip(paths, reports, strict=True):
        for warning in report.warnings:
            warnings.setdefault(warning, []).append(path.name)
    merged: list[str] = []
    for warning, names in warnings.items():
        if len(names) == len(reports):
            merged.append(warning)
        else:
            shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
            merged.append(f"{warning} [{shown}]")
    declared_crs = first.declared_crs
    if len(declared) > 1:
        declared_crs = None
        listing = ", ".join(sorted(d if d is not None else "none" for d in declared))
        merged.append(
            f"the files declare different coordinate reference systems ({listing}); none is assumed"
        )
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
    )


def _inspect(reader: SourceReader, path: Path) -> InspectReport:
    report = _call_reader(f"reader '{reader.format_id}'", lambda: reader.inspect(path))
    if not isinstance(report, InspectReport) or not isinstance(report.kind, SourceKind):
        raise ReaderFailure(f"reader '{reader.format_id}' returned a malformed inspect report")
    return report


# --- coordinates -------------------------------------------------------------------------------------------


def _parse_crs(text: str, what: str) -> CRS:
    try:
        return CRS.from_user_input(text)
    except CRSError as exc:
        raise ValueError(f"{what} '{text}' is not a coordinate reference system pyproj understands") from exc


def _horizontal(crs: CRS, what: str, warnings: list[str]) -> CRS:
    if crs.is_compound:
        warnings.append(
            f"{what} is a compound CRS; its vertical part is recorded but heights are not transformed"
        )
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
    operations compete, so the applied one is identified instead: the candidate in `TransformerGroup` that
    reproduces the result of `Transformer.from_crs` at `probe` (a point in the target CRS, normally where the
    project lies), or failing that at the centre of the target CRS's area of use."""
    chosen = Transformer.from_crs(source, target, always_xy=True)
    candidates = TransformerGroup(source, target, always_xy=True).transformers
    point = None
    if probe is not None:
        point = Transformer.from_crs(target, source, always_xy=True).transform(*probe)
    elif target.area_of_use is not None:
        area = target.area_of_use
        lon, lat = (area.west + area.east) / 2.0, (area.south + area.north) / 2.0
        point = Transformer.from_crs("EPSG:4326", source, always_xy=True).transform(lon, lat)
    if point is not None and np.all(np.isfinite(point)):
        reference = chosen.transform(*point)
        for candidate in candidates:
            if np.allclose(candidate.transform(*point), reference, rtol=0.0, atol=1e-6):
                return _described(candidate)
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
    there.
    `native_order` ("NE" or "EN") is what `coordinate_order="auto"` means for the reader: LandXML is "NE",
    point-cloud and raster readers declare "EN" (a `native_order` attribute on the reader).
    `coordinate_order` is applied through `io/landxml/dialects.py`, the unit through `linear_unit_m`.
    The pyproj operation description and accuracy are recorded.
    Overriding a declared CRS is warned about."""
    chosen = settings.horizontal_crs or declared_crs
    if chosen is None:
        raise CrsRequired(
            "the source declares no coordinate reference system and the import settings give none; "
            "set horizontal_crs"
        )
    warnings: list[str] = []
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
            warnings.append(f"the declared CRS '{declared_crs}' could not be parsed")
        if not same:
            warnings.append(
                f"horizontal_crs '{settings.horizontal_crs}' overrides the CRS the source declares "
                f"('{declared_crs}')"
            )
    if settings.vertical_crs is not None:
        _parse_crs(settings.vertical_crs, "vertical_crs")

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
        warnings=tuple(warnings),
        native_order=native_order,
    )


# --- clip --------------------------------------------------------------------------------------------------


def _shapely():
    try:
        return import_module("shapely")
    except ImportError as exc:
        raise GisExtraMissing(
            "the 'shapely' package is not installed; install the optional GIS dependencies with "
            "`uv sync --extra gis`"
        ) from exc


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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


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
    make_id: Callable[[], EntityId] = new_id,
    provider: tuple[str, str] | None = None,
    licence: str | None = None,
    attribution: str = "",
    store: ProjectStore | None = None,
    staged: StagedImport | None = None,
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
    copies; the outcome's `files` are the rows the project file keeps.
    With `staged` (a project being opened), the readers read those working copies, and `paths` only give the
    names and the origin.
    Raises `ValueError` for bad input, `CrsRequired`, `UnknownAlignment`, `NoAlignments`, `GisExtraMissing`,
    `OSError` and `ReaderFailure`."""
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
        staged = store.stage(paths, _companions_of(reader), reader.suffixes)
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
) -> ImportOutcome:
    """The read, reconciliation and record of `run_import`, on the inputs or their working copies."""
    notes: list[str] = []
    shown = list(paths)  # for a staged import, the recorded names, never a folder
    with (
        extraction_scope(),
        aliased_inputs(staged, store) as aliases,
        parse_scope(),
        _import_kind_scope(kind),
    ):
        read_paths = list(aliases) if aliases is not None else list(paths)
        if staged is not None and aliases is not None:
            _check_listed_files(aliases, staged)
        report = _merge_reports(shown, [_inspect(reader, p) for p in read_paths])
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
        digests = staged.digests if staged is not None else tuple(sha256_file(p) for p in paths)

        def read_all() -> list[ImportedObject]:
            found: list[ImportedObject] = []
            for p in read_paths:
                found.extend(reader.read(p, settings, transform, polygon))
                release(p)
            return found

        token = _NOTES.set(notes)
        try:
            objects = _call_reader(f"reader '{reader.format_id}'", read_all)
        finally:
            _NOTES.reset(token)
    objects, dropped = _classified(objects, kind, _attribute_scheme(reader))
    if dropped:
        notes.append(
            f"{dropped} feature(s) do not belong to {kind.value} under the rules of the file and were skipped"
        )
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

    reconciliation = reconcile(previous.objects if previous is not None else (), hashes, make_id)
    payloads = {record.id: payloads_by_key[record.key] for record in reconciliation.objects}
    dataset = SourceDataset(
        id=previous.id if previous is not None else make_id(),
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
        imported_at=datetime.now(UTC).isoformat(timespec="seconds"),
        tool_version=f"coypu-builder {__version__}",
        objects=reconciliation.objects,
    )
    warnings = [*transform.warnings, *report.warnings, *notes]
    if not objects:
        warnings.append(
            "the import produced no objects: every file was empty after the class filter, nodata handling "
            "and clip (see the warnings above)"
        )
    files = staged.files if staged is not None else ()
    limit = oversize(dataset.name, files) if files else None
    if limit is not None:
        warnings.append(f"{limit}, so the project cannot be saved with it")  # review decision 3
    terrain = [p for p in payloads_by_key.values() if isinstance(p, (TerrainPoints, TerrainGrid, TerrainTin))]
    resolution = source_resolution_m(terrain) if kind == SourceKind.TERRAIN and terrain else None
    return ImportOutcome(dataset, payloads, reconciliation, tuple(warnings), resolution, files=files)


def _attribute_scheme(reader: SourceReader) -> str | None:
    """The scheme that classifies what `reader` read: a provider's own when it names one (T-154, ZABAGED),
    else the reader's."""
    context = _PROVIDER_CONTEXT.get()
    if context is not None and context.attribute_scheme is not None:
        return context.attribute_scheme
    return getattr(reader, "attribute_scheme", None)


def _classified(objects: list, kind: SourceKind, scheme: str | None) -> tuple[list, int]:
    """Context features (T-150): the reader's attribute scheme gives each feature its subclass, and a feature
    the scheme does not place in `kind` is dropped and counted. The limits of `domain/context.py` are checked
    on what is left. A reader without a scheme, or an object that is no context feature, is kept as it is."""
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
    make_id: Callable[[], EntityId] = new_id,
    cache_dir: Path | None = None,
) -> ImportOutcome:
    """Import what a provider's `query` selects: `fetch` into the provider cache, then the ordinary readers
    and reconciliation of `run_import`.

    The dataset records a `ProviderOrigin` (provider id, canonical JSON of the query with its defaults
    written out, and the SHA-256 of every fetched file) and the provider's licence and attribution.
    When `settings.clip` is None the query's own clip is used, so the readers keep only what the query asked
    for.
    Re-importing with `previous` fetches every page again, replacing the cached ones, and reconciles on the
    objects' keys.
    The fetched files are pinned in the cache for the life of the source.
    Raises what `run_import` does, and `ValueError` for an unknown provider, kind or query."""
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
    token = _PROVIDER_CONTEXT.set(context)
    fetch_notes: list[str] = []
    note_token = _FETCH_NOTES.set(fetch_notes)
    try:
        try:
            fetched = _call_reader(f"provider '{provider_id}'", lambda: provider.fetch(normal, directory))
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
        )
        return replace(outcome, warnings=(*fetch_notes, *outcome.warnings), cache_files=tuple(files))
    finally:
        _PROVIDER_CONTEXT.reset(token)
        cache.unpin(pending)


def pin_provider_source(outcome: ImportOutcome) -> None:
    """Pin the cache files of a provider import to its dataset, once the import is stored in a project.
    It runs on the event loop, never in the worker thread: a connection closed mid-import keeps no pin."""
    origin = outcome.dataset.origin
    if isinstance(origin, ProviderOrigin) and outcome.cache_files:
        directory = provider_cache.provider_cache_dir(origin.provider_id)
        provider_cache.ProviderCache(directory).pin(outcome.dataset.id, list(outcome.cache_files))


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


def _grid_median(grid: TerrainGrid, east: float, north: float) -> float:
    """The median height of the OWN_SAMPLES nearest finite cells of a grid, read from a window around the
    query point's cell and not from the whole grid. The window grows (radius 2, 4, 8, ... cells, clamped to
    the grid) until it holds at least OWN_SAMPLES finite cells whose OWN_SAMPLES-th nearest distance is no
    more than the distance from the query to the window's nearest edge that lies inside the grid: then no
    cell outside the window is nearer, and the answer is exact. A window that covers the grid is exact at
    once. NaN when the grid holds no finite cell, which is reached in O(log) steps."""
    if not (math.isfinite(east) and math.isfinite(north)):
        return math.nan
    rows, cols = grid.heights.shape
    column = min(max(math.floor((east - grid.origin_e) / grid.cell_e), 0), cols - 1)
    row = min(max(math.floor((grid.origin_n - north) / grid.cell_n), 0), rows - 1)
    half = _WINDOW_START
    while True:
        r0, r1 = max(0, row - half), min(rows - 1, row + half)
        c0, c1 = max(0, column - half), min(cols - 1, column + half)
        whole = (r0, r1, c0, c1) == (0, rows - 1, 0, cols - 1)
        found_rows, found_cols = np.nonzero(np.isfinite(grid.heights[r0 : r1 + 1, c0 : c1 + 1]))
        found = found_rows.size
        if found and not whole and found < OWN_SAMPLES:
            half *= 2
            continue
        if not found:
            if whole:
                return math.nan
            half *= 2
            continue
        cell_east = grid.origin_e + (found_cols + (c0 + 0.5)) * grid.cell_e
        cell_north = grid.origin_n - (found_rows + (r0 + 0.5)) * grid.cell_n
        squared = (cell_east - east) ** 2 + (cell_north - north) ** 2
        count = min(OWN_SAMPLES, found)
        if not whole:
            sixteenth = float(np.partition(squared, count - 1)[count - 1])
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
        nearest = np.argpartition(squared, count - 1)[:count]
        return float(np.nanmedian(grid.heights[found_rows[nearest] + r0, found_cols[nearest] + c0]))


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
                described[key] = (subclass, (float(e), float(n), float(h)))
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
