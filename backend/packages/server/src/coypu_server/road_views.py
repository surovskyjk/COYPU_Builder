"""A street's carriageway: `alignment.paved_widths` (T-265, contract 1), what the 3D view draws a trolleybus
or road alignment as until its corridor is built. It changes nothing: no history entry and no revision.

A design of the active variant reads its sections (`paved_widths.paved_spans`); an imported alignment takes
its mode's default width (`paved_widths.import_spans`).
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
    if design is not None:
        mode = design.design.mode
        spans = paved_widths.paved_spans(project, design)
    elif imported is not None:
        alignment = imported.alignment
        mode = alignment.mode
        spans = paved_widths.import_spans(
            mode, float(alignment.horizontal.stations[0]), float(alignment.horizontal.station_end)
        )
    else:
        raise refusal(
            ErrorCode.NOT_FOUND, keyed(MESSAGES, "alignment.paved_widths_unknown", alignment=req.alignment_id)
        )
    result = wire.AlignmentPavedWidthsResult(
        alignment_id=req.alignment_id,
        mode=mode.value,
        spans=tuple(
            wire.PavedSpanDTO(span.station_from, span.station_to, span.left_m, span.right_m) for span in spans
        ),
    )
    return msgspec.to_builtins(result), {}
