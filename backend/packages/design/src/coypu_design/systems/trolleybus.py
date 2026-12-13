"""Trolleybus wires by rule (T-197 contract item 5): poles along a road design's range by the catenary span
rule, and two parallel wires per span, `wire_spacing_m` apart, centred on the lane.

The road design's centreline is the lane. The pair's centre is staggered as a catenary's contact wire is,
so the two wires stay `wire_spacing_m` apart at every support. Poles stand on the rule's side, `pole_offset`
from the centreline. Slot keys: `pole@<design>:<k>`, and `wire@<design>:<k>:left` and `:right` for the span
from pole k.
"""

from __future__ import annotations

from coypu_design.systems import layout
from coypu_design.systems.engine import Context, RuleRun
from coypu_design.systems.layout import RuleError
from coypu_design.systems.wires import overhead


def run(context: Context) -> RuleRun:
    half = 0.5 * context.parameters["wire_spacing_m"]
    if half <= 0.0:
        raise RuleError(layout.PARAMETER, "wire_spacing_m must be positive", parameter="wire_spacing_m")
    return overhead(context, "pole", context.parameters["pole_offset"], (("left", half), ("right", -half)))
