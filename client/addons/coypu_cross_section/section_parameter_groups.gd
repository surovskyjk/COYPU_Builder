class_name SectionParameterGroups
extends RefCounted
## The plain names of the section parameters and the groups they stand in (T-321, contract 4), one table for every form that lists them: the
## region's parameters ([RegionParameters]) and the section's own ([SectionParameterForm]). A row names the parameter as the file does, its
## group and its title; the order of the rows is the order in a group, the values an engineer changes first standing first and the ones the
## file computes from others last. A parameter the table does not know goes to *Other* under its name in the file.

const TRACK := &"track"
const BALLAST := &"ballast"
const TWO_TRACKS := &"two_tracks"
const FORMATION := &"formation"
const SLOPES := &"slopes"
const OTHER := &"other"
const ORDER: Array[StringName] = [TRACK, BALLAST, TWO_TRACKS, FORMATION, SLOPES, OTHER]
## The parameters that take a name of the section contract instead of a number: they cannot change gradually.
const TYPES: Array[String] = ["sleeper_type", "fastening_type", "rail_profile"]
## The parameters that are switched on and off with 1 and 0.
const SWITCHES: Array[String] = ["welded_rail"]
const BED_SPLIT := "bed_split"
const WELDED_RAIL := "welded_rail"
const TRACK_SPACING := "track_spacing"
## What a section works out from its other parameters: shown under *Computed values* of its group, since a region sets the others.
const HELPERS: Array[String] = ["rail_head_half", "sleeper_top_depth", "sleeper_bottom_depth", "ballast_toe", "ballast_toe_depth", "toe_out", "toe_out_2",
	"toe_l", "toe_r", "toe_basic", "toe_basic_l", "toe_basic_r", "toe_more_l", "toe_more_r", "changes", "widened", "raised", "changes_2",
	"widened_2", "raised_2", "wider_l", "wider_r", "higher_l",
	"higher_r", "mid", "beds_apart", "crown_in", "edge_in_l", "edge_in_r",
	"wider_in_l", "wider_in_r", "raised_in_l", "raised_in_r", "higher_in_l", "higher_in_r", "crown_back", "slope_in",
	"formation_edge_depth", "edge_l", "edge_r", "edge_out", "edge_out_2", "fall_here", "rise_l", "rise_r", "trough_basic", "trough_inner", "trough_outer"]

static var _table := {}  # name -> [group, title, place]
static var _locale := ""


static func group_title(group: StringName) -> String:
	match group:
		TRACK:
			return TranslationServer.translate("Track", "a group of section parameters")
		BALLAST:
			return TranslationServer.translate("Ballast bed")
		TWO_TRACKS:
			return TranslationServer.translate("Two tracks")
		FORMATION:
			return TranslationServer.translate("Formation")
		SLOPES:
			return TranslationServer.translate("Slopes and ditches")
	return TranslationServer.translate("Other", "a group of section parameters")


static func is_known(parameter: String) -> bool:
	return _rows().has(parameter)


static func is_helper(parameter: String) -> bool:
	return HELPERS.has(parameter)


static func group_of(parameter: String) -> StringName:
	return (_rows().get(parameter, [OTHER]) as Array)[0]


## The plain title of `parameter`, or its name in the file when the table does not know it.
static func title_of(parameter: String) -> String:
	var row: Array = _rows().get(parameter, [])
	return String(row[1]) if not row.is_empty() else parameter


## `names` (a section's parameters, in the file's order) by group: an array of `[group, names]` in [constant ORDER], without empty groups.
## The names the table knows stand in its order, the others after them in the file's.
static func grouped(names: Array) -> Array:
	var rows := _rows()
	var by_group := {}
	for i in names.size():
		var parameter := String(names[i])
		var group := group_of(parameter)
		var place := int((rows[parameter] as Array)[2]) if rows.has(parameter) else rows.size() + i
		if not by_group.has(group):
			by_group[group] = []
		(by_group[group] as Array).append([place, parameter])
	var out: Array = []
	for group in ORDER:
		if not by_group.has(group):
			continue
		var held: Array = by_group[group]
		held.sort_custom(func(a: Array, b: Array) -> bool: return int(a[0]) < int(b[0]))
		out.append([group, held.map(func(entry: Array) -> String: return String(entry[1]))])
	return out


## Whether `parameter` is found by `words`: each word stands in its title, its name or its group's title, whatever its case and accents.
static func matches(parameter: String, words: String) -> bool:
	var text := _plain("%s %s %s" % [title_of(parameter), parameter, group_title(group_of(parameter))])
	for word in _plain(words).split(" ", false):
		if not text.contains(word):
			return false
	return true


static func _plain(text: String) -> String:
	var out := text.to_lower()
	const FROM := "áčďéěíňóřšťúůýž"
	const TO := "acdeeinorstuuyz"
	for i in FROM.length():
		out = out.replace(FROM[i], TO[i])
	return out


static func _rows() -> Dictionary:
	var locale := TranslationServer.get_locale()
	if _table.is_empty() or locale != _locale:
		_locale = locale
		_table = {}
		for entry: Array in _entries():
			_table[String(entry[0])] = [entry[1], String(entry[2]), _table.size()]
	return _table


static func _entries() -> Array:
	return [
		["gauge", TRACK, TranslationServer.translate("Track gauge")],
		["rail_profile", TRACK, TranslationServer.translate("Rail type")],
		["rail_height", TRACK, TranslationServer.translate("Rail height")],
		["rail_head_width", TRACK, TranslationServer.translate("Rail head width")],
		["rail_foot_width", TRACK, TranslationServer.translate("Rail foot width")],
		["rail_mass_per_m", TRACK, TranslationServer.translate("Rail mass per metre")],
		["fastening_type", TRACK, TranslationServer.translate("Fastening type")],
		["fastening_height", TRACK, TranslationServer.translate("Fastening height")],
		["sleeper_type", TRACK, TranslationServer.translate("Sleeper type")],
		["sleeper_length", TRACK, TranslationServer.translate("Sleeper length")],
		["sleeper_half_length", TRACK, TranslationServer.translate("Half of the sleeper length")],
		["sleeper_spacing", TRACK, TranslationServer.translate("Sleeper spacing")],
		["sleeper_width", TRACK, TranslationServer.translate("Sleeper width")],
		["sleeper_height", TRACK, TranslationServer.translate("Sleeper height")],
		["sleeper_mass", TRACK, TranslationServer.translate("Sleeper mass")],
		["rail_head_half", TRACK, TranslationServer.translate("Rail to track axis")],
		["sleeper_top_depth", TRACK, TranslationServer.translate("Sleeper top below rail")],
		["sleeper_bottom_depth", TRACK, TranslationServer.translate("Sleeper bottom below rail")],
		["welded_rail", BALLAST, TranslationServer.translate("Welded rail")],
		["ballast_crown", BALLAST, TranslationServer.translate("Crown width from axis")],
		["ballast_shoulder", BALLAST, TranslationServer.translate("Crown beyond sleeper")],
		["ballast_slope", BALLAST, TranslationServer.translate("Ballast slope")],
		["ballast_run", BALLAST, TranslationServer.translate("Ballast slope, run per rise")],
		["ballast_min_depth", BALLAST, TranslationServer.translate("Ballast under the sleeper")],
		["ballast_depth", BALLAST, TranslationServer.translate("Bed bottom below rail")],
		["ballast_top_depth", BALLAST, TranslationServer.translate("Crown below rail")],
		["bed_widening", BALLAST, TranslationServer.translate("Bed wider in curves by")],
		["bed_heaping", BALLAST, TranslationServer.translate("Bed edge raised in curves by")],
		["bed_run_out", BALLAST, TranslationServer.translate("Change of shape over")],
		["radius_basic", BALLAST, TranslationServer.translate("Basic bed from radius")],
		["radius_widened", BALLAST, TranslationServer.translate("Widened bed from radius")],
		["radius_heaped", BALLAST, TranslationServer.translate("No anchors from radius")],
		["radius_anchor_3", BALLAST, TranslationServer.translate("Anchor every 3rd, from")],
		["radius_anchor_2", BALLAST, TranslationServer.translate("Anchor every 2nd, from")],
		["radius_anchor_1", BALLAST, TranslationServer.translate("Anchor every one, from")],
		["radius_steel_y", BALLAST, TranslationServer.translate("Steel Y sleepers, from")],
		["ballast_toe", BALLAST, TranslationServer.translate("Bed foot from axis")],
		["ballast_toe_depth", BALLAST, TranslationServer.translate("Bed foot below rail")],
		["toe_out", BALLAST, TranslationServer.translate("Outer foot from axis")],
		["toe_l", BALLAST, TranslationServer.translate("Left foot from axis")],
		["toe_r", BALLAST, TranslationServer.translate("Right foot from axis")],
		["toe_out_2", BALLAST, TranslationServer.translate("Outer foot, second track")],
		["toe_basic", BALLAST, TranslationServer.translate("Foot of the basic bed")],
		["toe_basic_l", BALLAST, TranslationServer.translate("Left foot, basic bed")],
		["toe_basic_r", BALLAST, TranslationServer.translate("Right foot, basic bed")],
		["changes", BALLAST, TranslationServer.translate("Changes in curves (0 or 1)")],
		["widened", BALLAST, TranslationServer.translate("Widened here by")],
		["raised", BALLAST, TranslationServer.translate("Raised here by")],
		["wider_l", BALLAST, TranslationServer.translate("Left crown wider by")],
		["wider_r", BALLAST, TranslationServer.translate("Right crown wider by")],
		["higher_l", BALLAST, TranslationServer.translate("Left edge raised by")],
		["higher_r", BALLAST, TranslationServer.translate("Right edge raised by")],
		["toe_more_l", BALLAST, TranslationServer.translate("Left foot further out by")],
		["toe_more_r", BALLAST, TranslationServer.translate("Right foot further out by")],
		["track_spacing", TWO_TRACKS, TranslationServer.translate("Track spacing")],
		["bed_split", TWO_TRACKS, TranslationServer.translate("Beds apart (0 to 1)")],
		["common_bed_to", TWO_TRACKS, TranslationServer.translate("One bed up to spacing")],
		["mid", TWO_TRACKS, TranslationServer.translate("Middle between the tracks")],
		["changes_2", TWO_TRACKS, TranslationServer.translate("Second track changes (0 or 1)")],
		["widened_2", TWO_TRACKS, TranslationServer.translate("Second track wider by")],
		["raised_2", TWO_TRACKS, TranslationServer.translate("Second track raised by")],
		["beds_apart", TWO_TRACKS, TranslationServer.translate("Beds apart (0 or 1)")],
		["crown_in", TWO_TRACKS, TranslationServer.translate("Inner crown from axis")],
		["edge_in_l", TWO_TRACKS, TranslationServer.translate("Inner edge, this track")],
		["edge_in_r", TWO_TRACKS, TranslationServer.translate("Inner edge, second track")],
		["wider_in_l", TWO_TRACKS, TranslationServer.translate("Inner crown wider, this track")],
		["wider_in_r", TWO_TRACKS, TranslationServer.translate("Inner crown wider, second track")],
		["raised_in_l", TWO_TRACKS, TranslationServer.translate("Rise in the curve, this track")],
		["raised_in_r", TWO_TRACKS, TranslationServer.translate("Rise in the curve, second track")],
		["higher_in_l", TWO_TRACKS, TranslationServer.translate("Inner edge raised, this track")],
		["higher_in_r", TWO_TRACKS, TranslationServer.translate("Inner edge raised, second track")],
		["crown_back", TWO_TRACKS, TranslationServer.translate("Inner crowns drawn back")],
		["slope_in", TWO_TRACKS, TranslationServer.translate("Inner slopes drawn over")],
		["formation_half_width", FORMATION, TranslationServer.translate("Half of the formation width")],
		["edge_outer", FORMATION, TranslationServer.translate("Outer edge, least width")],
		["edge_high", FORMATION, TranslationServer.translate("Higher edge from axis")],
		["edge_low", FORMATION, TranslationServer.translate("Lower edge from axis")],
		["cess_min", FORMATION, TranslationServer.translate("Path width, at least")],
		["formation_crossfall", FORMATION, TranslationServer.translate("Formation crossfall")],
		["crossfall", FORMATION, TranslationServer.translate("Crossfall")],
		["fall", FORMATION, TranslationServer.translate("Falls to (1 right, −1 left)")],
		["sub_ballast", FORMATION, TranslationServer.translate("Sub-ballast thickness")],
		["formation_depth", FORMATION, TranslationServer.translate("Formation below rail")],
		["formation_edge_depth", FORMATION, TranslationServer.translate("Formation edge below rail")],
		["edge_l_basic", FORMATION, TranslationServer.translate("Left edge, least width")],
		["basic_l", FORMATION, TranslationServer.translate("Left edge, basic width")],
		["basic_r", FORMATION, TranslationServer.translate("Right edge, basic width")],
		["edge_l", FORMATION, TranslationServer.translate("Left edge from axis")],
		["edge_r", FORMATION, TranslationServer.translate("Right edge from axis")],
		["edge_out", FORMATION, TranslationServer.translate("Outer edge from axis")],
		["edge_out_2", FORMATION, TranslationServer.translate("Outer edge, second track")],
		["fall_here", FORMATION, TranslationServer.translate("Fall at this station")],
		["rise_l", FORMATION, TranslationServer.translate("Rise to the left")],
		["rise_r", FORMATION, TranslationServer.translate("Rise to the right")],
		["cut_slope", SLOPES, TranslationServer.translate("Cut slope")],
		["fill_slope", SLOPES, TranslationServer.translate("Fill slope")],
		["fill_break_height", SLOPES, TranslationServer.translate("Fill slope changes at height")],
		["fill_lower_slope", SLOPES, TranslationServer.translate("Fill slope below that")],
		["berm_every", SLOPES, TranslationServer.translate("Berm every")],
		["berm_width", SLOPES, TranslationServer.translate("Berm width")],
		["ditch_width", SLOPES, TranslationServer.translate("Ditch bottom width")],
		["ditch_depth", SLOPES, TranslationServer.translate("Ditch depth")],
		["ditch_side", SLOPES, TranslationServer.translate("Ditch side slope")],
		["ditch_slope_in", SLOPES, TranslationServer.translate("Ditch slope, track side")],
		["ditch_slope_out", SLOPES, TranslationServer.translate("Ditch slope, outer side")],
		["topsoil", SLOPES, TranslationServer.translate("Topsoil stripped")],
		["topsoil_depth", SLOPES, TranslationServer.translate("Topsoil stripped")],
		["cable_offset", OTHER, TranslationServer.translate("Cable trough from axis")],
		["trough_width", OTHER, TranslationServer.translate("Cable trough width")],
		["trough_depth", OTHER, TranslationServer.translate("Cable trough depth")],
		["trough_gap", OTHER, TranslationServer.translate("Gap from bed to trough")],
		["trough_basic", OTHER, TranslationServer.translate("Trough beside the basic bed")],
		["trough_inner", OTHER, TranslationServer.translate("Trough, inner side")],
		["trough_outer", OTHER, TranslationServer.translate("Trough, outer side")],
		["platform_height", OTHER, TranslationServer.translate("Platform height")],
		["platform_edge", OTHER, TranslationServer.translate("Platform edge from axis")],
		["platform_width", OTHER, TranslationServer.translate("Platform width")],
		["platform_back", OTHER, TranslationServer.translate("Platform back from axis")],
		["slab_half_width", OTHER, TranslationServer.translate("Half of the slab width")],
		["grass_half_width", OTHER, TranslationServer.translate("Half of the grass width")],
		["grass_depth", OTHER, TranslationServer.translate("Grass depth")],
		["lane_width", OTHER, TranslationServer.translate("Lane width")],
		["lane_half_width", OTHER, TranslationServer.translate("Lane edge from axis")],
		["lane_crossfall", OTHER, TranslationServer.translate("Lane crossfall")],
		["lane_drop", OTHER, TranslationServer.translate("Lane edge below the slab")],
		["shoulder_width", OTHER, TranslationServer.translate("Shoulder width")],
		["shoulder_crossfall", OTHER, TranslationServer.translate("Shoulder crossfall")],
		["shoulder_drop", OTHER, TranslationServer.translate("Shoulder edge below the road")],
		["pavement_depth", OTHER, TranslationServer.translate("Pavement depth")],
	]


## The plain name of an area of a cross-section by its code (`areas` of the section file).
static func area_title(code: String) -> String:
	match code:
		"ballast":
			return TranslationServer.translate("Ballast bed")
		"ballast_2":
			return TranslationServer.translate("Ballast bed, second track")
		"sub_ballast":
			return TranslationServer.translate("Sub-ballast")
		"cable_trough":
			return TranslationServer.translate("Cable trough")
		"carriageway":
			return TranslationServer.translate("Carriageway")
		"grass":
			return TranslationServer.translate("Grass")
		"platform":
			return TranslationServer.translate("Platform")
		"slab":
			return TranslationServer.translate("Slab")
	return code
