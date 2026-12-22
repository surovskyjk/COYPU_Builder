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
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from typing import Final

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


def hatched(items: tuple[Path | Image, ...], style: DrawingStyle) -> tuple[Path | Image, ...]:
    """The model items with the hatch `hatch_by` gives every closed path without a fill."""
    if not style.hatch_by:
        return items
    out: list[Path | Image] = []
    for item in items:
        pattern = hatch_of(item, style) if isinstance(item, Path) else None
        if pattern is None:
            out.append(item)
        else:
            out.append(replace(item, fill=Fill("hatch", pattern.pen.colour, pattern)))
    return tuple(out)
