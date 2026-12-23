"""The safe strip along a platform's edge (T-304): an object that stands on a platform keeps
`platform.safe_strip.min` from the edge. The limit is `optional`, and the check runs in the full run only.

What stands on a platform (`platforms.on_platform`) is not beside the track, so the free space of
`checks.free_space` leaves it out and this check holds it instead. The distance is measured in the track frame
from the edge the platform turns to the track, over what the object has up to `free_space.height` above the
rail (`HEAD_M` above the platform when the pack gives none). What rises no more than `FLAT_M` above the
surface, such as a tactile strip, belongs there. A run of stations nearer than the limit is one issue, valued
at the least distance.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

import numpy as np

from coypu_design.checks.clearance import _cuts, _runs, band_speed
from coypu_design.checks.free_space import HEIGHT, _measured
from coypu_design.checks.issues import Issue
from coypu_design.checks.objects import Planes
from coypu_design.checks.platforms import on_platform
from coypu_design.checks.registry import Check, Context, register
from coypu_kernel.lrs import frames

FAMILY: Final = "clearance"
CHECK: Final = "platform.safe_strip"
SAFE_STRIP: Final = "platform.safe_strip.min"
HEAD_M: Final = 2.5
FLAT_M: Final = 0.05
TOLERANCE_M: Final = 5e-4


def _strip(ctx: Context, design_id: str) -> Iterator[Issue]:
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    limit = ctx.given(SAFE_STRIP, mode, speed)
    ev = ctx.view.evaluation(design_id)
    if limit is None or ev is None:
        return
    found = [(obj, edge) for obj, edge in on_platform(ctx, design_id).values() if edge is not None]
    if not found:
        return
    rule = ctx.rule(SAFE_STRIP, mode, speed)
    items = [obj for obj, _edge in found]
    cuts = _cuts(ctx, design_id, items)
    planes = Planes.of_frames(frames(ev.alignment, cuts.stations))
    offset, floor = np.zeros(len(cuts.stations)), np.zeros(len(cuts.stations))
    for k, (_obj, edge) in enumerate(found):
        own = slice(int(cuts.starts[k]), int(cuts.starts[k + 1]))
        offset[own] = np.interp(cuts.stations[own], edge.stations, edge.offset)
        floor[own] = np.interp(cuts.stations[own], edge.stations, edge.height)
    if len(offset) == 0:
        return
    top = ctx.given(HEIGHT, mode, speed) or float(floor.max()) + HEAD_M
    distance, reach = _measured(ctx, items, cuts, planes, float(offset.max()) + limit, top)
    distance -= offset
    for k in range(len(items)):
        own = slice(int(cuts.starts[k]), int(cuts.starts[k + 1]))
        if own.stop > own.start and (reach[own] - floor[own]).max() <= FLAT_M:
            distance[own] = np.inf
    near = int(np.argmin(distance))
    shown = distance[near] if distance[near] <= limit else None  # beyond it, not measured
    ctx.measured(
        CHECK, rule, shown, limit, least=True, unit="m", design=design_id, s_from=cuts.stations[near]
    )
    for first, last in _runs(distance < limit - TOLERANCE_M, cuts.owner):
        worst = first + int(np.argmin(distance[first : last + 1]))
        obj = items[int(cuts.owner[first])]
        yield Issue.make(
            CHECK,
            FAMILY,
            objects=(obj.id, design_id),
            s_from=float(cuts.stations[first]),
            s_to=float(cuts.stations[last]),
            value=float(distance[worst]),
            limit=limit,
            unit="m",
            args={"design": design_id, "object": obj.id, "at": float(cuts.stations[worst])},
            rule=rule,
        )


STRIP = register(
    Check(
        CHECK, FAMILY, frozenset({"alignment_design", "object"}), (SAFE_STRIP,), False, _strip, optional=True
    )
)
