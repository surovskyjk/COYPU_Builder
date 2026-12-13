"""Checks (ADR 0021 §2): pure functions of a document view, the active rule packs and a span, grouped in D31's
families. `registry.run` runs them; `alignment` and `spacing` hold the checks this build has."""

from coypu_design.checks import alignment, spacing
from coypu_design.checks.issues import CheckResult, Issue, issue_id
from coypu_design.checks.registry import Check, DocumentView, StaticView, checks, register, restrict, run
from coypu_design.checks.speed import permitted_speed

__all__ = [
    "Check",
    "CheckResult",
    "DocumentView",
    "Issue",
    "StaticView",
    "alignment",
    "checks",
    "issue_id",
    "permitted_speed",
    "register",
    "restrict",
    "run",
    "spacing",
]
