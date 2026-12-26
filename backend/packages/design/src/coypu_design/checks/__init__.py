"""Checks (ADR 0021 §2): pure functions of a document view, the active rule packs and a span, grouped in D31's
families. `registry.run` runs them; `alignment`, `spacing`, `clearance` (the gauge) and `clash` hold the
checks this build has, and `objects` the objects the last two read (T-203). `earthworks` (T-203 Part B) reads
the corridor, `junctions` the junction extents. The building rules (T-285) are in `stations`, `platforms`,
`trackbed`, `free_space` and `crossings`; the radius of welded rail (T-320) is in `welded`."""

from coypu_design.checks import alignment, spacing  # isort: skip  (the registration order)
from coypu_design.checks import clash, clearance, objects
from coypu_design.checks.issues import CheckResult, Issue, NotChecked, issue_id
from coypu_design.checks.objects import (
    Box,
    CheckObject,
    CrossingRecord,
    JunctionExtent,
    SweptProfile,
    WidthSpan,
)
from coypu_design.checks.registry import Check, DocumentView, StaticView, checks, register, restrict, run
from coypu_design.checks.speed import permitted_speed

__all__ = [
    "Box",
    "Check",
    "CheckObject",
    "CheckResult",
    "CrossingRecord",
    "DocumentView",
    "Issue",
    "JunctionExtent",
    "NotChecked",
    "StaticView",
    "SweptProfile",
    "WidthSpan",
    "alignment",
    "clash",
    "clearance",
    "checks",
    "issue_id",
    "objects",
    "permitted_speed",
    "register",
    "restrict",
    "run",
    "spacing",
]
