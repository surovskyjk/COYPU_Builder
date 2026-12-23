"""A street's carriageway: `alignment.paved_widths` (T-265, contract 1), what the 3D view draws a trolleybus
or road alignment as until its corridor is built. It changes nothing: no history entry and no revision.

A design of the active variant reads its sections (`paved_widths.paved_spans`), less the gaps its tram
crossings cut (`paved_widths.crossing_gaps`, T-270) and the stations its level crossings pave themselves
(`paved_widths.level_crossing_cuts`, T-280); an imported alignment reads its mode's section
(`paved_widths.import_spans`).
"""

from __future__ import annotations

from typing import Any

import msgspec

from coypu_kernel.messages import keyed
from coypu_protocol import messages_roads as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers, paved_widths
from coypu_server.design_commands import active_designs
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def handle_alignment_paved_widths(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.AlignmentPavedWidthsParams)
    design = active_designs(project).get(req.alignment_id)
    imported = project.alignments.get(req.alignment_id)
    gaps: tuple[paved_widths.CrossingGap, ...] = ()
    level: dict[tuple[str, ...], tuple[float, float]] = {}
    if design is not None:
        mode = design.design.mode
        spans = paved_widths.paved_spans(project, design)
        gaps = paved_widths.crossing_gaps(project, design, spans)
        level = paved_widths.level_crossing_cuts(project, design)
        flat = (0.0, 0.0, 0.0, 0.0)
        paved = tuple(paved_widths.CrossingGap(lo, hi, 0.0, 0.0, flat, (), ()) for lo, hi in level.values())
        spans = paved_widths.cut(spans, (*gaps, *paved))
    elif imported is not None:
        mode = imported.alignment.mode
        spans = paved_widths.import_spans(project, imported.alignment)
    else:
        raise refusal(
            ErrorCode.NOT_FOUND, keyed(MESSAGES, "alignment.paved_widths_unknown", alignment=req.alignment_id)
        )
    section = paved_widths.mode_section(project, mode) if mode in paved_widths.STREET_MODES else None
    result = wire.AlignmentPavedWidthsResult(
        alignment_id=req.alignment_id,
        mode=mode.value,
        spans=tuple(
            wire.PavedSpanDTO(span.station_from, span.station_to, span.left_m, span.right_m, span.source)
            for span in spans
        ),
        gaps=tuple(
            wire.PavedGapDTO(
                gap.station_from,
                gap.station_to,
                gap.left_m,
                gap.right_m,
                gap.rise_m,
                gap.junction_ids,
                gap.track_ids,
            )
            for gap in gaps
        ),
        mode_section=None if section is None else section.name,
        level_crossings=tuple(key for keys in level for key in keys),
    )
    return msgspec.to_builtins(result), {}
