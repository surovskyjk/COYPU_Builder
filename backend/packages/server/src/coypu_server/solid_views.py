"""`corridor.solids` (T-322): the volume of each solid of a design's current corridor between two stations.

A read of the held build, answered in a few milliseconds. It takes what the quantities take, the current
corridor and the junctions' ranges (`quantity_view`), so the solids of a region are its records; a corridor
that is out of date is not measured, and the reply says why."""

from __future__ import annotations

import math
from typing import Any

import msgspec

from coypu_design.quantities.solids import Measure, Solid, corridor_solids
from coypu_design.quantities.view import CorridorFact
from coypu_kernel.messages import keyed
from coypu_protocol import messages_solids as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import design_commands, handlers, quantity_view
from coypu_server import sections as corridor_sections
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.quantity_jobs import rules_dto
from coypu_server.session import Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _measure_dto(item: Measure) -> wire.SolidMeasureDTO:
    return wire.SolidMeasureDTO(basis=item.basis, volume_m3=item.volume, area_m2=item.area)


def _solid_dto(item: Solid) -> wire.CorridorSolidDTO:
    return wire.CorridorSolidDTO(
        kind=item.kind,
        code=item.code,
        name=item.name,
        title=item.title,
        material=item.material,
        measure=_measure_dto(item.measure),
        other=tuple(_measure_dto(other) for other in item.other),
        sleepers=item.sleepers,
    )


def handle_corridor_solids(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.CorridorSolidsParams)
    entry = design_commands.entry_of(project, req.design_id)
    rules = quantity_view.measure_rules(project)
    tracks = quantity_view.track_facts(project)
    build = corridor_sections.current(project, req.design_id)
    if build is None:
        empty = wire.CorridorSolidsResult(
            design_id=req.design_id,
            station_from=0.0 if req.station_from is None else req.station_from,
            station_to=0.0 if req.station_to is None else req.station_to,
            solids=(),
            rules=rules_dto(rules),
            reason=corridor_sections.corridor_reason(project, entry),
        )
        return msgspec.to_builtins(empty), {}
    sections = build.corridor.sections
    first, last = float(sections[0].station), float(sections[-1].station)
    lo = first if req.station_from is None else req.station_from
    hi = last if req.station_to is None else req.station_to
    given = [value for value in (lo, hi, req.station) if value is not None]
    if not all(math.isfinite(value) for value in given) or not lo < hi or lo >= last or hi <= first:
        raise refusal(
            ErrorCode.BAD_PARAMS,
            keyed(MESSAGES, "corridor.solids_range", start=lo, end=hi, first=first, last=last),
        )
    lo, hi = max(lo, first), min(hi, last)
    fact = CorridorFact(req.design_id, corridor_sections.corridor_design(project, entry), build.corridor)
    junctions = {track.entity_id: track.junctions for track in tracks}
    junctions[""] = junctions.get(req.design_id, ())
    mode = quantity_view._text(entry.design.mode)
    solids = corridor_solids(fact, mode, rules, lo, hi, req.station, junctions)
    reply = wire.CorridorSolidsResult(
        design_id=req.design_id,
        station_from=lo,
        station_to=hi,
        solids=tuple(_solid_dto(item) for item in solids),
        rules=rules_dto(rules),
    )
    return msgspec.to_builtins(reply), {}
