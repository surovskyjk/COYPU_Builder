"""The cross-section view (ADR 0023 §4; T-218 A, contracts A1 to A6): registered for the kind `cross_section`.

**Stations** (contract A1). The target is `Stations(alignment_id, stations)`, or an `AlignmentRange` whose
stations are those of `displayed_grid` at the option `spacing_m` (default `DEFAULT_SPACING_M`): the range's
ends and every station whose displayed chainage is a multiple of the spacing. `extra_stations` adds stations,
and `include` adds the ends of every structure on the track (`structure_ends`) and the bounds of every region
(`region_changes`) within the target's range. The stations are sorted and merged within `MERGE_M`: a station
named by the target, `extra_stations` or `include` is kept before a grid station, so a bridge's end is drawn
at its exact station. A station outside the track or outside every region gives `drawing.section_missing`.

**Sections** come from the track's sweep cache by station (`SectionTrack.cached`, a section within
`CACHE_TOL_M` of the station). A station the cache does not hold (a cold or stale cache, or a station the
sweep skipped) is evaluated on the corridor design as `corridor.section` evaluates it, all of them in one
batch, on the composer's worker thread. On a bridge's deck, where the bridge removes the earthworks
(`SectionStructure.deck_top`), a section is drawn as `corridor.section` draws it there (T-269): its track bed
alone, the ballast on the deck's top, with no formation, sub-ballast or earthworks layer (`on_deck`).

**The grid** (contract A2). The cells fill the frame in station order, down each column from the top, the
columns left to right. An automatic cell is as wide as `side_m` at the scale (by default the sections'
extents, left and right of the axis, plus `SIDE_MARGIN_M` each side, so the widest section plus 4 m), and as
tall as the largest height range plus `HEIGHT_MARGIN_M`, plus the point table and an 8 mm title; both sizes
are rounded up to 5 mm. The stations that do not fit give `drawing.sections_overflow {first_station, count}`.

**One transform** (contract A3). The viewport's frame is `local` with its model origin at the frame's centre
and θ = 0 whatever its orientation (`section_frame`), so one transform at 1:N shows every cell. A section is
seen looking towards increasing station: a point at offset y (left positive) and height H is drawn at the
model point `origin + (−y, H − datum)`, where `origin` is the model point of the cell's axis at its datum (its
paper offset times N / 1000). The datum is the cell's lowest height (the section's points and the ground
within `side_m`) minus `DATUM_BELOW_M`, rounded down to a whole metre, and is labelled with `label.datum`.

**Content** (contract A4): `xsec.ground` (broken where a sample has no ground), `xsec.link.<code>` (fallback
`xsec.link`) for every link, the daylight slopes included, `xsec.axis` (the axis and a marker at the design
height), `xsec.point` (a tick at each coded point), the title `label.xsec_title`, and for a structure section
`label.xsec_structure` with no earthworks, for a section with no ground `label.xsec_no_ground`. Everything is
clipped to the window `side_m`, so no cell draws into its neighbour. A structure's outline (T-257: a noise
wall, a cut-and-cover box, a portal's headwall, an underpass) is drawn in `structure.<plan kind>`, fallback
`structure`. The trenches, troughs, pipes and cables the section cuts (T-282) are drawn on `cable.*`.

**Point table and areas** (contract A5; T-253 contract 1). Two rows under the section, `band.offset.title` and
`band.height.title`, hold vertical texts at the x of each point the style's `cross_section.table_codes` names
(`table_entries`), in its order, a code's points by index; `*` names every other code, at its place, by
growing |y|. Besides the section's codes, `track_axis` names the alignment's axis and each target's
(`CrossSection.targets`), at the centre of the track plane, and `ditch_bottom` the middle of each side's ditch
bottom (`derived_points`). The default (`DEFAULT_TABLE_CODES`) is the track axes, the formation edges, the
ditch bottoms and the daylight points; `[daylight, formation_edge, "*"]` is T-218 A's table. A named point
whose texts read as those of a point before it gives no entry. A coded point the style does not name keeps its
tick and has no entry. A point whose texts would overlap one placed before it (or the row's title, or leave
the cell) is left out and reported in `unplaced` as `xsec:<station in mm>:<code>`. With `areas`, the cut and
fill between the ground and the surface the earthworks are measured to (`earthwork_surface`: the subgrade or
the formation, and the daylight slopes; the cut from under the topsoil strip) are hatched `cut` and `fill`
on `xsec.cut` and `xsec.fill`, with `label.xsec_areas`; each lobe is split at the exact crossings, so the
polygons have the section's `cut_area` and `fill_area`. Each of the
section's `areas` (T-211 A) is outlined on `xsec.area.<code>` (fallback `xsec.area`) and labelled
`label.xsec_layer_area` with the record's area (`polygon_areas`). The formation layer under the areas
(T-258, `formation_layers`) is outlined on `xsec.area.formation_layer`: between the lower of the `top`
surface and the areas' undersides above, and the `formation` surface below, where the first lies higher.
The style's `hatch_by` hatches each closed area by its code (`compose`, T-258).

**Dimensions** (contract A6) whose track anchors name the target track at a cell's station resolve
`TrackPoint(s, y, h)` in that cell, through T-216 B's engine; any other gives
`drawing.dimension_anchor_lost`.

**Options** (`viewport.options`): `spacing_m`, `extra_stations` and `include` (lists, or comma-separated
text), `cell_mm` and `side_m` (a pair, or `auto`), `point_table` and `areas` (booleans, default true).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np

from coypu_design.alignment.chainage import displayed_station
from coypu_design.earthworks import FLAG_NO_GROUND, FLAG_STRUCTURE
from coypu_design.quantities.measures_track import polygon_areas, slots
from coypu_design.sections.evaluate import CrossSection, earthwork_surface, evaluate_sections, surface_at
from coypu_design.sections.schema import SectionError
from coypu_design.sections.sweep import MIN_SPACING_M, displayed_grid, plan
from coypu_design.structures.outline import track_bed_on_deck
from coypu_drafting.annotate.candidates import point_candidates
from coypu_drafting.annotate.common import LABEL_GAP_MM, LABEL_ROLE, Annotation, joined
from coypu_drafting.annotate.dimensions import DimensionEngine, section_point
from coypu_drafting.annotate.labels import LabelRequest
from coypu_drafting.definitions import TABLE_REST, DrawingStyle
from coypu_drafting.formats import format_number, style_label, style_word
from coypu_drafting.model import (
    AlignmentRange,
    Anchor,
    Dimension,
    DrawingIssue,
    Fill,
    Path,
    Stations,
    Text,
    TrackPoint,
    UnplacedLabel,
    Viewport,
    ViewportFrame,
)
from coypu_drafting.text import FontMetrics, fit_text, text_box, text_width
from coypu_drafting.transform import ViewTransform
from coypu_drafting.view import (
    HEIGHT_SYSTEM_FIELD,
    ComposeContext,
    DrawingView,
    SectionTrack,
    ViewContent,
    register_frame,
    register_view,
)
from coypu_drafting.views.cables import section_part
from coypu_kernel.cancel import CancelToken
from coypu_kernel.lrs import frames
from coypu_kernel.messages import MessageError

KIND: Final = "cross_section"
DEFAULT_SPACING_M: Final = 20.0
MERGE_M: Final = 0.5
"""Stations closer than this are one (contract A1)."""
STATION_TOL_M: Final = 1e-6
CACHE_TOL_M: Final = 1e-9
"""A cached section serves a station within this of its own."""
SIDE_MARGIN_M: Final = 2.0
HEIGHT_MARGIN_M: Final = 3.0
DATUM_BELOW_M: Final = 1.0
TITLE_MM: Final = 8.0
ROUND_MM: Final = 5.0
FIT_EPS: Final = 1e-9
TABLE_PAD_MM: Final = 1.0
TEXT_INSET_MM: Final = 1.0
TICK_MM: Final = 1.5
MARKER_MM: Final = 2.0
OVERLAP_EPS: Final = 1e-9
AREA_PRIORITY: Final = 40
INCLUDE_KINDS: Final = ("structure_ends", "region_changes")
DAYLIGHT: Final = "daylight"
FORMATION_EDGE: Final = "formation_edge"
TRACK_AXIS: Final = "track_axis"
"""The table's name for each track's axis, which no section point carries (T-253)."""
DITCH_BOTTOM: Final = "ditch_bottom"
"""The table's name for each ditch's bottom, whose points carry no code (T-253)."""
DITCH_LINK: Final = "ditch"
EVERY_CODE: Final = (DAYLIGHT, FORMATION_EDGE, TABLE_REST)
"""T-218 A's table: daylight points, formation edges, then every other code by growing |y|."""
LEVEL_TOL_M: Final = 1e-9
"""A ditch point this close to the ditch's lowest height is on its bottom."""

GROUND: Final = "xsec.ground"
LINK: Final = "xsec.link"
AXIS: Final = "xsec.axis"
POINT: Final = "xsec.point"
CUT: Final = "xsec.cut"
FILL: Final = "xsec.fill"
AREA: Final = "xsec.area"
TOP_LINK: Final = "top"
FORMATION_LINK: Final = "formation"
FORMATION_LAYER: Final = "formation_layer"
"""The code of the derived layer between the areas and the formation (T-258)."""
LAYER_TOL_M: Final = 1e-6
"""A formation layer thinner than this is none."""
DATUM: Final = "xsec.datum"
STRUCTURE: Final = "structure"  # T-257: the fallback layer of a structure's outline
TABLE: Final = "xsec.table"
TEXT_LAYER: Final = "annotation"
TITLE_ROLE: Final = "field"
TABLE_ROLE: Final = "table"


# --- options ------------------------------------------------------------------------------------------------


def _option(viewport: Viewport, name: str, default: Any = None) -> Any:
    options: Mapping[str, Any] = viewport.options
    return options.get(name, default)


def _parts(value: Any) -> list[Any]:
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [value]
    return []


def _floats(value: Any) -> tuple[float, ...]:
    """A list option of numbers: a list, one number, or comma-separated text; what is not a finite number is
    left out."""
    out: list[float] = []
    for part in _parts(value):
        try:
            number = float(part)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            out.append(number)
    return tuple(out)


def _texts(value: Any) -> tuple[str, ...]:
    return tuple(str(part) for part in _parts(value))


def _pair(value: Any) -> tuple[float, float] | None:
    """A pair option (`cell_mm`, `side_m`): two positive numbers, else None (automatic)."""
    numbers = _floats(value)
    if len(numbers) != 2 or min(numbers) <= 0.0:
        return None
    return numbers[0], numbers[1]


def _flag(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "0", "no", "off", "")
    if isinstance(value, (int, float)):
        return bool(value)
    return default


# --- stations and sections ----------------------------------------------------------------------------------


def merge_stations(entries: Sequence[tuple[float, int]]) -> tuple[float, ...]:
    """The stations of `(station, rank)` entries, sorted and merged within `MERGE_M` of each cluster's first
    station: each cluster keeps its entry of the lowest rank (0 named, 1 grid), the lowest station of it."""
    clusters: list[list[tuple[float, int]]] = []
    for station, rank in sorted(entries):
        if clusters and station - clusters[-1][0][0] <= MERGE_M:
            clusters[-1].append((station, rank))
        else:
            clusters.append([(station, rank)])
    return tuple(min(cluster, key=lambda entry: (entry[1], entry[0]))[0] for cluster in clusters)


def viewport_stations(
    viewport: Viewport, track: SectionTrack, breaks: Sequence[Any]
) -> tuple[tuple[float, ...], tuple[DrawingIssue, ...]]:
    """The stations a cross-section viewport draws (contract A1), and `drawing.section_missing` for each one
    outside its track."""
    alignment = track.design.alignment
    start, end = float(alignment.station_start), float(alignment.station_end)
    target = viewport.target
    named: list[float] = []
    grid: list[float] = []
    lo, hi = start, end
    if isinstance(target, Stations):
        named.extend(float(s) for s in target.stations if math.isfinite(s))
    elif isinstance(target, AlignmentRange):
        lo = max(min(target.s_from, target.s_to), start)
        hi = min(max(target.s_from, target.s_to), end)
        spacings = _floats(_option(viewport, "spacing_m", DEFAULT_SPACING_M))
        spacing = spacings[0] if spacings else DEFAULT_SPACING_M
        if hi > lo and spacing >= MIN_SPACING_M:
            grid.extend(float(s) for s in displayed_grid(lo, hi, spacing, breaks))
        elif hi >= lo:
            named.append(lo)
    named.extend(_floats(_option(viewport, "extra_stations", ())))
    include = _texts(_option(viewport, "include", ()))
    bounds: list[float] = []
    if "structure_ends" in include:
        for structure in track.structures:
            bounds.extend((structure.station_from, structure.station_to))
    if "region_changes" in include:
        for region in track.design.regions:
            bounds.extend((region.station_from, region.station_to))
    named.extend(s for s in bounds if lo - STATION_TOL_M <= s <= hi + STATION_TOL_M)
    merged = merge_stations([*((s, 0) for s in named), *((s, 1) for s in grid)])
    issues: list[DrawingIssue] = []
    kept: list[float] = []
    for station in merged:
        if start - STATION_TOL_M <= station <= end + STATION_TOL_M:
            kept.append(station)
        else:
            issues.append(DrawingIssue("drawing.section_missing", {"station": station}, viewport.id))
    return tuple(kept), tuple(issues)


def sections_at(
    track: SectionTrack, stations: Sequence[float], cancel: CancelToken | None = None
) -> list[CrossSection | None]:
    """The section at each station: the cached one within `CACHE_TOL_M` (the last at that station, so the next
    region's where two meet, as `section_at` takes it), else evaluated on the corridor design in one batch;
    None where no region is assigned."""
    cached = track.cached
    keys = np.array([section.station for section in cached], dtype=np.float64)
    found: list[CrossSection | None] = [None] * len(stations)
    missing: list[int] = []
    for index, station in enumerate(stations):
        if keys.size:
            at = int(np.searchsorted(keys, station + CACHE_TOL_M, side="right")) - 1
            if at >= 0 and abs(float(keys[at]) - station) <= CACHE_TOL_M:
                found[index] = cached[at]
                continue
        missing.append(index)
    if missing:
        wanted = np.array([stations[index] for index in missing], dtype=np.float64)
        try:
            work = plan(track.design, stations=wanted)
            evaluated = evaluate_sections(track.design, work, token=cancel)
        except SectionError:
            evaluated = []
        by_station = {float(section.station): section for section in evaluated}
        for index in missing:
            found[index] = by_station.get(float(stations[index]))
    return found


def on_deck(track: SectionTrack, station: float, section: CrossSection) -> CrossSection:
    """The section drawn at `station` (T-269): on a bridge's deck, where the bridge removes the earthworks,
    its track bed alone with the ballast on the deck's top (`track_bed_on_deck`); elsewhere `section`."""
    for structure in track.structures:
        top = None if structure.deck_top is None else structure.deck_top(station)
        if top is not None:
            return track_bed_on_deck(section, top)
    return section


# --- cut and fill -------------------------------------------------------------------------------------------


def _ground_at(gx: np.ndarray, gy: np.ndarray, x: np.ndarray) -> np.ndarray:
    """The ground at offsets `x`: a sample where `x` is one, else linear between the two samples around it;
    NaN where either has no ground."""
    out = np.full(len(x), np.nan)
    index = np.searchsorted(gx, x, side="left")
    for k, (value, i) in enumerate(zip(x.tolist(), index.tolist(), strict=True)):
        if i < len(gx) and gx[i] == value:
            out[k] = gy[i]
        elif 0 < i < len(gx) and math.isfinite(gy[i - 1]) and math.isfinite(gy[i]):
            t = (value - gx[i - 1]) / (gx[i] - gx[i - 1])
            out[k] = gy[i - 1] + t * (gy[i] - gy[i - 1])
    return out


def earthwork_lobes(section: CrossSection) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The cut and the fill polygons of a section in its plane `(offset, height)`: the ground, lowered by the
    stripped topsoil, above the surface the earthworks are measured to (`earthwork_surface`), and the ground
    below it, between their crossings, over the pieces where the ground is known. The pieces are those the
    engine integrates (the ground samples and the surface's breaks, linear between them), so the polygons'
    areas are `cut_area` and `fill_area`. A structure section has none."""
    if section.flags & FLAG_STRUCTURE:
        return [], []
    sx, sy = earthwork_surface(section)
    while len(sx) >= 2 and sx[1] == sx[0]:  # a wall's face at the right end: the surface starts at its foot
        sx, sy = sx[1:], sy[1:]
    while len(sx) >= 2 and sx[-2] == sx[-1]:
        sx, sy = sx[:-1], sy[:-1]
    gx = np.asarray(section.ground_offset, dtype=np.float64)
    gy = np.asarray(section.ground_height, dtype=np.float64)
    if len(sx) < 2 or len(gx) < 2 or not sx[-1] > sx[0]:
        return [], []
    grid, s = surface_at(sx, sy, gx)
    g = _ground_at(gx, gy, grid)
    cut, fill = _lobes(grid, g, s)
    if section.topsoil_depth > 0.0:
        cut = _lobes(grid, g - section.topsoil_depth, s)[0]
    return cut, fill


def _lobes(grid: np.ndarray, g: np.ndarray, s: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """The polygons where the ground `g` lies above (cut) and below (fill) the surface `s`, both given at the
    offsets `grid`, which repeats an offset where the surface has a vertical face."""
    cut: list[np.ndarray] = []
    fill: list[np.ndarray] = []
    lobe: list[Any] = []  # [sign, ground points, surface points]

    def close() -> None:
        if lobe and len(lobe[1]) >= 2:
            points = [*lobe[1], *reversed(lobe[2])]
            kept = [points[0]] + [p for q, p in zip(points[:-1], points[1:], strict=True) if p != q]
            if kept[-1] == kept[0]:
                kept.pop()
            if len(kept) >= 3:
                (cut if lobe[0] > 0 else fill).append(np.array(kept, dtype=np.float64))
        lobe.clear()

    for i in range(len(grid) - 1):
        x0, x1 = float(grid[i]), float(grid[i + 1])
        g0, g1, s0, s1 = float(g[i]), float(g[i + 1]), float(s[i]), float(s[i + 1])
        if not (math.isfinite(g0) and math.isfinite(g1)):
            close()
            continue
        d0, d1 = g0 - s0, g1 - s1
        if d0 * d1 < 0.0:
            t = d0 / (d0 - d1)
            xc, gc = x0 + t * (x1 - x0), g0 + t * (g1 - g0)
            pieces = [
                (x0, g0, s0, xc, gc, gc, 1 if d0 > 0.0 else -1),
                (xc, gc, gc, x1, g1, s1, 1 if d1 > 0 else -1),
            ]
        else:
            sign = 1 if (d0 > 0.0 or d1 > 0.0) else (-1 if (d0 < 0.0 or d1 < 0.0) else 0)
            pieces = [(x0, g0, s0, x1, g1, s1, sign)]
        for a, ga, sa, b, gb, sb, sign in pieces:
            if sign == 0:
                close()
                continue
            if not lobe or lobe[0] != sign:
                close()
                lobe.extend([sign, [(a, ga)], [(a, sa)]])
            lobe[1].append((b, gb))
            lobe[2].append((b, sb))
    close()
    return cut, fill


# --- clipping to the window ---------------------------------------------------------------------------------


def _link_segments(section: CrossSection, code: str) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    links = np.asarray(section.links, dtype=np.int64).reshape(-1, 2)
    found: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for k, (a, b) in enumerate(links.tolist()):
        if k >= len(section.link_code) or section.link_code[k] != code:
            continue
        ends = (
            (float(section.offset[a]), float(section.height[a])),
            (float(section.offset[b]), float(section.height[b])),
        )
        if all(math.isfinite(v) for v in (*ends[0], *ends[1])) and ends[0][0] != ends[1][0]:
            found.append(ends)
    return found


def _ring_segments(ring: np.ndarray) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    closed = np.vstack([ring, ring[:1]])
    return [
        ((float(a[0]), float(a[1])), (float(b[0]), float(b[1])))
        for a, b in zip(closed[:-1], closed[1:], strict=True)
        if a[0] != b[0]
    ]


def _envelope(
    segments: Sequence[tuple[tuple[float, float], tuple[float, float]]], x: float, upper: bool
) -> float:
    values: list[float] = []
    for (x0, h0), (x1, h1) in segments:
        if min(x0, x1) - LEVEL_TOL_M <= x <= max(x0, x1) + LEVEL_TOL_M:
            t = 0.0 if x1 == x0 else min(max((x - x0) / (x1 - x0), 0.0), 1.0)
            values.append(h0 + t * (h1 - h0))
    if not values:
        return math.nan
    return max(values) if upper else min(values)


def _crossings(segments: Sequence[tuple[tuple[float, float], tuple[float, float]]]) -> list[float]:
    found: list[float] = []
    for i, ((ax0, ah0), (ax1, ah1)) in enumerate(segments):
        for (bx0, bh0), (bx1, bh1) in segments[i + 1 :]:
            da, db = (ax1 - ax0, ah1 - ah0), (bx1 - bx0, bh1 - bh0)
            det = da[0] * db[1] - da[1] * db[0]
            if abs(det) < 1e-15:
                continue
            t = ((bx0 - ax0) * db[1] - (bh0 - ah0) * db[0]) / det
            u = ((bx0 - ax0) * da[1] - (bh0 - ah0) * da[0]) / det
            if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
                found.append(ax0 + t * da[0])
    return found


def formation_layers(
    section: CrossSection, undersides: Sequence[np.ndarray], lo: float, hi: float
) -> list[np.ndarray]:
    """The formation layer of a section (T-258), as rings in (offset, height), clipped to [lo, hi]: where
    the lower of the `top` surface's upper envelope and the areas' undersides lies above the `formation`
    surface's upper envelope. Exact for straight links: it is evaluated at every end and crossing."""
    tops = _link_segments(section, TOP_LINK)
    formations = _link_segments(section, FORMATION_LINK)
    if not tops or not formations:
        return []
    areas = [_ring_segments(ring) for ring in undersides]
    every = [*tops, *formations, *(segment for edges in areas for segment in edges)]
    f_lo = max(lo, min(min(a[0], b[0]) for a, b in formations))
    f_hi = min(hi, max(max(a[0], b[0]) for a, b in formations))
    if not f_hi > f_lo:
        return []
    xs = {f_lo, f_hi, *(x for a, b in every for x in (a[0], b[0])), *_crossings(every)}
    grid = sorted(x for x in xs if f_lo <= x <= f_hi)

    def gap(x: float) -> tuple[float, float, float]:
        top = _envelope(tops, x, True)
        for edges in areas:
            under = _envelope(edges, x, False)
            if math.isfinite(under):
                top = min(top, under)
        bottom = _envelope(formations, x, True)
        return top, bottom, top - bottom

    samples = [(x, *gap(x)) for x in grid]
    refined: list[tuple[float, float, float, float]] = []
    for here, there in zip(samples, samples[1:] + [samples[-1]], strict=True):
        refined.append(here)
        d0, d1 = here[3], there[3]
        if math.isfinite(d0) and math.isfinite(d1) and (d0 > LAYER_TOL_M) != (d1 > LAYER_TOL_M):
            x = here[0] + (there[0] - here[0]) * (d0 - LAYER_TOL_M) / (d0 - d1) if d0 != d1 else here[0]
            if here[0] < x < there[0]:
                refined.append((x, *gap(x)))
    rings: list[np.ndarray] = []
    run: list[tuple[float, float, float, float]] = []
    positive = False
    for sample in [*refined, (math.nan, math.nan, math.nan, math.nan)]:
        finite = math.isfinite(sample[3])
        if finite and sample[3] > LAYER_TOL_M:
            run.append(sample)
            positive = True
            continue
        if positive and finite:
            run.append(sample)
        if positive and len(run) >= 2:
            upper = [(x, top) for x, top, _bottom, _d in run]
            lower = [(x, bottom) for x, _top, bottom, _d in reversed(run)]
            rings.append(np.array(upper + lower, dtype=np.float64))
        run = [sample] if finite else []
        positive = False
    return rings


def _clip_segment(
    a: tuple[float, float], b: tuple[float, float], lo: float, hi: float
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """The part of segment a-b whose first coordinate lies in [lo, hi]; None when none does."""
    (ya, ha), (yb, hb) = a, b
    t0, t1 = 0.0, 1.0
    dy = yb - ya
    if dy == 0.0:
        if ya < lo or ya > hi:
            return None
    else:
        u0, u1 = (lo - ya) / dy, (hi - ya) / dy
        t0, t1 = max(t0, min(u0, u1)), min(t1, max(u0, u1))
        if t0 > t1:
            return None
    start = a if t0 == 0.0 else (ya + t0 * dy, ha + t0 * (hb - ha))
    end = b if t1 == 1.0 else (ya + t1 * dy, ha + t1 * (hb - ha))
    return start, end


def window_runs(y: np.ndarray, h: np.ndarray, lo: float, hi: float) -> list[np.ndarray]:
    """The polyline of samples (y, h) clipped to lo <= y <= hi, broken where a sample is not finite."""
    runs: list[np.ndarray] = []
    current: list[tuple[float, float]] = []

    def flush() -> None:
        if len(current) >= 2:
            runs.append(np.array(current, dtype=np.float64))
        current.clear()

    for i in range(len(y) - 1):
        a, b = (float(y[i]), float(h[i])), (float(y[i + 1]), float(h[i + 1]))
        if not all(math.isfinite(v) for v in (*a, *b)):
            flush()
            continue
        clipped = _clip_segment(a, b, lo, hi)
        if clipped is None:
            flush()
            continue
        start, end = clipped
        if not current or current[-1] != start:
            flush()
            current.append(start)
        current.append(end)
        if end != b:
            flush()
    flush()
    return runs


def clip_polygon(points: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """A polygon (y, h) clipped to lo <= y <= hi (Sutherland and Hodgman); unchanged when it lies inside."""
    if points[:, 0].min() >= lo and points[:, 0].max() <= hi:
        return points
    ring = [tuple(map(float, p)) for p in points]
    for bound, inside in ((lo, lambda p: p[0] >= lo), (hi, lambda p: p[0] <= hi)):
        out: list[tuple[float, float]] = []
        for k, current in enumerate(ring):
            previous = ring[k - 1]
            if inside(current):
                if not inside(previous):
                    out.append(_cross(previous, current, bound))
                out.append(current)
            elif inside(previous):
                out.append(_cross(previous, current, bound))
        ring = out
        if not ring:
            break
    return np.array(ring, dtype=np.float64).reshape(-1, 2)


def _cross(a: tuple[float, float], b: tuple[float, float], y: float) -> tuple[float, float]:
    t = (y - a[0]) / (b[0] - a[0])
    return (y, a[1] + t * (b[1] - a[1]))


# --- the layout ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class SectionCell:
    """One cell of the grid: its station and section, its place in the grid (by `index`, down each column),
    its paper rectangle (x, y, w, h), the paper heights of the section area's bottom (the datum) and top, the
    paper x of the axis, the cell's datum in metres, and `origin`, the model point of the axis at the
    datum."""

    station: float
    section: CrossSection
    index: int
    column: int
    row: int
    rect: tuple[float, float, float, float]
    area_bottom_mm: float
    area_top_mm: float
    axis_mm: float
    datum: float
    origin: tuple[float, float]

    def model(self, y: np.ndarray, h: np.ndarray) -> np.ndarray:
        """The model points of section points (y, H): `origin + (−y, H − datum)` (contract A3)."""
        return np.column_stack(
            [self.origin[0] - np.asarray(y, dtype=np.float64), self.origin[1] + (np.asarray(h) - self.datum)]
        )


@dataclass(frozen=True, eq=False)
class SectionLayout:
    """The grid of a cross-section viewport: its cells in station order, the cell size in mm, the window
    `side_m` (left, right) in metres, the point table's row height (0 without a table), and the stations
    that do not fit."""

    cells: tuple[SectionCell, ...]
    cell_mm: tuple[float, float]
    side_m: tuple[float, float]
    row_mm: float
    overflow: tuple[float, ...]


def _ceil_to(value: float, step: float) -> float:
    return math.ceil(value / step - FIT_EPS) * step


def _finite_points(section: CrossSection) -> tuple[np.ndarray, np.ndarray]:
    y = np.asarray(section.offset, dtype=np.float64)
    h = np.asarray(section.height, dtype=np.float64)
    keep = np.isfinite(y) & np.isfinite(h)
    return y[keep], h[keep]


def default_side(sections: Sequence[CrossSection]) -> tuple[float, float]:
    """The window by default: the sections' extents left and right of the axis, plus `SIDE_MARGIN_M`."""
    left = right = 0.0
    for section in sections:
        y, _h = _finite_points(section)
        if y.size:
            left = max(left, float(y.max()))
            right = max(right, float(-y.min()))
    return left + SIDE_MARGIN_M, right + SIDE_MARGIN_M


def cell_heights(section: CrossSection, side: tuple[float, float]) -> np.ndarray:
    """The heights a cell shows: its section's points and its ground samples within the window."""
    left, right = side
    y, h = _finite_points(section)
    gy = np.asarray(section.ground_offset, dtype=np.float64)
    gh = np.asarray(section.ground_height, dtype=np.float64)
    ground = np.isfinite(gy) & np.isfinite(gh) & (gy >= -right) & (gy <= left)
    inside = (y >= -right) & (y <= left)
    return np.concatenate([h[inside], gh[ground]])


def datum_of(heights: np.ndarray, fallback: float) -> float:
    """A cell's datum: its lowest height minus `DATUM_BELOW_M`, rounded down to a whole metre."""
    lowest = float(heights.min()) if heights.size else fallback
    return float(math.floor(lowest - DATUM_BELOW_M))


def _role(style: DrawingStyle, name: str) -> str:
    if name in style.text_roles:
        return name
    return LABEL_ROLE if LABEL_ROLE in style.text_roles else sorted(style.text_roles)[0]


def _coded(section: CrossSection, side: tuple[float, float]) -> list[tuple[int, str, float, float]]:
    """The coded points within the window: (index, code, y, H)."""
    left, right = side
    out = []
    for index, code in enumerate(section.code):
        y, h = float(section.offset[index]), float(section.height[index])
        if code and math.isfinite(y) and math.isfinite(h) and -right <= y <= left:
            out.append((index, code, y, h))
    return out


def _table_values(style: DrawingStyle, y: float, h: float) -> tuple[str, str]:
    formats = style.number_formats
    return format_number(y, formats.length_decimals, formats), format_number(
        h, formats.height_decimals, formats
    )


def _no_axis(_station: float) -> float:
    return math.nan


def axis_height_of(track: SectionTrack) -> Callable[[float], float]:
    """The height of the alignment's axis at a station: the centre of its track plane, as the sections are
    built on it (`frames` with the design's pivot)."""
    design = track.design

    def height(station: float) -> float:
        return float(frames(design.alignment, np.array([station]), design.pivot).origin[0, 2])

    return height


def derived_points(section: CrossSection, axis_height: float) -> list[tuple[int, str, float, float]]:
    """The points the table names that carry no code (T-253), as (index, name, y, H):
    - `track_axis`: the alignment's axis at offset 0 and `axis_height`, and each target's axis at its crossing
      and the centre of its track plane (`CrossSection.targets`), indexed after the section's points;
    - `ditch_bottom`: on each side, the middle of the ditch's bottom (the ends of its links at its lowest
      height: two for a flat bottom, one for a V) at that height, indexed by the bottom's first point.
    A point that is not finite is left out."""
    count = len(section.code)
    out: list[tuple[int, str, float, float]] = []
    axes = [(0.0, axis_height)] + [(float(t[2]), float(t[3])) for t in section.targets]
    for k, (y, h) in enumerate(axes):
        if math.isfinite(y) and math.isfinite(h):
            out.append((count + k, TRACK_AXIS, y, h))
    offset = np.asarray(section.offset, dtype=np.float64)
    height = np.asarray(section.height, dtype=np.float64)
    links = np.asarray(section.links, dtype=np.int64).reshape(-1, 2)
    sides: dict[str, set[int]] = {}
    for k, (a, b) in enumerate(links.tolist()):
        if k < len(section.link_code) and section.link_code[k] == DITCH_LINK:
            parts = section.link_key[k].split(".") if k < len(section.link_key) else []
            sides.setdefault(parts[1] if len(parts) > 1 else "", set()).update((a, b))
    for side in sorted(sides):
        ends = [i for i in sorted(sides[side]) if math.isfinite(offset[i]) and math.isfinite(height[i])]
        if not ends:
            continue
        lowest = min(float(height[i]) for i in ends)
        bottom = [i for i in ends if float(height[i]) <= lowest + LEVEL_TOL_M]
        middle = (min(float(offset[i]) for i in bottom) + max(float(offset[i]) for i in bottom)) / 2.0
        out.append((bottom[0], DITCH_BOTTOM, middle, lowest))
    return out


def table_entries(
    section: CrossSection,
    side: tuple[float, float],
    style: DrawingStyle,
    axis_height: float = math.nan,
) -> list[tuple[int, str, float, float]]:
    """The points a section's table lists (contract A5, T-253 contract 1), in table order: the coded points
    within the window whose code the style's `table_codes` names, or every other code where it names `*`, and
    the named points without a code of their own (`derived_points`). A point of a named code whose offset and
    height read as those of a point before it gives no entry of its own; a point `*` takes is its own entry,
    as in T-218 A's table."""
    codes = style.table_codes
    rest = TABLE_REST in codes
    left, right = side
    points = [p for p in _coded(section, side) if p[1] in codes or (rest and p[1] not in codes)]
    points += [p for p in derived_points(section, axis_height) if p[1] in codes and -right <= p[2] <= left]
    out: list[tuple[int, str, float, float]] = []
    seen: set[tuple[str, str]] = set()
    for point in table_order(points, codes):
        texts = _table_values(style, point[2], point[3])
        if point[1] in codes and texts in seen:
            continue
        seen.add(texts)
        out.append(point)
    return out


def table_row_mm(
    sections: Sequence[CrossSection],
    side: tuple[float, float],
    style: DrawingStyle,
    metrics: FontMetrics,
    axis_height: Callable[[float], float] = _no_axis,
) -> float:
    """The height of a point table row: the longest value text plus a pad at each end, in whole mm."""
    role = style.text_roles[_role(style, TABLE_ROLE)]
    widest = role.height_mm
    axes = TRACK_AXIS in style.table_codes
    for section in sections:
        height = axis_height(section.station) if axes else math.nan
        for _index, _code, y, h in table_entries(section, side, style, height):
            for text in _table_values(style, y, h):
                widest = max(widest, text_width(metrics, text, role.height_mm, role.face))
    return float(math.ceil(widest + 2.0 * TABLE_PAD_MM - FIT_EPS))


def section_layout(
    viewport: Viewport,
    transform: ViewTransform,
    style: DrawingStyle,
    metrics: FontMetrics,
    placed: Sequence[tuple[float, CrossSection]],
    elevation: Callable[[float], float],
    axis_height: Callable[[float], float] = _no_axis,
) -> SectionLayout:
    """The grid of `placed` (station, section) pairs in station order (contracts A2 and A3)."""
    sections = [section for _station, section in placed]
    side = _pair(_option(viewport, "side_m")) or default_side(sections)
    left, right = side
    point_table = _flag(_option(viewport, "point_table", True), True)
    row_mm = table_row_mm(sections, side, style, metrics, axis_height) if point_table else 0.0
    table_mm = 2.0 * row_mm
    scale = 1000.0 / transform.scale_n
    width_mm = (left + right) * scale
    data: list[tuple[float, float]] = []
    span = 0.0
    for station, section in placed:
        heights = cell_heights(section, side)
        datum = datum_of(heights, elevation(station))
        data.append((datum, float(heights.max() - heights.min()) if heights.size else 0.0))
        span = max(span, data[-1][1])
    cell = _pair(_option(viewport, "cell_mm"))
    if cell is None:
        section_mm = (span + HEIGHT_MARGIN_M) * scale
        cell = (_ceil_to(width_mm, ROUND_MM), _ceil_to(section_mm + table_mm + TITLE_MM, ROUND_MM))
    w, h = cell
    fx, fy, fw, fh = viewport.rect
    columns = math.floor(fw / w + FIT_EPS)
    rows = math.floor(fh / h + FIT_EPS)
    capacity = max(columns, 0) * max(rows, 0)
    cells: list[SectionCell] = []
    for index, ((station, section), (datum, _range)) in enumerate(zip(placed[:capacity], data, strict=False)):
        column, row = divmod(index, rows)
        x0, y0 = fx + column * w, fy + fh - (row + 1) * h
        bottom = y0 + table_mm
        axis = x0 + (w - width_mm) / 2.0 + left * scale
        origin = transform.to_model(np.array([axis, bottom], dtype=np.float64))
        cells.append(
            SectionCell(
                station=station,
                section=section,
                index=index,
                column=column,
                row=row,
                rect=(x0, y0, w, h),
                area_bottom_mm=bottom,
                area_top_mm=y0 + h - TITLE_MM,
                axis_mm=axis,
                datum=datum,
                origin=(float(origin[0]), float(origin[1])),
            )
        )
    overflow = tuple(station for station, _section in placed[capacity:])
    return SectionLayout(tuple(cells), (w, h), side, row_mm, overflow)


# --- the composer -------------------------------------------------------------------------------------------


def _layer(style: DrawingStyle, name: str, fallback: str, missing: list[str]) -> str | None:
    if style.has_layer(name):
        return name
    if style.has_layer(fallback):
        return fallback
    if fallback not in missing:
        missing.append(fallback)
    return None


def _box(item: Text, metrics: FontMetrics) -> tuple[float, float, float, float]:
    corners = np.array(text_box(item, metrics), dtype=np.float64)
    low, high = corners.min(axis=0), corners.max(axis=0)
    return float(low[0]), float(low[1]), float(high[0]), float(high[1])


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return (
        a[0] < b[2] - OVERLAP_EPS
        and b[0] < a[2] - OVERLAP_EPS
        and a[1] < b[3] - OVERLAP_EPS
        and b[1] < a[3] - OVERLAP_EPS
    )


def table_order(
    points: Sequence[tuple[int, str, float, float]], codes: Sequence[str] = EVERY_CODE
) -> list[tuple[int, str, float, float]]:
    """The order the point table takes its points (contract A5, T-253 contract 1): by the place of each code
    in `codes`, a code's points by index; the codes `*` stands for at its place, by growing |y|. The default
    is T-218 A's order: daylight points, formation edges, then the rest by growing |y|."""
    rest = codes.index(TABLE_REST) if TABLE_REST in codes else len(codes)

    def rank(point: tuple[int, str, float, float]) -> tuple[int, float, int]:
        index, code, y, _h = point
        if code in codes:
            return (codes.index(code), 0.0, index)
        return (rest, abs(y), index)

    return sorted(points, key=rank)


def station_mm(station: float) -> int:
    return round(station * 1000.0)


class _Cell:
    """The items of one cell, as the composer builds them."""

    def __init__(
        self,
        cell: SectionCell,
        layout: SectionLayout,
        track: SectionTrack,
        viewport: Viewport,
        ctx: ComposeContext,
        missing: list[str],
        breaks: Sequence[Any],
        height_system: str = "",
    ) -> None:
        self.cell = cell
        self.height_system = height_system
        self.breaks = breaks
        self.layout = layout
        self.track = track
        self.viewport = viewport
        self.ctx = ctx
        self.style = ctx.style
        self.missing = missing
        self.model: list[Path] = []
        self.paper: list[Path | Text] = []
        self.requests: list[LabelRequest] = []
        self.unplaced: list[UnplacedLabel] = []
        self.mm = station_mm(cell.station)
        self.metres_per_mm = ctx.transform.scale_n / 1000.0

    def key(self, layer: str, suffix: object) -> str:
        return f"{layer}:{self.track.lineage}:{self.mm}:{suffix}"

    def path(
        self,
        layer: str,
        fallback: str,
        points: np.ndarray,
        suffix: object,
        *,
        closed: bool = False,
        design: bool = False,
        fill: Fill | None = None,
        holes: tuple[np.ndarray, ...] = (),
    ) -> None:
        name = _layer(self.style, layer, fallback, self.missing)
        if name is None or len(points) < 2:
            return
        self.model.append(
            Path(
                points=points,
                closed=closed,
                layer=name,
                fill=fill,
                status=self.track.status if design else None,
                stage=self.track.stage if design else None,
                key=self.key(name if name == layer else layer, suffix),
                holes=holes,
            )
        )

    def text(
        self, text: str, anchor: tuple[float, float], justify: str, role: str, key: str, **kw: Any
    ) -> Text:
        spec = self.style.text_roles[_role(self.style, role)]
        layer = kw.pop("layer", TEXT_LAYER)
        item = Text(
            text=text,
            anchor=(float(anchor[0]), float(anchor[1])),
            height_mm=kw.pop("height_mm", spec.height_mm),
            rotation_rad=kw.pop("rotation_rad", 0.0),
            justify=justify,
            role=spec.name,
            face=spec.face,
            layer=layer if self.style.has_layer(layer) else TEXT_LAYER,
            key=key,
        )
        self.paper.append(item)
        return item

    def build(self, areas: bool, point_table: bool, elevation: float) -> None:
        cell, section = self.cell, self.cell.section
        left, right = self.layout.side_m
        lo, hi = -right, left
        for k, run in enumerate(
            window_runs(np.asarray(section.ground_offset), np.asarray(section.ground_height), lo, hi)
        ):
            self.path(GROUND, GROUND, cell.model(run[:, 0], run[:, 1]), k)
        links = np.asarray(section.links, dtype=np.int64).reshape(-1, 2)
        for k, (a, b) in enumerate(links.tolist()):
            ends = (
                (float(section.offset[a]), float(section.height[a])),
                (float(section.offset[b]), float(section.height[b])),
            )
            if not all(math.isfinite(v) for v in (*ends[0], *ends[1])):
                continue
            clipped = _clip_segment(ends[0], ends[1], lo, hi)
            if clipped is None:
                continue
            seg = np.array(clipped, dtype=np.float64)
            code = section.link_code[k] if k < len(section.link_code) else ""
            layer = f"{LINK}.{code}" if code else LINK
            self.path(
                layer, LINK, cell.model(seg[:, 0], seg[:, 1]), f"{k}:{section.link_key[k]}", design=True
            )
        self.structures(lo, hi)
        self.cables(lo, hi)
        tick = TICK_MM * self.metres_per_mm / 2.0
        for index, _code, y, h in _coded(section, self.layout.side_m):
            point = cell.model(np.array([y, y]), np.array([h, h]))
            point[0, 1] -= tick
            point[1, 1] += tick
            self.path(POINT, POINT, point, index, design=True)
        top = cell.datum + (cell.area_top_mm - cell.area_bottom_mm) * self.metres_per_mm
        self.path(AXIS, AXIS, cell.model(np.array([0.0, 0.0]), np.array([cell.datum, top])), "axis")
        if math.isfinite(elevation):
            size = MARKER_MM * self.metres_per_mm
            marker = cell.model(
                np.array([0.0, size / 2.0, -size / 2.0]),
                np.array([elevation, elevation + size, elevation + size]),
            )
            self.path(AXIS, AXIS, marker, "marker", closed=True)
        self.path(
            DATUM, DATUM, cell.model(np.array([left, -right]), np.array([cell.datum, cell.datum])), "datum"
        )
        if areas:
            self.earthworks(lo, hi)
            self.layer_areas()
            self.formation_layer(lo, hi)
        self.texts(areas)
        if point_table:
            self.table()

    def structures(self, lo: float, hi: float) -> None:
        """The outline of each structure the section cuts or sees (T-257, `SectionStructure.outline`), in
        `structure.<plan kind>`, clipped to the cell's window."""
        cell = self.cell
        for structure in self.track.structures:
            if structure.outline is None:
                continue
            for k, (kind, ring, holes) in enumerate(structure.outline(cell.station, cell.section)):
                ring = clip_polygon(np.asarray(ring, dtype=np.float64), lo, hi)
                if len(ring) >= 3:
                    points = cell.model(ring[:, 0], ring[:, 1])
                    cut = [clip_polygon(np.asarray(hole, dtype=np.float64), lo, hi) for hole in holes]
                    self.path(
                        f"structure.{kind}",
                        STRUCTURE,
                        points,
                        f"{structure.id}.{k}",
                        closed=True,
                        design=True,
                        holes=tuple(cell.model(h[:, 0], h[:, 1]) for h in cut if len(h) >= 3),
                    )

    def cables(self, lo: float, hi: float) -> None:
        """The trenches, troughs, pipes and cables the section cuts (T-282), clipped to the cell's window."""
        cell = self.cell
        parts = () if self.track.cables is None else self.track.cables(cell.station)
        for k, (part, system, ring) in enumerate(parts):
            ring = clip_polygon(ring, lo, hi)
            if len(ring) >= 3:
                layer, fill = section_part(part, system, self.style)
                points = cell.model(ring[:, 0], ring[:, 1])
                self.path(layer, STRUCTURE, points, f"cable.{k}", closed=True, fill=fill)

    def earthworks(self, lo: float, hi: float) -> None:
        cut, fill = earthwork_lobes(self.cell.section)
        for layer, hatch, lobes in ((CUT, "cut", cut), (FILL, "fill", fill)):
            pattern = self.style.hatches.get(hatch)
            paint = None if pattern is None else Fill("hatch", pattern.pen.colour, pattern)
            for k, lobe in enumerate(lobes):
                ring = clip_polygon(lobe, lo, hi)
                if len(ring) >= 3:
                    self.path(
                        layer, layer, self.cell.model(ring[:, 0], ring[:, 1]), k, closed=True, fill=paint
                    )

    def formation_layer(self, lo: float, hi: float) -> None:
        section = self.cell.section
        regions = self.track.design.regions
        undersides: list[np.ndarray] = []
        if 0 <= section.region < len(regions):
            for area in regions[section.region].section.areas:
                try:
                    index = np.asarray(slots(section.code, area.points, area.code), dtype=np.intp)
                except MessageError:
                    continue
                ring = np.column_stack(
                    [np.asarray(section.offset, dtype=np.float64)[index], np.asarray(section.height)[index]]
                )
                if np.all(np.isfinite(ring)):
                    undersides.append(ring)
        for k, ring in enumerate(formation_layers(section, undersides, lo, hi)):
            self.path(
                f"{AREA}.{FORMATION_LAYER}",
                AREA,
                self.cell.model(ring[:, 0], ring[:, 1]),
                f"{FORMATION_LAYER}:{k}",
                closed=True,
                design=True,
            )

    def layer_areas(self) -> None:
        section = self.cell.section
        regions = self.track.design.regions
        if not 0 <= section.region < len(regions):
            return
        transform = self.ctx.transform
        role = self.style.text_roles[_role(self.style, LABEL_ROLE)]
        for k, area in enumerate(regions[section.region].section.areas):
            try:
                index = np.asarray(slots(section.code, area.points, area.code), dtype=np.intp)
                value = float(polygon_areas([section], area.points, area.code)[0])
            except MessageError:
                continue
            y = np.asarray(section.offset, dtype=np.float64)[index]
            h = np.asarray(section.height, dtype=np.float64)[index]
            if not (np.all(np.isfinite(y)) and np.all(np.isfinite(h))):
                continue
            points = self.cell.model(y, h)
            self.path(f"{AREA}.{area.code}", AREA, points, f"{area.code}:{k}", closed=True, design=True)
            centre = transform.to_paper(points.mean(axis=0))
            anchor = (float(centre[0]), float(centre[1]))
            text = style_label(
                self.style.labels,
                "label.xsec_layer_area",
                {
                    "code": style_word(
                        self.style.labels, f"area.{area.code}", area.code, self.style.number_formats
                    ),
                    "area": value,
                },
                self.style.number_formats,
            )
            self.requests.append(
                LabelRequest(
                    key=f"xsec_area:{self.viewport.id}:{self.mm}:{area.code}:{k}",
                    viewport_id=self.viewport.id,
                    text=text,
                    role=role.name,
                    face=role.face,
                    anchor=anchor,
                    candidates=point_candidates(anchor, LABEL_GAP_MM),
                    priority=AREA_PRIORITY,
                    leader=True,
                )
            )

    def texts(self, areas: bool) -> None:
        cell, section, style = self.cell, self.cell.section, self.style
        x0, _y0, w, h = cell.rect
        formats = style.number_formats
        regions = self.track.design.regions
        region = regions[section.region] if 0 <= section.region < len(regions) else None
        name = "" if region is None else (region.section.title or region.section.name)
        shown = displayed_station(self.breaks, cell.station)
        title = style_label(
            style.labels,
            "label.xsec_title",
            {"station": shown, "section": name, "region": section.region + 1},
            formats,
        )
        fitted = fit_text(
            title,
            max(w - 2.0 * TEXT_INSET_MM, 1.0),
            _role(style, TITLE_ROLE),
            style,
            self.ctx.metrics,
            max_height_mm=TITLE_MM - 2.0,
        )
        self.text(
            fitted.text,
            (x0 + w / 2.0, cell.rect[1] + h - TITLE_MM / 2.0),
            "mc",
            TITLE_ROLE,
            f"xsec_title:{self.viewport.id}:{self.mm}",
            height_mm=fitted.height_mm,
        )
        corner = cell.area_top_mm - TEXT_INSET_MM
        flag = None
        if section.flags & FLAG_STRUCTURE:
            kind, label = self.structure_at(cell.station)
            word = style_word(style.labels, f"structure.{kind}", kind, formats)
            flag = style_label(style.labels, "label.xsec_structure", {"kind": word, "name": label}, formats)
        elif section.flags & FLAG_NO_GROUND:
            flag = style_label(style.labels, "label.xsec_no_ground", {}, formats)
        if flag is not None:
            self.text(
                flag,
                (x0 + TEXT_INSET_MM, corner),
                "tl",
                LABEL_ROLE,
                f"xsec_flag:{self.viewport.id}:{self.mm}",
            )
        elif areas:
            text = style_label(
                style.labels,
                "label.xsec_areas",
                {"cut": section.cut_area, "fill": section.fill_area},
                formats,
            )
            self.text(
                text,
                (x0 + w - TEXT_INSET_MM, corner),
                "tr",
                LABEL_ROLE,
                f"xsec_areas:{self.viewport.id}:{self.mm}",
            )
        datum = style_label(style.labels, "label.datum", {"datum": cell.datum}, formats)
        self.text(
            " ".join([datum, self.height_system]).strip(),
            (x0 + TEXT_INSET_MM, cell.area_bottom_mm + TABLE_PAD_MM / 2.0),
            "bl",
            TABLE_ROLE,
            f"xsec_datum:{self.viewport.id}:{self.mm}",
        )

    def structure_at(self, station: float) -> tuple[str, str]:
        """The kind and name of the structure a structure section lies in: the one whose cleared range holds
        the station, else the one whose range does."""
        structures = self.track.structures
        for item in structures:
            if item.cleared is not None and item.cleared[0] < station < item.cleared[1]:
                return item.kind, item.name
        for item in structures:
            if item.station_from <= station <= item.station_to:
                return item.kind, item.name
        return "", ""

    def table(self) -> None:
        cell, style, metrics = self.cell, self.style, self.ctx.metrics
        x0, y0, w, _h = cell.rect
        row = self.layout.row_mm
        table_layer = TABLE if style.has_layer(TABLE) else TEXT_LAYER
        for k, y in enumerate((y0, y0 + row, y0 + 2.0 * row)):
            self.paper.append(
                Path(
                    points=np.array([[x0, y], [x0 + w, y]], dtype=np.float64),
                    closed=False,
                    layer=table_layer,
                    key=f"xsec_table:{self.viewport.id}:{self.mm}:{k}",
                )
            )
        rows = (("offset", y0 + row), ("height", y0))
        blocked: dict[str, list[tuple[float, float, float, float]]] = {}
        for name, bottom in rows:
            title = style_label(style.labels, f"band.{name}.title", {}, style.number_formats)
            item = self.text(
                title,
                (x0 + TEXT_INSET_MM, bottom + row / 2.0),
                "ml",
                TABLE_ROLE,
                f"xsec_band:{self.viewport.id}:{self.mm}:{name}",
                layer=table_layer,
            )
            blocked[name] = [_box(item, metrics)]
        spec = style.text_roles[_role(style, TABLE_ROLE)]
        transform = self.ctx.transform
        axis = axis_height_of(self.track)(cell.station) if TRACK_AXIS in style.table_codes else math.nan
        for index, code, y, h in table_entries(cell.section, self.layout.side_m, style, axis):
            px = float(transform.to_paper(cell.model(np.array([y]), np.array([h])))[0, 0])
            values = _table_values(style, y, h)
            items = [
                Text(
                    text=value,
                    anchor=(px, bottom + TABLE_PAD_MM),
                    height_mm=spec.height_mm,
                    rotation_rad=math.pi / 2.0,
                    justify="ml",
                    role=spec.name,
                    face=spec.face,
                    layer=table_layer,
                    key=f"xsec:{self.mm}:{index}:{name}",
                )
                for value, (name, bottom) in zip(values, rows, strict=True)
            ]
            boxes = [_box(item, metrics) for item in items]
            fits = all(
                x0 - OVERLAP_EPS <= box[0]
                and box[2] <= x0 + w + OVERLAP_EPS
                and not any(_overlap(box, other) for other in blocked[name])
                for box, (name, _bottom) in zip(boxes, rows, strict=True)
            )
            if not fits:
                self.unplaced.append(UnplacedLabel(f"xsec:{self.mm}:{code}", self.viewport.id, values[0]))
                continue
            for item, box, (name, _bottom) in zip(items, boxes, rows, strict=True):
                blocked[name].append(box)
                self.paper.append(item)


def _cell_resolver(track: SectionTrack, cell: SectionCell) -> Callable[[Anchor], np.ndarray | None]:
    """The model point of a dimension anchor in a cell (contract A6): a `TrackPoint` of the target track at
    the cell's station, as (y, h) through `section_point` (the track's height where h is None)."""

    def resolve(anchor: Anchor) -> np.ndarray | None:
        if not isinstance(anchor, TrackPoint) or anchor.track_id != track.id:
            return None
        if abs(anchor.s - cell.station) > STATION_TOL_M:
            return None
        point = section_point(track.design.alignment, cell.station, anchor.y, anchor.h)
        if point is None:
            return None
        return cell.model(np.array([point[0]]), np.array([point[1]]))[0]

    return resolve


def _dimensions(
    viewport: Viewport, layout: SectionLayout, track: SectionTrack, ctx: ComposeContext
) -> Annotation:
    """The viewport's dimensions, each in the cell its first track anchor names."""
    by_cell: dict[int, list[Dimension]] = {}
    issues: list[DrawingIssue] = []
    for dimension in viewport.dimensions:
        first = next((a for a in dimension.points if isinstance(a, TrackPoint)), None)
        cell = None
        if first is not None and first.track_id == track.id:
            cell = next((c for c in layout.cells if abs(c.station - first.s) <= STATION_TOL_M), None)
        if cell is None:
            issues.append(
                DrawingIssue("drawing.dimension_anchor_lost", {"dimension": dimension.id}, viewport.id)
            )
            continue
        by_cell.setdefault(cell.index, []).append(dimension)
    parts = [Annotation(issues=tuple(issues))]
    for index in sorted(by_cell):
        engine = DimensionEngine(
            ctx.transform, ctx.style, ctx.metrics, viewport.id, _cell_resolver(track, layout.cells[index])
        )
        parts.append(engine.annotate(by_cell[index]))
    return joined(parts)


def cross_section_layout(
    view: DrawingView,
    viewport: Viewport,
    transform: ViewTransform,
    style: DrawingStyle,
    metrics: FontMetrics,
    cancel: CancelToken | None = None,
) -> tuple[SectionTrack | None, SectionLayout | None, tuple[DrawingIssue, ...]]:
    """The track, the layout and the issues of a cross-section viewport: its stations, their sections and
    the grid."""
    target = viewport.target
    if not isinstance(target, (Stations, AlignmentRange)):
        return None, None, ()
    track = view.section_track(target.alignment_id)
    if track is None:
        name = next(
            (item.name for item in view.plan_tracks() if item.id == target.alignment_id and item.name),
            target.alignment_id,
        )
        issue = DrawingIssue("drawing.sections_unavailable", {"name": name}, viewport.id)
        return None, None, (issue,)
    stations, found = viewport_stations(viewport, track, view.chainage_breaks(track.id))
    issues = list(found)
    placed: list[tuple[float, CrossSection]] = []
    for station, section in zip(stations, sections_at(track, stations, cancel), strict=True):
        if section is None:
            issues.append(DrawingIssue("drawing.section_missing", {"station": station}, viewport.id))
        else:
            placed.append((station, on_deck(track, station, section)))
    alignment = track.design.alignment

    def elevation(station: float) -> float:
        return float(alignment.vertical.elevation(np.array([station]))[0])

    layout = section_layout(viewport, transform, style, metrics, placed, elevation, axis_height_of(track))
    if layout.overflow:
        issues.append(
            DrawingIssue(
                "drawing.sections_overflow",
                {"first_station": layout.overflow[0], "count": len(layout.overflow)},
                viewport.id,
            )
        )
    return track, layout, tuple(issues)


class CrossSectionComposer:
    """The composer of a cross-section viewport (contracts A1 to A6)."""

    def compose(self, view: DrawingView, viewport: Viewport, ctx: ComposeContext) -> ViewContent:
        track, layout, found = cross_section_layout(
            view, viewport, ctx.transform, ctx.style, ctx.metrics, ctx.cancel
        )
        issues = list(found)
        if track is None or layout is None:
            return ViewContent(issues=tuple(issues))
        areas = _flag(_option(viewport, "areas", True), True)
        point_table = _flag(_option(viewport, "point_table", True), True)
        breaks = tuple(view.chainage_breaks(track.id))
        heights = view.project_fields().get(HEIGHT_SYSTEM_FIELD, "")
        alignment = track.design.alignment
        missing: list[str] = []
        model: list[Path] = []
        paper: list[Path | Text] = []
        requests: list[LabelRequest] = []
        unplaced: list[UnplacedLabel] = []
        for cell in layout.cells:
            if ctx.cancel is not None:
                ctx.cancel.check()
            built = _Cell(cell, layout, track, viewport, ctx, missing, breaks, heights)
            elevation = float(alignment.vertical.elevation(np.array([cell.station]))[0])
            built.build(areas, point_table, elevation)
            model.extend(built.model)
            paper.extend(built.paper)
            requests.extend(built.requests)
            unplaced.extend(built.unplaced)
        issues.extend(DrawingIssue("drawing.layer_missing", {"layer": name}, viewport.id) for name in missing)
        annotation = _dimensions(viewport, layout, track, ctx)
        issues.extend(annotation.issues)
        return ViewContent(
            model_items=tuple(model),
            paper_items=(*paper, *annotation.paper_items),
            label_requests=(*requests, *annotation.label_requests),
            obstacles=annotation.obstacles,
            issues=tuple(issues),
            unplaced=tuple(unplaced),
        )


def section_frame(view: DrawingView, viewport: Viewport) -> tuple[ViewportFrame, tuple[DrawingIssue, ...]]:
    """The frame of a cross-section viewport: `local`, model origin (0, 0) at the frame's centre, θ = 0 (a
    section is drawn upright whatever the viewport's orientation)."""
    frame = ViewportFrame(
        viewport_id=viewport.id,
        kind=viewport.kind,
        rect=viewport.rect,
        scale_n=viewport.scale_n,
        vertical_n=viewport.vertical_n,
        model_origin=(0.0, 0.0),
        rotation_rad=0.0,
        space="local",
    )
    return frame, ()


register_frame(KIND, section_frame)
register_view(KIND, CrossSectionComposer())
