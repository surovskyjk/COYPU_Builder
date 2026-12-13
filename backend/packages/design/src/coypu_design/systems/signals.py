"""Signals by rule (T-197 contract item 6, Part B): one `signal_post` per junction node of the derived network
(T-187) and per route that enters it facing the points, `approach_distance_m` before the toe along its track,
keyed `signal@<node>:<route>`.

The kind is known, so a `coypu/layout/1` of kind `signals` loads and lists, but this build does not run it: it
waits for T-187's derived network, and a run is refused with `rule.not_available {kind}`.
"""

from __future__ import annotations

from coypu_design.systems import layout
from coypu_design.systems.engine import Context, RuleRun
from coypu_design.systems.layout import RuleError


def run(context: Context) -> RuleRun:
    raise RuleError(
        layout.NOT_AVAILABLE,
        f"the rule kind '{layout.SIGNALS}' is not available yet: it needs the derived network",
        kind=layout.SIGNALS,
    )
