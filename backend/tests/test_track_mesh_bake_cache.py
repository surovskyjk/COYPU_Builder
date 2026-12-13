"""T-196: what a track-mesh bake keeps between chunks. The triangle indices of a tube depend on its two sizes
alone, and a profile's outward normals and perimeter distances on the profile alone, so each is computed once
and shared, read-only, by every chunk that sweeps them. A shared value equals the one computed afresh, and a
chunk baked with the shared values is the chunk baked without them.
"""

from __future__ import annotations

import numpy as np
import pytest

from coypu_io_mesh import sweep, track
from coypu_io_mesh.profiles import ballast_profile, rail_profile
from coypu_io_mesh.sweep import sweep_profile, tube_indices
from coypu_io_mesh.track import bake_track_chunks, track_mesh_layout
from coypu_kernel.lrs import frames

SURFACES_SWEPT_WHOLE = ("rail_left", "rail_right", "ballast")


def test_the_tube_indices_of_one_pair_of_sizes_are_one_read_only_array_equal_to_a_fresh_one():
    first = tube_indices(257, 10)
    assert tube_indices(257, 10) is first
    assert not first.flags.writeable
    with pytest.raises(ValueError):
        first[0] = 1
    fresh = tube_indices.__wrapped__(257, 10)
    assert fresh is not first
    assert np.array_equal(fresh, first) and fresh.dtype == first.dtype == np.int32
    assert tube_indices(258, 10) is not first
    assert len(tube_indices(258, 10)) == len(first) + 6 * 10


def test_a_profiles_normals_and_perimeter_are_kept_once_and_equal_the_fresh_ones():
    profile = ballast_profile(1435.0)
    points = np.ascontiguousarray(profile.points, dtype=np.float64)
    normals, perimeter = sweep._profile_terms(points.tobytes(), points.shape[0])
    again = sweep._profile_terms(points.tobytes(), points.shape[0])
    assert again[0] is normals and again[1] is perimeter
    assert not normals.flags.writeable and not perimeter.flags.writeable
    assert np.array_equal(normals, sweep._vertex_normals(profile.points))
    assert np.array_equal(perimeter, sweep._perimeter_u(profile.points))


def test_a_chunk_baked_twice_shares_its_index_buffers_and_is_bit_identical(kralupy):
    """Kills the mutant "the bake computes the indices of every chunk afresh": the second bake of a chunk
    takes the very index buffer of the first."""
    layout = track_mesh_layout(kralupy.alignment)
    first = bake_track_chunks(layout, [5])
    second = bake_track_chunks(layout, [5])
    for a, b in zip(first, second, strict=True):
        assert a.surface == b.surface and a.surface in SURFACES_SWEPT_WHOLE
        assert b.indices is a.indices, a.surface
        assert not a.indices.flags.writeable
        for field in ("vertices", "normals", "uvs", "indices"):
            assert np.array_equal(getattr(a, field), getattr(b, field)), (a.surface, field)


def test_a_chunk_baked_with_the_shared_values_is_the_chunk_baked_without_them(kralupy):
    """The cached indices and profile terms change no value: each surface of a chunk equals the sweep and the
    indices computed afresh from its frames, bit for bit."""
    alignment = kralupy.alignment
    layout = track_mesh_layout(alignment)
    chunk_index = 9
    fr = frames(alignment, layout.chunk_stations(chunk_index), layout.pivot)
    left, right = rail_profile(alignment.cant.gauge_mm)
    profiles = {"rail_left": left, "rail_right": right, "ballast": ballast_profile(alignment.cant.gauge_mm)}
    for chunk in bake_track_chunks(layout, [chunk_index]):
        profile = profiles[chunk.surface]
        k = profile.points.shape[0]
        indices = tube_indices.__wrapped__(len(fr), k)
        assert np.array_equal(chunk.indices, track._clockwise(indices)), chunk.surface
        vertices, normals, uvs = sweep_profile(profile, fr)
        y, z = profile.points[:, 0], profile.points[:, 1]
        fresh_normals = sweep._vertex_normals(profile.points)
        expected_vertices = (
            fr.origin[:, None, :]
            + y[None, :, None] * fr.left[:, None, :]
            + z[None, :, None] * fr.up[:, None, :]
        ).reshape(-1, 3)
        expected_normals = (
            fresh_normals[:, 0][None, :, None] * fr.left[:, None, :]
            + fresh_normals[:, 1][None, :, None] * fr.up[:, None, :]
        ).reshape(-1, 3)
        expected_uvs = np.column_stack(
            [np.tile(sweep._perimeter_u(profile.points), len(fr)), np.repeat(fr.station, k)]
        )
        assert np.array_equal(vertices, expected_vertices), chunk.surface
        assert np.array_equal(normals, expected_normals), chunk.surface
        assert np.array_equal(uvs, expected_uvs), chunk.surface
