"""The keyed sentences of io-ifc (ADR 0019, T-222). Each key is a stable dotted name, its template holds the
English, and its `{name}` fields are the named arguments. A key is never reused for another meaning."""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "ifc.unavailable": (
        "IFC import and export need the optional ifcopenshell, which is not installed: "
        "run uv sync --extra ifc"
    ),
    "ifc.no_crs": (
        "the project has no coordinate reference system; an IFC file needs one for its georeferencing"
    ),
    "ifc.path_not_absolute": "the output path {path} is not absolute",
    "ifc.path_suffix": "the output file {path} must end in .ifc",
    "ifc.overwrite_refused": "{path} exists; set overwrite to replace it",
    "ifc.cannot_write": "cannot write {path}: {reason}",
    "ifc.cannot_read": "cannot read {path}: {reason}",
    "ifc.unknown_entity": "no entity has the id {id}",
    "ifc.unknown_variant": "no variant has the id {id}",
    "ifc.bad_id": "'{id}' is not an entity id",
    "ifc.unmapped": "{count} {kind} entities have no IFC mapping and are not exported",
    "ifc.deferred": "{count} {kind} entities are not written by this export",
    "ifc.not_product": "{ifc_class} is not a product class of IFC 4.3",
    "ifc.unknown_class": "{ifc_class} is not a class of IFC 4.3",
    "ifc.unknown_type": "{predefined_type} is not a predefined type of {ifc_class}",
    "ifc.bad_option": "the option {option} cannot be {value}",
    "ifc.value_type": "a property value is {value_type}, not text, a number or a boolean",
    "ifc.value_not_finite": "a property number is not finite",
    "ifc.no_facility": "no facility of class {ifc_class} holds the design {design_id}",
    "ifc.table_schema": "the product table is for {found}, not {expected}",
    "ifc.bad_global_id_length": "a GlobalId has 22 characters, got {count}",
    "ifc.bad_global_id": "'{text}' is not a GlobalId",
    "ifc.type_without_class": "a predefined type needs a class: give ifc_class with predefined_type",
    "ifc.schema": "{message}",
    "ifc.not_contained": "{name} is neither contained in nor aggregated by the spatial structure",
    "ifc.contained_twice": "{name} is contained or aggregated {count} times, not once",
    "ifc.duplicate_global_id": "the GlobalId {global_id} belongs to {count} objects",
    "ifc.property_type": "{set}.{property} holds a {actual} where its template takes {expected}",
    "ifc.reserved_prefix": "the property set {set} uses a reserved prefix, Pset_ or Qto_",
    "ifc.unknown_kernel_segment": (
        "the alignment has a segment of kind {kind}, which the IFC export does not write"
    ),
    "ifc.unknown_segment_type": "the horizontal segment type {predefined} is not an IFC horizontal type",
    "ifc.no_axis_context": "the IFC file has no Axis subcontext for the alignment",
    "ifc.alignment_gap": (
        "{name}: the {layout} segment {index} does not meet the next one, {distance} m apart"
    ),
    "ifc.alignment_kink": "{name}: the {layout} segment {index} turns against the next one by {angle} rad",
    "ifc.alignment_final_segment": "{name}: the {layout} layout does not end with a zero-length segment",
    "ifc.alignment_unreferenced": "{name} is not {what}",
    "ifc.alignment_geometry": (
        "{name}: horizontal segment {index} does not start where its curve segment does"
    ),
    "ifc.no_body_context": "the file has no Body subcontext for the terrain",
    "ifc.no_terrain": "the project has no terrain, so the export writes none",
    "ifc.schedule_order": (
        "{name}: the nesting order of the stage tasks and their finish-to-start sequence disagree"
    ),
    "ifc.task_dates": "{name}: the task finishes before it starts",
    "ifc.task_foreign_element": (
        "{name}: an assignment names the product {global_id}, which is not in the file's spatial structure"
    ),
    "ifc.unreadable": "{name} is not an IFC file that ifcopenshell can read",
    "ifc.file_too_large": "{name} is {size} bytes, more than the limit of {limit} bytes for an IFC file",
    "ifc.insertion_required": (
        "the IFC model has no map conversion: give an insertion point and a rotation to place it"
    ),
    "ifc.source_too_large": (
        "the IFC model has more than {limit} triangles, the most a context source may hold"
    ),
    "ifc.product_too_large": (
        "{count} products of the IFC model have more than {limit} triangles each and were skipped"
    ),
    "ifc.no_map_conversion": (
        "the IFC model has no map conversion: it needs an insertion point and a rotation, and a CRS"
    ),
    "ifc.ifc2x3_best_effort": "the IFC model is IFC 2X3, which is read on a best-effort basis",
    "ifc.child_reply": "the IFC reader's answer for {name} is malformed",
    "ifc.no_ground_host": "the cut {product} has no existing ground to void",
    "ifc.report_malformed": "the IFC export's report is malformed",
    "ifc.snapshot_not_a_snapshot": "the snapshot file is not a snapshot",
    "ifc.snapshot_truncated": "the snapshot file is truncated",
    "ifc.snapshot_missing_object": "the snapshot file refers to a missing object",
}
