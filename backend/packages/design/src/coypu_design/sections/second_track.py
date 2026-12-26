"""What a double-track section says of its other track (T-317): where it is missing, and where it lies at
another distance than the section declares. The build, the assignment, the quantities and the checks all say
it from here, so that none of them stays silent about volumes that rest on another spacing.

A section that names its `other_track` follows the real spacing, and lays one track where the other is
missing. One that only binds a role (a text from before T-317) keeps the spacing it declares, whatever the
tracks do, and leaves the missing track's components out: `follows` tells the two apart."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.sections.evaluate import (
    CorridorDesign,
    CrossSection,
    role_targets,
    target_crossing,
)
from coypu_design.sections.schema import EITHER, Section
from coypu_design.sections.sweep import TRACK_END_M, displayed_grid, key_stations

SPACING_TOLERANCE_M: Final = 0.005
SPACING_PARAMETER: Final = "track_spacing"
"""The parameter that holds the spacing of a section without an `other_track` block, by the packs' custom."""
ASSIGNED_SPACING_M: Final = 25.0
"""How far apart an assignment looks at the two tracks, besides the key stations."""
MISSING: Final = "missing"
SPACING: Final = "spacing"


@dataclass(frozen=True)
class SecondTrackFact:
    """One thing to say of a region's other track, from `s_from` to `s_to`: `missing`, or `spacing`, with the
    spacing the section declares and the real one where it differs most, below zero on the wrong side."""

    kind: str
    region: int
    role: str
    s_from: float
    s_to: float
    follows: bool
    declared: float | None = None
    real: float | None = None
    at: float | None = None

    @property
    def difference(self) -> float:
        return 0.0 if self.declared is None or self.real is None else abs(self.real - self.declared)


@dataclass(frozen=True)
class SpacingRow:
    """The other track at one station: its signed offset (NaN where the section line misses it), the side the
    section's text puts it on, and the spacing it declares."""

    station: float
    role: str
    offset: float
    side: int
    declared: float
    follows: bool

    @property
    def real(self) -> float:
        return self.side * self.offset

    @property
    def differs(self) -> bool:
        return abs(self.real - self.declared) > SPACING_TOLERANCE_M + 1e-9  # False for a missing track


def row_of(section: CrossSection) -> SpacingRow | None:
    """The other track of a double-track section, or None for any other section."""
    if section.other_track is not None:
        role, side, declared, offset = section.other_track
        return SpacingRow(section.station, role, offset, side, declared, True)
    declared = section.parameters.get(SPACING_PARAMETER)
    if len(section.targets) != 1 or declared is None:
        return None
    role, _station, offset, _height = section.targets[0]
    return SpacingRow(section.station, role, offset, 1, float(declared), False)


def _runs(wanted: Sequence[bool]) -> Iterable[tuple[int, int]]:
    first: int | None = None
    for index, held in enumerate(wanted):
        if held and first is None:
            first = index
        elif not held and first is not None:
            yield first, index - 1
            first = None
    if first is not None:
        yield first, len(wanted) - 1


def _missing(stations: Sequence[float], offsets: Sequence[float]) -> list[tuple[float, float]]:
    """The stretches without the track. The sweep holds a section `TRACK_END_M` past the track's end, so a
    stretch that starts or ends there starts or ends at the track itself."""
    spans = []
    for first, last in _runs([math.isnan(offset) for offset in offsets]):
        lo, hi = stations[first], stations[last]
        if first > 0 and lo - stations[first - 1] <= 2.0 * TRACK_END_M:
            lo = stations[first - 1]
        if last + 1 < len(stations) and stations[last + 1] - hi <= 2.0 * TRACK_END_M:
            hi = stations[last + 1]
        spans.append((lo, hi))
    return spans


def missing_spans(sections: Sequence[CrossSection], role: str) -> tuple[tuple[float, float], ...]:
    """Where the sections of one region miss the track bound to `role`, in station order."""
    held = [(s.station, offset) for s in sections for name, _, offset, _ in s.targets if name == role]
    return tuple(_missing([station for station, _ in held], [offset for _, offset in held]))


def _facts(region: int, rows: Sequence[SpacingRow]) -> list[SecondTrackFact]:
    if not rows:
        return []
    role, follows = rows[0].role, rows[0].follows
    found = [
        SecondTrackFact(MISSING, region, role, lo, hi, follows)
        for lo, hi in _missing([row.station for row in rows], [row.offset for row in rows])
    ]
    for first, last in _runs([row.differs for row in rows]):
        worst = max(rows[first : last + 1], key=lambda row: abs(row.real - row.declared))
        found.append(
            SecondTrackFact(
                SPACING,
                region,
                role,
                rows[first].station,
                rows[last].station,
                follows,
                worst.declared,
                worst.real,
                worst.station,
            )
        )
    return found


def _sorted(found: Iterable[SecondTrackFact]) -> tuple[SecondTrackFact, ...]:
    return tuple(sorted(found, key=lambda fact: (fact.region, fact.s_from, fact.kind)))


def facts_of(sections: Iterable[CrossSection]) -> tuple[SecondTrackFact, ...]:
    """What is to be said of the other tracks of a corridor's sections, by region and station."""
    rows: dict[int, list[SpacingRow]] = {}
    for section in sections:
        row = row_of(section)
        if row is not None:
            rows.setdefault(section.region, []).append(row)
    return _sorted(fact for region, held in rows.items() for fact in _facts(region, held))


def _role_of(section: Section) -> str | None:
    """The role of a double-track section's other track, as `row_of` reads it from a built one."""
    if section.other_track is not None:
        return section.other_track.target
    named = any(name == SPACING_PARAMETER for name, _ in section.parameters)
    return next(iter(section.roles)) if named and len(section.roles) == 1 else None


def assigned_facts(design: CorridorDesign) -> tuple[SecondTrackFact, ...]:
    """The same of a design that is not built: the tracks are looked at every `ASSIGNED_SPACING_M` and at the
    key stations. No section is evaluated and no ground is read."""
    roles = [_role_of(region.section) for region in design.regions]
    if not any(roles):
        return ()
    alignment = design.alignment
    grid = displayed_grid(alignment.station_start, alignment.station_end, ASSIGNED_SPACING_M)
    stations = np.unique(np.concatenate([grid, key_stations(design, along=False)]))
    offsets = {
        name: target_crossing(alignment, design.targets[name], stations)[1] for name in role_targets(design)
    }
    found: list[SecondTrackFact] = []
    for index, (region, role, prepared) in enumerate(
        zip(design.regions, roles, design.prepared, strict=True)
    ):
        if role is None:
            continue
        track = region.section.other_track
        declared = prepared.values.parameters[SPACING_PARAMETER if track is None else track.spacing]
        rows = []
        for k in np.flatnonzero((stations >= region.station_from) & (stations <= region.station_to)):
            offset = float(offsets[region.binding(role)][k])
            side = 1 if track is None else track.sign
            if track is not None and track.side == EITHER and offset < 0.0:
                side = -1
            rows.append(SpacingRow(float(stations[k]), role, offset, side, declared, track is not None))
        found.extend(_facts(index, rows))
    return _sorted(found)
