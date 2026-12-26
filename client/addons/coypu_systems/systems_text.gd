class_name SystemsText
extends RefCounted
## The words of the Systems addon (T-198, ADR 0019): the rule kinds, the modes, the limits a rule reads, and the sentence of each key the
## backend sends for a rule (a refusal, a generator's flag, a place it could not fill). A sentence is the client's own translatable
## template of the key, filled with the key's arguments through [Fmt]; a key the client does not know shows the backend's English. No
## English is ever parsed.

const CATENARY := "catenary"
const PLATFORM := "platform"
const TROLLEYBUS := "trolleybus"
const SIGNALS := "signals"
const CROSSING := "crossing"
const POSTS := "posts"
const PLATFORM_FURNITURE := "platform_furniture"
const SIGNS := "signs"
## The rule kinds, in the order the Systems group shows them (T-286: the furniture beside the platform it stands on; T-264: the
## kilometre and hectometre posts, then T-287's signs).
const KINDS: Array[String] = [CATENARY, PLATFORM, PLATFORM_FURNITURE, TROLLEYBUS, SIGNALS, CROSSING, POSTS, SIGNS]
## The factor from a parameter's SI value to the unit it is shown in, by its dimension: a speed is held in m/s and shown in km/h.
const KMH_PER_MPS := 3.6
const RAIL_MODES: Array[String] = ["heavy_rail", "light_rail_tram"]
const ROAD_MODES: Array[String] = ["trolleybus", "road_service"]
## The arguments that are lengths in metres.
const LENGTH_ARGS: Array[String] = ["length", "limit", "span", "width", "needed", "within"]
## The arguments that are stations, shown in km as the Inspector shows a station.
const STATION_ARGS: Array[String] = ["station", "start", "end"]


static func kind_title(kind: String) -> String:
	match kind:
		CATENARY:
			return TranslationServer.translate("Catenary")
		PLATFORM:
			return TranslationServer.translate("Platform")
		TROLLEYBUS:
			return TranslationServer.translate("Trolleybus wires")
		SIGNALS:
			return TranslationServer.translate("Signals")
		CROSSING:
			return TranslationServer.translate("Level crossing")
		POSTS:
			return TranslationServer.translate("Posts")
		PLATFORM_FURNITURE:
			return TranslationServer.translate("Platform furniture")
		SIGNS:
			return TranslationServer.translate("Signs")
	return kind.capitalize()


## The value of a parameter of `dimension` as the user reads and types it, from its SI value: a speed in km/h, anything else unchanged.
static func to_shown(dimension: String, value: float) -> float:
	return snappedf(value * KMH_PER_MPS, 1e-6) if dimension == "speed" else value


## The SI value of what the user typed for a parameter of `dimension` ([method to_shown] the other way round).
static func from_shown(dimension: String, value: float) -> float:
	return value / KMH_PER_MPS if dimension == "speed" else value


static func unit_of(dimension: String) -> String:
	match dimension:
		"length":
			return "m"
		"angle":
			return "°"
		"time":
			return "s"
		"speed":
			return "km/h"
	return ""


## A kind's label on its ribbon button (T-264): the title, shortened where the Equip tab has no room for it at 1280 px.
## The tooltip and the menu keep the whole title.
static func button_title(kind: String) -> String:
	match kind:
		TROLLEYBUS:
			return TranslationServer.translate("Trolleybus")
		CROSSING:
			return TranslationServer.translate("Crossing")
	return kind_title(kind)


## What a kind's button or menu item does, for its tooltip.
static func kind_tip(kind: String) -> String:
	match kind:
		CATENARY:
			return TranslationServer.translate("Masts and contact wire along a track range, spaced by the rule pack's span limits.")
		PLATFORM:
			return TranslationServer.translate("A platform along a track range, its edge at the rule pack's offset and height in the canted track plane.")
		TROLLEYBUS:
			return TranslationServer.translate("Poles and a pair of trolleybus wires along a road range.")
		SIGNALS:
			return TranslationServer.translate("Signals at the approach distances of the rule pack.")
		CROSSING:
			return TranslationServer.translate("A level crossing where a road crosses one track or more: the deck, crosses, lights, barriers, signs and road markings.")
		POSTS:
			return TranslationServer.translate("Kilometre and hectometre posts along a track range, each board showing its station.")
		PLATFORM_FURNITURE:
			return TranslationServer.translate("Shelters, lights, clocks, displays, benches and bins along a platform that a rule placed. They follow the platform when it changes.")
		SIGNS:
			return TranslationServer.translate("Speed boards and their warnings, gradient boards and station names along a track range, for both directions.")
	return ""


## Why a kind's button is disabled: every rule of the kind says `available: false`, or there is no rule of the kind.
static func unavailable_reason(kind: String, has_rules: bool) -> String:
	if not has_rules and kind == POSTS:
		return TranslationServer.translate("No posts rule is in the project: import a pack with one (Import pack…).")
	if not has_rules:
		return TranslationServer.translate("No rule of this kind is in the project or the examples.")
	if kind == SIGNALS:
		return TranslationServer.translate("Not available yet: signals are listed but this version does not place them.")
	return TranslationServer.translate("Not available yet: this version does not place this kind.")


static func mode_title(mode: String) -> String:
	match mode:
		"heavy_rail":
			return TranslationServer.translate("Heavy rail")
		"light_rail_tram":
			return TranslationServer.translate("Tram")
		"trolleybus":
			return TranslationServer.translate("Trolleybus")
		"road_service":
			return TranslationServer.translate("Service road")
	return mode.capitalize()


static func source_title(source: String) -> String:
	return TranslationServer.translate("Built-in example") if source == "builtin" else TranslationServer.translate("The project's own")


static func limit_title(name: String) -> String:
	match name:
		"catenary.stagger_m":
			return TranslationServer.translate("Stagger")
		"catenary.max_offset_m":
			return TranslationServer.translate("Largest wire offset")
		"catenary.max_span_m":
			return TranslationServer.translate("Longest span")
		"catenary.min_span_m":
			return TranslationServer.translate("Shortest span")
		"platform.edge_offset_m":
			return TranslationServer.translate("Platform edge offset")
		"platform.height_above_rail_m":
			return TranslationServer.translate("Platform height above rail")
		"signals.approach_distance_m":
			return TranslationServer.translate("Signal approach distance")
		"crossing.barrier_distance_m":
			return TranslationServer.translate("Barrier distance")
		"cant_deficiency.max":
			return TranslationServer.translate("Largest cant deficiency")
	return name


static func parameter_title(name: String) -> String:
	match name:
		"mast_offset":
			return TranslationServer.translate("Mast offset")
		"contact_height":
			return TranslationServer.translate("Contact wire height")
		"system_height":
			return TranslationServer.translate("Messenger wire above the contact wire")
		"ground_drop":
			return TranslationServer.translate("Ground below the rail")
		"width":
			return TranslationServer.translate("Width")
		"wire_spacing_m":
			return TranslationServer.translate("Wire spacing")
		"pole_offset":
			return TranslationServer.translate("Pole offset")
		"offset":
			return TranslationServer.translate("Offset")
		"road_width":
			return TranslationServer.translate("Road width")
		"barrier_offset":
			return TranslationServer.translate("Barrier offset")
		"road_width_after":
			return TranslationServer.translate("Road width beyond")
		"post_clearance":
			return TranslationServer.translate("Posts from the road's edge")
		"mirror_over":
			return TranslationServer.translate("Second set over a width of")
		"light_setback":
			return TranslationServer.translate("Lights before the arm")
		"arm_height":
			return TranslationServer.translate("Arm height")
		"stop_line_gap":
			return TranslationServer.translate("Stop line before the lights")
		"ramp_length":
			return TranslationServer.translate("Ramp length")
		"sign_clearance":
			return TranslationServer.translate("Signs from the road's edge")
		"warning_distance":
			return TranslationServer.translate("Warning sign distance")
		"board_far_distance":
			return TranslationServer.translate("Three-stripe board distance")
		"board_middle_distance":
			return TranslationServer.translate("Two-stripe board distance")
		"board_near_distance":
			return TranslationServer.translate("One-stripe board distance")
		"no_overtaking_length":
			return TranslationServer.translate("No-overtaking line")
		"cabinet_offset":
			return TranslationServer.translate("Cabinet from the track")
		"cabinet_along":
			return TranslationServer.translate("Cabinet from the road")
		"whistle_distance":
			return TranslationServer.translate("Whistle board distance")
		"whistle_offset":
			return TranslationServer.translate("Whistle board offset")
		"warning_time":
			return TranslationServer.translate("Warning before the train")
		"arm_delay":
			return TranslationServer.translate("Lights before the arms")
		"arm_time":
			return TranslationServer.translate("Arms' movement")
		"open_delay":
			return TranslationServer.translate("Opening after the train")
		"clear_time":
			return TranslationServer.translate("Road vehicle's clearing time")
		"eye_distance":
			return TranslationServer.translate("Eye from the track")
		"eye_height":
			return TranslationServer.translate("Eye height")
		"target_height":
			return TranslationServer.translate("Height seen on the train")
		"closed":
			return TranslationServer.translate("Arms closed (0 to 1)")
		"clearance":
			return TranslationServer.translate("Clearance")
		"edge_clearance":
			return TranslationServer.translate("Clear of the edge")
		"end_margin":
			return TranslationServer.translate("Clear of the ends")
		"shelter_every":
			return TranslationServer.translate("Shelter every")
		"shelter_offset":
			return TranslationServer.translate("Shelter from the edge")
		"light_every":
			return TranslationServer.translate("Light every")
		"light_offset":
			return TranslationServer.translate("Light from the edge")
		"clock_every":
			return TranslationServer.translate("Clock every")
		"clock_offset":
			return TranslationServer.translate("Clock from the edge")
		"display_every":
			return TranslationServer.translate("Display every")
		"display_offset":
			return TranslationServer.translate("Display from the edge")
		"bench_every":
			return TranslationServer.translate("Bench every")
		"bench_offset":
			return TranslationServer.translate("Bench from the edge")
		"bin_every":
			return TranslationServer.translate("Bin every")
		"bin_offset":
			return TranslationServer.translate("Bin from the edge")
		"warning_distance":
			return TranslationServer.translate("Warning distance")
		"speed_step":
			return TranslationServer.translate("Speed step")
		"warning_drop":
			return TranslationServer.translate("Warn from a drop of")
		"shortest_section":
			return TranslationServer.translate("Shortest section")
		"name_inset":
			return TranslationServer.translate("Name board inset")
		"gradient_from":
			return TranslationServer.translate("Least gradient signed (rise/run)")
	return name.capitalize()


## The template of a rule key, with `{name}` for each argument; "" for a key the client does not know.
static func template_of(key: String) -> String:
	match key:
		"rule.limit_missing":
			return TranslationServer.translate("The active rule pack of {mode} lacks the limit “{name}”, which the rule reads. Make a pack with it active.")
		"rule.limits_inconsistent":
			return TranslationServer.translate("The rule pack's limits contradict each other: the wire offset must exceed the stagger, and the shortest span must not exceed the longest.")
		"rule.range_too_short":
			return TranslationServer.translate("The range is {length} long, shorter than the shortest span of {limit}.")
		"rule.span_below_min":
			return TranslationServer.translate("A curve in the range allows no span as long as the shortest span.")
		"rule.station_range":
			return TranslationServer.translate("The range must lie on its track, its start before its end.")
		"rule.mode":
			return TranslationServer.translate("This design's mode does not suit the rule.")
		"rule.inputs":
			return TranslationServer.translate("The inputs are incomplete: name a track range, a side, and for a crossing its road, one range per track.")
		"rule.no_intersection":
			return TranslationServer.translate("The road does not cross the track within the range, or runs along it.")
		"rule.not_available":
			return TranslationServer.translate("This kind of rule is not available yet.")
		"rule.track_missing":
			return TranslationServer.translate("A design the rule reads is missing.")
		"rule.unknown_rule":
			return TranslationServer.translate("The rule is not in the project or the examples.")
		"rule.parameter":
			return TranslationServer.translate("The value of {parameter} must be a number of at least 0.")
		"rule.refused":
			return TranslationServer.translate("The rule refused its inputs when it ran again.")
		"rule.role":
			return TranslationServer.translate("The rule places no {role}: choose the posts it places.")
		"rule.sign_outside":
			return TranslationServer.translate("it would stand at {station}, off {design} ({start}–{end}).")
		"rule.sign_text":
			return TranslationServer.translate("the text “{text}” is longer than the {characters} characters the item takes.")
		"rule.sign_no_name":
			return TranslationServer.translate("the platform at {station} has no name. Type a station name, or name the platform's generator.")
		"rule.sign_no_speed":
			return TranslationServer.translate("{design} has no speed to show: give it a line speed, or make a rule pack with speed bands active.")
		"rule.sign_parameter":
			return TranslationServer.translate("The item placed for “{role}” has no text parameter “{parameter}”, which the rule writes to.")
		"rule.signal_before_start":
			return TranslationServer.translate("Signal not placed: it would stand at {station}, before the start of {design} ({start}–{end}).")
		"rule.platform_missing":
			return TranslationServer.translate("No platform placed by rule lies on this side of {design} within the range. Place the platform first.")
		"rule.platform_too_narrow":
			return TranslationServer.translate("The platform is {width} wide, and the item needs {needed} from its edge.")
		"rule.furniture_blocked":
			return TranslationServer.translate("There is no free place on the platform within {within} of {station}, its place.")
		"rule.other_side":
			return TranslationServer.translate("The rule's side of {design} lies too close to the next track at {station}: it stands on the other side.")
		"rule.behind_platform":
			return TranslationServer.translate("A platform lies along {design} at {station}: it stands behind the platform's rear edge.")
		"rule.platform_end":
			return TranslationServer.translate("A platform lies along {design} at its own place: it stands beyond the platform's nearer end, at {station}.")
		"placement.alignment_missing":
			return TranslationServer.translate("A design the rule reads was deleted: its objects are kept and not drawn.")
	return ""


## The sentence of `key` with `args`: the client's template filled with the arguments as the user reads them (a length in metres, a
## station in km, a mode, a limit and a design by their names, the design's from `designs` (`alignment_id`, `name`) when it is there),
## or `fallback` (the backend's English) for a key the client does not know.
static func sentence(key: String, args: Dictionary, fallback: String = "", designs: Array = []) -> String:
	var template := template_of(key)
	if template.is_empty():
		return fallback if not fallback.is_empty() else key
	var shown := {}
	for name: Variant in args.keys():
		var value: Variant = args[name]
		match String(name):
			"mode":
				shown[name] = mode_title(String(value))
			"name":
				shown[name] = limit_title(String(value))
			"parameter":
				shown[name] = parameter_title(String(value))
			"design":
				shown[name] = design_title(String(value), designs)
			_:
				if LENGTH_ARGS.has(String(name)) and (value is float or value is int):
					shown[name] = Fmt.length_m(float(value))
				elif STATION_ARGS.has(String(name)) and (value is float or value is int):
					shown[name] = Fmt.station(float(value))
				else:
					shown[name] = value
	return Messages.fill(template, shown)


## Why a rule is out of date (T-317): what changed beside its tracks since it ran, from `outdated` of `object.list`.
static func outdated_sentence(reasons: Array) -> String:
	var changes := PackedStringArray()
	for reason: Variant in reasons:
		match String(reason):
			"track":
				changes.append(TranslationServer.translate("a track beside it"))
			"platform":
				changes.append(TranslationServer.translate("a platform"))
			"structure":
				changes.append(TranslationServer.translate("a structure"))
	return TranslationServer.translate("Out of date: %s changed since the rule ran.") % ", ".join(changes)


## What `generator.rerun_outdated` did, from its reply's `ran`: the rules that ran, and those that refused.
static func rerun_summary(ran: Array) -> String:
	if ran.is_empty():
		return TranslationServer.translate("No rule is out of date.")
	var refused := PackedStringArray()
	for item: Dictionary in ran:
		if not String(item.get("refused", "")).is_empty():
			refused.append(String(item.get("name", "")))
	var done := ran.size() - refused.size()
	var text := String(TranslationServer.translate_plural("%d rule ran again.", "%d rules ran again.", done)) % done
	if not refused.is_empty():
		text += " " + TranslationServer.translate("Refused, their objects are kept: %s.") % ", ".join(refused)
	return text


## The sentence of a refusal `error` (an envelope's `error`): from its key and arguments, else its English.
static func refusal(error: Dictionary) -> String:
	var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
	return sentence(String(error.get("key", "")), args, Messages.of_error(error))


## The name of design `design_id` in `designs` (`alignment_id`, `name`), else the id.
static func design_title(design_id: String, designs: Array = []) -> String:
	for design: Variant in designs:
		if design is Dictionary and String((design as Dictionary).get("alignment_id", "")) == design_id:
			var title := String((design as Dictionary).get("name", ""))
			return title if not title.is_empty() else design_id
	return design_id


## A place a rule could not fill, as the Inspector lists it: what it is, then why. `designs` names the designs the reason mentions.
static func not_placed_sentence(item: Dictionary, designs: Array = []) -> String:
	var args: Dictionary = item.get("args", {}) if item.get("args") is Dictionary else {}
	var slot := String(item.get("slot", ""))
	var what := slot_title(slot)
	var key := String(item.get("key", ""))
	if key == "rule.station_range" and args.has("station"):
		return TranslationServer.translate("%s: its station, %s, lies off the design it stands on.") % [what, Fmt.station(float(args["station"]))]
	if key == "rule.signal_before_start":
		# Its sentence names what was not placed.
		return sentence(key, args, Messages.of_error(item), designs)
	return TranslationServer.translate("%s: %s") % [what, sentence(key, args, Messages.of_error(item), designs)]


## The name of a whole level crossing's part (T-280) by its role, or "" for another role.
static func crossing_part(role: String) -> String:
	match role:
		"deck_rubber", "deck_concrete", "deck_timber", "deck_asphalt":
			return TranslationServer.translate("Crossing deck")
		"infill":
			return TranslationServer.translate("Paving between the tracks")
		"ramp":
			return TranslationServer.translate("Ramp", "level crossing")
		"cross", "cross_multi":
			return TranslationServer.translate("Warning cross")
		"light":
			return TranslationServer.translate("Light")
		"barrier_machine":
			return TranslationServer.translate("Barrier machine")
		"barrier_arm":
			return TranslationServer.translate("Barrier arm")
		"gate":
			return TranslationServer.translate("Gate")
		"warning_sign", "warning_sign_gated":
			return TranslationServer.translate("Warning sign")
		"board_far":
			return TranslationServer.translate("Three-stripe board")
		"board_middle":
			return TranslationServer.translate("Two-stripe board")
		"board_near":
			return TranslationServer.translate("One-stripe board")
		"stop_line":
			return TranslationServer.translate("Stop line")
		"no_overtaking":
			return TranslationServer.translate("No-overtaking line")
		"cabinet":
			return TranslationServer.translate("Technology cabinet")
		"whistle":
			return TranslationServer.translate("Whistle board")
	return ""


## The layer a level crossing's parts share in the Layers panel, under the objects.
const CROSSING_LAYER_KIND := "level_crossings"


## The layer kind of an `object.list` entry: [constant CROSSING_LAYER_KIND] for a whole level crossing's part, "" for any other object.
static func layer_kind(object: Dictionary) -> String:
	if object.get("generator") == null or not String(object.get("slot", "") if object.get("slot") != null else "").contains("+"):
		return ""
	return CROSSING_LAYER_KIND if not crossing_part(String(object["slot"]).get_slice("@", 0)).is_empty() else ""


## The parts of a level crossing that stand on the road's design: every other part stands on a track.
const ON_ROAD: Array[String] = ["barrier", "ramp", "cross", "cross_multi", "light", "barrier_machine", "barrier_arm", "gate", "warning_sign",
	"warning_sign_gated", "board_far", "board_middle", "board_near", "stop_line", "no_overtaking"]


## The name of a slot key's role, as the user reads it: "barrier before the crossing", "mast 4", ….
static func slot_title(slot: String) -> String:
	var role := slot.get_slice("@", 0)
	var rest := slot.get_slice("@", 1)
	var tail := rest.get_slice(":", 1) if rest.contains(":") else ""
	var part := crossing_part(role)
	if not part.is_empty():
		match tail:
			"before":
				return TranslationServer.translate("%s before the crossing") % part
			"after":
				return TranslationServer.translate("%s after the crossing") % part
		if not tail.is_valid_int():  # a platform's light has a number and the crossing's the side it stands on
			return part
	match role:
		"mast":
			return TranslationServer.translate("Mast %s") % tail
		"pole":
			return TranslationServer.translate("Pole %s") % tail
		"wire":
			return TranslationServer.translate("Wire %s") % tail
		"messenger":
			return TranslationServer.translate("Messenger wire %s") % tail
		"platform":
			return TranslationServer.translate("Platform")
		"deck":
			return TranslationServer.translate("Crossing deck")
		"barrier":
			return TranslationServer.translate("Barrier before the crossing") if tail == "before" else TranslationServer.translate("Barrier after the crossing")
		"signal":
			return TranslationServer.translate("Signal")
		"kilometre":
			return TranslationServer.translate("Kilometre post")
		"hectometre":
			return TranslationServer.translate("Hectometre post")
		"shelter":
			return TranslationServer.translate("Shelter %s") % tail
		"light":
			return TranslationServer.translate("Light %s") % tail
		"clock":
			return TranslationServer.translate("Clock %s") % tail
		"display":
			return TranslationServer.translate("Display %s") % tail
		"bench":
			return TranslationServer.translate("Bench %s") % tail
		"bin":
			return TranslationServer.translate("Bin %s") % tail
		"speed":
			return TranslationServer.translate("Speed board")
		"warning":
			return TranslationServer.translate("Speed warning board")
		"gradient":
			return TranslationServer.translate("Gradient board")
		"station_name":
			return TranslationServer.translate("Station name board")
	return slot


## The SHA-256 of the rule an `object.list` generator runs: its spec's rule, which the backend stores as the hash, else its `ref`.
static func rule_sha(generator: Dictionary) -> String:
	var spec: Dictionary = generator.get("spec", {}) if generator.get("spec") is Dictionary else {}
	return String(spec.get("rule", generator.get("ref", "")))


## Whether `generator` (an `object.list` generator) runs a rule.
static func is_rule_generator(generator: Dictionary) -> bool:
	var spec: Dictionary = generator.get("spec", {}) if generator.get("spec") is Dictionary else {}
	return String(spec.get("kind", "")) == "rule"


## The design a slot stands on: a level crossing's part on its road or its first track, any other slot on the design its key names.
static func slot_design(slot: String) -> String:
	var role := slot.get_slice("@", 0)
	var rest := slot.get_slice("@", 1).get_slice(":", 0)
	if rest.contains("+"):
		return rest.get_slice("+", 1) if ON_ROAD.has(role) else rest.get_slice("+", 0)
	return rest
