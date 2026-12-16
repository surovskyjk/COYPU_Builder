"""T-224 A, contract 1: the float64 world stage of the rail and ballast bakes is shared by the wire and
the IFC paths, and the wire's bytes do not change. The digests below were taken before the refactor on the
Kralupy fixture (plain, and with a junction range excluded), and both the old and the new code bake them.
"""

from __future__ import annotations

import hashlib

import numpy as np

from coypu_io_mesh.track import bake_track_mesh

PLAIN_SHA256 = "40fc4a14998f4b6fa064539fbade2e77ae6c5309affb3a686352ed93e2e59529"
EXCLUDED_SHA256 = "71c78086219f64dfc821636111b4ee154d8f308f89d25259af5dd8c06461a8d5"


def _digest(chunks) -> str:
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(
            f"{chunk.chunk_index}:{chunk.surface}:{chunk.station_start!r}:{chunk.station_end!r}".encode()
        )
        for array in (chunk.tile_origin, chunk.vertices, chunk.normals, chunk.uvs, chunk.indices):
            digest.update(np.ascontiguousarray(array).tobytes())
    return digest.hexdigest()


def test_the_wire_chunks_of_kralupy_are_byte_identical_to_the_pre_refactor_bake(kralupy):
    aln = kralupy.alignment
    plain = bake_track_mesh(aln)
    assert len(plain) == 219
    assert _digest(plain) == PLAIN_SHA256


def test_the_wire_chunks_with_an_excluded_range_are_byte_identical_to_the_pre_refactor_bake(kralupy):
    aln = kralupy.alignment
    excluded = bake_track_mesh(aln, excluded=[(aln.station_start + 1000.0, aln.station_start + 1100.0)])
    assert len(excluded) == 219
    assert _digest(excluded) == EXCLUDED_SHA256
