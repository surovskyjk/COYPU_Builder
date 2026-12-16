"""The keyed sentences of coypu_design (ADR 0019, T-184): the vertical design's station, curve and overlap
refusals.

Each key is a stable dotted name and its template holds the English of the sentence; `{name}` fields are the
named arguments, with raw values (a template formats its own number). The English of a key is byte-identical
to the sentence the code produced before it was keyed.
"""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "design.too_few_vpis": "a design needs a start VPI and an end VPI",
    "design.vpi_not_finite": "VPI {index} has a non-finite station or height",
    "design.vpi_not_after": "VPI {index} at station {station:.3f} m is not after VPI {previous}",
    "design.vpi_outside": "VPI {index} at station {station:.3f} m lies outside the alignment",
    "design.curve_ends_fixed": "the first and last VPI cannot carry a curve",
    "design.vpi_radius_not_positive": "VPI {index} has radius {radius:g} m, which is not a positive radius",
    "contours.step_not_positive": (
        "the contour interval {interval:g} m and the grid step {step:g} m must both be positive"
    ),
    "feature_lines.frames_shape": (
        "the section frames have shape {shape}; expected one row of four values per section "
        "({sections} sections)"
    ),
    "design.overlap_start": (
        "the vertical curve at VPI 1 runs {over:.1f} m past the start VPI "
        "(their half lengths total {half:.1f} m across a {span:.1f} m gap); "
        "reduce a radius or move the VPIs {over:.1f} m apart"
    ),
    "design.overlap_end": (
        "the vertical curve at VPI {index} runs {over:.1f} m past the end VPI "
        "(their half lengths total {half:.1f} m across a {span:.1f} m gap); "
        "reduce a radius or move the VPIs {over:.1f} m apart"
    ),
    "design.overlap_between": (
        "the vertical curves at VPI {index} and VPI {next} overlap by {over:.1f} m "
        "(their half lengths total {half:.1f} m across a {span:.1f} m gap); "
        "reduce a radius or move the VPIs {over:.1f} m apart"
    ),
    "design.parallel.extent_order": (
        "the extent from {station_from:.3f} m to {station_to:.3f} m must run forward and be at least 50 m "
        "long"
    ),
    "design.parallel.extent_outside": (
        "the {which} station {station:.3f} m of the extent lies outside the reference, which runs from "
        "{start:.3f} m to {stop:.3f} m"
    ),
    "design.parallel.extent_not_on_straight": (
        "the {which} station {station:.3f} m of the extent lies {reason}, not on a straight of the "
        "reference: "
        "the nearest straight runs from {start:.3f} m to {stop:.3f} m"
    ),
    # the WBS template and its match keys (T-210, ADR 0027 §6)
    "wbs.not_a_template": "a WBS template declares schema {schema}, not coypu/wbs/1",
    "wbs.duplicate_code": "the code '{code}' is already a node of this template",
    "wbs.code_outside_parent": "the code '{code}' does not start with its parent's code '{parent}' and a dot",
    "wbs.unknown_code": "the rule names the code '{code}', which is not a node of this template",
    "wbs.match_quantity": "a WBS rule cannot match a quantity: the 'quantity' key belongs to price items",
    "wbs.unknown_match_key": "'{name}' is not a match key",
    "wbs.match_value": "the match key '{name}' takes {expected}",
    # the section's areas and quantities (T-211 A, ADR 0027 §3)
    "section.area_points": (
        "the area '{area}' has {count} point(s): it needs at least three, and each point code must be one "
        "the section holds as often as the area names it (the code '{code}' is not)"
    ),
    "section.quantity_unit": (
        "the quantity '{name}' has the dimension {dimension}, which is not a length, area, volume, mass "
        "or count"
    ),
    "section.quantity_value": "the quantity '{name}' of '{section}' has no value: {reason}",
    # the quantity engine (T-211 A, ADR 0027 §1)
    "quantities.unknown_measure": "'{name}' is not a measure family of the quantity engine",
    "quantities.unknown_key": "'{name}' is not a grouping key",
    "quantities.key_depth": "only the WBS key takes a depth, of at least 1 (the key '{name}' does not)",
    "quantities.dimension": (
        "the quantity '{name}' of '{owner}' has the dimension {dimension}, which is not a length, area, "
        "volume, mass or count"
    ),
    "quantities.breakpoint": "a breakpoint must be a finite station on the track, not {station}",
    "quantities.variant_not_active": (
        "quantities are computed for the active variant, not '{variant}'; activate it first"
    ),
    "quantities.no_result": (
        "no quantities are held for the variant '{variant}'; activate it and compute its quantities first"
    ),
    # the price list, the estimate and the variant comparison (T-212, ADR 0027 §5 and §7)
    "pricelist.not_a_pricelist": "a price list declares schema {schema}, not coypu/pricelist/1",
    "pricelist.currency": "the currency '{currency}' is not three upper-case letters, such as EUR",
    "pricelist.price_not_string": (
        "the unit price of '{code}' is a number: write it as a decimal text in quotes, such as \"125.40\""
    ),
    "pricelist.price_value": (
        "the unit price of '{code}' is '{value}', which is not a decimal of at least zero, such as \"125.40\""
    ),
    "pricelist.percent_value": "the percent of '{code}' is '{value}', which is not a decimal, such as 15",
    "pricelist.duplicate_code": "the code '{code}' is used twice in this price list",
    "pricelist.match_quantity": "the match of '{code}' names no 'quantity': give the quantity code it prices",
    "pricelist.unit_dimension": (
        "the item '{code}' is priced per '{unit}', a unit of {unit_dimension}, but the quantity '{quantity}' "
        "it matches has the dimension {dimension}"
    ),
    "pricelist.unknown_item": (
        "the status rule for '{status}' names the item '{code}', which this price list does not hold"
    ),
    "quantities.compare_missing": (
        "no quantities are held for the variant '{variant}'; compute its quantities before comparing it"
    ),
    "track.spacing_not_positive": "spacing_m must be above 0, got {spacing_m}",
    "track.section_point_missing": "the section holds {held} points of code '{code}'",
}
