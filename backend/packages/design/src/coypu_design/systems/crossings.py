"""Level crossings by rule (T-197 contract item 7): where a road design crosses a rail design, a deck and two
barriers.

**The intersection** is solved on the rail's LRS. `g(s)` is the signed plan offset of the rail's point at
station `s` from the road's centreline (`lrs.project_xy`, left positive). The rail's range is sampled every
`SAMPLE_M`, keeping only samples whose foot lies inside the road; the first sign change brackets the crossing,
and Newton's method on `g`, whose derivative is the rail's tangent against the road's normal at the foot,
finds it, falling back to bisection whenever a step leaves the bracket. With no sign change (parallel
alignments, or a road that ends before the rail) the rule is refused with `rule.no_intersection`.

**The deck** is the rule's `deck` definition on the rail at the crossing, `road_width / |sin θ|` long along
the rail for a crossing angle θ. **The barriers** are two `barrier` objects on the road, `barrier_distance_m`
either side of the rail centreline measured along the road: `before` at the road station less that distance,
on the road's right, and `after` beyond it, on its left and turned by π, each facing the road. Slot keys:
`deck@<crossing>` and `barrier@<crossing>:before` and `:after`, where `<crossing>` is `<rail>+<road>`.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from coypu_design.systems import layout
from coypu_design.systems.engine import Context, NotPlaced, ObjectSpec, RuleRun, check_tracks, slot
from coypu_design.systems.layout import RuleError
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy
from coypu_model.anchor import LrsAnchor

SAMPLE_M: Final = 5.0
TOLERANCE_M: Final = 1e-12
INSIDE_M: Final = 1e-6
MAX_ITERATIONS: Final = 100
MIN_SINE: Final = 1e-3


def offset(rail: Alignment, road: Alignment, s: float) -> tuple[float, float, float]:
    """The rail point at `s` against the road: the road station of its foot, its signed offset, and the rate
    of that offset along the rail (`dg/ds`)."""
    point = rail.horizontal.point(np.array([s]))[0]
    station, y = project_xy(road, point[None, :])
    heading_rail = float(rail.horizontal.heading(np.array([s]))[0])
    heading_road = float(road.horizontal.heading(station)[0])
    slope = math.sin(heading_rail - heading_road)
    return float(station[0]), float(y[0]), slope


def intersection(rail: Alignment, road: Alignment, s_from: float, s_to: float) -> float:
    """The rail station where the road crosses it, within `[s_from, s_to]`: the first crossing."""
    count = max(2, int(math.ceil((s_to - s_from) / SAMPLE_M)) + 1)
    samples = np.linspace(s_from, s_to, count)
    low_road, high_road = road.station_start + INSIDE_M, road.station_end - INSIDE_M
    previous: tuple[float, float] | None = None
    for s in samples.tolist():
        station, y, _slope = offset(rail, road, s)
        if not low_road < station < high_road:
            previous = None
            continue
        if y == 0.0:
            return s
        if previous is not None and (previous[1] < 0.0) != (y < 0.0):
            return _solve(rail, road, previous[0], s, previous[1])
        previous = (s, y)
    raise RuleError(layout.NO_INTERSECTION, "the road does not cross the rail within the range")


def _solve(rail: Alignment, road: Alignment, a: float, b: float, g_a: float) -> float:
    """Newton's method on `g` inside the bracket `[a, b]`, bisecting whenever a step leaves it."""
    s = 0.5 * (a + b)
    for _ in range(MAX_ITERATIONS):
        _station, g, slope = offset(rail, road, s)
        if g == 0.0 or b - a <= TOLERANCE_M:
            return s
        if (g < 0.0) == (g_a < 0.0):
            a, g_a = s, g
        else:
            b = s
        step = s - g / slope if slope != 0.0 else math.nan
        s = step if a < step < b else 0.5 * (a + b)
        if abs(g) <= TOLERANCE_M:
            return s
    return s


def run(context: Context) -> RuleRun:
    check_tracks(context)
    spec = context.inputs.spec
    if spec.road is None:
        raise RuleError(layout.INPUTS, "a crossing needs the road design")
    road_mode = context.inputs.modes.get(spec.road)
    if road_mode not in layout.ROAD_MODES:
        raise RuleError(
            layout.MODE, f"the road design '{spec.road}' is {road_mode}, not a road", design=spec.road
        )
    track = spec.tracks[0]
    rail, road = context.alignment(track.design), context.alignment(spec.road)
    crossing = f"{track.design}+{spec.road}"
    try:
        s_rail = intersection(rail, road, track.s_from, track.s_to)
    except RuleError as error:
        raise RuleError(
            layout.NO_INTERSECTION,
            f"the road '{spec.road}' does not cross the rail '{track.design}' within its range",
            rail=track.design,
            road=spec.road,
        ) from error
    s_road, _y, sine = offset(rail, road, s_rail)
    if abs(sine) < MIN_SINE:
        raise RuleError(
            layout.NO_INTERSECTION,
            f"the road '{spec.road}' runs along the rail '{track.design}'",
            rail=track.design,
            road=spec.road,
        )
    rule = context.rule
    slots: dict[str, ObjectSpec] = {}
    deck_length = context.parameters["road_width"] / abs(sine)
    slots[slot("deck", crossing)] = ObjectSpec(
        "deck",
        rule.places["deck"],
        LrsAnchor(track.design, s_rail, 0.0, 0.0, 0.0),
        (("length", deck_length),),
    )
    distance = context.limits[layout.BARRIER_DISTANCE]
    side_offset = context.parameters["barrier_offset"]
    not_placed: list[NotPlaced] = []
    for name, sign, turn in (("before", -1.0, 0.0), ("after", 1.0, math.pi)):
        key = slot("barrier", crossing, name)
        station = s_road + sign * distance
        if not road.station_start <= station <= road.station_end:
            not_placed.append(
                NotPlaced(
                    key,
                    layout.STATION_RANGE,
                    f"the barrier {name} the crossing falls off the road at station {station:.3f} m",
                    {"station": station},
                )
            )
            continue
        anchor = LrsAnchor(spec.road, station, sign * side_offset, 0.0, turn)
        slots[key] = ObjectSpec("barrier", rule.places["barrier"], anchor)
    return RuleRun(slots, not_placed)
