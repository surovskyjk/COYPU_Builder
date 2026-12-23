"""The glTF scene export's job (ADR 0028 §6, T-228): `gltf.export`.

The handler reads the project on the event loop, where terrain tiles are baked (their bakes are shared with
the `terrain.tile` method), then runs the collection and the write on a worker thread under the request's job
token (ADR 0013 §8). The collection reads the project's caches; the file is written beside its target and
renamed on success, so a cancel leaves no file. A keyed refusal of io-mesh goes to the client with its key and
arguments (ADR 0019)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import msgspec
import numpy as np

from coypu_design.sections.surfaces import surface_codes
from coypu_document import migrations
from coypu_io_mesh import gltf_scene as gltf
from coypu_kernel import __version__
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_interop as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers, ifc_view, rule_meshes, scene_export
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES as SERVER_MESSAGES
from coypu_server.message_keys import refusal
from coypu_server.placement_scene import generators_of
from coypu_server.session import Session, current_job, report_progress

EXPORTER_NAME = "COYPU Builder"
MATERIALS_FILE = Path("shared") / "materials.json"
MAX_MARGIN_M = 5000.0


def _token() -> CancelToken:
    job = current_job()
    return job.token if job is not None else CancelToken()


def _fail(code: ErrorCode, key: str, **args: Any) -> ProtocolError:
    return refusal(code, keyed(SERVER_MESSAGES, key, **args))


def _check_target(path: Path, overwrite: bool) -> None:
    if path.suffix.lower() != ".glb":
        raise _fail(ErrorCode.BAD_PARAMS, "gltf.path_suffix", path=str(path))
    if path.exists() and not overwrite:
        raise _fail(ErrorCode.BAD_PARAMS, "gltf.overwrite_refused", path=str(path))


def _variant(project: Any, requested: str | None) -> tuple[str, str]:
    chosen = requested or ifc_view.preferred_variant_id(project)
    if chosen == migrations.base_variant_id(project.project_id):
        return chosen, "Base"
    variant = next((item for item in project.variants if item.id == chosen), None)
    if variant is None:
        raise _fail(ErrorCode.NOT_FOUND, "gltf.unknown_variant", id=chosen)
    return chosen, variant.name


def _layers(req: wire.GltfExportParams) -> tuple[str, ...]:
    if req.layers is not None:
        for layer in req.layers:
            if layer not in scene_export.LAYERS:
                raise _fail(ErrorCode.BAD_PARAMS, "gltf.unsupported_layer", layer=layer)
    chosen = []
    for layer in scene_export.LAYERS:
        if layer == "terrain" and not req.terrain:
            continue
        if req.layers is not None and layer not in req.layers:
            continue
        chosen.append(layer)
    return tuple(chosen)


def _extent(project: Any, variant_id: str, dto: wire.GltfExtentDTO | None) -> tuple[scene_export.Box, Any]:
    """The box of the extent, and the polygon when one was given (None for a box)."""
    if dto is None:
        box = scene_export.default_box(project, variant_id)
        if box is None:
            raise _fail(ErrorCode.BAD_PARAMS, "gltf.no_extent")
        return box, None
    if [dto.box, dto.polygon, dto.along].count(None) != 2:
        raise _fail(ErrorCode.BAD_PARAMS, "gltf.bad_extent")
    if dto.along is not None:
        margin = float(dto.along.margin_m)
        if not 0.0 <= margin <= MAX_MARGIN_M:
            raise _fail(ErrorCode.BAD_PARAMS, "gltf.bad_margin", limit=round(MAX_MARGIN_M))
        stations = (dto.along.station_from, dto.along.station_to)
        found = scene_export.stretch_box(project, variant_id, dto.along.alignment_id, stations)
        if found is None:
            raise _fail(ErrorCode.BAD_PARAMS, "gltf.no_stretch")
        return scene_export.Box(
            found[0] - margin, found[1] - margin, found[2] + margin, found[3] + margin
        ), None
    if dto.box is not None:
        min_e, min_n, max_e, max_n = dto.box
        if not (min_e < max_e and min_n < max_n):
            raise _fail(ErrorCode.BAD_PARAMS, "gltf.bad_extent")
        return scene_export.Box(float(min_e), float(min_n), float(max_e), float(max_n)), None
    try:
        from shapely import Polygon
    except ImportError:
        raise _fail(ErrorCode.BAD_PARAMS, "gltf.polygon_needs_gis") from None
    polygon = Polygon([(float(e), float(n)) for e, n in dto.polygon or ()])
    if len(polygon.exterior.coords) < 4 or not polygon.is_valid or polygon.area <= 0.0:
        raise _fail(ErrorCode.BAD_PARAMS, "gltf.bad_extent")
    return scene_export.polygon_bounds(polygon), polygon


def _sun(dto: wire.GltfSunDTO | None) -> scene_export.Sun | None:
    if dto is None:
        return None
    direction = np.asarray(dto.direction, dtype=np.float64)
    if not np.all(np.isfinite(direction)) or float(np.linalg.norm(direction)) == 0.0:
        raise _fail(ErrorCode.BAD_PARAMS, "gltf.bad_sun")
    if not dto.illuminance_lux >= 0.0:
        raise _fail(ErrorCode.BAD_PARAMS, "gltf.bad_sun")
    colour = (float(dto.colour[0]), float(dto.colour[1]), float(dto.colour[2]))
    sun_direction = (float(direction[0]), float(direction[1]), float(direction[2]))
    return scene_export.Sun(sun_direction, float(dto.illuminance_lux), colour)


def _cameras(dtos: tuple[wire.GltfCameraDTO, ...]) -> tuple[scene_export.Camera, ...]:
    return tuple(
        scene_export.Camera(
            name=dto.name,
            position=tuple(float(v) for v in dto.position),  # type: ignore[arg-type]
            rotation=tuple(float(v) for v in dto.rotation),  # type: ignore[arg-type]
            yfov_deg=float(dto.yfov_deg),
            near=float(dto.near),
            far=float(dto.far),
        )
        for dto in dtos
    )


def _materials() -> dict[str, gltf.SceneMaterial]:
    root = handlers._repository_root()
    if root is None or not (root / MATERIALS_FILE).is_file():
        raise _fail(ErrorCode.INTERNAL, "gltf.no_materials")
    table = json.loads((root / MATERIALS_FILE).read_text(encoding="utf-8"))["materials"]
    return {material.name: material for material in gltf.read_materials(table)}


async def _wire_layers(
    session: Session, project: Any, plan: scene_export.Plan
) -> dict[str, tuple[scene_export.WireReply, ...]]:
    """The answers of the app's own wire builders for the layers that need them, read on the event loop (each
    builder offloads its own work). A refused answer is kept as a refusal and counted, never dropped."""
    layers: dict[str, list[scene_export.WireReply]] = {name: [] for name in scene_export.WIRE_LAYERS}
    if "corridors" in plan.layers:
        for design_id in scene_export.design_ids(project, plan.variant_id):
            build = project.corridors.get(design_id)
            if build is None:
                continue
            for code in surface_codes(build.corridor.sections):
                for chunk_index in build.corridor.chunks.keys:
                    try:
                        reply, blobs = await handlers.handle_corridor_surface_mesh(
                            session, {"design_id": design_id, "code": code, "chunk_index": chunk_index}
                        )
                    except ProtocolError as exc:
                        layers["corridors"].append(
                            scene_export.WireReply(
                                design_id, refused=_refusal_reason("corridor", exc), error=exc
                            )
                        )
                        continue
                    layers["corridors"].append(scene_export.WireReply(design_id, reply, blobs))
    if "context" in plan.layers:
        listing, _blobs = await handlers.handle_context_tiles(session, {})
        for tile in listing["tiles"]:
            entity = f"{tile['kind']} {tile['tx']}/{tile['ty']}"
            part, parts = 0, 1
            while part < parts:  # a dense models tile is answered in parts (T-246), each its own reply
                place = {"kind": tile["kind"], "tx": tile["tx"], "ty": tile["ty"], "part": part}
                try:
                    reply, blobs = await handlers.handle_context_mesh(session, place)
                except ProtocolError as exc:
                    layers["context"].append(
                        scene_export.WireReply(entity, refused=_refusal_reason("context", exc), error=exc)
                    )
                    break
                layers["context"].append(scene_export.WireReply(entity, reply, blobs))
                parts = int(reply.get("parts", 1))
                part += 1
    if "structures" in plan.layers:
        listing, _blobs = handlers.handle_structure_list(session, {})
        for structure in listing["structures"]:
            try:
                reply, blobs = await handlers.handle_structure_mesh(session, {"id": structure["id"]})
            except ProtocolError as exc:
                layers["structures"].append(
                    scene_export.WireReply(
                        structure["id"], refused=_refusal_reason("structure", exc), error=exc
                    )
                )
                continue
            layers["structures"].append(scene_export.WireReply(structure["id"], reply, blobs))
    if "systems" in plan.layers:
        for row, _record in generators_of(project, plan.variant_id):
            try:
                reply, blobs = await rule_meshes.handle_generator_mesh(session, {"id": row.id})
            except ProtocolError as exc:
                if getattr(exc, "key", None) == rule_meshes.NO_SWEPT_MESH:
                    continue  # a catenary-like generator: its member objects are drawn by the objects layer
                layers["systems"].append(
                    scene_export.WireReply(row.id, refused=_refusal_reason("system", exc), error=exc)
                )
                continue
            layers["systems"].append(scene_export.WireReply(row.id, reply, blobs))
    return {name: tuple(items) for name, items in layers.items()}


def _refusal_reason(layer: str, exc: ProtocolError) -> str:
    """The reason a wire answer was not drawn: the wire's own key when it has one, so the count says why."""
    key = getattr(exc, "key", None)
    return f"{layer}_refused:{key}" if key else f"{layer}_refused"


def _refusal_of_io(exc: MessageError) -> ProtocolError:
    return ProtocolError(ErrorCode.BAD_PARAMS, exc.message, key=exc.key, args=dict(exc.message_args))


async def handle_gltf_export(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.GltfExportParams)
    path = handlers._checked_output_path(req.path)
    _check_target(path, req.overwrite)
    variant_id, variant_name = _variant(project, req.variant)
    layers = _layers(req)
    box, polygon = _extent(project, variant_id, req.extent)
    plan = scene_export.Plan(
        variant_id=variant_id,
        layers=layers,
        box=box,
        cameras=_cameras(req.cameras),
        sun=_sun(req.sun),
    )
    tiles: list[Any] = []
    if "terrain" in layers and project.sources:
        cache = await handlers._ensure_terrain(session, project)
        keys = scene_export.terrain_keys(
            handlers._level_keys(cache, 0), 0, polygon if polygon is not None else box
        )
        for ix, iy in keys:
            tiles.append(await handlers._bake(session, cache, 0, ix, iy))
    wire_layers = await _wire_layers(session, project, plan)
    materials = _materials()
    token = _token()
    exporter = {"name": EXPORTER_NAME, "version": __version__}

    def work() -> tuple[gltf.GlbStats, scene_export.Counts]:
        report_progress("collect", 0, 1)
        scene, counts = scene_export.collect(
            project,
            plan,
            tiles,
            materials=materials,
            variant_name=variant_name,
            exporter=exporter,
            token=token,
            wire=wire_layers,
        )
        report_progress("collect", 1, 1)
        report_progress("write", 0, 1)
        try:
            stats = gltf.write_glb(scene, path, cancel=token)
        except OSError as exc:
            raise _fail(ErrorCode.INTERNAL, "gltf.cannot_write", path=str(path), reason=str(exc)) from None
        report_progress("write", 1, 1)
        return stats, counts

    try:
        stats, counts = await handlers._offload(session, work)
    except MessageError as exc:
        raise _refusal_of_io(exc) from None
    result = wire.GltfExportResult(
        path=str(path),
        bytes=stats.bytes,
        nodes=stats.nodes,
        meshes=stats.meshes,
        primitives=stats.primitives,
        triangles=stats.triangles,
        materials=stats.materials,
        cameras=stats.cameras,
        lights=stats.lights,
        layers=plan.layers,
        skipped=tuple(
            wire.GltfCountDTO(reason=reason, count=count) for reason, count in sorted(counts.skipped.items())
        ),
        issues=counts.issues.dtos(project),
    )
    return msgspec.to_builtins(result), {}
