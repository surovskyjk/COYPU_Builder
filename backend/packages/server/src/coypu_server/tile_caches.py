"""The display tiles of a source in this computer's cache (T-314, T-319), whichever kind it is."""

from __future__ import annotations

from coypu_io_gis.pointcloud import store as cloud_store
from coypu_io_gis.realitymesh import store as mesh_store
from coypu_model.pointclouds import PointCloud
from coypu_model.realitymesh import RealityMesh
from coypu_server.session import SourceEntry


def drop_tiles(entry: SourceEntry) -> bool:
    """Blocking: deletes the display tiles of the source, so its next read makes them again. False for a
    source that has none."""
    found = False
    for payload in entry.payloads.values():
        if isinstance(payload, PointCloud):
            cloud_store.CACHE.drop(payload.key)
        elif isinstance(payload, RealityMesh):
            mesh_store.CACHE.drop(payload.key)
        else:
            continue
        found = True
    return found
