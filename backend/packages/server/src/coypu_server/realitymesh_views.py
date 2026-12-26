"""The photogrammetric meshes of a project (T-319, docs/data-contracts/reality-meshes.md): the four reads of
`realitymesh.*`.

The project holds one `RealityMesh` record per file of a `reality_mesh` source; the triangles are display
tiles in this computer's cache (`coypu_io_gis.realitymesh`). `realitymesh.tiles` makes them again from the
source's files when the cache has none, as a job. The other methods never do. Files are read in worker
threads.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

import msgspec
import numpy as np

from coypu_io_gis.realitymesh import query, store
from coypu_io_gis.realitymesh.readers import remake_tiles
from coypu_io_gis.sources.runner import resolve_transform
from coypu_kernel.crs import BasePoint, points_to_godot, to_local
from coypu_kernel.messages import MessageError, keyed
from coypu_model.realitymesh import RealityMesh
from coypu_model.sources import SourceKind
from coypu_protocol import messages_realitymesh as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.message_keys import MESSAGES, refusal, refusal_of
from coypu_server.session import ProjectState, Session, SourceEntry, report_progress
from coypu_server.source_inputs import readable_inputs

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
MAX_REACH_M = 50_000.0


def _meshes(project: ProjectState) -> Iterable[tuple[str, SourceEntry, str, RealityMesh]]:
    """(source id, its entry, the object's id, its record) of every mesh of the project."""
    for source_id, entry in project.sources.items():
        if entry.dataset.kind != SourceKind.REALITY_MESH:
            continue
        for record in entry.dataset.objects:
            mesh = entry.payloads.get(record.id)
            if isinstance(mesh, RealityMesh):
                yield source_id, entry, record.id, mesh


def _mesh(project: ProjectState, mesh_id: str) -> tuple[SourceEntry, RealityMesh]:
    for _source, entry, found, mesh in _meshes(project):
        if found == mesh_id:
            return entry, mesh
    raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "realitymesh.unknown", mesh=mesh_id[:80]))


def _key_of(entry: SourceEntry, mesh_id: str) -> tuple[str, str]:
    """The object's key in its source, the file's name without its extension, and its content's digest."""
    record = next(item for item in entry.dataset.objects if item.id == mesh_id)
    return record.key, record.content_hash


def _corners(low: np.ndarray, high: np.ndarray, base: BasePoint) -> np.ndarray:
    """The boxes (n, 6) in Godot axes relative to the base point, float64: min x, y, z, max x, y, z."""
    a, b = to_local(low, base), to_local(high, base)
    return np.column_stack([a[:, 0], a[:, 2], -b[:, 1], b[:, 0], b[:, 2], -a[:, 1]])


def _axes(rows: np.ndarray) -> np.ndarray:
    """East, north and up as Godot's x, y and z, unchanged but for their order and one sign."""
    return np.column_stack([rows[:, 0], rows[:, 2], -rows[:, 1]]).astype("<f4")


def _dto(source_id: str, entry: SourceEntry, mesh_id: str, mesh: RealityMesh, base: BasePoint):
    reach = np.array(mesh.bounds).reshape(2, 1, 3)
    opacity = entry.dataset.settings.opacity
    return wire.RealityMeshDTO(
        id=mesh_id,
        source_id=source_id,
        name=_key_of(entry, mesh_id)[0],
        key=mesh.key,
        triangles=int(mesh.triangles),
        pictures=tuple((int(width), int(height)) for width, height in mesh.picture_sizes),
        bounds=tuple(float(value) for value in _corners(reach[0], reach[1], base)[0]),
        shown=entry.shown,
        opacity=1.0 if opacity is None else min(1.0, max(0.0, opacity)),
        ready=store.CACHE.opened(mesh.key) is not None,
    )


async def handle_realitymesh_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    found = list(_meshes(project))
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)

    def work() -> tuple[wire.RealityMeshDTO, ...]:
        return tuple(_dto(source_id, entry, mesh_id, mesh, base) for source_id, entry, mesh_id, mesh in found)

    meshes = await handlers._offload(session, work)
    return msgspec.to_builtins(wire.RealityMeshListResult(meshes)), {}


def _remade(project: ProjectState, entry: SourceEntry, mesh_id: str, mesh: RealityMesh) -> store.TileStore:
    """The tiles made again from the source's own files, with the settings it was imported with."""
    key, content_hash = _key_of(entry, mesh_id)
    dataset = entry.dataset
    report_progress("tiles", 0, 100)
    try:
        transform = resolve_transform(
            dataset.settings, dataset.declared_crs, project.crs, None, native_order="EN"
        )
        with readable_inputs(project, entry) as files:
            held = remake_tiles(
                [path for _name, _digest, path in files],
                content_hash,
                mesh,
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
            keyed(MESSAGES, "realitymesh.file_unread", name=key, reason=exc.strerror or ""),
        ) from None
    if held is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "realitymesh.no_file", name=key))
    return held


async def handle_realitymesh_tiles(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.RealityMeshTilesParams)
    entry, mesh = _mesh(project, req.mesh_id)
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)

    def work() -> HandlerResult:
        held = store.CACHE.opened(mesh.key) or _remade(project, entry, req.mesh_id, mesh)
        table = held.table
        origins = points_to_godot(table["origin"], base, dtype=np.float64)
        shift = np.concatenate([origins, origins], axis=1)
        reply = wire.RealityMeshTilesResult(
            mesh_id=req.mesh_id, key=mesh.key, tiles=held.tiles, triangles=int(held.mesh.triangles)
        )
        return msgspec.to_builtins(reply), {
            "origins": origins,
            "boxes": (_corners(*held.bounds(), base) - shift).astype("<f4"),
            "steps": table["step"].astype("<f4"),
            "triangles": table["triangles"].astype("<i4"),
            "pixels": table["width"].astype("<i4") * table["height"].astype("<i4"),
            "parents": table["parent"].astype("<i4"),
        }

    return await handlers._offload(session, work)


async def handle_realitymesh_tile(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.RealityMeshTileParams)
    _entry, mesh = _mesh(project, req.mesh_id)
    if req.key and req.key != mesh.key:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "realitymesh.other_tiles"))
    base = project.base_point or BasePoint(0.0, 0.0, 0.0)

    def work() -> HandlerResult:
        held = store.CACHE.opened(mesh.key)
        if held is None:
            raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "realitymesh.other_tiles"))
        try:
            tile, picture = held.read(req.tile), held.picture(req.tile)
        except IndexError:
            raise refusal(
                ErrorCode.BAD_PARAMS, keyed(MESSAGES, "realitymesh.no_tile", tile=req.tile, tiles=held.tiles)
            ) from None
        except OSError:
            raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "realitymesh.other_tiles")) from None
        origin = points_to_godot(tile.origin[None, :], base, dtype=np.float64)[0]
        reply = wire.RealityMeshTileResult(
            mesh_id=req.mesh_id,
            tile=req.tile,
            vertices=len(tile.positions),
            triangles=len(tile.triangles),
            origin=tuple(float(value) for value in origin),
        )
        return msgspec.to_builtins(reply), {
            "xyz": _axes(tile.positions),
            "normals": _axes(tile.normals),
            "uvs": tile.uvs.astype("<f4"),
            "indices": tile.triangles[:, ::-1].astype("<i4").reshape(-1),  # Godot's outside is clockwise
            "picture": np.frombuffer(picture, dtype=np.uint8),
        }

    return await handlers._offload(session, work)


def _finite(name: str, values: Iterable[float]) -> None:
    if not all(math.isfinite(value) and abs(value) <= 1e9 for value in values):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "pointcloud.not_finite_value", name=name))


async def handle_realitymesh_pick(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.RealityMeshPickParams)
    _finite("origin", req.origin)
    _finite("direction", req.direction)
    if math.hypot(*req.direction) < 1e-9:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "pointcloud.not_finite_value", name="direction"))
    if not 0.0 < req.reach_m <= MAX_REACH_M:  # a NaN fails too
        raise refusal(
            ErrorCode.BAD_PARAMS, keyed(MESSAGES, "pointcloud.bad_value", name="reach_m", limit=MAX_REACH_M)
        )
    meshes = [
        (source_id, mesh_id, mesh) for source_id, entry, mesh_id, mesh in _meshes(project) if entry.shown
    ]

    def work() -> wire.PickedSurfaceDTO | None:
        held = [(source, mesh_id, store.CACHE.opened(mesh.key)) for source, mesh_id, mesh in meshes]
        ready = [item for item in held if item[2] is not None]
        found = query.pick([tiles for _s, _m, tiles in ready], req.origin, req.direction, req.reach_m)
        if found is None:
            return None
        return wire.PickedSurfaceDTO(
            mesh_id=ready[found.mesh][1],
            source_id=ready[found.mesh][0],
            e=found.xyz[0],
            n=found.xyz[1],
            h=found.xyz[2],
            distance_m=found.t,
        )

    point = await handlers._offload(session, work)
    return msgspec.to_builtins(wire.RealityMeshPickResult(point)), {}
