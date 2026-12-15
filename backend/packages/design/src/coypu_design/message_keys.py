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
}
