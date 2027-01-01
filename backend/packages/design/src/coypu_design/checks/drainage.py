"""The drainage in the check run (T-330, contract 7): the checks of `coypu_design.drainage.checks` as
registered checks, so that a full run and its report hold what the drainage table shows.

A network is no design, so these checks have the subject `drainage`: they run once in a full run, on the
view's `drainage()`, and never live. None needs a limit, so each has one row, where there is drainage.

An issue names the design its node or link stands on, where it stands on one, and its stations there.
"""

from __future__ import annotations

from typing import Final

from coypu_design.checks.issues import Issue
from coypu_design.checks.registry import DRAINAGE_SUBJECT, Check, Context, register
from coypu_design.drainage import checks as drainage
from coypu_design.drainage.checks import DrainageIssue, DrainageView
from coypu_design.drainage.network import BURIED_KINDS, JOINT

FAMILY: Final = "drainage"
WARNINGS: Final = frozenset(
    {drainage.ABOVE_GROUND, drainage.NO_CORRIDOR, drainage.NO_DITCH, drainage.LOST_TRACK}
)
"""What may be right, or cannot be told yet; the others say that water does not get away."""


def _view(ctx: Context) -> DrainageView | None:
    """The view's drainage, laid out once per run; None for a view without any."""
    if ("drainage",) not in ctx.cache:
        found = getattr(ctx.view, "drainage", None)
        ctx.cache[("drainage",)] = None if found is None else found()
    return ctx.cache[("drainage",)]  # type: ignore[return-value]


def has_drainage(ctx: Context) -> bool:
    view = _view(ctx)
    return view is not None and bool(view.nodes or view.links)


def _found(ctx: Context, view: DrainageView) -> tuple[DrainageIssue, ...]:
    if ("drainage issues",) not in ctx.cache:
        ctx.cache[("drainage issues",)] = drainage.check(view)
    return ctx.cache[("drainage issues",)]  # type: ignore[return-value]


def _issue(found: DrainageIssue) -> Issue:
    args = {**found.args, "design": found.alignment_id}
    value = args.pop("value", None)
    if found.s_from is not None:
        args["at"] = found.s_from
    return Issue.make(
        found.key,
        FAMILY,
        objects=tuple(item for item in (found.alignment_id, found.link_id, found.node_id) if item),
        s_from=found.s_from,
        s_to=found.s_to,
        value=value,
        limit=None,
        unit="" if value is None else "m",
        args=args,
        severity="warning" if found.key in WARNINGS else "error",
    )


def _applies(view: DrainageView, key: str) -> bool:
    """Whether the network has anything the check reads."""
    levels = view.layout.links.values()
    return {
        drainage.RUNS_BACK: any(laid.gradient is not None for laid in levels),
        drainage.LOW_POINT: any(node.kind == JOINT for node in view.nodes.values()),
        drainage.ABOVE_GROUND: any(
            laid.link.kind in BURIED_KINDS and laid.depths is not None for laid in levels
        ),
        drainage.CUT_BY_STRUCTURE: bool(view.structures),
    }.get(key, True)


def _run(key: str):
    def run(ctx: Context, mode: str) -> list[Issue]:
        view = _view(ctx)
        if view is None or not (view.nodes or view.links):
            return []
        if _applies(view, key):
            ctx.applied(key, "")
        return [_issue(item) for item in _found(ctx, view) if item.key == key]

    return run


def _check(key: str) -> Check:
    return register(
        Check(
            id=key,
            family=FAMILY,
            reads=frozenset({"drainage_node", "drainage_link", "alignment_design", "structure"}),
            limits=(),
            span_local=False,
            fn=_run(key),
            subject=DRAINAGE_SUBJECT,
            optional=True,
        )
    )


CHECKS: Final = tuple(_check(key) for key in drainage.KEYS)
