"""The solids of a corridor between two stations (T-322): each layer of its sections, its cut, its fill, the
fill's zones and its topsoil, with the volume of each and its area at one station.

A volume is measured as the quantities measure it, over the same pairs of sections and with the junctions'
ranges left out of a track's bed, so the solids of a whole region are its records. An end between two
sections takes the area there linear between the two, as a split at a breakpoint does (`split`). A volume that
depends on a measuring rule has its value by the project's rule and the other beside it.

The area is that of the section's own plane, not the one a curve's volume counts (`earthworks.swept`), and a
bed's area without its sleepers is the mean along the track."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from coypu_design.quantities.junction_ranges import Ranges, is_bed, taken_of, without_ranges
from coypu_design.quantities.measures_track import (
    FILL,
    area_pairs,
    bed_space,
    bed_values,
    fill_values,
    layer_measure,
    outlines,
    pairs_volume,
    region_space,
)
from coypu_design.quantities.records import Other, Pairs, chosen
from coypu_design.quantities.rules import DEDUCTED, INCLUDED, MeasureRules
from coypu_design.quantities.split import pairs_between
from coypu_design.quantities.view import CorridorFact
from coypu_design.sections.evaluate import CrossSection, SectionRegion
from coypu_design.sections.sweep import ORIGINAL_GROUND, STRIPPED_GROUND, swept_areas

LAYER: Final = "layer"
CUT_KIND: Final = "cut"
FILL_KIND: Final = "fill"
ZONE: Final = "fill_zone"
TOPSOIL: Final = "topsoil"
KINDS: Final = (LAYER, FILL_KIND, ZONE, CUT_KIND, TOPSOIL)
"""The kinds of solid, in the order they are listed. A fill's zones follow it and are parts of it."""


@dataclass(frozen=True)
class Measure:
    """A solid by one value of its measuring rule, or by none (an empty `basis`): its volume between the
    stations, and its area at the station asked for, None where the solid is not there."""

    basis: str
    volume: float
    area: float | None


@dataclass(frozen=True)
class Solid:
    """One solid. `code` is its quantity's code, and `name` its own: an area's or a zone's, else its kind.
    `title` and `material` are what the section says of it, empty where it says nothing."""

    kind: str
    code: str
    name: str
    title: str
    material: str
    measure: Measure
    other: tuple[Measure, ...] = ()
    sleepers: str = ""


@dataclass
class _Held:
    """A solid while its regions are summed: its volume and its area by each basis."""

    title: str
    material: str
    sleepers: str
    volumes: dict[str, list[float]] = field(default_factory=dict)
    areas: dict[str, float | None] = field(default_factory=dict)


def corridor_solids(
    fact: CorridorFact,
    mode: str,
    rules: MeasureRules,
    station_from: float,
    station_to: float,
    station: float | None = None,
    junctions: Mapping[str, Ranges] | None = None,
) -> tuple[Solid, ...]:
    """The solids of a corridor between `station_from` and `station_to`, by kind and in the order the sections
    name them, each summed over the regions between the two that have it. `junctions` holds each track's
    junction ranges by its id, this one's under the empty text."""
    held: dict[tuple[str, str, str], _Held] = {}
    stations = np.array([], dtype=np.float64)
    for index, region in enumerate(fact.design.regions):
        run = [section for section in fact.corridor.sections if section.region == index]
        members = _between(run, station_from, station_to, station)
        if len(members) < 2:
            continue
        stations = np.array([section.station for section in members], dtype=np.float64)
        for kind, code, name, title, material, sleepers, values, planes in _region_solids(
            fact, region, run, members, mode, junctions or {}
        ):
            own = held.setdefault((kind, code, name), _Held(title, material, sleepers))
            for value in values:
                assert value.pairs is not None
                volume = _volume(value.pairs, station_from, station_to)
                own.volumes.setdefault(value.basis, []).append(volume)
                own.areas.setdefault(value.basis, None)
                if station is not None and _counted(value.pairs, station):
                    own.areas[value.basis] = float(np.interp(station, stations, planes[value.basis]))
    order = {kind: k for k, kind in enumerate(KINDS)}
    out: list[Solid] = []
    for (kind, code, name), item in sorted(held.items(), key=lambda entry: order[entry[0][0]]):
        found = [Other(basis, math.fsum(volumes)) for basis, volumes in item.volumes.items()]
        first, other = chosen(found, rules.of(found[0].basis) if found[0].basis else "")
        measures = [Measure(value.basis, value.value, item.areas[value.basis]) for value in (first, *other)]
        out.append(
            Solid(
                kind, code, name, item.title, item.material, measures[0], tuple(measures[1:]), item.sleepers
            )
        )
    return tuple(out)


def _between(
    run: Sequence[CrossSection], station_from: float, station_to: float, station: float | None
) -> Sequence[CrossSection]:
    """The sections of a region that the volumes between two stations and the areas at `station` need; none
    for a region outside the two stations."""
    if not run or run[-1].station <= station_from or run[0].station >= station_to:
        return ()
    lo, hi = station_from, station_to
    if station is not None and run[0].station <= station <= run[-1].station:
        lo, hi = min(lo, station), max(hi, station)
    at = np.array([section.station for section in run], dtype=np.float64)
    first = max(int(np.searchsorted(at, lo, side="right")) - 1, 0)
    return run[first : int(np.searchsorted(at, hi, side="left")) + 1]


def _volume(pairs: Pairs, station_from: float, station_to: float) -> float:
    """The volume between two stations: the pairs wholly between them, and the parts of the two at the ends
    as a split takes them."""
    s = pairs.stations
    first, last = (
        np.searchsorted(s, station_from, side="left"),
        np.searchsorted(s, station_to, side="right") - 1,
    )
    if last <= first:
        return pairs_between(pairs, [(station_from, station_to)]).get(0, 0.0)
    parts = [pairs_volume(Pairs(s[first : last + 1], pairs.areas[first : last + 1], pairs.used[first:last]))]
    for k, lo, hi in ((first - 1, station_from, s[first]), (last, s[last], station_to)):
        if 0 <= k < len(s) - 1:
            end = Pairs(s[k : k + 2], pairs.areas[k : k + 2], pairs.used[k : k + 1])
            parts.append(pairs_between(end, [(float(lo), float(hi))]).get(0, 0.0))
    return math.fsum(parts)


_Found = tuple[str, str, str, str, str, str, tuple[Other, ...], dict[str, np.ndarray]]


def _region_solids(
    fact: CorridorFact,
    region: SectionRegion,
    run: Sequence[CrossSection],
    members: Sequence[CrossSection],
    mode: str,
    junctions: Mapping[str, Ranges],
) -> list[_Found]:
    """The solids of one region, whose sections are `run`, over its sections `members`: kind, code, name,
    title, material, whose sleepers a bed deducts, its pairs by each basis, and its areas in the sections'
    planes by each basis."""
    section = region.section
    found: list[_Found] = []
    taken = taken_of(region, run, junctions)
    beds = [area for area in section.areas if is_bed(area.code)]
    space = region_space(fact.design, region, members, taken.tracks, mode) if beds else None
    for area in section.areas:
        ranges = taken.of_area(section, area)
        shapes = tuple(outlines(members, area.points, area.code))
        plane, pairs = layer_measure(members, area.points, area.code, shapes)
        if space is not None and area in beds:
            taken_space = bed_space(len(members), shapes, space)
            values = bed_values(pairs, taken_space, ranges)
            planes = {INCLUDED: plane, DEDUCTED: np.maximum(plane - taken_space, 0.0)}
        else:
            pairs = without_ranges(pairs, ranges)
            values, planes = (Other("", pairs_volume(pairs), pairs),), {"": plane}
        sleepers = space.source if len(values) > 1 and space is not None else ""
        code = f"layer.{area.code}.volume"
        found.append((LAYER, code, area.code, area.title, area.material, sleepers, values, planes))
    if section.daylight is None:
        return found
    whole = fill_values(members, zones=False)[FILL]
    planes = {
        ORIGINAL_GROUND: np.array([item.fill_area for item in members]),
        STRIPPED_GROUND: np.array([item.stripped_fill[0] for item in members]),
    }
    found.append((FILL_KIND, FILL, FILL_KIND, "", "", "", whole, planes))
    parts = fill_values(members) if section.daylight.fill.zones else {}
    for k, zone in enumerate(section.daylight.fill.zones):
        code = f"{FILL}.{zone.code}"
        planes = {
            ORIGINAL_GROUND: np.array([item.fill_zones[k].area for item in members]),
            STRIPPED_GROUND: np.array([item.fill_zones[k].stripped_area for item in members]),
        }
        found.append((ZONE, code, zone.code, zone.title, zone.material, "", parts[code], planes))
    for kind, name in ((CUT_KIND, "cut_area"), (TOPSOIL, "topsoil_area")):
        pairs = area_pairs(members, swept_areas(members, name))
        plane = np.array([getattr(item, name) for item in members])
        values = (Other("", pairs_volume(pairs), pairs),)
        found.append((kind, f"earthworks.{kind}", kind, "", "", "", values, {"": plane}))
    return found


def _counted(pairs: Pairs, station: float) -> bool:
    """Whether the volume counts the stretch `station` lies on: not where the ground is not known, a structure
    clears the section or a junction has its own bed."""
    s = pairs.stations
    if len(s) < 2 or not s[0] <= station <= s[-1]:
        return False
    k = min(max(int(np.searchsorted(s, station, side="right")) - 1, 0), len(s) - 2)
    return bool(pairs.used[k])
