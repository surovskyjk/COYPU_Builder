extends GdUnitTestSuite
## UserSettings (T-140): defaults, clamping, the file round trip and a damaged file. Files go to `user://`
## under test-only names and are removed afterwards; the real `user://settings.cfg` is never touched.

var _paths: Array[String] = []


func after_test() -> void:
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	_paths.clear()


func _temp_path() -> String:
	var path := "user://t140_settings_%d_%d.cfg" % [Time.get_ticks_usec(), _paths.size()]
	_paths.append(path)
	return path


func test_defaults() -> void:
	var settings := UserSettings.new()
	assert_str(String(settings.preset_id())).is_equal("engineering")
	assert_float(settings.panel_opacity()).is_equal_approx(1.0, 1e-6)
	assert_bool(settings.has_panel_opacity()).is_false()


func test_default_opacity_comes_from_the_current_preset() -> void:
	var settings := UserSettings.new()
	settings.set_preset_id(&"sandbox")
	assert_float(settings.panel_opacity()).is_equal_approx(0.72, 1e-6)


func test_opacity_is_clamped_to_the_allowed_range() -> void:
	var settings := UserSettings.new()
	settings.set_panel_opacity(0.1)
	assert_float(settings.panel_opacity()).is_equal_approx(0.4, 1e-6)
	settings.set_panel_opacity(3.0)
	assert_float(settings.panel_opacity()).is_equal_approx(1.0, 1e-6)
	settings.set_panel_opacity(0.65)
	assert_float(settings.panel_opacity()).is_equal_approx(0.65, 1e-6)


func test_unknown_preset_id_is_ignored() -> void:
	var settings := UserSettings.new()
	settings.set_preset_id(&"sandbox")
	settings.set_preset_id(&"retro")
	assert_str(String(settings.preset_id())).is_equal("sandbox")


func test_choices_survive_a_save_and_reload() -> void:
	var path := _temp_path()
	var settings := UserSettings.new(path)
	settings.set_preset_id(&"sandbox")
	settings.set_panel_opacity(0.55)
	assert_bool(settings.save()).is_true()

	var reloaded := UserSettings.new(path)
	assert_str(String(reloaded.preset_id())).is_equal("sandbox")
	assert_float(reloaded.panel_opacity()).is_equal_approx(0.55, 1e-6)
	assert_bool(reloaded.has_panel_opacity()).is_true()


## F416: where a project's drawings were, per project and source.
func test_the_paths_of_drawings_survive_a_save_and_the_oldest_goes_first() -> void:
	var path := _temp_path()
	var settings := UserSettings.new(path)
	settings.set_drawing_paths("p-1", "s-1", ["/plans/a \"b\".dxf", "/plans/č.dxf"])
	settings.set_drawing_paths("p-1", "s-2", ["relative.dxf"])
	settings.set_drawing_paths("not/an id", "s-2", ["/plans/a.dxf"])
	assert_bool(settings.save()).is_true()
	var reloaded := UserSettings.new(path)
	assert_array(Array(reloaded.drawing_paths("p-1", "s-1"))).is_equal(["/plans/a \"b\".dxf", "/plans/č.dxf"])
	assert_array(Array(reloaded.drawing_paths("p-1", "s-2"))).is_empty()
	for index in UserSettings.DRAWINGS_MAX:
		reloaded.set_drawing_paths("p-2", "s-%d" % index, ["/plans/%d.dxf" % index])
	assert_array(Array(reloaded.drawing_paths("p-1", "s-1"))).is_empty()
	assert_array(Array(reloaded.drawing_paths("p-2", "s-0"))).is_equal(["/plans/0.dxf"])


func test_memory_only_settings_write_nothing() -> void:
	var settings := UserSettings.new()
	settings.set_preset_id(&"sandbox")
	assert_bool(settings.save()).is_false()


func test_missing_file_gives_the_defaults() -> void:
	var settings := UserSettings.new(_temp_path())
	assert_str(String(settings.preset_id())).is_equal("engineering")
	assert_bool(settings.has_panel_opacity()).is_false()


func test_corrupt_file_gives_the_defaults() -> void:
	var path := _temp_path()
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string("[interface\npreset = {{{ not a config\n")
	file.close()
	var settings := UserSettings.new(path)
	assert_str(String(settings.preset_id())).is_equal("engineering")
	assert_bool(settings.has_panel_opacity()).is_false()


func test_wrong_value_types_are_ignored() -> void:
	var path := _temp_path()
	var config := ConfigFile.new()
	config.set_value("interface", "preset", 5)
	config.set_value("interface", "panel_opacity", "lots")
	config.save(path)
	var settings := UserSettings.new(path)
	assert_str(String(settings.preset_id())).is_equal("engineering")
	assert_bool(settings.has_panel_opacity()).is_false()


func test_stored_out_of_range_opacity_is_clamped_on_load() -> void:
	var path := _temp_path()
	var config := ConfigFile.new()
	config.set_value("interface", "preset", "sandbox")
	config.set_value("interface", "panel_opacity", 0.01)
	config.save(path)
	assert_float(UserSettings.new(path).panel_opacity()).is_equal_approx(0.4, 1e-6)


func _write_raw(path: String, text: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(text)
	file.close()


func test_file_with_lf_line_endings_loads() -> void:
	var path := _temp_path()
	_write_raw(path, "[interface]\n\npreset=\"sandbox\"\npanel_opacity=0.5\n")
	var settings := UserSettings.new(path)
	assert_str(String(settings.preset_id())).is_equal("sandbox")
	assert_float(settings.panel_opacity()).is_equal_approx(0.5, 1e-6)


func test_file_with_crlf_line_endings_loads() -> void:
	var path := _temp_path()
	_write_raw(path, "[interface]\r\n\r\npreset=\"sandbox\"\r\npanel_opacity=0.5\r\n")
	var settings := UserSettings.new(path)
	assert_str(String(settings.preset_id())).is_equal("sandbox")
	assert_float(settings.panel_opacity()).is_equal_approx(0.5, 1e-6)


func test_source_boundary_toggle_persists() -> void:
	var path := _temp_path()
	var settings := UserSettings.new(path)
	assert_bool(settings.terrain_source_boundaries()).is_false()
	settings.set_terrain_source_boundaries(true)
	assert_bool(settings.save()).is_true()
	assert_bool(UserSettings.new(path).terrain_source_boundaries()).is_true()
	settings = UserSettings.new(path)
	settings.set_terrain_source_boundaries(false)
	settings.save()
	assert_bool(UserSettings.new(path).terrain_source_boundaries()).is_false()


func test_a_damaged_boundary_value_falls_back_to_off() -> void:
	var path := _temp_path()
	_write_raw(path, "[interface]\nterrain_source_boundaries=yes please\n")
	assert_bool(UserSettings.new(path).terrain_source_boundaries()).is_false()


## T-144 A: the view's mode, quantity and scale, and the render settings, round trip through their sections.
func test_view_and_render_defaults() -> void:
	var settings := UserSettings.new()
	assert_str(String(settings.view_mode())).is_equal("realistic")
	assert_str(String(settings.view_quantity())).is_equal("curvature")
	assert_str(String(settings.view_scale())).is_equal("ramp")
	assert_int(settings.msaa()).is_equal(4)
	assert_bool(settings.taa()).is_false()


func test_view_and_render_choices_round_trip() -> void:
	var path := _temp_path()
	var settings := UserSettings.new(path)
	settings.set_view_mode(&"wireframe")
	settings.set_view_quantity(&"cant")
	settings.set_view_scale(&"limits")
	settings.set_msaa(0)
	settings.set_taa(true)
	assert_bool(settings.save()).is_true()
	var restored := UserSettings.new(path)
	assert_str(String(restored.view_mode())).is_equal("wireframe")
	assert_str(String(restored.view_quantity())).is_equal("cant")
	assert_str(String(restored.view_scale())).is_equal("limits")
	assert_int(restored.msaa()).is_equal(0)
	assert_bool(restored.taa()).is_true()


func test_each_render_value_round_trips_through_the_file() -> void:
	var path := _temp_path()
	for samples in UserSettings.MSAA_CHOICES:
		var settings := UserSettings.new(path)
		settings.set_msaa(samples)
		settings.save()
		assert_int(UserSettings.new(path).msaa()).is_equal(samples)


func test_unknown_view_and_render_values_are_ignored() -> void:
	var settings := UserSettings.new()
	settings.set_view_mode(&"hologram")
	settings.set_view_quantity(&"speed")
	settings.set_view_scale(&"log")
	settings.set_msaa(16)
	assert_str(String(settings.view_mode())).is_equal("realistic")
	assert_str(String(settings.view_quantity())).is_equal("curvature")
	assert_str(String(settings.view_scale())).is_equal("ramp")
	assert_int(settings.msaa()).is_equal(4)


func test_a_damaged_view_or_render_line_falls_back_to_its_default() -> void:
	var path := _temp_path()
	_write_raw(path, "[view]\nmode=\"hologram\"\nquantity=cant\nscale=\"limits\"\n[render]\nmsaa=16\ntaa=maybe\n")
	var settings := UserSettings.new(path)
	assert_str(String(settings.view_mode())).is_equal("realistic")
	assert_str(String(settings.view_quantity())).is_equal("curvature")
	assert_str(String(settings.view_scale())).is_equal("limits")
	assert_int(settings.msaa()).is_equal(4)
	assert_bool(settings.taa()).is_false()


func test_a_view_or_render_change_emits_once() -> void:
	var settings := UserSettings.new()
	var count := [0]
	settings.changed.connect(func() -> void: count[0] += 1)
	settings.set_view_mode(&"wireframe")
	settings.set_view_mode(&"wireframe")
	settings.set_msaa(8)
	settings.set_taa(true)
	settings.set_taa(true)
	assert_int(count[0]).is_equal(3)


func test_msaa_samples_map_to_the_engine_modes() -> void:
	assert_int(UserSettings.msaa_mode(0)).is_equal(Viewport.MSAA_DISABLED)
	assert_int(UserSettings.msaa_mode(2)).is_equal(Viewport.MSAA_2X)
	assert_int(UserSettings.msaa_mode(4)).is_equal(Viewport.MSAA_4X)
	assert_int(UserSettings.msaa_mode(8)).is_equal(Viewport.MSAA_8X)
	assert_int(UserSettings.msaa_mode(3)).is_equal(Viewport.MSAA_DISABLED)


## T-144 C: the Diagnostics limits start at the user's defaults (2026-12-03), round-trip per mode, and refuse values that are not numbers or are negative.
func test_diagnostics_limits_start_at_the_users_defaults() -> void:
	var settings := UserSettings.new(_temp_path())
	var expected := {
		"heavy_rail": [160.0, 150.0, 40.0],
		"light_rail_tram": [150.0, 20.0, 80.0],
		"trolleybus": [0.0, 15.0, 80.0],
		"road_service": [0.0, 15.0, 120.0],
	}
	for mode: String in expected:
		var want: Array = expected[mode]
		assert_float(settings.diagnostics_limits(mode)["cant_mm"]).append_failure_message("%s cant" % mode).is_equal(float(want[0]))
		assert_float(settings.diagnostics_limits(mode)["min_radius_m"]).append_failure_message("%s radius" % mode).is_equal(float(want[1]))
		assert_float(settings.diagnostics_limits(mode)["gradient_permille"]).append_failure_message("%s gradient" % mode).is_equal(float(want[2]))
	assert_bool(settings.diagnostics_limits("unknown_mode").is_empty()).is_true()


## Only the defaults change: a value the user saved wins over the new default.
func test_a_saved_diagnostics_limit_wins_over_the_default() -> void:
	var path := _temp_path()
	_write_raw(path, "[diagnostics]\nheavy_rail_cant_mm = 125\nlight_rail_tram_gradient_permille = 65.5\n")
	var settings := UserSettings.new(path)
	assert_float(settings.diagnostics_limits("heavy_rail")["cant_mm"]).is_equal(125.0)
	assert_float(settings.diagnostics_limits("light_rail_tram")["gradient_permille"]).is_equal(65.5)
	assert_float(settings.diagnostics_limits("heavy_rail")["min_radius_m"]).is_equal(150.0)


## Only the defaults change, and a file that holds exactly the old defaults is not migrated: those values are the user's own.
func test_a_file_holding_the_old_defaults_keeps_them_as_the_users_values() -> void:
	var path := _temp_path()
	var old := "[diagnostics]\nheavy_rail_cant_mm = 150\nheavy_rail_min_radius_m = 300\nheavy_rail_gradient_permille = 12.5\n"
	old += "light_rail_tram_cant_mm = 100\nlight_rail_tram_min_radius_m = 25\nlight_rail_tram_gradient_permille = 70\n"
	_write_raw(path, old)
	var settings := UserSettings.new(path)
	assert_float(settings.diagnostics_limits("heavy_rail")["cant_mm"]).is_equal(150.0)
	assert_float(settings.diagnostics_limits("heavy_rail")["min_radius_m"]).is_equal(300.0)
	assert_float(settings.diagnostics_limits("heavy_rail")["gradient_permille"]).is_equal(12.5)
	assert_float(settings.diagnostics_limits("light_rail_tram")["cant_mm"]).is_equal(100.0)
	assert_float(settings.diagnostics_limits("light_rail_tram")["min_radius_m"]).is_equal(25.0)
	assert_float(settings.diagnostics_limits("light_rail_tram")["gradient_permille"]).is_equal(70.0)


func test_diagnostics_limits_round_trip_per_mode_and_keep_the_other_modes() -> void:
	var path := _temp_path()
	var settings := UserSettings.new(path)
	settings.set_diagnostics_limit("heavy_rail", "cant_mm", 120.5)
	settings.set_diagnostics_limit("trolleybus", "min_radius_m", 22.0)
	settings.save()
	var reloaded := UserSettings.new(path)
	assert_float(reloaded.diagnostics_limits("heavy_rail")["cant_mm"]).is_equal(120.5)
	assert_float(reloaded.diagnostics_limits("trolleybus")["min_radius_m"]).is_equal(22.0)
	assert_float(reloaded.diagnostics_limits("heavy_rail")["min_radius_m"]).is_equal(150.0)


func test_diagnostics_limits_refuse_unknown_keys_negative_and_non_finite_values() -> void:
	var settings := UserSettings.new(_temp_path())
	settings.set_diagnostics_limit("heavy_rail", "cant_mm", -5.0)
	settings.set_diagnostics_limit("heavy_rail", "speed", 9.0)
	settings.set_diagnostics_limit("metro", "cant_mm", 9.0)
	settings.set_diagnostics_limit("heavy_rail", "cant_mm", INF)
	settings.set_diagnostics_limit("heavy_rail", "cant_mm", NAN)
	assert_float(settings.diagnostics_limits("heavy_rail")["cant_mm"]).is_equal(160.0)
	assert_bool(settings.diagnostics_limits("heavy_rail").has("speed")).is_false()


func test_a_damaged_diagnostics_line_is_skipped_and_zero_means_no_limit() -> void:
	var path := _temp_path()
	_write_raw(path, "[diagnostics]\nheavy_rail_cant_mm = nope\nheavy_rail_min_radius_m = -4\ntrolleybus_min_radius_m = 0\n")
	var settings := UserSettings.new(path)
	assert_float(settings.diagnostics_limits("heavy_rail")["cant_mm"]).is_equal(160.0)
	assert_float(settings.diagnostics_limits("heavy_rail")["min_radius_m"]).is_equal(150.0)
	assert_float(settings.diagnostics_limits("trolleybus")["min_radius_m"]).is_equal(0.0)


func test_the_diagnostics_changed_signal_fires_once_per_real_change() -> void:
	var settings := UserSettings.new(_temp_path())
	var count := [0]
	settings.changed.connect(func() -> void: count[0] += 1)
	settings.set_diagnostics_limit("light_rail_tram", "cant_mm", 110.0)
	settings.set_diagnostics_limit("light_rail_tram", "cant_mm", 110.0)
	settings.set_diagnostics_limit("light_rail_tram", "cant_mm", 111.0)
	assert_int(count[0]).is_equal(2)


## T-237: the comfort settings of VR start at a 30° snap, no smooth turning and the vignette on, and round-trip through `[xr]`.
func test_the_xr_comfort_settings_default_and_round_trip() -> void:
	var defaults := UserSettings.new()
	assert_int(defaults.xr_snap_deg()).is_equal(30)
	assert_bool(defaults.xr_smooth_turn()).is_false()
	assert_bool(defaults.xr_vignette()).is_true()
	var path := _temp_path()
	var settings := UserSettings.new(path)
	var changes := [0]
	settings.changed.connect(func() -> void: changes[0] += 1)
	settings.set_xr_snap_deg(45)
	settings.set_xr_snap_deg(45)
	settings.set_xr_smooth_turn(true)
	settings.set_xr_vignette(false)
	assert_int(changes[0]).is_equal(3)
	assert_bool(settings.save()).is_true()
	var reloaded := UserSettings.new(path)
	assert_int(reloaded.xr_snap_deg()).is_equal(45)
	assert_bool(reloaded.xr_smooth_turn()).is_true()
	assert_bool(reloaded.xr_vignette()).is_false()


func test_a_snap_angle_outside_the_choices_or_a_damaged_xr_line_is_ignored() -> void:
	var settings := UserSettings.new()
	settings.set_xr_snap_deg(20)
	assert_int(settings.xr_snap_deg()).is_equal(30)
	var path := _temp_path()
	_write_raw(path, "[xr]\nsnap_deg=90\nsmooth_turn=maybe\nvignette=0\n")
	var damaged := UserSettings.new(path)
	assert_int(damaged.xr_snap_deg()).is_equal(30)
	assert_bool(damaged.xr_smooth_turn()).is_false()
	assert_bool(damaged.xr_vignette()).is_true()
	_write_raw(path, "[xr]\nsnap_deg=15\n")
	assert_int(UserSettings.new(path).xr_snap_deg()).is_equal(15)


## T-230: `review.author`, the name a topic or a comment carries, starts empty, is one clean line, and round-trips through `[review]`.
func test_the_review_author_is_one_line_and_round_trips() -> void:
	assert_str(UserSettings.new().review_author()).is_empty()
	var path := _temp_path()
	var settings := UserSettings.new(path)
	var changes := [0]
	settings.changed.connect(func() -> void: changes[0] += 1)
	settings.set_review_author("  Reviewer \"Two\"\nof the track team ")
	settings.set_review_author("Reviewer \"Two\" of the track team")
	assert_int(changes[0]).is_equal(1)
	assert_str(settings.review_author()).is_equal("Reviewer \"Two\" of the track team")
	assert_bool(settings.save()).is_true()
	assert_str(UserSettings.new(path).review_author()).is_equal("Reviewer \"Two\" of the track team")
	settings.set_review_author("x".repeat(UserSettings.REVIEW_AUTHOR_MAX + 20))
	assert_int(settings.review_author().length()).is_equal(UserSettings.REVIEW_AUTHOR_MAX)
	_write_raw(path, "[review]\nauthor=42\n")
	assert_str(UserSettings.new(path).review_author()).is_empty()
