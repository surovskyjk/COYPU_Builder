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
    "design.draw_radius": "PI {pi}: a radius of {radius:.0f} m does not fit; {fits:.0f} m does",
    "design.draw_no_radius": "PI {pi}: no curve fits here, so move the point",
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
    # the signs rule (T-287)
    "rule.sign_outside": (
        "the sign would stand at {station:.3f} m, off its track '{design}', which runs from {start:.3f} m to "
        "{end:.3f} m"
    ),
    "rule.sign_text": (
        "the text '{text}' is longer than the {characters} characters the parameter '{parameter}' takes"
    ),
    "rule.sign_no_name": "the platform on '{design}' at {station:.3f} m has no name to write on its boards",
    "rule.sign_no_speed": (
        "the design '{design}' has no line speed, and the active rule pack has no speed band to take one from"
    ),
    "rule.sign_parameter": "what the role '{role}' places has no text parameter '{parameter}'",
    # the free space beside a track (T-304)
    "rule.other_side": (
        "the rule's side of '{design}' lies too close to the next track at {station:.3f} m, so the object "
        "stands on the other side"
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
    # a point's targets (T-260)
    "section.target_side": (
        "a point of '{component}' looks for its target on the {side}, but the component is on the {held} only"
    ),
    "section.target_bounds": (
        "a point of '{component}' has a target minimum of {low:g} m above its maximum of {high:g} m"
    ),
    # a fill's break and the station variables (T-262)
    "section.fill_break_pair": (
        "the {side} fill rule gives only one of break_height and lower_slope: give both, or neither"
    ),
    "section.fill_break_berms": (
        "the {side} fill rule has both a break (break_height) and berms (berm_every_m): give one of them"
    ),
    "section.station_name": (
        "'{name}' is a station variable, which the expressions read at each station: a parameter cannot "
        "take its name"
    ),
    "section.track_type": "the parameter '{name}' takes one of these names: {options}",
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
    "track.spacing_not_positive": "the track spacing must be above 0 m, got {spacing_m}",
    "track.section_point_missing": "the section holds {held} points of code '{code}'",
    # T-235 B: the camera paths' spec and their bake (ADR 0025 §4)
    "camera_path.not_number": "the camera path's '{name}' is not a finite number within 1e8",
    "camera_path.not_text": "the camera path's '{name}' is not a non-empty text",
    "camera_path.not_vector": "the camera path's '{name}' is not a list of three numbers",
    "camera_path.not_record": "the camera path's '{name}' is not a record",
    "camera_path.not_list": "the camera path's '{name}' is not a list",
    "camera_path.not_flag": "the camera path's '{name}' is not true or false",
    "camera_path.bad_name": "a camera path's name is 1 to {limit} characters with no control character",
    "camera_path.bad_kind": (
        "'{kind}' is not a kind of camera path: a path has key frames, goes along a track or follows a run"
    ),
    "camera_path.bad_view": "'{view}' is not a follow-run view: cab or chase",
    "camera_path.fov_range": "the camera path's '{name}' is not a field of view from {low:g}° to {high:g}°",
    "camera_path.keyframe_count": "a camera path holds {low} to {high} keyframes, not {count}",
    "camera_path.first_time": "the first keyframe is at {t:g} s; it must be at 0 s",
    "camera_path.time_order": (
        "keyframe {index} at {t:g} s is not after the keyframe before it at {previous:g} s"
    ),
    "camera_path.empty_range": "the camera path starts and ends at station {s:.3f} m; give two stations",
    "camera_path.not_positive": "the camera path's '{name}' is {value:g}; it must be above 0",
    "camera_path.negative_time": "the run's time {t:g} s is before the run starts",
    "camera_path.empty_time_range": (
        "the run's time from {t_from:g} s to {t_to:g} s is empty; give a later end"
    ),
    "camera_path.station_outside": (
        "the station {station:.3f} m is outside the alignment, which runs from {start:.3f} m to {end:.3f} m"
    ),
    "camera_path.bad_fps": "{fps} is not a frame rate a camera path is baked at: {choices}",
    "camera_path.too_many_frames": (
        "the camera path has {count} frames at {fps} frames per second, more than {limit}; shorten it"
    ),
    # T-295: the service plans' spec
    "run_plan.not_record": "the service plan's '{name}' is missing or is not what it should be",
    "run_plan.not_number": "the service plan's '{name}' is not a finite number",
    "run_plan.out_of_range": "the service plan's '{name}' is {value:g}, outside {low:g} to {high:g}",
    "run_plan.bad_line": (
        "the service plan's '{name}' is one line of at most {limit} characters with no control character"
    ),
    "run_plan.no_name": "a service plan needs a name",
    "run_plan.bad_services": "a service plan holds 1 to {limit} services",
    "run_plan.bad_trains": "a service runs at least one train, and a plan at most {limit} in all",
    "run_plan.no_repeat": "a service of several trains needs the seconds between them",
    "run_plan.bad_colour": "a service's colour is written #rrggbb",
    # T-311: the timetables' model, then what their check finds
    "timetable.not_record": "the timetable's '{name}' is missing or is not what it should be",
    "timetable.not_number": "the timetable's '{name}' is not a finite number",
    "timetable.out_of_range": "the timetable's '{name}' is {value:g}, outside {low:g} to {high:g}",
    "timetable.bad_count": "the timetable has {count} of '{name}'; it holds {low} to {high}",
    "timetable.bad_line": (
        "the timetable's '{name}' is one line of at most {limit} characters with no control character"
    ),
    "timetable.bad_code": "a day type's code has 1 to {limit} characters, with no space, comma or bar",
    "timetable.bad_mode": "'{mode}' is not a mode; the modes are {modes}",
    "timetable.bad_colour": "a line's colour is written #rrggbb",
    "timetable.bad_trip_number": "a trip's number is a whole number from 0 to {limit}",
    "timetable.bad_direction": "trip {number} runs in a direction its line does not have",
    "timetable.bad_times": "trip {number} has {count} times, but its direction has {stops} stops",
    "timetable.trip_too_short": "trip {number} stops at fewer than two stops",
    "timetable.trip_without_line": "trip {number} belongs to a line the timetable does not hold",
    "timetable.unknown_day_type": "the timetable has no day type '{code}'",
    "timetable.unknown_trip": "duty {number} holds the trip {id}, which the timetable does not hold",
    "timetable.twice": "'{value}' is there twice as a {name}",
    "timetable.bad_headway": "trips follow each other after {low} seconds or more",
    "timetable.last_before_first": "the last departure is before the first one",
    "timetable.bad_numbers": "the trips' numbers leave the range from 0 to {limit}, or do not differ",
    "timetable.arrival_after_departure": "trip {number} departs from {stop} before it arrives there",
    "timetable.time_goes_back": "trip {number} arrives at {stop} before it leaves the stop before",
    "timetable.faster_than_run": "trip {number} is {seconds:g} s faster to {stop} than its run was computed",
    "timetable.number_twice": "line {line} has two trips with the number {number} on day type {day_type}",
    "timetable.trip_other_day": "duty {duty} holds trip {number}, which does not run on day type {day_type}",
    "timetable.duty_overlap": (
        "duty {duty}: trip {after} departs {seconds:g} s before trip {before} has arrived"
    ),
    "timetable.duty_does_not_join": (
        "duty {duty}: trip {before} ends at {end}, but trip {after} starts at {start}"
    ),
    "timetable.layover_short": (
        "duty {duty}: {seconds:g} s at {stop} between trips {before} and {after}, less than {least:g} s"
    ),
    "timetable.depot_out_late": "duty {duty} leaves the depot after its first trip departs",
    "timetable.depot_in_early": "duty {duty} is back in the depot before its last trip arrives",
    "timetable.no_duties": "day type {day_type} has {count} trips and no duty",
    "timetable.trip_in_two_duties": "trip {number} is in duty {first} and in duty {second}",
    "timetable.trip_without_duty": "trip {number} is in no duty on day type {day_type}",
    "timetable.vehicles_close": (
        "{stop}: the vehicle of trip {after} comes {seconds:g} s after the one of trip {before} has left;"
        " the gap asked is {least:g} s"
    ),
    # T-275: the place labels' spec
    "place_label.not_record": "the label's '{name}' is missing or is not what it should be",
    "place_label.not_number": "the label's '{name}' is not a finite number within 1e8",
    "place_label.no_text": "a label needs a text",
    "place_label.bad_line": (
        "the label's '{name}' is one line of at most {limit} characters with no control character"
    ),
    "place_label.bad_anchor": "a label stands at a 'world' place or on a design ('lrs')",
    "place_label.bad_height_ref": "'{value}' is not a height reference of a label: absolute or ground",
    "place_label.bad_category": "'{category}' is not a label category: {choices}",
    "place_label.bad_importance": "a label's importance is 1, 2 or 3",
    "place_label.bad_height": "a label stands 0 to {limit:g} m above its place",
    "place_label.bad_colour": "a label's colour is written #rrggbb",
    # T-256: heading kinks between imported elements, and a design's tolerance of derivation (ADR 0015 §7)
    "alignment.heading_kink": (
        "the alignment has {count} heading kink(s) above {threshold_deg:g}° between its elements, at {kinks}"
    ),
    "alignment.heading_kink_item": "{station:.3f} m ({angle_deg:.3f}°)",
    "alignment.heading_kink_more": "and {more} more",
    "design.derive_kinks": (
        "the alignment has {count} heading kink(s) above {threshold_deg:g}° between its elements, the first "
        "of {angle_deg:.3f}° at {station:.3f} m: a PI design has no kinks, so it cannot be derived; the "
        "import is kept as it is"
    ),
    "design.derive_tolerance_note": (
        "derived within a position tolerance of {tolerance_mm:g} mm, above the default of {default_mm:g} mm"
    ),
    # T-264: a gauge written into a rule pack (`rules/gauges.py`)
    "gauge.bad_name": (
        "'{name}' is not a gauge name: lower-case letters, digits and underscores, starting with a letter, "
        "at most 40"
    ),
    "gauge.name_taken": "the rule pack '{pack}' holds a gauge named '{name}' already: choose another name",
    "gauge.pack_full": "the rule pack '{pack}' holds {limit} gauges, as many as a pack may hold",
    "gauge.pack_edit": "the rule pack cannot take the gauge: {reason}",
    # T-283: a drawn line read as a design (`alignment/from_line.py`)
    "from_line.too_short": "the line has fewer than two different points, so it cannot be a design",
    "from_line.too_many_vertices": (
        "the line has {count} vertices, more than the limit of {limit}: simplify it in the drawing"
    ),
    # T-266: a value's source (`sources.py`, ADR 0030)
    "sources.unknown_key": "the sources entry '{name}' names no value this file defines",
    # T-278: a material definition and its images (`materials/`)
    "material.not_a_material": "a material declares schema {schema}, not coypu/material/1",
    "material.reference": (
        "'{reference}' names no image of the project: a material names an image as texture: and its SHA-256"
    ),
    "material.image_type": "{name} is not a PNG or a JPEG image",
    "material.image_too_large": "{name} is larger than {limit} MB",
    "material.image_side": "{name} is {width} x {height} pixels; an image may have at most {limit} a side",
    "material.image_broken": "{name} cannot be read as an image: {reason}",
    # T-282: cable routes and cables
    "cable.definition": "{source}:{line}:{column}: {detail}",
    "cable.parameter": "'{name}' cannot be {value} for a {form}",
    "cable.parameter_missing": "a {form} needs the parameter '{name}'",
    "cable.parameter_unknown": "a {form} has no parameter '{name}'",
    "cable.parts_too_large": "the parts of the {form} do not fit in it: make it wider or deeper",
    "cable.missing_end": "the cable '{cable}' has no {end} end: connect it to a cabinet or an object",
    "cable.shallow": "the cover of the {form} is {value:.2f} m, below the limit of {limit:.2f} m",
    "cable.too_close": (
        "the cables '{cable}' and '{other}' run {value:.2f} m apart, below the limit of {limit:.2f} m"
    ),
    "cable.near_track": "the {form} runs {value:.2f} m from a track's axis, below the limit of {limit:.2f} m",
    "cable.near_foundation": (
        "the {form} passes {value:.2f} m from the foundation of '{object}', below the limit of {limit:.2f} m"
    ),
    "cable.across_structure": "the {form} runs through the {kind} '{structure}'",
    "cable.missing_track": "piece {piece} of the route has lost its track or its stations",
}
