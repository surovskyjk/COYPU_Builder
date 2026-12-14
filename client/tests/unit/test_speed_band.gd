extends GdUnitTestSuite
## The Speeds row of the bands under the profile (T-170 B2b, contract item 1, acceptance criterion 4). A Profile panel in edit mode reads
## a fake backend: `speeds.get` answers two tiers of the shape the backend sends (float32 blobs, each tier's `offset` and `count`),
## `design.get` the design's line speed, and every other read the Kralupy bands (`shared/golden/bands.json`).

const DESIGN := "design-k"
const SETTINGS := "user://test_speed_band.cfg"
const LINE_SPEED_KMH := 120.0
## Two tiers over the bands' stations; I100 holds a step (two values at 6000 m), as a tier's line does where its speed changes.
const STATIONS_I100: Array[float] = [0.0, 2000.0, 4000.0, 6000.0, 6000.0, 9000.0, 12000.0, 15000.0, 18184.0]
const SPEEDS_I100: Array[float] = [16.0, 22.0, 25.0, 25.0, 19.0, 21.0, 27.5, 24.0, 20.0]
const STATIONS_I150: Array[float] = [0.0, 3000.0, 7000.0, 11000.0, 14000.0, 18184.0]
const SPEEDS_I150: Array[float] = [18.0, 26.0, 30.0, 33.0, 28.0, 22.0]

var _stale := false
var _computed := true
var _calls: Array[String] = []
var _computes: Array = []


func before_test() -> void:
	_stale = false
	_computed = true
	_calls.clear()
	_computes.clear()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(SETTINGS))


func after_test() -> void:
	DirAccess.remove_absolute(ProjectSettings.globalize_path(SETTINGS))


func _res(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _speeds() -> IpcEnvelope:
	if not _computed:
		var missing := IpcEnvelope.new()
		missing.type = "err"
		missing.error = {"code": "E_NOT_FOUND", "message": "no speeds have been computed", "key": "speeds.not_computed"}
		return missing
	var stations := PackedFloat32Array(STATIONS_I100 + STATIONS_I150)
	var speeds := PackedFloat32Array(SPEEDS_I100 + SPEEDS_I150)
	var tiers := [
		{"tier": "I100", "converged": true, "iteration_count": 3, "offset": 0, "count": STATIONS_I100.size()},
		{"tier": "I150", "converged": true, "iteration_count": 4, "offset": STATIONS_I100.size(), "count": STATIONS_I150.size()},
	]
	return _res({"alignment_id": DESIGN, "revision": 7, "stale": _stale, "mode": "heavy_rail", "tiers": tiers, "warnings": [],
		"warning_refs": []}, {"station": stations, "speed": speeds, "cant": stations, "cant_deficiency": stations})


func _fake(method: String, _params: Dictionary) -> IpcEnvelope:
	_calls.append(method)
	if method == "speeds.get":
		return _speeds()
	if method == "design.get":
		return _res({"design_id": DESIGN, "line_speed_kmh": LINE_SPEED_KMH})
	return _res(GoldenLoader.load_golden("bands")["kralupy"])


func _compute(alignment_id: String, job_id: String) -> IpcEnvelope:
	_computes.append([alignment_id, job_id])
	_computed = true
	_stale = false
	return _res({"alignment_id": alignment_id, "revision": 8, "runs": [], "tiers": []})


## Coroutine: a Profile panel in edit mode on the design, its window the whole design, once the Speeds row has drawn.
func _panel() -> ProfilePanel:
	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1200.0, 520.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1200.0, 520.0)
	panel.set_settings_path(SETTINGS)
	panel.set_request_override(_fake)
	panel.speed_band().set_compute_override(_compute)
	var stations := PackedFloat64Array([0.0, 9000.0, 18184.0])
	var values := PackedFloat64Array([165.0, 166.0, 167.0])
	var zero := PackedFloat64Array([0.0, 0.0, 0.0])
	panel.show_profile({"station": stations, "rail_h": values, "ground_h": values, "flags": PackedByteArray([0, 0, 0]),
		"cut_area": zero, "fill_area": zero, "source": PackedByteArray(), "station_start": 0.0, "station_end": 18184.0,
		"template": {}, "source_names": []}, DESIGN)
	await panel.enter_design(DESIGN)
	await _until(func() -> bool: return panel.speed_band().status() != SpeedBand.Status.LOADING)
	panel.set_window_index(panel.window_choice().item_count - 1)
	await _drawn(panel)
	return panel


func _until(condition: Callable) -> bool:
	for i in 200:
		if bool(condition.call()):
			return true
		await get_tree().process_frame
	return bool(condition.call())


func _drawn(panel: ProfilePanel) -> Array[Dictionary]:
	panel.queue_redraw()
	panel.strip().queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	return panel.speed_band().drawn_lines()


func _tiers_of(lines: Array[Dictionary]) -> Array:
	return lines.map(func(line: Dictionary) -> String: return String(line["tier"]))


## `values` as the wire carries them: rounded to float32, then widened as the row widens them.
func _f64(values: Array) -> PackedFloat64Array:
	return PackedFloat64Array(Array(PackedFloat32Array(values)))


func _source(tier: String) -> Array:
	return [STATIONS_I100, SPEEDS_I100] if tier == "I100" else [STATIONS_I150, SPEEDS_I150]


# --- the values ---------------------------------------------------------------------------------------------------------

func test_each_tier_is_sliced_from_its_offset_and_count_in_the_blobs() -> void:
	var tiers := SpeedBand.tier_arrays(_speeds().result, _speeds().blobs)
	assert_array(_tiers_of(tiers)).is_equal(["I100", "I150"])
	assert_array(Array(tiers[0]["station"])).is_equal(Array(_f64(STATIONS_I100)))
	assert_array(Array(tiers[1]["speed_ms"])).is_equal(Array(_f64(SPEEDS_I150)))
	var broken := _speeds().result.duplicate(true)
	broken["tiers"][1]["count"] = 99
	assert_array(_tiers_of(SpeedBand.tier_arrays(broken, _speeds().blobs))).is_equal(["I100"])


func test_a_speed_between_two_stations_is_interpolated_and_a_step_reads_its_first_value() -> void:
	var stations := PackedFloat64Array([0.0, 100.0, 100.0, 300.0])
	var speeds := PackedFloat64Array([10.0, 20.0, 12.0, 16.0])
	assert_float(SpeedBand.speed_at(stations, speeds, 25.0)).is_equal_approx(12.5, 1e-12)
	assert_float(SpeedBand.speed_at(stations, speeds, 100.0)).is_equal_approx(20.0, 1e-12)
	assert_float(SpeedBand.speed_at(stations, speeds, 200.0)).is_equal_approx(14.0, 1e-12)
	assert_bool(is_nan(SpeedBand.speed_at(stations, speeds, 301.0))).is_true()
	assert_bool(is_nan(SpeedBand.speed_at(stations, speeds, -1.0))).is_true()


func test_the_axis_top_is_the_first_step_above_the_fastest_value() -> void:
	assert_float(SpeedBand.axis_top_kmh([99.0, 118.8])).is_equal(120.0)
	assert_float(SpeedBand.axis_top_kmh([160.0])).is_equal(180.0)
	assert_float(SpeedBand.axis_top_kmh([])).is_equal(SpeedBand.AXIS_STEP_KMH)


# --- the row --------------------------------------------------------------------------------------------------------------

## The row is the panel's own, after the strip's bands, and its selector sits in the controls row while the panel edits a design.
func test_the_speeds_row_follows_the_strip_s_bands_and_its_selector_shows_in_edit_mode() -> void:
	var panel := await _panel()
	var keys := panel.strip().row_keys()
	assert_array(keys.slice(0, BandsStrip.BAND_ORDER.size())).is_equal(BandsStrip.BAND_ORDER)
	assert_str(String(keys[BandsStrip.BAND_ORDER.size()])).is_equal(String(SpeedBand.ROW_KEY))
	assert_str(panel.strip().row_title(SpeedBand.ROW_KEY)).is_equal("Speeds")
	var band := panel.speed_band()
	assert_object(band.selector().get_parent()).is_same(panel.controls_row())
	assert_bool(band.selector().visible).is_true()
	assert_float(band.line_speed_kmh()).is_equal(LINE_SPEED_KMH)
	panel.leave_design()
	assert_bool(band.selector().visible).is_false()
	assert_int(band.tiers().size()).is_equal(0)


## Acceptance criterion 4: each tier is drawn at its stations, its speeds in km/h on the row's axis, within pixel rounding.
func test_each_tier_is_drawn_at_its_stations_and_speeds_within_a_pixel() -> void:
	var panel := await _panel()
	var lines := panel.speed_band().drawn_lines()
	assert_array(_tiers_of(lines)).is_equal(["I100", "I150"])
	var plot := panel.plot_rect()
	var window := panel.view_window()
	var row := panel.strip().band_rect(SpeedBand.ROW_KEY)
	var bottom := row.end.y - SpeedBand.PAD_PX
	var scale := NAN
	for line: Dictionary in lines:
		var source := _source(String(line["tier"]))
		var points: PackedVector2Array = line["points"]
		assert_int(points.size()).is_equal((source[0] as Array).size())
		for i in points.size():
			var station := float(source[0][i])
			var kmh := float(source[1][i]) * 3.6
			assert_float(points[i].x).append_failure_message("%s at %.0f m" % [line["tier"], station]).is_equal_approx(
				ProfilePanel._x_of(station, plot, window), 0.5)
			assert_bool(row.has_point(Vector2(row.get_center().x, points[i].y))).is_true()
			if is_nan(scale):
				scale = (bottom - points[i].y) / kmh
			assert_float(points[i].y).append_failure_message("%s at %.0f m" % [line["tier"], station]).is_equal_approx(bottom - scale * kmh, 0.5)
	# The axis reaches the fastest value shown: 33 m/s is 118.8 km/h, under the 120 km/h line speed and the 140 km/h top.
	assert_float(scale).is_greater(0.0)
	var fastest_y := bottom - scale * 33.0 * 3.6
	assert_float(fastest_y).is_greater(row.position.y)


## Acceptance criterion 4: the selector filters the tiers drawn, and "All tiers" draws them all again.
func test_the_selector_filters_the_tiers_drawn() -> void:
	var panel := await _panel()
	var band := panel.speed_band()
	var selector := band.selector()
	assert_str(selector.get_item_text(0)).is_equal("All tiers")
	var i150 := -1
	for index in selector.item_count:
		if String(selector.get_item_metadata(index)) == "I150":
			i150 = index
	assert_int(i150).is_greater(0)
	selector.select(i150)
	selector.item_selected.emit(i150)
	assert_array(_tiers_of(await _drawn(panel))).is_equal(["I150"])
	assert_str(band.selected_tier()).is_equal("I150")
	selector.select(0)
	selector.item_selected.emit(0)
	assert_array(_tiers_of(await _drawn(panel))).is_equal(["I100", "I150"])


## Acceptance criterion 4: a reply the history has moved past is drawn faint and says so, and it offers the compute again.
func test_a_stale_reply_is_drawn_faint_and_says_so_until_a_compute() -> void:
	var panel := await _panel()
	var band := panel.speed_band()
	for line: Dictionary in band.drawn_lines():
		assert_bool(bool(line["stale"])).is_false()
		assert_float((line["colour"] as Color).a).is_equal(1.0)
	assert_bool(band.compute_button().visible).is_false()
	# An edit: the row reads the speeds again (the live test drives it through the backend's `document.changed`).
	_stale = true
	await band.refresh()
	assert_bool(band.is_stale()).is_true()
	var lines := await _drawn(panel)
	assert_int(lines.size()).is_equal(2)
	for line: Dictionary in lines:
		assert_bool(bool(line["stale"])).is_true()
		assert_float((line["colour"] as Color).a).is_equal_approx(SpeedBand.STALE_ALPHA, 1e-6)
	await _drawn(panel)
	assert_bool(band.compute_button().visible).is_true()
	await band.compute()
	assert_int(_computes.size()).is_equal(1)
	assert_bool(band.is_stale()).is_false()
	for line: Dictionary in await _drawn(panel):
		assert_bool(bool(line["stale"])).is_false()


## Contract item 1: with no speeds the row says so and offers "Compute speeds", which computes the design and reads its speeds.
func test_with_no_speeds_the_row_says_so_and_offers_the_compute() -> void:
	_computed = false
	var panel := await _panel()
	var band := panel.speed_band()
	assert_int(band.status()).is_equal(SpeedBand.Status.NOT_COMPUTED)
	assert_int(band.drawn_lines().size()).is_equal(0)
	await _drawn(panel)
	var button := band.compute_button()
	assert_bool(button.is_visible_in_tree()).is_true()
	assert_str(button.text).is_equal("Compute speeds")
	# The button sits right of the plot, in the readout column the strip leaves free, at the top of the row: it covers no line.
	var row := panel.strip().band_rect(SpeedBand.ROW_KEY)
	var at := button.get_global_rect()
	var strip_at := panel.strip().get_global_rect()
	assert_float(at.position.x).is_greater_equal(strip_at.end.x)
	assert_float(at.end.x).is_less_equal(panel.get_global_rect().end.x)
	assert_float(at.position.y).is_between(strip_at.position.y + row.position.y, strip_at.position.y + row.end.y)
	button.pressed.emit()
	assert_bool(await _until(func() -> bool: return band.status() == SpeedBand.Status.READY)).is_true()
	assert_array(_computes[0]).is_equal([DESIGN, _computes[0][1]])
	assert_str(String(_computes[0][1])).is_not_empty()
	assert_array(_tiers_of(await _drawn(panel))).is_equal(["I100", "I150"])
	assert_bool(button.visible).is_false()


## Contract item 1: the row follows the shared station cursor and reads each tier's speed there; the pointer over the row moves the
## cursor and reads the station, speed and tier of the line nearest to it.
func test_the_row_follows_the_shared_cursor_and_the_pointer_reads_station_speed_and_tier() -> void:
	var panel := await _panel()
	var band := panel.speed_band()
	EventBus.station_hovered.emit(DESIGN, 5000.0, &"test")
	await _drawn(panel)
	var i100 := SpeedBand.speed_at(_f64(STATIONS_I100), _f64(SPEEDS_I100), 5000.0)
	var i150 := SpeedBand.speed_at(_f64(STATIONS_I150), _f64(SPEEDS_I150), 5000.0)
	assert_float(i100).is_equal_approx(25.0, 1e-5)
	assert_float(i150).is_equal_approx(28.0, 1e-5)
	assert_str(band.readout()).contains(Fmt.station(5000.0))
	assert_str(band.readout()).is_equal("%s · I100 %s · I150 %s km/h" % [Fmt.station(5000.0), Fmt.number(i100 * 3.6, 1), Fmt.number(i150 * 3.6, 1)])
	var heard: Array = []
	var listener := func(alignment_id: String, station: float, source: StringName) -> void: heard.append([alignment_id, station, source])
	EventBus.station_hovered.connect(listener)
	var line: Dictionary = band.drawn_lines()[1]
	var point: Vector2 = (line["points"] as PackedVector2Array)[2]
	band.pointer_at(point + Vector2(0.0, 1.0))
	EventBus.station_hovered.disconnect(listener)
	await _drawn(panel)
	assert_int(heard.size()).is_equal(1)
	assert_str(String(heard[0][0])).is_equal(DESIGN)
	assert_float(float(heard[0][1])).is_equal_approx(7000.0, (panel.view_window().y - panel.view_window().x) / panel.plot_rect().size.x)
	var station := float(heard[0][1])
	var expected := SpeedBand.speed_at(_f64(STATIONS_I150), _f64(SPEEDS_I150), station)
	assert_str(band.readout()).is_equal("I150 · %s · %s" % [Fmt.station(station), Fmt.speed_kmh(expected)])
	band.pointer_at(Vector2(NAN, NAN))
	await _drawn(panel)
	assert_str(band.readout()).is_empty()


## T-199: without computed speeds the Speeds row is one line high, its note and the Compute button on that line; with speeds it keeps
## its full height.
func test_the_speeds_row_is_one_line_without_runs_and_full_height_with_them() -> void:
	_computed = false
	var panel := await _panel()
	var band := panel.speed_band()
	var strip := panel.strip()
	var line := strip.line_height()
	assert_float(strip.band_height(SpeedBand.ROW_KEY)).is_equal(ceilf(SpeedBand.NO_RUN_LINES * line + 2.0 * BandsStrip.BAND_PAD_PX))
	await _drawn(panel)
	var row := strip.band_rect(SpeedBand.ROW_KEY)
	var button := band.compute_button()
	var at := button.get_global_rect()
	var strip_at := strip.get_global_rect()
	assert_float(at.position.y).is_greater_equal(strip_at.position.y + row.position.y)
	assert_float(at.end.y).append_failure_message("the button %s is taller than the one-line row %s" % [at, row]).is_less_equal(
		strip_at.position.y + row.end.y)
	_computed = true
	band.refresh()
	assert_bool(await _until(func() -> bool: return band.status() == SpeedBand.Status.READY)).is_true()
	assert_float(strip.band_height(SpeedBand.ROW_KEY)).is_equal(ceilf(SpeedBand.ROW_LINES * line + 2.0 * BandsStrip.BAND_PAD_PX))
