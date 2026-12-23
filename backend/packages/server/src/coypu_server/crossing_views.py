"""Level crossings' reads (T-280): `crossing.candidates`, where the active variant's roads cross its tracks,
and `crossing.sight`, the sight triangles of a level-crossing generator. Neither changes the project."""

from __future__ import annotations

import math
from typing import Any

import msgspec
import numpy as np

from coypu_design.systems import RuleSpec, layout
from coypu_design.systems.crossing_sight import Ground, intersections, sights
from coypu_design.systems.engine import Context, limits_of
from coypu_design.systems.layout import RuleError
from coypu_design.systems.level_crossing import DEFAULTS, Crossed, crossed
from coypu_kernel.crs import to_local, vector_to_godot
from coypu_protocol import messages_crossings as wire
from coypu_server import handlers, paved_widths, placement_commands, placement_scene, rule_generators
from coypu_server.design_commands import active_designs
from coypu_server.placement_views import base_of
from coypu_server.session import DesignEntry, ProjectState, Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]

TOGETHER_M = 15.0
"""Tracks whose crossings lie this close along the road are one level crossing."""
WINDOW_M = 10.0
"""A candidate's track range reaches this far either side of the crossing."""
MIN_SINE = 0.17
"""A road that meets a track at less than about 10 degrees runs along it: no level crossing."""


def handle_crossing_candidates(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    handlers._convert(params, wire.CrossingCandidatesParams)
    return msgspec.to_builtins(wire.CrossingCandidatesResult(candidates(project))), {}


def _position(project: ProjectState, enh: np.ndarray) -> tuple[float, float, float]:
    x, y, z = vector_to_godot(to_local(np.asarray(enh)[None, :], base_of(project)), np.float64)[0].tolist()
    return x, y, z


def candidates(project: ProjectState) -> tuple[wire.CrossingCandidateDTO, ...]:
    entries = active_designs(project)
    lines = {design_id: placement_scene.alignment_of(project, design_id) for design_id in entries}
    rails = [key for key, entry in entries.items() if entry.design.mode.value in layout.RAIL_MODES]
    held = _held(project)
    out: list[wire.CrossingCandidateDTO] = []
    for road_id, entry in entries.items():
        road = lines[road_id]
        if entry.design.mode.value not in layout.ROAD_MODES or road is None:
            continue
        found: list[tuple[str, Crossed]] = []
        for rail_id in rails:
            rail = lines[rail_id]
            if rail is None:
                continue
            for s in intersections(rail, road):
                at = crossed(rail, road, rail_id, s)
                if abs(at.sine) >= MIN_SINE:
                    found.append((entries[rail_id].design.mode.value, at))
        found.sort(key=lambda item: (item[0], item[1].s_road, item[1].design))
        spans = paved_widths.paved_spans(project, entry)
        groups: list[list[tuple[str, Crossed]]] = []
        for item in found:
            last = groups[-1][-1] if groups else None
            if (
                last is not None
                and last[0] == item[0]
                and item[1].s_road - last[1].s_road <= TOGETHER_M
                and all(item[1].design != other.design for _mode, other in groups[-1])
            ):
                groups[-1].append(item)
            else:
                groups.append([item])
        made = [_candidate(project, entries, entry, group, spans, held) for group in groups]
        out.extend(sorted(made, key=lambda item: item.tracks[0].road_station))
    return tuple(out)


def _held(project: ProjectState) -> list[tuple[str, RuleSpec]]:
    """The crossing generators of the active variant, with their inputs."""
    return [
        (row.id, record.spec)
        for row, record in placement_scene.generators_of(project)
        if isinstance(record.spec, RuleSpec) and record.spec.road is not None
    ]


def _candidate(
    project: ProjectState,
    entries: dict[str, DesignEntry],
    road: DesignEntry,
    group: list[tuple[str, Crossed]],
    spans: tuple[paved_widths.PavedSpan, ...],
    held: list[tuple[str, RuleSpec]],
) -> wire.CrossingCandidateDTO:
    tracks = [track for _mode, track in group]
    points = [track.rail.horizontal.point(np.array([track.s_rail]))[0, :2] for track in tracks]
    heights = [float(track.rail.vertical.elevation(np.array([track.s_rail]))[0]) for track in tracks]
    middle = np.array([*np.mean(points, axis=0), max(heights)])
    left, right = paved_widths._reach_at(spans, tracks[0].s_road)
    road_id = road.row.id
    return wire.CrossingCandidateDTO(
        road_id=road_id,
        road_name=road.design.name,
        mode=group[0][0],
        position=_position(project, middle),
        tracks=tuple(
            wire.CrossingTrackDTO(
                design_id=track.design,
                name=entries[track.design].design.name,
                station=track.s_rail,
                road_station=track.s_road,
                angle_deg=math.degrees(math.asin(min(abs(track.sine), 1.0))),
                s_from=max(track.rail.station_start, math.floor(track.s_rail - WINDOW_M)),
                s_to=min(track.rail.station_end, math.ceil(track.s_rail + WINDOW_M)),
            )
            for track in tracks
        ),
        road_width=left + right,
        generator_id=next((key for key, spec in held if _covers(spec, road_id, tracks)), None),
    )


def _covers(spec: RuleSpec, road_id: str, tracks: list[Crossed]) -> bool:
    return spec.road == road_id and any(
        item.design == track.design and item.s_from <= track.s_rail <= item.s_to
        for item in spec.tracks
        for track in tracks
    )


async def handle_crossing_sight(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.CrossingSightParams)
    row, record = placement_commands.generator_row(project, req.generator_id)
    ground: Ground | None = None
    if handlers._terrain_snapshot(project):
        stack = (await handlers._ensure_terrain(session, project)).stack
        if stack is not None and stack.surfaces:

            def ground(e: np.ndarray, n: np.ndarray) -> np.ndarray:
                return stack.heights_and_source(e, n, bare_ground=True)[0]

    return await handlers._offload(session, sight_work, project, row.id, record, ground)


def sight_work(project: ProjectState, generator_id: str, record: Any, ground: Ground | None) -> HandlerResult:
    spec = record.spec
    if not isinstance(spec, RuleSpec):
        raise rule_generators.refusal(RuleError(layout.INPUTS, "the generator is not a level crossing"))
    entry = rule_generators.effective(rule_generators.rule_entry(project, record.ref), spec)
    rule = entry.layout
    if rule.kind != layout.CROSSING:
        raise rule_generators.refusal(RuleError(layout.INPUTS, "the generator is not a level crossing"))
    inputs = rule_generators.inputs_of(project, rule, spec, dict(record.parameters), active_only=True)
    speeds = {
        track.design: float(found.line_speed_kmh)
        for track in spec.tracks
        if (found := project.design_entry(track.design)) is not None and found.line_speed_kmh
    }
    try:
        values = rule.values(inputs.parameters)
        context = Context(rule, inputs, limits_of(rule, inputs.limits, values), values)
        looks = sights(context, speeds, ground)
    except RuleError as exc:
        raise rule_generators.refusal(exc) from None
    result = wire.CrossingSightResult(
        generator_id=generator_id,
        clear_time_s=float(values.get("clear_time", DEFAULTS["clear_time"])),
        terrain=ground is not None,
        sights=tuple(
            wire.SightDTO(
                approach=look.approach,
                design_id=look.design,
                direction=look.direction,
                speed_kmh=speeds[look.design],
                needed_m=look.needed_m,
                length_m=look.length_m,
                seen_m=look.seen_m,
                outline=tuple(_position(project, point) for point in look.outline),
                hidden=tuple(bool(item) for item in look.hidden),
            )
            for look in looks
        ),
        no_speed=tuple(track.design for track in spec.tracks if track.design not in speeds),
    )
    return msgspec.to_builtins(result), {}
