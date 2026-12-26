"""The plain track a junction takes away (T-297).

A turnout or a crossing has rails, sleepers and ballast of its own, so the plain track is not laid over its
range: the ranges that the track's drawing leaves out. A section's quantities and areas that belong to the
plain track are measured without them. `is_plain_track` names them by the first word of their code: rails,
sleepers, fastenings and ballast. Everything else of the section (its sub-ballast, slab, kerbs, cable
trough, platform) runs through.

**Two tracks in one section.** A track that a section's track components follow as a target has junctions of
its own, at its own stations. They are carried to this track by the stations at which the section lines meet
that one (`CrossSection.targets`). An area whose points all follow a target lies on that target's track. A
section's own quantity counts its tracks together, so a range on one of two takes half of it there.

**A track that is missing.** Where the section lines miss a target's track there is one track less (T-317):
the rails and sleepers of that track are not counted there. Its areas are then the other half of the
section's own track, or not laid at all, so they stay, and a junction of the own track takes them too."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from coypu_design.earthworks import pair_ends
from coypu_design.quantities.records import Pairs
from coypu_design.sections.evaluate import CrossSection, SectionRegion
from coypu_design.sections.schema import AreaDef, Section
from coypu_design.sections.second_track import missing_spans

Range = tuple[float, float]
Ranges = tuple[Range, ...]

PLAIN_TRACK: Final = frozenset(
    {"rail", "rails", "sleeper", "sleepers", "fastening", "fastenings", "ballast", "ballasts"}
)
"""The first words of the codes that belong to the plain track, which a junction replaces."""
TRACK_PLANE: Final = "track"
"""The plane of the components that a track carries: its rails, sleepers and ballast."""


def is_plain_track(code: str) -> bool:
    """Whether a section's quantity or area belongs to the plain track, by the first word of its code."""
    return code.split("_", 1)[0] in PLAIN_TRACK


def is_bed(code: str) -> bool:
    """Whether a section's area is a track's ballast bed, in which its sleepers lie (T-322)."""
    return code.split("_", 1)[0] == "ballast"


def merged(ranges: Iterable[Range], lo: float, hi: float) -> Ranges:
    """The ranges inside `[lo, hi]`, sorted, with overlapping ones joined and empty ones left out."""
    out: list[Range] = []
    for a, b in sorted((max(a, lo), min(b, hi)) for a, b in ranges):
        if not b > a:
            continue
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return tuple(out)


def _carried(members: Sequence[CrossSection], role: str, ranges: Ranges) -> Ranges:
    """The ranges of the track bound to `role`, at this track's stations: linear between the sections."""
    found = [(at, s.station) for s in members for name, at, *_ in s.targets if name == role]
    pairs = sorted(pair for pair in found if math.isfinite(pair[0]))
    if len(pairs) < 2:
        return ()
    there, here = np.array(pairs, dtype=np.float64).T
    return tuple(
        (min(a, b), max(a, b)) for a, b in (np.interp(range_, there, here).tolist() for range_ in ranges)
    )


@dataclass(frozen=True)
class Taken:
    """What junctions take of one region: the ranges on its own track and on each target's (`by_role`), and
    the roles of the tracks the section holds, None for its own."""

    own: Ranges
    by_role: Mapping[str, Ranges]
    tracks: tuple[str | None, ...]
    missing: Mapping[str, Ranges] = field(default_factory=dict)  # role -> where its track is not there

    def role_of(self, section: Section, area: AreaDef) -> str | None:
        """The role of the track an area lies on: the one target all its points follow, else None, the
        section's own track."""
        homes: dict[str, set[str | None]] = {}
        for component in section.components:
            for point in component.points:
                if point.code:
                    homes.setdefault(point.code, set()).add(component.target)
        roles = {role for code in area.points for role in homes.get(code, {None})}
        return next(iter(roles)) if len(roles) == 1 else None

    def of_area(self, section: Section, area: AreaDef) -> Ranges:
        """The ranges an area is left out of: none for one that runs through."""
        if not is_plain_track(area.code):
            return ()
        role = self.role_of(section, area)
        if role is None:
            return self.own
        found = self.by_role.get(role, ())
        gone = self.missing.get(role, ())
        if not gone or not self.own:
            return found
        own = [(max(a, c), min(b, d)) for a, b in self.own for c, d in gone]
        return merged((*found, *own), -math.inf, math.inf)

    def of_quantity(self, name: str) -> tuple[tuple[float, float, float], ...]:
        """The ranges a section's own quantity is left out of, each with the share of it that goes there."""
        if not is_plain_track(name):
            return ()
        share = 1.0 / len(self.tracks)
        held = [
            self.own
            if role is None
            else merged((*self.by_role.get(role, ()), *self.missing.get(role, ())), -math.inf, math.inf)
            for role in self.tracks
        ]
        return tuple((lo, hi, share) for ranges in held for lo, hi in ranges)


def taken_of(
    region: SectionRegion, members: Sequence[CrossSection], junctions: Mapping[str, Ranges]
) -> Taken:
    """What the junctions take of `region`. `junctions` holds each track's ranges by its id, the region's own
    track's under the empty text."""
    lo, hi = region.station_from, region.station_to
    by_role: dict[str, Ranges] = {}
    for role, track in region.bindings:
        ranges = junctions.get(track, ())
        if ranges:
            by_role[role] = merged(_carried(members, role, ranges), lo, hi)
    laid = {c.target for c in region.section.components if c.plane == TRACK_PLANE}
    tracks = tuple(sorted(laid, key=lambda role: role or "")) or (None,)
    missing = {role: spans for role in tracks if role is not None and (spans := missing_spans(members, role))}
    return Taken(merged(junctions.get("", ()), lo, hi), by_role, tracks, missing)


def measured_length(lo: float, hi: float, without: Iterable[tuple[float, float, float]]) -> float:
    """The length of `[lo, hi]` that is measured: less the share of each range of `without` inside it."""
    gone = (share * (min(hi, b) - max(lo, a)) for a, b, share in without if min(hi, b) > max(lo, a))
    return max(0.0, (hi - lo) - math.fsum(gone))


def without_ranges(pairs: Pairs, ranges: Ranges) -> Pairs:
    """The pairs of a volume with `ranges` left out: a pair that crosses the end of a range is divided there,
    at the area linear between its sections, and the parts inside a range are not used."""
    ends = np.array([end for range_ in ranges for end in range_], dtype=np.float64)
    s, a = pairs.stations, pairs.areas
    if not len(ends) or len(s) < 2:
        return pairs
    new = np.setdiff1d(ends[(ends > s[0]) & (ends < s[-1])], s)
    at = np.searchsorted(s, new)
    start, end = pair_ends(a)
    share = (new - s[at - 1]) / (s[at] - s[at - 1])
    between = start[at - 1] * (1.0 - share) + end[at - 1] * share
    stations = np.insert(s, at, new)
    areas = np.insert(a, at, between if a.ndim == 1 else between[:, None], axis=0)
    used = np.insert(pairs.used, at, pairs.used[at - 1])
    middle = (stations[:-1] + stations[1:]) / 2.0
    for lo, hi in ranges:
        used = used & ~((middle > lo) & (middle < hi))
    return Pairs(stations, areas, used)
