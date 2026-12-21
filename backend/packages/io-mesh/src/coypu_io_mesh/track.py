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
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, fields
from functools import lru_cache

import numpy as np

from coypu_io_mesh.profiles import Profile, ballast_profile, rail_profile
from coypu_io_mesh.sweep import sweep_profile, tube_indices
from coypu_kernel.crs import vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.lrs import TrackFrames, frames
from coypu_kernel.sampling import bake_stations

_DUPLICATE_STATION_EPS_M = 1e-9
RAIL_SURFACES = ("rail_left", "rail_right")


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
class TrackMeshLayout:
    """How an alignment is cut into track-mesh chunks, with no geometry baked. Chunk `i` runs from
    `boundaries[i]` to `boundaries[i + 1]` and is swept through `stations[first[i]:stop[i]]`, its first and
    last station then forced to those two boundaries. `tile_origins[i]` is the rounded (E, N, H) of the frame
    at the chunk's middle station."""

    alignment: Alignment
    pivot: RotationPivot
    surfaces: tuple[tuple[str, Profile], ...]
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
        rings = self.ring_count(chunk_index)
        runs = self.rail_runs(chunk_index)
        counts = []
        for surface, profile in self.surfaces:
            k = profile.points.shape[0]
            if surface in RAIL_SURFACES and runs is not None:
                lengths = [stop - start for start, stop in runs]
                counts.append((surface, sum(lengths) * k, sum(n - 1 for n in lengths) * k * 6))
            else:
                counts.append((surface, rings * k, max(rings - 1, 0) * k * 6))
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


def track_mesh_layout(
    alignment: Alignment,
    *,
    chunk_length_m: float = 250.0,
    spacing_m: float = 1.0,
    max_chord_error_m: float = 0.002,
    gauge_mm: float | None = None,
    pivot: RotationPivot | None = None,
    excluded: Iterable[tuple[float, float]] = (),
) -> TrackMeshLayout:
    """The chunks of `alignment`'s track mesh, their stations, tile origins and counts. It evaluates frames at
    the chunks' middle stations only, never sweeps a profile. `excluded` lists the station ranges whose rails
    are left out."""
    gauge_mm = gauge_mm if gauge_mm is not None else alignment.cant.gauge_mm
    pivot = pivot or alignment.cant.pivot

    boundaries = _chunk_boundaries(alignment, chunk_length_m, spacing_m)
    ranges = merge_ranges(excluded, alignment.station_start, alignment.station_end)
    cuts = np.array(sorted({s for pair in ranges for s in pair}), dtype=np.float64)
    stations = _stations_with_boundaries(alignment, spacing_m, max_chord_error_m, boundaries, cuts)
    # The stations are sorted, so each chunk's stations within the duplicate tolerance of its boundaries are
    # one contiguous run of them.
    first = np.searchsorted(stations, boundaries[:-1] - _DUPLICATE_STATION_EPS_M, side="left")
    stop = np.searchsorted(stations, boundaries[1:] + _DUPLICATE_STATION_EPS_M, side="right")
    middles = (boundaries[:-1] + boundaries[1:]) / 2.0
    tile_origins = np.round(frames(alignment, middles, pivot).origin)

    left_rail, right_rail = rail_profile(gauge_mm)
    surfaces: tuple[tuple[str, Profile], ...] = (
        ("rail_left", left_rail),
        ("rail_right", right_rail),
        ("ballast", ballast_profile(gauge_mm)),
    )
    return TrackMeshLayout(
        alignment=alignment,
        pivot=pivot,
        surfaces=surfaces,
        boundaries=boundaries,
        stations=stations,
        first=first.astype(np.int64),
        stop=stop.astype(np.int64),
        tile_origins=tile_origins,
        excluded=ranges,
    )


def _sliced(fr: TrackFrames, start: int, stop: int) -> TrackFrames:
    return TrackFrames(*(getattr(fr, item.name)[start:stop] for item in fields(TrackFrames)))


def _runs(
    profile: Profile, chunk_frames: TrackFrames, runs: tuple[tuple[int, int], ...]
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One tube per run of rings, in one vertex and one index buffer, wound as `tube_indices` winds."""
    k = profile.points.shape[0]
    if not runs:
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2)), np.zeros(0, dtype=np.int32)
    parts = [sweep_profile(profile, _sliced(chunk_frames, start, stop)) for start, stop in runs]
    offsets = np.cumsum([0, *((stop - start) * k for start, stop in runs)])
    triangles = [tube_indices(stop - start, k) + offsets[i] for i, (start, stop) in enumerate(runs)]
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
    runs = layout.rail_runs(chunk_index)
    surfaces: list[WorldSurface] = []
    for surface, profile in layout.surfaces:
        if surface in RAIL_SURFACES and runs is not None:
            vertices, normals, uvs, triangles = _runs(profile, chunk_frames, runs)
            indices = _clockwise(triangles)
        else:
            vertices, normals, uvs = sweep_profile(profile, chunk_frames)
            indices = _clockwise_tube(len(chunk_frames), profile.points.shape[0])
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
) -> tuple[WorldSurface, WorldSurface]:
    """The two rails of the range `[s_lo, s_hi]` (a piece of a track with no excluded range inside it), in
    float64 project coordinates, the left rail first. `base_stations` are `bake_stations` of the alignment
    (1 m, the wire's spacing), so a range that is a chunk gives that chunk's rail vertices.
    """
    gauge_mm = gauge_mm if gauge_mm is not None else alignment.cant.gauge_mm
    pivot = pivot or alignment.cant.pivot
    stations = piece_stations(base_stations, s_lo, s_hi)
    track_frames = frames(alignment, stations, pivot)
    left_rail, right_rail = rail_profile(gauge_mm)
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
) -> tuple[MeshChunk, ...]:
    layout = track_mesh_layout(
        alignment,
        chunk_length_m=chunk_length_m,
        spacing_m=spacing_m,
        max_chord_error_m=max_chord_error_m,
        gauge_mm=gauge_mm,
        pivot=pivot,
        excluded=excluded,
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
