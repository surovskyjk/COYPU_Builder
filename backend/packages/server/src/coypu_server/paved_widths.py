"""The paved width of a street design (T-265, T-270): what the client draws as its carriageway strip and what
a tram crossing takes as the street's width.

A street is a design of a street mode (`STREET_MODES`). Its carriageway reaches, on each side, to the
outermost point coded `carriageway_edge` of its section, read at the middle of each region it is assigned.
Where the region's values change along the street (T-320), its spans are cut at the points of its tables, at
the ends of its ramps, and between them wherever a side has moved by `WIDTH_STEP_M`: each piece reads its own
middle, and the pieces beside a point or an end read that, so the widest and the narrowest place are kept.
A stretch with no region, and an imported street alignment over its whole range, read the same points of the
mode's section (`mode_section`): the project's own section of that mode, else the built-in example's. Only
where that section has no such point on a side does the fixed width apply (`DEFAULT_WIDTH_M`, round synthetic
values), and each span says which one it took (`PavedSpan.source`). A design of any other mode has no paved
width.

**Crossings (T-270).** Where a placed tram street crossing takes the street as its second track, the strip
leaves out the rails' footprint along the street (`crossing_gaps`): the street's stations of the solver's own
rails, each rail's gauge face and the outer edge of its head (the family's `head_width_m`), from end to end.
For straight tracks crossing at `angle` that is `0.5 · width / tan(angle) + (gauge / 2 + head) · sin(angle)`
either side of the crossing, since the solver lays the rails `0.5 · width / sin(angle)` either side along the
tram; no rail end lies under the strip at any angle. Each gap carries the carriageway's reach there and the
height of the tram's rail head over the street's profile at its four corners, so the client draws the gap as
a paved panel at the rail head by offsetting the street's own rows. Gaps that overlap, or lie closer than
`GAP_JOIN_M`, are one gap (T-272), so no sliver of strip is drawn between the tracks of a double line.
`width_spans`, what the crossing's solver reads, has no gap.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

from coypu_design.junctions import JunctionInfeasible
from coypu_design.sections.evaluate import CorridorDesign, SectionError, SectionRegion, section_at
from coypu_design.sections.schema import Section
from coypu_design.sections.sweep import along_stations
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.lrs import project_xy, to_xyz
from coypu_kernel.modes import Mode
from coypu_server.errors import ProtocolError
from coypu_server.session import DesignEntry, ProjectState

EDGE_CODE: Final = "carriageway_edge"
DEFAULT_WIDTH_M: Final[dict[Mode, float]] = {Mode.TROLLEYBUS: 7.0, Mode.ROAD_SERVICE: 6.0}
"""A street's carriageway width where no section says it: round example values, not taken from a standard."""
STREET_MODES: Final = frozenset(DEFAULT_WIDTH_M)
SECTION: Final = "section"
"""A span's width is its own region's section's."""
MODE_SECTION: Final = "mode_section"
"""A span's width is the mode's section's: a stretch with no region, or an imported street."""
FIXED: Final = "fixed"
"""A span's width is the fixed `DEFAULT_WIDTH_M` on at least one side: no section gave that side's edge."""
STATION_EPS_M: Final = 1e-9
GAP_JOIN_M: Final = 1.0
"""Two gaps of one street closer than this are one gap: the piece of strip between them is left out."""
MIN_SPAN_M: Final = 1e-3
"""No span is shorter than this: a region that ends this close to the next one, or to the street's end, is
taken up to it, and a piece this short beside a gap is left out."""


WIDTH_STEP_M: Final = 0.1
"""How far a side may move within one span of a region whose width changes along the street (T-320)."""
MOST_PIECES: Final = 50


@dataclass(frozen=True)
class PavedSpan:
    """The carriageway over `[station_from, station_to]`: `left_m` and `right_m` from the axis, each ≥ 0, and
    where they come from (`SECTION`, `MODE_SECTION` or `FIXED`)."""

    station_from: float
    station_to: float
    left_m: float
    right_m: float
    source: str = SECTION

    @property
    def width_m(self) -> float:
        return self.left_m + self.right_m


@dataclass(frozen=True)
class CrossingGap:
    """Where a tram crossing cuts the street's strip, over `[station_from, station_to]` of the street.
    `left_m` and `right_m` are the carriageway's reach at the crossing; `rise_m` the height of the tram's rail
    head over the street's profile at the gap's corners, in the order (from, left), (from, right), (to, left),
    (to, right). `junction_ids` are the crossings it holds, and `track_ids` their tram tracks."""

    station_from: float
    station_to: float
    left_m: float
    right_m: float
    rise_m: tuple[float, float, float, float]
    junction_ids: tuple[str, ...]
    track_ids: tuple[str, ...]


def is_street(entry: DesignEntry) -> bool:
    return entry.design.mode in STREET_MODES


def _station_range(project: ProjectState, entry: DesignEntry) -> tuple[float, float]:
    horizontal = _alignment(project, entry).horizontal
    return float(horizontal.stations[0]), float(horizontal.station_end)


def _alignment(project: ProjectState, entry: DesignEntry) -> Alignment:
    from coypu_server import sections  # deferred: sections imports commands, which imports junction_core

    return sections.design_alignment(project, entry)


def mode_section(project: ProjectState, mode: Mode) -> Section | None:
    """The section a street of `mode` with no region takes its width from: the project's own section of that
    mode (by name, then SHA-256), else the first built-in one by file name; None when neither exists."""
    from coypu_server import sections  # deferred, as in _alignment

    own = sorted(
        (record.name, sha)
        for sha, record in project.definitions.items()
        if record.kind == sections.SECTION_KIND
    )
    for _name, sha in own:
        try:
            section = sections.section_by_ref(project, sha)
        except ProtocolError:
            continue
        if section.mode == mode.value:
            return section
    for listed in sections.builtin_sections():
        if listed.section is not None and listed.section.mode == mode.value:
            return listed.section
    return None


def _edges(offsets: np.ndarray, codes: tuple[str, ...]) -> tuple[float | None, float | None]:
    """The outermost `carriageway_edge` left and right of the axis, None for a side that has none."""
    edge = np.asarray([offset for offset, code in zip(offsets, codes, strict=True) if code == EDGE_CODE])
    left = float(edge.max()) if edge.size and edge.max() > 0.0 else None
    right = float(-edge.min()) if edge.size and edge.min() < 0.0 else None
    return left, right


def _section_edges(
    alignment: Alignment, section: Section | None, lo: float, hi: float
) -> tuple[float | None, float | None]:
    """The edges of `section` alone over `[lo, hi]` of `alignment`, read at the middle with its own
    parameters; (None, None) without a section or where it cannot be read there."""
    if section is None:
        return None, None
    try:
        design = CorridorDesign(alignment, (SectionRegion(lo, hi, section),))
        cut = section_at(design, 0.5 * (lo + hi), 0)
    except (SectionError, ValueError):
        return None, None
    return _edges(cut.offset, cut.code)


def _span(
    lo: float,
    hi: float,
    own: tuple[float | None, float | None],
    fallback: tuple[float | None, float | None],
    half: float,
    source: str,
) -> PavedSpan:
    """A span whose sides take `own` first, then the mode section's `fallback`, then the fixed `half`."""
    sides: list[float] = []
    used: list[str] = []
    for mine, theirs in zip(own, fallback, strict=True):
        if mine is not None:
            sides.append(mine)
            used.append(source)
        elif theirs is not None:
            sides.append(theirs)
            used.append(MODE_SECTION)
        else:
            sides.append(half)
            used.append(FIXED)
    label = FIXED if FIXED in used else MODE_SECTION if MODE_SECTION in used else SECTION
    return PavedSpan(lo, hi, sides[0], sides[1], label)


def _filled(alignment: Alignment, section: Section | None, lo: float, hi: float, half: float) -> PavedSpan:
    return _span(lo, hi, (None, None), _section_edges(alignment, section, lo, hi), half, MODE_SECTION)


def _pieces(
    design: CorridorDesign, index: int, lo: float, hi: float
) -> list[tuple[float, float, tuple[float | None, float | None]]]:
    """The stretch `[lo, hi]` of a region in pieces of one width each (module docstring), with the edges each
    piece takes; a region with no value along the street is one piece."""

    def edges(station: float) -> tuple[float | None, float | None]:
        try:
            cut = section_at(design, station, index)
        except SectionError:
            return None, None
        return _edges(cut.offset, cut.code)

    inner = [s for s in along_stations(design, index) if lo + MIN_SPAN_M < s < hi - MIN_SPAN_M]
    if not inner:
        return [(lo, hi, edges(0.5 * (lo + hi)))]
    marks = [lo, *sorted(inner), hi]
    # a table or a ramp may step at its point: each stretch is read just inside its own ends
    out: list[tuple[float, float, tuple[float | None, float | None]]] = []
    for a, b in zip(marks, marks[1:], strict=False):
        nudge = min(MIN_SPAN_M, (b - a) / 4.0)
        ends = edges(a + nudge), edges(b - nudge)
        moved = [abs(p - q) for p, q in zip(*ends, strict=True) if p is not None and q is not None]
        by = max(moved, default=0.0)
        count = min(MOST_PIECES, 1 + math.ceil(by / WIDTH_STEP_M - 1e-6)) if by > STATION_EPS_M else 1
        count = max(1, min(count, int((b - a) / MIN_SPAN_M)))
        cuts = [a + (b - a) * k / count for k in range(count + 1)]
        for k, (p, q) in enumerate(zip(cuts, cuts[1:], strict=False)):
            at = a + nudge if k == 0 else b - nudge if k == count - 1 else 0.5 * (p + q)
            out.append((p, q, edges(at)))
    return out


def paved_spans(project: ProjectState, entry: DesignEntry) -> tuple[PavedSpan, ...]:
    """The street's carriageway along it, in station order, covering its whole range with no gap; () for a
    design that is not a street."""
    if not is_street(entry):
        return ()
    mode = entry.design.mode
    half = DEFAULT_WIDTH_M[mode] / 2.0
    alignment = _alignment(project, entry)
    start, end = float(alignment.horizontal.stations[0]), float(alignment.horizontal.station_end)
    fallback = mode_section(project, mode)
    if not entry.section_regions:
        return (_filled(alignment, fallback, start, end, half),)
    from coypu_server import sections  # deferred, as in _alignment

    try:
        design = sections.corridor_design(project, entry)
    except ProtocolError:
        return (_filled(alignment, fallback, start, end, half),)
    spans: list[PavedSpan] = []
    at = start
    for index, region in enumerate(design.regions):
        lo, hi = max(region.station_from, start), min(region.station_to, end)
        lo = at if lo - at < MIN_SPAN_M else lo
        hi = end if end - hi < MIN_SPAN_M else hi
        if hi - lo < MIN_SPAN_M:
            continue
        if lo > at:
            spans.append(_filled(alignment, fallback, at, lo, half))
        for a, b, own in _pieces(design, index, lo, hi):
            mode_edges = (None, None) if None not in own else _section_edges(alignment, fallback, a, b)
            spans.append(_span(a, b, own, mode_edges, half, SECTION))
        at = hi
    if at < end:
        spans.append(_filled(alignment, fallback, at, end, half))
    return tuple(spans)


def import_spans(project: ProjectState, alignment: Alignment) -> tuple[PavedSpan, ...]:
    """An imported alignment's carriageway: the mode section's edges over its whole range, else the fixed
    width; () for a rail one."""
    if alignment.mode not in STREET_MODES:
        return ()
    half = DEFAULT_WIDTH_M[alignment.mode] / 2.0
    start, end = float(alignment.horizontal.stations[0]), float(alignment.horizontal.station_end)
    return (_filled(alignment, mode_section(project, alignment.mode), start, end, half),)


def width_spans(project: ProjectState, entry: DesignEntry) -> tuple[tuple[float, float, float], ...]:
    """The street's carriageway widths `(station_from, station_to, width_m)`, as the crossing's solver takes
    them."""
    return tuple((span.station_from, span.station_to, span.width_m) for span in paved_spans(project, entry))


# --- crossings ------------------------------------------------------------------------------------------


def _reach_at(spans: tuple[PavedSpan, ...], station: float) -> tuple[float, float]:
    found = spans[0]
    for span in spans:
        if span.station_from - STATION_EPS_M <= station:
            found = span
    return found.left_m, found.right_m


def _rises(
    street: Alignment, tram: Alignment, lo: float, hi: float, left: float, right: float
) -> tuple[float, float, float, float]:
    """The tram's rail head over the street's profile at the gap's corners: (lo, left), (lo, right), (hi,
    left), (hi, right). A corner's height on the tram is its track plane's at the corner's foot on it."""
    stations = np.array([lo, lo, hi, hi])
    corners = to_xyz(street, stations, np.array([left, -right, left, -right]))
    s, y = project_xy(tram, corners[:, :2])
    heads = to_xyz(tram, s, y)[:, 2]
    rise = heads - corners[:, 2]
    return float(rise[0]), float(rise[1]), float(rise[2]), float(rise[3])


def _head_width(project: ProjectState, record) -> float:
    from coypu_server import junction_core  # deferred: junction_core imports this module

    family = junction_core.family_by_hash(project, record.family_hash)
    rail = None if family is None else family.family.rail
    return 0.0 if rail is None else float(rail.head_width_m)


def _rail_edges(tram: Alignment, rails, head: float) -> np.ndarray:
    """The plan points of the solver's rails: each rail's gauge face (its points, in the tram's LRS) and the
    outer edge of its head, `head` further from the axis."""
    s = np.concatenate([rail.points[:, 0] for rail in rails])
    y = np.concatenate([rail.points[:, 1] for rail in rails])
    outer = y + np.sign(y) * head
    return to_xyz(tram, np.concatenate([s, s]), np.concatenate([y, outer]))


def _gap_of(
    project: ProjectState, street_id: str, junction_id: str, record, spans: tuple[PavedSpan, ...]
) -> CrossingGap | None:
    from coypu_server import junction_core  # deferred: junction_core imports this module

    try:
        solved = junction_core.solve_record(project, junction_id, record)
    except JunctionInfeasible:
        return None
    main_id = record.placement.main
    on_main = [(lo, hi) for track, lo, hi in solved.solution.extent if track == main_id]
    if not on_main or street_id not in solved.tracks:
        return None
    lo, hi = on_main[0]
    tram, street = solved.tracks[main_id], solved.tracks[street_id]
    rails = solved.solution.components.rails
    if not rails:
        return None
    middle = 0.5 * (lo + hi)
    crossing = tram.horizontal.point(np.array([middle]))[:, :2]
    at = float(project_xy(street, crossing)[0][0])
    footprint = project_xy(street, _rail_edges(tram, rails, _head_width(project, record))[:, :2])[0]
    start, end = float(street.horizontal.stations[0]), float(street.horizontal.station_end)
    gap_from, gap_to = max(float(footprint.min()), start), min(float(footprint.max()), end)
    if gap_to <= gap_from:
        return None
    left, right = _reach_at(spans, at)
    rise = _rises(street, tram, gap_from, gap_to, left, right)
    return CrossingGap(gap_from, gap_to, left, right, rise, (junction_id,), (main_id,))


def _merged(gaps: list[CrossingGap]) -> tuple[CrossingGap, ...]:
    out: list[CrossingGap] = []
    for gap in sorted(gaps, key=lambda item: (item.station_from, item.station_to)):
        if not out or gap.station_from - out[-1].station_to >= GAP_JOIN_M:
            out.append(gap)
            continue
        last = out[-1]
        ends = gap if gap.station_to > last.station_to else last
        out[-1] = CrossingGap(
            last.station_from,
            ends.station_to,
            max(last.left_m, gap.left_m),
            max(last.right_m, gap.right_m),
            (last.rise_m[0], last.rise_m[1], ends.rise_m[2], ends.rise_m[3]),
            tuple(sorted({*last.junction_ids, *gap.junction_ids})),
            tuple(sorted({*last.track_ids, *gap.track_ids})),
        )
    return tuple(out)


def crossing_gaps(
    project: ProjectState, entry: DesignEntry, spans: tuple[PavedSpan, ...] | None = None
) -> tuple[CrossingGap, ...]:
    """The gaps the tram street crossings on this street cut in its strip, in station order (module
    docstring); () for a design that is not a street, and for a crossing that does not solve."""
    from coypu_server import junction_core  # deferred, as in _gap_of

    if not is_street(entry):
        return ()
    spans = paved_spans(project, entry) if spans is None else spans
    if not spans:
        return ()
    street_id = entry.row.id
    found: list[CrossingGap] = []
    for junction_id, (_row, record) in junction_core.rows(project, entry.variant_id).items():
        if record.placement.second != street_id or record.status == junction_core.FLAGGED:
            continue
        family = junction_core.family_by_hash(project, record.family_hash)
        if family is None or entry.design.mode not in family.family.streets:
            continue
        gap = _gap_of(project, street_id, junction_id, record, spans)
        if gap is not None:
            found.append(gap)
    return _merged(found)


def level_crossing_cuts(
    project: ProjectState, entry: DesignEntry
) -> dict[tuple[str, ...], tuple[float, float]]:
    """By generator and its two ramps, the stations of this road that a whole level crossing's deck and ramps
    pave (T-280), from the start of one ramp to the start of the other: the strip leaves them out, so the
    flangeways stay open. A crossing whose ramp falls off the road, and a bare deck and barriers, cut
    nothing."""
    from coypu_design.systems import layout
    from coypu_design.systems.engine import RuleSpec
    from coypu_model.anchor import LrsAnchor
    from coypu_server.placement_scene import generators_of, objects_of

    if entry.design.mode.value not in layout.ROAD_MODES:
        return {}
    road_id = entry.row.id
    mine = {
        row.id
        for row, record in generators_of(project, entry.variant_id)
        if isinstance(record.spec, RuleSpec) and record.spec.road == road_id
    }
    if not mine:
        return {}
    ends: dict[str, list[tuple[float, str]]] = {}
    for row, record in objects_of(project, entry.variant_id):
        if record.generator not in mine or not (record.slot or "").startswith("ramp@"):
            continue
        if isinstance(record.placement, LrsAnchor) and record.placement.alignment_id == road_id:
            ends.setdefault(record.generator, []).append((float(record.placement.s), row.id))
    return {
        (key, *(ramp for _s, ramp in sorted(pair))): (min(pair)[0], max(pair)[0])
        for key, pair in sorted(ends.items())
        if len(pair) == 2
    }


def cut(spans: tuple[PavedSpan, ...], gaps: tuple[CrossingGap, ...]) -> tuple[PavedSpan, ...]:
    """`spans` with every gap left out: a span a gap overlaps keeps only its parts outside it, each ending
    exactly at the gap's stations; a part shorter than `MIN_SPAN_M` is left out."""
    out: list[PavedSpan] = []
    for span in spans:
        pieces = [(span.station_from, span.station_to)]
        for gap in gaps:
            kept: list[tuple[float, float]] = []
            for lo, hi in pieces:
                if gap.station_to <= lo or gap.station_from >= hi:
                    kept.append((lo, hi))
                    continue
                if gap.station_from > lo:
                    kept.append((lo, gap.station_from))
                if gap.station_to < hi:
                    kept.append((gap.station_to, hi))
            pieces = kept
        out.extend(
            PavedSpan(lo, hi, span.left_m, span.right_m, span.source)
            for lo, hi in pieces
            if hi - lo >= MIN_SPAN_M
        )
    return tuple(out)


__all__ = [
    "DEFAULT_WIDTH_M",
    "EDGE_CODE",
    "FIXED",
    "MODE_SECTION",
    "SECTION",
    "STREET_MODES",
    "CrossingGap",
    "PavedSpan",
    "crossing_gaps",
    "cut",
    "import_spans",
    "is_street",
    "level_crossing_cuts",
    "mode_section",
    "paved_spans",
    "width_spans",
]
