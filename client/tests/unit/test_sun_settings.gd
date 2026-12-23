extends GdUnitTestSuite
## The settings' sun control (T-234, criterion 5): a typed UTC time is sent on Set or Enter and nothing else is, a blank one is
## not sent, and the answer shows the local time, the elevation and the grid azimuth through Fmt and tr().


func test_a_typed_sun_time_is_sent_on_set_and_a_blank_one_is_not() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	var sent := []
	dialog.sun_time_chosen.connect(func(utc: String) -> void: sent.append(utc))
	dialog._sun_time.text = "   "
	dialog.choose_sun_time()
	assert_int(sent.size()).is_equal(0)
	dialog._sun_time.text = " 2026-06-21T11:00:00Z "
	dialog.choose_sun_time()
	assert_int(sent.size()).is_equal(1)
	assert_str(String(sent[0])).is_equal("2026-06-21T11:00:00Z")


func test_enter_in_the_sun_field_sends_the_same_time() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	var sent := []
	dialog.sun_time_chosen.connect(func(utc: String) -> void: sent.append(utc))
	dialog._sun_time.text = "2026-06-21T17:00:00Z"
	dialog._sun_time.text_submitted.emit(dialog._sun_time.text)
	assert_int(sent.size()).is_equal(1)
	assert_str(String(sent[0])).is_equal("2026-06-21T17:00:00Z")


func test_the_answer_shows_the_local_time_the_elevation_and_the_grid_azimuth() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	var sent := []
	dialog.sun_time_chosen.connect(func(utc: String) -> void: sent.append(utc))
	dialog.show_sun({"utc": "2026-06-21T11:00:00Z", "elevation_deg": 63.23, "grid_azimuth_deg": 178.05})
	assert_int(sent.size()).is_equal(0)
	assert_str(dialog._sun_time.text).is_equal("2026-06-21T11:00:00Z")
	assert_str(dialog._sun_status.text).contains("63")
	assert_str(dialog._sun_status.text).contains("178")
	assert_str(dialog._sun_status.text).contains(Fmt.local_time("2026-06-21T11:00:00Z"))


func test_a_refused_sun_time_shows_the_backend_message() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	dialog.show_sun_refusal("the sun time is not an ISO 8601 UTC time")
	assert_str(dialog._sun_status.text).is_equal("the sun time is not an ISO 8601 UTC time")


## The note under the program paths stands under its fields, and the rows after it have their names in the first column (T-289).
func test_the_rows_after_the_program_paths_keep_the_columns() -> void:
	var dialog: SettingsDialog = auto_free(SettingsDialog.new())
	add_child(dialog)
	dialog.popup_centered(Vector2i(900, 700))
	await get_tree().process_frame
	await get_tree().process_frame
	var lefts := {}
	for label: Node in dialog.find_children("*", "Label", true, false):
		if (label as Label).text in ["Anti-aliasing", "Sun", "Sun time (UTC)"]:
			lefts[(label as Label).text] = (label as Label).global_position.x
	assert_int(lefts.size()).is_equal(3)
	assert_float(float(lefts["Sun"])).is_equal_approx(float(lefts["Anti-aliasing"]), 1.0)
	assert_float(float(lefts["Sun time (UTC)"])).is_equal_approx(float(lefts["Anti-aliasing"]), 1.0)
