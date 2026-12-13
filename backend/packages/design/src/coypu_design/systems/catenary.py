"""Catenary by rule (T-197 contract item 3): masts along a track's range by the span rule, a contact wire per
span.

The span at a mast is the largest that meets `max_span` and, on a curve, `sqrt(8·R·(max_offset − stagger))`
with R the smallest radius over the span (`wires.span_at`). Masts are the rule's `mast` definition on the
rule's side, `mast_offset` from the track centre, anchored on the track. Each wire is one `wire` object: the
chord between two supports at `contact_height` above the top of rail, staggered ±stagger on straights and to
the outside on curves. Slot keys: `mast@<design>:<k>` and `wire@<design>:<k>` (the span from mast k).
"""

from __future__ import annotations

from coypu_design.systems.engine import Context, RuleRun
from coypu_design.systems.wires import overhead


def run(context: Context) -> RuleRun:
    return overhead(context, "mast", context.parameters["mast_offset"], (("", 0.0),))
