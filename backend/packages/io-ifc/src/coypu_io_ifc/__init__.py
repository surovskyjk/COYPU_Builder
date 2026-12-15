"""IFC 4.3 export (ADR 0024, T-222): the GlobalIds, the coordinates, the spatial skeleton, the mapping table,
the
common property sets, the export and the validation. `ifcopenshell` is imported lazily, inside the functions
that
need it (ADR 0012); `guid`, `axes`, `mapping`, `errors` and `schema_table` import without it."""
