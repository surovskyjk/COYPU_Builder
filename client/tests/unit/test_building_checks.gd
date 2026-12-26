extends GdUnitTestSuite
## T-285 in the client: each building-rule check's name and sentence, its value with its unit, and the rule-pack menu, which lists
## the packs shipped with their sources apart from the examples.

const _CHECKS: Array[String] = [
	"track_spacing.station_min", "radius.station.min", "radius.at_platform.min", "gradient.station.max", "gradient.at_platform.max",
	"platform.edge_height", "platform.edge_offset", "ballast.depth", "ballast.crown", "free_space.obstacle", "track_end.buffer_stop",
	"crossing.speed", "crossing.protection", "crossing.angle", "crossing.road_width", "crossing.road_gradient",
	"crossing.equipment_distance", "track.welded_radius",
]
const _ARGS := {"design": "d-1", "at": 1234.5, "other": "d-2", "object": "o-1", "road": "r-1", "bound": "min", "reach": 10.0}


func before_test() -> void:
	Fmt.set_decimal_separator("")


func _item(check: String, value: float, limit: float, unit: String, args := _ARGS) -> Dictionary:
	return {"check": check, "key": "check." + check, "args": args, "value": value, "limit": limit, "unit": unit, "message": "english"}


func test_every_check_has_a_name_and_a_sentence_with_every_place_filled() -> void:
	for check: String in _CHECKS:
		assert_str(ChecksSession.check_title(check)).append_failure_message(check).is_not_equal(check)
		var sentence := ChecksSession.sentence(_item(check, 1.0, 2.0, "m"))
		assert_str(sentence).append_failure_message(check).is_not_equal("english")
		assert_bool(sentence.contains("{") or sentence.is_empty()).append_failure_message(sentence).is_false()
	assert_str(ChecksSession.check_title("unknown.check")).is_equal("unknown.check")


func test_welded_rail_says_which_sleepers_need_an_anchor() -> void:
	for note: String in ["anchor_1:every sleeper", "anchor_2:every second sleeper", "anchor_3:every third sleeper"]:
		var item := _item("track.welded_radius", 250.0, 290.0, "m")
		item["key"] = "check.track.welded_radius." + note.get_slice(":", 0)
		assert_str(ChecksSession.sentence(item)).contains(note.get_slice(":", 1)).contains(Fmt.station(1234.5))
	assert_str(ChecksSession.value_text(_item("track.welded_radius", 189.9, 190.0, "m"))).is_equal("189.9 m, limit 190 m")


func test_the_least_radii_name_the_sleepers_they_belong_to_and_those_laid() -> void:
	var item := _item("track.welded_radius", 667.0, 0.0, "mm", {"design": "d", "at": 0.0, "region": 2, "own_sleeper": "concrete_mono",
		"own_spacing_mm": 600.0, "own_rail": "rail_heavy", "sleeper": "timber", "spacing_mm": 667.0, "rail": "rail_medium"})
	item["key"] = "check.track.welded_radius.other_sleepers"
	item["limit"] = null
	assert_str(ChecksSession.sentence(item)).is_equal(
		"The least radii of region 2 belong to concrete sleepers 600 mm apart with the heavy rail; check them for "
		+ "timber sleepers 667 mm apart with the medium rail")
	assert_str(ChecksSession.value_text(item)).is_equal("667.0 mm")


func test_a_sentence_names_the_station_and_the_road() -> void:
	assert_str(ChecksSession.sentence(_item("crossing.protection", 80.0, 60.0, "km/h"))).is_equal(
		"The crossing with r-1 at %s needs lights or barriers at this line speed" % Fmt.station(1234.5))
	var high := _ARGS.duplicate()
	high["bound"] = "max"
	assert_str(ChecksSession.sentence(_item("platform.edge_height", 0.6, 0.55, "m", high))).contains("too high above the rail")
	assert_str(ChecksSession.sentence(_item("platform.edge_height", 0.5, 0.55, "m"))).contains("too low above the rail")


func test_a_value_shows_with_the_decimals_that_tell_it_from_its_limit() -> void:
	assert_str(ChecksSession.value_text(_item("platform.edge_offset", 1.669, 1.67, "m"))).is_equal("1.669 m, limit 1.67 m")
	assert_str(ChecksSession.value_text(_item("crossing.angle", 74.99, 75.0, "°"))).is_equal("74.99°, limit 75°")
	assert_str(ChecksSession.value_text(_item("crossing.speed", 161.0, 160.0, "km/h"))).is_equal("161 km/h, limit 160 km/h")
	assert_str(ChecksSession.value_text(_item("gradient.station.max", 2.51, 2.5, "‰"))).is_equal("2.51 ‰, limit 2.5 ‰")
	assert_str(ChecksSession.value_text(_item("radius.station.min", 499.9, 500.0, "m"))).is_equal("499.9 m, limit 500 m")
	assert_str(ChecksSession.value_text(_item("track_end.buffer_stop", 0.0, 1.0, ""))).is_empty()


func test_the_row_of_a_track_end_shows_no_empty_part() -> void:
	var item := _item("track_end.buffer_stop", 0.0, 1.0, "")
	item["s_from"] = 300.0
	item["s_to"] = 300.0
	assert_str(IssueList.row_line(item, {"d-1": "Siding"})).ends_with("Siding · " + Fmt.station(300.0))


func test_the_menu_lists_the_bundled_packs_between_the_projects_and_the_examples() -> void:
	var checks: ChecksSession = auto_free(ChecksSession.new())
	checks._rule_packs = [
		_pack("Example", "builtin", "a"), _pack("Czech", ChecksSession.BUNDLED, "b"), _pack("Mine", "project", "c"),
		_pack("Tram", ChecksSession.BUNDLED, "d", "light_rail_tram"),
	] as Array[Dictionary]
	checks._active = [{"mode": "heavy_rail", "hash": "b", "name": "Czech"}] as Array[Dictionary]
	add_child(checks)
	var group: ChecksGroup = auto_free(ChecksGroup.new())
	add_child(group)
	group.setup(checks)
	var picker := group.pack_choice()
	var shown := PackedStringArray()
	for index in picker.item_count:
		shown.append(("[%s]" % picker.get_item_text(index)) if picker.is_item_separator(index) else picker.get_item_text(index))
	assert_array(Array(shown).slice(0, 7)).is_equal([
		"No rule pack", "[The project's packs]", "Mine", "[Bundled packs (values with sources)]", "Czech",
		"[Example packs (made-up values)]", "Example",
	])
	assert_str(picker.get_item_text(picker.selected)).is_equal("Czech")
	assert_int(checks.example_packs().size()).is_equal(1)


func _pack(pack_name: String, source: String, digest: String, mode := "heavy_rail") -> Dictionary:
	return {"name": pack_name, "source": source, "hash": digest, "modes": [mode], "error": null, "active_for": []}
