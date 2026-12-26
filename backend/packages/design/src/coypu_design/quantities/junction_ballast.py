"""The ballast of a junction (T-303, ADR 0027 §2).

The plain track's ballast stops at a junction's range (`junction_ranges`), so the junction measures the bed
there itself. Its volume has two parts:

- **The bed of its tracks.** What the junction's range took from each track, from that track's own section.
- **The bed its bearers add.** Across the main track, each bearer lies on a bed as wide as the bearer and the
  section's shoulder at both ends. The part of that width no plain bed holds already, on the junction's own
  tracks or on a neighbour's, is filled to the depth the section's bed has on the main track's axis, with the
  section's side slope at each free edge. Where a leg has rails and no bearer, the bed is a plain track's.

Two tracks of the junction that cross share their bed, which is counted once. Like the plain track's volume,
it includes the space the bearers take, and its lengths are measured on the main track's axis. A main track
with no ballast in its section, or with no current corridor, gives no bed to widen."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.quantities.junction_ranges import (
    Range,
    Ranges,
    merged,
    taken_of,
    without_ranges,
)
from coypu_design.quantities.measures_track import held_slots, layer_pairs, pairs_volume
from coypu_design.quantities.records import Pairs
from coypu_design.quantities.view import CorridorFact, JunctionFact, TrackFact
from coypu_design.sections.evaluate import CrossSection, target_crossing
from coypu_design.track.types import TrackRange, section_range
from coypu_kernel.geometry.alignment import Alignment

BALLAST: Final = "ballast"
"""The first word of the codes of the beds."""
NEAR_M: Final = 30.0
"""How far from the main track another track's bed is looked for."""
_NUDGE_M: Final = 1e-6
_EMPTY_M: Final = 1e-9


@dataclass(frozen=True, eq=False)
class Bed:
    """One ballast area of one region of a corridor, along the corridor's track (the host): the track it
    carries, its pairs, and per section the offsets of its crown's ends and its depth on that track's axis,
    NaN where it has none, and the shoulder, the plain bed's half width and the run of its slope that the
    section's parameters give there (`form`). `removed` is the volume that a junction's ranges take from
    it."""

    host: str
    track: str
    pairs: Pairs
    left: np.ndarray
    right: np.ndarray
    depth: np.ndarray
    form: np.ndarray  # (n, 3)
    removed: Callable[[Mapping[str, Ranges]], float]

    def at(self, station: float) -> tuple[float, float, float] | None:
        """The crown's ends and the depth at a station of the host, or None where the volume has no pair."""
        s = self.pairs.stations
        if len(s) < 2 or not s[0] <= station <= s[-1]:
            return None
        k = min(int(np.searchsorted(s, station, side="right")) - 1, len(s) - 2)
        if not self.pairs.used[k]:
            return None
        found = tuple(float(np.interp(station, s, column)) for column in (self.left, self.right, self.depth))
        return found if all(map(math.isfinite, found)) else None

    def form_at(self, station: float) -> tuple[float, float, float]:
        """The shoulder, the half width and the run at a station of the host (T-320)."""
        s = self.pairs.stations
        shoulder, half, run = (float(np.interp(station, s, column)) for column in self.form.T)
        return shoulder, half, run


def _thickness(x: np.ndarray, y: np.ndarray, at: float) -> float:
    """The height of a polygon over the offset `at`: between the highest and the lowest edge there."""
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    hit = (np.minimum(x, x2) <= at) & (at <= np.maximum(x, x2)) & (x != x2)
    if not hit.any():
        return 0.0
    crossed = y[hit] + (at - x[hit]) / (x2[hit] - x[hit]) * (y2[hit] - y[hit])
    return float(crossed.max() - crossed.min())


def _outline(x: np.ndarray, y: np.ndarray, axis: float) -> tuple[float, float, float]:
    """The ends of a bed's crown and its depth at `axis`. The crown ends at the outermost corners over which
    the bed is at least half as deep as on the axis: past them, only its side slopes lie."""
    if not (np.isfinite(x).all() and np.isfinite(y).all() and math.isfinite(axis)):
        return math.nan, math.nan, math.nan
    inside = min(max(axis, float(x.min()) + _NUDGE_M), float(x.max()) - _NUDGE_M)
    depth = _thickness(x, y, inside)
    if not depth > 0.0:
        return math.nan, math.nan, math.nan
    thick = [
        max(_thickness(x, y, float(at) - _NUDGE_M), _thickness(x, y, float(at) + _NUDGE_M)) >= depth / 2.0
        for at in x
    ]
    crown = x[np.array(thick)]
    return float(crown.min()), float(crown.max()), depth


def _axis(section: CrossSection, role: str | None) -> float:
    if role is None:
        return 0.0
    found = next((offset for name, _, offset, _ in section.targets if name == role), math.nan)
    if math.isnan(found) and section.other_track is not None and section.other_track[0] == role:
        return 0.0  # the other half of the one track that is left (T-317)
    return found


def _forms(members: Sequence[CrossSection], mode: str) -> np.ndarray:
    """Per section the shoulder, the half width and the run of the plain bed its own parameters give: they may
    change along the track (T-320). Sections that share their parameters are read once."""
    read: dict[int, tuple[float, float, float]] = {}
    for section in members:
        if id(section.parameters) not in read:
            form: TrackRange = section_range(section.station, section.station, mode, section.parameters)
            read[id(section.parameters)] = (
                form.ballast_shoulder_m,
                form.ballast_half_width_m,
                form.ballast_run,
            )
    return np.array([read[id(section.parameters)] for section in members])


def beds_of(track: TrackFact, fact: CorridorFact) -> list[Bed]:
    """Every ballast area of a track's corridor, per region."""
    found: list[Bed] = []
    for index, region in enumerate(fact.design.regions):
        members = [section for section in fact.corridor.sections if section.region == index]
        areas = [area for area in region.section.areas if area.code.split("_", 1)[0] == BALLAST]
        if not members or not areas:
            continue
        form = _forms(members, track.mode)
        bindings = dict(region.bindings)
        for area in areas:
            role = taken_of(region, members, {}).role_of(region.section, area)
            pairs = layer_pairs(members, area.points, area.code)
            corners = [held_slots(s, area.points, area.code) for s in members]
            outlines = np.array(
                [
                    _outline(s.offset[at], s.height[at], _axis(s, role)) if at else (math.nan,) * 3
                    for s, at in zip(members, corners, strict=True)
                ]
            )

            def removed(ranges, region=region, members=members, area=area, pairs=pairs) -> float:
                own = {**ranges, "": ranges.get(track.entity_id, ())}
                out = taken_of(region, members, own).of_area(region.section, area)
                return pairs_volume(pairs) - pairs_volume(without_ranges(pairs, out))

            carried = track.entity_id if role is None else bindings[role]
            found.append(Bed(track.entity_id, carried, pairs, *outlines.T, form, removed))
    return found


Interval = tuple[float, float]


def _joined(intervals: Iterable[Interval]) -> list[Interval]:
    """The union of intervals, sorted. Ends closer than a nanometre are one."""
    out: list[Interval] = []
    for lo, hi in sorted(intervals):
        if out and lo <= out[-1][1] + _EMPTY_M:
            out[-1] = (out[-1][0], max(out[-1][1], hi))
        else:
            out.append((lo, hi))
    return out


def bed_area(crowns: Iterable[Interval], depth: float, run: float) -> float:
    """The area of a bed of one depth under the union of `crowns`, with sides that fall 1 in `run`. Two sides
    that meet between two crowns leave the notch above them open."""
    union = _joined(crowns)
    if not union:
        return 0.0
    side = run * depth * depth / 2.0
    area = math.fsum(hi - lo for lo, hi in union) * depth + 2.0 * side
    for (_, a), (b, _) in zip(union, union[1:], strict=False):
        gap = b - a
        met = run > 0.0 and gap < 2.0 * run * depth
        area += gap * depth - gap * gap / (4.0 * run) if met else 2.0 * side
    return area


def _shared_area(crowns: Sequence[Interval], depth: float, run: float) -> float:
    """What the beds under `crowns` count twice: for each set of crowns that overlap, their own areas less the
    area under them all. Two beds whose crowns lie apart are counted as the plain tracks count them."""
    shared: list[float] = []
    for lo, hi in _joined(crowns):
        met = [(a, b) for a, b in crowns if lo <= a and b <= hi]
        if math.fsum(b - a for a, b in met) - (hi - lo) > _NUDGE_M:
            shared.append(math.fsum(bed_area([c], depth, run) for c in met) - bed_area(met, depth, run))
    return math.fsum(shared)


def _less(range_: Range, taken: Iterable[Range]) -> Ranges:
    """`range_` without the parts in `taken`."""
    lo, hi = range_
    out: list[Range] = []
    for a, b in merged(taken, lo, hi):
        if a > lo:
            out.append((lo, a))
        lo = b
    if hi > lo:
        out.append((lo, hi))
    return tuple(out)


def _cells(stations: Sequence[float], lo: float, hi: float) -> list[tuple[float, float, float | None]]:
    """The range cut into the length each row of bearers stands for, `(from, to, the row's station)`: half a
    spacing to each side, and up to the range's end when less than a spacing is left. A longer stretch with
    no bearer is cut into cells of a spacing, with no row."""
    if not stations:
        return []
    spacing = float(np.median(np.diff(stations))) if len(stations) > 1 else hi - lo
    ends = [(max(lo, s - spacing / 2.0), min(hi, s + spacing / 2.0)) for s in stations]
    cells: list[tuple[float, float, float | None]] = []
    cursor = lo
    for (a, b), s in zip(ends, stations, strict=True):
        if a - cursor >= spacing - _NUDGE_M:
            count = math.ceil((a - cursor) / spacing)
            edges = np.linspace(cursor, a, count + 1).tolist()
            cells.extend((p, q, None) for p, q in zip(edges, edges[1:], strict=False))
        else:
            a = cursor
        cells.append((a, b, s))
        cursor = b
    if hi - cursor >= spacing - _NUDGE_M:
        edges = np.linspace(cursor, hi, math.ceil((hi - cursor) / spacing) + 1).tolist()
        cells.extend((p, q, None) for p, q in zip(edges, edges[1:], strict=False))
    elif hi > cursor:
        cells[-1] = (cells[-1][0], hi, cells[-1][2])
    return cells


def _rail_crowns(fact: JunctionFact, station: float, half: float) -> list[Interval]:
    """The crowns of the tracks whose two rails run at `station`: `half` to each side of their middle."""
    found: dict[str, list[float]] = {}
    for line in fact.components.rails:
        s, y = line.points[:, 0], line.points[:, 1]
        if len(s) < 2 or not min(s[0], s[-1]) <= station <= max(s[0], s[-1]):
            continue
        order = slice(None) if s[-1] > s[0] else slice(None, None, -1)
        found.setdefault(line.track, []).append(float(np.interp(station, s[order], y[order])))
    middles = [(min(ys) + max(ys)) / 2.0 for ys in found.values() if len(ys) > 1]
    return [(y - half, y + half) for y in middles]


@dataclass(frozen=True, eq=False)
class _Beside:
    """Another track along the main one at the cells' middles: the station it is met at, its offset, and its
    direction (the cosine of the angle between the two)."""

    station: np.ndarray
    offset: np.ndarray
    cosine: np.ndarray


def _beside(main: Alignment, other: Alignment, at: np.ndarray) -> _Beside:
    station, offset = target_crossing(main, other, at)
    met = np.where(np.isfinite(station), station, other.horizontal.station_start)
    return _Beside(station, offset, np.cos(other.horizontal.heading(met) - main.horizontal.heading(at)))


def _crown_on_main(bed: Bed, beside: _Beside | None, k: int, station: float) -> tuple[Interval, float] | None:
    """A bed's crown across the main track at cell `k`, and its depth. `beside` is its host's place there."""
    if beside is None:
        found = bed.at(station)
        return None if found is None else ((found[0], found[1]), found[2])
    y, cosine = float(beside.offset[k]), float(beside.cosine[k])
    if not (math.isfinite(y) and abs(y) <= NEAR_M and abs(cosine) > 0.1):
        return None
    found = bed.at(float(beside.station[k]))
    if found is None:
        return None
    ends = sorted((y + found[0] / cosine, y + found[1] / cosine))
    return (ends[0], ends[1]), found[2]


def _added(fact: JunctionFact, beds: Sequence[Bed], hosts: Mapping[str, Alignment]) -> float:
    """The volume the bearers add to the plain beds along the junction, less a bed two of its tracks share."""
    held = [(lo, hi) for track, lo, hi in fact.extent if track == fact.track_id]
    if not held or not any(bed.track == fact.track_id for bed in beds):
        return 0.0
    rows: dict[float, list[Interval]] = {}
    for bearer in fact.components.bearers:
        half = bearer.length / 2.0 * math.cos(bearer.angle_rad)
        rows.setdefault(bearer.s, []).append((bearer.y_centre - half, bearer.y_centre + half))
    lo, hi = held[0]
    cells = _cells(sorted(s for s in rows if lo <= s <= hi), lo, hi)
    if not cells:
        return 0.0
    middles = np.array([(a + b) / 2.0 for a, b, _ in cells])
    others = {bed.host for bed in beds} - {fact.track_id}
    beside = {host: _beside(fact.main, hosts[host], middles) for host in sorted(others)}
    own = {track for track, _, _ in fact.extent}
    parts: list[float] = []
    for k, (a, b, row) in enumerate(cells):
        crowns: list[Interval] = []
        joint: list[Interval] = []
        depth, form = math.nan, None
        for bed in beds:
            found = _crown_on_main(bed, beside.get(bed.host), k, float(middles[k]))
            if found is None:
                continue
            crowns.append(found[0])
            if bed.track in own:
                joint.append(found[0])
            if bed.track == fact.track_id:
                at = float(middles[k] if bed.host == fact.track_id else beside[bed.host].station[k])
                depth, form = found[1], bed.form_at(at)
        if form is None:
            continue
        shoulder, half_width, run = form
        if row is None:
            legs = _rail_crowns(fact, float(middles[k]), half_width)
        else:
            legs = [(low - shoulder, high + shoulder) for low, high in rows[row]]
        area = bed_area([*crowns, *legs], depth, run) - bed_area(crowns, depth, run)
        parts.append((area - _shared_area(joint, depth, run)) * (b - a))
    return math.fsum(parts)


def junction_ballast(
    junctions: Sequence[JunctionFact], tracks: Sequence[TrackFact], corridors: Mapping[str, CorridorFact]
) -> dict[str, float]:
    """The ballast of each junction with bearers, by its id (see the module). A range two junctions share goes
    to the first of them along the track."""
    beds = [
        bed
        for track in tracks
        if track.entity_id in corridors
        for bed in beds_of(track, corridors[track.entity_id])
    ]
    if not beds:
        return {}
    hosts = {key: fact.design.alignment for key, fact in corridors.items()}
    claimed: dict[str, list[Range]] = {}
    found: dict[str, float] = {}
    for fact in sorted(junctions, key=lambda item: (item.track_id, item.station, item.entity_id)):
        ranges: dict[str, Ranges] = {}
        for track, lo, hi in fact.extent:
            ranges[track] = (*ranges.get(track, ()), *_less((lo, hi), claimed.get(track, ())))
            claimed.setdefault(track, []).append((lo, hi))
        if not fact.components.bearers:
            continue
        volume = math.fsum(bed.removed(ranges) for bed in beds) + _added(fact, beds, hosts)
        if volume > 0.0:
            found[fact.entity_id] = volume
    return found
