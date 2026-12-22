"""Platforms by rule (T-197 contract item 4): one `platform_section` swept along a track's station range.

The section's edge lies `edge_offset_m` from the track centre on the rule's side, `height_above_rail_m` above
the top of rail, both measured in the track plane, so with cant the edge rolls with the track: at a station it
is `origin + y·left + z·up` of the track frame (`lrs.frames`), where `left` and `up` are the canted axes. On a
curve the offset is perpendicular to the track. The section is anchored on the track (an `LrsAnchor`), so it
follows an edit of its design (T-191). On the left its anchor is the range's first station, facing along the
track; on the right it is the last station, turned by π, so the section's local +y always points away from the
track. Its parameters are its `length` (the range's length) and its `width`. Slot key: `platform@<design>`.

**Its own height and edge (T-261).** The rule's parameters `height_above_rail` and `edge_offset`, declared in
the file or set by the generator, take the place of the pack's two limits, so platforms of different heights
stand in one project; a rule that gives neither reads the pack. The section may be an assembly (a slab and a
canopy): it is placed as one object, and takes `length` and `width`, and `height_above_rail` and
`edge_offset` when its definition declares them.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

import numpy as np

from coypu_design.systems import layout
from coypu_design.systems.engine import LEFT, Context, ObjectSpec, RuleRun, check_tracks, slot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_model.anchor import LrsAnchor

ROLE: Final = "section"
TOLERANCE_M: Final = 1e-9


def run(context: Context) -> RuleRun:
    check_tracks(context, single_per_design=True)
    spec = context.inputs.spec
    edge = context.parameters.get("edge_offset", context.limits.get(layout.EDGE_OFFSET, 0.0))
    height = context.parameters.get("height_above_rail", context.limits.get(layout.HEIGHT_ABOVE_RAIL, 0.0))
    width = context.parameters["width"]
    extra = context.passed(ROLE, {"height_above_rail": height, "edge_offset": edge})
    slots: dict[str, ObjectSpec] = {}
    for track in spec.tracks:
        length = track.s_to - track.s_from
        if spec.side == LEFT:
            anchor = LrsAnchor(track.design, track.s_from, edge, height, 0.0)
        else:
            anchor = LrsAnchor(track.design, track.s_to, -edge, height, math.pi)
        parameters = tuple(sorted({"length": length, "width": width, **dict(extra)}.items()))
        slots[slot("platform", track.design)] = ObjectSpec(
            ROLE, context.rule.places[ROLE], anchor, parameters
        )
    return RuleRun(slots)


def extent(anchor: LrsAnchor, length: float) -> tuple[float, float]:
    """The station range a section covers: from its anchor along the track, or back from it when turned."""
    if math.cos(anchor.heading_offset) >= 0.0:
        return anchor.s, anchor.s + length
    return anchor.s - length, anchor.s


def edge(alignment: Alignment, anchor: LrsAnchor, length: float, stations: Sequence[float]) -> np.ndarray:
    """The section's edge (n, 3) at `stations` in project coordinates: `y` across and `z` up in the canted
    track plane at each station. A station outside the section is refused."""
    low, high = extent(anchor, length)
    s = np.asarray(stations, dtype=np.float64)
    if s.size and (s.min() < low - TOLERANCE_M or s.max() > high + TOLERANCE_M):
        raise ValueError("a station lies outside the platform section")
    fr = frames(alignment, s)
    return fr.origin + anchor.y * fr.left + anchor.z * fr.up
