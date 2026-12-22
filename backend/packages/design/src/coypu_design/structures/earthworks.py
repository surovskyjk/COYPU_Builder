"""How each kind of structure changes the corridor sweep (T-195, contract 3).

- **A bridge** removes the earthworks over `[s_from + abutment, s_to - abutment]`: the abutments keep theirs.
- **A tunnel** removes them over its range minus its portals.
- **A culvert** leaves the earthworks as they are; it reports its own length (`layout`).
- **A wall** replaces the slope on its side by a vertical face over its whole range. A noise wall (T-257)
  retains nothing: it leaves the earthworks as they are.

The sweep reads the result as `Clearance`s (`coypu_design.sections.evaluate`): a section strictly inside a
cleared range has no earthworks and is flagged `structure` (32), and volumes leave it out as they leave a
section with no ground out; a walled side's daylight is its start point on the ground, and its volume is the
walled section's.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from coypu_design.sections.evaluate import CLEAR, WALL, Clearance
from coypu_design.structures.family import StructureError, StructureFamily
from coypu_design.structures.schema import BRIDGE, NOISE, TUNNEL
from coypu_design.structures.schema import WALL as WALL_KIND

STATION_RANGE = "structure.station_range"
TOO_SHORT = "structure.too_short"


def check_range(
    family: StructureFamily, params: Mapping[str, float], s_from: float, s_to: float, start: float, end: float
) -> None:
    """A range a structure of this family can take on a track from `start` to `end`: finite, in order, on the
    track, and longer than its abutments or portals together."""
    if not (math.isfinite(s_from) and math.isfinite(s_to) and s_from < s_to):
        raise StructureError(
            STATION_RANGE, "a structure's range must start before it ends", s_from=s_from, s_to=s_to
        )
    if s_from < start or s_to > end:
        raise StructureError(
            STATION_RANGE,
            f"the range must lie on the track, from {start:.3f} to {end:.3f} m",
            start=start,
            end=end,
        )
    ends = _ends(family, params)
    if ends > 0.0 and not s_to - s_from > 2.0 * ends:
        raise StructureError(
            TOO_SHORT,
            f"the range must be longer than {2.0 * ends:g} m: the two ends of '{family.name}'",
            length=2.0 * ends,
        )


def _ends(family: StructureFamily, params: Mapping[str, float]) -> float:
    if family.kind == BRIDGE:
        return float(params["abutment_length_m"])
    if family.kind == TUNNEL:
        return float(params["portal_length_m"])
    return 0.0


def cleared_range(
    family: StructureFamily, params: Mapping[str, float], s_from: float, s_to: float
) -> tuple[float, float] | None:
    """The range over which a bridge or a tunnel removes the earthworks; None for a culvert or a wall."""
    if family.kind not in (BRIDGE, TUNNEL):
        return None
    ends = _ends(family, params)
    return (s_from + ends, s_to - ends)


def clearances(
    family: StructureFamily, params: Mapping[str, float], s_from: float, s_to: float
) -> tuple[Clearance, ...]:
    """What the structure does to the sweep, for `CorridorDesign.structures`."""
    cleared = cleared_range(family, params, s_from, s_to)
    if cleared is not None:
        return (Clearance(cleared[0], cleared[1], CLEAR),)
    if family.kind == WALL_KIND and family.form != NOISE:
        return (Clearance(s_from, s_to, WALL, int(params["side"])),)
    return ()
