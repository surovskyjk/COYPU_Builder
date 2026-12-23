"""A drawn line of a base map as a design (T-283, contract 4): `dxf.line_at`, a read, and `design.from_line`,
a command.

The line is found by a point (the nearest shown line within a radius) or named by its source and key, so what
the user saw is what the command makes. `coypu_design.alignment.from_line` reads it as straights and arcs. The
profile runs between the line's own heights when its drawing has them and its source shows them, else
between the ground heights under its ends, as a design drawn through points gets it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Final

import msgspec
import numpy as np

from coypu_design.alignment.alignment_design import Infeasible
from coypu_design.alignment.from_line import LineDesign, design_from_line
from coypu_document.recorder import ENTITY
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError, keyed
from coypu_kernel.sampling import bake_stations
from coypu_model.basemap import BaseMapPolyline
from coypu_model.sources import SourceKind
from coypu_params.template import Template
from coypu_protocol import messages_dxf as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import commands, design_commands, design_start, handlers
from coypu_server.basemap import resolve_height_mode
from coypu_server.commands import CommandOutcome, command
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

TOLERANCE_RANGE_M: Final = (0.001, 1.0)
RADIUS_MAX_M: Final = 1000.0
GHOST_SPACING_M: Final = 5.0
GHOST_TOLERANCE_M: Final = 0.02


def _refuse(code: ErrorCode, key: str, **args: Any):
    return refusal(code, keyed(MESSAGES, key, **args))


def _refusal_of(exc: Exception):
    """The refusal of a line that is no design: a keyed one keeps its key, an infeasible one its issues."""
    if isinstance(exc, MessageError):
        return refusal(ErrorCode.BAD_PARAMS, exc)
    return design_commands.refusal_of(exc)


@dataclass(frozen=True, eq=False)
class HeldLine:
    source_id: str
    key: str
    line: BaseMapPolyline
    own_heights: bool


def _check_tolerance(value: float) -> None:
    low, high = TOLERANCE_RANGE_M
    if not (math.isfinite(value) and low <= value <= high):
        raise _refuse(ErrorCode.BAD_PARAMS, "from_line.tolerance", low=low, high=high, value=value)


def _own_heights(entry: Any, line: BaseMapPolyline) -> bool:
    mode = resolve_height_mode(entry.dataset.settings, list(entry.payloads.values()))
    return mode == "file" and bool(np.any(line.points[:, 2] != 0.0))


def named_line(project: ProjectState, source_id: str, key: str) -> HeldLine:
    """The line `key` of the base map `source_id`."""
    entry = handlers._basemap_entry(project, source_id)
    for record in entry.dataset.objects:
        if record.key == key:
            line = entry.payloads.get(record.id)
            if isinstance(line, BaseMapPolyline):
                return HeldLine(source_id, key, line, _own_heights(entry, line))
    raise _refuse(ErrorCode.NOT_FOUND, "from_line.unknown_line", line=key, name=entry.dataset.name)


def distance_to(points: np.ndarray, at: np.ndarray) -> float:
    """The plan distance from `at` to a polyline."""
    start, step = points[:-1, :2], np.diff(points[:, :2], axis=0)
    square = (step * step).sum(axis=1)
    share = ((at - start) * step).sum(axis=1) / np.where(square > 0.0, square, 1.0)
    foot = start + np.clip(share, 0.0, 1.0)[:, None] * step
    return float(np.hypot(*(foot - at).T).min())


def nearest_line(
    sources: list[tuple[str, frozenset[str], list[tuple[Any, object]]]], at: np.ndarray, radius: float
) -> tuple[str, Any] | None:
    """The source and record id of the shown line nearest `at` within `radius`, or None."""
    best: tuple[float, str, Any] | None = None
    for source_id, hidden, payloads in sources:
        for record_id, payload in payloads:
            if not isinstance(payload, BaseMapPolyline) or payload.layer in hidden:
                continue
            reach = radius if best is None else best[0]
            low, high = payload.points[:, :2].min(axis=0), payload.points[:, :2].max(axis=0)
            if np.any(low > at + reach) or np.any(high < at - reach):
                continue
            distance = distance_to(payload.points, at)
            if distance <= radius and (best is None or distance < best[0]):
                best = (distance, source_id, record_id)
    return None if best is None else (best[1], best[2])


def elements_of(made: LineDesign) -> tuple[wire.DxfLineElementDTO, ...]:
    return tuple(
        wire.DxfLineElementDTO(kind=item.kind, length_m=item.length, radius_m=item.radius)
        for item in made.reading.elements
    )


async def _end_heights(session: Session, project: ProjectState, held: HeldLine, reverse: bool):
    points = held.line.points
    if held.own_heights:
        ends = (float(points[0, 2]), float(points[-1, 2]))
    else:
        found = await handlers._ground_heights(
            session, project, [tuple(points[0, :2].tolist()), tuple(points[-1, :2].tolist())]
        )
        ends = (found[0], found[1])
    return ends[::-1] if reverse else ends


async def handle_dxf_line_at(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DxfLineAtParams)
    _check_tolerance(req.tolerance_m)
    if (req.source_id is None) != (req.key is None) or (req.key is None) == (req.e is None or req.n is None):
        raise _refuse(ErrorCode.BAD_PARAMS, "from_line.point_or_key")
    if req.source_id is not None and req.key is not None:
        held = named_line(project, req.source_id, req.key)
    else:
        at = np.array([req.e, req.n], dtype=np.float64)
        if not (np.isfinite(at).all() and 0.0 < req.radius_m <= RADIUS_MAX_M):
            raise _refuse(ErrorCode.BAD_PARAMS, "from_line.radius", limit=RADIUS_MAX_M)
        sources = [
            (source_id, frozenset(entry.dataset.settings.hidden_layers or ()), list(entry.payloads.items()))
            for source_id, entry in sorted(project.sources.items())
            if entry.dataset.kind == SourceKind.BASEMAP and entry.available and entry.shown
        ]
        found = await handlers._offload(session, nearest_line, sources, at, req.radius_m)
        entry = None if found is None else project.sources.get(found[0])
        key = None
        if found is not None and entry is not None:
            key = next((record.key for record in entry.dataset.objects if record.id == found[1]), None)
        if found is None or key is None:
            return msgspec.to_builtins(wire.DxfLineAtResult(found=False)), {}
        held = named_line(project, found[0], key)
    heights = await _end_heights(session, project, held, False)
    step = np.diff(held.line.points[:, :2], axis=0)
    common = {
        "found": True,
        "source_id": held.source_id,
        "key": held.key,
        "layer": held.line.layer,
        "length_m": float(np.hypot(*step.T).sum()),
    }

    def work() -> tuple[LineDesign, np.ndarray]:
        made = _made(held, "preview", held.line.layer, req.tolerance_m, False, 0.0, heights, None)
        alignment = made.evaluation.alignment
        stations = bake_stations(alignment, GHOST_SPACING_M, GHOST_TOLERANCE_M)
        axis = np.column_stack([alignment.horizontal.point(stations), alignment.vertical.elevation(stations)])
        return made, axis

    try:
        made, axis = await handlers._offload(session, work)
    except (Infeasible, ValueError) as exc:
        problem = _refusal_of(exc)
        result = wire.DxfLineAtResult(
            **common,
            problem=problem.key or "from_line.infeasible",
            problem_text=problem.message,
            problem_args=dict(problem.message_args) if problem.key else {"reason": problem.message},
        )
        return msgspec.to_builtins(result), {}
    result = wire.DxfLineAtResult(
        **common,
        elements=elements_of(made),
        pis=len(made.design.pis),
        deviation_m=made.deviation_m,
        points=tuple((float(e), float(n), float(h)) for e, n, h in axis),
    )
    return msgspec.to_builtins(result), {}


def _made(
    held: HeldLine,
    design_id: str,
    name: str,
    tolerance: float,
    reverse: bool,
    station_start: float,
    heights: tuple[float, float],
    template: Template | None,
) -> LineDesign:
    points = held.line.points[::-1] if reverse else held.line.points
    return design_from_line(
        id=design_id,
        name=name,
        mode=design_start._mode(template),
        points=points,
        tolerance=tolerance,
        end_heights=heights,
        station_start=station_start,
        **design_start._gauge(template),
    )


@dataclass(frozen=True, eq=False)
class FromLineRequest:
    """`design.from_line` with what its handler looked up: the line, the end heights and the template."""

    params: wire.DesignFromLineParams
    held: HeldLine
    heights: tuple[float, float]
    template: Template | None


@command(
    "design.from_line",
    wire.DesignFromLineParams,
    lambda req: f"Design from a drawn line on {req.held.line.layer}",
)
def _design_from_line(session: Session, project: ProjectState, req: FromLineRequest) -> CommandOutcome:
    params = req.params
    design_id = str(new_id())
    name = design_commands.design_name(params.name) if params.name.strip() else req.held.line.layer
    try:
        made = _made(
            req.held,
            design_id,
            name,
            params.tolerance_m,
            params.reverse,
            params.station_start,
            req.heights,
            req.template,
        )
    except (Infeasible, ValueError) as exc:
        raise _refusal_of(exc) from None
    stored = design_start._store_new(project, made.design)
    reply = wire.DesignFromLineResult(
        design_id=stored.design_id,
        revision=stored.revision,
        elements=elements_of(made),
        pis=len(made.design.pis),
        deviation_m=made.deviation_m,
    )
    return msgspec.to_builtins(reply), frozenset({(ENTITY, design_id)})


async def handle_design_from_line(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DesignFromLineParams)
    _check_tolerance(req.tolerance_m)
    if not math.isfinite(req.station_start):
        raise _refuse(ErrorCode.BAD_PARAMS, "from_line.station")
    held = named_line(project, req.source_id, req.key)
    template = design_start.template_for(project, req.template)
    heights = await _end_heights(session, project, held, req.reverse)
    request = FromLineRequest(req, held, heights, template)
    entry = commands.COMMANDS["design.from_line"]
    return commands.run(session, project, entry, request, params, handlers._snapshot), {}
