"""What a drawing makes before it is a design (T-299): `design.fit_points`, asked while the user draws.

`DRAW_METHODS` joins the method table through `messages.FEATURE_METHODS`. A read: it changes no project and
sends no blob. This module imports `spec.py` only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class DesignFitPointsParams(msgspec.Struct, frozen=True):
    points: tuple[tuple[float, float], ...] = ()  # (E, N) in the project CRS, the pointer's place last
    template: str | None = None  # None: the template the project was made from, if any


class PiFitDTO(msgspec.Struct, frozen=True):
    index: int  # among the points; the start is 0
    radius_m: float  # the radius the design would take there
    fits_m: float | None  # the largest radius that fits, in whole metres; null when none does
    ok: bool  # false: this PI keeps the design from being built


class DesignFitPointsResult(msgspec.Struct, frozen=True):
    radius_m: float | None  # the radius of the template's curves; null: the PIs are angle points
    length_m: float  # the design's length, or the polygon's when the design cannot be built
    feasible: bool
    pis: tuple[PiFitDTO, ...] = ()


DRAW_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="design.fit_points",
        summary=(
            "What `design.create_from_points` would make of the points, without making it: the length, and "
            "at each PI the template's radius and the largest radius that fits there with the template's "
            "transitions. With no points it gives the template's radius alone. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=DesignFitPointsParams,
        result=DesignFitPointsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS),
    ),
)
