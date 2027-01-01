extends GdUnitTestSuite
## T-352: what the command field finds, and in which order.


static func _entries(names: Array) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for each: String in names:
		out.append({"name": each})
	return out


static func _found(query: String, names: Array, limit := 9) -> Array:
	return CommandSearch.find(query, _entries(names), limit).map(func(entry: Dictionary) -> String: return entry["name"])


func test_accents_and_upper_case_do_not_matter() -> void:
	assert_str(CommandSearch.fold("Převýšení ŽŮŇ ß")).is_equal("prevyseni zun s")
	assert_array(_found("prevyseni", ["Nedostatek převýšení", "Kolej"])).is_equal(["Nedostatek převýšení"])
	assert_array(_found("PŘEV", ["Nedostatek převýšení"])).has_size(1)


func test_the_start_of_the_name_comes_first_then_the_start_of_a_word_then_the_rest() -> void:
	assert_array(_found("port", ["Support", "Import port", "Portal", "Track"])).is_equal(["Portal", "Import port", "Support"])
	assert_array(_found("port", ["Support", "Import port", "Portal"], 2)).is_equal(["Portal", "Import port"])


func test_the_accents_as_typed_come_before_the_same_letters_without() -> void:
	assert_array(_found("nást", ["Nastavení", "Nástupiště"])).is_equal(["Nástupiště", "Nastavení"])


func test_every_word_has_to_be_there_in_any_order() -> void:
	assert_array(_found("ifc exp", ["Export IFC…", "Export DXF…"])).is_equal(["Export IFC…"])
	assert_array(_found("", ["Export IFC…"])).is_empty()


func test_other_words_for_a_command_count_last() -> void:
	var entries: Array[Dictionary] = [{"name": "Crossing", "also": "Level crossing"}, {"name": "Level"}]
	var names := CommandSearch.find("level", entries, 5).map(func(entry: Dictionary) -> String: return entry["name"])
	assert_array(names).is_equal(["Level", "Crossing"])


func test_the_marks_are_where_the_words_stand() -> void:
	assert_array(CommandSearch.marks("prev", "Nedostatek převýšení")).is_equal([Vector2i(11, 4)])
	assert_array(CommandSearch.marks("exp ifc", "Export IFC…")).is_equal([Vector2i(0, 3), Vector2i(7, 3)])


func test_a_kilometre_is_read_as_a_person_types_it() -> void:
	for text: String in ["km 6.363", "6,363", "6363 m", "6363"]:
		assert_bool(absf(CommandSearch.station_of(text) - 6363.0) < 1e-6).append_failure_message(text).is_true()
	assert_float(CommandSearch.station_of("12")).is_equal(12000.0)
	assert_bool(is_nan(CommandSearch.station_of("track 2"))).is_true()
