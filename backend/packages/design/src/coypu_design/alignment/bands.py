"""The bands under a longitudinal profile (T-175, D15): the rows a profile drawing writes under its plot, read
from an evaluated alignment over a station range.

- `horizontal`: one row per plan element, with its R, its clothoid parameter A and the side it turns to.
- `vertical`: one row per grade and per vertical curve, and the VPIs.
- `cant`: one row per interval of the cant profile.
- `ticks`: every 100 m and every element boundary, with the design height and the ground under the centreline.
- `chainage_breaks`: the design's breaks.

Every value is the evaluated alignment's own float64. For a design, R is the PI's radius and A is
sqrt(R L) of the PI's transition, so a band reads the design's numbers rather than ones recomputed from a
curvature. Pure: the ground comes in as a callable, the same `TerrainStack.heights_and_source` that
`earthworks.ground_profile` samples, at the same centreline point (`earthworks.section_line`).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from coypu_design.alignment.alignment_design import ChainageBreak, Evaluation
from coypu_design.earthworks import section_line
from coypu_kernel.geometry.alignment import Alignment

TICK_STEP_M = 100.0
SAME_STATION_M = 1e-9
"""Two stations closer than this are one tick."""

Heights = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


@dataclass(frozen=True)
class HorizontalRow:
    kind: str  # "line", "arc", "clothoid", "cubic_parabola" or "bloss"
    s0: float
    s1: float
    radius: float | None  # the arc's R, or the R a transition meets; None on a line
    a: float | None  # a clothoid's parameter A; None for any other element
    direction: str  # "left", "right" or "straight"


@dataclass(frozen=True)
class VerticalRow:
    kind: str  # "grade", "parabola" or "circle"
    s0: float
    s1: float
    grade_permille: float | None  # a grade's rise over run in per mille; None on a curve
    radius: float | None  # a curve's radius; None on a grade
    derived: bool = False  # a curve, or a grade with an end, that the derivation of a parallel track set


@dataclass(frozen=True)
class VpiRow:
    station: float
    height: float
    derived: bool = False  # the derivation of a parallel track set the point (`VPI.derived`)


@dataclass(frozen=True)
class CantRow:
    s0: float
    s1: float
    d0_mm: float
    d1_mm: float
    shape: str  # "linear" or "bloss"


@dataclass(frozen=True)
class TickRow:
    station: float
    design_height: float
    ground_height: float | None  # None where no ground lies under the centreline


@dataclass(frozen=True)
class Bands:
    station_from: float
    station_to: float
    horizontal: tuple[HorizontalRow, ...]
    vertical: tuple[VerticalRow, ...]
    vpis: tuple[VpiRow, ...]
    cant: tuple[CantRow, ...]
    ticks: tuple[TickRow, ...]
    chainage_breaks: tuple[ChainageBreak, ...]


def _side(curvature: float) -> str:
    if curvature > 0.0:
        return "left"
    if curvature < 0.0:
        return "right"
    return "straight"


def _element_row(seg, s0: float, s1: float) -> HorizontalRow:
    """A row of an element read from the element alone: an imported alignment has no design behind it."""
    if seg.kind == "line":
        return HorizontalRow("line", s0, s1, None, None, "straight")
    if seg.kind == "arc":
        return HorizontalRow("arc", s0, s1, float(seg.radius), None, _side(seg.curvature))
    k0, k1 = float(seg.curvature_start), float(seg.curvature_end)
    strongest = k0 if abs(k0) >= abs(k1) else k1
    if seg.kind == "cubic_parabola":
        radius: float | None = float(seg.radius)
    else:
        radius = 1.0 / abs(strongest) if strongest != 0.0 else None
    a = None
    if seg.kind == "clothoid":
        value = float(seg.clothoid_parameter)
        a = value if math.isfinite(value) else None
    return HorizontalRow(seg.kind, s0, s1, radius, a, _side(k0 + k1))


def _design_rows(evaluation: Evaluation) -> list[HorizontalRow]:
    """The rows of a design's elements, each read against its PI: R is the PI's radius, A is sqrt(R L) of the
    PI's clothoid transition, and the side is the PI's turn."""
    h = evaluation.horizontal
    hz = h.horizontal
    assert hz is not None
    stations = hz.stations
    rows: list[HorizontalRow] = []
    for k, unit in enumerate(h.units):
        index = h.offsets[k]
        solve = h.solves[k]
        side = "left" if solve.sigma > 0.0 else "right"
        roles = (["line"] * unit.pre_count) + (["entry"] * unit.entry) + (["arc"] * unit.arc)
        roles += ["exit"] * unit.exit
        for role in roles:
            seg = hz.segments[index]
            s0, s1 = float(stations[index]), float(stations[index + 1])
            index += 1
            if role == "line":
                rows.append(HorizontalRow("line", s0, s1, None, None, "straight"))
                continue
            radius = solve.radius
            a = None
            if role == "entry" and seg.kind == "clothoid" and radius is not None:
                a = math.sqrt(radius * solve.l1)
            elif role == "exit" and seg.kind == "clothoid" and radius is not None:
                a = math.sqrt(radius * solve.l2)
            rows.append(HorizontalRow(seg.kind, s0, s1, radius, a, side))
    return rows


def _horizontal_rows(alignment: Alignment, evaluation: Evaluation | None) -> list[HorizontalRow]:
    if evaluation is not None:
        return _design_rows(evaluation)
    hz = alignment.horizontal
    return [
        _element_row(seg, float(hz.stations[i]), float(hz.stations[i + 1]))
        for i, seg in enumerate(hz.segments)
    ]


def _curve_labels(alignment: Alignment, evaluation: Evaluation | None) -> dict[int, tuple[str, float | None]]:
    """Per VPI index with a curve, (kind, radius): the design's VPI when there is one, else the profile's
    curve, whose radius is its own or L / |Δg|."""
    vertical = alignment.vertical
    halves = vertical.curve_half_lengths()
    grades = vertical.grades
    out: dict[int, tuple[str, float | None]] = {}
    if evaluation is not None:
        for i, vpi in enumerate(evaluation.design.vpis):
            if i < len(halves) and halves[i] > 0.0:
                out[i] = ("parabola" if vpi.kind == "parabolic" else "circle", vpi.radius)
        return out
    for curve in vertical.curves:
        i = int(np.argmin(np.abs(vertical.pvi_stations - curve.station)))
        if halves[i] <= 0.0:
            continue
        radius = curve.radius
        if radius is None:
            change = abs(float(grades[i] - grades[i - 1]))
            radius = 2.0 * float(halves[i]) / change if change > 0.0 else None
        out[i] = ("parabola" if curve.kind == "parabolic" else "circle", radius)
    return out


def _vertical_rows(alignment: Alignment, evaluation: Evaluation | None) -> list[VerticalRow]:
    """Grades and curves in station order. The profile extrapolates its first grade back to the alignment
    start and its last grade on to the end, so those two grades run to the alignment's ends."""
    vertical = alignment.vertical
    st = vertical.pvi_stations
    n = len(st)
    start, end = alignment.station_start, alignment.station_end
    if n < 2:
        return [VerticalRow("grade", start, end, 0.0, None)]
    halves = vertical.curve_half_lengths()
    grades = vertical.grades
    labels = _curve_labels(alignment, evaluation)
    owners = evaluation.design.vpis if evaluation is not None else ()
    derived = [i < len(owners) and owners[i].derived for i in range(n)]
    rows: list[VerticalRow] = []
    for i in range(n - 1):
        if i > 0 and halves[i] > 0.0:
            kind, radius = labels.get(i, ("circle", None))
            low, high = float(st[i] - halves[i]), float(st[i] + halves[i])
            rows.append(VerticalRow(kind, low, high, None, radius, derived[i]))
        a = start if i == 0 else float(st[i] + halves[i])
        b = end if i == n - 2 else float(st[i + 1] - halves[i + 1])
        # A grade between two curves that touch has no length, but its row stays: it carries the tangent
        # both curves share, and every grade of the profile has exactly one row.
        rows.append(VerticalRow("grade", a, b, float(grades[i]) * 1000.0, None, derived[i] or derived[i + 1]))
    return rows


def _cant_rows(alignment: Alignment) -> list[CantRow]:
    cant = alignment.cant
    shapes = cant.ramp_shapes
    rows = []
    for i in range(len(cant.stations) - 1):
        shape = "linear" if shapes is None else str(shapes[i].value)
        rows.append(
            CantRow(
                float(cant.stations[i]),
                float(cant.stations[i + 1]),
                float(cant.cant_mm[i]),
                float(cant.cant_mm[i + 1]),
                shape,
            )
        )
    return rows


def _tick_stations(lo: float, hi: float, boundaries: np.ndarray) -> np.ndarray:
    first = math.ceil(lo / TICK_STEP_M - SAME_STATION_M)
    last = math.floor(hi / TICK_STEP_M + SAME_STATION_M)
    round_stations = np.arange(first, last + 1, dtype=np.float64) * TICK_STEP_M
    inside = boundaries[(boundaries >= lo) & (boundaries <= hi)]
    candidates = np.concatenate([inside, round_stations[(round_stations >= lo) & (round_stations <= hi)]])
    # The element boundaries come first, so where a boundary and a round station are one tick, the boundary's
    # exact value is the one kept.
    order = np.argsort(candidates, kind="stable")
    ordered = candidates[order]
    kept: list[float] = []
    for value in ordered:
        if kept and value - kept[-1] <= SAME_STATION_M:
            continue
        kept.append(float(value))
    return np.asarray(kept, dtype=np.float64)


def _overlaps(s0: float, s1: float, lo: float, hi: float) -> bool:
    return (s1 > lo and s0 < hi) or (s0 == s1 and lo <= s0 <= hi)


def compute_bands(
    alignment: Alignment,
    evaluation: Evaluation | None = None,
    station_from: float | None = None,
    station_to: float | None = None,
    heights: Heights | None = None,
    breaks: tuple[ChainageBreak, ...] = (),
) -> Bands:
    """The bands of `alignment` over [station_from, station_to] (its extent by default). With `evaluation`
    (a design's), the rows read the design's R and A and carry its chainage breaks; without, `breaks` are the
    imported alignment's (T-309). With `heights`, each tick
    has the ground under the centreline; without, its ground is None. Raises ValueError for a range outside
    the alignment or an empty one."""
    if evaluation is not None:
        alignment = evaluation.alignment
    start, end = alignment.station_start, alignment.station_end
    lo = start if station_from is None else float(station_from)
    hi = end if station_to is None else float(station_to)
    if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
        raise ValueError(f"station_from must be below station_to, got {lo} and {hi}")
    if lo < start or hi > end:
        raise ValueError(f"stations must lie in the alignment, from {start} to {end}")

    horizontal = [r for r in _horizontal_rows(alignment, evaluation) if _overlaps(r.s0, r.s1, lo, hi)]
    vertical_all = _vertical_rows(alignment, evaluation)
    vertical = [r for r in vertical_all if _overlaps(r.s0, r.s1, lo, hi)]
    vertical_profile = alignment.vertical
    owners = evaluation.design.vpis if evaluation is not None else ()
    vpis = [
        VpiRow(float(s), float(h), i < len(owners) and owners[i].derived)
        for i, (s, h) in enumerate(
            zip(vertical_profile.pvi_stations, vertical_profile.pvi_elevations, strict=True)
        )
        if lo <= s <= hi
    ]
    cant = [r for r in _cant_rows(alignment) if _overlaps(r.s0, r.s1, lo, hi)]

    boundaries = np.concatenate(
        [
            np.asarray(alignment.horizontal.stations, dtype=np.float64),
            np.asarray([s for r in vertical_all if not r.derived for s in (r.s0, r.s1)], dtype=np.float64),
        ]
    )
    stations = _tick_stations(lo, hi, boundaries)
    design_h = np.asarray(alignment.vertical.elevation(stations), dtype=np.float64)
    ground: list[float | None] = [None] * len(stations)
    if heights is not None and len(stations):
        centre_e, centre_n, _across_e, _across_n, _rail_h = section_line(alignment, stations)
        sampled, _source = heights(centre_e, centre_n)
        sampled = np.asarray(sampled, dtype=np.float64)
        ground = [float(h) if math.isfinite(h) else None for h in sampled]
    ticks = [TickRow(float(s), float(h), g) for s, h, g in zip(stations, design_h, ground, strict=True)]
    if evaluation is not None:
        breaks = evaluation.design.chainage_breaks
    return Bands(lo, hi, tuple(horizontal), tuple(vertical), tuple(vpis), tuple(cant), tuple(ticks), breaks)
