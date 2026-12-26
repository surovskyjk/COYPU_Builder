"""Values along the track (T-320): a region gives a parameter a table of stations and values.

A table holds 1 to `MAX_POINTS` points, their stations rising. Each value is an expression without names, with
its unit, as a section file writes it. Between two points the parameter is linear in the evaluated SI number;
before the first point and after the last one it keeps theirs. A point outside the region counts too.

`tables_of` checks a region's tables against its section and refuses, each with a keyed sentence, what
`docs/data-contracts/sections.md` lists."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from coypu_design.sections.schema import (
    Section,
    SectionMessageError,
    dimension_name,
    parameter_dimensions,
)
from coypu_design.track.types import TYPE_PARAMETERS
from coypu_params import ExpressionError, compile_expr
from coypu_params.units import Dimension

MAX_POINTS: Final = 200
Points = tuple[tuple[float, str], ...]
"""The points of one table as a region keeps them: (station, expression text), in station order."""
Profiles = tuple[tuple[str, Points], ...]
"""A region's tables, by parameter name in alphabetical order."""
Refused = Callable[..., SectionMessageError]


@dataclass(frozen=True, eq=False)
class ProfileTable:
    """One parameter along the track, in SI numbers."""

    name: str
    dimension: Dimension
    stations: np.ndarray
    values: np.ndarray

    def at(self, stations: np.ndarray | float) -> np.ndarray:
        return np.interp(stations, self.stations, self.values)


def normalised(profiles: Any) -> Profiles:
    """`profiles` (a mapping, or pairs, of name to points) as a region keeps them."""
    pairs = profiles.items() if isinstance(profiles, Mapping) else profiles
    return tuple(
        sorted((str(name), tuple((float(s), str(value)) for s, value in points)) for name, points in pairs)
    )


def tables_of(
    section: Section, overrides: Mapping[str, str], profiles: Profiles, region: int = 1
) -> tuple[ProfileTable, ...]:
    """The checked tables of region number `region`. Raises `SectionMessageError` for the first one that is
    refused."""

    def refused(key: str, **args: Any) -> SectionMessageError:
        return SectionMessageError(key, region=region, **args)

    if not profiles:
        return ()
    dimensions = parameter_dimensions(section)
    track = section.other_track
    found = []
    for name, points in profiles:
        if name not in dimensions:
            raise refused("section.profile_unknown", name=name, section=section.name)
        if name in overrides:
            raise refused("section.profile_overridden", name=name)
        if track is not None and name == track.spacing:
            raise refused("section.profile_spacing", name=name)
        if name in TYPE_PARAMETERS:
            raise refused("section.profile_type", name=name)
        found.append(_table(name, points, dimensions[name], refused))
    return tuple(found)


def _table(name: str, points: Points, dimension: Dimension, refused: Refused) -> ProfileTable:
    if not 1 <= len(points) <= MAX_POINTS:
        raise refused("section.profile_count", name=name, count=len(points), limit=MAX_POINTS)
    values = []
    before = -math.inf
    for station, text in points:
        if not (math.isfinite(station) and station > before):
            raise refused("section.profile_order", name=name, station=station)
        before = station
        values.append(_value(name, station, text, dimension, refused))
    return ProfileTable(name, dimension, np.array([s for s, _ in points]), np.array(values))


def _value(name: str, station: float, text: str, dimension: Dimension, refused: Refused) -> float:
    try:
        expr = compile_expr(text)
        if expr.names:
            raise refused("section.profile_names", name=name, station=station, used=min(expr.names))
        value = expr.evaluate({})
    except ExpressionError as error:
        raise refused("section.profile_value", name=name, station=station, reason=error.message) from None
    if value.dimension != dimension:
        raise refused(
            "section.profile_dimension",
            name=name,
            station=station,
            found=dimension_name(value.dimension),
            wanted=dimension_name(dimension),
        )
    return value.value


# --- steps spread over a length (a section's `ease`) ------------------------------------------------------

STEP_TOL: Final = 1e-5
"""How much an eased parameter must change within `STEP_WIDTH_M` to be a step, in its own SI unit."""
STEP_WIDTH_M: Final = 1e-6
_STEP_ROUNDS: Final = 8  # the steps told apart within one interval of the samples

Raw = Callable[[np.ndarray], np.ndarray]


@dataclass(frozen=True, eq=False)
class Ramps:
    """An eased parameter's steps: from `value_from` at `start` to `value_to` at `stop`, each straight. The
    parameter is the largest of its own value and the ramps that reach the station."""

    start: np.ndarray
    stop: np.ndarray
    value_from: np.ndarray
    value_to: np.ndarray

    def over(self, stations: np.ndarray, raw: np.ndarray) -> np.ndarray:
        out = np.array(raw, dtype=np.float64)
        if not len(self.start) or not len(stations):
            return out
        near = (self.start <= stations.max()) & (self.stop >= stations.min())
        for k in np.nonzero(near)[0].tolist():
            a, b, va, vb = self.start[k], self.stop[k], self.value_from[k], self.value_to[k]
            on = (stations >= a) & (stations <= b)
            share = (stations[on] - a) / (b - a)
            out[on] = np.maximum(out[on], (1.0 - share) * va + share * vb)
        return out


def ramps_of(raw: Raw, samples: np.ndarray, length_m: float) -> Ramps:
    """The ramps of a parameter whose own value along the track is `raw(stations)`. A step between two of the
    `samples` (sorted, the alignment's key stations among them) is found to `STEP_WIDTH_M`, and spread over
    `length_m` on the side where the value is smaller, down to the value the parameter has there."""
    steps = _steps(raw, samples) if length_m > 0.0 else []
    if not steps:
        return Ramps(*(np.empty(0) for _ in range(4)))
    first, last = float(samples[0]), float(samples[-1])
    rows = []
    for at, before, after in steps:
        ahead = after < before  # the value falls here, so the ramp runs on from the step
        far = at + length_m if ahead else at - length_m
        low = min(before, after, float(raw(np.array([min(max(far, first), last)]))[0]))
        high = max(before, after)
        rows.append((at, far, high, low) if ahead else (far, at, low, high))
    return Ramps(*np.array(rows, dtype=np.float64).T)


def _steps(raw: Raw, samples: np.ndarray) -> list[tuple[float, float, float]]:
    """Every (station, value before, value after) where `raw` jumps, the station on the higher side."""
    values = raw(samples)
    lo, hi, v_lo, v_hi = samples[:-1], samples[1:], values[:-1], values[1:]
    found: list[tuple[float, float, float]] = []
    for _ in range(_STEP_ROUNDS):
        todo = np.abs(v_hi - v_lo) > STEP_TOL
        lo, hi, v_lo, v_hi = lo[todo], hi[todo], v_lo[todo], v_hi[todo]
        if not len(lo):
            break
        a, b, va, vb = lo.copy(), hi.copy(), v_lo.copy(), v_hi.copy()
        while float((b - a).max()) > STEP_WIDTH_M:
            mid = 0.5 * (a + b)
            vm = raw(mid)
            left = np.abs(vm - va) >= np.abs(vb - vm)
            a, va = np.where(left, a, mid), np.where(left, va, vm)
            b, vb = np.where(left, mid, b), np.where(left, vm, vb)
        jumps = np.abs(vb - va) > STEP_TOL
        for x0, x1, y0, y1 in zip(a[jumps], b[jumps], va[jumps], vb[jumps], strict=True):
            at = x1 if y1 > y0 else x0
            near = samples[np.searchsorted(samples, at - 2.0 * STEP_WIDTH_M) :][:1]
            snapped = near[0] if len(near) and abs(near[0] - at) <= 2.0 * STEP_WIDTH_M else at
            found.append((float(snapped), float(y0), float(y1)))
        lo, hi, v_lo, v_hi = (
            np.concatenate([lo[jumps], b[jumps]]),
            np.concatenate([a[jumps], hi[jumps]]),
            np.concatenate([v_lo[jumps], vb[jumps]]),
            np.concatenate([va[jumps], v_hi[jumps]]),
        )
    return sorted(found)
