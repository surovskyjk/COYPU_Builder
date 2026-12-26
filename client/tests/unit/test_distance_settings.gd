extends GdUnitTestSuite
## The settings of the drawing distance and of VR's table (T-340): kept for the next start, damaged values ignored, and their controls.

const _PATH := "user://test_distance_settings.cfg"


func after_test() -> void:
	if FileAccess.file_exists(_PATH):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_PATH))


func test_the_defaults() -> void:
	var settings := UserSettings.new()
	assert_int(settings.draw_distance_m(DrawDistance.VIEW)).is_equal(20000)
	assert_int(settings.draw_distance_m(DrawDistance.CAB)).is_equal(5000)
	assert_int(settings.draw_distance_m(DrawDistance.WALK)).is_equal(5000)
	assert_int(settings.draw_distance_m(DrawDistance.TABLE)).is_equal(20000)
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
	assert_int(settings.draw_distance_m(DrawDistance.CAB)).is_equal(5000)
	assert_int(settings.draw_distance_m(DrawDistance.WALK)).is_equal(5000)
	assert_int(settings.draw_distance_m(DrawDistance.VIEW)).is_equal(1500)
	assert_int(settings.table_closest()).is_equal(10)


func test_the_box_shows_and_keeps_a_distance() -> void:
	var settings := UserSettings.new()
	var box: DrawDistanceBox = auto_free(DrawDistanceBox.new())
	add_child(box)
	box.bind(settings)
	assert_int(box.choice(DrawDistance.CAB).selected).is_equal(1)
	box.choice(DrawDistance.CAB).item_selected.emit(0)
	assert_int(settings.draw_distance_m(DrawDistance.CAB)).is_equal(DrawDistance.NEAR_M)
	assert_float(box.field(DrawDistance.CAB).value()).is_equal(1500.0)
	box.field(DrawDistance.CAB).value_edited.emit(3200.0)
	assert_int(settings.draw_distance_m(DrawDistance.CAB)).is_equal(3200)
	assert_int(box.choice(DrawDistance.CAB).selected).append_failure_message("no preset: own distance").is_equal(3)
