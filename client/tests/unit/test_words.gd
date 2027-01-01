extends GdUnitTestSuite
## The words and signs of the COYPU manual (T-346).


func test_a_shown_number_has_the_minus_sign_and_a_machine_number_the_hyphen() -> void:
	assert_str(Fmt.number(-2.5, 1)).is_equal("−2.5")
	assert_str(Fmt.number(-2.5, 1, true)).is_equal("-2.5")
	assert_str(Fmt.number(-0.001, 1)).is_equal("0.0")
	assert_str(Fmt.count(-2140)).is_equal("−2140")
	assert_str(Fmt.count(-2140, true)).is_equal("−2 140")


func test_a_shown_negative_number_typed_back_gives_the_same_value() -> void:
	assert_float(NumberField.plain(Fmt.number(-2.5, 1)).to_float()).is_equal(-2.5)
	assert_float(Fmt.parse_station(Fmt.station(-120.0))).is_equal_approx(-120.0, 1e-6)
	assert_float(SectionValues.number_of(SectionValues.stored(Fmt.number(-1.75, 2) + " m"))).is_equal_approx(-1.75, 1e-9)


func test_a_built_in_junction_is_named_in_words() -> void:
	for case: Array in [
		["heavy_rail_turnout_r300_1in9", "turnout", "Turnout 1:9-300"], ["heavy_rail_turnout_r190_1in7_5", "turnout", "Turnout 1:7.5-190"],
		["heavy_rail_single_slip_1in9_r190", "single_slip", "Single slip 1:9-190"], ["heavy_rail_diamond_1in9", "diamond", "Diamond 1:9"],
		["tram_turnout_r25_1in4_metre", "turnout", "Turnout 1:4-25, metre gauge"], ["tram_turnout_r50_1in5", "turnout", "Turnout 1:5-50"],
		["tram_crossover_r50", "crossover", "Crossover R 50"], ["my_turnout_r300_1in9", "turnout", "my_turnout_r300_1in9"],
		["heavy_rail_double_slip_r300_1in9_on_concrete_bearers", "double_slip", "heavy_rail_double_slip_r300_1in9_on_concrete_bearers"],
	]:
		assert_str(JunctionMessages.family_title({"family_name": case[0], "kind": case[1]})).is_equal(case[2])


func test_the_status_bar_says_whether_the_work_is_saved() -> void:
	assert_str(UiShell.work_word({"project_id": "", "path": null, "dirty": false})).is_equal("Ready")
	assert_str(UiShell.work_word({"project_id": "a", "path": null, "dirty": false})).is_equal("Ready")
	assert_str(UiShell.work_word({"project_id": "a", "path": "a.coypub", "dirty": true})).is_equal("Not saved")
	assert_str(UiShell.work_word({"project_id": "a", "path": "a.coypub", "dirty": false})).is_equal("Saved")


func test_no_sentence_of_the_dialogs_speaks_of_the_backend() -> void:
	var allowed := ["the backend did not report a session token",
		"backend process exited before printing its port"]
	var found := PackedStringArray()
	var text := FileAccess.get_file_as_string("res://locale/coypu.pot")
	for line in text.split("\n"):
		if line.begins_with("msgid ") and line.to_lower().contains("backend") and not allowed.has(line.trim_prefix("msgid ").trim_prefix("\"").trim_suffix("\"")) \
				and not line.contains("uv sync") and not line.contains("timed out waiting"):
			found.append(line)
	assert_array(Array(found)).is_empty()
