extends GdUnitTestSuite
## Track diagnostics (T-144 C): the texture packing and its CPU twins (the row search and the interpolation the shader runs), the palette,
## the limit bands, the limits and their dialog, the legend, the terrain's greyscale, the chunk override and the global the scene writes.
## The synthetic table is not uniform, as the backend's bake is not: stations step by 1 m with a 0.25 m offset every third row.

const _MAIN := preload("res://scene/main.gd")
const _PRESET_TOL := 1.0 / 255.0 + 0.001

var _seen_globals: Array = []
var _paths: Array[String] = []


func after_test() -> void:
	_MAIN.set_global_seam(Callable())
	_seen_globals.clear()
	Session.view().set_mode(ViewState.REALISTIC)
	Session.view().set_quantity(ViewState.CURVATURE)
	Session.view().set_scale(ViewState.RAMP)
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	_paths.clear()


## A table over the given columns, with the stations of the rows in order.
func _table_of(stations: PackedFloat32Array, curvature: PackedFloat32Array, cant: PackedFloat32Array, gradient: PackedFloat32Array) -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {
		"alignment_id": "diagnostics-test",
		"row_count": stations.size(),
		"station_start": stations[0],
		"station_end": stations[stations.size() - 1],
	}
	envelope.blobs = {"station": stations, "curvature": curvature, "cant_mm": cant, "gradient": gradient}
	return AlignmentTable.from_envelope(envelope)


## A synthetic table of `n` rows with non-uniform stations, and columns that differ from row to row.
func _synthetic(n: int) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var curvature := PackedFloat32Array()
	var cant := PackedFloat32Array()
	var gradient := PackedFloat32Array()
	for i in n:
		stations.append(float(i) + 0.25 * float(i % 3))
		curvature.append(0.001 * sin(float(i) * 0.01))
		cant.append(100.0 * (1.0 + sin(float(i) * 0.02)))
		gradient.append(0.01 * cos(float(i) * 0.003))
	return _table_of(stations, curvature, cant, gradient)


## The synthetic table of `_synthetic`, with the positions the sleepers sample: the stations run along the X axis, level and straight.
func _framed_table(n: int) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var curvature := PackedFloat32Array()
	var cant := PackedFloat32Array()
	var gradient := PackedFloat32Array()
	for i in n:
		stations.append(float(i))
		positions.append(Vector3(float(i), 0.0, 0.0))
		curvature.append(0.001 * sin(float(i) * 0.01))
		cant.append(100.0 * (1.0 + sin(float(i) * 0.02)))
		gradient.append(0.01 * cos(float(i) * 0.003))
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "diagnostics-test", "row_count": n, "station_start": 0.0, "station_end": float(n - 1)}
	envelope.blobs = {"station": stations, "position": positions, "curvature": curvature, "cant_mm": cant, "gradient": gradient}
	return AlignmentTable.from_envelope(envelope)


## The frame table of the golden, with its gradient taken as tan(pitch), which is how the backend fills `gradient`.
func _golden_table() -> AlignmentTable:
	var golden := GoldenLoader.load_golden("frame_eval")
	var stations := PackedFloat32Array()
	var curvature := PackedFloat32Array()
	var cant := PackedFloat32Array()
	var gradient := PackedFloat32Array()
	for row: Dictionary in golden["rows"]:
		stations.append(row["station"])
		curvature.append(row["curvature"])
		cant.append(row["cant_mm"])
		gradient.append(tan(float(row["pitch"])))
	return _table_of(stations, curvature, cant, gradient)


func _golden_rows() -> Array:
	return GoldenLoader.load_golden("frame_eval")["rows"]


## AC 1: the texels hold the columns, row for row, with the rows wrapping at 4096.
func test_pack_puts_each_row_in_the_texel_of_its_index() -> void:
	var table := _synthetic(10000)
	var image := TrackDiagnostics.pack(table)
	for row in [0, 1, 4095, 4096, 4097, 9999]:
		var at := TrackDiagnostics.texel_of(row)
		var texel := image.get_pixel(at.x, at.y)
		assert_float(texel.r).append_failure_message("curvature of row %d" % row).is_equal_approx(table.curvature_column()[row], 1e-9)
		assert_float(texel.g).append_failure_message("cant of row %d" % row).is_equal_approx(table.cant_mm_column()[row], 1e-6)
		assert_float(texel.b).append_failure_message("gradient of row %d" % row).is_equal_approx(table.gradient_column()[row], 1e-9)
		assert_float(texel.a).append_failure_message("station of row %d" % row).is_equal_approx(table.stations()[row], 1e-6)


func test_texel_of_wraps_at_4096_rows() -> void:
	assert_bool(TrackDiagnostics.texel_of(0) == Vector2i(0, 0)).is_true()
	assert_bool(TrackDiagnostics.texel_of(4095) == Vector2i(4095, 0)).is_true()
	assert_bool(TrackDiagnostics.texel_of(4096) == Vector2i(0, 1)).is_true()
	assert_bool(TrackDiagnostics.texel_of(9999) == Vector2i(1807, 2)).is_true()
	assert_int(TrackDiagnostics.ROW_WIDTH).is_equal(4096)


func test_pack_is_rgbaf_with_rows_of_4096_texels_and_the_rows_it_needs() -> void:
	var image := TrackDiagnostics.pack(_synthetic(10000))
	assert_int(image.get_format()).is_equal(Image.FORMAT_RGBAF)
	assert_int(image.get_width()).is_equal(4096)
	assert_int(image.get_height()).is_equal(3)


## AC 1 on the golden: the texels at the golden stations are the golden columns, to float32.
func test_pack_of_the_golden_equals_its_columns_at_the_golden_stations() -> void:
	var table := _golden_table()
	var image := TrackDiagnostics.pack(table)
	var rows := _golden_rows()
	for row in rows.size():
		var at := TrackDiagnostics.texel_of(row)
		var texel := image.get_pixel(at.x, at.y)
		assert_float(texel.r).is_equal_approx(float(rows[row]["curvature"]), 1e-9)
		assert_float(texel.g).is_equal_approx(float(rows[row]["cant_mm"]), 1e-9)
		assert_float(texel.a).is_equal_approx(float(rows[row]["station"]), 1e-3)


## AC 2: curvature and cant read back, through the shader's search and interpolation, equal the golden values at its stations.
func test_value_at_reproduces_the_golden_curvature_and_cant_at_each_station() -> void:
	var table := _golden_table()
	var image := TrackDiagnostics.pack(table)
	var n := table.stations().size()
	var rows := _golden_rows()
	for row in rows.size():
		var station := float(table.stations()[row])
		assert_float(TrackDiagnostics.value_at(image, n, station, 0)).append_failure_message("curvature at %s" % station).is_equal_approx(
			float(rows[row]["curvature"]), 1e-9
		)
		assert_float(TrackDiagnostics.value_at(image, n, station, 1)).append_failure_message("cant at %s" % station).is_equal_approx(
			float(rows[row]["cant_mm"]), 1e-6
		)


## AC 2: gradient is tan(pitch) of the golden, to 1e-6.
func test_value_at_gives_the_golden_gradient_as_tan_of_pitch() -> void:
	var table := _golden_table()
	var image := TrackDiagnostics.pack(table)
	var n := table.stations().size()
	var rows := _golden_rows()
	for row in rows.size():
		var station := float(table.stations()[row])
		assert_float(TrackDiagnostics.value_at(image, n, station, 2)).append_failure_message("gradient at %s" % station).is_equal_approx(
			tan(float(rows[row]["pitch"])), 1e-6
		)


func test_value_at_interpolates_linearly_between_the_bracketing_rows() -> void:
	var table := _table_of(
		PackedFloat32Array([0.0, 10.0, 30.0]),
		PackedFloat32Array([0.0, 1.0, 5.0]),
		PackedFloat32Array([0.0, 0.0, 0.0]),
		PackedFloat32Array([0.0, 0.0, 0.0]),
	)
	var image := TrackDiagnostics.pack(table)
	assert_float(TrackDiagnostics.value_at(image, 3, 5.0, 0)).is_equal_approx(0.5, 1e-6)
	assert_float(TrackDiagnostics.value_at(image, 3, 20.0, 0)).is_equal_approx(3.0, 1e-6)
	assert_int(TrackDiagnostics.row_at(image, 3, 9.99)).is_equal(0)
	assert_int(TrackDiagnostics.row_at(image, 3, 10.0)).is_equal(1)


func test_value_at_and_row_at_clamp_to_the_first_and_the_last_row() -> void:
	var table := _synthetic(10000)
	var image := TrackDiagnostics.pack(table)
	var n := table.stations().size()
	assert_float(TrackDiagnostics.value_at(image, n, -50.0, 1)).is_equal_approx(table.cant_mm_column()[0], 1e-6)
	assert_float(TrackDiagnostics.value_at(image, n, 1.0e6, 1)).is_equal_approx(table.cant_mm_column()[n - 1], 1e-6)
	assert_int(TrackDiagnostics.row_at(image, n, 1.0e6)).is_equal(n - 1)
	assert_int(TrackDiagnostics.row_at(image, n, -1.0)).is_equal(0)


## The row search is not a formula of the station: the synthetic rows are not uniform, and the row of a station is the last at or below it.
func test_row_at_finds_the_last_row_at_or_below_a_non_uniform_station() -> void:
	var table := _synthetic(10000)
	var image := TrackDiagnostics.pack(table)
	var stations := table.stations()
	for row in [5, 4097, 9000]:
		assert_int(TrackDiagnostics.row_at(image, 10000, stations[row])).is_equal(row)
		assert_int(TrackDiagnostics.row_at(image, 10000, stations[row] + 0.1)).is_equal(row)


## AC 3: the ramp's colours at −extent, 0, +extent and halfway, for each quantity.
func test_ramp_colour_at_the_chosen_values_of_each_quantity() -> void:
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.CURVATURE, -2.0, 2.0).is_equal_approx(TrackDiagnostics.CURVATURE_NEGATIVE)).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.CURVATURE, 0.0, 2.0).is_equal_approx(Color.WHITE)).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.CURVATURE, 2.0, 2.0).is_equal_approx(TrackDiagnostics.CURVATURE_POSITIVE)).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.CURVATURE, 1.0, 2.0).is_equal_approx(Color.WHITE.lerp(TrackDiagnostics.CURVATURE_POSITIVE, 0.5))).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.CANT, 0.0, 150.0).is_equal_approx(TrackDiagnostics.CANT_LIGHT)).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.CANT, 150.0, 150.0).is_equal_approx(TrackDiagnostics.CANT_DARK)).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.GRADIENT, -0.01, 0.01).is_equal_approx(TrackDiagnostics.GRADIENT_FALLING)).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.GRADIENT, 0.01, 0.01).is_equal_approx(TrackDiagnostics.GRADIENT_RISING)).is_true()
	assert_bool(TrackDiagnostics.ramp_colour(ViewState.GRADIENT, 0.0, 0.01).is_equal_approx(Color.WHITE)).is_true()


## AC 3: the band edges. Below 80 % neutral, from 80 % to 100 % amber, above 100 % red; 0 gives neutral.
func test_band_colour_edges_at_79_80_100_and_101_per_cent() -> void:
	assert_bool(TrackDiagnostics.band_colour(0.79).is_equal_approx(TrackDiagnostics.NEUTRAL_COLOUR)).is_true()
	assert_bool(TrackDiagnostics.band_colour(0.8).is_equal_approx(TrackDiagnostics.AMBER_COLOUR)).is_true()
	assert_bool(TrackDiagnostics.band_colour(1.0).is_equal_approx(TrackDiagnostics.AMBER_COLOUR)).is_true()
	assert_bool(TrackDiagnostics.band_colour(1.01).is_equal_approx(TrackDiagnostics.OVER_COLOUR)).is_true()
	assert_bool(TrackDiagnostics.band_colour(0.0).is_equal_approx(TrackDiagnostics.NEUTRAL_COLOUR)).is_true()


func test_band_ratio_is_zero_without_a_limit_so_the_band_stays_neutral() -> void:
	assert_float(TrackDiagnostics.band_ratio(9.0, 0.0)).is_equal(0.0)
	assert_bool(TrackDiagnostics.band_colour(TrackDiagnostics.band_ratio(9.0, 0.0)).is_equal_approx(TrackDiagnostics.NEUTRAL_COLOUR)).is_true()
	assert_float(TrackDiagnostics.band_ratio(-150.0, 300.0)).is_equal_approx(0.5, 1e-9)


## The limit of a quantity from one mode's limits: curvature as 1/R, cant in mm, gradient as a fraction of ‰; 0 when not set.
func test_limit_for_is_per_quantity_and_zero_when_unset() -> void:
	var limits := {"cant_mm": 150.0, "min_radius_m": 300.0, "gradient_permille": 12.5}
	assert_float(TrackDiagnostics.limit_for(ViewState.CURVATURE, limits)).is_equal_approx(1.0 / 300.0, 1e-12)
	assert_float(TrackDiagnostics.limit_for(ViewState.CANT, limits)).is_equal(150.0)
	assert_float(TrackDiagnostics.limit_for(ViewState.GRADIENT, limits)).is_equal_approx(0.0125, 1e-12)
	var none := {"cant_mm": 0.0, "min_radius_m": 0.0, "gradient_permille": 0.0}
	assert_float(TrackDiagnostics.limit_for(ViewState.CURVATURE, none)).is_equal(0.0)
	assert_float(TrackDiagnostics.limit_for(ViewState.CANT, none)).is_equal(0.0)
	assert_float(TrackDiagnostics.limit_for(ViewState.GRADIENT, none)).is_equal(0.0)


func test_range_and_extent_of_the_columns() -> void:
	var table := _table_of(
		PackedFloat32Array([0.0, 1.0, 2.0]),
		PackedFloat32Array([-0.002, 0.0, 0.001]),
		PackedFloat32Array([0.0, 40.0, 150.0]),
		PackedFloat32Array([0.0, -0.01, 0.005]),
	)
	assert_bool(TrackDiagnostics.range_of(table, ViewState.CURVATURE).is_equal_approx(Vector2(-0.002, 0.001))).is_true()
	assert_bool(TrackDiagnostics.range_of(table, ViewState.CANT).is_equal_approx(Vector2(0.0, 150.0))).is_true()
	assert_float(TrackDiagnostics.extent_of(Vector2(-0.002, 0.001))).is_equal_approx(0.002, 1e-7)
	assert_float(TrackDiagnostics.extent_of(Vector2.ZERO)).is_equal(1.0)


## AC 4: the shader holds the same search, the same wrap and the same interpolation as the CPU twin.
func test_the_shader_holds_the_row_search_the_wrap_and_the_interpolation() -> void:
	var code := TrackDiagnostics.SHADER_CODE
	assert_bool(code.contains("texelFetch(data_tex, ivec2(row % 4096, row / 4096), 0)")).is_true()
	assert_bool(code.contains("for (int k = 0; k < 24; k++)")).is_true()
	assert_bool(code.contains("int mid = (lo + hi + 1) / 2;")).is_true()
	assert_bool(code.contains("if (texel_at(mid).a <= station)")).is_true()
	assert_bool(code.contains("float t = span > 0.0 ? (s - a.a) / span : 0.0;")).is_true()
	assert_bool(code.contains("return mix(a.rgb, b.rgb, t);")).is_true()
	assert_bool(code.contains("if (ratio < 0.8)")).is_true()
	assert_bool(code.contains("else if (ratio <= 1.0)")).is_true()
	assert_bool(code.contains("float ratio = limit_value > 0.0 ? abs(v) / limit_value : 0.0;")).is_true()
	assert_int(TrackDiagnostics.ROW_WIDTH).is_equal(4096)


## AC 4: the palette texture holds the ramp colours at its texels, so the shader and the legend read one function.
func test_the_palette_texture_holds_the_ramp_colours_at_its_texels() -> void:
	var palette := TrackDiagnostics.palette_image()
	assert_int(palette.get_width()).is_equal(256)
	assert_int(palette.get_height()).is_equal(3)
	for j in [0, 64, 128, 200, 255]:
		var u: float = (float(j) + 0.5) / 256.0
		var curvature := palette.get_pixel(j, 0)
		assert_bool(_near(curvature, TrackDiagnostics.ramp_colour(ViewState.CURVATURE, 2.0 * u - 1.0, 1.0))).is_true()
		var cant := palette.get_pixel(j, 1)
		assert_bool(_near(cant, TrackDiagnostics.ramp_colour(ViewState.CANT, u, 1.0))).is_true()
		var gradient := palette.get_pixel(j, 2)
		assert_bool(_near(gradient, TrackDiagnostics.ramp_colour(ViewState.GRADIENT, 2.0 * u - 1.0, 1.0))).is_true()


func _near(a: Color, b: Color) -> bool:
	return absf(a.r - b.r) <= _PRESET_TOL and absf(a.g - b.g) <= _PRESET_TOL and absf(a.b - b.b) <= _PRESET_TOL


## The material's uniforms: the mode's quantity, scale, extent and limit reach the shader, and a changed limit is the next uniform.
func test_the_material_takes_the_quantity_scale_extent_and_limit_as_uniforms() -> void:
	var table := _synthetic(200)
	var material := TrackDiagnostics.material_for(table)
	TrackDiagnostics.apply(material, ViewState.CANT, ViewState.LIMITS, 150.0, 150.0)
	assert_int(int(material.get_shader_parameter(&"quantity"))).is_equal(1)
	assert_int(int(material.get_shader_parameter(&"scale_mode"))).is_equal(1)
	assert_float(float(material.get_shader_parameter(&"extent"))).is_equal(150.0)
	assert_float(float(material.get_shader_parameter(&"limit_value"))).is_equal(150.0)
	TrackDiagnostics.apply(material, ViewState.CANT, ViewState.LIMITS, 150.0, 200.0)
	assert_float(float(material.get_shader_parameter(&"limit_value"))).is_equal(200.0)
	assert_int(int(material.get_shader_parameter(&"row_count"))).is_equal(200)
	assert_object(TrackDiagnostics.material_for(table)).is_same(material)



## AC 5: the Settings dialog shows the limits of every mode, and a confirmed field reports its mode, key and value.
func test_the_settings_dialog_shows_the_limits_per_mode_and_reports_an_edit() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	var reported := []
	dialog.diagnostics_limit_changed.connect(func(mode: String, key: String, value: float) -> void: reported.append([mode, key, value]))
	dialog.show_diagnostics_limits(UserSettings.default_diagnostics_limits())
	assert_str(dialog.limit_field("heavy_rail", "cant_mm").text).is_equal("160")
	assert_str(dialog.limit_field("heavy_rail", "min_radius_m").text).is_equal("150")
	assert_str(dialog.limit_field("heavy_rail", "gradient_permille").text).is_equal("40")
	assert_str(dialog.limit_field("light_rail_tram", "cant_mm").text).is_equal("150")
	assert_str(dialog.limit_field("light_rail_tram", "min_radius_m").text).is_equal("20")
	assert_str(dialog.limit_field("light_rail_tram", "gradient_permille").text).is_equal("80")
	assert_str(dialog.limit_field("road_service", "gradient_permille").text).is_equal("120")
	assert_int(reported.size()).is_equal(0)
	var field := dialog.limit_field("trolleybus", "min_radius_m")
	field.text = "22"
	field.text_changed.emit("22")
	assert_int(reported.size()).is_equal(0)
	field.text_submitted.emit("22")
	assert_int(reported.size()).is_equal(1)
	assert_str(String(reported[0][0])).is_equal("trolleybus")
	assert_str(String(reported[0][1])).is_equal("min_radius_m")
	assert_float(float(reported[0][2])).is_equal(22.0)


## Review item 2: a limit is kept on Enter or when its field loses focus, never on each keystroke, so typing "300" never reports R = 3 m.
func test_a_limit_is_committed_on_enter_or_focus_loss_not_on_each_keystroke() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	var reported := []
	dialog.diagnostics_limit_changed.connect(func(mode: String, key: String, value: float) -> void: reported.append([mode, key, value]))
	dialog.show_diagnostics_limits(UserSettings.default_diagnostics_limits())
	var field := dialog.limit_field("heavy_rail", "min_radius_m")
	for typed in ["3", "30", "300"]:
		field.text = typed
		field.text_changed.emit(typed)
	assert_int(reported.size()).is_equal(0)
	field.focus_exited.emit()
	assert_int(reported.size()).is_equal(1)
	assert_float(float(reported[0][2])).is_equal(300.0)
	field.text_submitted.emit("300")
	assert_int(reported.size()).is_equal(2)
	field.text = "abc"
	field.text_changed.emit("abc")
	field.focus_exited.emit()
	assert_int(reported.size()).is_equal(2)


## Review item 2: the table has a header row and one row per mode, and the row of the drawn alignment's mode is marked "(in use)" in bold.
func test_the_drawn_modes_row_is_marked_in_use_and_bold() -> void:
	var dialog := SettingsDialog.new()
	auto_free(dialog)
	dialog.show_diagnostics_limits(UserSettings.default_diagnostics_limits(), "trolleybus")
	assert_str(dialog.mode_label("trolleybus").text).is_equal("Trolleybus (in use)")
	assert_bool(dialog.mode_label("trolleybus").has_theme_font_override(&"font")).is_true()
	assert_str(dialog.mode_label("heavy_rail").text).is_equal("Heavy rail")
	assert_bool(dialog.mode_label("heavy_rail").has_theme_font_override(&"font")).is_false()
	dialog.show_diagnostics_limits(UserSettings.default_diagnostics_limits(), "road_service")
	assert_str(dialog.mode_label("trolleybus").text).is_equal("Trolleybus")
	assert_str(dialog.mode_label("road_service").text).is_equal("Service road (in use)")


## Review item 2: the limits dialog fits a 1280 x 680 window, and its Close button is on the screen.
func test_the_settings_dialog_fits_1280_by_680_with_its_close_button_on_screen() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 680)
	var dialog := SettingsDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.show_diagnostics_limits(UserSettings.default_diagnostics_limits(), "heavy_rail")
	dialog.popup_centered()
	for _frame in 3:
		await get_tree().process_frame
	var screen := Rect2(Vector2.ZERO, Vector2(1280.0, 680.0))
	assert_bool(screen.encloses(Rect2(Vector2(dialog.position), Vector2(dialog.size)))).append_failure_message(
		"dialog %s at %s" % [dialog.size, dialog.position]).is_true()
	var close := dialog.get_ok_button()
	assert_bool(screen.encloses(_on_screen(dialog, close))).append_failure_message("close at %s" % close.get_global_rect()).is_true()
	dialog.show_limit("road_service", "gradient_permille")
	for _frame in 2:
		await get_tree().process_frame
	assert_bool(screen.encloses(_on_screen(dialog, dialog.limit_field("road_service", "gradient_permille")))).is_true()
	get_window().size = window_size


## A control's rectangle in the root window's coordinates, for a dialog that is embedded in it or is a window of its own.
func _on_screen(dialog: Window, control: Control) -> Rect2:
	var offset := Vector2(dialog.position) if control.get_window() != get_window() else Vector2.ZERO
	return Rect2(offset + control.get_global_rect().position, control.get_global_rect().size)


## AC 5: a limit is kept per mode, and the uniform it sets is what the curvature limit reads: 1/R of the new radius, at once.
func test_a_changed_radius_limit_is_the_next_curvature_limit() -> void:
	var settings := UserSettings.new("user://t144c_limits_%d.cfg" % Time.get_ticks_usec())
	var before := TrackDiagnostics.limit_for(ViewState.CURVATURE, settings.diagnostics_limits("trolleybus"))
	settings.set_diagnostics_limit("trolleybus", "min_radius_m", 40.0)
	var after := TrackDiagnostics.limit_for(ViewState.CURVATURE, settings.diagnostics_limits("trolleybus"))
	assert_float(before).is_equal_approx(1.0 / 15.0, 1e-12)
	assert_float(after).is_equal_approx(1.0 / 40.0, 1e-12)
	assert_float(TrackDiagnostics.limit_for(ViewState.CURVATURE, settings.diagnostics_limits("heavy_rail"))).is_equal_approx(1.0 / 150.0, 1e-12)


## AC 6: the legend shows in Diagnostics only, and names the quantity, the unit and the range of the ramp.
func test_the_legend_is_shown_only_in_diagnostics() -> void:
	var legend := DiagnosticsLegend.new()
	auto_free(legend)
	legend.show_state(false, ViewState.CURVATURE, ViewState.RAMP, Vector2(-0.002, 0.002), 0.0)
	assert_bool(legend.visible).is_false()
	legend.show_state(true, ViewState.CURVATURE, ViewState.RAMP, Vector2(-0.002, 0.002), 0.0)
	assert_bool(legend.visible).is_true()
	assert_str(legend.title_text()).is_equal("Curvature (1/m)")
	assert_bool(legend.texts().has("-0.0020")).is_true()
	assert_bool(legend.texts().has("+0.0020")).is_true()


func test_the_legend_names_the_curvature_sides_by_the_docs_sign() -> void:
	var legend := DiagnosticsLegend.new()
	auto_free(legend)
	legend.show_state(true, ViewState.CURVATURE, ViewState.RAMP, Vector2(-0.0025, 0.0009), 0.0)
	assert_bool(legend.texts().has(DiagnosticsLegend.CURVATURE_SIDES)).is_true()
	assert_str(DiagnosticsLegend.CURVATURE_SIDES).is_equal("red = left curve · blue = right curve")
	assert_bool(legend.texts().has("tightest curve R = 400 m")).is_true()


func test_the_legend_ramp_of_cant_and_gradient_names_its_unit_and_range() -> void:
	var legend := DiagnosticsLegend.new()
	auto_free(legend)
	legend.show_state(true, ViewState.CANT, ViewState.RAMP, Vector2(0.0, 160.0), 150.0)
	assert_str(legend.title_text()).is_equal("Cant (mm)")
	assert_bool(legend.texts().has("0")).is_true()
	assert_bool(legend.texts().has("160")).is_true()
	legend.show_state(true, ViewState.GRADIENT, ViewState.RAMP, Vector2(-0.004, 0.010), 0.0125)
	assert_str(legend.title_text()).is_equal("Gradient (‰)")
	assert_bool(legend.texts().has("-4.0")).is_true()
	assert_bool(legend.texts().has("+10.0")).is_true()


## AC 6: the limit bands name their three steps and the limit in use, or say no limit is set.
func test_the_legend_limits_names_the_bands_and_the_limit() -> void:
	var legend := DiagnosticsLegend.new()
	auto_free(legend)
	legend.show_state(true, ViewState.CURVATURE, ViewState.LIMITS, Vector2(-0.0032, 0.0009), 1.0 / 300.0)
	var texts := legend.texts()
	assert_bool(texts.has("within 80 %")).is_true()
	assert_bool(texts.has("80–100 %")).is_true()
	assert_bool(texts.has("over the limit (R under 300 m)")).is_true()
	legend.show_state(true, ViewState.CANT, ViewState.LIMITS, Vector2(0.0, 160.0), 0.0)
	assert_bool(legend.texts().has("over the limit (no limit set)")).is_true()
	legend.show_state(true, ViewState.GRADIENT, ViewState.LIMITS, Vector2(-0.004, 0.010), 0.0125)
	assert_bool(legend.texts().has("over the limit (12.5 ‰)")).is_true()


## AC 7, the scene side: the terrain's greyscale is a global the shaders declare, with the Rec. 709 luminance the CPU twin computes.
func test_the_terrain_shaders_take_the_diagnostics_greyscale_flag() -> void:
	assert_bool(TerrainMaterial.SHADER_CODE.contains("global uniform bool diagnostics_on;")).is_true()
	assert_bool(TerrainMaterial.SHADER_CODE.contains("if (diagnostics_on) {")).is_true()
	assert_bool(TerrainMaterial.NEUTRAL_SHADER_CODE.contains("global uniform bool diagnostics_on;")).is_true()
	assert_bool(TerrainMaterial.NEUTRAL_SHADER_CODE.contains("if (diagnostics_on) {")).is_true()
	assert_float(TerrainMaterial.luminance_of(Vector3(1.0, 0.0, 0.0))).is_equal_approx(0.2126, 1e-6)
	assert_float(TerrainMaterial.luminance_of(Vector3.ONE)).is_equal_approx(1.0, 1e-6)


## Review item 4: the greyscale is darker, at 0.45 of its luminance, in every terrain material: both shaders and the CPU twin.
func test_the_diagnostics_greyscale_is_dimmed_to_45_per_cent_in_every_terrain_material() -> void:
	assert_bool(TerrainMaterial.SHADER_CODE.contains("colour = vec3(dot(colour, vec3(0.2126, 0.7152, 0.0722)) * 0.45);")).is_true()
	assert_bool(TerrainMaterial.NEUTRAL_SHADER_CODE.contains("base = vec3(dot(base, vec3(0.2126, 0.7152, 0.0722)) * 0.45);")).is_true()
	assert_float(TerrainMaterial.DIAGNOSTICS_DIM).is_equal(0.45)
	assert_float(TerrainMaterial.diagnostics_grey_of(Vector3.ONE)).is_equal_approx(0.45, 1e-6)


## AC 7, the scene side: the chunk's rails and ballast take the diagnostics material, and give it back to their own look at null.
func test_a_track_chunk_takes_a_diagnostics_material_and_gives_it_back() -> void:
	var vertices := PackedVector3Array([Vector3(0, 0, 0), Vector3(1, 0, 0), Vector3(0, 0, 1)])
	var normals := PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP])
	var uvs := PackedVector2Array([Vector2(0, 0), Vector2(0, 1), Vector2(1, 0)])
	var indices := PackedInt32Array([0, 1, 2])
	var info := {"chunk_index": 0, "surface": "rail_left", "station_start": 0.0, "station_end": 10.0, "tile_origin": [0.0, 0.0, 0.0]}
	var chunk := TrackChunk.build(info, vertices, normals, uvs, indices, TrackMaterials.rail_material())
	auto_free(chunk)
	var material := ShaderMaterial.new()
	chunk.set_diagnostics(material)
	var mesh := chunk.get_node("Mesh") as MeshInstance3D
	assert_object(mesh.material_override).is_same(material)
	assert_int(mesh.cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
	chunk.set_diagnostics(null)
	assert_object(mesh.material_override).is_null()
	assert_int(mesh.cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_ON)


## AC 7, the scene side: the scene writes the diagnostics global once a frame, on for Diagnostics only, through the seam.
func test_the_diagnostics_global_is_written_for_the_diagnostics_mode_only() -> void:
	_MAIN.set_global_seam(func(param: StringName, value: Variant) -> void: _seen_globals.append([param, value]))
	var view := ViewState.new()
	view.set_mode(ViewState.DIAGNOSTICS)
	_MAIN.apply_diagnostics_global(view)
	assert_bool(_seen_globals.has([&"diagnostics_on", true])).is_true()
	_seen_globals.clear()
	view.set_mode(ViewState.XRAY)
	_MAIN.apply_diagnostics_global(view)
	assert_bool(_seen_globals.has([&"diagnostics_on", false])).is_true()


## Review item 1: the overlay is drawn in the alpha pass at alpha 1 with the depth test off, from a material at render priority 127.
func test_the_overlay_shader_draws_at_alpha_one_with_the_depth_test_off() -> void:
	var code := TrackDiagnostics.SHADER_CODE
	assert_bool(code.contains("render_mode unshaded, blend_mix, depth_test_disabled;")).is_true()
	assert_bool(code.contains("\tALPHA = 1.0;\n}")).is_true()
	var material := TrackDiagnostics.material_for(_synthetic(50))
	assert_int(material.render_priority).is_equal(127)
	assert_int(TrackDiagnostics.RENDER_PRIORITY).is_equal(127)


## Review item 1: the vertex stage widens each vertex along its horizontal normal, in model space, by half of 2.5 px at its depth.
func test_the_overlay_widens_each_vertex_by_half_the_minimum_width_in_metres_at_its_depth() -> void:
	var code := TrackDiagnostics.SHADER_CODE
	assert_bool(code.contains("void vertex() {")).is_true()
	assert_bool(code.contains("float depth = -(MODELVIEW_MATRIX * vec4(VERTEX, 1.0)).z;")).is_true()
	assert_bool(code.contains("float metres_per_px = 2.0 * depth / (abs(PROJECTION_MATRIX[1][1]) * VIEWPORT_SIZE.y);")).is_true()
	assert_bool(code.contains("vec2 lateral = NORMAL.xz;")).is_true()
	assert_bool(code.contains("if (len > 0.05) {")).is_true()
	assert_bool(code.contains("VERTEX.xz += lateral / len * (0.5 * min_width_px * metres_per_px);")).is_true()
	assert_float(TrackDiagnostics.MIN_WIDTH_PX).is_equal(2.5)
	var material := TrackDiagnostics.material_for(_synthetic(50))
	assert_float(float(material.get_shader_parameter(&"min_width_px"))).is_equal(2.5)


## Review item 5: the shader reads one channel per quantity, maps the cant ramp by |t| and the diverging ramps by 0.5 + 0.5 t, and
## picks the band colour by the ratio.
func test_the_shader_picks_the_channel_of_each_quantity_and_maps_the_ramp() -> void:
	var code := TrackDiagnostics.SHADER_CODE
	assert_bool(code.contains("float v = pick(values_at(UV.y));")).is_true()
	assert_bool(code.contains("return v.r;")).is_true()
	assert_bool(code.contains("return v.g;")).is_true()
	assert_bool(code.contains("return v.b;")).is_true()
	assert_bool(code.contains("float t = extent > 0.0 ? clamp(v / extent, -1.0, 1.0) : 0.0;")).is_true()
	assert_bool(code.contains("float u = quantity == 1 ? abs(t) : 0.5 + 0.5 * t;")).is_true()
	assert_bool(code.contains("texture(palette_tex, vec2(u, (float(quantity) + 0.5) / 3.0)).rgb;")).is_true()
	assert_bool(code.contains("colour = band_neutral;")).is_true()
	assert_bool(code.contains("colour = band_amber;")).is_true()
	assert_bool(code.contains("colour = band_over;")).is_true()
	assert_int(int(TrackDiagnostics.QUANTITY_INDEX[ViewState.CURVATURE])).is_equal(0)
	assert_int(int(TrackDiagnostics.QUANTITY_INDEX[ViewState.CANT])).is_equal(1)
	assert_int(int(TrackDiagnostics.QUANTITY_INDEX[ViewState.GRADIENT])).is_equal(2)


## Review item 8: 0 sits where 0 falls on the bar, and is left out when 0 is outside the range.
func test_the_legend_zero_fraction_places_0_on_the_bar_or_leaves_it_out() -> void:
	assert_float(DiagnosticsLegend.zero_fraction(Vector2(-0.004, 0.010))).is_equal_approx(4.0 / 14.0, 1e-6)
	assert_float(DiagnosticsLegend.zero_fraction(Vector2(0.0, 160.0))).is_equal(0.0)
	assert_float(DiagnosticsLegend.zero_fraction(Vector2(-160.0, 0.0))).is_equal(1.0)
	assert_float(DiagnosticsLegend.zero_fraction(Vector2(10.0, 160.0))).is_equal(-1.0)
	assert_float(DiagnosticsLegend.zero_fraction(Vector2(-160.0, -10.0))).is_equal(-1.0)


## Review item 8: the zero label is centred on its fraction of the bar and kept inside the row; the ends sit at the bar's ends.
func test_the_legend_places_the_zero_label_where_zero_falls_on_the_bar() -> void:
	var row := Control.new()
	row.size = Vector2(200.0, 16.0)
	auto_free(row)
	var low := Label.new()
	low.text = "-4.0"
	var high := Label.new()
	high.text = "+10.0"
	var zero := Label.new()
	zero.text = "0"
	for label in [low, high, zero]:
		auto_free(label)
	DiagnosticsLegend._place_scale_labels(row, low, high, zero, 4.0 / 14.0)
	assert_float(zero.position.x).is_equal_approx(200.0 * 4.0 / 14.0 - zero.size.x * 0.5, 0.01)
	assert_float(high.position.x).is_equal_approx(200.0 - high.size.x, 0.01)
	assert_float(low.position.x).is_equal(0.0)


## Review item 8: a quantity zero all along the line says so, and draws no bar; the curvature side names its colours.
func test_a_quantity_zero_all_along_the_line_says_so_and_draws_no_bar() -> void:
	var legend := DiagnosticsLegend.new()
	auto_free(legend)
	legend.show_state(true, ViewState.CANT, ViewState.RAMP, Vector2.ZERO, 0.0)
	assert_bool(legend.texts().has("This line has no cant.")).is_true()
	assert_bool(legend.texts().has("0")).is_false()
	assert_int(_count_of(legend, TextureRect)).is_equal(0)
	legend.show_state(true, ViewState.CURVATURE, ViewState.RAMP, Vector2(-0.001, 0.002), 0.0)
	assert_int(_count_of(legend, TextureRect)).is_equal(1)
	assert_bool(legend.texts().has("This line has no curvature.")).is_false()


func _count_of(node: Node, type: Variant) -> int:
	var count := 1 if is_instance_of(node, type) else 0
	for child in node.get_children():
		count += _count_of(child, type)
	return count


## Review item 3: the legend's colour tokens are in both themes, and the Sandbox legend is dark.
func test_the_diagnostics_legend_colour_tokens_are_in_both_themes() -> void:
	for path in ["res://addons/coypu_shell/ui/theme/engineering_theme.tres", "res://addons/coypu_shell/ui/theme/sandbox_theme.tres"]:
		var theme := load(path) as Theme
		assert_object(theme).is_not_null()
		for token: StringName in [&"card", &"ink", &"caption"]:
			assert_bool(theme.has_color(token, &"DiagnosticsLegend")).append_failure_message("%s %s" % [path, token]).is_true()
	var sandbox := load("res://addons/coypu_shell/ui/theme/sandbox_theme.tres") as Theme
	assert_float(sandbox.get_color(&"card", &"DiagnosticsLegend").get_luminance()).is_less(0.3)


## A shell of the test's own, with its preferences kept in a file of the test's, as the scene keeps them.
func _shell_with_settings() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	var path := "user://t144c_wire_%d_%d.cfg" % [Time.get_ticks_usec(), _paths.size()]
	_paths.append(path)
	shell.use_settings(UserSettings.new(path))
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


## A corridor of the test's own, built from one ballast chunk and the table's sleepers, in the tree as a scene's corridor is.
func _corridor_of(table: AlignmentTable) -> TrackCorridor:
	var corridor := TrackCorridor.new()
	add_child(corridor)
	auto_free(corridor)
	corridor._alignment_id = "diagnostics-test"
	corridor._table = table
	var envelope := IpcEnvelope.new()
	envelope.result = {
		"chunks": [{"chunk_index": 0, "surface": "ballast", "station_start": 0.0, "station_end": 199.0, "tile_origin": [0.0, 0.0, 0.0]}],
	}
	envelope.blobs = {
		"vertices_0_ballast": PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)]),
		"normals_0_ballast": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
		"uvs_0_ballast": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 1.0, 0.0]),
		"indices_0_ballast": PackedInt32Array([0, 1, 2]),
	}
	corridor._build_chunk_group(envelope, table)
	return corridor


func _chunks_of(corridor: TrackCorridor) -> Array:
	var found := []
	for wrapper in corridor.get_children():
		for child in wrapper.get_children():
			if child is TrackChunk:
				found.append(child)
	return found


func _sleepers_of(corridor: TrackCorridor) -> Array:
	var found := []
	for wrapper in corridor.get_children():
		for child in wrapper.get_children():
			if child is SleeperField:
				found.append(child)
	return found


## Review item 5: the scene's wiring, the real one, puts the override on the ballast, hides the sleepers and shows the legend when the view
## enters Diagnostics, and restores all three when it leaves.
func test_wiring_the_corridor_enters_and_leaves_diagnostics_on_the_view() -> void:
	var shell := await _shell_with_settings()
	var corridor := _corridor_of(_framed_table(200))
	_MAIN.wire_diagnostics(corridor, shell)
	var chunk := _chunks_of(corridor)[0] as TrackChunk
	var sleeper := _sleepers_of(corridor)[0] as SleeperField
	var mesh := chunk.get_node("Mesh") as MeshInstance3D
	assert_object(mesh.material_override).is_null()
	Session.view().set_mode(ViewState.DIAGNOSTICS)
	assert_object(mesh.material_override).is_not_null()
	assert_bool(sleeper.visible).is_false()
	assert_bool(shell.diagnostics_legend().visible).is_true()
	Session.view().set_mode(ViewState.REALISTIC)
	assert_object(mesh.material_override).is_null()
	corridor.update_lod(Vector3.ZERO)
	assert_bool(sleeper.visible).is_true()
	assert_bool(shell.diagnostics_legend().visible).is_false()


## Review item 5: a limit edit reaches the material's `limit` uniform at once, and the quantity's own limit is the one the shader reads.
func test_a_limit_edit_reaches_the_limit_uniform_at_once() -> void:
	var shell := await _shell_with_settings()
	var corridor := _corridor_of(_framed_table(200))
	_MAIN.wire_diagnostics(corridor, shell)
	Session.view().set_mode(ViewState.DIAGNOSTICS)
	Session.view().set_scale(ViewState.LIMITS)
	var material := (_chunks_of(corridor)[0] as TrackChunk).get_node("Mesh").material_override as ShaderMaterial
	assert_float(float(material.get_shader_parameter(&"limit_value"))).is_equal_approx(1.0 / 150.0, 1e-9)
	shell.settings_dialog().diagnostics_limit_changed.emit("heavy_rail", "min_radius_m", 40.0)
	assert_float(float(material.get_shader_parameter(&"limit_value"))).is_equal_approx(1.0 / 40.0, 1e-9)
	Session.view().set_quantity(ViewState.CANT)
	assert_float(float(material.get_shader_parameter(&"limit_value"))).is_equal_approx(160.0, 1e-9)
	shell.settings_dialog().diagnostics_limit_changed.emit("heavy_rail", "cant_mm", 90.0)
	assert_float(float(material.get_shader_parameter(&"limit_value"))).is_equal_approx(90.0, 1e-9)
	assert_int(int(material.get_shader_parameter(&"quantity"))).is_equal(1)
