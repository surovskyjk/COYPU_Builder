"""Catenary by rule (T-197 contract item 3): masts along a track's range by the span rule, a contact wire per
span.

The span at a mast is the largest that meets `max_span` and, on a curve, `sqrt(8·R·(max_offset − stagger))`
with R the smallest radius over the span (`wires.span_at`). Masts are the rule's `mast` definition on the
rule's side, `mast_offset` from the track centre, anchored on the track. Each wire is one `wire` object: the
chord between two supports at `contact_height` above the top of rail, staggered ±stagger on straights and to
the outside on curves. Slot keys: `mast@<design>:<k>` and `wire@<design>:<k>` (the span from mast k).

**Portals (T-261).** A rule that also places a `portal` and runs on exactly two track ranges spans both tracks
with one portal per support: the supports march along the first range by the span rule, and each portal is
anchored on the first track's centre at its station. The second track's centre at that station is where the
section line across the first track meets it (`sections.evaluate.target_crossing`), `track_offset` across,
left positive; the portal's masts stand `mast_offset` beyond the outer track on each side, at `left_y` and
`right_y` across from the first track. A portal takes `track_offset`, `left_y`, `right_y`, `mast_offset`,
`contact_height`, `system_height`, and each track's stagger at the support (`stagger`, `stagger_b`), those its
definition declares. Each track has its own contact wire per span, staggered on its own curvature, from the
supports' stations on it. A support whose section line misses the second track refuses the run with
`rule.no_intersection`. Slot keys: `portal@<first>:<k>`, `wire@<first>:<k>` and `wire@<second>:<k>`.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from coypu_design.sections.evaluate import target_crossing
from coypu_design.systems import layout
from coypu_design.systems.engine import Context, NotPlaced, ObjectSpec, RuleRun, check_tracks, slot
from coypu_design.systems.layout import RuleError
from coypu_design.systems.wires import (
    Move,
    SpanLimits,
    blocker,
    chords,
    leaned,
    march,
    messengers,
    moved_report,
    offset_at,
    overhead,
    staggers,
)
from coypu_model.anchor import LrsAnchor

PORTAL: Final = "portal"


def run(context: Context) -> RuleRun:
    if PORTAL in context.rule.places and len(context.inputs.spec.tracks) == 2:
        return portal(context)
    return overhead(context, "mast", context.parameters["mast_offset"], (("", 0.0),))


def portal(context: Context) -> RuleRun:
    check_tracks(context)
    rule, spec = context.rule, context.inputs.spec
    first, second = spec.tracks
    if first.design == second.design:
        raise RuleError(layout.INPUTS, "a portal spans two tracks: name two designs", design=first.design)
    limits = SpanLimits.of(context.limits)
    height = context.parameters["contact_height"]
    default = context.parameters["mast_offset"]
    a = context.alignment(first.design)
    b = context.alignment(second.design)

    def across(s: float) -> float:
        _t, offset = target_crossing(a, b, np.array([s], dtype=np.float64))
        return float(offset[0])

    def ys(s: float) -> tuple[float, float]:
        d = across(s)
        off = offset_at(spec, first.design, s, default)
        if not math.isfinite(d):
            return (off, -off)
        return (max(0.0, d) + off, min(0.0, d) - off)

    moves: list[Move] = []
    stations = march(a, first.s_from, first.s_to, limits, blocker(context, first.design, ys), moves)
    t, offset = target_crossing(a, b, np.asarray(stations, dtype=np.float64))
    missing = [s for s, value in zip(stations, offset.tolist(), strict=True) if not math.isfinite(value)]
    if missing:
        raise RuleError(
            layout.NO_INTERSECTION,
            f"the section line at {missing[0]:.3f} m on '{first.design}' does not meet '{second.design}'",
            design=second.design,
            station=missing[0],
        )
    on_b = [float(value) for value in t.tolist()]
    stagger_a = staggers(a, stations, limits.stagger)
    stagger_b = staggers(b, on_b, limits.stagger)
    across_a, up_a = leaned(a, stations, stagger_a, height)
    across_b, up_b = leaned(b, on_b, stagger_b, height)
    slots: dict[str, ObjectSpec] = {}
    for k, s in enumerate(stations):
        d = float(offset[k])
        off = offset_at(spec, first.design, s, default)
        values = {
            "track_offset": d,
            "left_y": max(0.0, d) + off,
            "right_y": min(0.0, d) - off,
            "mast_offset": off,
            "contact_height": up_a[k],
            "stagger": across_a[k],
            "stagger_b": across_b[k],
        }
        if "system_height" in context.parameters:
            values["system_height"] = context.parameters["system_height"]
        anchor = LrsAnchor(first.design, s, 0.0, 0.0, 0.0)
        slots[slot(PORTAL, first.design, k)] = ObjectSpec(
            PORTAL, rule.places[PORTAL], anchor, context.passed(PORTAL, values)
        )
    for design, alignment, at, shifts, up in (
        (first.design, a, stations, across_a, up_a),
        (second.design, b, on_b, across_b, up_b),
    ):
        spans = chords(alignment, design, at, shifts, up)
        for k, chord in enumerate(spans):
            parameters = (("length", chord.length), ("rise", chord.rise))
            slots[slot("wire", design, k)] = ObjectSpec("wire", rule.places["wire"], chord.anchor, parameters)
        slots.update(messengers(context, design, 0, spans))
    moved: list[NotPlaced] = moved_report(first.design, PORTAL, 0, moves)
    return RuleRun(slots, moved=moved)
