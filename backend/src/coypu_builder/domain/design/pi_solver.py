"""Horizontal geometry of one PI: deflection, tangent lengths and the element chain of its curve.

A PI turns the tangent by D = |deflection| (0 < D < pi); σ = +1 for a left (ccw) turn. Its curve is an entry
transition of length L1, a circular arc of radius R and an exit transition of length L2. The heading a
transition turns comes from its kind (`turn_of`): L/(2R) for a clothoid and for a Bloss, whose curvature
averages (κ0 + κ1)/2 over the element and so turns as the clothoid does, and atan(X/(2R)) for a cubic
parabola, X being its projected length. The arc then has length R (D − τ1 − τ2).

T1 is the distance from the PI back to the TS on the incoming tangent; T2 the distance from the PI forward to
the ST on the outgoing tangent. For a transition with end point (Xs, Ys) and turned heading τ, its shift and
offset are p = Ys − R(1 − cos τ) and k = Xs − R sin τ. The tangent lengths are then closed form:

    T1 = k1 + (p2 − p1)/sin D + (R + p1) tan(D/2)
    T2 = k2 + (p1 − p2)/sin D + (R + p2) tan(D/2)

which is the stable form of T1 = k1 + (R + p2 − (R + p1) cos D)/sin D. For equal transitions of one kind the
classic symmetric formulas give the same T, T = (R + p) tan(D/2) + k, and that is the path for L1 = L2.

The transition interface is `spiral()` and `turn_of()`, which take a kind: none, clothoid, Bloss or cubic
parabola. A cubic parabola is read from its curvature: from zero it is an entry, to zero an exit.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from coypu_builder.domain.geometry.arc import CircularArc
from coypu_builder.domain.geometry.bloss import BlossCurve
from coypu_builder.domain.geometry.clothoid import Clothoid
from coypu_builder.domain.geometry.cubic_parabola import (
    DEFLECTION_LIMIT_Q,
    CubicParabola,
    projected_length_from_arc,
)

SEGMENT_EPS_M: Final = 1e-9
"""Lengths below this (m) are treated as zero: a straight is skipped, an arc is not built."""

DEFLECTION_EPS_RAD: Final = 1e-9
AVAILABLE_TRANSITIONS: Final = frozenset({"none", "clothoid", "bloss", "cubic_parabola"})
CUBIC_LIMIT_DEG: Final = math.degrees(math.atan(DEFLECTION_LIMIT_Q))
"""The end deflection of a cubic parabola past which its curvature peaks inside it (24.09 degrees)."""


def unit(vector: np.ndarray) -> tuple[np.ndarray, float]:
    length = float(np.hypot(vector[0], vector[1]))
    return vector / length, length


def deflection(u_in: np.ndarray, u_out: np.ndarray) -> tuple[float, float]:
    """(σ, D): σ = +1 for a left turn, D = |turn| in [0, π]."""
    cross = float(u_in[0] * u_out[1] - u_in[1] * u_out[0])
    dot = float(u_in[0] * u_out[0] + u_in[1] * u_out[1])
    turn = math.atan2(cross, dot)
    return (1.0 if turn >= 0.0 else -1.0), abs(turn)


def heading_of(u: np.ndarray) -> float:
    return math.atan2(float(u[1]), float(u[0]))


def turn_of(kind: str, length: float, radius: float) -> float:
    """The heading a transition of `kind` turns through: 0 for none, L/(2R) for a clothoid or a Bloss, and
    atan(X/(2R)) for a cubic parabola, X being its projected length. A clothoid's and a Bloss element turn
    exactly this much, and a cubic parabola's turn is its end heading (tests pin each)."""
    if kind not in AVAILABLE_TRANSITIONS:
        raise ValueError(f"unknown transition kind {kind!r}")
    if kind == "none" or length <= 0.0:
        return 0.0
    if kind == "cubic_parabola":
        return math.atan(projected_length_from_arc(length, radius) / (2.0 * radius))
    return length / (2.0 * radius)


def arc_length(
    radius: float,
    l1: float,
    l2: float,
    deflection_rad: float,
    *,
    entry_kind: str = "clothoid",
    exit_kind: str = "clothoid",
) -> float:
    """R (D − τ1 − τ2): the arc between the two transitions, with each τ from its own kind."""
    turn1 = turn_of(entry_kind, l1, radius)
    turn2 = turn_of(exit_kind, l2, radius)
    return radius * (deflection_rad - turn1 - turn2)


def spiral(
    kind: str, start_x: float, start_y: float, heading_start: float, length: float, k0: float, k1: float
):
    """A transition element from curvature k0 to k1, or None when it has no length (none, or zero). A cubic
    parabola takes its radius from the non-zero curvature: from zero it is an entry, to zero an exit."""
    if kind not in AVAILABLE_TRANSITIONS:
        raise ValueError(f"unknown transition kind {kind!r}")
    if kind == "none" or length <= 0.0:
        return None
    if kind == "clothoid":
        return Clothoid(start_x, start_y, heading_start, length, k0, k1)
    if kind == "bloss":
        return BlossCurve(start_x, start_y, heading_start, length, k0, k1)
    return _cubic_element(start_x, start_y, heading_start, length, k0, k1)


def _cubic_element(
    start_x: float, start_y: float, heading_start: float, length: float, k0: float, k1: float
) -> CubicParabola:
    if (k0 == 0.0) == (k1 == 0.0):
        raise ValueError("a cubic parabola runs between a straight and an arc: one end has zero curvature")
    is_exit = k1 == 0.0
    curvature = k0 if is_exit else k1
    return CubicParabola(
        start_x,
        start_y,
        heading_start,
        length,
        1.0 / abs(curvature),
        math.copysign(1.0, curvature),
        is_exit,
    )


def _end(element) -> tuple[float, float, float]:
    x, y = element.end
    return float(x), float(y), float(element.heading_end)


def curve_chain(
    start_x: float,
    start_y: float,
    heading_start: float,
    radius: float,
    sigma: float,
    entry: tuple[str, float],
    exit_: tuple[str, float],
    arc: float,
) -> tuple[list, tuple[float, float, float]]:
    """The element chain from a TS, returning its elements and the (x, y, heading) at the ST."""
    kappa = sigma / radius
    elements: list = []
    x, y, h = start_x, start_y, heading_start
    entry_element = spiral(entry[0], x, y, h, entry[1], 0.0, kappa)
    if entry_element is not None:
        elements.append(entry_element)
        x, y, h = _end(entry_element)
    if arc > SEGMENT_EPS_M:
        arc_element = CircularArc(x, y, h, arc, kappa)
        elements.append(arc_element)
        x, y, h = _end(arc_element)
    exit_element = spiral(exit_[0], x, y, h, exit_[1], kappa, 0.0)
    if exit_element is not None:
        elements.append(exit_element)
        x, y, h = _end(exit_element)
    return elements, (x, y, h)


def symmetric_shift(
    radius: float, spiral_length: float, deflection_rad: float, kind: str = "clothoid"
) -> tuple[float, float, float]:
    """Classic shift p, offset k and tangent length T for equal transitions of `kind` (a mirror has the same
    p, k)."""
    tau = turn_of(kind, spiral_length, radius)
    element = spiral(kind, 0.0, 0.0, 0.0, spiral_length, 0.0, 1.0 / radius)
    if element is None:
        xs, ys = 0.0, 0.0
    else:
        xs, ys = element.end
        xs, ys = float(xs), float(ys)
    shift = ys - radius * _versine(tau)
    offset = xs - radius * math.sin(tau)
    tangent = (radius + shift) * math.tan(deflection_rad / 2.0) + offset
    return shift, offset, tangent


def shift_and_offset(kind: str, length: float, radius: float) -> tuple[float, float]:
    """(p, k) of one transition from its element: p = Ys − R(1 − cos τ), k = Xs − R sin τ, where (Xs, Ys)
    is the element's end and τ its heading change. A transition of zero length gives (0, 0)."""
    element = spiral(kind, 0.0, 0.0, 0.0, length, 0.0, 1.0 / radius)
    if element is None:
        return 0.0, 0.0
    xs, ys, tau = _end(element)
    return ys - radius * _versine(tau), xs - radius * math.sin(tau)


def _versine(turn: float) -> float:
    """1 − cos(turn), as 2 sin²(turn/2): 1 − cos loses every digit when the turn is small."""
    return 2.0 * math.sin(turn / 2.0) ** 2


def tangent_lengths_chain(
    radius: float,
    l1: float,
    l2: float,
    deflection_rad: float,
    entry_kind: str = "clothoid",
    exit_kind: str = "clothoid",
) -> tuple[float, float]:
    """(T1, T2) for any pair of transitions, in the stable form (no division by a cancelling sum)."""
    p1, k1 = shift_and_offset(entry_kind, l1, radius)
    p2, k2 = shift_and_offset(exit_kind, l2, radius)
    sin_d = math.sin(deflection_rad)
    half_tan = math.tan(deflection_rad / 2.0)
    t1 = k1 + (p2 - p1) / sin_d + (radius + p1) * half_tan
    t2 = k2 + (p1 - p2) / sin_d + (radius + p2) * half_tan
    return t1, t2


def tangent_lengths(
    radius: float,
    l1: float,
    l2: float,
    deflection_rad: float,
    entry_kind: str = "clothoid",
    exit_kind: str = "clothoid",
) -> tuple[float, float]:
    """(T1, T2): TS distance back from the PI and ST distance forward from it."""
    if l1 == l2 and entry_kind == exit_kind:
        _, _, tangent = symmetric_shift(radius, l1, deflection_rad, entry_kind)
        return tangent, tangent
    return tangent_lengths_chain(radius, l1, l2, deflection_rad, entry_kind, exit_kind)


def cubic_warning(name: str, label: str, length: float, radius: float) -> str | None:
    """A warning, not a refusal: past CUBIC_LIMIT_DEG the cubic parabola's curvature stops rising
    monotonically (its end deflection has q > 1/sqrt(5)), so the design is built as drawn, PI named."""
    if length <= 0.0 or radius <= 0.0:
        return None
    q = projected_length_from_arc(length, radius) / (2.0 * radius)
    if not q > DEFLECTION_LIMIT_Q:
        return None
    turn = turn_of("cubic_parabola", length, radius)
    return (
        f"the cubic parabola {label} at {name} turns {math.degrees(turn):.1f} degrees, past the "
        f"{CUBIC_LIMIT_DEG:.2f} degrees at which its curvature stops rising monotonically"
    )


def _cubic_problem(name: str, label: str, length: float, radius: float, deflection_rad: float) -> str | None:
    turn = turn_of("cubic_parabola", length, radius)
    if not math.isfinite(turn):
        return (
            f"the cubic parabola {label} transition at {name} has no finite turn for its length {length:g} m "
            f"and radius {radius:g} m"
        )
    if not turn <= deflection_rad:
        return (
            f"the cubic parabola {label} transition at {name} turns {math.degrees(turn):.2f} degrees, more "
            f"than the {math.degrees(deflection_rad):.2f} degree deflection; a shorter transition or a "
            "larger radius brings it under the deflection"
        )
    return None


def curve_problem(
    name: str,
    radius: float,
    l1: float,
    l2: float,
    deflection_rad: float,
    *,
    entry_kind: str = "clothoid",
    exit_kind: str = "clothoid",
) -> str | None:
    """The first reason the curve at `name` cannot be built, as a sentence; None when it can. A cubic parabola
    past its end-deflection limit is not a reason here: cubic_warning reports it."""
    if not (math.isfinite(radius) and radius > 0.0):
        return f"{name} has radius {radius:g} m, which is not a positive radius"
    degrees = math.degrees(deflection_rad)
    if not DEFLECTION_EPS_RAD < deflection_rad < math.pi - DEFLECTION_EPS_RAD:
        return f"{name} turns by {degrees:.4f} degrees; a curve needs a turn between 0 and 180 degrees"
    for label, kind, length in (("entry", entry_kind, l1), ("exit", exit_kind, l2)):
        if kind == "cubic_parabola":
            problem = _cubic_problem(name, label, length, radius, deflection_rad) if length > 0.0 else None
            if problem is not None:
                return problem
        elif length > 2.0 * radius * deflection_rad:
            need = length / (2.0 * deflection_rad)
            return (
                f"the {label} transition at {name} is {length:.1f} m long and needs a radius of at least "
                f"{need:.1f} m for its {degrees:.1f} degree turn; R is {radius:.1f} m"
            )
    arc = arc_length(radius, l1, l2, deflection_rad, entry_kind=entry_kind, exit_kind=exit_kind)
    if arc < -SEGMENT_EPS_M:
        need = (l1 + l2) / (2.0 * deflection_rad)
        fits = 2.0 * radius * deflection_rad
        return (
            f"the transitions at {name} ({l1 + l2:.1f} m in total) take more than the {degrees:.1f} degree "
            f"turn at R = {radius:.1f} m: the arc would have length {arc:.1f} m; a radius of at least "
            f"{need:.1f} m, or transitions totalling at most {fits:.1f} m, would fit"
        )
    return None
