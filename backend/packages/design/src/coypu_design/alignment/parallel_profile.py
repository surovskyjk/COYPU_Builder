"""The profile of a derived parallel track (T-309, finding F495).

**The rule.** In each cross-section normal to the reference both tracks have the same rail level: the height
of the derived track at the station nearest to a reference point is the reference's height there. Along a
straight the two tracks are as long as each other. In an arc of radius R the derived track has (R ∓ d) / R of
the reference's length, so its gradient is the reference's times R / (R ∓ d), and in a transition that ratio
changes along the curve.

**The profile.** Where the ratio is constant, a grade line of the reference is one of the derived track, and a
vertical curve is projected as it is: the longest symmetric curve about its projected VPI between its
projected ends. Elsewhere the derived track has vertical curves that touch, so its gradient never turns
sharply:

- a transition on a grade is one vertical curve from its begin to its end, whose radius is in the thousands or
  tens of thousands of metres on a main line;
- a joint where the plan goes from a straight into an arc with no transition is rounded by a curve of at most
  2 m (JOINT_REACH_M to each side);
- a vertical curve of the reference with a joint or a transition under it is cut at the joints.

Each such curve has its VPI at `2·h(middle) − (h(begin) + h(end)) / 2`, which gives a parabola back exactly. A
curve that strays more than STRAY_TOL_M from the reference is halved. A curve of the plan on a level reference
changes nothing (GROUP_MIN_M).

**Whose points.** A VPI the derivation adds is `VPI.derived`. Of the pieces of a cut curve, the one nearest to
the reference's VPI stands for it and is not. A reference that is itself derived hands its flags on. Pure: no
I/O.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from coypu_design.alignment.alignment_design import VPI, AlignmentDesign, ChainageBreak
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve

STRAY_TOL_M: Final = 0.001
"""How far the derived profile may stray from the true height before a curve is halved."""
GROUP_MIN_M: Final = 2e-5
"""A curve of the plan whose whole effect on the height is below this changes nothing."""
JOINT_TOL_M: Final = 1e-4
"""A point a derived reference has beside a joint of its plan marks that joint within this height."""
JOINT_REACH_M: Final = 1.0
JOINT_REACH_MIN_M: Final = 0.25
"""The longest and the shortest reach of the rounding of a joint, to each side of it."""
ROUND_TOL_M: Final = 5e-4
"""How far the rounding of a joint may move the height there, down to its shortest reach."""
KNOT_GAP_M: Final = 0.2
"""Two ends of vertical curves nearer than this to each other are one."""
POINT_GAP_M: Final = 0.2
"""A derived point nearer than this to the cut of a partial track is left out."""
HALVE_MIN_M: Final = 1.0
"""No curve is halved into shorter ones."""
_ROUNDS: Final = 5
_BLOSS_PEAK: Final = 1.5
"""The steepest change of curvature of a Bloss transition, as a multiple of a clothoid's."""
_TINY_TURN: Final = 1e-5
"""A turn of the gradient beside a transition that the transition's own curve takes in."""
_FLAT: Final = 1e-12

Project = Callable[[np.ndarray], np.ndarray]
"""Reference stations to stations of the derived track."""


@dataclass(frozen=True)
class _Region:
    """A stretch over which the derived profile is a row of touching vertical curves: their ends in reference
    stations, the joints rounded in it (each the middle of one curve), and the plain VPIs of the reference
    that stay corners."""

    knots: tuple[float, ...]
    joints: tuple[tuple[float, float], ...]  # (station, reach)
    corners: tuple[int, ...]


def _turn(segment) -> float:
    """The larger of the segment's curvatures times its length: at least its change of bearing."""
    return max(abs(segment.curvature_start), abs(segment.curvature_end)) * segment.length


def _plan(
    reference: Alignment, spacing: float, held: list[float]
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """The transitions (begin, end) under which the ratio of the two lengths changes, and the joints (station,
    reach) at which it jumps. A transition's end takes the place of a curve's end that a derived reference
    has beside it (`held`), so that the curves of a chain of tracks lie opposite each other."""
    horizontal, vertical = reference.horizontal, reference.vertical
    assert horizontal is not None
    stations = [float(s) for s in horizontal.stations]
    segments = horizontal.segments
    transitions: list[tuple[float, float]] = []
    joints: list[tuple[float, float]] = []
    i = 0
    while i < len(segments):
        if segments[i].kind == "line":
            i += 1
            continue
        j = i
        while j < len(segments) and segments[j].kind != "line":
            j += 1
        lo, hi = stations[i], stations[j]
        inner = vertical.pvi_stations[(vertical.pvi_stations > lo) & (vertical.pvi_stations < hi)]
        grade = float(np.abs(vertical.gradient(np.concatenate([np.linspace(lo, hi, 9), inner]))).max())
        if spacing * grade * sum(_turn(segment) for segment in segments[i:j]) >= GROUP_MIN_M:
            for k in range(i, j):
                if segments[k].kind != "arc":
                    change = abs(segments[k].curvature_end - segments[k].curvature_start)
                    rate = _BLOSS_PEAK * spacing * grade * change / segments[k].length
                    near = math.sqrt(2.0 * JOINT_TOL_M / rate) if rate > 0.0 else 0.0
                    transitions.append(
                        (_snapped(stations[k], held, near), _snapped(stations[k + 1], held, near))
                    )
            for k in range(i, j + 1):
                before = segments[k - 1].curvature_end if k > i else 0.0
                after = segments[k].curvature_start if k < j else 0.0
                turn = spacing * grade * abs(after - before)
                beside = (k > i and segments[k - 1].kind != "arc") or (k < j and segments[k].kind != "arc")
                if turn <= (_TINY_TURN if beside else 0.0):
                    continue
                reach = min(JOINT_REACH_M, max(JOINT_REACH_MIN_M, 4.0 * ROUND_TOL_M / turn))
                if k > i:
                    reach = min(reach, 0.4 * segments[k - 1].length)
                if k < j:
                    reach = min(reach, 0.4 * segments[k].length)
                joints.append((stations[k], reach))
        i = j
    return transitions, joints


def _snapped(station: float, held: list[float], near: float) -> float:
    best = min(held, key=lambda s: abs(s - station), default=math.inf)
    return best if abs(best - station) <= near else station


def _regions(
    transitions: list[tuple[float, float]],
    joints: list[tuple[float, float]],
    curves: list[tuple[int, float, float]],
    plain: list[tuple[int, float]],
    ends: tuple[float, float],
) -> tuple[list[_Region], set[int]]:
    """The stretches of touching curves, and the vertical curves of the reference they take in. `plain` are
    the inner VPIs of the reference without a curve, and `ends` its first and last VPI's stations."""
    first, last = ends
    joints = [
        (s, reach)
        for s, reach in joints
        if first + reach < s < last - reach and not any(abs(p - s) <= reach for _, p in plain)
    ]
    marked = [(max(lo, first), min(hi, last)) for lo, hi in transitions if lo < last and hi > first]
    marked += [(s - reach, s + reach) for s, reach in joints]
    taken = [(i, a, b) for i, a, b in curves if any(lo < b and a < hi for lo, hi in marked)]
    spans = sorted(marked + [(a, b) for _, a, b in taken])
    merged: list[list[tuple[float, float]]] = []
    reached = -math.inf
    for span in spans:
        if merged and span[0] <= reached:
            merged[-1].append(span)
        else:
            merged.append([span])
        reached = max(reached, span[1])
    regions = []
    for group in merged:
        lo, hi = min(s for s, _ in group), max(e for _, e in group)
        rounded = tuple((s, reach) for s, reach in joints if lo <= s <= hi)
        corners = tuple(i for i, s in plain if lo < s < hi)
        fixed = {lo, hi, *(s for i, s in plain if i in corners)}
        fixed |= {s + sign * reach for s, reach in rounded for sign in (-1.0, 1.0)}
        knots = sorted(fixed)
        for s in sorted({s for span in group for s in span} - fixed):
            under = any(abs(s - at) < reach for at, reach in rounded)
            if not under and min(abs(s - k) for k in knots) >= KNOT_GAP_M:
                knots.append(s)
        regions.append(_Region(tuple(sorted(knots)), rounded, corners))
    return regions, {i for i, _, _ in taken}


def _is_joint(region: _Region, a: float, b: float) -> float | None:
    """The station of the joint that the curve from `a` to `b` rounds, or None."""
    return next((s for s, _ in region.joints if a < s < b and b - a <= 2.0 * JOINT_REACH_M + 1e-6), None)


def projected_vpis(
    reference: AlignmentDesign, alignment: Alignment, spacing: float, project: Project
) -> tuple[tuple[VPI, ...], tuple[ChainageBreak, ...]]:
    """The derived track's VPIs and chainage breaks (module docstring). `alignment` is the evaluated
    reference, `spacing` the largest distance of the tracks, `project` maps reference stations to the
    derived track's."""
    vpis, breaks = reference.vpis, reference.chainage_breaks
    if not vpis:
        return (), _breaks(breaks, project)
    vertical = alignment.vertical
    stations = [v.station for v in vpis]
    halves = vertical.curve_half_lengths()
    curves = [
        (i, stations[i] - float(halves[i]), stations[i] + float(halves[i]))
        for i in range(1, len(vpis) - 1)
        if halves[i] > 0.0
    ]
    curved = {i for i, _, _ in curves}
    plain = [(i, stations[i]) for i in range(1, len(vpis) - 1) if i not in curved]
    held = [s for i, a, b in curves if vpis[i].derived for s in (a, b)]
    transitions, joints = _plan(alignment, spacing, held)
    regions, taken = _regions(transitions, joints, curves, plain, (stations[0], stations[-1]))
    kept = [(i, a, b) for i, a, b in curves if i not in taken]
    solid = [i for i in range(len(vpis)) if i not in curved]
    # the parts of the profile that are no row of touching curves
    fixed = np.array([*(stations[i] for i in solid), *(s for i, a, b in kept for s in (a, stations[i], b))])
    at = project(fixed)
    points = [(vpis[i], float(s), 0.0) for i, s in zip(solid, at, strict=False)]
    for k, (i, _, _) in enumerate(kept):
        a, middle, b = (float(s) for s in at[len(solid) + 3 * k : len(solid) + 3 * k + 3])
        points.append((vpis[i], middle, min(middle - a, b - middle)))
    owners = [(i, a, b) for i, a, b in curves if i in taken]
    profile = _finished(points)
    for turn in range(_ROUNDS if regions else 0):
        rows = [_row(region, vpis, owners, vertical, project) for region in regions]
        profile = _finished(points + [point for row in rows for point in row])
        if turn == _ROUNDS - 1:
            break
        regions, halved = _halved(regions, profile, vertical, project)
        if not halved:
            break
    return profile, _breaks(breaks, project)


def _row(
    region: _Region,
    vpis: tuple[VPI, ...],
    owners: list[tuple[int, float, float]],
    vertical: VerticalAlignment,
    project: Project,
) -> list[tuple[VPI, float, float]]:
    """The touching curves of a region as (VPI with its height, station, half length)."""
    knots = np.array(region.knots)
    middles = 0.5 * (knots[:-1] + knots[1:])
    rounded = [_is_joint(region, a, b) for a, b in zip(knots, knots[1:], strict=False)]
    asked = np.where([s is None for s in rounded], middles, [s if s is not None else 0.0 for s in rounded])
    at = project(np.concatenate([knots, asked]))
    ends, inner = at[: len(knots)], at[len(knots) :]
    levels, tops = vertical.elevation(knots), vertical.elevation(asked)
    owner: dict[int, int] = {}
    for i, a, b in owners:
        own = [k for k, m in enumerate(middles) if a < m < b and k not in owner]
        own = [k for k in own if rounded[k] is None] or own
        if own:
            owner[min(own, key=lambda k: abs(middles[k] - vpis[i].station))] = i
    out = []
    for k in range(len(middles)):
        a, b = float(ends[k]), float(ends[k + 1])
        half, middle = 0.5 * (b - a), 0.5 * (a + b)
        t = (float(inner[k]) - a) / (b - a)
        chord = float(levels[k] + (levels[k + 1] - levels[k]) * t)
        if rounded[k] is None:  # the parabola through both ends and the true height between them
            height = 0.5 * float(levels[k] + levels[k + 1]) + (float(tops[k]) - chord) / (2.0 * t * (1.0 - t))
        else:  # the two grades meet at the joint, which lies a little beside the middle
            height = 0.5 * float(levels[k] + levels[k + 1]) + (float(tops[k]) - chord) / (
                2.0 * min(t, 1.0 - t)
            )
        source = vpis[owner[k]] if k in owner else VPI(middle, height, derived=True)
        out.append((replace(source, height=height), middle, half))
    return out


def _finished(points: list[tuple[VPI, float, float]]) -> tuple[VPI, ...]:
    """The VPIs in station order, each with the radius its half length and its two grades give."""
    ordered = sorted(points, key=lambda p: p[1])
    out = []
    for k, (vpi, station, half) in enumerate(ordered):
        radius = None
        if half > 0.0 and 0 < k < len(ordered) - 1:
            (before, s0, _), (after, s1, _) = ordered[k - 1], ordered[k + 1]
            change = abs(
                (after.height - vpi.height) / (s1 - station) - (vpi.height - before.height) / (station - s0)
            )
            radius = 2.0 * half / change if change > _FLAT else (None if vpi.derived else vpi.radius)
        out.append(replace(vpi, station=station, radius=radius))
    return tuple(out)


def _halved(
    regions: list[_Region], profile: tuple[VPI, ...], vertical: VerticalAlignment, project: Project
) -> tuple[list[_Region], bool]:
    """The regions with each curve halved that strays more than STRAY_TOL_M, and whether there was one."""
    heights = np.array([v.height for v in profile])
    stations = np.array([v.station for v in profile])
    grades = np.diff(heights) / np.diff(stations)
    found = VerticalAlignment(
        stations,
        heights,
        tuple(
            VerticalCurve(v.station, v.radius * abs(float(grades[k] - grades[k - 1])), "circular", v.radius)
            for k, v in enumerate(profile)
            if v.radius is not None and 0 < k < len(profile) - 1
        ),
    )
    asked = [
        np.linspace(a, b, 9)
        for region in regions
        for a, b in zip(region.knots, region.knots[1:], strict=False)
    ]
    flat = np.concatenate(asked)
    stray = (
        np.abs(found.elevation(project(flat)) - vertical.elevation(flat)).reshape(len(asked), 9).max(axis=1)
    )
    out, any_halved, n = [], False, 0
    for region in regions:
        knots = list(region.knots)
        for a, b in zip(region.knots, region.knots[1:], strict=False):
            far, n = float(stray[n]), n + 1
            if far > STRAY_TOL_M and b - a >= 2.0 * HALVE_MIN_M and _is_joint(region, a, b) is None:
                knots.append(0.5 * (a + b))
                any_halved = True
        out.append(replace(region, knots=tuple(sorted(knots))))
    return out, any_halved


def _breaks(breaks: tuple[ChainageBreak, ...], project: Project) -> tuple[ChainageBreak, ...]:
    if not breaks:
        return ()
    at = project(np.array([b.station for b in breaks]))
    return tuple(replace(b, station=float(s)) for b, s in zip(breaks, at, strict=True))
