"""The attached drawings (T-283, contract 1), three reads: `dxf.preview`, how a DXF would be placed before
it is imported; `dxf.files`, whether the files of the project's DXF sources changed on disk; and
`dxf.placement`, the move of a drawing by picked points.

A file's state is its SHA-256 against the one its import recorded. The digest of a file is kept by its
size and its modification time, so an unchanged file is hashed once.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.alignment.alignment_design import Infeasible
from coypu_document import migrations
from coypu_io_gis.envelope import GisExtraMissing
from coypu_io_gis.sources.registry import parse_scope, sha256_file
from coypu_io_gis.sources.runner import CrsRequired, resolve_transform
from coypu_io_gis.vector.dxf import FORMAT_ID
from coypu_io_gis.vector.dxf_preview import DrawingPreview, preview_drawing
from coypu_io_gis.vector.placement import STAY, compose, placement_from
from coypu_kernel.cancel import CancelToken
from coypu_kernel.messages import keyed
from coypu_kernel.sampling import bake_stations
from coypu_model.basemap import BaseMapPoint, BaseMapPolyline
from coypu_model.sources import FileOrigin, ImportSettings, check_placement
from coypu_protocol import messages_dxf as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal, refusal_of
from coypu_server.session import ProjectState, Session, current_job

DESIGN_SPACING_M: Final = 25.0
SNAP_MAX_M: Final = 100.0
_DIGESTS: dict[str, tuple[int, int, str]] = {}  # path -> size, modification time, SHA-256


def _design_axes(project: ProjectState) -> list[np.ndarray]:
    """The axes of the active variant's designs and of the imported alignments, (n, 2) E, N."""
    alignments = [entry.alignment for _key, entry in sorted(project.alignments.items())]
    variant = project.active_variant_id()
    for row_id, row in sorted(project.design.items()):
        if row.kind != migrations.ALIGNMENT_DESIGN_KIND or row.variant_id != variant:
            continue
        entry = project.design_entry(row_id)
        if entry is None:
            continue
        try:
            alignments.append(evaluation_of(project.evaluations, row_id, entry.design).alignment)
        except Infeasible:
            continue
    return [
        np.asarray(alignment.horizontal.point(bake_stations(alignment, DESIGN_SPACING_M, 0.5)))
        for alignment in alignments
    ]


def box_gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """The distance between two boxes (E0, N0, E1, N1), 0 where they meet."""
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _packed(lines: list[np.ndarray], origin: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    counts = np.array([len(line) for line in lines], dtype=np.int32)
    if not lines:
        return np.zeros((0, 2), dtype=np.float32), counts
    return np.ascontiguousarray(np.vstack(lines) - origin, dtype=np.float32), counts


async def handle_dxf_preview(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DxfPreviewParams)
    path = handlers._source_path(req.path)
    if project.crs is None:
        raise refusal(ErrorCode.CRS_REQUIRED, keyed(MESSAGES, "envelope.no_project_crs"))
    crs = project.crs
    axes = _design_axes(project)
    job = current_job()
    token = job.token if job is not None else CancelToken()

    def work() -> DrawingPreview:
        settings = ImportSettings(
            horizontal_crs=req.horizontal_crs,
            coordinate_order=req.coordinate_order,
            drawing_unit_m=req.drawing_unit_m,
            placement=req.placement,
        )
        # a drawing declares no CRS: it is taken to be in the project's, as the import dialog suggests
        transform = resolve_transform(settings, handlers._crs_str(crs), crs, native_order="EN")
        with parse_scope():
            return preview_drawing(path, settings, transform, token)

    try:
        found = await handlers._offload(session, work)
    except CrsRequired as exc:
        raise ProtocolError(ErrorCode.CRS_REQUIRED, str(exc)) from exc
    except GisExtraMissing as exc:
        raise ProtocolError(ErrorCode.INTERNAL, str(exc)) from exc
    except (ValueError, OSError, ProjError) as exc:
        raise refusal_of(ErrorCode.BAD_PARAMS, exc) from exc
    extent = found.extent
    origin = np.array([(extent[0] + extent[2]) / 2.0, (extent[1] + extent[3]) / 2.0])
    xy, counts = _packed([line for _layer, line in found.picture], origin)
    design_xy, design_counts = _packed(axes, origin)
    distance = None
    if axes:
        stacked = np.vstack(axes)
        low, high = stacked.min(axis=0), stacked.max(axis=0)
        distance = box_gap(extent, (float(low[0]), float(low[1]), float(high[0]), float(high[1])))
    result = wire.DxfPreviewResult(
        unit=found.unit,
        layers=tuple(
            wire.DxfPreviewLayerDTO(
                name=layer.name,
                colour=layer.colour,
                entities=layer.lines + layer.points + layer.texts,
                lines=layer.lines,
                points=layer.points,
                texts=layer.texts,
            )
            for layer in found.layers
        ),
        extent=extent,
        origin=(float(origin[0]), float(origin[1])),
        lines=found.lines,
        lines_drawn=len(found.picture),
        distance_m=distance,
        height_from_file=found.height_from_file,
    )
    return msgspec.to_builtins(result), {
        "xy": xy,
        "counts": counts,
        "layer": np.array([layer for layer, _line in found.picture], dtype=np.int32),
        "design_xy": design_xy,
        "design_counts": design_counts,
    }


def file_state(path: Path, imported: str) -> str:
    """`same`, `changed` or `missing`, for a file and the SHA-256 its import recorded; `unknown` for a bare
    name, which is all a project file keeps of a path."""
    if not path.is_absolute():
        return "unknown"
    try:
        stat = path.stat()
        held = _DIGESTS.get(str(path))
        if held is None or held[:2] != (stat.st_size, stat.st_mtime_ns):
            held = (stat.st_size, stat.st_mtime_ns, sha256_file(path))
            _DIGESTS[str(path)] = held
    except OSError:
        return "missing"
    return "same" if held[2] == imported else "changed"


async def handle_dxf_files(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    handlers._convert(params, wire.DxfFilesParams)
    wanted = [
        (source_id, path, digest)
        for source_id, entry in sorted(project.sources.items())
        if entry.dataset.format_id == FORMAT_ID and isinstance(entry.dataset.origin, FileOrigin)
        for path, digest in zip(entry.dataset.origin.paths, entry.dataset.origin.sha256, strict=True)
    ]

    def work() -> tuple[wire.DxfFileDTO, ...]:
        return tuple(
            wire.DxfFileDTO(source_id=source_id, path=path, state=file_state(Path(path), digest))
            for source_id, path, digest in wanted
        )

    files = await handlers._offload(session, work)
    return msgspec.to_builtins(wire.DxfFilesResult(files=files)), {}


def snapped(payloads: Iterable[object], at: tuple[float, float], reach: float) -> tuple[float, float]:
    """The vertex or point of a drawing nearest `at` within `reach`, or `at` itself."""
    best, found = reach, at
    here = np.array(at)
    for payload in payloads:
        if isinstance(payload, BaseMapPolyline):
            points = payload.points[:, :2]
        elif isinstance(payload, BaseMapPoint):
            points = payload.point[None, :2]
        else:
            continue
        distances = np.hypot(*(points - here).T)
        index = int(distances.argmin())
        if distances[index] <= best:
            best, found = float(distances[index]), (float(points[index, 0]), float(points[index, 1]))
    return found


async def handle_dxf_placement(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DxfPlacementParams)
    entry = handlers._source_entry(project, req.source_id)
    if entry.dataset.format_id != FORMAT_ID:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "dxf_move.source", name=entry.dataset.name))
    if not 0.0 <= req.snap_m <= SNAP_MAX_M:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "dxf_move.snap", limit=SNAP_MAX_M))
    payloads = list(entry.payloads.values())

    def work() -> wire.DxfPlacementResult:
        starts = [
            snapped(payloads, pair[:2], req.snap_m) if req.snap_m > 0.0 else pair[:2] for pair in req.pairs
        ]
        pairs = [(*start, *pair[2:]) for start, pair in zip(starts, req.pairs, strict=True)]
        move = placement_from(pairs, req.keep_size)
        factor, shift = complex(move[0], move[1]), complex(move[2], move[3])
        moved = [factor * complex(pair[0], pair[1]) + shift for pair in pairs]
        placement = compose(entry.dataset.settings.placement or STAY, move)
        check_placement(placement)
        return wire.DxfPlacementResult(
            placement=placement,
            shift_m=abs(moved[0] - complex(pairs[0][0], pairs[0][1])),
            turn_deg=math.degrees(math.atan2(factor.imag, factor.real)),
            scale=abs(factor),
            snapped=tuple(starts),
            error_m=max(abs(end - complex(pair[2], pair[3])) for end, pair in zip(moved, pairs, strict=True)),
        )

    try:
        result = await handlers._offload(session, work)
    except ValueError as exc:
        raise refusal_of(ErrorCode.BAD_PARAMS, exc) from exc
    return msgspec.to_builtins(result), {}
