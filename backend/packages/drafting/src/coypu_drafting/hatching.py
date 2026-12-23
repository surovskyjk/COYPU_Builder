"""Hatches by content (T-258, contract 3): the style's `hatch_by` map applied to a viewport's closed paths.

`hatch_by` maps a layer, a link code or an area code to a hatch of the style. The composer applies it in one
step beside the status pens (`compose._styled`), to every closed path of three points or more that has no
fill of its own (a view's own fills, cut and fill, stay). A path's names are tried in turn:
- its layer (`structure.deck`, `xsec.area.ballast`);
- the layer its key names, the part before the first `:` (`xsec.area.ballast_2` for a path on `xsec.area`);
- the last dotted part of that name (`ballast_2`), then that part without a trailing `_<n>` (`ballast`), so
  the second track's areas of a double-track section take the first track's hatch.
The first name in the map gives the hatch. A name the map holds whose hatch the style lacks never reaches
here: the loader refuses it (`drawing_style.hatch_unknown`).

**Thin parts are filled solid** (T-269), as drawings show thin sections: a path the map hatches whose
thickness on paper is under the style's `solid_fill_below_mm` is filled solid in its pen's colour (its own
pen, else its layer's) instead. Its thickness is the narrower side of the rectangle with the path's area and
perimeter (`thickness_m`): a wall's band, straight or curved, is its width, and a square its side. The paper
millimetres are the model metres times 1000 over the viewport's scale, so a 0.2 m wall is 0.4 mm at 1:500,
filled solid under a 1 mm limit, and 4 mm at 1:50, hatched. A layer with `solid_fill: false` keeps the hatch
of its thin parts (T-284); the layer is the path's own or the one its key names.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import Final

import numpy as np

from coypu_drafting.definitions import DrawingStyle
from coypu_drafting.model import Fill, HatchPattern, Image, Path

_NUMBERED: Final = re.compile(r"^(.+)_\d+$")


def _names(item: Path) -> Iterator[str]:
    yield item.layer
    named = item.key.split(":", 1)[0] if item.key else item.layer
    if named != item.layer:
        yield named
    for name in dict.fromkeys((named, item.layer)):
        last = name.rsplit(".", 1)[-1]
        yield last
        numbered = _NUMBERED.match(last)
        if numbered is not None:
            yield numbered.group(1)


def hatch_of(item: Path, style: DrawingStyle) -> HatchPattern | None:
    """The hatch `hatch_by` gives a closed path, or None."""
    if not style.hatch_by or not item.closed or item.fill is not None or len(item.points) < 3:
        return None
    for name in _names(item):
        found = style.hatch_by.get(name)
        if found is not None:
            return style.hatches[found]
    return None


def thickness_m(points: np.ndarray, holes: Sequence[np.ndarray] = ()) -> float:
    """The thickness of a closed path in its own units: the narrower side of the rectangle that has its area
    and its perimeter, or a quarter of the perimeter where no rectangle has both (a round shape). `holes`
    are taken from the area and added to the perimeter: a ring's thickness is its wall's."""
    area = perimeter = 0.0
    for index, points_of in enumerate((points, *holes)):
        ring = np.asarray(points_of, dtype=np.float64)
        following = np.roll(ring, -1, axis=0)
        inside = 0.5 * abs(float(np.sum(ring[:, 0] * following[:, 1] - following[:, 0] * ring[:, 1])))
        area += inside if index == 0 else -inside
        perimeter += float(np.sum(np.hypot(*(following - ring).T)))
    half = 0.5 * perimeter
    return 0.5 * (half - math.sqrt(max(half * half - 4.0 * area, 0.0)))


def solid_of(item: Path, pattern: HatchPattern, style: DrawingStyle) -> Fill:
    """The solid fill of a thin path: its pen's colour, else its layer's, else its hatch's."""
    if item.pen is not None:
        return Fill("solid", item.pen.colour)
    if style.has_layer(item.layer):
        return Fill("solid", style.layer(item.layer).pen.colour)
    return Fill("solid", pattern.pen.colour)


def _keeps_hatch(item: Path, style: DrawingStyle) -> bool:
    """Whether the path's layer, or the layer its key names, has the solid fill switched off (T-284)."""
    named = item.key.split(":", 1)[0] if item.key else item.layer
    return item.layer in style.unfilled_layers or named in style.unfilled_layers


def hatched(
    items: tuple[Path | Image, ...], style: DrawingStyle, scale_n: float | None = None
) -> tuple[Path | Image, ...]:
    """The model items with the hatch `hatch_by` gives every closed path without a fill; at a viewport's
    `scale_n`, a path thinner than the style's `solid_fill_below_mm` on paper filled solid instead."""
    if not style.hatch_by:
        return items
    limit_m = style.solid_fill_below_mm * scale_n / 1000.0 if scale_n else 0.0
    out: list[Path | Image] = []
    for item in items:
        pattern = hatch_of(item, style) if isinstance(item, Path) else None
        if pattern is None:
            out.append(item)
        elif (
            limit_m > 0.0 and thickness_m(item.points, item.holes) < limit_m and not _keeps_hatch(item, style)
        ):
            out.append(replace(item, fill=solid_of(item, pattern, style)))
        else:
            out.append(replace(item, fill=Fill("hatch", pattern.pen.colour, pattern)))
    return tuple(out)


def is_solid_part(item: Path, style: DrawingStyle) -> bool:
    """Whether a path is a part the map hatches that is filled solid: a thin part (`hatched`)."""
    if item.fill is None or item.fill.kind != "solid":
        return False
    return hatch_of(replace(item, fill=None), style) is not None
