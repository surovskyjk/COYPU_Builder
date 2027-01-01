class_name JunctionMessages
extends RefCounted
## The sentences of the junction keys (T-188, ADR 0019): the backend sends a key, its named arguments and its English; the client shows its
## own translatable template of the key, filled through [Messages.fill], and the backend's English for a key it does not know. The keys
## and their argument names are `coypu_server/junction_messages.py`'s (`ARG_NAMES`): the family loader's `family.*`, the solver's and
## the document's `junction.*`, the derived network's `topology.*`, and the designs' `design.continues_*` and `design.locked_by_junction`.
## No English is ever parsed.


## The arguments that name a track by its design's id, and those that give a station on a track.
const TRACK_ARGS: Array[String] = ["track", "main", "second", "design", "alignment"]
const STATION_ARGS: Array[String] = ["station", "stations", "lo", "hi", "track_end"]

static var _family_name: RegEx


## The text of a keyed reference: a `MessageRef`, an `ErrorInfo` or a `TopologyWarningDTO` as a dictionary (`key`, `args`, `message`).
static func text_of(ref: Dictionary) -> String:
	var args: Dictionary = ref.get("args", {}) if ref.get("args") is Dictionary else {}
	return text(String(ref.get("key", "")), args, String(ref.get("message", "")))


## The text of `key` with `args`: the client's template when it has one, else [method Messages.text] with `fallback`.
static func text(key: String, args: Dictionary, fallback: String) -> String:
	var template := template_of(key)
	if template.is_empty():
		return Messages.text(key, args, fallback)
	return Messages.fill(template, shown_args(args))


## The arguments as a sentence shows them: a track's id becomes its design's name, and a station (or a list of them) is written as
## the app writes stations, in km.
static func shown_args(args: Dictionary) -> Dictionary:
	var shown := args.duplicate()
	for key: String in TRACK_ARGS:
		if shown.get(key) is String:
			shown[key] = design_name(String(shown[key]))
	for key: String in STATION_ARGS:
		var value: Variant = shown.get(key)
		if value is float or value is int:
			shown[key] = Fmt.station(float(value))
		elif value is String:
			# A list of stations arrives joined with ", " (ADR 0019: an argument is a number or a text).
			var parts := (value as String).split(", ")
			var all_numbers := true
			for part in parts:
				all_numbers = all_numbers and part.strip_edges().is_valid_float()
			if all_numbers:
				var written := PackedStringArray()
				for part in parts:
					written.append(Fmt.station(part.strip_edges().to_float()))
				shown[key] = ", ".join(written)
	return shown


## The name of the design `id`, or the id when the mirror has no name for it.
static func design_name(id: String) -> String:
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == id:
			var named := String(entry.get("name", "")).strip_edges()
			return named if not named.is_empty() else id
	return id


## The client's template of a junction key, or "" for a key it does not know.
static func template_of(key: String) -> String:
	match key:
		"family.not_text":
			return TranslationServer.translate("The family file is not text.")
		"family.definition":
			return TranslationServer.translate("The family does not load (line {line}, column {column}): {message}")
		"family.unknown_kind":
			return TranslationServer.translate("“{kind}” is not a junction kind.")
		"family.field_missing":
			return TranslationServer.translate("A {kind} family needs “{field}”.")
		"family.turnout_missing":
			return TranslationServer.translate("A {kind} family must name the turnout family it is built from.")
		"family.ratio_not_above_one":
			return TranslationServer.translate("The crossing ratio 1:{ratio} must be above 1:1.")
		"family.radius_not_positive":
			return TranslationServer.translate("The radius {radius} m must be positive.")
		"family.a_below_tangent":
			return TranslationServer.translate("a = {value} m is shorter than the tangent length {tangent} m.")
		"family.b_below_tangent":
			return TranslationServer.translate("b = {value} m is shorter than the tangent length {tangent} m.")
		"family.tangent_undefined":
			return TranslationServer.translate("“{field}” is the tangent length, which this family does not define.")
		"family.length_not_positive":
			return TranslationServer.translate("“{field}” must be positive, not {value}.")
		"family.bearer_spacing_not_positive":
			return TranslationServer.translate("The bearer spacing {spacing} m must be positive.")
		"family.bearer_wider_than_spacing":
			return TranslationServer.translate("Bearers {width} m wide overlap at a spacing of {spacing} m.")
		"family.angle_range_empty":
			return TranslationServer.translate("The angle range {min_deg}° to {max_deg}° is empty.")
		"family.legs_do_not_cross":
			return TranslationServer.translate("b = {b} m ends the turnout before its rails cross; it needs at least {minimum} m.")
		"family.no_crossing_ratio":
			return TranslationServer.translate("The family “{name}” gives no crossing ratio.")
		"family.no_radius":
			return TranslationServer.translate("The family “{name}” gives no radius.")
		"junction.track_missing":
			return TranslationServer.translate("The track “{track}” is not a design of the active variant.")
		"junction.outside_track":
			return TranslationServer.translate("The junction would reach from {lo} to {hi}, outside the track “{track}”.")
		"junction.main_not_uniform":
			return TranslationServer.translate("The track “{track}” changes element inside the junction, at {stations}.")
		"junction.curved_not_allowed":
			return TranslationServer.translate("This family cannot be bent onto the curve of radius {radius} m.")
		"junction.main_radius_too_small":
			return TranslationServer.translate("The main track's radius {radius} m is below the family's {minimum} m.")
		"junction.leg_radius_too_small":
			return TranslationServer.translate("The leg's radius {radius} m is below the family's {minimum} m.")
		"junction.second_on_other_side":
			return TranslationServer.translate("The track “{track}” lies on the other side.")
		"junction.tracks_too_close":
			return TranslationServer.translate("The tracks are {spacing} m apart; this crossover needs {minimum} m.")
		"junction.tracks_not_parallel":
			return TranslationServer.translate("The tracks vary in spacing by {variation} m over the crossover.")
		"junction.turnout_family_missing":
			return TranslationServer.translate("The turnout family “{turnout}” is not known.")
		"junction.turnout_family_mismatch":
			return TranslationServer.translate("The turnout family “{turnout}” does not match “{name}”.")
		"junction.no_intersection":
			return TranslationServer.translate("The tracks “{main}” and “{second}” do not cross near {station}.")
		"junction.angle_mismatch":
			return TranslationServer.translate("The tracks cross at {angle_deg}° (1:{ratio}): the family does not take that angle.")
		"junction.kind_mismatch":
			return TranslationServer.translate("A {placement} cannot be placed with a {family} family.")
		"junction.bad_direction":
			return TranslationServer.translate("The direction {direction} is neither +1 nor −1.")
		"junction.bad_station":
			return TranslationServer.translate("The station {station} is not a number.")
		"junction.bad_hand":
			return TranslationServer.translate("The hand “{hand}” is neither left nor right.")
		"junction.reverse_cant":
			return TranslationServer.translate("The leg {leg} curves against the main track's cant of {cant_mm} mm.")
		"junction.vertical_curve_in_extent":
			return TranslationServer.translate("A vertical curve of “{track}” lies inside the junction, at {station}.")
		"junction.unknown_family":
			return TranslationServer.translate("No junction family is named “{family}”.")
		"junction.unknown":
			return TranslationServer.translate("There is no junction “{id}” in the active variant.")
		"junction.symmetrical_not_at_track_end":
			return TranslationServer.translate("A symmetrical turnout sits where its main track ends ({track_end}), not at {station}.")
		"junction.inside_junction":
			return TranslationServer.translate("The station {station} lies inside the junction “{junction}” on this leg.")
		"junction.cycle":
			return TranslationServer.translate("The junction “{junction}” would depend on its own legs.")
		"junction.continuation_detached":
			return TranslationServer.translate("The design “{design}” no longer continues from a leg: it was detached.")
		"design.locked_by_junction":
			return TranslationServer.translate("This design is a leg of the junction “{junction}”: edit the junction instead.")
		"design.continues_unknown_leg":
			return TranslationServer.translate("“{leg}” is not a junction's leg in the active variant.")
		"design.continues_not_at_leg_end":
			return TranslationServer.translate("The design's first PI is {distance_m} m from the leg's end.")
		"design.continues_not_anchored":
			return TranslationServer.translate("The design could not be anchored again to the end of the leg “{leg}”.")
		"topology.duplicate_id":
			return TranslationServer.translate("The id “{id}” is used twice in the network.")
		"topology.dangling_start":
			return TranslationServer.translate("The link {link} starts at {node}, which is not in the network.")
		"topology.dangling_end":
			return TranslationServer.translate("The link {link} ends at {node}, which is not in the network.")
		"topology.zero_length":
			return TranslationServer.translate("The link {link} has no length.")
		"topology.undeclared_junction":
			return TranslationServer.translate("The node {node} joins {degree} links but is no junction.")
		"topology.degree_mismatch":
			return TranslationServer.translate("The {kind} node {node} joins {degree} links; it should join {expected}.")
		"topology.station_outside":
			return TranslationServer.translate("The link {link} runs outside its design “{alignment}”.")
		"topology.ends_not_joined":
			return TranslationServer.translate("The ends {node} and {other} are {gap_m} m apart: they are not joined.")
		"topology.junction_flagged":
			return TranslationServer.translate("The junction “{junction}” is flagged: {reason}")
		"topology.unknown_mode":
			return TranslationServer.translate("There is no network of the mode “{mode}”.")
		"topology.issue":
			return TranslationServer.translate("Topology: {message}")
	return ""


## The name of a junction kind, as the family picker groups the families and the Inspector shows them.
static func kind_title(kind: String) -> String:
	match kind:
		"turnout":
			return TranslationServer.translate("Turnout")
		"symmetrical_turnout":
			return TranslationServer.translate("Symmetrical turnout")
		"crossover":
			return TranslationServer.translate("Crossover")
		"scissors":
			return TranslationServer.translate("Scissors crossover")
		"diamond":
			return TranslationServer.translate("Diamond")
		"single_slip":
			return TranslationServer.translate("Single slip")
		"double_slip":
			return TranslationServer.translate("Double slip")
	return kind


## A junction's type in words, as "Turnout 1:9-300" (T-346): its kind, the ratio of its angle and its radius in metres, read from the name
## of a built-in family such as "heavy_rail_turnout_r300_1in9". A family the user named keeps its own name.
static func family_title(junction: Dictionary) -> String:
	var name := String(junction.get("family_name", ""))
	if _family_name == null:
		_family_name = RegEx.create_from_string("^(?:heavy_rail|tram)_[a-z_]+?(?=_r\\d|_1in)(?:_r(?<radius>\\d+)|_1in(?<ratio>\\d+(?:_\\d+)?)){1,2}(?<metre>_metre)?$")
	var found := _family_name.search(name)
	var kind := kind_title(String(junction.get("kind", "")))
	if found == null or kind.is_empty():
		return name
	var ratio := found.get_string("ratio").replace("_", ".")
	var size := "" if ratio.is_empty() else "1:" + Fmt.number(ratio.to_float(), -1)
	if not found.get_string("radius").is_empty():
		size += ("R " if size.is_empty() else "-") + found.get_string("radius")
	var title := "%s %s" % [kind, size]
	return title if found.get_string("metre").is_empty() else TranslationServer.translate("%s, metre gauge") % title


## The name of a mode, as the topology dialog's title names the network.
static func mode_title(mode: String) -> String:
	match mode:
		"heavy_rail":
			return TranslationServer.translate("heavy rail")
		"light_rail_tram":
			return TranslationServer.translate("tram")
		"trolleybus":
			return TranslationServer.translate("trolleybus")
		"road_service":
			return TranslationServer.translate("service roads")
	return mode
