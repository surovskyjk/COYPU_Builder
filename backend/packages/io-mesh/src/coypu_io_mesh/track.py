"""`bake_track_mesh`: an alignment -> tile-local track-mesh chunks (ADR 0004, ADR 0001).

Two swept rails plus one default ballast prism, cut into `chunk_length_m`-long chunks that share their
boundary ring so neighbours meet with no seam. Every chunk's vertices are stored relative to its own
`tile_origin` -- never in absolute project coordinates -- which is the whole point of this module.

`track_mesh_layout` cuts an alignment into chunks without baking any geometry: the boundaries, the sample
stations of each chunk, the tile origins and the exact vertex and index counts. `bake_track_chunks` bakes
only the chunks it is asked for from a layout (T-185), and `bake_track_mesh` is that bake over every chunk, so
a chunk baked alone is bit-identical to the same chunk of the whole bake.

`excluded` station ranges (the junctions on the track, T-187) leave the rails out: their ends become sample
stations, and a rail surface is swept as one tube per run of stations outside them. The ballast is kept. A
chunk no range touches is swept exactly as without them.

`ranges` (the track's types along it, T-279) give each stretch its rail profile and its ballast's height. The
ends of a stretch with another rail become sample stations, and a chunk that holds one is swept as one tube
per stretch. Without ranges every rail is the plain silhouette of `profiles.rail_profile`. The ballast takes
its width and its sides from the range too, and a range with no bed (a street track, T-290) leaves the surface
empty there.

`beds` (T-320) are the beds the sections lay under the track. Over one, each ring of the ballast is the
section's outline at the ring's own station, `BED_SINK_M` under it, so a table along the track, a parting
bed, a curve and the cant show as they are measured. A ring the section gives no outline for, and a stretch
without a bed, keep the range's own shape.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, fields
from functools import lru_cache

import numpy as np

from coypu_design.track.beds import TrackBed
from coypu_design.track.types import TrackRange
from coypu_io_mesh.profiles import Profile, ballast_profile, rail_profile, typed_rail_profile
from coypu_io_mesh.sweep import sweep_profile, tube_indices
from coypu_kernel.crs import vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.lrs import TrackFrames, frames
from coypu_kernel.sampling import bake_stations

_DUPLICATE_STATION_EPS_M = 1e-9
RAIL_SURFACES = ("rail_left", "rail_right")
BALLAST_BELOW_SEAT_M = 0.03
"""How far the drawn ballast's top lies below the sleepers' rail seats in a range (T-279), so that the
sleepers stand clear of it."""
BED_SINK_M = 0.003
"""How far a section's own bed is drawn under its outline (T-320): the built corridor's finished surface has
the same faces, and shows over them."""


@dataclass(frozen=True, eq=False)
class BedSpan:
    """A stretch of the track that lies on a section's bed; `key` says what the bed is made from."""

    station_from: float
    station_to: float
    bed: TrackBed
    key: str = ""


@dataclass(frozen=True, eq=False)
class BedProfile:
    """The ballast of a stretch on a section's bed, in the place of a `Profile`: another outline on each ring,
    of as many points as `points` has. `plain` is the range's own shape."""

    points: np.ndarray
    bed: TrackBed
    plain: Profile

    @staticmethod
    def of(bed: TrackBed, plain: Profile) -> BedProfile:
        return BedProfile(np.zeros((bed.size, 2)), bed, plain)

    def sweep(self, fr: TrackFrames) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """`sweep_profile`'s answer, each ring in the section's own plane."""
        held = self.bed.outlines(fr.station, fr.origin[:, :2])
        n, k = held.offset.shape
        vertices = np.empty((n, k, 3))
        vertices[..., :2] = held.centre[:, None, :] + held.offset[..., None] * held.across[:, None, :]
        vertices[..., 2] = held.height - BED_SINK_M
        nx, nh = _outline_normals(held.offset, held.height)
        normals = np.concatenate([nx[..., None] * held.across[:, None, :], nh[..., None]], axis=2)
        steps = np.hypot(np.diff(held.offset, axis=1), np.diff(held.height, axis=1))
        around = np.concatenate([np.zeros((n, 1)), np.cumsum(steps, axis=1)], axis=1)
        lost = ~held.found
        if lost.any():
            rows = np.nonzero(lost)[0]
            shape = self.plain.points[np.minimum(np.arange(k), len(self.plain.points) - 1)]
            plain = Profile(self.plain.name, shape, self.plain.closed, self.plain.round)
            at, facing, uv = sweep_profile(plain, _picked(fr, rows))
            vertices[rows] = at.reshape(-1, k, 3)
            normals[rows] = facing.reshape(-1, k, 3)
            around[rows] = uv[:, 0].reshape(-1, k)
        uvs = np.column_stack([around.reshape(-1), np.repeat(fr.station, k)])
        return vertices.reshape(-1, 3), normals.reshape(-1, 3), uvs


def _outline_normals(x: np.ndarray, h: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per ring and point, the outward normal between the two edges beside it that have a length; the
    outlines run counter-clockwise."""
    ex, eh = np.roll(x, -1, axis=1) - x, np.roll(h, -1, axis=1) - h
    length = np.hypot(ex, eh)
    real = length > 1e-9
    divisor = np.where(real, length, 1.0)
    after = np.stack([np.where(real, eh / divisor, 0.0), np.where(real, -ex / divisor, 0.0)])
    before = np.roll(after, 1, axis=2)
    for _ in range(x.shape[1]):  # an edge without a length takes the next one's normal, or the one before
        gap_after, gap_before = ~after.any(axis=0), ~before.any(axis=0)
        if not (gap_after.any() or gap_before.any()):
            break
        after = np.where(gap_after, np.roll(after, -1, axis=2), after)
        before = np.where(gap_before, np.roll(before, 1, axis=2), before)
    both = after + before
    size = np.hypot(both[0], both[1])
    both = np.where(size > 1e-9, both / np.where(size > 1e-9, size, 1.0), after)
    return both[0], both[1]


@dataclass(frozen=True)
class MeshChunk:
    chunk_index: int
    station_start: float
    station_end: float
    tile_origin: np.ndarray  # (3,) (E, N, H) — the chunk's local origin in the project CRS
    vertices: np.ndarray  # (n, 3) float32, RELATIVE TO tile_origin, in Godot axes
    normals: np.ndarray  # (n, 3) float32
    uvs: np.ndarray  # (n, 2) float32
    indices: np.ndarray  # (m,) int32, triangles, clockwise when seen from outside (Godot's front face)
    surface: str  # "rail_left" | "rail_right" | "ballast"


def _clockwise(indices: np.ndarray) -> np.ndarray:
    """`tube_indices` emits counter-clockwise triangles (see `sweep.py`); Godot's front face is clockwise, so
    each triangle's last two corners are swapped. The vertices and the normals are untouched."""
    return indices.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1)


@lru_cache(maxsize=1024)
def _clockwise_tube(n_stations: int, k: int) -> np.ndarray:
    """`_clockwise(tube_indices(n_stations, k))`, kept per pair of sizes and shared like `tube_indices`
    (T-196): read-only."""
    indices = _clockwise(tube_indices(n_stations, k))
    indices.flags.writeable = False
    return indices


@dataclass(frozen=True, eq=False)
class ProfileSpan:
    """A stretch of the track swept with one set of profiles (T-279), by surface name."""

    station_from: float
    station_to: float
    surfaces: tuple[tuple[str, Profile | BedProfile | None], ...]  # None: nothing is drawn of it
    key: tuple[object, ...] = ()  # what the profiles were made from, for a chunk's cache key


@dataclass(frozen=True, eq=False)
class TrackMeshLayout:
    """How an alignment is cut into track-mesh chunks, with no geometry baked. Chunk `i` runs from
    `boundaries[i]` to `boundaries[i + 1]` and is swept through `stations[first[i]:stop[i]]`, its first and
    last station then forced to those two boundaries. `tile_origins[i]` is the rounded (E, N, H) of the frame
    at the chunk's middle station."""

    alignment: Alignment
    pivot: RotationPivot
    spans: tuple[ProfileSpan, ...]  # in station order, without a gap
    boundaries: np.ndarray  # (c + 1,) float64 stations
    stations: np.ndarray  # (n,) float64, the sample stations of the whole alignment, every boundary included
    first: np.ndarray  # (c,) int64 index into `stations` of each chunk's first station
    stop: np.ndarray  # (c,) int64 index one past each chunk's last station
    tile_origins: np.ndarray  # (c, 3) float64 (E, N, H), project CRS
    excluded: tuple[tuple[float, float], ...] = ()  # station ranges with no rails, sorted and disjoint

    @property
    def chunk_count(self) -> int:
        return len(self.boundaries) - 1

    def station_range(self, chunk_index: int) -> tuple[float, float]:
        return float(self.boundaries[chunk_index]), float(self.boundaries[chunk_index + 1])

    def ring_count(self, chunk_index: int) -> int:
        """How many profile rings chunk `chunk_index` sweeps: one per sample station."""
        return int(self.stop[chunk_index] - self.first[chunk_index])

    def surface_counts(self, chunk_index: int) -> tuple[tuple[str, int, int], ...]:
        """`(surface, vertex_count, index_count)` of each surface of the chunk, exactly as its bake has them:
        one vertex per ring and profile point, and two triangles per profile point between neighbouring
        rings. A rail surface counts the rings of its runs outside the excluded ranges."""
        counts = []
        for surface in self.surface_names:
            tubes = self.tubes(chunk_index, surface)
            sizes = [(stop - start, profile.points.shape[0]) for start, stop, profile in tubes]
            counts.append(
                (surface, sum(n * k for n, k in sizes), sum(max(n - 1, 0) * k * 6 for n, k in sizes))
            )
        return tuple(counts)

    def chunk_stations(self, chunk_index: int) -> np.ndarray:
        """The stations chunk `chunk_index` is swept through, its first and last forced to its boundaries."""
        s_lo, s_hi = self.station_range(chunk_index)
        stations = self.stations[self.first[chunk_index] : self.stop[chunk_index]].copy()
        # Force bit-identical endpoints so this chunk's last ring and the next chunk's first ring are
        # computed from the exact same station value, regardless of which near-duplicate the merge kept.
        stations[0] = s_lo
        stations[-1] = s_hi
        return stations

    def excluded_in(self, chunk_index: int) -> tuple[tuple[float, float], ...]:
        """The excluded ranges that overlap the chunk (a range that only meets its boundary does not)."""
        s_lo, s_hi = self.station_range(chunk_index)
        return tuple((lo, hi) for lo, hi in self.excluded if lo < s_hi and hi > s_lo)

    @property
    def surface_names(self) -> tuple[str, ...]:
        return tuple(name for name, _profile in self.spans[0].surfaces)

    def spans_in(self, chunk_index: int) -> tuple[ProfileSpan, ...]:
        """The profile spans the chunk reaches into (one that only meets its boundary is not)."""
        if len(self.spans) == 1:
            return self.spans
        s_lo, s_hi = self.station_range(chunk_index)
        eps = _DUPLICATE_STATION_EPS_M
        found = tuple(x for x in self.spans if x.station_from < s_hi - eps and x.station_to > s_lo + eps)
        return found or self.spans[-1:]

    def rails_in(self, chunk_index: int) -> tuple[tuple[object, ...], ...]:
        """What the chunk's profiles are made from, for a cache key: its span's, with the stations when it
        holds more than one."""
        spans = self.spans_in(chunk_index)
        if len(spans) == 1:
            return (spans[0].key,)
        return tuple((span.station_from, span.station_to, *span.key) for span in spans)

    def tubes(self, chunk_index: int, surface: str) -> tuple[tuple[int, int, Profile | BedProfile], ...]:
        """The tubes a surface of the chunk is swept as: `[start, stop)` of the chunk's rings, with a profile.
        One tube over every ring where the chunk lies in one profile span and no excluded range touches it."""
        spans = self.spans_in(chunk_index)
        runs = self.rail_runs(chunk_index) if surface in RAIL_SURFACES else None
        if runs is None:
            runs = ((0, self.ring_count(chunk_index)),)
        if len(spans) == 1:
            profile = dict(spans[0].surfaces)[surface]
            if profile is None:
                return ()
            return tuple((start, stop, profile) for start, stop in runs)
        stations = self.chunk_stations(chunk_index)
        eps = _DUPLICATE_STATION_EPS_M
        found = []
        for start, stop in runs:
            for span in spans:
                profile = dict(span.surfaces)[surface]
                if profile is None:
                    continue
                a = max(start, int(np.searchsorted(stations, span.station_from - eps, side="left")))
                b = min(stop, int(np.searchsorted(stations, span.station_to + eps, side="right")))
                if b - a >= 2:
                    found.append((a, b, profile))
        return tuple(found)

    def rail_runs(self, chunk_index: int) -> tuple[tuple[int, int], ...] | None:
        """The runs `[start, stop)` of the chunk's rings its rails are swept through, or None when no excluded
        range touches the chunk (one tube over every ring). A run has at least two rings."""
        inside = self.excluded_in(chunk_index)
        if not inside:
            return None
        stations = self.chunk_stations(chunk_index)
        middles = (stations[:-1] + stations[1:]) / 2.0
        kept = np.ones(len(middles), dtype=bool)
        for lo, hi in inside:
            kept &= ~((middles > lo) & (middles < hi))
        runs: list[tuple[int, int]] = []
        start = None
        for index, keep in enumerate(kept.tolist()):
            if keep and start is None:
                start = index
            elif not keep and start is not None:
                runs.append((start, index + 1))
                start = None
        if start is not None:
            runs.append((start, len(stations)))
        return tuple(runs)


def _chunk_boundaries(alignment: Alignment, chunk_length_m: float, spacing_m: float) -> np.ndarray:
    """Every `chunk_length_m` from the start, the last boundary snapped to the end. A remainder shorter than
    the sampling step `spacing_m` past the last full chunk is folded into that chunk (F279): a chunk of it
    would hold a single station and no triangle."""
    s0, s1 = alignment.station_start, alignment.station_end
    n_chunks = max(1, int(np.ceil((s1 - s0) / chunk_length_m)))
    if n_chunks > 1 and (s1 - s0) - (n_chunks - 1) * chunk_length_m < spacing_m:
        n_chunks -= 1
    boundaries = s0 + np.arange(n_chunks + 1, dtype=np.float64) * chunk_length_m
    boundaries[-1] = s1
    return np.clip(boundaries, s0, s1)


def _stations_with_boundaries(
    alignment: Alignment,
    spacing_m: float,
    max_chord_error_m: float | None,
    boundaries: np.ndarray,
    cuts: np.ndarray | None = None,
) -> np.ndarray:
    base = bake_stations(alignment, spacing_m, max_chord_error_m)
    merged = np.union1d(base, boundaries)
    keep = np.concatenate([[True], np.diff(merged) > _DUPLICATE_STATION_EPS_M])
    merged = merged[keep]
    if cuts is None or len(cuts) == 0:
        return merged
    # An excluded range's end becomes a station of its own unless one lies within the tolerance already, so
    # the stations of every chunk that no range reaches are untouched.
    after = np.clip(np.searchsorted(merged, cuts), 0, len(merged) - 1)
    before = np.clip(after - 1, 0, len(merged) - 1)
    near = np.minimum(np.abs(merged[after] - cuts), np.abs(merged[before] - cuts))
    return np.union1d(merged, cuts[near > _DUPLICATE_STATION_EPS_M])


def merge_ranges(
    ranges: Iterable[tuple[float, float]], start: float, end: float
) -> tuple[tuple[float, float], ...]:
    """Station ranges clipped to [start, end], sorted, with overlapping ones joined; empty ones dropped."""
    clipped = sorted(
        (max(float(lo), start), min(float(hi), end))
        for lo, hi in ranges
        if min(float(hi), end) > max(float(lo), start)
    )
    merged: list[tuple[float, float]] = []
    for lo, hi in clipped:
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return tuple(merged)


def range_rails(gauge_mm: float, item: TrackRange) -> tuple[Profile, Profile]:
    """The two rails of a range, with its type and sizes (T-279)."""
    return typed_rail_profile(
        gauge_mm, item.rail_profile, item.rail_height_m, item.rail_head_width_m, item.rail_foot_width_m
    )


def range_ballast(gauge_mm: float, item: TrackRange) -> Profile | None:
    """The ballast bed of a range (T-290): as wide as its section says and never narrower than its sleepers,
    its top below their rail seats; None for a street track, which has none."""
    if not item.has_ballast:
        return None
    return ballast_profile(
        gauge_mm,
        shoulder_m=item.ballast_half_width_m - gauge_mm / 2000.0,
        side_slope=item.ballast_run,
        top_depth_m=item.seat_depth_m + BALLAST_BELOW_SEAT_M,
    )


def profile_spans(
    alignment: Alignment, gauge_mm: float, ranges: Sequence[TrackRange] = (), beds: Sequence[BedSpan] = ()
) -> tuple[ProfileSpan, ...]:
    """The stretches of `alignment` with one rail and one ballast height each, from the track's `ranges`; the
    neighbours that share both are one stretch, on one of the `beds` or on none. Without ranges, one stretch
    of the plain silhouette."""
    s0, s1 = float(alignment.station_start), float(alignment.station_end)
    if not ranges:
        left, right = rail_profile(gauge_mm)
        ballast = ballast_profile(gauge_mm)
        surfaces = (("rail_left", left), ("rail_right", right), ("ballast", ballast))
        return (ProfileSpan(s0, s1, surfaces),)
    grouped: list[tuple[float, float, TrackRange]] = []
    for item in ranges:
        if grouped and grouped[-1][2].rail_key == item.rail_key:
            grouped[-1] = (grouped[-1][0], item.station_to, item)
        else:
            grouped.append((item.station_from, item.station_to, item))
    pieces: list[tuple[float, float, TrackRange, BedSpan | None]] = []
    for lo, hi, item in grouped:
        cursor = lo
        for span in beds:
            a, b = max(span.station_from, cursor), min(span.station_to, hi)
            if b - a <= _DUPLICATE_STATION_EPS_M:
                continue
            if a - cursor > _DUPLICATE_STATION_EPS_M:
                pieces.append((cursor, a, item, None))
            pieces.append((a, b, item, span))
            cursor = b
        if hi - cursor > _DUPLICATE_STATION_EPS_M or cursor == lo:
            pieces.append((cursor, hi, item, None))
    spans = []
    for lo, hi, item, span in pieces:
        left, right = range_rails(gauge_mm, item)
        ballast: Profile | BedProfile | None = range_ballast(gauge_mm, item)
        key = item.rail_key
        if span is not None and isinstance(ballast, Profile):
            ballast, key = BedProfile.of(span.bed, ballast), (*key, span.key)
        surfaces = (("rail_left", left), ("rail_right", right), ("ballast", ballast))
        spans.append(ProfileSpan(lo, hi, surfaces, key))
    return tuple(spans)


def track_mesh_layout(
    alignment: Alignment,
    *,
    chunk_length_m: float = 250.0,
    spacing_m: float = 1.0,
    max_chord_error_m: float = 0.002,
    gauge_mm: float | None = None,
    pivot: RotationPivot | None = None,
    excluded: Iterable[tuple[float, float]] = (),
    ranges: Sequence[TrackRange] = (),
    beds: Sequence[BedSpan] = (),
) -> TrackMeshLayout:
    """The chunks of `alignment`'s track mesh, their stations, tile origins and counts. It evaluates frames at
    the chunks' middle stations only, never sweeps a profile. `excluded` lists the station ranges whose rails
    are left out. `ranges` are the track's types along it (T-279); none sweeps the plain silhouette. `beds`
    are the sections' own beds under it, in station order, and count with `ranges` only."""
    gauge_mm = gauge_mm if gauge_mm is not None else alignment.cant.gauge_mm
    pivot = pivot or alignment.cant.pivot

    boundaries = _chunk_boundaries(alignment, chunk_length_m, spacing_m)
    left_out = merge_ranges(excluded, alignment.station_start, alignment.station_end)
    spans = profile_spans(alignment, gauge_mm, ranges, beds)
    breaks = {s for span in beds for s in span.bed.cuts() if span.station_from < s < span.station_to}
    cuts = np.array(
        sorted({s for pair in left_out for s in pair} | {span.station_from for span in spans[1:]} | breaks),
        dtype=np.float64,
    )
    stations = _stations_with_boundaries(alignment, spacing_m, max_chord_error_m, boundaries, cuts)
    # The stations are sorted, so each chunk's stations within the duplicate tolerance of its boundaries are
    # one contiguous run of them.
    first = np.searchsorted(stations, boundaries[:-1] - _DUPLICATE_STATION_EPS_M, side="left")
    stop = np.searchsorted(stations, boundaries[1:] + _DUPLICATE_STATION_EPS_M, side="right")
    middles = (boundaries[:-1] + boundaries[1:]) / 2.0
    tile_origins = np.round(frames(alignment, middles, pivot).origin)

    return TrackMeshLayout(
        alignment=alignment,
        pivot=pivot,
        spans=spans,
        boundaries=boundaries,
        stations=stations,
        first=first.astype(np.int64),
        stop=stop.astype(np.int64),
        tile_origins=tile_origins,
        excluded=left_out,
    )


def _picked(fr: TrackFrames, rows: np.ndarray) -> TrackFrames:
    return TrackFrames(*(getattr(fr, item.name)[rows] for item in fields(TrackFrames)))


def _swept(
    profile: Profile | BedProfile, chunk_frames: TrackFrames
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if isinstance(profile, BedProfile):
        return profile.sweep(chunk_frames)
    return sweep_profile(profile, chunk_frames)


def _sliced(fr: TrackFrames, start: int, stop: int) -> TrackFrames:
    return TrackFrames(*(getattr(fr, item.name)[start:stop] for item in fields(TrackFrames)))


def _tubes(
    chunk_frames: TrackFrames, tubes: tuple[tuple[int, int, Profile | BedProfile], ...]
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One tube per run of rings and profile, in one vertex and one index buffer, wound as `tube_indices`
    winds."""
    if not tubes:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2)), np.zeros(0, dtype=np.int32)
    parts = [_swept(profile, _sliced(chunk_frames, start, stop)) for start, stop, profile in tubes]
    offsets = np.cumsum([0, *(len(part[0]) for part in parts)])
    triangles = [
        tube_indices(stop - start, profile.points.shape[0]) + offsets[i]
        for i, (start, stop, profile) in enumerate(tubes)
    ]
    return (
        np.concatenate([part[0] for part in parts]),
        np.concatenate([part[1] for part in parts]),
        np.concatenate([part[2] for part in parts]),
        np.concatenate(triangles).astype(np.int32),
    )


@dataclass(frozen=True, eq=False)
class WorldSurface:
    """One surface swept over a range of stations, in float64 project coordinates (E, N, H): the world stage
    that the wire path (tile-local float32 in Godot axes) and the IFC export (model metres) both read
    (T-224 A).
    """

    surface: str
    vertices: np.ndarray  # (n, 3) float64, (E, N, H)
    normals: np.ndarray  # (n, 3) float64, unit
    uvs: np.ndarray  # (n, 2) float64: (offset, station - station_start)
    indices: np.ndarray  # (m,) int32, triangles, clockwise when seen from outside (Godot's front face)


def chunk_world(layout: TrackMeshLayout, chunk_index: int) -> tuple[WorldSurface, ...]:
    """The world stage of chunk `chunk_index`: one `WorldSurface` per surface, swept through the chunk's
    stations (`bake_track_chunks` makes the wire meshes of these, bit for bit as before).
    """
    chunk_frames = frames(layout.alignment, layout.chunk_stations(chunk_index), layout.pivot)
    whole = len(chunk_frames)
    surfaces: list[WorldSurface] = []
    for surface in layout.surface_names:
        tubes = layout.tubes(chunk_index, surface)
        if len(tubes) == 1 and tubes[0][:2] == (0, whole):
            profile = tubes[0][2]
            vertices, normals, uvs = _swept(profile, chunk_frames)
            indices = _clockwise_tube(whole, profile.points.shape[0])
        else:
            vertices, normals, uvs, triangles = _tubes(chunk_frames, tubes)
            indices = _clockwise(triangles)
        surfaces.append(WorldSurface(surface, vertices, normals, uvs, indices))
    return tuple(surfaces)


def bake_track_chunks(layout: TrackMeshLayout, chunk_indices) -> tuple[MeshChunk, ...]:
    """The meshes of the chunks `chunk_indices` of `layout`, three per chunk (one per surface), in the order
    given. Only those chunks are swept. Raises `IndexError` naming any index the layout does not have."""
    indices = [int(i) for i in chunk_indices]
    unknown = [i for i in indices if not 0 <= i < layout.chunk_count]
    if unknown:
        raise IndexError(
            f"no chunk with chunk_index {', '.join(str(i) for i in unknown)}: "
            f"the layout has {layout.chunk_count} chunks"
        )

    chunks: list[MeshChunk] = []
    for chunk_index in indices:
        s_lo, s_hi = layout.station_range(chunk_index)
        tile_origin = layout.tile_origins[chunk_index].copy()
        for world in chunk_world(layout, chunk_index):
            local = world.vertices - tile_origin
            chunks.append(
                MeshChunk(
                    chunk_index=chunk_index,
                    station_start=s_lo,
                    station_end=s_hi,
                    tile_origin=tile_origin,
                    vertices=vector_to_godot(local, dtype=np.float32),
                    normals=vector_to_godot(world.normals, dtype=np.float32),
                    uvs=world.uvs.astype(np.float32),
                    indices=world.indices,
                    surface=world.surface,
                )
            )
    return tuple(chunks)


def piece_stations(base_stations: np.ndarray, s_lo: float, s_hi: float) -> np.ndarray:
    """The sample stations of a range `[s_lo, s_hi]`: the base stations strictly inside it, with both ends. It
    is the chunk's own station list when the range is a chunk (`track_mesh_layout`), since the base
    stations and the boundaries merge the same way.
    """
    inner = base_stations[
        (base_stations > s_lo + _DUPLICATE_STATION_EPS_M) & (base_stations < s_hi - _DUPLICATE_STATION_EPS_M)
    ]
    return np.concatenate([[s_lo], inner, [s_hi]]).astype(np.float64)


def rail_world(
    alignment: Alignment,
    s_lo: float,
    s_hi: float,
    *,
    base_stations: np.ndarray,
    gauge_mm: float | None = None,
    pivot: RotationPivot | None = None,
    track: TrackRange | None = None,
) -> tuple[WorldSurface, WorldSurface]:
    """The two rails of the range `[s_lo, s_hi]` (a piece of a track with no excluded range inside it), in
    float64 project coordinates, the left rail first. `track` gives them the profile of its type (T-279);
    without it they are the plain silhouette. `base_stations` are `bake_stations` of the alignment
    (1 m, the wire's spacing), so a range that is a chunk gives that chunk's rail vertices.
    """
    gauge_mm = gauge_mm if gauge_mm is not None else alignment.cant.gauge_mm
    pivot = pivot or alignment.cant.pivot
    stations = piece_stations(base_stations, s_lo, s_hi)
    track_frames = frames(alignment, stations, pivot)
    left_rail, right_rail = rail_profile(gauge_mm) if track is None else range_rails(gauge_mm, track)
    rails = []
    for profile in (left_rail, right_rail):
        vertices, normals, uvs = sweep_profile(profile, track_frames)
        rails.append(
            WorldSurface(
                profile.name, vertices, normals, uvs, _clockwise_tube(len(track_frames), len(profile.points))
            )
        )
    return rails[0], rails[1]


def bake_track_mesh(
    alignment: Alignment,
    *,
    chunk_length_m: float = 250.0,
    spacing_m: float = 1.0,
    max_chord_error_m: float = 0.002,
    gauge_mm: float | None = None,
    pivot: RotationPivot | None = None,
    excluded: Iterable[tuple[float, float]] = (),
    ranges: Sequence[TrackRange] = (),
    beds: Sequence[BedSpan] = (),
) -> tuple[MeshChunk, ...]:
    layout = track_mesh_layout(
        alignment,
        chunk_length_m=chunk_length_m,
        spacing_m=spacing_m,
        max_chord_error_m=max_chord_error_m,
        gauge_mm=gauge_mm,
        pivot=pivot,
        excluded=excluded,
        ranges=ranges,
        beds=beds,
    )
    return bake_track_chunks(layout, range(layout.chunk_count))


PIECE_CHUNK_M = 250.0
"""The length of a track piece's chunk (m, T-224 A contract 1)."""
PIECE_MIN_M = 25.0
"""A remainder under this (m) is not a piece of its own (T-224 A contract 1)."""


@dataclass(frozen=True)
class TrackPiece:
    """A piece of a track, keyed `<region>.<span>.<chunk>`: the section region's index along the track (0 when
    it has none), the gap-free span inside it, and the chunk from the span's start. `lo` and `hi` are its
    stations.
    """

    region: int
    span: int
    chunk: int
    lo: float
    hi: float

    @property
    def key(self) -> str:
        return f"{self.region}.{self.span}.{self.chunk}"


def gap_free_spans(
    s0: float, s1: float, blocked: Iterable[tuple[float, float]] = ()
) -> tuple[tuple[float, float], ...]:
    """The stretches of `[s0, s1]` that no blocked range covers (a junction's extent, or a structure's), in
    order. A blocked range is closed, so a span ends where a blocked range starts.
    """
    spans: list[tuple[float, float]] = []
    cursor = s0
    for lo, hi in merge_ranges(blocked, s0, s1):
        if lo > cursor:
            spans.append((cursor, lo))
        cursor = max(cursor, hi)
    if cursor < s1:
        spans.append((cursor, s1))
    return tuple((a, b) for a, b in spans if b > a)


def chunk_span(a: float, b: float) -> tuple[tuple[float, float], ...]:
    """The pieces of a gap-free span `[a, b]`: chunks of `PIECE_CHUNK_M` from `a`. A remainder under
    `PIECE_MIN_M` is not its own piece: the last two chunks are then cut into two equal parts, so that no
    piece is longer than `PIECE_CHUNK_M` and none shorter than `PIECE_MIN_M` (a span shorter than
    `PIECE_MIN_M` is one piece).
    """
    length = b - a
    if length <= PIECE_CHUNK_M:
        return ((a, b),)
    count = int(np.ceil(length / PIECE_CHUNK_M))
    edges = [a + k * PIECE_CHUNK_M for k in range(count)] + [b]
    if b - edges[count - 1] < PIECE_MIN_M:
        start = edges[count - 2]
        middle = start + (b - start) / 2.0
        edges = edges[: count - 2] + [start, middle, b]
    return tuple((edges[k], edges[k + 1]) for k in range(len(edges) - 1))


def track_pieces(
    s0: float,
    s1: float,
    *,
    regions: Sequence[tuple[float, float]] = (),
    blocked: Iterable[tuple[float, float]] = (),
) -> tuple[TrackPiece, ...]:
    """The pieces of a track over `[s0, s1]`. `regions` are the section regions' ranges, in the order of their
    index (none: one region, 0, over the whole track); `blocked` are the ranges a span ends at (the
    junctions' extents, and for corridors also the structures' cleared ranges).
    """
    ranges = tuple(regions) if regions else ((s0, s1),)
    pieces: list[TrackPiece] = []
    for index, (lo, hi) in enumerate(ranges):
        a0, a1 = max(lo, s0), min(hi, s1)
        if a1 <= a0:
            continue
        spans = gap_free_spans(a0, a1, blocked)
        for span_index, (sa, sb) in enumerate(spans):
            for chunk_index, (ca, cb) in enumerate(chunk_span(sa, sb)):
                pieces.append(TrackPiece(index, span_index, chunk_index, ca, cb))
    return tuple(pieces)
