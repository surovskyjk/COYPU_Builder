"""What a section region can aim at: `section.targets` (T-260, contract 3), the choices of the regions panel's
target picker. It changes nothing: no history entry and no revision.

The alignments are those of the active variant, imported and designed. The lines are the sources that hold
lines (`sections.source_lines`), so a GIS source of polygons only is not offered. The surfaces are the
terrain stack, each terrain source and each other design with sections, built or not.
"""

from __future__ import annotations

from typing import Any

import msgspec

from coypu_design.sections.evaluate import STACK
from coypu_kernel.messages import keyed
from coypu_model.sources import SourceKind
from coypu_protocol import messages_section_targets as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.design_commands import active_designs
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.sections import source_lines
from coypu_server.session import Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]
LINE_KINDS = (SourceKind.BASEMAP, SourceKind.WATER, SourceKind.VEGETATION, SourceKind.BUILDINGS)


def handle_section_targets(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.SectionTargetsParams)
    designs = active_designs(project)
    if req.design_id is not None and req.design_id not in designs:
        raise refusal(
            ErrorCode.NOT_FOUND, keyed(MESSAGES, "section.targets_unknown_design", design=req.design_id)
        )
    alignments = [
        wire.TargetChoiceDTO(
            id=alignment_id, name=entry.alignment.name or alignment_id, kind="alignment", has_level=True
        )
        for alignment_id, entry in sorted(project.alignments.items())
    ]
    alignments += [
        wire.TargetChoiceDTO(id=design_id, name=entry.design.name or design_id, kind="design", has_level=True)
        for design_id, entry in designs.items()
    ]
    lines = []
    surfaces = [wire.TargetChoiceDTO(id=STACK, name="", kind=STACK)]
    for source_id, entry in sorted(project.sources.items(), key=lambda item: item[1].dataset.name):
        kind = entry.dataset.kind
        if kind == SourceKind.TERRAIN:
            surfaces.append(wire.TargetChoiceDTO(id=source_id, name=entry.dataset.name, kind=str(kind)))
        elif kind in LINE_KINDS and entry.available:
            found, levelled = source_lines(entry)
            if found:
                lines.append(
                    wire.TargetChoiceDTO(
                        id=source_id, name=entry.dataset.name, kind=str(kind), has_level=levelled
                    )
                )
    for design_id, entry in designs.items():
        if design_id == req.design_id or not entry.section_regions:
            continue
        surfaces.append(
            wire.TargetChoiceDTO(
                id=design_id,
                name=entry.design.name or design_id,
                kind="design",
                built=design_id in project.corridors,
            )
        )
    result = wire.SectionTargetsResult(
        alignments=tuple(alignments), lines=tuple(lines), surfaces=tuple(surfaces)
    )
    return msgspec.to_builtins(result), {}
