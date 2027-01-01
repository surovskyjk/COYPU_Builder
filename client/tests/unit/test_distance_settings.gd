extends GdUnitTestSuite
## The settings of the drawing distance and of VR's table (T-340): kept for the next start, damaged values ignored, and their controls.

const _PATH := "user://test_distance_settings.cfg"


func after_test() -> void:
	if FileAccess.file_exists(_PATH):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_PATH))


func test_the_defaults() -> void:
	var settings := UserSettings.new()
	for mode in DrawDistance.MODES:
		assert_int(settings.draw_distance_m(mode)).append_failure_message("%s: as far as before there was a choice" % mode).is_equal(20000)
	assert_int(settings.table_closest()).is_equal(10)
	assert_bool(settings.xr_flag(&"table_edge")).is_true()


## Acceptance 8.
func test_the_choices_are_back_after_a_restart() -> void:
	var settings := UserSettings.new(_PATH)
	settings.set_draw_distance_m(DrawDistance.CAB, 2750.4)
	settings.set_draw_distance_m(DrawDistance.TABLE, 9.0e9)
	settings.set_draw_distance_m(&"moon", 3000.0)
	settings.set_draw_distance_m(DrawDistance.VIEW, NAN)
	settings.set_table_closest(50)
	settings.set_table_closest(37)
	settings.set_xr_flag(&"table_edge", false)
	settings.save()
	var again := UserSettings.new(_PATH)
	assert_int(again.draw_distance_m(DrawDistance.CAB)).is_equal(2750)
	assert_int(again.draw_distance_m(DrawDistance.TABLE)).is_equal(DrawDistance.MOST_M)
	assert_int(again.draw_distance_m(DrawDistance.VIEW)).is_equal(20000)
	assert_int(again.table_closest()).is_equal(50)
	assert_bool(again.xr_flag(&"table_edge")).is_false()


func test_damaged_values_are_ignored() -> void:
	var file := FileAccess.open(_PATH, FileAccess.WRITE)
	file.store_string("[view]\ndraw_distance_cab=\"far\"\ndraw_distance_walk=-3\ndraw_distance_view=1500\n[xr]\ntable_closest=1\n")
	file.close()
	var settings := UserSettings.new(_PATH)
	assert_int(settings.draw_distance_m(DrawDistance.CAB)).is_equal(20000)
	assert_int(settings.draw_distance_m(DrawDistance.WALK)).is_equal(20000)
	assert_int(settings.draw_distance_m(DrawDistance.VIEW)).is_equal(1500)
	assert_int(settings.table_closest()).is_equal(10)


func test_the_box_shows_and_keeps_a_distance() -> void:
	var settings := UserSettings.new()
	var box: DrawDistanceBox = auto_free(DrawDistanceBox.new())
	add_child(box)
	box.bind(settings)
	assert_int(box.choice(DrawDistance.CAB).selected).is_equal(2)
	box.choice(DrawDistance.CAB).item_selected.emit(0)
	assert_int(settings.draw_distance_m(DrawDistance.CAB)).is_equal(DrawDistance.NEAR_M)
	assert_float(box.field(DrawDistance.CAB).value()).is_equal(1500.0)
	_type(box.field(DrawDistance.CAB), "3200")
	box.field(DrawDistance.CAB).text_submitted.emit("3200")
	assert_int(settings.draw_distance_m(DrawDistance.CAB)).is_equal(3200)
	assert_int(box.choice(DrawDistance.CAB).selected).append_failure_message("no preset: own distance").is_equal(3)


## Types `text` into `field` a character at a time, as the keyboard does.
static func _type(field: NumberField, text: String) -> void:
	field.text = ""
	for length in range(1, text.length() + 1):
		field.text = text.left(length)
		field.text_changed.emit(field.text)


## The numbers passed on the way to a distance never count: typing 5000 once freed the land beyond 500 m, and 30000 kept 3000 while the
## field showed 30000. Enter and leaving the field take the whole number, and the field shows what holds.
func test_a_typed_distance_counts_when_it_is_whole() -> void:
	var settings := UserSettings.new()
	var box: DrawDistanceBox = auto_free(DrawDistanceBox.new())
	add_child(box)
	box.bind(settings)
	var passed: Array[int] = []
	settings.changed.connect(func() -> void: passed.append(settings.draw_distance_m(DrawDistance.VIEW)))
	var field := box.field(DrawDistance.VIEW)
	for case: Array in [["5000", 5000], ["30000", 20000], ["120", 500], ["", 500], ["abc", 500], ["2750", 2750]]:
		for signal_name: StringName in [&"text_submitted", &"focus_exited"]:
			settings.set_draw_distance_m(DrawDistance.VIEW, 1000 if case[0] != "" and case[0] != "abc" else 500)
			passed.clear()
			_type(field, case[0])
			if case[0] == "":
				field.text_changed.emit("")
			assert_array(passed).append_failure_message("while %s is typed" % case[0]).is_empty()
			if signal_name == &"text_submitted":
				field.text_submitted.emit(field.text)
			else:
				field.focus_exited.emit()
			assert_int(settings.draw_distance_m(DrawDistance.VIEW)).append_failure_message("%s, %s" % [case[0], signal_name]).is_equal(case[1])
			assert_str(field.text).append_failure_message("%s, %s" % [case[0], signal_name]).is_equal(str(case[1]))
