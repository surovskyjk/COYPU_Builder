"""The readers of a `pointcloud` source (T-314): LAS and LAZ scans, and text files of points.

Both give one object per file, a `PointCloud` record, and leave the points in this computer's cache of
display tiles (`build.ensure_tiles`). The reader `las` of the terrain kind is another one: it keeps a file's
ground points in the project, and is what a LAS file is read with unless the source is imported as a point
cloud.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from coypu_io_gis.pointcloud.build import ensure_tiles, tiles_key
from coypu_io_gis.pointcloud.las_points import check_header, las_form, refused_when_damaged
from coypu_io_gis.pointcloud.store import TileStore
from coypu_io_gis.pointcloud.text_points import HEAD_BYTES, looks_like_points, text_blocks
from coypu_io_gis.sources.registry import CrsTransform, ImportedObject, InspectReport, content_digest
from coypu_io_gis.sources.runner import note
from coypu_io_gis.sources.warned import reported, warned
from coypu_io_gis.terrain.archive import is_zip, open_source
from coypu_io_gis.terrain.las import LasReader
from coypu_io_gis.tile_cache import stamps
from coypu_model.pointclouds import PointCloud
from coypu_model.sources import ImportSettings, SourceKind

LAS_FORMAT_ID = "las-cloud"
TEXT_FORMAT_ID = "text-cloud"
_LAS_SUFFIXES = (".las", ".laz")
TEXT_SUFFIXES = (".xyz", ".txt", ".pts", ".asc", ".csv")
UNREAD = (
    "vertical_crs",
    "display_resolution_m",
    "surface_model",
    "layers",
    "height_attribute",
    "floors_attribute",
    "near_band_m",
    "tree_spacing_m",
    "opacity",
)


def _object(
    path: Path,
    stem: str,
    name: str,
    form: str,
    settings: ImportSettings,
    transform: CrsTransform,
    clip_polygon: object | None,
) -> Iterable[ImportedObject]:
    seen = stamps([path])
    digest = content_digest(path)
    key = tiles_key(digest, settings, transform, clip_polygon)
    found, tally = ensure_tiles(path, name, form, key, settings, transform, clip_polygon, seen)
    if found is not None:
        yield ImportedObject(stem, digest, found.cloud)
    elif not tally["total"]:
        note(warned("las.file_no_points", name=stem))
    elif not tally["selected"]:
        classes = str(tuple(settings.point_classes or ()))
        note(warned("las.no_class_points", name=stem, classes=classes, present=str(tally["present"])))
    elif not tally["valid"]:
        note(warned("las.no_valid_points", name=stem))
    else:
        note(warned("las.outside_clip", name=stem))


class LasCloudReader:
    """A LAS or LAZ file, or a ZIP that holds one, as a point cloud."""

    format_id = LAS_FORMAT_ID
    READING_VERSION = 1  # what this reader makes of a file; bump it when that changes (T-181)
    UNREAD_SETTINGS = UNREAD
    kinds = frozenset({SourceKind.POINTCLOUD})
    suffixes = (*_LAS_SUFFIXES, ".zip")
    native_order = "EN"

    def __init__(self) -> None:
        self._terrain = LasReader()

    def sniff(self, path: Path) -> bool:
        return self._terrain.sniff(path)

    def inspect(self, path: Path) -> InspectReport:
        from dataclasses import replace

        with open_source(path, _LAS_SUFFIXES) as source:
            check_header(source.path, source.name)
        with refused_when_damaged(Path(path).name):
            found = self._terrain.inspect(path)
        return replace(found, format_id=self.format_id, kind=SourceKind.POINTCLOUD)

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        with open_source(path, _LAS_SUFFIXES) as source:
            check_header(source.path, source.name)
            yield from _object(
                source.path,
                source.stem,
                source.name,
                las_form(source.path),
                settings,
                transform,
                clip_polygon,
            )


class TextCloudReader:
    """A text file of points as a point cloud."""

    format_id = TEXT_FORMAT_ID
    READING_VERSION = 2  # 2: decimal commas beside blanks
    UNREAD_SETTINGS = UNREAD
    kinds = frozenset({SourceKind.POINTCLOUD})
    suffixes = TEXT_SUFFIXES
    native_order = "EN"

    def sniff(self, path: Path) -> bool:
        return Path(path).suffix.lower() in TEXT_SUFFIXES and looks_like_points(Path(path))

    def inspect(self, path: Path) -> InspectReport:
        path = Path(path)
        size = path.stat().st_size
        with path.open("rb") as handle:
            head = handle.read(HEAD_BYTES)
        blocks = text_blocks(path, path.name, lambda _bytes: None)
        first = next(iter(blocks), None)
        lines = head.count(b"\n")
        counts = {"points_about": round(size * lines / max(1, len(head))) if size > HEAD_BYTES else 0}
        extent = None
        if first is not None:
            xyz = first[0]
            if size <= HEAD_BYTES or next(iter(blocks), None) is None:
                counts = {"points": len(xyz)}
                extent = (
                    float(xyz[:, 0].min()),
                    float(xyz[:, 1].min()),
                    float(xyz[:, 0].max()),
                    float(xyz[:, 1].max()),
                )
        return InspectReport(
            format_id=self.format_id,
            kind=SourceKind.POINTCLOUD,
            declared_crs=None,
            extent=extent,
            counts=counts,
            suggested=ImportSettings(),
            licence_hint=None,
            **reported([] if first is not None else [warned("las.no_points")]),
        )

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]:
        path = Path(path)
        yield from _object(path, path.stem, path.name, "text", settings, transform, clip_polygon)


def remake_tiles(
    files: Iterable[tuple[str, str, Path]],
    record_key: str,
    content_hash: str,
    cloud: PointCloud,
    format_id: str,
    settings: ImportSettings,
    transform: CrsTransform,
    clip_polygon: object | None,
) -> TileStore | None:
    """The display tiles of a cloud that this computer's cache does not hold, made again from its source's
    files: (name, SHA-256, path) of each. They keep the name the project knows them by. None when no file is
    the one the cloud was read from: a linked file may have changed since. The rest is as `ensure_tiles`."""
    for name, digest, path in files:
        zipped = is_zip(path)
        if not (digest == content_hash or (zipped and format_id == LAS_FORMAT_ID)):
            continue
        if format_id == TEXT_FORMAT_ID:
            seen = stamps([path])
            if content_digest(path) != content_hash:
                continue
            return ensure_tiles(path, name, "text", cloud.key, settings, transform, clip_polygon, seen)[0]
        with open_source(path, _LAS_SUFFIXES) as source:
            if zipped and Path(source.name).stem != record_key:
                continue
            seen = stamps([source.path])
            if content_digest(source.path) != content_hash:
                continue
            shown = source.name if zipped else name
            form = las_form(source.path)
            built = ensure_tiles(source.path, shown, form, cloud.key, settings, transform, clip_polygon, seen)
            return built[0]
    return None
