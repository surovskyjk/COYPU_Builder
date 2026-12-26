"""The sentences of the keys that a refusal or a warning carries beside its own English (ADR 0019, T-315).

Most keys have their English in a package's `message_keys` table, and the sentence is rendered from it. The
keys here are older: the code writes the English at the place that raises, often a longer one, and sends it
with the key. This table holds one plain template of each, so that `docs/protocol/messages.md` lists the key
and `client/locale/cs_messages.po` can translate it. A key whose sentence depends on the arguments it was
raised with has several templates, separated by " || ": a client takes the first whose arguments are there.
"""

from __future__ import annotations

from typing import Final

PASSED_ON: Final = frozenset({"kinematics.warning"})
"""The keys whose sentence is another program's: they are sent as they are and have no template."""

MESSAGES: Final[dict[str, str]] = {
    "placement.definition": (
        "the definition cannot be read (line {line}, column {column}) || the part name '{part}' is not "
        "valid: small letters, digits and _"
    ),
    "placement.too_large": "the definition is {bytes} bytes, over the cap of {limit}",
    "placement.wrong_kind": "a file of the kind {kind} was expected",
    "placement.expression": "the value at '{path}' cannot be evaluated",
    "placement.parameter": (
        "the parameter '{parameter}' of '{owner}' must be from {minimum} to {maximum}, not {value} || "
        "the part '{part}' passes '{owner}' a value of '{parameter}' that it does not take || the "
        "value of the parameter '{parameter}' of '{owner}' is not valid || the value of the parameter "
        "'{parameter}' is not valid"
    ),
    "placement.unknown_parameter": (
        "'{owner}' has no parameter '{parameter}' || there is no parameter '{parameter}'"
    ),
    "placement.primitive_size": "at '{path}', {field} cannot be {value}",
    "placement.primitive_segments": (
        "at '{path}', the number of segments must be a whole number up to {limit}, not {value}"
    ),
    "placement.profile": "the profile at '{path}' must be a simple closed polygon with an area",
    "placement.path": "the path at '{path}' has a step of no length, or turns back on itself",
    "placement.glyph": "the text at '{path}' has no letter shape for '{character}'",
    "placement.aspect": (
        "'{owner}' has no aspect '{aspect}'; it has {known} || the aspect '{aspect}' names the part "
        "'{part}', which does not exist || '{parameter}' is not a text parameter of the item"
    ),
    "placement.duplicate_part": "a part named '{part}' comes twice",
    "placement.unknown_point": (
        "the part '{part}' cannot attach to '{point}': it is not an attach point there || '{point}' is "
        "not an attach point"
    ),
    "placement.missing_part": "no {kind} is named '{ref}' || no part is named '{ref}'",
    "placement.cycle": "'{assembly}' contains itself through the part '{part}'",
    "placement.too_many_parts": "an assembly holds at most {limit} parts, not {count}",
    "placement.too_deep": "assemblies nest at most {limit} levels deep",
    "placement.too_many_instances": "an assembly flattens to at most {limit} items",
    "placement.spacing": "the spacing cannot be {value} m || a spacing table has 1 to {limit} rows",
    "placement.station_range": (
        "the stations must lie from {start:.3f} to {end:.3f} m, the first before the last || the "
        "station '{field}' must be a finite number"
    ),
    "placement.too_many_slots": "a generator makes at most {limit} objects",
    "placement.polygon": "the area must be a simple polygon of 3 to 10 000 points with an area",
    "placement.scatter": "the density and the least distance of a scatter must be numbers of at least 0",
    "placement.snap_step": "the snap step '{field}' must be a number of at least 0",
    "placement.height_ref": "'{value}' is not a height reference",
    "placement.no_track": "no track is within 20 m of the point",
    "placement.formation_not_available": "the track has no section with a formation there",
    "placement.ground_not_available": "no terrain covers the point",
    "placement.station_outside": "the station is no longer on its track",
    "placement.alignment_missing": (
        "no design '{alignment_id}' in the active variant || the design is not in the active variant"
    ),
    "placement.anchoring": (
        'the item placed for "{role}" does not stand on a track || the item is placed on a track, or '
        "in the world: the placement given is of the other kind"
    ),
    "placement.unknown_ref": "no item, assembly or rule is named '{ref}'",
    "placement.ambiguous_name": (
        "the project holds several definitions named '{name}': name one by its SHA-256"
    ),
    "placement.unknown_object": "no object '{id}' in the active variant",
    "placement.unknown_generator": "no generator '{id}' in the active variant",
    "placement.generator_kind": "the generator is of another kind",
    "placement.move": "the move is not valid",
    "placement.unknown_part": "the assembly has no part named '{part}'",
    "placement.part_in_use": "the part '{by}' attaches to '{part}': remove it first",
    "rule.definition": "the rule cannot be read (line {line}, column {column})",
    "rule.too_large": "the rule is {bytes} bytes, over the cap of {limit}",
    "rule.wrong_kind": "the text is not a layout rule",
    "rule.unknown_kind": "'{kind}' is not a rule kind",
    "rule.unit": "the value of '{parameter}' has the wrong unit",
    "rule.parameter": "the rule does not take this value of '{parameter}'",
    "rule.role": "the rule does not place '{role}', or it is not chosen what it places",
    "rule.unknown_limit": "'{limit}' is not a limit the rule can read",
    "rule.limit_missing": "the active rule pack of '{mode}' does not define '{name}', which the rule reads",
    "rule.limits_inconsistent": "the limits of the rule pack contradict each other at '{limit}'",
    "rule.not_available": "the rule kind '{kind}' is not available yet",
    "rule.range_too_short": "the range is {length} m long, shorter than the shortest span of {limit} m",
    "rule.span_below_min": (
        "at station {station:.3f} m the curve allows a span of {span} m, under the shortest span of "
        "{limit} m || the last spans before station {station:.3f} m cannot all be at least {limit} m"
    ),
    "rule.station_range": (
        "the range on '{design}' must lie from {start:.3f} to {end:.3f} m, its start before its end || "
        "the range on '{design}' must start before it ends"
    ),
    "rule.inputs": (
        "the inputs of '{design}' are not valid: name one range per track, and the tracks far enough "
        "apart || the side is 1 (left) or -1 (right), not {side} || a rule places at most {limit} "
        "objects || the rule's reference '{ref}' does not name the rule"
    ),
    "rule.mode": "the mode of '{design}' does not suit the rule || the rule does not serve the mode '{mode}'",
    "rule.no_intersection": (
        "the road '{road}' does not cross the rail '{rail}' within its range || the section line at "
        "{station:.3f} m on '{design}' does not meet the second track"
    ),
    "rule.signal_before_start": (
        "the signal would stand at {station:.3f} m, before the start of its track '{design}', which "
        "runs from {start:.3f} to {end:.3f} m"
    ),
    "rule.mast_moved": (
        "the support at {from:.3f} m on '{design}' stood in an object and was moved to {to:.3f} m"
    ),
    "rule.mast_blocked": (
        "the support at {station:.3f} m stands in an object, and no move within the span rule frees it"
    ),
    "rule.signal_type": "only a signals rule names a signal type",
    "rule.track_missing": "the design '{design}' is missing, or cannot be built",
    "rule.unknown_rule": "no layout rule is named '{ref}'",
    "rule.platform_missing": (
        "no platform placed by a rule stands on this side of '{design}' within the range"
    ),
    "rule.platform_too_narrow": "the platform is {width:.2f} m wide and the item needs {needed:.2f} m",
    "rule.furniture_blocked": (
        "the platform has no free place within {within:.1f} m of station {station:.1f} m"
    ),
    "rule.texts": "only a signs rule names its texts",
    "rule.refused": "the rule refused its inputs when it ran again",
    "rules.refused": "the rule pack is not valid",
    "structure.definition": "the structure family cannot be read (line {line}, column {column}): {detail}",
    "structure.not_text": "a structure family is text",
    "structure.parameter_missing": "a {kind} needs the parameter '{name}'",
    "structure.shape_missing": "a {kind} needs '{shape}'",
    "structure.unknown_parameter": "'{family}' has no parameter '{name}'",
    "structure.parameter": "'{name}' cannot be {value} || '{name}' must be a finite number",
    "structure.shape": (
        "'{shape}' does not reach far enough: a deck must reach below the formation, a tunnel above the rail"
    ),
    "structure.form": "a {kind} is not of the form '{form}'",
    "structure.low_cover": "the ground lies {cover_m:.2f} m above the crown; {needed_m:g} m is needed",
    "structure.no_ground": "there is no ground under a pier",
    "structure.no_corridor": "the structure needs the corridor: build the corridor",
    "structure.too_long": "the deck needs {spans} spans; the family allows {max_spans}",
    "structure.too_short": "the range must be longer than the two ends of the structure, {length} m",
    "structure.station_range": (
        "the range must lie on the track, from {start:.3f} to {end:.3f} m || the range must start "
        "before it ends ({s_from} m, {s_to} m)"
    ),
    "structure.family_missing": "give the structure's family",
    "structure.mode": "'{family}' does not serve the mode {mode}",
    "structure.change": "the change of the structure is not valid",
    "structure.station_outside": "the structure's range is no longer on its track",
    "structure.alignment_missing": "the structure's design was deleted",
    "structure.unknown_family": "no structure family '{ref}'",
    "structure.unknown_structure": "no structure '{id}' in the active variant",
    "structure.model_not_available": "placing a structure from an imported model is not available yet",
    "structure.no_track": "no design '{alignment_id}' in the active variant, or it cannot be built",
    "measure.no_track": "no track within 20 m gives that height: the pointer's height is kept",
    "measure.ground_not_available": "no terrain covers the point: the pointer's height is kept",
    "measure.formation_not_available": "the track has no formation there: the pointer's height is kept",
    "measure.bad_snap": "the snapping settings are not valid",
    "measure.bad_point": "give at least one point, with finite coordinates",
    "measure.too_many_points": "the measurement has too many points",
    "measure.unknown_design": "the design is not in the active variant",
    "model.path_outside": "the model names a file outside its own folder, '{uri}'",
    "model.malformed": (
        "the file is damaged at line {line} || the file is damaged, or is not a valid glTF, OBJ or IFC model"
    ),
    "model.truncated": "the file is shorter than it says it is: it may have been cut off",
    "model.too_many_triangles": "the model has more than {limit} triangles",
    "model.buffers_too_large": "the model's data are {size} bytes, more than the cap of {limit}",
    "model.hierarchy_too_deep": "the model's parts are nested more than {limit} levels deep",
    "model.accessor_range": "the model's data point past their own end, so the file is damaged",
    "model.index_range": "a triangle names vertex {index}, but the model has {count}",
    "model.extension_unsupported": (
        "the model needs the glTF extension {extension}, which the import does not read"
    ),
    "model.empty": "the model has no triangles to import",
    "model.too_many_materials": "the model has more than {limit} materials",
    "model.not_finite": (
        "line {line} of the model has a number that is not finite || the model holds a value that is "
        "not a number"
    ),
    "model.up_axis": "the up axis must be y or z, not '{up_axis}'",
    "model.unit": "the unit must be from {low} to {high} metres, not {unit}",
    "model.format": "the import reads glTF, GLB, OBJ and IFC files, not '{suffix}'",
    "model.not_found": (
        "the file '{name}' cannot be read || the model's file '{uri}' is missing || the path must be absolute"
    ),
    "model.ifc_unavailable": "this installation cannot read IFC files",
    "model.ifc_element": "the file has no element '{guid}' || '{ifc_class}' is not an IFC class of this file",
    "model.blob": "the imported model is not valid: {reason}",
    "model.licence_required": "a model needs its licence",
    "model.attribution_required": "a model needs its attribution",
    "model.unknown": "the project no longer holds that model",
    "model.missing": "the project does not hold the model's data",
    "model.worker_failed": (
        "the import of '{name}' failed; the log has the details || the import failed; the log has the details"
    ),
    "model.read_failed": (
        "the file '{name}' could not be read as a model || the file could not be read as a model"
    ),
    "model.item_field": "the item's {field} cannot be '{value}'",
    "model.credit_too_long": "the licence or the attribution is too long",
    "kinematics.source_text_fallback": (
        "the speeds are computed from the app's own LandXML of the alignment, not from its source "
        "file, so they may differ from COYPU's in the last decimals"
    ),
    "kinematics.vehicle_refused": "the vehicle cannot run on this alignment",
    "kinematics.vehicle_unusable": "{vehicle} has no vehicle data for the calculation",
    "kinematics.no_vehicles": (
        "no vehicle of the project can run: add a trainset, or import a COYPU archive with its vehicles"
    ),
    "speeds.not_computed": "no speeds have been computed for this alignment: compute them first",
    "speeds.unconverged": (
        "the cant design of tier {tier} did not converge after {iterations} iterations, so its speeds "
        "are provisional"
    ),
    "run.not_coypu_comparable": "the results cannot be compared with COYPU's bit for bit",
    "section.read_only": (
        "a built-in section, or one that the project does not hold, is read-only: duplicate it to edit it"
    ),
    "section.refused": (
        "the section is not valid (line {line}, column {column}): {sentence} || the section is not valid"
    ),
    "history.blocked": (
        "'{label}' cannot be stepped over: it was not made by a command, so the history stops there"
    ),
    "job.cancelled": "the job was cancelled",
    "job.deadline": "the job took longer than its time limit, so it was stopped",
    "generator.no_swept_mesh": (
        "the generator '{id}' sweeps no section: only a platform rule's is drawn swept"
    ),
    "ids.too_many": "a process job made more ids than it was given",
    "design.line_speed_refused": "a line speed must be above 0 and at most {max:g} km/h, not {value}",
    "design.parallel.no_template": (
        "give the spacing rule of the parallel track: the project has no template with a default spacing"
    ),
    "design.parallel.no_track_spacing": (
        'give the spacing rule of the parallel track: the template "{template}" has no track spacing'
    ),
    "family.streets_not_diamond": "only a diamond family crosses streets, not a {kind} family",
    "family.not_text": "the family file is not text",
    "family.definition": "the family does not load (line {line}, column {column}): {message}",
    "family.unknown_kind": "'{kind}' is not a junction kind",
    "family.field_missing": "a {kind} family needs '{field}'",
    "family.turnout_missing": "A {kind} family must name the turnout family it is built from",
    "family.ratio_not_above_one": "the crossing ratio 1:{ratio} must be above 1:1",
    "family.radius_not_positive": "the radius {radius} m must be positive",
    "family.a_below_tangent": "a = {value} m is shorter than the tangent length {tangent} m",
    "family.b_below_tangent": "b = {value} m is shorter than the tangent length {tangent} m",
    "family.tangent_undefined": "'{field}' is the tangent length, which this family does not define",
    "family.length_not_positive": "'{field}' must be positive, not {value}",
    "family.bearer_spacing_not_positive": "the bearer spacing {spacing} m must be positive",
    "family.bearer_wider_than_spacing": "bearers {width} m wide overlap at a spacing of {spacing} m",
    "family.angle_range_empty": "the angle range {min_deg}° to {max_deg}° is empty",
    "family.legs_do_not_cross": (
        "b = {b} m ends the turnout before its rails cross; it needs at least {minimum} m"
    ),
    "family.no_crossing_ratio": "the family '{name}' gives no crossing ratio",
    "family.no_radius": "the family '{name}' gives no radius",
    "junction.track_missing": "the track '{track}' is not a design of the active variant",
    "junction.outside_track": "the junction would reach from {lo} to {hi}, outside the track '{track}'",
    "junction.main_not_uniform": "the track '{track}' changes element inside the junction, at {stations}",
    "junction.curved_not_allowed": "this family cannot be bent onto the curve of radius {radius} m",
    "junction.main_radius_too_small": "the main track's radius {radius} m is below the family's {minimum} m",
    "junction.leg_radius_too_small": "the leg's radius {radius} m is below the family's {minimum} m",
    "junction.second_on_other_side": "the track '{track}' lies on the other side",
    "junction.tracks_too_close": "the tracks are {spacing} m apart; this crossover needs {minimum} m",
    "junction.tracks_not_parallel": "the tracks vary in spacing by {variation} m over the crossover",
    "junction.turnout_family_missing": "the turnout family '{turnout}' is not known",
    "junction.turnout_family_mismatch": "the turnout family '{turnout}' does not match '{name}'",
    "junction.no_intersection": "the tracks '{main}' and '{second}' do not cross near {station}",
    "junction.angle_mismatch": "the tracks cross at {angle_deg} degrees (1:{ratio}): the family refuses it",
    "junction.kind_mismatch": "A {placement} cannot be placed with a {family} family",
    "junction.bad_direction": "the direction {direction} is neither +1 nor −1",
    "junction.bad_station": "the station {station} is not a number",
    "junction.bad_hand": "the hand '{hand}' is neither left nor right",
    "junction.reverse_cant": "the leg {leg} curves against the main track's cant of {cant_mm} mm",
    "junction.vertical_curve_in_extent": (
        "A vertical curve of '{track}' lies inside the junction, at {station}"
    ),
    "junction.unknown_family": "no junction family is named '{family}'",
    "junction.unknown": "no junction '{id}' in the active variant",
    "junction.symmetrical_not_at_track_end": (
        "a symmetrical turnout sits where its main track ends ({track_end}), not at {station}"
    ),
    "junction.inside_junction": "the station {station} lies inside the junction '{junction}' on this leg",
    "junction.cycle": "the junction '{junction}' would depend on its own legs",
    "junction.continuation_detached": "the design '{design}' no longer continues from a leg: it was detached",
    "design.locked_by_junction": (
        "the design '{design}' is a leg of the junction '{junction}': edit the junction"
    ),
    "design.continues_unknown_leg": "'{leg}' is not a junction's leg in the active variant",
    "design.continues_not_at_leg_end": "the design's first PI is {distance_m} m from the leg's end",
    "design.continues_not_anchored": "the design could not be re-anchored to the end of the leg '{leg}'",
    "topology.duplicate_id": "the id '{id}' is used twice in the network",
    "topology.dangling_start": "the link {link} starts at {node}, which is not in the network",
    "topology.dangling_end": "the link {link} ends at {node}, which is not in the network",
    "topology.zero_length": "the link {link} has no length",
    "topology.undeclared_junction": "the node {node} joins {degree} links but is no junction",
    "topology.degree_mismatch": "the {kind} node {node} joins {degree} links; it should join {expected}",
    "topology.station_outside": "the link {link} runs outside its design '{alignment}'",
    "topology.ends_not_joined": "the ends {node} and {other} are {gap_m} m apart: they are not joined",
    "topology.junction_flagged": "the junction '{junction}' is flagged: {reason}",
    "topology.unknown_mode": "there is no network of the mode '{mode}'",
    "topology.issue": "topology: {message}",
}
