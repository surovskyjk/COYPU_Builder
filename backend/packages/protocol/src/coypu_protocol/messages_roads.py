"""A street's carriageway (T-265): `alignment.paved_widths`, what the 3D view draws a road or trolleybus
design as until its corridor is built.

`ROAD_METHODS` joins the method table through `messages.FEATURE_METHODS`. A read: it changes no project and
sends no blob. This module imports `spec.py` only.

- `spans` cover the alignment's station range in order, each with the carriageway's reach left and right of
  the axis (the left is the side of positive LRS offsets). A design with sections reads its
  `carriageway_edge` points at the middle of each region; a stretch with no section, and an imported
  alignment, take the mode's default width. A rail alignment has no spans.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class AlignmentPavedWidthsParams(msgspec.Struct, frozen=True):
    alignment_id: str  # a design of the active variant or an imported alignment


class PavedSpanDTO(msgspec.Struct, frozen=True):
    station_from: float  # absolute metres
    station_to: float
    left_m: float  # from the axis to the carriageway's left edge
    right_m: float


class AlignmentPavedWidthsResult(msgspec.Struct, frozen=True):
    alignment_id: str
    mode: str  # heavy_rail | light_rail_tram | trolleybus | road_service
    spans: tuple[PavedSpanDTO, ...] = ()  # none for a rail alignment


ROAD_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="alignment.paved_widths",
        summary=(
            "The carriageway of a trolleybus or road alignment along it: spans of stations, each with the "
            "carriageway's reach left and right of the axis, from its sections' `carriageway_edge` points, "
            "or the mode's default width where no section is assigned. A rail alignment has no spans. "
            "Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AlignmentPavedWidthsParams,
        result=AlignmentPavedWidthsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
)
