"""The point clouds of a project (T-314, docs/data-contracts/point-clouds.md): `pointcloud.*`, five reads.

The project holds one `PointCloud` record per file of a `pointcloud` source; the points are display tiles in
this computer's cache (`coypu_io_gis.pointcloud`). `pointcloud.tiles` makes them again from the source's file
when the cache has none, as a job. The other methods never do: a tile of a cloud that is not made is refused,
and a section says how many clouds it had to leave out. Files are read in worker threads.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import msgspec
import numpy as np

from coypu_io_gis.pointcloud import query, store
from coypu_io_gis.pointcloud.readers import remake_tiles
from coypu_io_gis.sources.runner import resolve_transform
from coypu_kernel import lrs
from coypu_kernel.crs import BasePoint, points_to_godot, to_local
from coypu_kernel.messages import MessageError, keyed
from coypu_model.pointclouds import PointCloud
from coypu_model.sources import SourceKind
from coypu_protocol import messages_pointcloud as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.message_keys import MESSAGES, refusal, refusal_of
from coypu_server.session import ProjectState, Session, SourceEntry, report_progress

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
MAX_SECTION_POINTS = 200_000
MAX_DISTANCE_M = 100.0
MAX_HALF_WIDTH_M = 1000.0
MAX_APERTURE = 0.2
MAX_REACH_M = 50_000.0


def _clouds(project: ProjectState) -> Iterable[tuple[str, SourceEntry, str, PointCloud]]:
    """(source id, its entry, the object's id, its record) of every cloud of the project."""
    for source_id, entry in project.sources.items():
        if entry.dataset.kind != SourceKind.POINTCLOUD:
            continue
        for record in entry.dataset.objects:
            cloud = entry.payloads.get(record.id)
            if isinstance(cloud, PointCloud):
                yield source_id, entry, record.id, cloud


def _cloud(project: ProjectState, cloud_id: str) -> tuple[SourceEntry, PointCloud]:
    for _source, entry, found, cloud in _clouds(project):
        if found == cloud_id:
            return entry, cloud
    raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "pointcloud.unknown", cloud=cloud_id[:80]))


def _key_of(entry: SourceEntry, cloud_id: str) -> tuple[str, str]:
    """The object's key in its source, the file's name without its extension, and the file's SHA-256."""
    record = next(item for item in entry.dataset.objects if item.id == cloud_id)
    return record.key, record.content_hash


def _corners(low: np.ndarray, high: np.ndarray, base: BasePoint) -> np.ndarray:
    """The boxes (n, 6) in Godot axes relative to the base point, float64: min x, y, z, max x, y, z."""
    a, b = to_local(low, base), to_local(high, base)
    return np.column_stack([a[:, 0], a[:, 2], -b[:, 1], b[:, 0], b[:, 2], -a[:, 1]])


def _origins(held: store.TileStore, base: BasePoint) -> np.ndarray:
    """Each tile's origin on the wire: the middle of its points' bounds, to the decimetre, Godot axes."""
    low, high = held.bounds()
    return np.round(points_to_godot((low + high) * 0.5, base, dtype=np.float64), 1)


def _bytes_of(intensity: np.ndarray) -> np.ndarray:
    packed = np.zeros((len(intensity), 4), dtype=np.uint8)
    packed[:, 0] = intensity & 0xFF
    packed[:, 1] = intensity >> 8
    return packed


def _dto(source_id: str, entry: SourceEntry, cloud_id: str, cloud: PointCloud, base: BasePoint):
    reach = np.array(cloud.bounds).reshape(2, 1, 3)
    box = _corners(reach[0], reach[1], base)[0]
    return wire.CloudDTO(
        id=cloud_id,
        source_id=source_id,
        name=_key_of(entry, cloud_id)[0],
        key=cloud.key,
        points=int(cloud.points),
        classes=tuple(wire.CloudClassDTO(code, count) for code, count in sorted(cloud.classes.items())),
        colour=bool(cloud.colour),
        intensity=(cloud.intensity_low, cloud.intensity_high),
        height=(cloud.min_h, cloud.max_h),
        bounds=tuple(float(value) for value in box),
        shown=entry.shown,
        ready=store.opened(cloud.key) is not None,
    )


async def handle_pointcloud_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    found = list(_clouds(project))
    base = project.base_point

    def work() -> tuple[wire.CloudDTO, ...]:
        return tuple(
            _dto(source_id, entry, cloud_id, cloud, base) for source_id, entry, cloud_id, cloud in found
        )

    clouds = await handlers._offload(session, work)
    return msgspec.to_builtins(wire.PointCloudListResult(clouds)), {}


def _remade(project: ProjectState, entry: SourceEntry, cloud_id: str, cloud: PointCloud) -> store.TileStore:
    """The tiles made again from the source's own file, with the settings it was imported with."""
    key, content_hash = _key_of(entry, cloud_id)
    dataset = entry.dataset
    paths = [Path(path) for path in getattr(dataset.origin, "paths", ())]
    inputs = [file for file in entry.files if file.companion_of is None]
    files = [(file.name, file.sha256, file.path) for file in inputs if file.path is not None]
    if not files:  # a source without working copies: the files it was imported from, while they are the same
        digests = getattr(dataset.origin, "sha256", ())
        files = [(p.name, digest, p) for p, digest in zip(paths, digests, strict=False) if p.is_file()]
    report_progress("tiles", 0, 100)
    try:
        transform = resolve_transform(
            dataset.settings, dataset.declared_crs, project.crs, None, native_order="EN"
        )
        held = remake_tiles(
            files,
            key,
            content_hash,
            cloud,
            dataset.format_id,
            dataset.settings,
            transform,
            entry.coverage,
        )
    except (MessageError, ValueError) as exc:
        raise refusal_of(ErrorCode.BAD_PARAMS, exc) from None
    except OSError as exc:
        raise refusal(
            ErrorCode.NOT_FOUND,
            keyed(MESSAGES, "pointcloud.file_unread", name=key, reason=exc.strerror or ""),
        ) from None
    if held is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "pointcloud.no_file", name=key))
    return held


async def handle_pointcloud_tiles(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.PointCloudTilesParams)
    entry, cloud = _cloud(project, req.cloud_id)
    base = project.base_point

    def work() -> HandlerResult:
        held = store.opened(cloud.key) or _remade(project, entry, req.cloud_id, cloud)
        origins = _origins(held, base)
        shift = np.concatenate([origins, origins], axis=1)
        table = held.table
        reply = wire.PointCloudTilesResult(
            cloud_id=req.cloud_id,
            key=cloud.key,
            tiles=held.tiles,
            points=int(held.cloud.points),
        )
        return msgspec.to_builtins(reply), {
            "origins": origins,
            "boxes": (_corners(*held.bounds(), base) - shift).astype("<f4"),
            "node_boxes": (_corners(*held.bounds(whole=True), base) - shift).astype("<f4"),
            "spacings": table["spacing"].astype("<f4"),
            "counts": table["count"].astype("<i4"),
            "parents": table["parent"].astype("<i4"),
        }

    return await handlers._offload(session, work)


async def handle_pointcloud_tile(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.PointCloudTileParams)
    _entry, cloud = _cloud(project, req.cloud_id)
    if req.key and req.key != cloud.key:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "pointcloud.other_tiles"))
    base = project.base_point

    def work() -> HandlerResult:
        held = store.opened(cloud.key)
        if held is None:
            raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "pointcloud.other_tiles"))
        try:
            points = held.read(req.tile)
        except IndexError:
            raise refusal(
                ErrorCode.BAD_PARAMS, keyed(MESSAGES, "pointcloud.no_tile", tile=req.tile, tiles=held.tiles)
            ) from None
        except OSError:
            raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "pointcloud.other_tiles")) from None
        origin = _origins(held, base)[req.tile]
        local = points_to_godot(points.xyz, base, dtype=np.float64) - origin
        reply = wire.PointCloudTileResult(
            cloud_id=req.cloud_id,
            tile=req.tile,
            count=len(local),
            origin=tuple(float(value) for value in origin),
        )
        return msgspec.to_builtins(reply), {
            "xyz": local.astype("<f4"),
            "colour": points.colour,
            "intensity": _bytes_of(points.intensity),
        }

    return await handlers._offload(session, work)


def _positive(name: str, value: float, limit: float) -> None:
    if not 0.0 < value <= limit:  # a NaN fails too
        raise refusal(
            ErrorCode.BAD_PARAMS, keyed(MESSAGES, "pointcloud.bad_value", name=name, limit=float(limit))
        )


def _finite(name: str, values: Iterable[float]) -> None:
    if not all(math.isfinite(value) and abs(value) <= 1e9 for value in values):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "pointcloud.not_finite_value", name=name))


def _shown(project: ProjectState, hidden: Iterable[int]) -> list[tuple[str, str, PointCloud, frozenset[int]]]:
    left_out = frozenset(hidden)
    return [
        (source_id, cloud_id, cloud, left_out)
        for source_id, entry, cloud_id, cloud in _clouds(project)
        if entry.shown
    ]


async def handle_pointcloud_section(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.PointCloudSectionParams)
    alignment = handlers._alignment_of(project, req.alignment_id)
    _finite("station", (req.station,))
    _positive("distance_m", req.distance_m, MAX_DISTANCE_M)
    _positive("half_width_m", req.half_width_m, MAX_HALF_WIDTH_M)
    _positive("height_range_m", req.height_range_m, MAX_HALF_WIDTH_M)
    _positive("limit", req.limit, MAX_SECTION_POINTS)
    clouds = _shown(project, req.hidden_classes)

    def work() -> HandlerResult:
        station = float(np.clip(req.station, alignment.station_start, alignment.station_end))
        frame = lrs.frames(alignment, np.array([station]))
        e, n, height = (float(value) for value in frame.origin[0])
        heading = float(frame.heading[0])
        held = [(store.opened(cloud.key), hidden) for _s, _c, cloud, hidden in clouds]
        ready = [(tiles, hidden) for tiles, hidden in held if tiles is not None]
        found = query.section_points(
            ready,
            (e, n),
            (math.cos(heading), math.sin(heading)),
            half_width=req.half_width_m,
            distance=req.distance_m,
            heights=(height - req.height_range_m, height + req.height_range_m),
            limit=req.limit,
        )
        reply = wire.PointCloudSectionResult(
            station=station,
            datum=height,
            count=len(found.offset),
            found=found.found,
            pending=len(held) - len(ready),
        )
        return msgspec.to_builtins(reply), {
            "points": np.column_stack([found.offset, found.height - height, found.along]).astype("<f4"),
            "colour": found.colour,
            "intensity": _bytes_of(found.intensity),
        }

    return await handlers._offload(session, work)


async def handle_pointcloud_pick(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.PointCloudPickParams)
    _finite("origin", req.origin)
    _finite("direction", req.direction)
    if math.hypot(*req.direction) < 1e-9:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "pointcloud.not_finite_value", name="direction"))
    _positive("aperture", req.aperture, MAX_APERTURE)
    _positive("reach_m", req.reach_m, MAX_REACH_M)
    clouds = _shown(project, req.hidden_classes)

    def work() -> wire.PickedPointDTO | None:
        held = [
            (source, cloud_id, store.opened(cloud.key), hidden) for source, cloud_id, cloud, hidden in clouds
        ]
        ready = [item for item in held if item[2] is not None]
        found = query.pick_point(
            [(tiles, hidden) for _s, _c, tiles, hidden in ready],
            req.origin,
            req.direction,
            aperture=req.aperture,
            reach=req.reach_m,
        )
        if found is None:
            return None
        return wire.PickedPointDTO(
            cloud_id=ready[found.cloud][1],
            source_id=ready[found.cloud][0],
            e=found.xyz[0],
            n=found.xyz[1],
            h=found.xyz[2],
            distance_m=found.t,
            class_code=found.cls,
            colour=found.colour,
            intensity=found.intensity,
        )

    point = await handlers._offload(session, work)
    return msgspec.to_builtins(wire.PointCloudPickResult(point)), {}
