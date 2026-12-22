"""What a section region can aim at (T-260, ADR 0018 §9): `section.targets`, the choices of the regions
panel's target picker.

`SECTION_TARGET_METHODS` joins the method table through `messages.FEATURE_METHODS`. A read: it changes no
project and sends no blob. This module imports `spec.py` only.

- `alignments`: every alignment of the active variant, imported or designed; a role or a point target may
  name any of them. Each has a profile, so `has_level` is true.
- `lines`: every source with lines: a DXF base map (`kind` "basemap"; `has_level` when its heights are the
  file's own) and a GIS source with line features (`kind` its source kind; no level).
- `surfaces`: what a region's daylight can run to: the terrain stack (id "stack"), each terrain source, and
  each other design with sections (`built` says whether its corridor is built, so its surface has data).
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class SectionTargetsParams(msgspec.Struct, frozen=True):
    design_id: str | None = None  # the design whose regions choose: it is left out of its own surfaces


class TargetChoiceDTO(msgspec.Struct, frozen=True):
    id: str
    name: str
    kind: str  # "alignment" | "design" | "basemap" | a GIS source kind | "stack" | "terrain"
    has_level: bool = False  # a line or an alignment a level target can read
    built: bool = True  # a design surface: whether its corridor is built


class SectionTargetsResult(msgspec.Struct, frozen=True):
    alignments: tuple[TargetChoiceDTO, ...]
    lines: tuple[TargetChoiceDTO, ...]
    surfaces: tuple[TargetChoiceDTO, ...]


SECTION_TARGET_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="section.targets",
        summary=(
            "What a section region can aim at, each by name: the alignments a role or a point target may be "
            "bound to, the sources with lines a point target may follow (a DXF base map, a GIS source with "
            "line features), and the surfaces its daylight may run to: the terrain stack, a terrain source, "
            "or another design's finished surface."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=SectionTargetsParams,
        result=SectionTargetsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
)
