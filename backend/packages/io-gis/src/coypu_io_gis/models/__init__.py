"""Context model readers (T-226, ADR 0024 §11): another party's IFC model as context, one object per product.

`register_model_readers()` puts them on the reader registry of `io/sources`; it is idempotent, and the server
calls it at start-up. Importing this package imports no ifcopenshell: the reader imports it when it is used.
"""

from __future__ import annotations


def register_model_readers() -> None:
    """Register the built-in model readers that are not registered yet."""
    from coypu_io_gis.models.ifc_reader import IfcReader
    from coypu_io_gis.sources import registry

    known = {reader.format_id for reader in registry.readers()}
    for reader in (IfcReader(),):
        if reader.format_id not in known:
            registry.register_reader(reader)
