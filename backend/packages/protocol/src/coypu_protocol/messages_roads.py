"""A street's carriageway (T-265): `alignment.paved_widths`, what the 3D view draws a road or trolleybus
design as until its corridor is built.

`ROAD_METHODS` joins the method table through `messages.FEATURE_METHODS`. A read: it changes no project and
sends no blob. This module imports `spec.py` only.

- `spans` cover the alignment's station range in order, each with the carriageway's reach left and right of
  the axis (the left is the side of positive LRS offsets). A design with sections reads its
  `carriageway_edge` points at the middle of each region; a stretch with no section, and an imported
  alignment, read those of the mode's section (`mode_section`: the project's own section of the mode, else
  the built-in example's), and only a side that section gives no edge takes the fixed width. Each span's
  `source` says which applied. A rail alignment has no spans.
- `gaps` (T-270) are where a placed tram street crossing takes the street as its second track: the spans
  leave out the footprint of the crossing's rails along the street, so no rail lies under the strip.
  Two crossings whose cuts lie closer than 1 m, such as those of a double track, share one gap. Each gap
  carries the carriageway's reach and the tram's rail head over the street's profile at its four corners, so
  the view draws it as a paved panel at the rail head.
- A whole level crossing (T-280) brings its own deck and ramps: the spans leave its stations out, and it has
  no gap, so nothing is drawn under the deck and its flangeways.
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
    source: str = "section"  # section | mode_section | fixed: its region's section, the mode's, fixed


class PavedGapDTO(msgspec.Struct, frozen=True):
    station_from: float  # absolute metres of the street, where its strip is cut for a tram crossing
    station_to: float
    left_m: float  # the carriageway's reach at the crossing
    right_m: float
    rise_m: tuple[float, float, float, float]  # the rail head over the street's profile: (from, left),
    # (from, right), (to, left), (to, right)
    junction_ids: tuple[str, ...] = ()  # the crossings the gap holds
    track_ids: tuple[str, ...] = ()  # their tram tracks


class AlignmentPavedWidthsResult(msgspec.Struct, frozen=True):
    alignment_id: str
    mode: str  # heavy_rail | light_rail_tram | trolleybus | road_service
    spans: tuple[PavedSpanDTO, ...] = ()  # none for a rail alignment; none inside a gap or a level crossing
    gaps: tuple[PavedGapDTO, ...] = ()  # the tram crossings' cuts, in station order
    mode_section: str | None = None  # the name of the mode's section, None when there is none
    # the generators whose stations the spans leave out, each with its two ramps: a change of one moves them
    level_crossings: tuple[str, ...] = ()


ROAD_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="alignment.paved_widths",
        summary=(
            "The carriageway of a trolleybus or road alignment along it: spans of stations, each with the "
            "carriageway's reach left and right of the axis, from its sections' `carriageway_edge` points, "
            "or the mode's section's where no section is assigned, and a fixed width only where that "
            "section has none; each span names its source. Where a tram street crossing takes the street, "
            "the spans leave a gap, with the tram's rail head there. A rail alignment has no spans. "
            "Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=AlignmentPavedWidthsParams,
        result=AlignmentPavedWidthsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
)
