"""Vector readers for context features (ADR 0009, T-150): GeoJSON, GeoPackage, Shapefile and OSM XML.

`register_vector_readers()` puts them on the reader registry of `io/sources`; it is idempotent, and the server
calls it at start-up. Importing this package imports neither shapely nor pyproj's heavy parts: each reader
imports what it needs when it is used.
"""

from __future__ import annotations


def register_vector_readers() -> None:
    """Register the built-in vector readers that are not registered yet."""
    from coypu_io_gis.providers.cuzk_parcels import CuzkParcelsReader
    from coypu_io_gis.sources import registry
    from coypu_io_gis.vector.citygml import CityGmlReader
    from coypu_io_gis.vector.cityjson import CityJsonReader
    from coypu_io_gis.vector.dxf import DxfReader
    from coypu_io_gis.vector.geojson import GeoJsonReader
    from coypu_io_gis.vector.geopackage import GeoPackageReader
    from coypu_io_gis.vector.inspire_bu import InspireBuReader
    from coypu_io_gis.vector.osm_xml import OsmXmlReader
    from coypu_io_gis.vector.shapefile import ShapefileReader

    known = {reader.format_id for reader in registry.readers()}
    readers = (
        GeoJsonReader(),
        GeoPackageReader(),
        ShapefileReader(),
        OsmXmlReader(),
        CityJsonReader(),
        CityGmlReader(),
        InspireBuReader(),
        DxfReader(),
        CuzkParcelsReader(),  # T-259: the parcels a `cuzk-parcels-wfs` fetch keeps
    )
    for reader in readers:
        if reader.format_id not in known:
            registry.register_reader(reader)
