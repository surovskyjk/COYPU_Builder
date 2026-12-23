"""`design.set_track_use` (T-285, ADR 0021): a design's track category and the ranges of it that lie in a
station, set together as one undoable command.

They are kept in the design's row beside the design, as its line speed is, so its geometry and its content
key do not change. The ranges move with an edit as the section regions do (`design_commands.follow_ranges`).
"""

from __future__ import annotations

import math
from typing import Any, Final

import msgspec

from coypu_design.rules import CATEGORIES
from coypu_document.recorder import ENTITY
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import design_commands, handlers, junction_core, placement_commands
from coypu_server.commands import CommandOutcome, command
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

MAX_RANGES: Final = 64
END_TOL_M: Final = 1e-3


def ranges_of(
    values: tuple[tuple[float, float], ...], start: float, end: float
) -> tuple[tuple[float, float], ...]:
    """The ranges in station order, held to the design `[start, end]`, those that meet joined. Raises a keyed
    `MessageError` for a range that does not run upwards or leaves the design by more than a millimetre."""
    if len(values) > MAX_RANGES:
        raise keyed(MESSAGES, "design.station_ranges_max", limit=MAX_RANGES, count=len(values))
    found: list[tuple[float, float]] = []
    for a, b in sorted(values):
        inside = start - END_TOL_M <= a < b <= end + END_TOL_M
        if not (math.isfinite(a) and math.isfinite(b) and inside):
            raise keyed(MESSAGES, "design.station_range", start=start, end=end, station_from=a, station_to=b)
        low, high = max(a, start), min(b, end)
        if found and low <= found[-1][1]:
            found[-1] = (found[-1][0], max(found[-1][1], high))
        else:
            found.append((low, high))
    return tuple(found)


@command("design.set_track_use", wire.DesignSetTrackUseParams, lambda req: "Set the track category")
def _design_set_track_use(
    session: Session, project: ProjectState, req: wire.DesignSetTrackUseParams
) -> CommandOutcome:
    entry = design_commands.entry_of(project, req.design_id)
    alignment = junction_core.evaluation(project, entry).alignment
    try:
        if req.category is not None and req.category not in CATEGORIES:
            raise keyed(
                MESSAGES,
                "design.category_unknown",
                category=req.category,
                categories=", ".join(CATEGORIES),
            )
        ranges = ranges_of(req.station_ranges, alignment.station_start, alignment.station_end)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from None
    reply = msgspec.to_builtins(
        wire.DesignSetTrackUseResult(
            design_id=req.design_id,
            revision=project.revision,
            category=req.category,
            station_ranges=ranges,
        )
    )
    if (req.category, ranges) == (entry.category, entry.station_ranges):
        return reply, frozenset()
    design_commands.store_entry(
        project, entry, entry.design, entry.status, category=req.category, station_ranges=ranges
    )
    keys = {(ENTITY, req.design_id)}
    if ranges != entry.station_ranges:  # T-304: the free space beside the track is wider in a station
        rules = placement_commands.rule_generators()
        keys |= rules.rerun_signs(project, (req.design_id,), rules.BESIDE_KINDS)
    return reply, frozenset(keys)


def handle_set_track_use(session: Session, params: dict[str, Any] | None) -> Any:
    return handlers.command_handler("design.set_track_use")(session, params)
