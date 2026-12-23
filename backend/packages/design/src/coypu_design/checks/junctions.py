"""Junction checks (T-203 Part B, family `alignment`, span-local): the spacing of junctions on one track,
a junction placed in a transition, and a street crossing that overlaps another junction (T-270).

They read the junctions' extents (`objects.JunctionExtent`, the stations each junction occupies on a track,
from its record). A junction is on a design when its extent names the design as its track; a crossover is on
both of its tracks.

**Spacing.** On one track, the junctions in order of their start. The spacing of two neighbours is the
distance from the end of the first to the start of the next, `next.s_from − first.s_to`. A spacing below
`junction_spacing.min` (less 1 mm) is one issue, valued at that spacing. Two junctions that overlap give a
negative spacing, which is below any limit. The issue names both junctions and the track. A street crossing
(a junction one of whose tracks is a street, a design of a mode that is not rail) has no switch and no frog,
so it takes no part in the spacing, on either of its tracks (T-270).

**Street crossing overlap (T-270).** A street crossing whose extent on a rail track overlaps another
junction's extent on that track by more than 1 mm is one issue, valued at the overlap's length, with the
limit 0. It names the crossing, the other junction and the track. Two crossings of one street (the two tracks
of a double line crossing it) meet only on the street, which is not checked, so they give none.

**In transition.** A junction whose extent on its track overlaps a horizontal transition (a clothoid, cubic
parabola or Bloss curve, not a line or a circular arc), a cant ramp (an interval in which the cant changes) or
a vertical curve (its station ± half its length) gives one issue per overlap, valued at the overlap's length.
There is no pack limit: any overlap longer than 1 mm is an issue, and the limit recorded is 0."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

from coypu_design.checks.clearance import band_speed
from coypu_design.checks.issues import Issue
from coypu_design.checks.objects import JunctionExtent
from coypu_design.checks.registry import Check, Context, register
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.line import Line
from coypu_kernel.modes import Mode

FAMILY: Final = "alignment"
SPACING_CHECK: Final = "junction.spacing"
TRANSITION_CHECK: Final = "junction.in_transition"
STREET_OVERLAP_CHECK: Final = "junction.street_crossing_overlap"
SPACING_LIMIT: Final = "junction_spacing.min"
SPACING_TOLERANCE_M: Final = 1e-3
OVERLAP_M: Final = 1e-3
CANT_TOLERANCE_MM: Final = 1e-9


def _on(ctx: Context, design_id: str) -> list[JunctionExtent]:
    """The junction extents on a design, in order of their start (then id)."""
    found = [extent for extent in ctx.junctions() if extent.track == design_id]
    return sorted(found, key=lambda extent: (extent.s_from, extent.id))


def _is_street(ctx: Context, design_id: str) -> bool:
    """Whether a design is a street: a design of a mode that is not rail. A design the view does not hold is
    not one."""
    try:
        return not Mode(ctx.view.mode(design_id)).is_rail
    except (KeyError, ValueError):
        return False


def street_crossings(ctx: Context) -> frozenset[str]:
    """The ids of the junctions one of whose tracks is a street (T-270)."""
    return frozenset(extent.id for extent in ctx.junctions() if _is_street(ctx, extent.track))


def transitions(alignment: Alignment) -> Iterator[tuple[str, float, float]]:
    """The transitions of an alignment, each as (kind, s_from, s_to): its spirals, its cant ramps and its
    vertical
    curves."""
    h = alignment.horizontal
    for segment, a, b in zip(h.segments, h.stations[:-1], h.stations[1:], strict=True):
        if not isinstance(segment, (Line, CircularArc)):
            yield "horizontal", float(a), float(b)
    cant = alignment.cant
    for i, (a, b) in enumerate(zip(cant.stations[:-1], cant.stations[1:], strict=True)):
        if abs(float(cant.cant_mm[i + 1]) - float(cant.cant_mm[i])) > CANT_TOLERANCE_MM:
            yield "cant_ramp", float(a), float(b)
    for curve in alignment.vertical.curves:
        if curve.length > 0.0:
            yield "vertical_curve", curve.station - curve.length / 2.0, curve.station + curve.length / 2.0


def _spacing(ctx: Context, design_id: str) -> Iterator[Issue]:
    mode = ctx.view.mode(design_id)
    speed = band_speed(ctx, design_id)
    limit = ctx.limit(SPACING_CHECK, SPACING_LIMIT, mode, speed)
    if limit is None:
        return
    crossings = street_crossings(ctx)
    on_track = [extent for extent in _on(ctx, design_id) if extent.id not in crossings]
    for first, second in zip(on_track, on_track[1:], strict=False):
        gap = second.s_from - first.s_to
        rule = ctx.rule(SPACING_LIMIT, mode, speed)
        place = {"design": design_id, "s_from": first.s_to, "s_to": second.s_from}
        ctx.measured(SPACING_CHECK, rule, gap, limit, least=True, unit="m", **place)
        if gap >= limit - SPACING_TOLERANCE_M:
            continue
        yield Issue.make(
            SPACING_CHECK,
            FAMILY,
            objects=tuple(sorted((first.id, second.id, design_id))),
            s_from=min(first.s_to, second.s_from),
            s_to=max(first.s_to, second.s_from),
            value=gap,
            limit=limit,
            unit="m",
            args={"design": design_id, "first": first.id, "second": second.id},
            rule=rule,
        )


def _in_transition(ctx: Context, design_id: str) -> Iterator[Issue]:
    evaluation = ctx.view.evaluation(design_id)
    on_track = _on(ctx, design_id)
    if evaluation is None or not on_track:
        return
    ctx.applied(TRANSITION_CHECK)
    spans = list(transitions(evaluation.alignment))
    for extent in on_track:
        for kind, a, b in spans:
            lo, hi = max(extent.s_from, a), min(extent.s_to, b)
            if hi - lo <= OVERLAP_M:
                continue
            yield Issue.make(
                TRANSITION_CHECK,
                FAMILY,
                objects=tuple(sorted((extent.id, design_id))),
                s_from=lo,
                s_to=hi,
                value=hi - lo,
                limit=0.0,
                unit="m",
                args={"design": design_id, "junction": extent.id, "kind": kind},
            )


def _street_overlap(ctx: Context, design_id: str) -> Iterator[Issue]:
    if _is_street(ctx, design_id):
        return
    crossings = street_crossings(ctx)
    on_track = _on(ctx, design_id)
    for crossing in on_track:
        if crossing.id not in crossings:
            continue
        ctx.applied(STREET_OVERLAP_CHECK)
        for other in on_track:
            if other.id == crossing.id or (other.id in crossings and other.id < crossing.id):
                continue
            lo, hi = max(crossing.s_from, other.s_from), min(crossing.s_to, other.s_to)
            if hi - lo <= OVERLAP_M:
                continue
            yield Issue.make(
                STREET_OVERLAP_CHECK,
                FAMILY,
                objects=tuple(sorted((crossing.id, other.id, design_id))),
                s_from=lo,
                s_to=hi,
                value=hi - lo,
                limit=0.0,
                unit="m",
                args={"design": design_id, "crossing": crossing.id, "junction": other.id},
            )


_READS = frozenset({"alignment_design", "junction"})
SPACING = register(Check(SPACING_CHECK, FAMILY, _READS, (SPACING_LIMIT,), True, _spacing))
IN_TRANSITION = register(Check(TRANSITION_CHECK, FAMILY, _READS, (), True, _in_transition))
STREET_OVERLAP = register(Check(STREET_OVERLAP_CHECK, FAMILY, _READS, (), True, _street_overlap))
