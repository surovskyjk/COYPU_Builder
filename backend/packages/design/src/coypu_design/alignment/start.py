"""A new design from clicked points (T-176, contract item 3), and the curve defaults it takes.

The first and last points are the ends and the others PIs. Each PI takes the radius and the transitions of
the defaults, the length from the defaults' rule at that radius. The profile has a VPI at each end only, at
the height the caller gives for that end: the ground under the end point, or 0 without terrain.

The defaults come from a template, but this module does not read one: it takes the values and a callable for
the length rule, so the design package keeps its dependencies.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from coypu_design.alignment import alignment_design
from coypu_design.alignment.alignment_design import (
    NO_TRANSITION,
    PI,
    VPI,
    AlignmentDesign,
    Infeasible,
    Issue,
    TransitionSpec,
)
from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import said
from coypu_kernel.modes import Mode


@dataclass(frozen=True)
class CurveDefaults:
    """The radius a new curve takes, its transition kind, and the transition length at a radius. The length
    function raises `ValueError` when it has no value."""

    radius_m: float | None
    transition: str
    transition_length: Callable[[float], float]
    vertical_radius_m: float | None = None

    def transitions(self, radius: float | None) -> tuple[TransitionSpec, TransitionSpec]:
        """The entry and exit transitions of a curve of `radius`; none for an angle point."""
        if radius is None or self.transition == "none":
            return NO_TRANSITION, NO_TRANSITION
        length = float(self.transition_length(radius))
        spec = TransitionSpec(self.transition, length)
        return spec, spec


def pis_from_points(points: Sequence[tuple[float, float]], defaults: CurveDefaults | None) -> tuple[PI, ...]:
    """The ends and the PIs of clicked points. The inner PIs take the defaults' radius and transitions; with
    no defaults they are angle points."""
    if len(points) < 2:
        raise ValueError(f"a design needs at least 2 points, got {len(points)}")
    pis: list[PI] = []
    last = len(points) - 1
    for k, (e, n) in enumerate(points):
        if k in (0, last) or defaults is None or defaults.radius_m is None:
            pis.append(PI(e, n, None))
            continue
        entry, exit_ = defaults.transitions(defaults.radius_m)
        pis.append(PI(e, n, defaults.radius_m, entry, exit_))
    return tuple(pis)


def horizontal_end(design: AlignmentDesign) -> float:
    """The station of the design's end, from its horizontal alone. Raises `Infeasible` with the PI issues
    when the horizontal cannot be built."""
    built = alignment_design._build_horizontal(design)
    if built.horizontal is None:
        raise Infeasible(built.issues or (Issue("PI", 0, said(MESSAGES, "design.horizontal_not_built")),))
    return float(built.horizontal.station_end)


def design_from_points(
    *,
    id: str,
    name: str,
    mode: Mode,
    points: Sequence[tuple[float, float]],
    defaults: CurveDefaults | None,
    end_heights: tuple[float, float],
    gauge_mm: float = 1435.0,
    base_mm: float = 1500.0,
) -> AlignmentDesign:
    """A design through `points` with a flat profile between its two end VPIs (contract item 3). Raises
    `Infeasible` when the horizontal cannot be built, with each PI named, and `ValueError` for fewer than two
    points or a length rule without a value."""
    pis = pis_from_points(points, defaults)
    plan = AlignmentDesign(
        id=id,
        name=name,
        mode=mode,
        station_start=0.0,
        pis=pis,
        vpis=(),
        gauge_mm=gauge_mm,
        base_mm=base_mm,
    )
    end = horizontal_end(plan)
    start_height, end_height = end_heights
    vpis = (VPI(plan.station_start, start_height), VPI(end, end_height))
    return AlignmentDesign(
        id=id,
        name=name,
        mode=mode,
        station_start=plan.station_start,
        pis=pis,
        vpis=vpis,
        gauge_mm=gauge_mm,
        base_mm=base_mm,
    )
