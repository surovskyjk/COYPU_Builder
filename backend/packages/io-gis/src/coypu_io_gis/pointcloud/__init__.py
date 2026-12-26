"""Point clouds (T-314, ADR 0032): laser scans and photogrammetric points, shown as they are.

`readers` puts LAS, LAZ and text files behind the source framework, `octree` cuts the points into display
tiles, `build` does it in a child process, `store` keeps the tiles in this computer's cache, and `query` finds
the points near a section or under the pointer. `docs/data-contracts/point-clouds.md` is the contract.
"""

from __future__ import annotations

from collections.abc import Callable


def register_pointcloud_readers(report: Callable[[str, int, int | None], None] | None = None) -> None:
    """Register the point-cloud readers that are not registered yet. `report` hears of a build's progress."""
    from coypu_io_gis.pointcloud.readers import LasCloudReader, TextCloudReader
    from coypu_io_gis.sources import registry
    from coypu_io_gis.tile_cache import set_progress

    if report is not None:
        set_progress(report)
    known = {reader.format_id for reader in registry.readers()}
    for reader in (LasCloudReader(), TextCloudReader()):
        if reader.format_id not in known:
            registry.register_reader(reader)
