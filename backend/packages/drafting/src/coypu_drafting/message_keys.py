"""The keyed sentences of coypu_drafting (ADR 0019): the refusals of the sheet and style files, and the issues
a composition reports. Each key is a stable dotted name and its template holds the English; `{name}` fields
are the named arguments, with raw values (a template formats its own number).
"""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "sheet.schema": "{detail}",
    "sheet.paper": "the paper is not an A size or a size between 50 and 5000 mm: {detail}",
    "sheet.cell_outside": "the title block cell {cell} lies outside the frame",
    "sheet.field_unknown": "the title block names the field {field}, which the fields do not declare",
    "sheet.overlap": "the title block cells {first} and {second} overlap",
    "drawing_style.schema": "{detail}",
    "drawing_style.pen_unknown": "the pen {pen} is not declared in pens",
    "drawing_style.linetype_unknown": "the line type {linetype} is not declared in linetypes",
    "drawing_style.label_key": "the label key {label} is not a key of this drawing language",
    "drawing_style.label_field": "the label {label} may not use the field {field}",
    "drafting.linetype_dashes": "linetype {name!r} needs non-zero dash lengths",
    "drafting.pen_width": "pen {name!r} has width {width} mm, outside (0, 10]",
    "drafting.pen_colour": "pen {name!r} colour {colour!r} is not #rrggbb",
    "drafting.layer_name": "layer name {name!r} must match [a-z0-9_.-]{{1,64}}",
    "drafting.text_role_height": (
        "the text role {name!r} needs a least height above 0 mm and not above its own height"
    ),
    "drafting.text_role_face": "text role {name!r} has face {face!r}",
    "drafting.hatch_spacing": "hatch {name!r} needs a positive spacing",
    "drafting.fill_pattern_missing": "a hatch fill needs its pattern",
    "drafting.fill_pattern_unexpected": "a solid fill takes no pattern",
    "drafting.path_points": "points are an (n, 2) array",
    "drafting.text_justify": "justify {justify!r} is not one of {allowed}",
    "drafting.text_face": "face {face!r} is not one of {allowed}",
    "drafting.text_height": "a text needs a positive cap height",
    "drafting.viewport_frame": "viewport {viewport_id!r} has an empty frame",
    "drafting.scale_denominator": "a scale is 1:N with N >= 1",
    "drafting.viewport_kind": "viewport kind {kind!r} is not one of {allowed}",
    "drafting.face_metrics": "a face needs a positive units per em and a positive cap height",
    "drafting.face_descender": "the descender is zero or negative",
    "drafting.field_number": "a {kind} field takes a number, not {value!r}",
    "drafting.model_item_type": "a model item is a path or an image, not {type_name}",
    "drafting.digest_type": "cannot encode {type_name} in a digest",
    "drawing_style.date_format": (
        "the date format may not use the directive {directive}: only %Y, %y, %m, %d and %% are allowed"
    ),
    "drawing_style.status_missing": "the status {status} has no entry in statuses",
    "drawing_style.role_unknown": "the text role {role} is not declared in the drawing style",
    "drawing_style.layer_unknown": "the layer {layer} that the drawing needs is not declared in layers",
    "drawing.text_cut": "the text of {field} is cut to fit",
    "drawing.glyph_missing": "the character with code point {codepoint} is not in the font",
    "drawing.revisions_dropped": "{count} older revision rows are not shown",
    "drawing.view_unavailable": "no composer is registered for the viewport kind {kind}",
    "drawing.viewport_overflow": (
        "the view does not fit its viewport at this scale; it is drawn at {fits_to:g} m"
    ),
    "drawing.context_unknown": (
        "the context kind {kind} is not one of buildings, vegetation or water; it is not drawn"
    ),
    "drawing.layer_missing": "the layer {layer} is not declared in the style; its items are not drawn",
    "drawing.plan_symbol_unknown": (
        "the plan symbol {symbol} is not one of the style symbols; the object is drawn without it"
    ),
    "drawing.contours_coarsened": (
        "the contours are drawn on a {step_m:g} m grid: the finer grid has too many nodes"
    ),
    "drawing.basemap_capped": "the base map is drawn at {px} pixels a side, the most it takes",
    "drawing.basemap_options": (
        "the viewport's option {option} cannot be used as it is written; the nearest value is used"
    ),
    "drawing.basemap_unavailable": "no held imagery covers the plan, so there is no base map",
    "drawing.target_missing": "viewport '{viewport}' names the design '{id}' the variant lacks",
    "drawing.legend_full": "{count} legend entries do not fit in the legend frame",
    "drawing.pen_unknown": "the frame pen {pen} is not declared in the style; the layer's pen is used",
    "drawing.role_unknown": "the text role {role} is not declared in the style; the field role is used",
    "drawing.object_label_field": (
        "the label of object {object} names {field}, which is not its name, its item or one of its parameters"
    ),
    "drawing.label_override_overlaps": (
        "the label '{text}' placed by hand in viewport '{viewport}' overlaps another label or an item of the"
        " sheet; it is drawn where it was placed"
    ),
    "drawing.label_crosses_mark": (
        "the label '{text}' in viewport '{viewport}' crosses a cloud, a callout or a note of the sheet: there"
        " is no free place for it"
    ),
    "drawing.dimension_anchor_lost": (
        "dimension {dimension} names a track that is gone or a station outside it; it is not drawn"
    ),
    "drawing.dimension_unmeasurable": (
        "dimension {dimension} cannot be measured: its kind needs more anchors, a track or a curve"
    ),
    # the cross-section view (T-218 A)
    "drawing.sections_overflow": (
        "{count} sections from station {first_station:g} m do not fit the viewport; they go on the next sheet"
    ),
    "drawing.sections_unavailable": "the design {name} has no sections to draw: assign its sections first",
    "drawing.section_missing": "no section is assigned at station {station:g} m; it is not drawn",
    # the detail view, its callouts and the schematic (T-218 B)
    "drawing.detail_target": (
        "a {base} detail needs a world box (plan) or one station (cross-section); its target does not fit"
    ),
    "drawing.detail_base_unknown": (
        "the detail base {base} is not a plan or a cross-section; it is drawn as a plan"
    ),
    "drawing.callout_unavailable": (
        "detail {label} cannot be called out on a {kind} viewport; only a plan's frame takes callouts"
    ),
    "drawing.callout_outside": (
        "the callout of detail {label} lies outside its parent viewport; it is not drawn"
    ),
    "drawing.schematic_unavailable": "there is no network of the mode {mode} to draw as a schematic",
    "drawing.schematic_reference_unknown": (
        "the schematic's reference {id} is not a track of its network; the longest track is used"
    ),
    "drawing.schematic_crowded": (
        "the schematic's nodes do not fit {min_gap_mm:g} mm apart; they are drawn {gap_mm:g} mm apart"
    ),
    # the wiring scheme (T-282)
    "drawing.wiring_empty": "the variant has no cable to draw in the wiring scheme",
    "drawing.wiring_crowded": (
        "the wiring scheme needs {needed_w:.0f} × {needed_h:.0f} mm; its viewport is {width:.0f} × "
        "{height:.0f} mm, so it is drawn closer together"
    ),
    "drawing.wiring_cut": "a chain of the wiring scheme is too long; the rest of it is not drawn",
    # T-217: the profile view.
    "drawing.profile_target": (
        "the profile viewport needs a station range on a design the variant holds; nothing is drawn"
    ),
    "drawing.profile_overflow": (
        "heights up to {height:.2f} m lie above the profile's top at {top:.2f} m; they are drawn beyond it"
    ),
    "drawing.profile_bands_dropped": (
        "the band rows need {needed:.1f} mm of the {available:.1f} mm frame; they are left out"
    ),
    # T-220: the drawing set file and its plan.
    "drawing_set.schema": "{detail}",
    "drawing_set.kind": "the sheet series kind {kind} is not one of {allowed}",
    "drawing_set.member_missing": "a {kind} series needs its member {member}",
    "drawing_set.member_unknown": "a {kind} series has no member {member}",
    "drawing_set.member_value": "the member {member} of a {kind} series is not valid: {detail}",
    "drawing_set.title_field": (
        "the title of a {kind} series names the field {field}, which a title cannot use"
    ),
    "drawing_set.reference_unknown": (
        "the template or style {ref} is neither built in nor held by the project"
    ),
    "drawing_set.alignment_unknown": "the alignment {id} is not a track of the variant",
    "drawing_set.range_empty": (
        "the range {s_from:g} to {s_to:g} m holds no part of the alignment's {start:g} to {end:g} m"
    ),
    "drawing.set_too_large": "the set would have more than {limit} sheets: draw a shorter range",
    "drawing.strip_too_small": (
        "at station {station:g} m not even 1 m of the track fits a plan sheet at 1:{scale}; the strip is cut"
    ),
    "drawing.detail_too_large": (
        "detail {label} is larger than its sheet at 1:{scale}; it is cut to the sheet around its centre"
    ),
    # T-258: drawing standards, notes, the legend and hatches.
    "drawing_style.pen_width_snapped": (
        "the pen {pen} is {width:g} mm wide, off the standard series of widths; it is drawn {used:g} mm wide"
    ),
    "drawing_style.hatch_unknown": "the drawing style names the hatch {hatch}, which it does not declare",
    "drawing.notes_overflow": "{lines} lines of the notes do not fit their viewport and are not shown",
    "drawing.notes_no_slot": "the template {template} has no place for notes, so its sheets have no notes",
    "drawing.notes_too_long": "the notes hold {chars} characters, more than {limit}; the rest is not shown",
    "drawing.titleblock_missing": (
        "the title block's field {label} ({field}) has no value on this sheet ({set})"
    ),
    "drawing.text_too_long": "the text of {field} does not fit even at 1.8 mm and is not shown",
    "drawing.scale_not_preferred": (
        "the scale 1:{scale} is not a preferred scale: 1, 2 or 5 times a power of ten"
    ),
    # T-263: sheets after P4-9.
    "drawing.detail_rescaled": (
        "detail {label} does not fit its sheet at 1:{wanted}, so it is drawn at 1:{scale}, the next "
        "preferred scale at which it fits"
    ),
    # T-284: tables, the key plan and the marks.
    "drawing.table_source": "a table has no source {source}; choose what it lists",
    "drawing.table_column": "the table of {source} has no column {column}",
    "drawing.table_target": (
        "the table needs a station range on a track the variant holds; nothing is listed"
    ),
    "drawing.table_empty": "the table of {source} has no rows: the project holds nothing to list there",
    "drawing.table_overflow": "{rows} of the table's {count} rows do not fit its viewport and are left out",
    "drawing.table_cut": "{count} texts of the table are cut to fit their columns: widen the viewport",
    "drawing.key_plan_empty": "the key plan has no track and no plan sheet to draw",
    "drawing.key_plan_no_plans": "the set has no plan sheet, so the key plan shows its tracks alone",
    "drawing.mark_revision": "a cloud names revision {revision}, which the sheet's revisions do not hold",
    "drawing.callout_target_missing": "the callout {label} names a sheet or viewport the set does not hold",
    # T-268: a set's count of the sheets that lack a title block field, in the export.
    "drawing.titleblock_missing_set": (
        "the title block's field {label} ({field}) has no value on {sheets} of the set's sheets ({set})"
    ),
}
