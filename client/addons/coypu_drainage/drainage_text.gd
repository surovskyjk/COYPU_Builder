class_name DrainageText
extends RefCounted
## The words of the drainage (T-330): the kinds of links and nodes, the built-in parts, their parameters, and the bases of a level.
## Every value comes from the backend; one that it does not know shows as [constant NONE].

const NONE := "–"
const NODE_KINDS: Array[String] = ["manhole", "inlet", "soakaway", "outfall", "joint"]
## The built-in part a picker shows first for a form; the others follow by their name.
const FIRST_PARTS := {"pipe": "pipe_300", "manhole": "manhole_1000", "ditch": "ditch_trapezoid"}
const DRAWN_KINDS: Array[String] = ["pipe", "drain", "ditch", "channel", "culvert"]


static func kind_name(kind: String) -> String:
	match kind:
		"section_ditch":
			return TranslationServer.translate("Ditch of the sections")
		"ditch":
			return TranslationServer.translate("Ditch")
		"channel":
			return TranslationServer.translate("Covered channel")
		"drain":
			return TranslationServer.translate("Drain", "drainage pipe with a filter")
		"pipe":
			return TranslationServer.translate("Pipe", "drainage")
		"culvert":
			return TranslationServer.translate("Culvert")
		"manhole":
			return TranslationServer.translate("Manhole")
		"inlet":
			return TranslationServer.translate("Inlet")
		"soakaway":
			return TranslationServer.translate("Soakaway")
		"outfall":
			return TranslationServer.translate("Outfall")
		"joint":
			return TranslationServer.translate("Joint", "drainage")
	return kind


## The name of a part: a built-in one is translated, a project's own one is as it was written.
static func part_name(part: Dictionary) -> String:
	if String(part.get("source", "")) == "builtin":
		match String(part.get("name", "")):
			"channel_covered":
				return TranslationServer.translate("Covered channel")
			"ditch_catch":
				return TranslationServer.translate("Catch ditch")
			"ditch_lined":
				return TranslationServer.translate("Lined ditch")
			"ditch_trapezoid":
				return TranslationServer.translate("Trapezoidal ditch")
			"drain_150":
				return TranslationServer.translate("Drain 150")
			"inlet_500":
				return TranslationServer.translate("Inlet 500 × 500")
			"inspection_chamber_600":
				return TranslationServer.translate("Inspection chamber 600")
			"manhole_1000":
				return TranslationServer.translate("Manhole 1000")
			"outfall_headwall":
				return TranslationServer.translate("Outfall with a headwall")
			"outfall_open":
				return TranslationServer.translate("Open outfall")
			"pipe_200":
				return TranslationServer.translate("Pipe 200")
			"pipe_300":
				return TranslationServer.translate("Pipe 300")
			"pipe_500":
				return TranslationServer.translate("Pipe 500")
			"soakaway_crates":
				return TranslationServer.translate("Soakaway")
	var title := String(part.get("title", ""))
	return title if not title.is_empty() else String(part.get("name", ""))


static func parameter_name(parameter: String) -> String:
	match parameter:
		"base_m":
			return TranslationServer.translate("Base thickness [m]")
		"bed_m":
			return TranslationServer.translate("Bed under it [m]")
		"bottom_width_m":
			return TranslationServer.translate("Bottom width [m]")
		"cover_m":
			return TranslationServer.translate("Cover thickness [m]")
		"depth_m":
			return TranslationServer.translate("Depth [m]")
		"filter_top_m":
			return TranslationServer.translate("Filter below the surface [m]")
		"headwall_height_m":
			return TranslationServer.translate("Headwall height [m]")
		"headwall_thickness_m":
			return TranslationServer.translate("Headwall thickness [m]")
		"headwall_width_m":
			return TranslationServer.translate("Headwall width [m]")
		"inner_depth_m":
			return TranslationServer.translate("Inner depth [m]")
		"inner_diameter_m":
			return TranslationServer.translate("Inner diameter [m]")
		"inner_length_m":
			return TranslationServer.translate("Inner length [m]")
		"inner_width_m":
			return TranslationServer.translate("Inner width [m]")
		"length_m":
			return TranslationServer.translate("Length [m]")
		"lining_m":
			return TranslationServer.translate("Lining thickness [m]")
		"porosity":
			return TranslationServer.translate("Share of voids")
		"slope_left":
			return TranslationServer.translate("Left slope, 1 : n")
		"slope_right":
			return TranslationServer.translate("Right slope, 1 : n")
		"sump_m":
			return TranslationServer.translate("Sump below the invert [m]")
		"surround_m":
			return TranslationServer.translate("Surround over it [m]")
		"trench_width_m":
			return TranslationServer.translate("Trench width [m]")
		"wall_m":
			return TranslationServer.translate("Wall thickness [m]")
		"width_m":
			return TranslationServer.translate("Width [m]")
	return parameter


## What a level's value is measured from.
static func basis_name(basis: String) -> String:
	match basis:
		"absolute":
			return TranslationServer.translate("Height above sea level")
		"track":
			return TranslationServer.translate("Over the track's level")
		"ditch":
			return TranslationServer.translate("Over the section's ditch")
		"surface":
			return TranslationServer.translate("Over the ground")
	return basis


## Why a value is not known.
static func reason_text(reason: String) -> String:
	match reason:
		"lost_track":
			return TranslationServer.translate("Its track, or its station on it, is gone.")
		"no_corridor":
			return TranslationServer.translate("Its level comes from the section's ditch. Build the corridor to see it.")
		"no_ditch":
			return TranslationServer.translate("The section has no ditch here.")
		"no_culvert":
			return TranslationServer.translate("Its culvert is gone.")
	return ""


static func level(value: Variant) -> String:
	return NONE if value == null else Fmt.length_m(float(value), 3)


static func length(value: Variant) -> String:
	return NONE if value == null else Fmt.length_m(float(value), 1)


static func gradient(value: Variant) -> String:
	return NONE if value == null else TranslationServer.translate("%s ‰") % Fmt.number(float(value), 1)


## "1.10 to 2.35 m", the least and the greatest depth of a link.
static func depths(row: Dictionary) -> String:
	if row.get("depth_min") == null or row.get("depth_max") == null:
		return NONE
	return TranslationServer.translate("%s to %s") % [Fmt.length_m(float(row["depth_min"])), Fmt.length_m(float(row["depth_max"]))]


## The part of `parts` with the SHA-256 `sha256`, or an empty dictionary.
static func part_of(parts: Array, sha256: String) -> Dictionary:
	for part: Dictionary in parts:
		if String(part["sha256"]) == sha256:
			return part
	return {}


## The parts of `form` for a picker: `[sha256, title]`, the usual one first.
static func part_entries(parts: Array, form: String) -> Array:
	var entries: Array = []
	for part: Dictionary in parts:
		if String(part["form"]) != form:
			continue
		var entry := [String(part["sha256"]), part_name(part)]
		if String(part["name"]) == String(FIRST_PARTS.get(form, "")):
			entries.push_front(entry)
		else:
			entries.append(entry)
	return entries


static func kind_entries(kinds: Array[String]) -> Array:
	return kinds.map(func(kind: String) -> Array: return [kind, kind_name(kind)])
