"""Earthworks: a ground line under the centreline, cut and fill per station from a formation template (T-137).

The section at each station is a line across the track, horizontal and perpendicular to the plan heading,
with positive offsets to the left. The formation is level across at `elevation(s) - formation_depth_m`, the
profile at the centreline (cant is ignored in Phase 1). Each side leaves the formation at its edge, rising at
`1 / cut_slope` where the ground at the edge is at or above formation level and falling at `1 / fill_slope`
otherwise, until the template meets the ground (its daylight point).

Cut is the area between the ground and the template where the ground is higher, fill where the template is
higher, both integrated piecewise linearly between samples from daylight to daylight. The ground is taken as
linear between samples, so a planar ground gives the exact area. The conventions are written up in
`docs/data-contracts/earthworks.md`.

Pure numpy, float64 throughout, and no I/O: the heights come in as a callable
(`TerrainStack.heights_and_source` in the handler).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.terrain_surface import NO_SOURCE

FLAG_NO_GROUND = 1  # no ground under the centreline: no area, ground_h is NaN
FLAG_OPEN_SIDE = 2  # a side whose template finds no daylight within max_half_width_m
FLAG_PARTIAL = 4  # some ground across the section is missing: the areas use only the ground there is
FLAG_STRUCTURE = 32  # inside a bridge's or tunnel's cleared range (T-195): no earthworks, no volume

MAX_SAMPLES_PER_SIDE = 10_000  # bounds the cost of one section: max_half_width_m / sample_spacing_m
_CHUNK_POINTS = 200_000  # sample points per call to the heights callable
MAX_PROFILE_STATIONS = 100_000  # the work budget of one profile: stations ...
MAX_PROFILE_SAMPLES = 12_000_000  # ... and terrain samples, stations times samples per section (about 20 s)
_SIDE_M = 1e-6  # how far beside a station `bends_at` reads the curvature
_STATION_TOLERANCE_M = 1e-6  # a chainage this close to an end of the range is that end, not a row of its own
BASIS_TEMPLATE = "template"  # the areas come from the formation template (Phase 1)
BASIS_CORRIDOR = "corridor"  # the areas come from a built corridor's sections (T-179, contract 7)


@dataclass(frozen=True)
class FormationTemplate:
    formation_width_m: float = 6.0  # at formation level, centred on the track axis
    formation_depth_m: float = 0.8  # rail top to formation level
    cut_slope: float = 1.5  # horizontal : vertical
    fill_slope: float = 1.5
    sample_spacing_m: float = 0.5  # across-track sampling for areas
    max_half_width_m: float = 60.0  # stop searching for a daylight point beyond this offset

    def __post_init__(self) -> None:
        for name in (
            "formation_width_m",
            "formation_depth_m",
            "cut_slope",
            "fill_slope",
            "sample_spacing_m",
            "max_half_width_m",
        ):
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                raise ValueError(f"{name} must be finite and > 0, got {value}")
        if self.max_half_width_m <= self.formation_width_m / 2.0:
            raise ValueError(
                f"max_half_width_m ({self.max_half_width_m}) must exceed half the formation width "
                f"({self.formation_width_m / 2.0})"
            )
        if self.max_half_width_m / self.sample_spacing_m > MAX_SAMPLES_PER_SIDE:
            raise ValueError(
                f"more than {MAX_SAMPLES_PER_SIDE} samples per side: raise sample_spacing_m or lower "
                "max_half_width_m"
            )


@dataclass(frozen=True, eq=False)
class GroundProfile:
    station: np.ndarray  # (n,) absolute stations [m]
    rail_h: np.ndarray  # (n,) profile elevation at the centreline [m]
    ground_h: np.ndarray  # (n,) ground under the centreline [m]; NaN = no ground
    source: np.ndarray  # (n,) int16, index of the stack surface under the centreline; NO_SOURCE where none
    cut_area: np.ndarray  # (n,) [m^2]
    fill_area: np.ndarray  # (n,) [m^2]
    flags: np.ndarray  # (n,) uint8, FLAG_* bits
    cut_volume_m3: float
    fill_volume_m3: float
    no_ground_spans: tuple[tuple[float, float], ...]  # (first, last) station of each run of FLAG_NO_GROUND
    basis: str = BASIS_TEMPLATE  # where the cut and fill come from: BASIS_TEMPLATE or BASIS_CORRIDOR
    cut_swept: np.ndarray | None = None  # (n, 2) `swept` of the cut, which the volumes use; None: the areas
    fill_swept: np.ndarray | None = None


Heights = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


def section_offsets(template: FormationTemplate) -> np.ndarray:
    """Across-track offsets from -max_half_width_m to +max_half_width_m at sample_spacing_m, including 0 and
    +-formation_width_m / 2 exactly (and +-max_half_width_m). Strictly increasing."""
    half = template.formation_width_m / 2.0
    limit = template.max_half_width_m
    spacing = template.sample_spacing_m
    tolerance = 1e-9 * spacing
    grid = np.arange(0.0, limit, spacing)
    grid = grid[(np.abs(grid - half) > tolerance) & (limit - grid > tolerance)]
    positive = np.sort(np.concatenate([grid, [half, limit]]))
    return np.concatenate([-positive[:0:-1], positive])


def station_grid(start: float, end: float, spacing_m: float) -> np.ndarray:
    """Stations on round chainages: `start`, then every integer multiple of `spacing_m` strictly between, then
    `end`. Multiples are computed as `k * spacing_m`, so there is no drift. A multiple within 1e-6 m of either
    end is that end, not a row of its own, so only the last row may sit closer than `spacing_m` to its
    neighbour."""
    if not (math.isfinite(start) and math.isfinite(end) and start < end):
        raise ValueError(f"start must be below end, got {start} and {end}")
    if not (math.isfinite(spacing_m) and spacing_m > 0.0):
        raise ValueError(f"spacing_m must be finite and > 0, got {spacing_m}")
    tolerance = _STATION_TOLERANCE_M / spacing_m  # in units of the spacing
    first = math.floor(start / spacing_m + tolerance) + 1
    last = math.ceil(end / spacing_m - tolerance) - 1
    inner = np.arange(first, last + 1, dtype=np.float64) * spacing_m
    return np.concatenate([[start], inner, [end]]).astype(np.float64)


def check_work_budget(station_count: int, template: FormationTemplate) -> None:
    """Refuses a profile before any terrain is queried: at most MAX_PROFILE_STATIONS stations, and at most
    MAX_PROFILE_SAMPLES terrain samples (stations times samples per section). Raises ValueError, naming the
    change that brings the request under the limits."""
    samples = station_count * len(section_offsets(template))
    if station_count > MAX_PROFILE_STATIONS or samples > MAX_PROFILE_SAMPLES:
        raise ValueError(
            f"the profile needs {station_count} stations and {samples} terrain samples; the limits are "
            f"{MAX_PROFILE_STATIONS} stations and {MAX_PROFILE_SAMPLES} samples. Use a coarser spacing_m, a "
            "shorter station range or a coarser sample_spacing_m"
        )


def _index_of(values: np.ndarray, value: float) -> int:
    return int(np.argmin(np.abs(values - value)))


def _linear_parts(width: float, da: float, db: float) -> tuple[float, float]:
    """(cut, fill) over a piece of `width` on which ground minus template runs linearly from `da` to `db`:
    the integrals of max(0, d) and max(0, -d), split exactly at the zero crossing."""
    if da >= 0.0 and db >= 0.0:
        return (da + db) * width / 2.0, 0.0
    if da <= 0.0 and db <= 0.0:
        return 0.0, -(da + db) * width / 2.0
    f = da / (da - db)  # fraction of the piece from `da` to the zero crossing
    if da > 0.0:
        return da * f * width / 2.0, -db * (1.0 - f) * width / 2.0
    return db * (1.0 - f) * width / 2.0, -da * f * width / 2.0


def _linear_moments(start: float, end: float, da: float, db: float) -> np.ndarray:
    """The first moments (cut, fill), ∫ y·|d| dy, of the piece `_linear_parts` gives the areas of, which runs
    from the offset `start` to `end`. Simpson's rule is exact on each side of the zero crossing."""
    found = np.zeros(2)
    middle = start + (end - start) * da / (da - db) if da * db < 0.0 else end
    for y0, y1, d0, d1 in ((start, middle, da, 0.0 if middle != end else db), (middle, end, 0.0, db)):
        width = abs(y1 - y0)
        if width > 0.0:
            value = width / 6.0 * (y0 * d0 + (y0 + y1) * (d0 + d1) + y1 * d1)
            found[0 if d0 + d1 > 0.0 else 1] += math.copysign(1.0, d0 + d1) * value
    return found


def section_areas(
    offsets: np.ndarray, ground: np.ndarray, formation_h: float, template: FormationTemplate
) -> tuple[float, float, int]:
    """`section_moments` without the moments."""
    cut, fill, flags, _moments = section_moments(offsets, ground, formation_h, template)
    return cut, fill, flags


def section_moments(
    offsets: np.ndarray, ground: np.ndarray, formation_h: float, template: FormationTemplate
) -> tuple[float, float, int, np.ndarray]:
    """(cut_area, fill_area, flags, the first moments of both about the axis) of one cross-section:
    (cut_area, fill_area, flags) of one cross-section; `ground` holds heights at `offsets`, NaN = none.

    Each side is walked outward from its formation edge, starting after the edge sample, to the first finite
    sample where its template meets the ground (flag 2 if there is none within the section). Pairs of
    neighbouring samples with finite ends are integrated from the centre out to that daylight; the pair that
    holds the daylight is cut at its
    interpolated zero. A pair with a NaN end is skipped and sets flag 4. A side whose ground at the edge is
    NaN is skipped as a whole (flag 4). NaN at offset 0 gives (0, 0, flag 1)."""
    x = np.asarray(offsets, dtype=np.float64)
    g = np.asarray(ground, dtype=np.float64)
    if x.ndim != 1 or g.shape != x.shape or x.size < 3 or np.any(np.diff(x) <= 0.0):
        raise ValueError("offsets must be a strictly increasing 1-D array, with one ground height each")
    if not math.isfinite(formation_h):
        raise ValueError(f"formation_h must be finite, got {formation_h}")
    centre = _index_of(x, 0.0)
    if not math.isfinite(g[centre]):
        return 0.0, 0.0, FLAG_NO_GROUND, np.zeros(2)

    half = template.formation_width_m / 2.0
    edges = {1: _index_of(x, half), -1: _index_of(x, -half)}
    template_h = np.full(x.shape, float(formation_h))
    flags = 0
    cut_total = fill_total = 0.0
    moments = np.zeros(2)

    for side, edge in edges.items():
        if not math.isfinite(g[edge]):
            flags |= FLAG_PARTIAL
            continue
        cut = g[edge] >= formation_h
        sign = 1.0 if cut else -1.0
        slope = template.cut_slope if cut else template.fill_slope
        order = np.arange(edge, len(x)) if side > 0 else np.arange(edge, -1, -1)
        template_h[order] = formation_h + sign * (np.abs(x[order]) - half) / slope
        d = g[order] - template_h[order]
        s = sign * d  # positive while the ground is on the side of the template the side started on
        hits = (
            np.nonzero(np.isfinite(s[1:]) & (s[1:] <= 0.0))[0] + 1
        )  # the search starts after the edge sample
        found = hits.size > 0
        if found:
            last = int(hits[0])
        else:
            last = len(order) - 1
            flags |= FLAG_OPEN_SIDE
        for k in range(last):
            a, b = int(order[k]), int(order[k + 1])
            if not (math.isfinite(g[a]) and math.isfinite(g[b])):
                flags |= FLAG_PARTIAL
                continue
            width = abs(x[b] - x[a])
            da, db = float(d[k]), float(d[k + 1])
            if found and k == last - 1 and s[k + 1] < 0.0:
                f = da / (da - db)  # the daylight lies inside this pair: integrate only up to it
                width *= f
                db = 0.0
            c, fl = _linear_parts(width, da, db)
            moments += _linear_moments(float(x[a]), float(x[a]) + side * width, da, db)
            cut_total += c
            fill_total += fl

    for k in range(edges[-1], edges[1]):  # the formation between the two edges; the sides are done above
        a, b = k, k + 1
        if not (math.isfinite(g[a]) and math.isfinite(g[b])):
            flags |= FLAG_PARTIAL
            continue
        c, fl = _linear_parts(x[b] - x[a], g[a] - template_h[a], g[b] - template_h[b])
        moments += _linear_moments(x[a], x[b], g[a] - template_h[a], g[b] - template_h[b])
        cut_total += c
        fill_total += fl
    return cut_total, fill_total, flags, moments


def bends_at(horizontal: HorizontalAlignment, stations: np.ndarray) -> np.ndarray:
    """(n, 2) the axis's curvature just before and just after each station: they differ where a line meets
    an arc with no transition."""
    s = np.asarray(stations, dtype=np.float64)
    if not len(s):
        return np.zeros((0, 2))
    return np.column_stack([horizontal.curvature(s - _SIDE_M), horizontal.curvature(s + _SIDE_M)])


def swept(areas: np.ndarray, moments: np.ndarray, bends: np.ndarray) -> np.ndarray:
    """(n, 2) the areas a volume along a curve uses at each station, for the stretch before it and for the one
    after it (T-309). A piece of the section at the offset y travels `1 - κ·y` metres per metre of the axis
    (y and the curvature κ positive to the left), so an area A with the first moment `∫ y dA` counts as
    `A - κ·∫ y dA` (Pappus). The rule holds while the section does not reach past the centre of the curve;
    an area never counts below zero."""
    a, m = np.asarray(areas, dtype=np.float64), np.asarray(moments, dtype=np.float64)
    return np.maximum(a[:, None] - np.asarray(bends, dtype=np.float64).reshape(-1, 2) * m[:, None], 0.0)


def pair_ends(areas: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The areas at the two ends of each pair of consecutive stations: of one area per station, or of the two
    of `swept`."""
    a = np.asarray(areas, dtype=np.float64)
    return (a[:-1], a[1:]) if a.ndim == 1 else (a[:-1, 1], a[1:, 0])


def end_area_volume(stations: np.ndarray, areas: np.ndarray, valid: np.ndarray) -> float:
    """Volume by average end area: the mean of the areas at each pair of consecutive stations, times the
    distance between them. A pair is used only when both of its stations are valid; a station that is not
    valid is never bridged. `areas` holds one area per station, or the two of `swept`."""
    s = np.asarray(stations, dtype=np.float64)
    a = np.asarray(areas, dtype=np.float64)
    v = np.asarray(valid, dtype=bool)
    if not (s.shape == a.shape[:1] == v.shape) or s.ndim != 1:
        raise ValueError("stations, areas and valid must be 1-D arrays of one length")
    pair = v[:-1] & v[1:]
    start, end = pair_ends(a)
    return float(np.sum(((start + end) / 2.0 * np.diff(s))[pair]))


def no_ground_spans(stations: np.ndarray, no_ground: np.ndarray) -> tuple[tuple[float, float], ...]:
    """Maximal runs of consecutive no-ground stations, as (first station, last station)."""
    s = np.asarray(stations, dtype=np.float64)
    mask = np.asarray(no_ground, dtype=bool)
    if s.shape != mask.shape or s.ndim != 1:
        raise ValueError("stations and no_ground must be 1-D arrays of one length")
    spans: list[tuple[float, float]] = []
    start: int | None = None
    for i, flagged in enumerate(mask):
        if flagged and start is None:
            start = i
        elif not flagged and start is not None:
            spans.append((float(s[start]), float(s[i - 1])))
            start = None
    if start is not None:
        spans.append((float(s[start]), float(s[-1])))
    return tuple(spans)


def section_line(alignment: Alignment, stations: np.ndarray) -> tuple[np.ndarray, ...]:
    """(E, N, across E, across N, rail height) at each station. The centre is the horizontal alignment point,
    and the rail height the vertical profile's elevation, read from `alignment.horizontal` and
    `alignment.vertical` directly. The across direction is horizontal, `(-sin heading, cos heading)`, positive
    to the left. Cant is ignored. `frames()` gives the same centre with `pivot=CENTERLINE`, but it runs a slow
    per-station search when there is cant (F46), which earthworks do not need."""
    s = np.asarray(stations, dtype=np.float64)
    xy = alignment.horizontal.point(s)
    heading = alignment.horizontal.heading(s)
    rail_h = alignment.vertical.elevation(s)
    return xy[:, 0], xy[:, 1], -np.sin(heading), np.cos(heading), rail_h


def ground_profile(
    alignment: Alignment, heights: Heights, stations: np.ndarray, template: FormationTemplate
) -> GroundProfile:
    """The ground line under the centreline and the cut and fill per station, with the volumes between them.

    `heights(e, n)` is `TerrainStack.heights_and_source`: `(heights, source_index)` at the points, NaN where
    there is no ground. The section line is `section_line`, and the formation level is
    `elevation - formation_depth_m`. `stations` must be strictly increasing. The work budget is checked before
    any terrain is queried (`check_work_budget`)."""
    s = np.asarray(stations, dtype=np.float64)
    if s.ndim != 1 or s.size == 0 or np.any(np.diff(s) <= 0.0):
        raise ValueError("stations must be a non-empty, strictly increasing 1-D array")
    check_work_budget(len(s), template)
    centre_e, centre_n, across_e, across_n, rail_h = section_line(alignment, s)
    offsets = section_offsets(template)
    formation_h = rail_h - template.formation_depth_m
    centre = _index_of(offsets, 0.0)

    count = len(s)
    ground_h = np.full(count, np.nan)
    source = np.full(count, NO_SOURCE, dtype=np.int16)
    cut = np.zeros(count)
    fill = np.zeros(count)
    moments = np.zeros((count, 2))
    flags = np.zeros(count, dtype=np.uint8)
    rows = max(1, _CHUNK_POINTS // len(offsets))
    for start in range(0, count, rows):
        stop = min(count, start + rows)
        e = (centre_e[start:stop, None] + offsets[None, :] * across_e[start:stop, None]).ravel()
        n = (centre_n[start:stop, None] + offsets[None, :] * across_n[start:stop, None]).ravel()
        h, src = heights(e, n)
        h = np.asarray(h, dtype=np.float64).reshape(stop - start, len(offsets))
        src = np.asarray(src).reshape(stop - start, len(offsets))
        for row in range(stop - start):
            i = start + row
            cut[i], fill[i], flags[i], moments[i] = section_moments(offsets, h[row], formation_h[i], template)
        ground_h[start:stop] = h[:, centre]
        source[start:stop] = src[:, centre].astype(np.int16)

    valid = (flags & FLAG_NO_GROUND) == 0
    bends = bends_at(alignment.horizontal, s)
    cut_swept, fill_swept = swept(cut, moments[:, 0], bends), swept(fill, moments[:, 1], bends)
    return GroundProfile(
        station=s,
        rail_h=rail_h,
        ground_h=ground_h,
        source=source,
        cut_area=cut,
        fill_area=fill,
        flags=flags,
        cut_volume_m3=end_area_volume(s, cut_swept, valid),
        fill_volume_m3=end_area_volume(s, fill_swept, valid),
        no_ground_spans=no_ground_spans(s, ~valid),
        cut_swept=cut_swept,
        fill_swept=fill_swept,
    )


def with_corridor_areas(
    profile: GroundProfile,
    stations: np.ndarray,
    cut: np.ndarray,
    fill: np.ndarray,
    no_ground: np.ndarray,
    cut_swept: np.ndarray | None = None,
    fill_swept: np.ndarray | None = None,
) -> GroundProfile:
    """The profile with its cut and fill taken from a corridor's sections (T-179, contract 7). `stations` are
    the sections' stations, non-decreasing, and must cover the profile's. Where two sections share a station
    (a region boundary), the later one is used. An area is linear between the two sections around a profile
    station, and exact at a station a section stands on. A profile station next to a section with no ground
    has no area and is flag 1, as the template's own no-ground stations are. The volumes are the average end
    area of the new areas, by the template basis's rule; the ground line and the other flags are kept.
    `cut_swept` and `fill_swept` are the sections' `swept` areas, which the volumes then use."""
    s = np.asarray(stations, dtype=np.float64)
    if s.ndim != 1 or s.size < 2 or np.any(np.diff(s) < 0.0):
        raise ValueError("the corridor's stations must be a non-decreasing 1-D array of at least two")
    at = profile.station
    if at[0] < s[0] - _STATION_TOLERANCE_M or at[-1] > s[-1] + _STATION_TOLERANCE_M:
        raise ValueError("the corridor does not cover the profile's stations")
    last = np.append(s[1:] != s[:-1], True)
    s = s[last]
    c = np.asarray(cut, dtype=np.float64)[last]
    f = np.asarray(fill, dtype=np.float64)[last]
    missing = np.asarray(no_ground, dtype=bool)[last]
    right = np.clip(np.searchsorted(s, at - _STATION_TOLERANCE_M, side="left"), 0, len(s) - 1)
    exact = np.abs(s[right] - at) <= _STATION_TOLERANCE_M
    left = np.where(exact, right, np.maximum(right - 1, 0))
    flags = profile.flags.copy()
    flags[missing[left] | missing[right]] |= FLAG_NO_GROUND
    valid = (flags & FLAG_NO_GROUND) == 0
    new_cut = np.where(valid, np.interp(at, s, c), 0.0)
    new_fill = np.where(valid, np.interp(at, s, f), 0.0)

    def between(ends: np.ndarray | None) -> np.ndarray | None:
        if ends is None:
            return None
        e = np.asarray(ends, dtype=np.float64)[last]
        t = (at - s[left]) / np.where(exact, 1.0, s[right] - s[left])
        inner = e[left, 1] * (1.0 - t) + e[right, 0] * t
        return np.where(valid[:, None], np.where(exact[:, None], e[right], inner[:, None]), 0.0)

    swept_cut, swept_fill = between(cut_swept), between(fill_swept)
    return GroundProfile(
        station=profile.station,
        rail_h=profile.rail_h,
        ground_h=profile.ground_h,
        source=profile.source,
        cut_area=new_cut,
        fill_area=new_fill,
        flags=flags,
        cut_volume_m3=end_area_volume(at, new_cut if swept_cut is None else swept_cut, valid),
        fill_volume_m3=end_area_volume(at, new_fill if swept_fill is None else swept_fill, valid),
        no_ground_spans=no_ground_spans(at, ~valid),
        basis=BASIS_CORRIDOR,
        cut_swept=swept_cut,
        fill_swept=swept_fill,
    )


def with_structures(profile: GroundProfile, cleared: Sequence[tuple[float, float]]) -> GroundProfile:
    """The profile with the earthworks removed where a bridge or a tunnel clears them (T-195, contract 3): a
    station strictly inside a cleared range is flag 32, has no cut or fill, and no volume pair uses it, as
    no pair uses a station without ground. The ground line, the other flags and the basis are kept."""
    at = profile.station
    inside = np.zeros(len(at), dtype=bool)
    for lo, hi in cleared:
        inside |= (at > lo + _STATION_TOLERANCE_M) & (at < hi - _STATION_TOLERANCE_M)
    if not inside.any():
        return profile
    flags = profile.flags.copy()
    flags[inside] |= FLAG_STRUCTURE
    cut = np.where(inside, 0.0, profile.cut_area)
    fill = np.where(inside, 0.0, profile.fill_area)
    valid = (flags & (FLAG_NO_GROUND | FLAG_STRUCTURE)) == 0
    return GroundProfile(
        station=profile.station,
        rail_h=profile.rail_h,
        ground_h=profile.ground_h,
        source=profile.source,
        cut_area=cut,
        fill_area=fill,
        flags=flags,
        cut_volume_m3=end_area_volume(at, cut if profile.cut_swept is None else profile.cut_swept, valid),
        fill_volume_m3=end_area_volume(at, fill if profile.fill_swept is None else profile.fill_swept, valid),
        no_ground_spans=profile.no_ground_spans,
        basis=profile.basis,
        cut_swept=profile.cut_swept,
        fill_swept=profile.fill_swept,
    )
