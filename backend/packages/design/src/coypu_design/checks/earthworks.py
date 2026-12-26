"""Earthworks and drainage checks (T-203 Part B, family `earthworks`, full runs only).

They read a design's corridor build (T-179): the cross-sections the sweep made, with their daylight links and
their formation links. A design with no current build reports `checks.corridor_not_built`, never a pass. They
are not span-local: the checks run in `checks.run` over the whole corridor, so a live run leaves them out.

**Slopes.** A cut or fill slope is a daylight link `slope` (`daylight.<side>.<cut|fill>.<j>`). Its rise over
its run is `rise / run` in the section's own (offset, height) plane, so a section's steepest slope on a side
is the largest of those. The pack's `cut_slope.max` and `fill_slope.max` are the same ratio, rise per run (a
`1:2` slope is 0.5, which `1:1.5` in the section file's `slope` is the steeper of). A slope is steeper than
the limit when its rise per run is above it. A run of sections with a steeper slope gives one issue, from its
first station to its last, valued at the steepest slope in it.

**Formation.** A section's formation width is the offset between the outermost ends of its `formation` links,
the datum the sweep builds the earthworks on. A width below `formation.min_width` gives one issue per run of
such sections, valued at the narrowest.

**Drainage.** Each side of a section has its own drainage level: the lowest point of its ditch on that side
when it has one (the side drain's invert), else of its formation edge on that side. The two sides are never
mixed. Between two neighbouring sections a side's level falls or rises at `|Δh| / Δs` per mille. A run of gaps
flatter than `drainage_gradient.min` on one side gives one issue when it is longer than
`drainage.flat_length.max`, valued at its length, with that side in its args.

**Not built, and bound designs (T-261).** A design with no current build reports each check not checked with
`checks.corridor_not_built`, naming the design. A design with no regions of its own that another design's
regions bind as a target (a double track's other track) is swept in that design's corridor: its checks are
the owner's, so it reports nothing of its own, and an owner without a build reports itself, by name.

**Double track (T-261).** A section that names its other track records, at each station, the spacing its
region declares and the bound track's real offset. Where the real offset differs from the declared spacing on
the declared side by more than 5 mm, a run of such sections gives one warning, valued at the largest
difference, with the declared spacing in its args (`earthworks.double_track`). A track bound on the other
side differs by about twice the spacing. Sections where the line misses the bound track break a run. A
section that only binds a role is compared with its `track_spacing` parameter (T-317). The check reads no
limit; a design without a build gives no entry for it.

**Unmet targets (T-262).** A section whose point aims at a line the section line does not meet there (flag 64,
T-260) names that target. Each run of consecutive sections of one region that miss one target gives one
warning, from its first station to its last, with the target's name and the region's number (from 1) in its
args (`earthworks.target_missing`): the ranges `corridor.build` notes as `section.target_missing`, split by
target and region. A stretch where the section line misses a track the region binds, a second track that
begins or ends inside it, is one too, with the role as the target (T-317). The check reads no limit; a design
without a build gives no entry for it.

A section with no ground (flag 1) or inside a structure's cleared range (flag 32) has no earthworks to check,
and breaks a run. So does a side that daylights in fill there (a `daylight.<side>.fill.<j>` link, ADR 0021 §2,
T-252): that side drains over its slope. In cut, the side's ditch invert, or its formation edge where it has
no ditch, is checked as before."""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Final

import numpy as np

from coypu_design.checks.clearance import band_speed
from coypu_design.checks.issues import Issue
from coypu_design.checks.registry import Check, Context, register, view_bound_by, view_corridor_reason
from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.sections.evaluate import CrossSection
from coypu_design.sections.second_track import (
    SPACING,
    SPACING_TOLERANCE_M,
    facts_of,
    missing_spans,
    row_of,
)
from coypu_design.sections.sweep import Corridor

FAMILY: Final = "earthworks"
CORRIDOR_NOT_BUILT: Final = "checks.corridor_not_built"
CUT_CHECK: Final = "earthworks.cut_slope"
FILL_CHECK: Final = "earthworks.fill_slope"
FORMATION_CHECK: Final = "earthworks.formation"
DRAINAGE_CHECK: Final = "drainage.gradient"
CUT_LIMIT: Final = "cut_slope.max"
FILL_LIMIT: Final = "fill_slope.max"
FORMATION_LIMIT: Final = "formation.min_width"
DRAINAGE_LIMIT: Final = "drainage_gradient.min"
FLAT_LIMIT: Final = "drainage.flat_length.max"
DOUBLE_TRACK_CHECK: Final = "earthworks.double_track"
TARGET_MISSING_CHECK: Final = "earthworks.target_missing"
UNBUILT: Final = FLAG_NO_GROUND | FLAG_STRUCTURE
SLOPE_CODE: Final = "slope"
FORMATION_CODES: Final = frozenset({"formation"})
DITCH_CODES: Final = frozenset({"ditch"})
SIDES: Final = ("L", "R")
FILL_KIND: Final = "fill"
SLOPE_TOLERANCE: Final = 1e-9  # a ratio: rise per run
WIDTH_TOLERANCE_M: Final = 1e-3
PER_MILLE: Final = 1000.0


def _built(ctx: Context, check: str, design_id: str) -> Corridor | None:
    """The design's corridor, or None after reporting the check as not checked for want of a build, naming
    the design. A design another one's regions bind reports nothing of its own (T-261): the owner's build
    sweeps it, and an owner without one reports itself. The reason says whether none is built, the one
    built is out of date, or a terrain is not available (T-317)."""
    corridor = ctx.corridor(design_id)
    if corridor is None and view_bound_by(ctx.view, design_id) is None:
        ctx.not_checked(check, CORRIDOR_NOT_BUILT, view_corridor_reason(ctx.view, design_id), (design_id,))
    return corridor


def _kind_of(key: str) -> str:
    """The kind of a daylight link's key, `daylight.<side>.<cut|fill>.<j>`: `cut` or `fill`, else empty."""
    parts = key.split(".")
    return parts[2] if len(parts) == 4 and parts[0] == "daylight" else ""


def _steepest(section: CrossSection, kind: str) -> float:
    """The steepest slope of a section on the `kind` side, as rise per run; NaN where it has none."""
    best = math.nan
    offset, height = section.offset, section.height
    for (a, b), code, key in zip(section.links, section.link_code, section.link_key, strict=True):
        if code != SLOPE_CODE or _kind_of(key) != kind:
            continue
        run = abs(float(offset[b]) - float(offset[a]))
        if run <= 0.0:
            continue
        rise = abs(float(height[b]) - float(height[a])) / run
        best = rise if math.isnan(best) else max(best, rise)
    return best


def _ends(section: CrossSection, codes: frozenset[str]) -> np.ndarray:
    """The point indices at the ends of the section's links with one of `codes`."""
    mask = np.array([code in codes for code in section.link_code], dtype=bool)
    if not mask.any():
        return np.zeros(0, dtype=np.int64)
    return np.unique(np.asarray(section.links)[mask].ravel())


def _runs(mask: np.ndarray) -> Iterator[tuple[int, int]]:
    """The first and last index of each run of consecutive `True` values."""
    padded = np.concatenate([[False], mask, [False]]).astype(np.int8)
    edges = np.diff(padded)
    for first, after in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True):
        yield int(first), int(after) - 1


def _say(
    ctx: Context,
    check: str,
    limit_name: str,
    speed: float | None,
    stations: np.ndarray,
    values: np.ndarray,
    limit: float,
    design_id: str,
    *,
    unit: str,
    least: bool,
) -> None:
    """Say the worst of a check's values along a corridor (T-293); nothing where every one is NaN."""
    if ctx.record is None or not np.isfinite(values).any():
        return
    at = int(np.nanargmin(values) if least else np.nanargmax(values))
    rule = ctx.rule(limit_name, ctx.view.mode(design_id), speed)
    place = {"design": design_id, "s_from": stations[at]}
    ctx.measured(check, rule, values[at], limit, least=least, unit=unit, **place)


def _slope(ctx: Context, design_id: str, check: str, kind: str, limit_name: str) -> Iterator[Issue]:
    mode = ctx.view.mode(design_id)
    speed = band_speed(ctx, design_id)
    limit = ctx.limit(check, limit_name, mode, speed)
    if limit is None:
        return
    corridor = _built(ctx, check, design_id)
    if corridor is None:
        return
    stations = corridor.stations
    steepest = np.array([_steepest(section, kind) for section in corridor.sections], dtype=np.float64)
    _say(ctx, check, limit_name, speed, stations, steepest, limit, design_id, unit="", least=False)
    steep = np.nan_to_num(steepest, nan=-math.inf) > limit + SLOPE_TOLERANCE
    for first, last in _runs(steep):
        window = steepest[first : last + 1]
        at = first + int(np.argmax(window))
        yield Issue.make(
            check,
            FAMILY,
            objects=(design_id,),
            s_from=float(stations[first]),
            s_to=float(stations[last]),
            value=float(steepest[at]),
            limit=limit,
            unit="",
            args={"design": design_id, "at": float(stations[at]), "kind": kind},
            rule=ctx.rule(limit_name, mode, speed),
        )


def _cut(ctx: Context, design_id: str) -> Iterator[Issue]:
    yield from _slope(ctx, design_id, CUT_CHECK, "cut", CUT_LIMIT)


def _fill(ctx: Context, design_id: str) -> Iterator[Issue]:
    yield from _slope(ctx, design_id, FILL_CHECK, "fill", FILL_LIMIT)


def _formation(ctx: Context, design_id: str) -> Iterator[Issue]:
    mode = ctx.view.mode(design_id)
    speed = band_speed(ctx, design_id)
    limit = ctx.limit(FORMATION_CHECK, FORMATION_LIMIT, mode, speed)
    if limit is None:
        return
    corridor = _built(ctx, FORMATION_CHECK, design_id)
    if corridor is None:
        return
    stations = corridor.stations
    width = np.full(len(corridor.sections), np.nan)
    for i, section in enumerate(corridor.sections):
        ends = _ends(section, FORMATION_CODES)
        if section.flags & UNBUILT or len(ends) < 2:
            continue
        offsets = section.offset[ends]
        width[i] = float(offsets.max() - offsets.min())
    _say(
        ctx, FORMATION_CHECK, FORMATION_LIMIT, speed, stations, width, limit, design_id, unit="m", least=True
    )
    narrow = np.nan_to_num(width, nan=math.inf) < limit - WIDTH_TOLERANCE_M
    for first, last in _runs(narrow):
        window = width[first : last + 1]
        at = first + int(np.argmin(window))
        yield Issue.make(
            FORMATION_CHECK,
            FAMILY,
            objects=(design_id,),
            s_from=float(stations[first]),
            s_to=float(stations[last]),
            value=float(width[at]),
            limit=limit,
            unit="m",
            args={"design": design_id, "at": float(stations[at])},
            rule=ctx.rule(FORMATION_LIMIT, mode, speed),
        )


def _side_of(key: str) -> str:
    """The side mark of a link's key: `L` or `R` in `<id>.<L|R>.<j>` and in `daylight.<L|R>.<cut|fill>.<j>`,
    else empty."""
    parts = key.split(".")
    return parts[1] if len(parts) >= 3 and parts[1] in SIDES else ""


def _ends_on(section: CrossSection, codes: frozenset[str], side: str) -> np.ndarray:
    """The point indices at the ends of the section's links with one of `codes` on `side`."""
    picked = [
        link
        for link, code, key in zip(section.links, section.link_code, section.link_key, strict=True)
        if code in codes and _side_of(key) == side
    ]
    if not picked:
        return np.zeros(0, dtype=np.int64)
    return np.unique(np.asarray(picked, dtype=np.int64).ravel())


def in_fill(section: CrossSection, side: str) -> bool:
    """Whether the section daylights in fill on `side`: it has a fill daylight link there."""
    return any(_kind_of(key) == FILL_KIND and _side_of(key) == side for key in section.link_key)


def _level(section: CrossSection, side: str) -> float:
    """The drainage invert of one side of a section: the lowest point of its ditch on that side when it has
    one, else of its formation edge on that side. NaN without either, and where the side is in fill, which
    drains over its slope. The other side is never read."""
    if section.flags & UNBUILT or in_fill(section, side):
        return math.nan
    for codes in (DITCH_CODES, FORMATION_CODES):
        ends = _ends_on(section, codes, side)
        if len(ends):
            return float(section.height[ends].min())
    return math.nan


def _drainage(ctx: Context, design_id: str) -> Iterator[Issue]:
    mode = ctx.view.mode(design_id)
    speed = band_speed(ctx, design_id)
    gradient_min = ctx.limit(DRAINAGE_CHECK, DRAINAGE_LIMIT, mode, speed)
    flat_max = ctx.limit(DRAINAGE_CHECK, FLAT_LIMIT, mode, speed)
    if gradient_min is None or flat_max is None:
        return
    corridor = _built(ctx, DRAINAGE_CHECK, design_id)
    if corridor is None:
        return
    stations = corridor.stations
    gaps = np.diff(stations)
    for side in SIDES:
        levels = np.array([_level(section, side) for section in corridor.sections], dtype=np.float64)
        with np.errstate(divide="ignore", invalid="ignore"):
            per_mille = np.abs(np.diff(levels)) / gaps * PER_MILLE
        drained = np.isfinite(per_mille) & (gaps > 0.0)
        if drained.any():
            ctx.applied(DRAINAGE_CHECK, ctx.rule(FLAT_LIMIT, mode, speed))
        flat = drained & (per_mille < gradient_min)
        for first, last in _runs(flat):
            s_from, s_to = float(stations[first]), float(stations[last + 1])
            length = s_to - s_from
            place = {"design": design_id, "s_from": s_from, "s_to": s_to}
            rule = ctx.rule(FLAT_LIMIT, mode, speed)
            ctx.measured(DRAINAGE_CHECK, rule, length, flat_max, least=False, unit="m", **place)
            if length <= flat_max:
                continue
            yield Issue.make(
                DRAINAGE_CHECK,
                FAMILY,
                objects=(design_id,),
                s_from=s_from,
                s_to=s_to,
                value=length,
                limit=flat_max,
                unit="m",
                args={"design": design_id, "gradient_min": gradient_min, "side": side},
                rule=rule,
            )


def _double_track(ctx: Context, design_id: str) -> Iterator[Issue]:
    """The other track against the spacing its section declares, of every double-track section: one whose
    text names no `other_track` keeps the declared spacing, and its volumes are wrong by the difference
    (T-317). Where the track is missing `_target_missing` says so."""
    corridor = ctx.corridor(design_id)
    if corridor is None:
        return
    rows = [row for section in corridor.sections if (row := row_of(section)) is not None]
    held = [row for row in rows if math.isfinite(row.offset)]
    if held:
        worst = max(held, key=lambda row: abs(row.real - row.declared))
        place = {"design": design_id, "s_from": worst.station}
        value = abs(worst.real - worst.declared)
        ctx.measured(DOUBLE_TRACK_CHECK, "", value, SPACING_TOLERANCE_M, least=False, unit="m", **place)
    for fact in facts_of(corridor.sections):
        if fact.kind != SPACING:
            continue
        yield Issue.make(
            DOUBLE_TRACK_CHECK,
            FAMILY,
            objects=(design_id,),
            s_from=fact.s_from,
            s_to=fact.s_to,
            value=fact.difference,
            limit=SPACING_TOLERANCE_M,
            unit="m",
            args={
                "design": design_id,
                "at": fact.at,
                "declared": fact.declared,
                "real": fact.real,
                "role": fact.role,
            },
            severity="warning",
        )


def _target_missing(ctx: Context, design_id: str) -> Iterator[Issue]:
    corridor = ctx.corridor(design_id)
    if corridor is None:
        return
    stations = corridor.stations
    sections = corridor.sections
    ctx.applied(TARGET_MISSING_CHECK)
    names = sorted({name for section in sections for name in section.missing_targets})
    for name in names:
        missing = np.array([name in section.missing_targets for section in sections], dtype=bool)
        for first, last in _runs(missing):
            start = first
            for k in range(first, last + 1):
                if k == last or sections[k + 1].region != sections[start].region:
                    yield _missing_issue(
                        design_id, name, sections[start].region, stations[start], stations[k]
                    )
                    start = k + 1
    members: dict[int, list[CrossSection]] = {}
    for section in sections:
        members.setdefault(section.region, []).append(section)
    for region, held in members.items():
        for role, *_ in held[0].targets:
            for s_from, s_to in missing_spans(held, role):
                yield _missing_issue(design_id, role, region, s_from, s_to)


def _missing_issue(design_id: str, target: str, region: int, s_from: float, s_to: float) -> Issue:
    return Issue.make(
        TARGET_MISSING_CHECK,
        FAMILY,
        objects=(design_id,),
        s_from=float(s_from),
        s_to=float(s_to),
        value=float(s_to) - float(s_from),
        limit=None,
        unit="m",
        args={"design": design_id, "target": target, "region": int(region) + 1},
        severity="warning",
    )


_READS = frozenset({"alignment_design", "corridor"})
CUT = register(Check(CUT_CHECK, FAMILY, _READS, (CUT_LIMIT,), False, _cut))
FILL = register(Check(FILL_CHECK, FAMILY, _READS, (FILL_LIMIT,), False, _fill))
FORMATION = register(Check(FORMATION_CHECK, FAMILY, _READS, (FORMATION_LIMIT,), False, _formation))
DRAINAGE = register(Check(DRAINAGE_CHECK, FAMILY, _READS, (DRAINAGE_LIMIT, FLAT_LIMIT), False, _drainage))
DOUBLE_TRACK = register(Check(DOUBLE_TRACK_CHECK, FAMILY, _READS, (), False, _double_track))
TARGET_MISSING = register(Check(TARGET_MISSING_CHECK, FAMILY, _READS, (), False, _target_missing))
