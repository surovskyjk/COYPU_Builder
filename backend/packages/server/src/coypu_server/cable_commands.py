"""The cable commands (T-282, ADR 0031): `cable.add_route`, `cable.set_route`, `cable.add`, `cable.set`,
`cable.connect` and `cable.delete`, each one history entry, and the follow every design command runs in
its own entry.

Routes and cables are design rows of the active variant (`cable_rows`). A command names the rows it touched
and the type texts it added to the project, so an undo restores them byte for byte. A cable stores no length
and no chainage of an object: `cable_views` works them out, so nothing here has to follow a moved object.

Follow (ADR 0022 §6): a design edit remaps the stations of every piece on the design through its span. A piece
whose design is deleted, or that no longer lies on it, is kept, and the checks report it.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any, Final

import msgspec

from coypu_design.cables.cable import CONNECT_MODES, SYSTEMS, Cable, Consumer, connections
from coypu_design.cables.path import ALONG, LEVELS, PIECE_KINDS, POINTS, Piece
from coypu_design.cables.route_type import resolve
from coypu_design.placement import follow
from coypu_document import cable_rows
from coypu_document.cable_rows import CABLE_KIND, CABLE_KINDS, ROUTE_KIND, CableRecord, RouteRecord
from coypu_document.design_tables import DesignRow, status_after_edit
from coypu_document.recorder import DEFINITION, ENTITY, RowKey
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError
from coypu_protocol import messages_cable as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.cable_scene import (
    ROLES,
    TypeEntry,
    cables_of,
    end_objects,
    is_object,
    network_of,
    refuse,
    routes_of,
    row_of,
    type_by_ref,
)
from coypu_server.commands import CommandOutcome, SpanChange, command
from coypu_server.message_keys import refusal
from coypu_server.placement_scene import alignment_of
from coypu_server.session import ProjectState, Session

NEW: Final = "new"
MAX_PIECES: Final = 1000
MAX_POINTS: Final = 10_000
MAX_CORES: Final = 1000
MAX_NAME: Final = 200
RANGE_EPS_M: Final = 1e-6
FAR_M: Final = 1e8


def _finite(name: str, value: float, low: float = -FAR_M) -> float:
    number = float(value)
    if not math.isfinite(number) or not low <= number <= FAR_M:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_number", name=name)
    return number


def _name(text: str, default: str = "") -> str:
    name = text.strip() or default
    if len(name) > MAX_NAME or any(ord(char) < 32 for char in name):
        raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_name", limit=MAX_NAME)
    return name


# --- the pieces -------------------------------------------------------------------------------------------


def _on_design(project: ProjectState, raw: wire.CablePieceDTO) -> None:
    """The design of a piece is one of the active variant, and holds the piece's stations."""
    entry = project.design_entry(raw.alignment_id)
    alignment = None
    if entry is not None and entry.variant_id == project.active_variant_id():
        alignment = alignment_of(project, raw.alignment_id)
    if alignment is None:
        raise refuse(ErrorCode.NOT_FOUND, "cable.no_track", id=raw.alignment_id)
    stations = (raw.s_from, raw.s_to) if raw.kind == ALONG else (raw.s_from,)
    for station in stations:
        if not alignment.station_start - RANGE_EPS_M <= station <= alignment.station_end + RANGE_EPS_M:
            raise refuse(
                ErrorCode.BAD_PARAMS,
                "cable.station_outside",
                station=station,
                start=alignment.station_start,
                end=alignment.station_end,
            )


def _piece(project: ProjectState, raw: wire.CablePieceDTO) -> tuple[Piece, TypeEntry]:
    if raw.kind not in PIECE_KINDS:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_piece", kind=raw.kind)
    entry = type_by_ref(project, raw.type)
    parameters = tuple(sorted((str(name), float(value)) for name, value in raw.parameters.items()))
    try:
        resolve(entry.type, dict(parameters))
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    if raw.kind == POINTS:
        if len(raw.points) > MAX_POINTS:
            raise refuse(ErrorCode.BAD_PARAMS, "cable.too_many_points", limit=MAX_POINTS)
        points = [(_finite("points", e), _finite("points", n)) for e, n in raw.points]
        points = [p for k, p in enumerate(points) if k == 0 or math.dist(p, points[k - 1]) > RANGE_EPS_M]
        if len(points) < 2:
            raise refuse(ErrorCode.BAD_PARAMS, "cable.too_short")
        return Piece(POINTS, entry.record.sha256, points=tuple(points), parameters=parameters), entry
    if raw.level not in LEVELS:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_level", level=raw.level)
    numbers = {
        name: _finite(name, getattr(raw, name))
        for name in ("s_from", "s_to", "offset", "y_from", "y_to", "surface_z")
    }
    _on_design(project, raw)
    ends = (raw.s_from, raw.s_to) if raw.kind == ALONG else (raw.y_from, raw.y_to)
    if abs(ends[1] - ends[0]) <= RANGE_EPS_M:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.too_short")
    piece = Piece(
        raw.kind,
        entry.record.sha256,
        alignment_id=raw.alignment_id,
        level=raw.level,
        parameters=parameters,
        **numbers,
    )
    return piece, entry


def _pieces(
    project: ProjectState, raw: tuple[wire.CablePieceDTO, ...]
) -> tuple[tuple[Piece, ...], set[RowKey]]:
    """The checked pieces of a route, and the definitions they add to the project."""
    if not raw or len(raw) > MAX_PIECES:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.piece_count", limit=MAX_PIECES)
    found = [_piece(project, piece) for piece in raw]
    keys: set[RowKey] = set()
    for _checked, entry in found:
        sha = entry.record.sha256
        if sha not in project.definitions:
            project.definitions[sha] = entry.record
            keys.add((DEFINITION, sha))
    return tuple(piece for piece, _entry in found), keys


# --- rows -------------------------------------------------------------------------------------------------


def _new_row(project: ProjectState, kind: str, data: str) -> DesignRow:
    row = DesignRow(
        id=str(new_id()),
        kind=kind,
        parent=None,
        data=data,
        variant_id=project.active_variant_id(),
        lineage=str(new_id()),
        status=NEW,
    )
    project.design[row.id] = row
    return row


def _put(project: ProjectState, row: DesignRow, data: str) -> set[RowKey]:
    if row.data == data:
        return set()
    project.design[row.id] = replace(row, data=data, status=status_after_edit(row.status))
    return {(ENTITY, row.id)}


def _id_result(project: ProjectState, row_id: str) -> dict[str, Any]:
    return msgspec.to_builtins(wire.CableIdResult(id=row_id, revision=project.revision))


def _ids_result(project: ProjectState, ids: Iterable[str]) -> dict[str, Any]:
    return msgspec.to_builtins(wire.CableIdsResult(ids=tuple(ids), revision=project.revision))


def _numbered(prefix: str, names: Iterable[str]) -> Any:
    """The next names `<prefix><number>`, after the highest one in use."""
    used = [
        int(name[len(prefix) :])
        for name in names
        if name.startswith(prefix) and name[len(prefix) :].isdecimal()
    ]
    number = max(used, default=0)
    while True:
        number += 1
        yield f"{prefix}{number}"


# --- the routes -------------------------------------------------------------------------------------------


@command("cable.add_route", wire.CableRouteAddParams, lambda req: "Add a cable route")
def _add_route(session: Session, project: ProjectState, req: wire.CableRouteAddParams) -> CommandOutcome:
    name = _name(req.name) or next(_numbered("R", (record.name for _row, record in routes_of(project))))
    pieces, keys = _pieces(project, req.pieces)
    record = RouteRecord(guid=str(new_id()), name=name, pieces=pieces)
    row = _new_row(project, ROUTE_KIND, cable_rows.route_text(record))
    return _id_result(project, row.id), frozenset({*keys, (ENTITY, row.id)})


@command("cable.set_route", wire.CableRouteSetParams, lambda req: "Change a cable route")
def _set_route(session: Session, project: ProjectState, req: wire.CableRouteSetParams) -> CommandOutcome:
    row = row_of(project, req.id, (ROUTE_KIND,))
    record = cable_rows.route_of(row.data)
    keys: set[RowKey] = set()
    if req.name is not None:
        record = replace(record, name=_name(req.name, record.name))
    if req.pieces is not None:
        pieces, keys = _pieces(project, req.pieces)
        record = replace(record, pieces=pieces)
    keys |= _put(project, row, cable_rows.route_text(record))
    return _id_result(project, row.id), frozenset(keys)


# --- the cables -------------------------------------------------------------------------------------------


def _cable(project: ProjectState, raw: wire.CableSpecDTO, name: str) -> Cable:
    row_of(project, raw.route_id, (ROUTE_KIND,))
    if raw.system not in SYSTEMS:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_system", system=raw.system)
    if not 1 <= raw.cores <= MAX_CORES:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_cores", limit=MAX_CORES)
    for end in (raw.from_id, raw.to_id):
        if end and not is_object(project, end):
            raise refuse(ErrorCode.NOT_FOUND, "cable.unknown_end", id=end)
    if raw.from_id and raw.from_id == raw.to_id:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.same_ends")
    return Cable(
        name=_name(raw.name, name),
        system=raw.system,
        route_id=raw.route_id,
        type=_name(raw.type),
        cores=raw.cores,
        from_id=raw.from_id,
        to_id=raw.to_id,
        from_m=None if raw.from_m is None else _finite("from_m", raw.from_m, 0.0),
        to_m=None if raw.to_m is None else _finite("to_m", raw.to_m, 0.0),
        slack_m=_finite("slack_m", raw.slack_m, 0.0),
        extra_pct=_finite("extra_pct", raw.extra_pct, 0.0),
        current_a=_finite("current_a", raw.current_a, 0.0),
    )


def _cable_names(project: ProjectState) -> list[str]:
    return [record.cable.name for _row, record in cables_of(project)]


@command("cable.add", wire.CableAddParams, lambda req: f"Add the cable {req.cable.name}".rstrip())
def _add_cable(session: Session, project: ProjectState, req: wire.CableAddParams) -> CommandOutcome:
    cable = _cable(project, req.cable, next(_numbered("W", _cable_names(project))))
    row = _new_row(project, CABLE_KIND, cable_rows.cable_text(CableRecord(str(new_id()), cable)))
    return _id_result(project, row.id), frozenset({(ENTITY, row.id)})


@command("cable.set", wire.CableSetParams, lambda req: "Change a cable")
def _set_cable(session: Session, project: ProjectState, req: wire.CableSetParams) -> CommandOutcome:
    row = row_of(project, req.id, (CABLE_KIND,))
    record = cable_rows.cable_of(row.data)
    updated = replace(record, cable=_cable(project, req.cable, record.cable.name))
    keys = _put(project, row, cable_rows.cable_text(updated))
    return _id_result(project, row.id), frozenset(keys)


def _chosen(project: ProjectState, req: wire.CableConnectParams, objects: Mapping[str, Any]) -> list[str]:
    """The objects of a connect rule: those named, and those of the role in the range."""
    found = list(dict.fromkeys(req.object_ids))
    for object_id in found:
        if object_id not in objects:
            raise refuse(ErrorCode.NOT_FOUND, "cable.unknown_end", id=object_id)
    if req.role:
        if req.role not in ROLES:
            raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_role", role=req.role)
        lo = -math.inf if req.s_from is None else _finite("s_from", req.s_from)
        hi = math.inf if req.s_to is None else _finite("s_to", req.s_to)
        for item in objects.values():
            if item.role != req.role or item.id in found:
                continue
            if req.alignment_id and item.alignment_id != req.alignment_id:
                continue
            bounded = req.s_from is not None or req.s_to is not None
            if bounded and (item.station is None or not lo <= item.station <= hi):
                continue
            found.append(item.id)
    return [object_id for object_id in found if object_id != req.cabinet_id]


@command("cable.connect", wire.CableConnectParams, lambda req: "Connect objects to a cabinet")
def _connect(session: Session, project: ProjectState, req: wire.CableConnectParams) -> CommandOutcome:
    """The rule of contract 3. The objects are taken in the order of their chainages on the route."""
    row_of(project, req.route_id, (ROUTE_KIND,))
    if req.mode not in CONNECT_MODES:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.bad_mode", mode=req.mode)
    objects = end_objects(project)
    if req.cabinet_id not in objects:
        raise refuse(ErrorCode.NOT_FOUND, "cable.unknown_end", id=req.cabinet_id)
    chosen = _chosen(project, req, objects)
    if not chosen:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.nothing_to_connect")
    path = network_of(project, None).paths.get(req.route_id)
    if path is None or not path.stretches:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.no_path")
    consumers = [
        Consumer(object_id, path.nearest(*objects[object_id].position[:2])[0]) for object_id in chosen
    ]
    held = [
        (record.cable.from_id, record.cable.to_id)
        for _row, record in cables_of(project)
        if record.cable.route_id == req.route_id and record.cable.system == req.system
    ]
    names = _numbered(_name(req.prefix, "W"), _cable_names(project))
    ids = []
    for from_id, to_id in connections(req.cabinet_id, consumers, held, req.mode):
        spec = wire.CableSpecDTO(
            route_id=req.route_id,
            system=req.system,
            type=req.type,
            cores=req.cores,
            from_id=from_id,
            to_id=to_id,
            slack_m=req.slack_m,
            extra_pct=req.extra_pct,
            current_a=req.current_a,
        )
        cable = _cable(project, spec, next(names))
        row = _new_row(project, CABLE_KIND, cable_rows.cable_text(CableRecord(str(new_id()), cable)))
        ids.append(row.id)
    return _ids_result(project, ids), frozenset((ENTITY, row_id) for row_id in ids)


@command("cable.delete", wire.CableDeleteParams, lambda req: "Delete cables")
def _delete(session: Session, project: ProjectState, req: wire.CableDeleteParams) -> CommandOutcome:
    if not req.ids:
        raise refuse(ErrorCode.BAD_PARAMS, "cable.nothing_to_delete")
    ids = [row_of(project, row_id, tuple(CABLE_KINDS)).id for row_id in dict.fromkeys(req.ids)]
    ids.extend(
        row.id for row, record in cables_of(project) if record.cable.route_id in ids and row.id not in ids
    )
    for row_id in ids:
        project.design.pop(row_id, None)
    return _ids_result(project, ids), frozenset((ENTITY, row_id) for row_id in ids)


# --- follow -----------------------------------------------------------------------------------------------


def follow_spans(project: ProjectState, spans: Iterable[SpanChange]) -> set[RowKey]:
    """Every cable route on an edited design, its pieces' stations remapped through the edit. Call it after
    the designs are stored."""
    changes = tuple(spans)
    keys: set[RowKey] = set()
    for change in changes:
        span = follow.Span(change.alignment_id, change.before, change.delta)
        for _id, row in sorted(project.design.items()):
            if row.kind != ROUTE_KIND:
                continue
            record = cable_rows.route_of(row.data)
            if all(piece.alignment_id != change.alignment_id for piece in record.pieces):
                continue
            pieces = tuple(
                replace(
                    piece,
                    s_from=follow.remap(piece.s_from, span),
                    s_to=follow.remap(piece.s_to, span) if piece.kind == ALONG else piece.s_to,
                )
                if piece.alignment_id == change.alignment_id
                else piece
                for piece in record.pieces
            )
            keys |= _put(project, row, cable_rows.route_text(replace(record, pieces=pieces)))
    return keys


def _command_handler(method: str) -> Any:
    """The feature map's handler of a command: the shared command path of `handlers.command_handler`."""

    def handle(session: Session, params: dict[str, Any] | None) -> Any:
        return handlers.command_handler(method)(session, params)

    return handle


handle_cable_add_route = _command_handler("cable.add_route")
handle_cable_set_route = _command_handler("cable.set_route")
handle_cable_add = _command_handler("cable.add")
handle_cable_set = _command_handler("cable.set")
handle_cable_connect = _command_handler("cable.connect")
handle_cable_delete = _command_handler("cable.delete")
