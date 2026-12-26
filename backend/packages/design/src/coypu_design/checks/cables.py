"""The cables in the check run (T-317, F459): the checks of `coypu_design.cables.checks` as registered checks,
so that a full run and its report hold what the cable panel shows, with each limit and its source.

A cable route is no design, so these checks have the subject `cables`: they run once in a full run, on the
view's `cables()`, and never live. Each limit is the strictest of the active packs of the modes the variant
has (`governing`), and its row, its source and its issues are of that pack. A limit that no pack gives is
reported as not checked where there are routes, and has no row where there are none. The three checks that
need no limit (a missing end, a lost track, a piece through a bridge or a tunnel) have one row each, where
there are cables.

An issue names the design its stretch runs along or, for a piece drawn by points, the nearest one, and its
stations there; `args.route` is the route's name.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Final

import numpy as np

from coypu_design.cables import checks as cables
from coypu_design.cables.cable import CONTROL
from coypu_design.cables.checks import CableIssue, CableView
from coypu_design.cables.route_type import cover_depth
from coypu_design.cables.schema import UNDER_TRACK
from coypu_design.checks.issues import Issue
from coypu_design.checks.registry import CABLE_SUBJECT, Check, Context, register
from coypu_design.rules.pack import RulePack
from coypu_kernel.lrs import project_xy

if TYPE_CHECKING:
    from coypu_design.cables.path import Stretch

FAMILY: Final = "cables"
UNIT: Final = "m"
WARNINGS: Final = frozenset({"cable.missing_end", "cable.across_structure"})


def governing(packs: Mapping[str, RulePack], modes: Iterable[str], name: str) -> tuple[str, float] | None:
    """The mode whose pack gives the strictest limit `name` at no speed, and the limit; None when no pack of
    `modes` gives it. Every cable limit is a least one, so the greatest is the strictest."""
    found: tuple[str, float] | None = None
    for mode in sorted(set(modes) & set(packs)):
        value = packs[mode].limit(name, mode, None)
        if value is not None and (found is None or value > found[1]):
            found = (mode, value)
    return found


def _limit_of(issue: CableIssue) -> str:
    if issue.key == "cable.shallow":
        return cables.UNDER_TRACK_COVER if issue.args["form"] == UNDER_TRACK else cables.COVER
    return LIMIT_OF.get(issue.key, "")


LIMIT_OF: Final[Mapping[str, str]] = {
    "cable.too_close": cables.SEPARATION,
    "cable.near_track": cables.TRACK_DISTANCE,
    "cable.near_foundation": cables.FOUNDATION_DISTANCE,
}


def _view(ctx: Context) -> CableView | None:
    """The view's cables, laid out once per run; None for a view without any."""
    if ("cables",) not in ctx.cache:
        found = getattr(ctx.view, "cables", None)
        ctx.cache[("cables",)] = None if found is None else found()
    return ctx.cache[("cables",)]  # type: ignore[return-value]


def has_cables(ctx: Context) -> bool:
    """Whether the view has cable routes, or cables without one."""
    view = _view(ctx)
    return view is not None and bool(view.routes or view.cables)


def _limits(ctx: Context) -> dict[str, tuple[str, float] | None]:
    if ("cable limits",) not in ctx.cache:
        modes = {ctx.view.mode(design) for design in ctx.view.design_ids()}
        ctx.cache[("cable limits",)] = {name: governing(ctx.packs, modes, name) for name in cables.LIMITS}
    return ctx.cache[("cable limits",)]  # type: ignore[return-value]


def _found(ctx: Context, view: CableView) -> tuple[CableIssue, ...]:
    if ("cable issues",) not in ctx.cache:
        given = {name: None if held is None else held[1] for name, held in _limits(ctx).items()}
        ctx.cache[("cable issues",)] = cables.check(view, given)[0]
    return ctx.cache[("cable issues",)]  # type: ignore[return-value]


# --- where on a design -------------------------------------------------------------------------------------


def _nearest(view: CableView, point: np.ndarray) -> tuple[str, float] | None:
    found: list[tuple[float, str, float]] = []
    for design, alignment in sorted(view.tracks.items()):
        s, _y = project_xy(alignment, point)
        foot = np.asarray(alignment.horizontal.point(s), dtype=np.float64)
        found.append((float(np.linalg.norm(foot[0] - point)), design, float(s[0])))
    return None if not found else min(found)[1:]


def _place(view: CableView, issue: CableIssue) -> tuple[str, float, float] | None:
    """The design an issue lies on and its stations there, in order; None without a design."""
    path = view.routes.get(issue.route_id)
    stretches: Sequence[Stretch] = () if path is None else path.stretches
    lo, hi = sorted((issue.start, issue.end))
    stretch = next((item for item in stretches if item.end > lo and item.start <= hi), None)
    if stretch is None:
        return None
    known = np.isfinite(stretch.station)
    if stretch.piece.alignment_id and known.any():
        ends = np.interp([lo, hi], stretch.chainage[known], stretch.station[known])
        return stretch.piece.alignment_id, float(ends.min()), float(ends.max())
    points = np.array(
        [[np.interp(at, stretch.chainage, stretch.line[:, k]) for k in (0, 1)] for at in (lo, hi)]
    )
    first = _nearest(view, points[0])
    if first is None:
        return None
    s, _y = project_xy(view.tracks[first[0]], points)
    return first[0], float(s.min()), float(s.max())


def _issue(view: CableView, found: CableIssue, rule: str) -> Issue:
    place = _place(view, found)
    design, s_from, s_to = ("", None, None) if place is None else place
    args: dict[str, Any] = dict(found.args)
    value, limit = args.pop("value", None), args.pop("limit", None)
    args.update(route=view.names.get(found.route_id, ""), design=design)
    if s_from is not None:
        args["at"] = s_from
    return Issue.make(
        found.key,
        FAMILY,
        objects=tuple(item for item in (design, found.route_id, found.cable_id) if item),
        s_from=s_from,
        s_to=s_to,
        value=value,
        limit=limit,
        unit="" if limit is None else UNIT,
        args=args,
        severity="warning" if found.key in WARNINGS else "error",
        rule=rule,
    )


# --- the checks --------------------------------------------------------------------------------------------


def _applied(ctx: Context, view: CableView, check: str, name: str) -> None:
    """Say what a check held against its limit, whether or not it is an issue: the least cover, and for the
    others that there was something to compare."""
    held = _limits(ctx)[name] if name else None
    stretches = [stretch for path in view.routes.values() for stretch in path.stretches]
    if name in (cables.COVER, cables.UNDER_TRACK_COVER):
        assert held is not None
        for stretch in stretches:
            value = cover_depth(stretch.form, stretch.values)
            if value is not None and (stretch.form == UNDER_TRACK) == (name == cables.UNDER_TRACK_COVER):
                design = stretch.piece.alignment_id
                at = stretch.station[np.isfinite(stretch.station)]
                ends = (float(at.min()), float(at.max())) if design and len(at) else (None, None)
                ctx.measured(
                    check,
                    name,
                    value,
                    held[1],
                    least=True,
                    unit=UNIT,
                    design=design,
                    s_from=ends[0],
                    s_to=ends[1],
                )
        return
    systems = {fact.cable.system in CONTROL for fact in view.cables}
    buried = any(stretch.form in cables.BURIED for stretch in stretches)
    there = {
        cables.SEPARATION: len(systems) == 2,
        cables.TRACK_DISTANCE: buried and bool(view.tracks),
        cables.FOUNDATION_DISTANCE: buried and bool(view.foundations),
        "cable.missing_end": bool(view.cables),
        "cable.across_structure": bool(view.structures),
        "cable.missing_track": True,
    }
    if there[name or check]:
        ctx.applied(check, name)


def _run(check: str, limits: tuple[str, ...]):
    def run(ctx: Context, mode: str) -> list[Issue]:
        """The issues whose limit `mode`'s pack gives; those of a check without a limit under no mode."""
        view = _view(ctx)
        if view is None or not view.routes:
            return []
        out: list[Issue] = []
        for name in limits or ("",):
            held = _limits(ctx)[name] if name else None
            if name and held is None:
                if mode == modes_of(ctx.packs, _modes(ctx), name)[0]:
                    ctx.no_limit(check, name, mode)
                continue
            if held is not None and held[0] != mode:
                continue
            _applied(ctx, view, check, name)
            out.extend(
                _issue(view, item, name)
                for item in _found(ctx, view)
                if item.key == check and _limit_of(item) == name
            )
        return out

    return run


def _modes(ctx: Context) -> list[str]:
    return sorted({ctx.view.mode(design) for design in ctx.view.design_ids()})


def modes_of(packs: Mapping[str, RulePack], modes: Iterable[str], name: str) -> tuple[str, ...]:
    """The mode a limit's row is of: the one whose pack governs, else the first of `modes` with a pack, else
    the first; empty for a check without a limit."""
    if not name:
        return ("",)
    held = governing(packs, modes, name)
    if held is not None:
        return (held[0],)
    ordered = sorted(modes, key=lambda mode: (mode not in packs, mode))
    return (ordered[0],) if ordered else ("",)


def _check(check_id: str, *limits: str) -> Check:
    return register(
        Check(
            id=check_id,
            family=FAMILY,
            reads=frozenset({"cable_route", "cable", "alignment_design", "object", "structure"}),
            limits=limits,
            span_local=False,
            fn=_run(check_id, limits),
            subject=CABLE_SUBJECT,
            optional=True,
        )
    )


SHALLOW = _check("cable.shallow", cables.COVER, cables.UNDER_TRACK_COVER)
TOO_CLOSE = _check("cable.too_close", cables.SEPARATION)
NEAR_TRACK = _check("cable.near_track", cables.TRACK_DISTANCE)
NEAR_FOUNDATION = _check("cable.near_foundation", cables.FOUNDATION_DISTANCE)
MISSING_END = _check("cable.missing_end")
MISSING_TRACK = _check("cable.missing_track")
ACROSS_STRUCTURE = _check("cable.across_structure")
