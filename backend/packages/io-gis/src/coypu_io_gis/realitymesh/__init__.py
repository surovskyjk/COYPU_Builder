"""Photogrammetric meshes as sources (T-319, ADR 0032): the textured triangles a scan program writes, shown as
they are.

`readers` puts `.obj` and `.glb` files behind the source framework, `placing` finds where a mesh lies, `tiles`
cuts it into display tiles with coarse levels, `atlas` makes the tiles' pictures, `build` does it in a child
process, `store` keeps the tiles in this computer's cache, and `query` finds the surface under the pointer.
`docs/data-contracts/reality-meshes.md` is the contract.
"""

from __future__ import annotations


def register_reality_mesh_readers() -> None:
    """Register the readers of meshes that are not registered yet."""
    from coypu_io_gis.realitymesh.readers import GlbMeshReader, ObjMeshReader
    from coypu_io_gis.sources import registry

    known = {reader.format_id for reader in registry.readers()}
    for reader in (ObjMeshReader(), GlbMeshReader()):
        if reader.format_id not in known:
            registry.register_reader(reader)
