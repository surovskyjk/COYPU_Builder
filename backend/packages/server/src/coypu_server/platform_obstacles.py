"""What stands on the platforms of a rule already (T-292, F439), which their furniture keeps clear of: masts,
stairs, railings, signs, canopies' posts and furniture nobody placed by this rule.

`standing_on` measures every object of the variant near a platform, other than the running generator's own and
the platforms themselves, box by box in the platform's track frame. A box counts when it rises more than
`LOW_M` above the platform's surface within `HEAD_M` of it, so a tactile strip and a canopy's roof do not; or
when it goes through the surface, as a stair's flight, a ramp and a shaft's cover do. The boxes of one object
with less than an item's gap on both sides between them are one obstacle: nothing fits between two bars of a
railing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from coypu_design.checks.objects import BoxArrays, Projector
from coypu_design.systems.engine import Obstacle, PlatformRange
from coypu_design.systems.furniture import GAP_M
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import frames
from coypu_server import check_objects
from coypu_server.placement_scene import objects_of, poses
from coypu_server.session import ProjectState

LOW_M: Final = 0.05
HEAD_M: Final = 2.6
"""How far above the surface a box is in the way, as `rule_generators.STANDING_M` holds two items apart."""
THROUGH_M: Final = 0.1
REACH_M: Final = 30.0
"""How far from a platform an object's origin may lie and the object still reach onto it."""
Extent = tuple[float, float, float, float]


def standing_on(
    project: ProjectState,
    under: Sequence[PlatformRange],
    alignments: Mapping[str, Alignment],
    generator: str | None,
) -> tuple[Obstacle, ...]:
    """The obstacles on the platforms `under`, by platform and object id. `generator` is the one that runs."""
    others = [
        (row, record)
        for row, record in objects_of(project)
        if (generator is None or record.generator != generator)
        and not (record.slot or "").startswith(check_objects.PLATFORM_SLOT)
    ]
    if not others or not under:
        return ()
    world, ok = poses(project, [(record.placement, "level") for _row, record in others])
    origins = world[:, :2, 3]
    found: list[Obstacle] = []
    for item in under:
        axis = Projector(alignments[item.design])
        s = np.linspace(item.s_from, item.s_to, 2 + int((item.s_to - item.s_from) / REACH_M))
        along = frames(axis.alignment, np.clip(s, axis.start, axis.end)).origin[:, :2]
        near = np.linalg.norm(origins[:, None, :] - along[None, :, :], axis=2).min(axis=1) <= 1.5 * REACH_M
        rows = [others[i] for i in np.flatnonzero(ok & near)]
        for object_id, arrays in sorted(check_objects.boxes_of(project, rows).items()):
            parts = _on_platform(axis, item, arrays)
            found.extend(Obstacle(item.design, *extent, name=object_id) for extent in merged(parts))
    return tuple(found)


def _on_platform(axis: Projector, item: PlatformRange, arrays: BoxArrays) -> list[Extent]:
    """The extents `(s from, s to, y from, y to)` of the boxes that stand on a platform or go through its
    surface."""
    corners = arrays.corners()
    points = corners.reshape(-1, 3)
    s = axis.project(points[:, :2])[0]
    fr = frames(axis.alignment, s)
    rel = points - fr.origin
    y = (rel * fr.left).sum(axis=1).reshape(len(corners), -1)
    up = (rel * fr.up).sum(axis=1).reshape(len(corners), -1) - item.height
    s = s.reshape(len(corners), -1)
    low, high = up.min(axis=1), up.max(axis=1)
    across = item.side * y - item.edge
    rises = (high > LOW_M) & (low < HEAD_M)
    through = (high >= -LOW_M) & (low <= -THROUGH_M)
    keep = (
        (rises | through)
        & (across.max(axis=1) > 0.0)
        & (across.min(axis=1) < item.width)
        & (s.max(axis=1) > item.s_from)
        & (s.min(axis=1) < item.s_to)
    )
    columns = (s.min(axis=1), s.max(axis=1), y.min(axis=1), y.max(axis=1))
    return [tuple(float(column[i]) for column in columns) for i in np.flatnonzero(keep)]  # type: ignore[misc]


def merged(parts: Sequence[Extent]) -> list[Extent]:
    """The extents with those no more than two gaps apart, along and across, joined into one."""
    joined: list[Extent] = []
    for part in sorted(parts):
        own = part
        while True:
            touching = [other for other in joined if _close(own, other)]
            if not touching:
                break
            joined = [other for other in joined if other not in touching]
            every = np.array([own, *touching])
            low, high = every.min(axis=0), every.max(axis=0)
            own = (float(low[0]), float(high[1]), float(low[2]), float(high[3]))
        joined.append(own)
    return sorted(joined)


def _close(a: Extent, b: Extent) -> bool:
    gap = 2.0 * GAP_M
    return a[0] <= b[1] + gap and b[0] <= a[1] + gap and a[2] <= b[3] + gap and b[2] <= a[3] + gap
