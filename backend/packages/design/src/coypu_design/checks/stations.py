"""Building rules of a track's plan and profile in a station and along a platform (T-285).

A design's station ranges (`DocumentView.station_ranges`) and the platforms along it (`platforms.along`) are
where these limits apply. Each is `optional`: a pack without the limit runs no check.

- `radius.station.min`: the least radius of an arc over a station range;
- `gradient.station.max`: the steepest grade there;
- `track_spacing.station_min`: the least distance to a parallel track there, measured as `track_spacing.min`
  measures it (`spacing.partners`), square to the sampled track;
- `radius.at_platform.min`: the least radius along a platform, or `radius.at_short_platform.min` along one no
  longer than `platform.short_length.max`;
- `gradient.at_platform.max`: the steepest grade along a platform.

The radius and the grade over a range are read from the alignment's elements: the largest curvature and the
largest grade of the stretches that lie in it, sampled at their ends and every metre between.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

import numpy as np

from coypu_design.checks import spacing
from coypu_design.checks.clearance import band_speed
from coypu_design.checks.issues import Issue
from coypu_design.checks.platforms import along, runs
from coypu_design.checks.registry import ALIGNMENT_ONLY, Check, Context, register, view_station_ranges

ALIGNMENT: Final = "alignment"
CLEARANCE: Final = "clearance"
STATION_RADIUS: Final = "radius.station.min"
STATION_GRADE: Final = "gradient.station.max"
STATION_SPACING: Final = "track_spacing.station_min"
PLATFORM_RADIUS: Final = "radius.at_platform.min"
SHORT_RADIUS: Final = "radius.at_short_platform.min"
SHORT_LENGTH: Final = "platform.short_length.max"
PLATFORM_GRADE: Final = "gradient.at_platform.max"
STEP_M: Final = 1.0
LENGTH_TOLERANCE_M: Final = 5e-4
GRADE_TOLERANCE: Final = 1e-6  # ‰
STRAIGHT: Final = 1e-9  # 1/m: a smaller curvature is a straight
INSIDE_M: Final = 1e-6
READS: Final = frozenset({"alignment_design", "object"})


def _samples(breaks: np.ndarray, a: float, b: float) -> np.ndarray:
    """Stations of [a, b]: its ends, every `STEP_M`, and just inside each side of every break in it."""
    inner = breaks[(breaks > a) & (breaks < b)]
    parts = [np.arange(a, b, STEP_M), [b], inner - INSIDE_M, inner + INSIDE_M]
    return np.unique(np.clip(np.concatenate(parts), a, b))


def _clipped(ctx: Context, design_id: str, a: float, b: float) -> tuple[float, float] | None:
    """[a, b] on the design; None when nothing of it is left."""
    ev = ctx.view.evaluation(design_id)
    assert ev is not None
    a, b = max(a, ev.alignment.station_start), min(b, ev.alignment.station_end)
    return (a, b) if b - a > INSIDE_M else None


def _radius_issue(
    ctx: Context, check: str, limit_name: str, design_id: str, a: float, b: float, objects: tuple[str, ...]
) -> Iterator[Issue]:
    """One issue when the sharpest curvature over [a, b] is below the limit, over the stations that are."""
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    limit = ctx.given(limit_name, mode, speed)
    ev = ctx.view.evaluation(design_id)
    clipped = _clipped(ctx, design_id, a, b)
    if limit is None or limit <= 0.0 or ev is None or clipped is None:
        return
    horizontal = ev.alignment.horizontal
    stations = _samples(horizontal.stations, *clipped)
    kappa = np.abs(horizontal.curvature(stations))
    radius = np.where(kappa > STRAIGHT, 1.0 / np.maximum(kappa, STRAIGHT), np.inf)
    sharp = np.flatnonzero(radius < limit - LENGTH_TOLERANCE_M)
    worst = int(np.argmin(radius))
    rule = ctx.rule(limit_name, mode, speed)
    at = float(stations[worst])
    ctx.measured(check, rule, radius[worst], limit, least=True, unit="m", design=design_id, s_from=at)
    if sharp.size == 0:
        return
    yield Issue.make(
        check,
        ALIGNMENT,
        objects=(*objects, design_id),
        s_from=float(stations[sharp[0]]),
        s_to=float(stations[sharp[-1]]),
        value=float(radius[worst]),
        limit=limit,
        unit="m",
        args={
            "design": design_id,
            "at": float(stations[worst]),
            **({"object": objects[0]} if objects else {}),
        },
        rule=rule,
    )


def _grade_issue(
    ctx: Context, check: str, design_id: str, a: float, b: float, objects: tuple[str, ...]
) -> Iterator[Issue]:
    """One issue when the steepest grade over [a, b] is above the limit, over the stations that are."""
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    limit = ctx.given(check, mode, speed)
    ev = ctx.view.evaluation(design_id)
    clipped = _clipped(ctx, design_id, a, b)
    if limit is None or ev is None or clipped is None:
        return
    vertical = ev.alignment.vertical
    half = vertical.curve_half_lengths()
    breaks = np.concatenate([vertical.pvi_stations - half, vertical.pvi_stations + half])
    stations = _samples(breaks, *clipped)
    grade = np.abs(vertical.gradient(stations)) * 1000.0
    steep = np.flatnonzero(grade > limit + GRADE_TOLERANCE)
    worst = int(np.argmax(grade))
    rule = ctx.rule(check, mode, speed)
    at = float(stations[worst])
    ctx.measured(check, rule, grade[worst], limit, least=False, unit="‰", design=design_id, s_from=at)
    if steep.size == 0:
        return
    yield Issue.make(
        check,
        ALIGNMENT,
        objects=(*objects, design_id),
        s_from=float(stations[steep[0]]),
        s_to=float(stations[steep[-1]]),
        value=float(grade[worst]),
        limit=limit,
        unit="‰",
        args={
            "design": design_id,
            "at": float(stations[worst]),
            **({"object": objects[0]} if objects else {}),
        },
        rule=rule,
    )


def _station_radius(ctx: Context, design_id: str) -> Iterator[Issue]:
    if ctx.touches(design_id):
        for a, b in view_station_ranges(ctx.view, design_id):
            yield from _radius_issue(ctx, STATION_RADIUS, STATION_RADIUS, design_id, a, b, ())


def _station_grade(ctx: Context, design_id: str) -> Iterator[Issue]:
    if ctx.touches(design_id):
        for a, b in view_station_ranges(ctx.view, design_id):
            yield from _grade_issue(ctx, STATION_GRADE, design_id, a, b, ())


def _within(stations: np.ndarray, ranges: tuple[tuple[float, float], ...]) -> np.ndarray:
    inside = np.zeros(len(stations), dtype=bool)
    for a, b in ranges:
        inside |= (stations >= a - INSIDE_M) & (stations <= b + INSIDE_M)
    return inside


def _station_spacing(ctx: Context, design_id: str) -> Iterator[Issue]:
    """The samples of a pair that lie in a station range of either track."""
    ranges = view_station_ranges(ctx.view, design_id)
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    limit = ctx.given(STATION_SPACING, mode, speed)
    if limit is None:
        return
    for other in spacing.partners(ctx, design_id):
        theirs = view_station_ranges(ctx.view, other)
        if not ranges and not theirs:
            continue
        pair = spacing._Pair(ctx, design_id, other)
        pair.measure_all()
        samples = pair.samples
        inside = _within(samples.stations, ranges) | _within(samples.feet, theirs)
        inside &= samples.counted & pair.compared()
        rule = ctx.rule(STATION_SPACING, mode, speed)
        if inside.any():
            near = int(np.argmin(np.where(inside, samples.spacing, np.inf)))
            place = {"design": design_id, "s_from": samples.stations[near]}
            ctx.measured(STATION_SPACING, rule, samples.spacing[near], limit, least=True, unit="m", **place)
        below = inside & (samples.spacing < limit - LENGTH_TOLERANCE_M)
        for first, last in runs(below):
            worst = first + int(np.argmin(samples.spacing[first : last + 1]))
            yield Issue.make(
                STATION_SPACING,
                CLEARANCE,
                objects=tuple(sorted((design_id, other))),
                s_from=float(samples.stations[first]),
                s_to=float(samples.stations[last]),
                value=float(samples.spacing[worst]),
                limit=limit,
                unit="m",
                args={"design": design_id, "other": other, "at": float(samples.stations[worst])},
                rule=rule,
            )


def _platform_radius(ctx: Context, design_id: str) -> Iterator[Issue]:
    mode, speed = ctx.view.mode(design_id), band_speed(ctx, design_id)
    short = ctx.given(SHORT_LENGTH, mode, speed)
    has_short = ctx.given(SHORT_RADIUS, mode, speed) is not None
    for item in along(ctx, design_id):
        is_short = has_short and short is not None and item.length <= short + LENGTH_TOLERANCE_M
        name = SHORT_RADIUS if is_short else PLATFORM_RADIUS
        yield from _radius_issue(ctx, PLATFORM_RADIUS, name, design_id, item.s_from, item.s_to, item.objects)


def _platform_grade(ctx: Context, design_id: str) -> Iterator[Issue]:
    for item in along(ctx, design_id):
        yield from _grade_issue(ctx, PLATFORM_GRADE, design_id, item.s_from, item.s_to, item.objects)


def _check(check: str, family: str, reads: frozenset[str], fn, *, live: bool) -> Check:
    return register(Check(check, family, reads, (check,), live, fn, optional=True))


RADIUS = _check(STATION_RADIUS, ALIGNMENT, ALIGNMENT_ONLY, _station_radius, live=True)
GRADE = _check(STATION_GRADE, ALIGNMENT, ALIGNMENT_ONLY, _station_grade, live=True)
SPACING = _check(STATION_SPACING, CLEARANCE, ALIGNMENT_ONLY, _station_spacing, live=False)
AT_PLATFORM = _check(PLATFORM_RADIUS, ALIGNMENT, READS, _platform_radius, live=False)
GRADE_AT_PLATFORM = _check(PLATFORM_GRADE, ALIGNMENT, READS, _platform_grade, live=False)
