"""The checks of the cables (T-282, contract 3): pure, over the routes laid out by `path`.

Each limit is a limit of the active rule pack (`LIMITS`); a check whose limit the pack does not hold is not
run and is named in `not_checked`, so it never passes in silence. Three checks need no limit: a cable with a
missing end, a piece that has lost its track, and a buried piece that runs through a bridge or a tunnel.

- `cable.shallow`: the cover of a trench or a duct below `cables.cover.min`, or of pipes under a
  track below `cables.under_track_cover.min`;
- `cable.too_close`: a power cable nearer than `cables.separation.min` to a signalling or telecom cable, in
  one stretch or in two routes; cables of one kind are not compared;
- `cable.near_track`: a trench or a duct beside a track nearer to its axis than `cables.track_distance.min`,
  measured to the trench's edge;
- `cable.near_foundation`: a trench or a duct whose edge passes an object that stands on a foundation nearer
  than `cables.foundation_distance.min`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_design.cables.cable import CONTROL, Cable, CableRun
from coypu_design.cables.path import ALONG, CROSS, RoutePath, Stretch
from coypu_design.cables.route_type import cover_depth
from coypu_design.cables.schema import AERIAL, DUCT, TRENCH, TROUGH, UNDER_TRACK
from coypu_design.cables.section import Laid, places, side_by_side
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy

COVER: Final = "cables.cover.min"
UNDER_TRACK_COVER: Final = "cables.under_track_cover.min"
SEPARATION: Final = "cables.separation.min"
TRACK_DISTANCE: Final = "cables.track_distance.min"
FOUNDATION_DISTANCE: Final = "cables.foundation_distance.min"
LIMITS: Final = (COVER, UNDER_TRACK_COVER, SEPARATION, TRACK_DISTANCE, FOUNDATION_DISTANCE)
BURIED: Final = (TRENCH, DUCT)
EPS_M: Final = 1e-6
BESIDE_M: Final = 25.0
"""A track farther from a stretch than this is not beside it."""


@dataclass(frozen=True)
class CableIssue:
    """What a check found: its key, its named values, the route or the cable, and the chainages it holds."""

    key: str
    args: Mapping[str, Any]
    route_id: str
    cable_id: str = ""
    start: float = 0.0
    end: float = 0.0


@dataclass(frozen=True, eq=False)
class CableFact:
    id: str
    cable: Cable
    run: CableRun
    has_from: bool
    has_to: bool


@dataclass(frozen=True)
class Foundation:
    """An object that stands on a foundation: its place in plan."""

    id: str
    name: str
    e: float
    n: float


@dataclass(frozen=True)
class StructureRange:
    """A bridge or a tunnel over a range of a design."""

    id: str
    name: str
    kind: str
    alignment_id: str
    s_from: float
    s_to: float


@dataclass(frozen=True, eq=False)
class CableView:
    """What the checks read: the routes by id, their cables, the tracks, the foundations, the structures."""

    routes: Mapping[str, RoutePath]
    cables: Sequence[CableFact] = ()
    tracks: Mapping[str, Alignment] = field(default_factory=dict)
    foundations: Sequence[Foundation] = ()
    structures: Sequence[StructureRange] = ()
    names: Mapping[str, str] = field(default_factory=dict)  # the routes' names by id


def _half_width(stretch: Stretch) -> float:
    return float(stretch.values.get("width_m", 0.0)) / 2.0


def _ends(view: CableView) -> list[CableIssue]:
    out = []
    for fact in view.cables:
        for present, end in ((fact.has_from, "from"), (fact.has_to, "to")):
            if not present:
                args = {"cable": fact.cable.name, "end": end}
                out.append(
                    CableIssue(
                        "cable.missing_end", args, fact.cable.route_id, fact.id, fact.run.start, fact.run.end
                    )
                )
    return out


def _pieces(view: CableView) -> list[CableIssue]:
    return [
        CableIssue("cable.missing_track", {"piece": index + 1}, route_id)
        for route_id, path in sorted(view.routes.items())
        for index in path.missing
    ]


def _covers(view: CableView, limits: Mapping[str, float | None]) -> list[CableIssue]:
    out = []
    for route_id, path in sorted(view.routes.items()):
        for stretch in path.stretches:
            limit = limits.get(UNDER_TRACK_COVER if stretch.form == UNDER_TRACK else COVER)
            value = cover_depth(stretch.form, stretch.values)
            if value is not None and limit is not None and value < limit - EPS_M:
                args = {"form": stretch.form, "value": value, "limit": limit}
                out.append(CableIssue("cable.shallow", args, route_id, "", stretch.start, stretch.end))
    return out


def laid_in(stretch: Stretch, cables: Sequence[CableFact], route_id: str) -> tuple[CableFact, ...]:
    """The cables of a route that run through a stretch."""
    return tuple(
        fact
        for fact in cables
        if fact.cable.route_id == route_id
        and min(fact.run.start, fact.run.end) < stretch.end - EPS_M
        and max(fact.run.start, fact.run.end) > stretch.start + EPS_M
    )


def _separations(view: CableView, limit: float) -> list[CableIssue]:
    found: dict[tuple[str, str], CableIssue] = {}

    def add(a: CableFact, b: CableFact, value: float, route_id: str, lo: float, hi: float) -> None:
        power, control = (b, a) if a.cable.system in CONTROL else (a, b)
        key = (power.id, control.id)
        if value < limit - EPS_M and (key not in found or value < found[key].args["value"]):
            args = {"cable": power.cable.name, "other": control.cable.name, "value": value, "limit": limit}
            found[key] = CableIssue("cable.too_close", args, route_id, power.id, lo, hi)

    def differ(a: CableFact, b: CableFact) -> bool:
        return (a.cable.system in CONTROL) != (b.cable.system in CONTROL)

    items = [
        (route_id, stretch, laid_in(stretch, view.cables, route_id))
        for route_id, path in sorted(view.routes.items())
        for stretch in path.stretches
    ]
    for route_id, stretch, held in items:
        by_id = {fact.id: fact for fact in held}
        order = side_by_side([Laid(fact.id, fact.cable.system) for fact in held])
        across = places(stretch.form, stretch.values, order)
        for i, a in enumerate(order):
            for j in range(i + 1, len(order)):
                b = order[j]
                if differ(by_id[a.id], by_id[b.id]):
                    gap = abs(across[j] - across[i])
                    add(by_id[a.id], by_id[b.id], gap, route_id, stretch.start, stretch.end)
    for i, (route_a, one, held_a) in enumerate(items):
        for route_b, two, held_b in items[i + 1 :]:
            pairs = [(a, b) for a in held_a for b in held_b if route_a != route_b and differ(a, b)]
            if not pairs or not _near(one.line, two.line, limit):
                continue
            gap = _distance(one.line, two.line)
            for a, b in pairs:
                add(a, b, gap, route_a, one.start, one.end)
    return [found[key] for key in sorted(found)]


def _near(a: np.ndarray, b: np.ndarray, reach: float) -> bool:
    """Whether the boxes of two lines come within `reach` of each other."""
    return bool(
        np.all(a.min(axis=0) - reach <= b.max(axis=0)) and np.all(b.min(axis=0) - reach <= a.max(axis=0))
    )


def _distance(a: np.ndarray, b: np.ndarray) -> float:
    """The least distance of the points of a line to the segments of the other, both ways."""

    def one_way(points: np.ndarray, line: np.ndarray) -> float:
        start, d = line[:-1], np.diff(line, axis=0)
        long2 = np.maximum(np.sum(d * d, axis=1), 1e-18)
        rel = points[:, None, :] - start[None, :, :]
        t = np.clip(np.einsum("pkj,kj->pk", rel, d) / long2, 0.0, 1.0)
        return float(np.linalg.norm(rel - t[..., None] * d[None, :, :], axis=2).min())

    return min(one_way(a, b), one_way(b, a))


def _tracks(view: CableView, limit: float) -> list[CableIssue]:
    out = []
    for route_id, path in sorted(view.routes.items()):
        for stretch in path.stretches:
            if stretch.form not in BURIED:
                continue
            best = math.inf
            for alignment_id, alignment in sorted(view.tracks.items()):
                if stretch.piece.kind == CROSS and stretch.piece.alignment_id == alignment_id:
                    continue  # a piece across a track is under it by intent
                if stretch.piece.kind == ALONG and stretch.piece.alignment_id == alignment_id:
                    best = min(best, abs(stretch.piece.offset))
                    continue
                best = min(best, _axis_distance(alignment, stretch.line[:, :2]))
            value = best - _half_width(stretch)
            if value < limit - EPS_M:
                args = {"form": stretch.form, "value": max(value, 0.0), "limit": limit}
                out.append(CableIssue("cable.near_track", args, route_id, "", stretch.start, stretch.end))
    return out


def _axis_distance(alignment: Alignment, points: np.ndarray) -> float:
    """The least distance of plan points to an alignment's axis, over those square to it."""
    s, y = project_xy(alignment, points)
    foot = np.asarray(alignment.horizontal.point(s), dtype=np.float64)
    distance = np.linalg.norm(points - foot, axis=1)
    beside = np.abs(distance - np.abs(y)) < 1e-3
    distance = distance[beside & (distance < BESIDE_M)]
    return float(distance.min()) if len(distance) else math.inf


def _foundations(view: CableView, limit: float) -> list[CableIssue]:
    out = []
    for route_id, path in sorted(view.routes.items()):
        for stretch in path.stretches:
            if stretch.form not in BURIED or len(stretch.line) < 2:
                continue
            alone = RoutePath((stretch,))
            half = _half_width(stretch)
            lo, hi = stretch.line[:, :2].min(axis=0), stretch.line[:, :2].max(axis=0)
            for item in view.foundations:
                reach = limit + half
                if not (
                    lo[0] - reach <= item.e <= hi[0] + reach and lo[1] - reach <= item.n <= hi[1] + reach
                ):
                    continue
                at, distance = alone.nearest(item.e, item.n)
                value = max(distance - half, 0.0)
                if value < limit - EPS_M:
                    args = {"form": stretch.form, "object": item.name, "value": value, "limit": limit}
                    out.append(CableIssue("cable.near_foundation", args, route_id, "", at, at))
    return out


def _structures(view: CableView) -> list[CableIssue]:
    out = []
    for route_id, path in sorted(view.routes.items()):
        for stretch in path.stretches:
            if stretch.form in (AERIAL, TROUGH) or stretch.piece.kind not in (ALONG, CROSS):
                continue
            for item in view.structures:
                if item.alignment_id != stretch.piece.alignment_id:
                    continue
                inside = (stretch.station > item.s_from + EPS_M) & (stretch.station < item.s_to - EPS_M)
                if not inside.any():
                    continue
                at = stretch.chainage[inside]
                args = {"form": stretch.form, "kind": item.kind, "structure": item.name}
                out.append(
                    CableIssue("cable.across_structure", args, route_id, "", float(at.min()), float(at.max()))
                )
    return out


def check(
    view: CableView, limits: Mapping[str, float | None]
) -> tuple[tuple[CableIssue, ...], tuple[str, ...]]:
    """The issues of the cables, and the limits the pack lacks, whose checks were not run."""
    issues = [*_ends(view), *_pieces(view), *_covers(view, limits)]
    runs = ((SEPARATION, _separations), (TRACK_DISTANCE, _tracks), (FOUNDATION_DISTANCE, _foundations))
    for name, run in runs:
        limit = limits.get(name)
        if limit is not None:
            issues.extend(run(view, limit))
    issues.extend(_structures(view))
    missing = tuple(name for name in LIMITS if limits.get(name) is None) if view.routes else ()
    return tuple(issues), missing
