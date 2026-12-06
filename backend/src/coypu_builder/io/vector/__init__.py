"""Vector readers for context features (ADR 0009, T-150): GeoJSON and GeoPackage.

`register_vector_readers()` puts them on the reader registry of `io/sources`; it is idempotent, and the server
calls it at start-up. Importing this package imports neither shapely nor pyproj's heavy parts: each reader
imports what it needs when it is used.
"""

from __future__ import annotations

from coypu_builder.io.sources import registry


def register_vector_readers() -> None:
    """Register the built-in vector readers that are not registered yet."""
    from coypu_builder.io.vector.geojson import GeoJsonReader
    from coypu_builder.io.vector.geopackage import GeoPackageReader

    known = {reader.format_id for reader in registry.readers()}
    for reader in (GeoJsonReader(), GeoPackageReader()):
        if reader.format_id not in known:
            registry.register_reader(reader)
