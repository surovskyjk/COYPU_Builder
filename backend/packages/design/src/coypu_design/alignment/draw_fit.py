"""What the points of a drawing make before the design is made (T-299): its length, and at each PI the largest
radius that fits there with the transitions of the template's rule.

The radius that fits is found within the room the PI has: the whole straight towards an end point, half of
the straight towards another PI. A PI is refused only when the drawing as a whole cannot be built and its own
radius is larger than the one that fits, so a long curve beside a short one is not called wrong.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from coypu_design.alignment import pi_solver
from coypu_design.alignment.alignment_design import NO_TRANSITION, AlignmentDesign, Infeasible, TransitionSpec
from coypu_design.alignment.start import CurveDefaults, horizontal_end, pis_from_points
from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed
from coypu_kernel.modes import Mode

MAX_RADIUS_M = 20_000.0
MIN_RADIUS_M = 5.0
_STEP = 1.25
_HALVINGS = 24


@dataclass(frozen=True)
class PiFit:
    index: int  # the PI among the points; the start is 0
    radius_m: float  # the radius the design would take there
    fits_m: float | None  # the largest radius that fits, whole metres; None when none does
    ok: bool


@dataclass(frozen=True)
class DrawFit:
    length_m: float  # the design's own length, or the polygon's when the design cannot be built
    feasible: bool
    pis: tuple[PiFit, ...]


def _transitions(defaults: CurveDefaults, radius: float) -> tuple[TransitionSpec, TransitionSpec]:
    try:
        return defaults.transitions(radius)
    except ValueError:  # the length rule has no value at this radius
        return NO_TRANSITION, NO_TRANSITION


def _fits(radius: float, turn: float, room: float, defaults: CurveDefaults) -> bool:
    entry, exit_ = _transitions(defaults, radius)
    kinds = {"entry_kind": entry.kind, "exit_kind": exit_.kind}
    if pi_solver.curve_problem("PI", radius, entry.length, exit_.length, turn, **kinds) is not None:
        return False
    t1, t2 = pi_solver.tangent_lengths(radius, entry.length, exit_.length, turn, entry.kind, exit_.kind)
    return max(t1, t2) <= room


def largest_radius(turn: float, room: float, defaults: CurveDefaults) -> float | None:
    """The largest radius up to `MAX_RADIUS_M`, in whole metres, whose curve turns by `turn` within tangents
    of `room`; None when there is none."""
    if not pi_solver.DEFLECTION_EPS_RAD < turn < math.pi - pi_solver.DEFLECTION_EPS_RAD:
        return None
    above = MAX_RADIUS_M
    if _fits(above, turn, room, defaults):
        return above
    below = above / _STEP
    while not _fits(below, turn, room, defaults):
        above = below
        below /= _STEP
        if below < MIN_RADIUS_M:
            return None
    for _ in range(_HALVINGS):
        middle = 0.5 * (below + above)
        if _fits(middle, turn, room, defaults):
            below = middle
        else:
            above = middle
    return float(math.floor(below))


def fit_points(points: Sequence[tuple[float, float]], defaults: CurveDefaults | None) -> DrawFit:
    """The fit of a drawing through `points`, the ends included. Fewer than two points have no length."""
    if len(points) < 2:
        return DrawFit(0.0, False, ())
    xy = np.asarray(points, dtype=np.float64)
    gaps = np.hypot(*np.diff(xy, axis=0).T)
    pis = pis_from_points(points, defaults)
    plan = AlignmentDesign(id="", name="", mode=Mode.HEAVY_RAIL, station_start=0.0, pis=pis, vpis=())
    try:
        length, feasible = horizontal_end(plan), True
    except Infeasible:
        length, feasible = float(gaps.sum()), False
    if defaults is None or defaults.radius_m is None or float(gaps.min()) <= pi_solver.SEGMENT_EPS_M:
        return DrawFit(length, feasible, ())
    last = len(points) - 1
    fits: list[PiFit] = []
    for k in range(1, last):
        u_in, _ = pi_solver.unit(xy[k] - xy[k - 1])
        u_out, _ = pi_solver.unit(xy[k + 1] - xy[k])
        _, turn = pi_solver.deflection(u_in, u_out)
        before = gaps[k - 1] if k == 1 else 0.5 * gaps[k - 1]
        after = gaps[k] if k + 1 == last else 0.5 * gaps[k]
        radius = largest_radius(turn, float(min(before, after)), defaults)
        ok = feasible or (radius is not None and defaults.radius_m <= radius)
        fits.append(PiFit(k, defaults.radius_m, radius, ok))
    return DrawFit(length, feasible, tuple(fits))


def problems(fit: DrawFit) -> tuple[MessageError, ...]:
    """One short sentence for each PI whose curve does not fit."""
    found: list[MessageError] = []
    for pi in fit.pis:
        if pi.ok:
            continue
        if pi.fits_m is None:
            found.append(keyed(MESSAGES, "design.draw_no_radius", pi=pi.index))
        else:
            found.append(
                keyed(MESSAGES, "design.draw_radius", pi=pi.index, radius=pi.radius_m, fits=pi.fits_m)
            )
    return tuple(found)
