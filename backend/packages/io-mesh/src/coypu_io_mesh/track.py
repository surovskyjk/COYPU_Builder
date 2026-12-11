"""`bake_track_mesh`: an alignment -> tile-local track-mesh chunks (ADR 0004, ADR 0001).

Two swept rails plus one default ballast prism, cut into `chunk_length_m`-long chunks that share their
boundary ring so neighbours meet with no seam. Every chunk's vertices are stored relative to its own
`tile_origin` -- never in absolute project coordinates -- which is the whole point of this module.

`track_mesh_layout` cuts an alignment into chunks without baking any geometry: the boundaries, the sample
stations of each chunk, the tile origins and the exact vertex and index counts. `bake_track_chunks` bakes
only the chunks it is asked for from a layout (T-185), and `bake_track_mesh` is that bake over every chunk, so
a chunk baked alone is bit-identical to the same chunk of the whole bake.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coypu_io_mesh.profiles import Profile, ballast_profile, rail_profile
from coypu_io_mesh.sweep import sweep_profile, tube_indices
from coypu_kernel.crs import vector_to_godot
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.cant import RotationPivot
from coypu_kernel.lrs import frames
from coypu_kernel.sampling import bake_stations

_DUPLICATE_STATION_EPS_M = 1e-9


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
        rings."""
        rings = self.ring_count(chunk_index)
        counts = []
        for surface, profile in self.surfaces:
            k = profile.points.shape[0]
            counts.append((surface, rings * k, max(rings - 1, 0) * k * 6))
        return tuple(counts)


def _chunk_boundaries(alignment: Alignment, chunk_length_m: float) -> np.ndarray:
    s0, s1 = alignment.station_start, alignment.station_end
    n_chunks = max(1, int(np.ceil((s1 - s0) / chunk_length_m)))
    boundaries = s0 + np.arange(n_chunks + 1, dtype=np.float64) * chunk_length_m
    boundaries[-1] = s1
    return np.clip(boundaries, s0, s1)


def _stations_with_boundaries(
    alignment: Alignment, spacing_m: float, max_chord_error_m: float | None, boundaries: np.ndarray
) -> np.ndarray:
    base = bake_stations(alignment, spacing_m, max_chord_error_m)
    merged = np.union1d(base, boundaries)
    keep = np.concatenate([[True], np.diff(merged) > _DUPLICATE_STATION_EPS_M])
    return merged[keep]


def track_mesh_layout(
    alignment: Alignment,
    *,
    chunk_length_m: float = 250.0,
    spacing_m: float = 1.0,
    max_chord_error_m: float = 0.002,
    gauge_mm: float | None = None,
    pivot: RotationPivot | None = None,
) -> TrackMeshLayout:
    """The chunks of `alignment`'s track mesh, their stations, tile origins and counts. It evaluates frames at
    the chunks' middle stations only, never sweeps a profile."""
    gauge_mm = gauge_mm if gauge_mm is not None else alignment.cant.gauge_mm
    pivot = pivot or alignment.cant.pivot

    boundaries = _chunk_boundaries(alignment, chunk_length_m)
    stations = _stations_with_boundaries(alignment, spacing_m, max_chord_error_m, boundaries)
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
    )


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
        chunk_stations = layout.stations[layout.first[chunk_index] : layout.stop[chunk_index]].copy()
        # Force bit-identical endpoints so this chunk's last ring and the next chunk's first ring are
        # computed from the exact same station value, regardless of which near-duplicate the merge kept.
        chunk_stations[0] = s_lo
        chunk_stations[-1] = s_hi

        chunk_frames = frames(layout.alignment, chunk_stations, layout.pivot)
        tile_origin = layout.tile_origins[chunk_index].copy()

        for surface, profile in layout.surfaces:
            vertices, normals, uvs = sweep_profile(profile, chunk_frames)
            local = vertices - tile_origin
            chunks.append(
                MeshChunk(
                    chunk_index=chunk_index,
                    station_start=s_lo,
                    station_end=s_hi,
                    tile_origin=tile_origin,
                    vertices=vector_to_godot(local, dtype=np.float32),
                    normals=vector_to_godot(normals, dtype=np.float32),
                    uvs=uvs.astype(np.float32),
                    indices=_clockwise(tube_indices(len(chunk_frames), profile.points.shape[0])),
                    surface=surface,
                )
            )
    return tuple(chunks)


def bake_track_mesh(
    alignment: Alignment,
    *,
    chunk_length_m: float = 250.0,
    spacing_m: float = 1.0,
    max_chord_error_m: float = 0.002,
    gauge_mm: float | None = None,
    pivot: RotationPivot | None = None,
) -> tuple[MeshChunk, ...]:
    layout = track_mesh_layout(
        alignment,
        chunk_length_m=chunk_length_m,
        spacing_m=spacing_m,
        max_chord_error_m=max_chord_error_m,
        gauge_mm=gauge_mm,
        pivot=pivot,
    )
    return bake_track_chunks(layout, range(layout.chunk_count))
