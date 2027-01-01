extends GdUnitTestSuite
## T-136 Part B: the five-step import dialog against a fake backend. No backend runs; each request is answered from a
## queue the test fills (the last reply of a queue repeats), and the busy backoff is recorded, not slept.
## Every assertion compares with a literal, never with a widget's own value, and the numbers the wire carries are fed
## in JSON shape (floats). The live half is `integration/test_import_dialog_live.gd` (Part C).

const _FILE_LAS := "/tmp/coypu_test/a.las"
const _FILE_TIF := "/tmp/coypu_test/dem.tif"
const _NODATA_FLOAT32 := -3.4028234663852886e38
## The shortest text that reads back as _NODATA_FLOAT32 in Godot: its 17 digits, as the reader gives them.
const _NODATA_TEXT := "-3.4028234663852890e+38"
const _TIMEOUT_TEXT := "The import is taking longer than expected — it may still finish; check the data sources before importing again"
const _NOT_FOUND_TEXT := "A file could not be found — choose it again"
const _EMPTY_TEXT := "Nothing of this data lies inside the clip — widen the clip or choose none"
const _NO_PROJECT_TEXT := "Open or create a project first — imported data belongs to a project"
const _TITLE_BAR_PX := 36
const _BUFFER_MAX_TEXT := "The buffer must be at most 5000 m"
const _NO_CRS_TEXT := "The project has no coordinate system yet — import an alignment first"
const _ONLINE_ALIGNMENT_TEXT := "An online source is cut to a corridor around an alignment — import an alignment first"
const _NO_EARLIER_TEXT := "No earlier source of this kind and format"
const _FILE_NO_CRS_TEXT := "This file declares no coordinate system — choose one"
const _PROVIDER_CLIP_TEXT := "An online source is always clipped: a corridor or a box, not the whole file."
const _FILE_CLIP_TEXT := "The part of the file that is imported. None imports everything the file holds."
const _PROVIDERS_FAILED_TEXT := "The online sources could not be listed — the calculation service did not answer."
const _PROVIDERS_NONE_TEXT := "No online sources are available."
const _SUGGESTED_TEXT := "Suggested from the file names; check it."
const _PLAIN_ATTRIBUTION_TEXT := "Shown in Data sources."
const _PLAIN_LICENCE_TEXT := "The terms the data is shared under."


## A pause or a reply that the test releases with `fired.emit()`.
class Tick extends RefCounted:
	signal fired


## The fake backend: `request` answers from `replies[method]` in order, and `gates[method]` holds a method until the
## test releases it. Every call is recorded in `calls`.
class FakeBackend extends RefCounted:
	var calls: Array = []
	var delays: Array = []
	var replies: Dictionary = {}
	var gates: Dictionary = {}

	func reply(method: String, envelopes: Array) -> void:
		replies[method] = envelopes

	func request(method: String, params: Dictionary) -> IpcEnvelope:
		calls.append({"method": method, "params": params.duplicate(true)})
		if gates.has(method):
			await (gates[method] as Tick).fired
		var queue: Array = replies.get(method, [])
		if queue.is_empty():
			var missing := IpcEnvelope.new()
			missing.type = "err"
			missing.error = {"code": "E_INTERNAL", "message": "no fake reply for %s" % method}
			return missing
		if queue.size() == 1:
			return queue[0] as IpcEnvelope
		return queue.pop_front() as IpcEnvelope

	func record_delay(seconds: float) -> void:
		delays.append(seconds)

	func params_of(method: String) -> Array:
		var found: Array = []
		for call: Dictionary in calls:
			if call["method"] == method:
				found.append(call["params"])
		return found

	func count(method: String) -> int:
		return params_of(method).size()


static func _envelope(type: String, error: Dictionary, result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.error = error
	envelope.result = result
	return envelope


static func _res(result: Dictionary) -> IpcEnvelope:
	return _envelope("res", {}, result)


static func _err(code: String, message: String = "") -> IpcEnvelope:
	return _envelope("err", {"code": code, "message": message}, {})


static func _formats() -> IpcEnvelope:
	return _res({
		"readers": [
			{"format_id": "las", "kinds": ["terrain"], "suffixes": [".las", ".laz", ".zip"]},
			{"format_id": "geotiff", "kinds": ["terrain", "imagery"], "suffixes": [".tif", ".tiff"]},
		],
		"providers": [],
	})


static func _crs_search() -> IpcEnvelope:
	return _res({"results": [
		{"code": "EPSG:5514", "name": "S-JTSK / Krovak East North", "kind": "projected", "area": null, "deprecated": false},
		{"code": "EPSG:5513", "name": "S-JTSK / Krovak", "kind": "projected", "area": null, "deprecated": false},
	]})


static func _las_report(declared: Variant = "EPSG:5514") -> IpcEnvelope:
	return _res({
		"format_id": "las",
		"kind": "terrain",
		"declared_crs": declared,
		"extent": [-746900.0, -1025200.0, -746500.0, -1025000.0],
		"counts": {"points": 1200, "sample_points": 1000, "sample_class_2": 600, "sample_class_6": 300, "sample_class_9": 100},
		"suggested_settings": {
			"horizontal_crs": declared, "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": null, "point_classes": null, "display_resolution_m": null, "nodata": null,
		},
		"licence_hint": "Open survey data",
		"warnings": ["the CRS record in the header could not be parsed"],
	})


## A GeoTIFF terrain with the given no-data suggestion (null for none) and a display resolution of 2.0 suggested.
static func _geotiff_report(nodata: Variant) -> IpcEnvelope:
	return _res({
		"format_id": "geotiff",
		"kind": "terrain",
		"declared_crs": "EPSG:5514",
		"extent": [-746900.0, -1025200.0, -746500.0, -1025000.0],
		"counts": {"width": 4000, "height": 3000, "bands": 1},
		"suggested_settings": {
			"horizontal_crs": "EPSG:5514", "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": null, "point_classes": null, "display_resolution_m": 2.0, "nodata": nodata,
		},
		"licence_hint": null,
		"warnings": ["resolution: cell size 0.5 x 0.5 (source units)"],
	})


static func _raster_report() -> IpcEnvelope:
	return _res({
		"format_id": "geotiff",
		"kind": "imagery",
		"declared_crs": "EPSG:5514",
		"extent": [-746900.0, -1025200.0, -746500.0, -1025000.0],
		"counts": {"width": 400, "height": 300, "bands": 1},
		"suggested_settings": {
			"horizontal_crs": "EPSG:5514", "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": null, "point_classes": null, "display_resolution_m": 2.0, "nodata": null,
		},
		"licence_hint": null,
		"warnings": ["resolution: cell size 2 x 2 (source units)"],
	})


static func _run_ok(added: int = 3) -> IpcEnvelope:
	return _res({
		"source_id": "src-1", "name": "Kralupy DMR", "effective_crs": "EPSG:5514",
		"transformation": "none", "transformation_accuracy_m": 0.0,
		"added": added, "changed": 0, "unchanged": 0, "removed": 0, "warnings": [],
	})


static func _one_alignment(station_start: float, station_end: float) -> Array[Dictionary]:
	var alignments: Array[Dictionary] = [{"alignment_id": "al-1", "name": "Track", "station_start": station_start, "station_end": station_end}]
	return alignments


func before_test() -> void:
	Session.set_project_info({"project_id": "p-test", "crs": "EPSG:5514"})


func after_test() -> void:
	Session.set_source_request_override(Callable())
	Session.set_project_info({})


func _backend() -> FakeBackend:
	var backend := FakeBackend.new()
	backend.reply("import.formats", [_formats()])
	backend.reply("crs.search", [_crs_search()])
	backend.reply("source.get", [_err("E_NOT_FOUND", "no such source")])
	return backend


func _dialog(backend: FakeBackend) -> ImportDialog:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.requester = backend.request
	dialog.wait = backend.record_delay
	return dialog


## Opens the dialog on `files`, inspects them and moves to Settings.
func _to_settings(dialog: ImportDialog, files: PackedStringArray = PackedStringArray([_FILE_LAS])) -> void:
	dialog.prepare([])
	dialog.set_files(files)
	await dialog.go_next()
	await dialog.go_next()


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


## Types `text` into a number field the way a user does: the text is shown, then the edit is reported.
func _type(field: NumberField, text: String) -> void:
	field.text = text
	field.text_changed.emit(text)


func _press(keycode: Key) -> void:
	var press := InputEventKey.new()
	press.keycode = keycode
	press.physical_keycode = keycode
	press.pressed = true
	get_viewport().push_input(press)
	var release := press.duplicate() as InputEventKey
	release.pressed = false
	get_viewport().push_input(release)


func _assert_disabled_with_reason(dialog: ImportDialog, reason: String) -> void:
	var primary := dialog.primary_button()
	assert_bool(primary.disabled).append_failure_message("the primary button is enabled, expected: %s" % reason).is_true()
	assert_str(dialog.hint_label().text).is_equal(reason)
	assert_str(primary.tooltip_text).is_equal(reason)


## The window lies inside a 1280 x 720 screen, buttons included (the bottom edge of the window is the bottom of the buttons),
## and its 36 px title bar, drawn above the window, is on the screen too.
func _assert_inside_1280_by_720(dialog: ImportDialog, where: String) -> void:
	var right := dialog.position.x + dialog.size.x
	var bottom := dialog.position.y + dialog.size.y
	assert_bool(dialog.position.x >= 0 and dialog.position.y >= _TITLE_BAR_PX and right <= 1280 and bottom <= 720) \
		.append_failure_message("%s: the window is at %s with size %s, outside 1280 x 720 or under its 36 px title bar" % [where, dialog.position, dialog.size]) \
		.is_true()
	# Centred on the screen after the step change (the re-centre), not left where an earlier, smaller page put it.
	var centred := Vector2i((1280 - dialog.size.x) / 2, (720 - dialog.size.y) / 2)
	assert_bool(dialog.position == centred) \
		.append_failure_message("%s: the window is at %s, not centred at %s" % [where, dialog.position, centred]) \
		.is_true()
	# The window is at least as tall as its contents, so nothing is cut off at the bottom.
	assert_bool(dialog.size.y >= dialog.get_contents_minimum_size().y) \
		.append_failure_message("%s: the window (%d px) is shorter than its contents (%d px)" % [where, dialog.size.y, dialog.get_contents_minimum_size().y]) \
		.is_true()


func test_no_crs_report_keeps_import_disabled_until_a_crs_is_chosen() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report(null)])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_INSPECT)
	assert_array(Array(dialog.report_texts())).append_failure_message("the no-CRS notice is missing") \
		.contains(["No coordinate system declared — choose one in Settings"])
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	_assert_disabled_with_reason(dialog, "Choose a coordinate system for this data")

	dialog.horizontal_picker().set_code("EPSG:5514")
	assert_bool(dialog.primary_button().disabled).is_false()
	assert_str(dialog.hint_label().text).is_empty()
	await dialog.go_next()
	assert_int(backend.count("import.run")).is_equal(1)


func test_suggested_settings_prefill_every_field() -> void:
	var backend := _backend()
	var report := _las_report("EPSG:5514")
	(report.result["suggested_settings"] as Dictionary).merge({
		"vertical_crs": "EPSG:5705",
		"coordinate_order": "NE",
		"linear_unit_m": 0.3048,
		"clip": {"type": "corridor", "buffer_m": 120.0, "alignment_ids": [], "station_from": null, "station_to": null},
		"point_classes": [2.0, 9.0],
	}, true)
	backend.reply("import.inspect", [report])
	var dialog := _dialog(backend)
	await _to_settings(dialog)

	assert_str(dialog.horizontal_picker().code()).is_equal("EPSG:5514")
	assert_str(dialog.vertical_picker().code()).is_equal("EPSG:5705")
	assert_int(dialog.order_choice().selected).is_equal(2)
	assert_float(dialog.unit_field().value()).is_equal(0.3048)
	assert_int(dialog.clip_choice().selected).is_equal(ImportDialog.CLIP_CORRIDOR)
	assert_float(dialog.buffer_field().value()).is_equal(120.0)
	assert_bool(dialog.station_check().button_pressed).is_false()
	var states := []
	for check in dialog.class_checks():
		states.append([int(check.get_meta(&"class_code")), check.button_pressed])
	assert_array(states).contains_exactly([[2, true], [6, false], [9, true]])
	assert_str(dialog.name_field().text).is_equal("a")
	assert_bool(dialog.resolution_row().visible).is_false()

	var classes: Array = dialog.settings_snapshot()["point_classes"]
	assert_int(typeof(classes[0])).append_failure_message("the class codes are sent as floats").is_equal(TYPE_INT)
	assert_int(typeof(classes[1])).append_failure_message("the class codes are sent as floats").is_equal(TYPE_INT)
	assert_bool(dialog.settings_snapshot() == {
		"horizontal_crs": "EPSG:5514",
		"vertical_crs": "EPSG:5705",
		"coordinate_order": "NE",
		"linear_unit_m": 0.3048,
		"clip": {"type": "corridor", "buffer_m": 120.0, "alignment_ids": [], "station_from": null, "station_to": null},
		"point_classes": [2, 9],
		"display_resolution_m": null,
		"nodata": null,
		"near_band_m": 150.0,
		"tree_spacing_m": 7.0,
	}).is_true()


func test_edits_are_sent_verbatim() -> void:
	# A GeoTIFF, corridor with a station range that reaches past the alignment's start, a display resolution and a
	# no-data value that is left alone, then unticked and ticked again.
	var raster_backend := _backend()
	raster_backend.reply("import.inspect", [_geotiff_report(_NODATA_FLOAT32)])
	raster_backend.reply("import.run", [_run_ok()])
	var raster := _dialog(raster_backend)
	raster.prepare(_one_alignment(12345.6789, 18184.9717))
	raster.set_files(PackedStringArray([_FILE_TIF]))
	await raster.go_next()
	await raster.go_next()

	raster.horizontal_picker().set_code("EPSG:5513")
	raster.vertical_picker().set_code("EPSG:5705")
	raster.order_choice().select(2)
	raster.order_choice().item_selected.emit(2)
	_type(raster.unit_field(), "0.3048006096")
	_type(raster.buffer_field(), "120")
	raster.station_check().button_pressed = true
	_type(raster.station_from_field(), "12000.25")
	_type(raster.station_to_field(), "15500.5")
	raster.resolution_check().button_pressed = true
	_type(raster.resolution_field(), "0.125")
	assert_str(raster.nodata_field().text).is_equal(_NODATA_TEXT)
	raster.nodata_check().button_pressed = false
	assert_bool(raster.settings_snapshot()["nodata"] == null).is_true()
	raster.nodata_check().button_pressed = true
	assert_float(raster.settings_snapshot()["nodata"]).is_equal(_NODATA_FLOAT32)
	await raster.go_next()

	var raster_sent := raster_backend.params_of("import.run")[0] as Dictionary
	assert_bool(raster_sent["settings"] == {
		"horizontal_crs": "EPSG:5513",
		"vertical_crs": "EPSG:5705",
		"coordinate_order": "NE",
		"linear_unit_m": 0.3048006096,
		"clip": {"type": "corridor", "buffer_m": 120.0, "alignment_ids": [], "station_from": 12000.25, "station_to": 15500.5},
		"point_classes": null,
		"display_resolution_m": 0.125,
		"nodata": _NODATA_FLOAT32,
		"near_band_m": 150.0,
		"tree_spacing_m": 7.0,
	}).append_failure_message("the raster settings sent differ from the settings entered: %s" % str(raster_sent["settings"])).is_true()
	assert_str(String(raster_sent["name"])).is_equal("dem")

	# A LAS: a bounding box of literals, the vertical CRS, the East-North order, one class unticked, and a name.
	var las_backend := _backend()
	las_backend.reply("import.inspect", [_las_report("EPSG:5514")])
	las_backend.reply("import.run", [_run_ok()])
	var las := _dialog(las_backend)
	await _to_settings(las)
	las.vertical_picker().set_code("EPSG:5705")
	las.order_choice().select(1)
	las.order_choice().item_selected.emit(1)
	_type(las.unit_field(), "0.3048006096")
	las.clip_choice().select(ImportDialog.CLIP_BBOX)
	las.clip_choice().item_selected.emit(ImportDialog.CLIP_BBOX)
	_type(las.bbox_fields()[0], "-746900")
	_type(las.bbox_fields()[1], "-1025200")
	_type(las.bbox_fields()[2], "-746500")
	_type(las.bbox_fields()[3], "-1025000")
	las.class_checks()[1].button_pressed = false
	las.name_field().text = "Kralupy DMR"
	await las.go_next()

	var las_sent := las_backend.params_of("import.run")[0] as Dictionary
	assert_bool(las_sent["settings"] == {
		"horizontal_crs": "EPSG:5514",
		"vertical_crs": "EPSG:5705",
		"coordinate_order": "EN",
		"linear_unit_m": 0.3048006096,
		"clip": {"type": "bbox", "min_e": -746900.0, "min_n": -1025200.0, "max_e": -746500.0, "max_n": -1025000.0},
		"point_classes": [2, 9],
		"display_resolution_m": null,
		"nodata": null,
		"near_band_m": 150.0,
		"tree_spacing_m": 7.0,
	}).append_failure_message("the LAS settings sent differ from the settings entered: %s" % str(las_sent["settings"])).is_true()
	assert_array(las_sent["paths"]).contains_exactly([_FILE_LAS])
	assert_str(String(las_sent["name"])).is_equal("Kralupy DMR")


func test_busy_retries_with_backoff() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var busy := _err("E_BUSY", "busy")
	backend.reply("import.run", [busy, busy, busy, busy, _run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	await dialog.go_next()

	assert_array(backend.delays).contains_exactly([0.5, 1.0, 2.0, 4.0])
	assert_int(backend.count("import.run")).is_equal(5)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)


## Review decision 3: with a horizontal CRS already chosen, the backend's `E_CRS_REQUIRED` is about the project, so the
## dialog shows the project's sentence on the Source step and does not send the user back to Settings.
func test_crs_required_from_an_import_stays_out_of_settings() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_err("E_CRS_REQUIRED", "project has no CRS; import an alignment first")])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)
	await dialog.go_next()

	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SOURCE)
	assert_str(dialog.error_text()).is_equal(_NO_CRS_TEXT)
	assert_bool(dialog.settings_error_shown()).is_false()


## A file that declares no CRS, with no horizontal CRS chosen, is the one case that goes back to Settings and focuses the CRS
## field. The import itself cannot reach it through the gate on Settings, so the reply is delivered to the error router.
func test_a_file_without_a_crs_returns_to_settings_and_focuses_the_crs_field() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report(null)])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)
	dialog._fail_import(_err("E_CRS_REQUIRED", "the source declares no CRS"))

	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	assert_str(dialog.error_text()).is_equal(_FILE_NO_CRS_TEXT)
	assert_bool(dialog.horizontal_picker().line_edit().has_focus()) \
		.append_failure_message("the CRS field did not take the focus").is_true()


## Review decision 3, the gate: a project without a coordinate system cannot start an import, and the reason says so.
func test_the_source_step_needs_a_project_coordinate_system() -> void:
	Session.set_project_info({"project_id": "p-test"})
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	_assert_disabled_with_reason(dialog, _NO_CRS_TEXT)
	await dialog.go_next()
	assert_int(backend.count("import.inspect")).append_failure_message("Next inspected without a project CRS").is_equal(0)

	Session.set_project_info({"project_id": "p-test", "crs": "EPSG:5514"})
	assert_bool(dialog.primary_button().disabled).append_failure_message("a project CRS did not enable Next").is_false()


func test_file_filters_come_from_import_formats() -> void:
	var backend := _backend()
	var dialog := _dialog(backend)
	dialog.prepare([])
	assert_array(backend.params_of("import.formats")).has_size(1)
	assert_array(Array(dialog.file_filters())).contains_exactly([
		"*.las, *.laz, *.zip, *.tif, *.tiff ; All supported",
		"*.las, *.laz, *.zip ; LAS point cloud",
		"*.tif, *.tiff ; GeoTIFF raster",
	])

	backend.reply("import.formats", [_res({"readers": [
		{"format_id": "raster-image", "kinds": ["imagery"], "suffixes": [".png"]},
	], "providers": []})])
	dialog.prepare([])
	assert_array(Array(dialog.file_filters())).contains_exactly([
		"*.png ; All supported",
		"*.png ; Georeferenced image",
	])


func test_escape_closes_and_enter_presses_the_primary_button() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)

	# Enter in a text field (the name, a LineEdit) presses the enabled Import button.
	dialog.name_field().grab_focus()
	await _frames(1)
	_press(KEY_ENTER)
	await _frames(3)
	assert_int(backend.count("import.run")) \
		.append_failure_message("Enter in a text field did not press the primary button").is_equal(1)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)

	_press(KEY_ESCAPE)
	await _frames(2)
	assert_bool(dialog.visible).append_failure_message("Escape did not close the dialog").is_false()


func test_a_successful_import_emits_sources_changed() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	var got: Array = []
	var handler := func(kind: String) -> void: got.append(kind)
	EventBus.sources_changed.connect(handler)
	await _to_settings(dialog)
	await dialog.go_next()
	EventBus.sources_changed.disconnect(handler)
	assert_array(got).contains_exactly(["terrain"])


func test_rasters_show_resolution_and_nodata_others_do_not() -> void:
	var las_backend := _backend()
	las_backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var las_dialog := _dialog(las_backend)
	await _to_settings(las_dialog)
	assert_bool(las_dialog.resolution_row().visible).is_false()
	assert_bool(las_dialog.nodata_row().visible).is_false()

	var raster_backend := _backend()
	raster_backend.reply("import.inspect", [_geotiff_report(null)])
	var raster_dialog := _dialog(raster_backend)
	await _to_settings(raster_dialog, PackedStringArray([_FILE_TIF]))
	assert_bool(raster_dialog.resolution_row().visible).is_true()
	assert_bool(raster_dialog.nodata_row().visible).is_true()
	assert_bool(raster_dialog.resolution_check().button_pressed).is_true()
	assert_float(raster_dialog.resolution_field().value()).is_equal(2.0)
	assert_bool(raster_dialog.nodata_check().button_pressed).is_false()
	assert_bool(raster_dialog.settings_snapshot()["nodata"] == null).is_true()
	assert_str(raster_dialog.nodata_field().text).is_equal("-9999")


func test_a_reader_with_one_kind_shows_the_kind_as_text() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_bool(dialog.kind_choice().visible).is_false()
	assert_str(dialog.kind_text().text).is_equal("Terrain")
	assert_bool(dialog.kind_text().visible).is_true()


func test_all_classes_checked_keeps_the_suggestion_and_unchecking_sends_the_list() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)

	assert_int(dialog.class_checks().size()).is_equal(3)
	assert_bool(dialog.settings_snapshot()["point_classes"] == null) \
		.append_failure_message("every class ticked should keep the suggestion (null), not a list").is_true()

	dialog.class_checks()[1].button_pressed = false
	assert_bool(dialog.settings_snapshot()["point_classes"] == [2, 9]).is_true()

	dialog.class_checks()[1].button_pressed = true
	assert_bool(dialog.settings_snapshot()["point_classes"] == null).is_true()


func test_point_classes_rule() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	# No list suggested, every class ticked: the suggestion (null).
	assert_bool(dialog.settings_snapshot()["point_classes"] == null).is_true()
	# One unticked: the sorted list of the ticked codes.
	dialog.class_checks()[1].button_pressed = false
	assert_bool(dialog.settings_snapshot()["point_classes"] == [2, 9]).is_true()
	# Ticked again: every class, so null.
	dialog.class_checks()[1].button_pressed = true
	assert_bool(dialog.settings_snapshot()["point_classes"] == null).is_true()

	# A list suggested as JSON floats, with a code the sample lacks (77): unchanged ticks send it verbatim, as ints.
	var report := _las_report("EPSG:5514")
	(report.result["suggested_settings"] as Dictionary)["point_classes"] = [2.0, 9.0, 77.0]
	backend.reply("import.inspect", [report])
	var listed := _dialog(backend)
	await _to_settings(listed)
	var sent: Array = listed.settings_snapshot()["point_classes"]
	assert_array(sent).contains_exactly([2, 9, 77])
	assert_int(typeof(sent[2])).is_equal(TYPE_INT)
	# Every box ticked: null.
	listed.class_checks()[1].button_pressed = true
	assert_bool(listed.settings_snapshot()["point_classes"] == null).is_true()
	# Back to the suggestion's ticks: the suggestion again.
	listed.class_checks()[1].button_pressed = false
	assert_bool(listed.settings_snapshot()["point_classes"] == [2, 9, 77]).is_true()
	# Another choice (class 9 unticked): the sorted list of the ticked codes.
	listed.class_checks()[2].button_pressed = false
	assert_bool(listed.settings_snapshot()["point_classes"] == [2]).is_true()


func test_corridor_is_the_default_only_with_an_alignment() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var plain := _dialog(backend)
	await _to_settings(plain)
	assert_int(plain.clip_choice().selected).is_equal(ImportDialog.CLIP_NONE)
	assert_bool(plain.settings_snapshot()["clip"] == null).is_true()

	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	await dialog.go_next()
	assert_int(dialog.clip_choice().selected).is_equal(ImportDialog.CLIP_CORRIDOR)
	assert_float(dialog.buffer_field().value()).is_equal(250.0)
	assert_bool(dialog.settings_snapshot()["clip"] == {
		"type": "corridor", "buffer_m": 250.0, "alignment_ids": [], "station_from": null, "station_to": null,
	}).is_true()
	assert_bool(dialog.station_row().visible).is_true()
	assert_bool(dialog.station_check().button_pressed).is_false()


func test_inspect_and_run_send_paths_and_the_reported_format() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_raster_report()])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	var files := PackedStringArray([_FILE_TIF, "/tmp/coypu_test/dem2.tif"])
	await _to_settings(dialog, files)
	assert_bool(dialog.kind_choice().disabled).append_failure_message("a reader with both kinds keeps Kind locked").is_false()
	dialog.name_field().text = ""
	await dialog.go_next()

	var inspect := backend.params_of("import.inspect")
	# T-163 Part B: the request names its job, so its Cancel can stop it
	var sent := (inspect[0] as Dictionary).duplicate()
	assert_str(String(sent.get("job_id", ""))).is_not_empty()
	sent.erase("job_id")
	assert_bool(sent == {"paths": [_FILE_TIF, "/tmp/coypu_test/dem2.tif"]}) \
		.append_failure_message("import.inspect sent %s" % str(inspect[0])).is_true()
	var run := backend.params_of("import.run")[0] as Dictionary
	assert_array(run["paths"]).contains_exactly([_FILE_TIF, "/tmp/coypu_test/dem2.tif"])
	assert_str(String(run["format_id"])).is_equal("geotiff")
	assert_str(String(run["kind"])).is_equal("imagery")
	assert_bool(run.has("name")).append_failure_message("an empty name must send no name").is_false()


func test_import_as_sends_the_kind_to_inspect() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_raster_report()])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.import_as_choice().select(2)
	dialog.import_as_choice().item_selected.emit(2)
	dialog.set_files(PackedStringArray([_FILE_TIF]))
	await dialog.go_next()
	var first := backend.params_of("import.inspect")[0] as Dictionary
	assert_bool(first.has("kind")).append_failure_message("the chosen kind was not sent to import.inspect").is_true()
	assert_str(String(first.get("kind", ""))).is_equal("imagery")

	# Detect sends no kind, and changing the choice dropped the report, so Next inspects again.
	dialog.go_back()
	dialog.import_as_choice().select(0)
	dialog.import_as_choice().item_selected.emit(0)
	assert_int(dialog.report_texts().size()).is_equal(0)
	await dialog.go_next()
	var second := backend.params_of("import.inspect")
	assert_int(second.size()).is_equal(2)
	assert_bool((second[1] as Dictionary).has("kind")).append_failure_message("Detect sent a kind").is_false()


func test_inspect_retries_busy() -> void:
	var backend := _backend()
	var busy := _err("E_BUSY", "busy")
	backend.reply("import.inspect", [busy, busy, _las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()

	assert_array(backend.delays).contains_exactly([0.5, 1.0])
	assert_int(backend.count("import.inspect")).is_equal(3)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_INSPECT)
	assert_array(Array(dialog.report_texts())).contains(["LAS point cloud"])


func test_busy_gives_up_after_eight_retries_with_one_sentence() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_err("E_BUSY", "busy")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	await dialog.go_next()

	assert_array(backend.delays).contains_exactly([0.5, 1.0, 2.0, 4.0, 4.0, 4.0, 4.0, 4.0])
	assert_int(backend.count("import.run")).is_equal(9)
	var sentence := "The calculation service stayed busy — try again in a moment."
	assert_str(dialog.error_text()).is_equal(sentence)
	assert_bool(sentence.contains("E_")).is_false()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)


func test_a_timed_out_import_says_it_may_still_finish() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_err("E_TIMEOUT", "no reply to 'import.run' within 1800.0s")])
	var dialog := _dialog(backend)
	var got: Array = []
	var handler := func(kind: String) -> void: got.append(kind)
	EventBus.sources_changed.connect(handler)
	await _to_settings(dialog)
	await dialog.go_next()
	EventBus.sources_changed.disconnect(handler)

	assert_str(dialog.error_text()).is_equal(_TIMEOUT_TEXT)
	assert_array(got).append_failure_message("a timed-out import did not say the sources may have changed").contains_exactly(["terrain"])
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)


func test_inspect_clears_an_old_settings_error() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_err("E_EMPTY", "")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	await dialog.go_next()
	assert_str(dialog.error_text()).is_equal(_EMPTY_TEXT)
	assert_bool(dialog.settings_error_shown()).is_true()

	dialog.go_back()
	dialog.go_back()
	dialog.set_files(PackedStringArray(["/tmp/coypu_test/b.las"]))
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_INSPECT)
	assert_str(dialog.error_text()).is_empty()
	assert_bool(dialog.settings_error_shown()).append_failure_message("the old Settings error is still shown").is_false()


func test_back_and_next_on_the_same_files_keeps_the_settings() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	dialog.name_field().text = "my source"
	dialog.order_choice().select(2)
	dialog.order_choice().item_selected.emit(2)

	dialog.go_back()
	dialog.go_back()
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_INSPECT)
	assert_int(backend.count("import.inspect")).append_failure_message("the same files were inspected again").is_equal(1)
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	assert_str(dialog.name_field().text).is_equal("my source")
	assert_str(String(dialog.settings_snapshot()["coordinate_order"])).is_equal("NE")
	assert_int(dialog.order_choice().selected).is_equal(2)


func test_no_project_disables_next_with_a_reason() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	Session.set_project_info({})
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	_assert_disabled_with_reason(dialog, _NO_PROJECT_TEXT)
	assert_bool(dialog.hint_label().visible).append_failure_message("the no-project reason is not in the hint line").is_true()
	await dialog.go_next()
	assert_int(backend.count("import.inspect")).append_failure_message("Next inspected without a project").is_equal(0)

	Session.set_project_info({"project_id": "p-test", "crs": "EPSG:5514"})
	assert_bool(dialog.primary_button().disabled).append_failure_message("opening a project did not enable Next").is_false()
	assert_bool(dialog.hint_label().visible).append_failure_message("the hint still shows once the project is open").is_false()


## Review decision 1: choosing a re-import source names the new objects after it, unless the user has typed a name.
func test_reimport_keeps_the_sources_name() -> void:
	var backend := _backend()
	backend.reply("source.list", [_res({"sources": [_source("src-1", "Kralupy DMR", "", "unknown")]})])
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_str(dialog.name_field().text).is_equal("a")

	dialog.choose_reimport(1)
	assert_str(dialog.name_field().text).is_equal("Kralupy DMR")
	dialog.choose_reimport(0)
	assert_str(dialog.name_field().text).is_equal("a")

	dialog.name_field().text = "My name"
	dialog.name_field().text_changed.emit("My name")
	dialog.choose_reimport(1)
	assert_str(dialog.name_field().text).is_equal("My name")
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["name"])).is_equal("My name")
	assert_str(String(run["reimport_of"])).is_equal("src-1")


## Review decision 2: an import in the same dialog clears its report, so the next Next inspects again and the re-import
## selector lists the source that was just made.
func test_a_reimport_after_an_import_inspects_again() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	backend.reply("source.list", [_res({"sources": []}), _res({"sources": [_source("src-1", "Kralupy DMR", "", "unknown")]})])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)

	dialog.hide()
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	assert_int(backend.count("import.inspect")).append_failure_message("the same files were not inspected again").is_equal(2)
	assert_int(dialog.reimport_choice().item_count).append_failure_message("the new source is not listed").is_equal(2)


## Review decision 4: the window stays on a 1280 x 720 screen when the CRS hint line appears after the fit.
func test_the_window_stays_on_screen_when_the_hint_appears() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	dialog.screen_rect = Rect2i(0, 0, 1280, 720)
	dialog.popup_centered()
	await _to_settings(dialog)
	await _frames(3)
	assert_bool(dialog.hint_label().visible).is_false()

	var field := dialog.horizontal_picker().line_edit()
	field.text = ""
	field.text_changed.emit("")
	await _frames(3)
	assert_bool(dialog.hint_label().visible).is_true()
	assert_int(dialog.size.y).append_failure_message("the window grew past 90 percent of 720 px when the hint appeared").is_less_equal(648)
	_assert_inside_1280_by_720(dialog, "settings, with the CRS hint")


## Review decision 5: an online source is cut to a corridor, so a project without alignments cannot import one.
func test_an_online_source_needs_an_alignment() -> void:
	var backend := _online_backend()
	backend.reply("import.inspect", [_provider_report("las", "terrain", {"sheets": 2, "bytes": 1500000}, [])])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.choose_provider("cuzk-dmr5g")
	_assert_disabled_with_reason(dialog, _ONLINE_ALIGNMENT_TEXT)
	await dialog.go_next()
	assert_int(backend.count("import.inspect")).append_failure_message("Next inspected an online source with no alignment").is_equal(0)

	dialog.prepare(_one_alignment(0.0, 1000.0))
	assert_bool(dialog.primary_button().disabled).append_failure_message("an alignment did not enable Next").is_false()


func test_every_step_fits_a_1280_by_720_screen() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report(null)])
	var dialog := _dialog(backend)
	dialog.screen_rect = Rect2i(0, 0, 1280, 720)
	dialog.popup_centered()
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await _frames(2)
	_assert_inside_1280_by_720(dialog, "step 1")

	await dialog.go_next()
	await _frames(2)
	_assert_inside_1280_by_720(dialog, "step 2, the LAS report")

	await dialog.go_next()
	await _frames(2)
	_assert_inside_1280_by_720(dialog, "step 3, the LAS settings")

	dialog.go_back()
	dialog.go_back()
	backend.reply("import.inspect", [_geotiff_report(_NODATA_FLOAT32)])
	dialog.set_files(PackedStringArray([_FILE_TIF]))
	await dialog.go_next()
	await dialog.go_next()
	await _frames(2)
	_assert_inside_1280_by_720(dialog, "step 3, the GeoTIFF settings")

	dialog.clip_choice().select(ImportDialog.CLIP_BBOX)
	dialog.clip_choice().item_selected.emit(ImportDialog.CLIP_BBOX)
	await _frames(2)
	_assert_inside_1280_by_720(dialog, "step 3, the GeoTIFF settings with a box")

	dialog.clip_choice().select(ImportDialog.CLIP_NONE)
	dialog.clip_choice().item_selected.emit(ImportDialog.CLIP_NONE)
	backend.reply("import.run", [_run_ok()])
	await dialog.go_next()
	await _frames(2)
	_assert_inside_1280_by_720(dialog, "step 5, the result")


func test_nodata_keeps_a_float32_value_through_a_toggle() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_geotiff_report(_NODATA_FLOAT32)])
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_TIF]))
	assert_float(dialog.settings_snapshot()["nodata"]).is_equal(_NODATA_FLOAT32)
	assert_str(dialog.nodata_field().text).is_equal(_NODATA_TEXT)

	dialog.nodata_check().button_pressed = false
	assert_bool(dialog.settings_snapshot()["nodata"] == null).is_true()
	dialog.nodata_check().button_pressed = true
	assert_float(dialog.settings_snapshot()["nodata"]).is_equal(_NODATA_FLOAT32)

	# An edited value is kept by a re-tick; text that is not a number disables Import and keeps the last number.
	_type(dialog.nodata_field(), "-12.5")
	assert_float(dialog.settings_snapshot()["nodata"]).is_equal(-12.5)
	dialog.nodata_check().button_pressed = false
	dialog.nodata_check().button_pressed = true
	assert_float(dialog.settings_snapshot()["nodata"]).is_equal(-12.5)
	_type(dialog.nodata_field(), "abc")
	_assert_disabled_with_reason(dialog, "Enter a number for no data")
	assert_float(dialog.settings_snapshot()["nodata"]).is_equal(-12.5)
	_type(dialog.nodata_field(), "-12.5")
	assert_bool(dialog.primary_button().disabled).is_false()


func test_result_page_shows_every_field() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_res({
		"source_id": "src-1", "name": "Kralupy DMR", "effective_crs": "EPSG:5514",
		"transformation": "EPSG:5514 to WGS 84", "transformation_accuracy_m": 1.5,
		"added": 3, "changed": 2, "unchanged": 7, "removed": 1,
		"warnings": ["3 points had no height and were skipped"],
	})])
	backend.reply("source.get", [_res({"licence": "CC BY 4.0", "attribution": "© ČÚZK"})])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	await dialog.go_next()

	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)
	assert_array(Array(dialog.result_texts())).contains([
		"Imported \"Kralupy DMR\"",
		"Added", "3",
		"Changed", "2",
		"Unchanged", "7",
		"Removed", "1",
		"Effective CRS", "EPSG:5514",
		"Transformation", "EPSG:5514 to WGS 84, accurate to 1.50 m",
		"Licence", "CC BY 4.0",
		"Attribution", "© ČÚZK",
		"3 points had no height and were skipped",
	])


func test_report_page_shows_every_field() -> void:
	assert_str(ImportDialog.extent_text([-746900.0, -1025200.0, -746500.0, -1025000.0])) \
		.is_equal("E −746900.0 to −746500.0, N −1025200.0 to −1025000.0")
	assert_str(ImportDialog.extent_text([14.2, 50.0, 14.3, 50.1])) \
		.is_equal("E 14.200000 to 14.300000, N 50.000000 to 50.100000")

	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()

	assert_array(Array(dialog.report_texts())).contains([
		"Format", "LAS point cloud",
		"Files", "1 file",
		"Kind", "Terrain",
		"Declared CRS", "EPSG:5514",
		"Extent", "E −746900.0 to −746500.0, N −1025200.0 to −1025000.0",
		"Counts", "1200 points",
		"Licence", "Open survey data",
		"Point class", "Share of the sampled points",
		"2 Ground", "60.0 %",
		"6 Building", "30.0 %",
		"9 Water", "10.0 %",
		"the CRS record in the header could not be parsed",
	])


func test_bbox_prefill_follows_the_horizontal_crs() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	dialog.clip_choice().select(ImportDialog.CLIP_BBOX)
	dialog.clip_choice().item_selected.emit(ImportDialog.CLIP_BBOX)

	# The project's CRS: the report's extent fills the box.
	assert_bool(dialog.settings_snapshot()["clip"] == {
		"type": "bbox", "min_e": -746900.0, "min_n": -1025200.0, "max_e": -746500.0, "max_n": -1025000.0,
	}).is_true()

	# Another CRS: the box starts at zero, since the extent means another place there.
	dialog.horizontal_picker().set_code("EPSG:5513")
	assert_bool(dialog.settings_snapshot()["clip"] == {
		"type": "bbox", "min_e": 0.0, "min_n": 0.0, "max_e": 0.0, "max_n": 0.0,
	}).is_true()

	dialog.horizontal_picker().set_code("EPSG:5514")
	assert_float(dialog.bbox_fields()[0].value()).is_equal(-746900.0)

	# An edited box stays as the user left it.
	_type(dialog.bbox_fields()[0], "-746000")
	dialog.horizontal_picker().set_code("EPSG:5513")
	assert_float(dialog.bbox_fields()[0].value()).is_equal(-746000.0)
	assert_float(dialog.settings_snapshot()["clip"]["min_e"]).is_equal(-746000.0)


func test_not_found_returns_to_source_and_empty_returns_to_settings() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_err("E_NOT_FOUND", "gone")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SOURCE)
	assert_str(dialog.error_text()).is_equal(_NOT_FOUND_TEXT)

	backend.reply("import.run", [_err("E_EMPTY", "")])
	dialog.set_files(PackedStringArray(["/tmp/coypu_test/b.las"]))
	await dialog.go_next()
	await dialog.go_next()
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	assert_str(dialog.error_text()).is_equal(_EMPTY_TEXT)


func test_a_failure_while_hidden_reports_in_the_status_bar() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var gate := Tick.new()
	backend.gates["import.run"] = gate
	backend.reply("import.run", [_err("E_EMPTY", "")])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)

	var messages: Array = []
	var handler := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(handler)
	dialog.go_next()
	await _frames(2)
	assert_bool(dialog.is_busy()).is_true()
	dialog.hide()
	gate.fired.emit()
	await _frames(3)
	EventBus.status_message.disconnect(handler)

	assert_array(messages).contains_exactly([_EMPTY_TEXT])
	assert_bool(dialog.is_busy()).is_false()


func test_reopening_while_an_import_runs_shows_step_four() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var gate := Tick.new()
	backend.gates["import.run"] = gate
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)

	dialog.go_next()
	await _frames(2)
	dialog.hide()
	dialog.prepare([])
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_IMPORT)
	assert_bool(dialog.is_busy()).is_true()

	gate.fired.emit()
	await _frames(3)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)
	assert_bool(dialog.is_busy()).is_false()


func test_closing_during_import_reports_in_the_status_bar() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var gate := Tick.new()
	backend.gates["import.run"] = gate
	backend.reply("import.run", [_run_ok(12)])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)

	var messages: Array = []
	var handler := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(handler)
	dialog.go_next()
	await _frames(2)
	assert_bool(dialog.is_busy()).is_true()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_IMPORT)
	dialog.hide()
	gate.fired.emit()
	await _frames(3)
	EventBus.status_message.disconnect(handler)

	assert_array(messages).contains_exactly(["Imported 1 terrain source \"Kralupy DMR\" (12 objects added)"])
	assert_bool(dialog.is_busy()).is_false()


func test_every_disabled_primary_has_a_reason() -> void:
	var backend := _backend()
	var dialog := _dialog(backend)
	dialog.prepare([])
	_assert_disabled_with_reason(dialog, "Choose one or more files, or an online source, first")

	backend.reply("import.inspect", [_err("E_BAD_PARAMS", "")])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	_assert_disabled_with_reason(dialog, "The inspection failed — go back and choose other files")
	dialog.go_back()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SOURCE)
	assert_bool(dialog.primary_button().disabled).is_false()

	backend.reply("import.inspect", [_las_report(null)])
	await dialog.go_next()
	await dialog.go_next()
	_assert_disabled_with_reason(dialog, "Choose a coordinate system for this data")
	dialog.horizontal_picker().set_code("EPSG:5514")

	for check in dialog.class_checks():
		check.button_pressed = false
	_assert_disabled_with_reason(dialog, "Keep at least one point class")
	for check in dialog.class_checks():
		check.button_pressed = true

	dialog.clip_choice().select(ImportDialog.CLIP_BBOX)
	dialog.clip_choice().item_selected.emit(ImportDialog.CLIP_BBOX)
	_type(dialog.bbox_fields()[0], "10")
	_type(dialog.bbox_fields()[2], "5")
	_assert_disabled_with_reason(dialog, "Enter a box whose minimum is below its maximum")
	dialog.clip_choice().select(ImportDialog.CLIP_NONE)
	dialog.clip_choice().item_selected.emit(ImportDialog.CLIP_NONE)
	assert_bool(dialog.primary_button().disabled).is_false()

	# A station range on a single alignment, From not below To.
	var station_backend := _backend()
	station_backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var station := _dialog(station_backend)
	station.prepare(_one_alignment(0.0, 1000.0))
	station.set_files(PackedStringArray([_FILE_LAS]))
	await station.go_next()
	await station.go_next()
	station.clip_choice().select(ImportDialog.CLIP_CORRIDOR)
	station.clip_choice().item_selected.emit(ImportDialog.CLIP_CORRIDOR)
	station.station_check().button_pressed = true
	_type(station.station_from_field(), "800")
	_type(station.station_to_field(), "200")
	_assert_disabled_with_reason(station, "Enter a station range whose From is smaller than To")

	# A no-data value that is not a number.
	var raster_backend := _backend()
	raster_backend.reply("import.inspect", [_geotiff_report(_NODATA_FLOAT32)])
	var raster := _dialog(raster_backend)
	await _to_settings(raster, PackedStringArray([_FILE_TIF]))
	_type(raster.nodata_field(), "x")
	_assert_disabled_with_reason(raster, "Enter a number for no data")

	assert_str(dialog.reason_for_step(ImportDialog.STEP_IMPORT)).is_equal("The import is running")
	assert_str(dialog.reason_for_step(ImportDialog.STEP_RESULT)).is_empty()


func test_busy_backoff_doubles_and_caps() -> void:
	assert_float(ImportDialog.busy_backoff_sec(0)).is_equal_approx(0.5, 1e-9)
	assert_float(ImportDialog.busy_backoff_sec(1)).is_equal_approx(1.0, 1e-9)
	assert_float(ImportDialog.busy_backoff_sec(2)).is_equal_approx(2.0, 1e-9)
	assert_float(ImportDialog.busy_backoff_sec(3)).is_equal_approx(4.0, 1e-9)
	assert_float(ImportDialog.busy_backoff_sec(9)).is_equal_approx(4.0, 1e-9)


func test_every_error_code_is_one_plain_sentence() -> void:
	for code in ["E_CRS_REQUIRED", "E_BAD_PARAMS", "E_NO_PROJECT", "E_NOT_FOUND", "E_EMPTY", "E_BUSY", "E_INTERNAL", "E_DISCONNECTED", "E_TIMEOUT", "E_WHATEVER"]:
		var sentence := ImportDialog.plain_error(code, "")
		assert_str(sentence).is_not_empty()
		assert_bool(sentence.contains("E_")).append_failure_message("%s leaks its code" % code).is_false()
	assert_str(ImportDialog.plain_error("E_BAD_PARAMS", "buffer_m must be > 0")).is_equal("buffer_m must be > 0")
	assert_str(ImportDialog.format_label("geotiff")).is_equal("GeoTIFF raster")
	assert_str(ImportDialog.format_label("cuzk-ortho-sheet")).contains("ČÚZK")
	assert_str(ImportDialog.format_label("wmts-descriptor")).is_equal("ČÚZK orthophoto service (.wmts)")
	assert_str(ImportDialog.class_label(2)).is_equal("2 Ground")
	assert_str(ImportDialog.class_label(64)).is_equal("64")
	# LAS 1.4 reserves codes 8 and 12: they show only their number.
	assert_str(ImportDialog.class_label(8)).is_equal("8")
	assert_str(ImportDialog.class_label(12)).is_equal("12")
	assert_str(ImportDialog.class_label(9)).is_equal("9 Water")


func test_enter_in_a_number_field_does_not_start_the_import() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	await dialog.go_next()
	assert_bool(dialog.corridor_box().visible).is_true()

	# Enter in the buffer and in the unit only confirms the number: Import waits for the button.
	for field: NumberField in [dialog.buffer_field(), dialog.unit_field()]:
		field.grab_focus()
		await _frames(1)
		_press(KEY_ENTER)
		await _frames(3)
		assert_int(backend.count("import.run")) \
			.append_failure_message("Enter in a number field started the import").is_equal(0)
		assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	assert_str(dialog.buffer_field().text).is_equal("250")


func test_request_timeouts_per_method() -> void:
	assert_float(ImportDialog.request_timeout_sec("import.run")).is_equal(1800.0)
	assert_float(ImportDialog.request_timeout_sec("import.inspect")).is_equal(300.0)
	assert_float(ImportDialog.request_timeout_sec("crs.search")).is_equal(30.0)


func test_every_invalid_number_disables_import_with_its_name() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_geotiff_report(_NODATA_FLOAT32)])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(12345.6789, 18184.9717))
	dialog.set_files(PackedStringArray([_FILE_TIF]))
	await dialog.go_next()
	await dialog.go_next()
	assert_int(dialog.clip_choice().selected).is_equal(ImportDialog.CLIP_CORRIDOR)
	assert_bool(dialog.primary_button().disabled).is_false()

	_type(dialog.unit_field(), "x")
	_assert_disabled_with_reason(dialog, "Enter a number for the linear unit")
	_type(dialog.unit_field(), "0")
	_assert_disabled_with_reason(dialog, "The linear unit must be above 0")
	_type(dialog.unit_field(), "1")

	_type(dialog.buffer_field(), "abc")
	_assert_disabled_with_reason(dialog, "Enter a number for the buffer")
	_type(dialog.buffer_field(), "-5")
	_assert_disabled_with_reason(dialog, "The buffer must be above 0")
	_type(dialog.buffer_field(), "250")

	dialog.station_check().button_pressed = true
	_type(dialog.station_from_field(), "")
	_assert_disabled_with_reason(dialog, "Enter a number for the station From")
	_type(dialog.station_from_field(), "12000.25")
	_type(dialog.station_to_field(), "x")
	_assert_disabled_with_reason(dialog, "Enter a number for the station To")
	_type(dialog.station_to_field(), "15500.5")
	dialog.station_check().button_pressed = false

	_type(dialog.resolution_field(), "0")
	_assert_disabled_with_reason(dialog, "The display resolution must be above 0")
	_type(dialog.resolution_field(), "x")
	_assert_disabled_with_reason(dialog, "Enter a number for the display resolution")
	_type(dialog.resolution_field(), "0.5")

	_type(dialog.nodata_field(), "x")
	_assert_disabled_with_reason(dialog, "Enter a number for no data")
	_type(dialog.nodata_field(), "-12.5")
	assert_bool(dialog.primary_button().disabled).is_false()

	dialog.clip_choice().select(ImportDialog.CLIP_BBOX)
	dialog.clip_choice().item_selected.emit(ImportDialog.CLIP_BBOX)
	_type(dialog.bbox_fields()[2], "x")
	_assert_disabled_with_reason(dialog, "Enter a number for Max E")
	_type(dialog.bbox_fields()[2], "-746500")
	assert_bool(dialog.primary_button().disabled).is_false()

	# The buffer is not sent under a box, so its text does not block Import.
	_type(dialog.buffer_field(), "x")
	assert_bool(dialog.primary_button().disabled).is_false()


func test_warnings_come_before_the_class_table() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report(null)])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_INSPECT)

	var texts := Array(dialog.report_texts())
	var table := texts.find("Point class")
	assert_int(table).append_failure_message("the class table is not in the report").is_greater_equal(0)
	for line: String in ["No coordinate system declared — choose one in Settings", "the CRS record in the header could not be parsed"]:
		var at := texts.find(line)
		assert_int(at).append_failure_message("%s is not in the report" % line).is_greater_equal(0)
		assert_int(at).append_failure_message("%s is below the class table" % line).is_less(table)


## T-136 Part C3: the backend's no-CRS warning is the red notice's sentence, so the report shows the notice once and skips
## that warning, while a warning of another kind still shows.
func test_no_crs_warning_is_not_repeated_under_the_notice() -> void:
	var backend := _backend()
	var report := _las_report(null)
	var no_crs := "the source declares no coordinate reference system; choose one in the import settings, it will not be guessed"
	report.result["warnings"] = [no_crs, "other"]
	report.result["warning_refs"] = [
		{"key": "import.no_crs", "args": {}, "message": no_crs},
		{"key": "", "args": {}, "message": "other"},
	]
	backend.reply("import.inspect", [report])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_INSPECT)

	var texts := Array(dialog.report_texts())
	assert_int(texts.count("No coordinate system declared — choose one in Settings")).append_failure_message("the notice is not shown once").is_equal(1)
	assert_array(texts).append_failure_message("the other warning is missing").contains(["other"])
	assert_bool(texts.has(no_crs)).append_failure_message("the no-CRS warning is repeated under the notice").is_false()


## A report too long for either screen, so its scroll is capped and the cap is what this test measures.
func test_report_scroll_follows_the_screen() -> void:
	var backend := _backend()
	var long_report := _las_report(null)
	var warnings: Array = long_report.result["warnings"]
	for index in 40:
		warnings.append("warning %d: a line long enough to take its own row in the report" % index)
	backend.reply("import.inspect", [long_report])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	var report := dialog.find_child("ReportScroll", true, false) as ScrollContainer

	dialog.screen_rect = Rect2i(0, 0, 1280, 720)
	dialog.popup_centered()
	await _frames(4)
	var at_720 := report.custom_minimum_size.y
	assert_int(dialog.size.y).append_failure_message("the report window is taller than 90 % of 720").is_less_equal(648)

	dialog.screen_rect = Rect2i(0, 0, 1600, 900)
	dialog.go_back()
	await dialog.go_next()
	await _frames(4)
	var at_900 := report.custom_minimum_size.y
	assert_float(at_900) \
		.append_failure_message("the report cap did not grow with a taller screen (%s at 720, %s at 900)" % [at_720, at_900]) \
		.is_greater(at_720)


func test_short_pages_are_sized_to_their_content() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.screen_rect = Rect2i(0, 0, 1600, 900)
	dialog.popup_centered()
	await _to_settings(dialog)
	await dialog.go_next()
	await _frames(4)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)
	var result := dialog.find_child("ResultScroll", true, false) as ScrollContainer
	assert_float(result.size.y) \
		.append_failure_message("the Result page is %s px tall at 1600 x 900, not under half the screen" % result.size.y) \
		.is_less(450.0)
	dialog.hide()

	var report_backend := _backend()
	report_backend.reply("import.inspect", [_las_report(null)])
	var report_dialog := _dialog(report_backend)
	report_dialog.screen_rect = Rect2i(0, 0, 1280, 720)
	report_dialog.popup_centered()
	report_dialog.prepare([])
	report_dialog.set_files(PackedStringArray([_FILE_LAS]))
	await report_dialog.go_next()
	await _frames(4)
	assert_int(report_dialog.step()).is_equal(ImportDialog.STEP_INSPECT)
	_assert_inside_1280_by_720(report_dialog, "step 2, the LAS report")
	var report := report_dialog.find_child("ReportScroll", true, false) as ScrollContainer
	var content := report.get_child(0) as Control
	assert_float(content.get_combined_minimum_size().y) \
		.append_failure_message("the LAS report needs a scroll at 1280 x 720 (content %s, page %s)" % [content.get_combined_minimum_size().y, report.size.y]) \
		.is_less_equal(report.size.y)
	var warning := "the CRS record in the header could not be parsed"
	var found := false
	for node in report.find_children("*", "Label", true, false):
		var label := node as Label
		if label.text == warning:
			found = true
			assert_float(label.get_global_rect().end.y) \
				.append_failure_message("the warning is below the visible part of the report") \
				.is_less_equal(report.get_global_rect().end.y)
	assert_bool(found).append_failure_message("the warning is not on the report page").is_true()


func test_the_result_page_shows_only_close() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)
	await dialog.go_next()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)
	assert_str(dialog.primary_button().text).is_equal("Close")
	assert_bool(dialog.back_button().visible).append_failure_message("Back shows on the Result page").is_false()
	assert_bool(dialog.get_cancel_button().visible).append_failure_message("Cancel shows on the Result page").is_false()

	dialog.hide()
	dialog.prepare([])
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SOURCE)
	assert_bool(dialog.back_button().visible).append_failure_message("Back is hidden after reopening").is_true()
	assert_bool(dialog.get_cancel_button().visible).append_failure_message("Cancel is hidden after reopening").is_true()


func test_enter_in_the_crs_field_with_a_code_presses_the_primary_button() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report(null)])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.horizontal_picker().wait = func(_seconds: float) -> void: pass
	await _to_settings(dialog)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	_assert_disabled_with_reason(dialog, "Choose a coordinate system for this data")

	var picker := dialog.horizontal_picker()
	picker.line_edit().text = "krovak"
	picker.line_edit().text_changed.emit("krovak")
	await _frames(2)
	picker.choose_result(1)
	assert_str(picker.code()).is_equal("EPSG:5514")
	assert_bool(dialog.primary_button().disabled).is_false()

	picker.line_edit().text_submitted.emit(picker.line_edit().text)
	await _frames(3)
	assert_int(backend.count("import.run")) \
		.append_failure_message("Enter in the CRS field with a chosen code did not press Import") \
		.is_equal(1)


func test_buffer_above_5000_disables_import_with_a_reason() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await dialog.go_next()
	await dialog.go_next()
	assert_int(dialog.clip_choice().selected).is_equal(ImportDialog.CLIP_CORRIDOR)

	_type(dialog.buffer_field(), "5000")
	assert_bool(dialog.primary_button().disabled).is_false()
	_type(dialog.buffer_field(), "5000.5")
	_assert_disabled_with_reason(dialog, _BUFFER_MAX_TEXT)
	_type(dialog.buffer_field(), "6000")
	_assert_disabled_with_reason(dialog, _BUFFER_MAX_TEXT)
	_type(dialog.buffer_field(), "-5")
	_assert_disabled_with_reason(dialog, "The buffer must be above 0")
	_type(dialog.buffer_field(), "5000")
	assert_bool(dialog.primary_button().disabled).is_false()
	assert_float(dialog.settings_snapshot()["clip"]["buffer_m"]).is_equal(5000.0)


func test_hiding_during_the_source_lookup_reopens_at_step_four() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var gate := Tick.new()
	backend.gates["source.get"] = gate
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)

	dialog.go_next()
	await _frames(2)
	assert_int(backend.count("source.get")).append_failure_message("the source lookup did not start").is_equal(1)
	assert_bool(dialog.is_busy()).is_true()
	dialog.hide()
	dialog.prepare([])
	assert_int(dialog.step()).append_failure_message("reopening during the lookup did not show step 4").is_equal(ImportDialog.STEP_IMPORT)
	assert_bool(dialog.is_busy()).is_true()

	gate.fired.emit()
	await _frames(3)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)
	assert_bool(dialog.is_busy()).is_false()


# --- T-136 Part C2: online sources, re-import, attribution and licence ----------------------------------------------

const _DMR_CLIP := {"type": "corridor", "buffer_m": 250.0, "alignment_ids": []}
const _SUGGESTED_CLIP := {"type": "corridor", "buffer_m": 250.0, "alignment_ids": [], "station_from": null, "station_to": null}


## The readers and the two online sources the live backend lists, in the shape `import.formats` gives.
static func _online_formats() -> IpcEnvelope:
	return _res({
		"readers": [
			{"format_id": "las", "kinds": ["terrain"], "suffixes": [".las", ".laz", ".zip"]},
			{"format_id": "geotiff", "kinds": ["terrain", "imagery"], "suffixes": [".tif", ".tiff"]},
		],
		"providers": [
			{
				"provider_id": "cuzk-dmr5g",
				"title": "ČÚZK DMR 5G",
				"description": "Bare-ground height points from the national laser scan.",
				"kinds": ["terrain"],
				"licence": "CC BY 4.0",
				"attribution": "© ČÚZK",
				"notices": ["Keep the attribution with the data."],
				"default_query": {"clip": _DMR_CLIP.duplicate(true), "max_total_mb": 500.0},
			},
			{
				"provider_id": "cuzk-ortho-sheets",
				"title": "ČÚZK orthophoto sheets",
				"description": "Orthophoto sheets, one map sheet at a time.",
				"kinds": ["imagery"],
				"licence": "CC BY 4.0",
				"attribution": "© ČÚZK",
				"notices": [],
				"default_query": {"clip": _DMR_CLIP.duplicate(true), "max_total_mb": 200.0},
			},
		],
	})


func _online_backend() -> FakeBackend:
	var backend := _backend()
	backend.reply("import.formats", [_online_formats()])
	return backend


## The report of an online source: its counts and warnings, its suggested clip and its licence.
static func _provider_report(format_id: String, kind: String, counts: Dictionary, warnings: Array) -> IpcEnvelope:
	return _res({
		"format_id": format_id,
		"kind": kind,
		"declared_crs": "EPSG:5514",
		"extent": [-746900.0, -1025200.0, -746500.0, -1025000.0],
		"counts": counts,
		"suggested_settings": {
			"horizontal_crs": "EPSG:5514", "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": _SUGGESTED_CLIP.duplicate(true), "point_classes": null, "display_resolution_m": null, "nodata": null,
		},
		"licence_hint": "CC BY 4.0",
		"warnings": warnings,
	})


## A LAS report whose file names suggest the ČÚZK attribution and licence (F53).
static func _hinted_report() -> IpcEnvelope:
	var report := _las_report("EPSG:5514")
	report.result["attribution_hint"] = "© ČÚZK"
	report.result["licence_hint"] = "CC BY 4.0"
	return report


## One existing source as `source.list` lists it: a terrain source in LAS.
static func _source(source_id: String, source_name: String, attribution: String, licence: String) -> Dictionary:
	return {
		"id": source_id, "kind": "terrain", "name": source_name, "format_id": "las", "object_count": 12,
		"imported_at": "2026-11-01T10:00:00", "attribution": attribution, "licence": licence,
	}


## T-315: a source's description comes with its key, and the catalogue gives it in the app's language. One without a key keeps
## its English.
func test_an_online_source_is_described_in_czech() -> void:
	var formats := _online_formats()
	formats.result["providers"][0]["description_key"] = "source.about_dmr5g"
	var backend := _backend()
	backend.reply("import.formats", [formats])
	TranslationServer.set_locale("cs")
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	var shown := PackedStringArray()
	for label: Label in dialog.provider_scroll().find_children("*", "Label", true, false):
		shown.append(label.text)
	TranslationServer.set_locale("en")
	assert_str("|".join(shown)).contains("Výškové body holého terénu")
	assert_str("|".join(shown)).not_contains("Bare-ground").contains("Orthophoto sheets, one map sheet at a time.")


func test_online_source_sets_kind_and_default_query() -> void:
	var backend := _online_backend()
	backend.reply("import.inspect", [_provider_report("las", "terrain", {"sheets": 2, "bytes": 1500000}, [])])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	assert_bool(dialog.online_button().disabled).is_false()
	dialog.show_online_sources()
	assert_bool(dialog.provider_scroll().visible).is_true()
	assert_object(dialog.provider_button("cuzk-dmr5g")).is_not_null()
	dialog.choose_provider("cuzk-dmr5g")

	assert_str(dialog.provider_id()).is_equal("cuzk-dmr5g")
	assert_str(dialog.kind()).is_equal("terrain")
	assert_dict(dialog.provider_query()).is_equal({"clip": _DMR_CLIP, "max_total_mb": 500.0})
	assert_bool(dialog.import_as_row().visible).is_false()
	assert_bool(dialog.primary_button().disabled).is_false()

	await dialog.go_next()
	var inspect: Dictionary = backend.params_of("import.inspect")[0]
	assert_bool(inspect.has("paths")).is_false()
	assert_str(String(inspect["provider"])).is_equal("cuzk-dmr5g")
	assert_dict(inspect["query"]).is_equal({"clip": _DMR_CLIP, "max_total_mb": 500.0})
	assert_array(Array(dialog.report_texts())).contains(["Keep the attribution with the data."])

	await dialog.go_next()
	assert_bool(dialog.clip_choice().is_item_disabled(ImportDialog.CLIP_NONE)).is_true()
	_type(dialog.buffer_field(), "300")
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["provider"])).is_equal("cuzk-dmr5g")
	assert_str(String(run["kind"])).is_equal("terrain")
	assert_bool(run.has("paths")).is_false()
	assert_bool(run.has("format_id")).is_false()
	assert_float(float(run["query"]["clip"]["buffer_m"])).is_equal(300.0)
	assert_float(float(run["query"]["max_total_mb"])).is_equal(500.0)


func test_bulk_orthophoto_shows_its_size_warning() -> void:
	var backend := _online_backend()
	var warnings := [
		"3 sheet(s), 250.0 MB to download",
		"the selection is 250.0 MB, over max_total_mb 200: the import will be refused unless the limit is raised",
	]
	backend.reply("import.inspect", [_provider_report("geotiff", "imagery", {"sheets": 3, "bytes": 250000000}, warnings)])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.choose_provider("cuzk-ortho-sheets")
	assert_str(dialog.kind()).is_equal("imagery")

	await dialog.go_next()
	assert_array(Array(dialog.report_texts())).contains(["3 sheets, 250.0 MB to download", warnings[1]])
	await dialog.go_next()
	assert_bool(dialog.max_total_row().visible).is_true()
	assert_float(dialog.max_total_field().value()).is_equal(200.0)
	assert_str(dialog.max_total_note().text).contains("At inspection, the clip needed 250.0 MB to download.")
	assert_bool(dialog.attribution_row().visible).is_false()
	assert_bool(dialog.licence_row().visible).is_false()

	_type(dialog.max_total_field(), "0")
	_assert_disabled_with_reason(dialog, "The download limit must be above 0 MB")
	_type(dialog.max_total_field(), "300")
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["kind"])).is_equal("imagery")
	assert_float(float(run["query"]["max_total_mb"])).is_equal(300.0)


func test_choosing_files_drops_the_online_source() -> void:
	var backend := _online_backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.choose_provider("cuzk-dmr5g")
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	assert_str(dialog.provider_id()).is_equal("")
	assert_bool(dialog.import_as_row().visible).is_true()
	assert_bool(dialog.primary_button().disabled).is_false()
	await dialog.go_next()
	assert_bool(backend.params_of("import.inspect")[0].has("provider")).is_false()


func test_reimport_of_sends_the_source_id() -> void:
	var backend := _backend()
	backend.reply("source.list", [_res({"sources": [_source("src-9", "Kralupy DMR", "© ČÚZK", "CC BY 4.0")]})])
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_int(dialog.reimport_choice().item_count).is_equal(2)
	dialog.choose_reimport(1)
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["reimport_of"])).is_equal("src-9")


func test_attribution_fields_prefill_from_hints_and_are_sent() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_hinted_report()])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_str(dialog.attribution_field().text).is_equal("© ČÚZK")
	assert_str(dialog.licence_field().text).is_equal("CC BY 4.0")
	assert_bool(dialog.attribution_row().visible).is_true()
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["attribution"])).is_equal("© ČÚZK")
	assert_str(String(run["licence"])).is_equal("CC BY 4.0")


func test_reimport_prefills_attribution_and_licence() -> void:
	var backend := _backend()
	backend.reply("source.list", [_res({"sources": [
		_source("src-1", "Kralupy DMR", "© Kraj", "ODbL"),
		_source("src-2", "Older DMR", "", "unknown"),
	]})])
	backend.reply("import.inspect", [_hinted_report()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_str(dialog.attribution_field().text).is_equal("© ČÚZK")
	assert_str(dialog.licence_field().text).is_equal("CC BY 4.0")

	dialog.choose_reimport(1)
	assert_str(dialog.attribution_field().text).is_equal("© Kraj")
	assert_str(dialog.licence_field().text).is_equal("ODbL")

	# A source with no attribution gives back the hint, and its unknown placeholder licence is shown as empty.
	dialog.choose_reimport(2)
	assert_str(dialog.attribution_field().text).is_equal("© ČÚZK")
	assert_str(dialog.licence_field().text).is_equal("CC BY 4.0")

	# A value the user typed wins over the prefill of a re-import.
	dialog.attribution_field().text = "Mine"
	dialog.attribution_field().text_changed.emit("Mine")
	dialog.choose_reimport(1)
	assert_str(dialog.attribution_field().text).is_equal("Mine")
	assert_str(dialog.licence_field().text).is_equal("ODbL")


func test_an_empty_attribution_or_licence_is_not_sent() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_hinted_report()])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	dialog.attribution_field().text = ""
	dialog.attribution_field().text_changed.emit("")
	dialog.licence_field().text = "  "
	dialog.licence_field().text_changed.emit("  ")
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_bool(run.has("attribution")).is_false()
	assert_bool(run.has("licence")).is_false()


func test_the_no_data_row_is_hidden_for_imagery() -> void:
	var imagery := _backend()
	imagery.reply("import.inspect", [_raster_report()])
	var imagery_dialog := _dialog(imagery)
	await _to_settings(imagery_dialog, PackedStringArray([_FILE_TIF]))
	assert_str(imagery_dialog.kind()).is_equal("imagery")
	assert_bool(imagery_dialog.nodata_row().visible).is_false()
	assert_bool(imagery_dialog.resolution_row().visible).is_true()

	var terrain := _backend()
	terrain.reply("import.inspect", [_geotiff_report(null)])
	var terrain_dialog := _dialog(terrain)
	await _to_settings(terrain_dialog, PackedStringArray([_FILE_TIF]))
	assert_bool(terrain_dialog.nodata_row().visible).is_true()


## The backend's placeholder licence of a source is "not stated" on the Result page, not the word "unknown".
func test_the_result_says_not_stated_for_the_placeholder_licence() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	backend.reply("source.get", [_res({"licence": "unknown", "attribution": ""})])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	await dialog.go_next()
	var texts := Array(dialog.result_texts())
	var index := texts.find("Licence")
	assert_int(index).is_greater_equal(0)
	assert_str(String(texts[index + 1])).is_equal("Not stated")


## Review decision 13: a provider's import sends no attribution and no licence, even when the fields hold text.
func test_a_provider_run_sends_no_attribution_or_licence() -> void:
	var backend := _online_backend()
	backend.reply("import.inspect", [_provider_report("las", "terrain", {"sheets": 2, "bytes": 1500000}, [])])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.choose_provider("cuzk-dmr5g")
	await dialog.go_next()
	await dialog.go_next()
	dialog.attribution_field().text = "Typed"
	dialog.attribution_field().text_changed.emit("Typed")
	dialog.licence_field().text = "ODbL"
	dialog.licence_field().text_changed.emit("ODbL")
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_bool(run.has("attribution")).append_failure_message("a provider import sent an attribution").is_false()
	assert_bool(run.has("licence")).append_failure_message("a provider import sent a licence").is_false()


## Review decision 13: the notices of the chosen online source are shown, and the others' are closed.
func test_the_chosen_providers_notices_are_shown() -> void:
	var backend := _online_backend()
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.choose_provider("cuzk-dmr5g")
	assert_bool(dialog.provider_notices_visible("cuzk-dmr5g")).is_true()
	assert_array(Array(dialog.provider_list_texts())).contains(["Keep the attribution with the data."])
	dialog.choose_provider("cuzk-ortho-sheets")
	assert_bool(dialog.provider_notices_visible("cuzk-dmr5g")).is_false()


## Review decision 13: a provider without a download limit hides the Download limit row.
func test_a_provider_without_a_download_limit_hides_its_row() -> void:
	var formats := _online_formats()
	((formats.result["providers"] as Array)[0]["default_query"] as Dictionary).erase("max_total_mb")
	var backend := _backend()
	backend.reply("import.formats", [formats])
	backend.reply("import.inspect", [_provider_report("las", "terrain", {"sheets": 2, "bytes": 1500000}, [])])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.choose_provider("cuzk-dmr5g")
	await dialog.go_next()
	await dialog.go_next()
	assert_bool(dialog.max_total_row().visible).append_failure_message("the download limit shows without a limit").is_false()


## Review decision 7: the online rows are radio choices, all in one group.
func test_the_online_rows_are_radio_choices_in_one_group() -> void:
	var backend := _online_backend()
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.show_online_sources()
	var first := dialog.provider_button("cuzk-dmr5g")
	var second := dialog.provider_button("cuzk-ortho-sheets")
	assert_bool(first is CheckBox).append_failure_message("an online source is not a radio choice").is_true()
	assert_object(first.button_group).is_not_null()
	assert_bool(first.button_group == second.button_group).append_failure_message("the online rows are in different groups").is_true()


## Review decision 7: when `import.formats` fails, the online list says so in one sentence.
func test_an_online_list_that_failed_says_so() -> void:
	var backend := _backend()
	backend.reply("import.formats", [_err("E_INTERNAL", "boom")])
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.show_online_sources()
	assert_int(dialog.provider_count()).is_equal(0)
	assert_array(Array(dialog.provider_list_texts())).contains_exactly([_PROVIDERS_FAILED_TEXT])


## Review decision 7: when the backend lists no online sources, the list says so in one sentence.
func test_an_online_list_with_no_source_says_so() -> void:
	var backend := _backend()
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.show_online_sources()
	assert_int(dialog.provider_count()).is_equal(0)
	assert_array(Array(dialog.provider_list_texts())).contains_exactly([_PROVIDERS_NONE_TEXT])


## Review decision 6: an online source replaces the Clip help, and a file keeps it.
func test_an_online_source_replaces_the_clip_help() -> void:
	var online_backend := _online_backend()
	online_backend.reply("import.inspect", [_provider_report("las", "terrain", {"sheets": 2, "bytes": 1500000}, [])])
	var online := _dialog(online_backend)
	online.prepare(_one_alignment(0.0, 1000.0))
	online.choose_provider("cuzk-dmr5g")
	await online.go_next()
	assert_str(online.clip_note().text).is_equal(_PROVIDER_CLIP_TEXT)

	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var file := _dialog(backend)
	await _to_settings(file)
	assert_str(file.clip_note().text).is_equal(_FILE_CLIP_TEXT)


## Review decision 8: the file-name suggestion is named only while it fills the field; otherwise the plain notes show.
func test_attribution_and_licence_notes_say_where_the_value_came_from() -> void:
	var hinted := _backend()
	hinted.reply("import.inspect", [_hinted_report()])
	var suggested := _dialog(hinted)
	await _to_settings(suggested)
	assert_str(suggested.attribution_note().text).is_equal(_SUGGESTED_TEXT)
	assert_str(suggested.licence_note().text).is_equal(_SUGGESTED_TEXT)
	suggested.attribution_field().text = "Mine"
	suggested.attribution_field().text_changed.emit("Mine")
	assert_str(suggested.attribution_note().text).is_equal(_PLAIN_ATTRIBUTION_TEXT)

	var plain := _backend()
	var unhinted := _las_report("EPSG:5514")
	unhinted.result["licence_hint"] = null
	plain.reply("import.inspect", [unhinted])
	var typed := _dialog(plain)
	await _to_settings(typed)
	assert_str(typed.attribution_note().text).is_equal(_PLAIN_ATTRIBUTION_TEXT)
	assert_str(typed.licence_note().text).is_equal(_PLAIN_LICENCE_TEXT)


## Review decision 12: with no file chosen, the Source step says so under its buttons.
func test_the_source_step_says_nothing_is_chosen_yet() -> void:
	var backend := _backend()
	var dialog := _dialog(backend)
	dialog.prepare([])
	assert_str(dialog.source_summary()).is_equal("Nothing chosen yet.")


## Review decision 12: the re-import selector lists only sources of the same kind and format.
func test_reimport_of_lists_only_sources_of_the_same_kind_and_format() -> void:
	var backend := _backend()
	var same := _source("src-1", "Kralupy DMR", "", "unknown")
	var other_format := _source("src-2", "Raster", "", "unknown")
	other_format["format_id"] = "geotiff"
	var other_kind := _source("src-3", "Ortho", "", "unknown")
	other_kind["kind"] = "imagery"
	backend.reply("source.list", [_res({"sources": [same, other_format, other_kind]})])
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_int(dialog.reimport_choice().item_count).is_equal(2)
	assert_str(dialog.reimport_choice().get_item_text(1)).is_equal("Kralupy DMR · 12 objects")


## Review decision 12: a count of one reads "1 object".
func test_reimport_labels_count_objects_in_the_singular_and_plural() -> void:
	var backend := _backend()
	var one := _source("src-1", "One", "", "unknown")
	one["object_count"] = 1
	backend.reply("source.list", [_res({"sources": [one, _source("src-2", "Many", "", "unknown")]})])
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_str(dialog.reimport_choice().get_item_text(1)).is_equal("One · 1 object")
	assert_str(dialog.reimport_choice().get_item_text(2)).is_equal("Many · 12 objects")


## Review decision 12: a disabled "Re-import of" gives its reason.
func test_a_disabled_reimport_says_why() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_bool(dialog.reimport_choice().disabled).is_true()
	assert_str(dialog.reimport_note().text).is_equal(_NO_EARLIER_TEXT)


## Review decision 12: `source.list` goes through the busy retry, like the other requests.
func test_the_source_list_waits_out_a_busy_backend() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("source.list", [_err("E_BUSY"), _res({"sources": [_source("src-1", "Kralupy DMR", "", "unknown")]})])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_int(backend.count("source.list")).append_failure_message("source.list was not asked again").is_equal(2)
	assert_int(backend.delays.size()).append_failure_message("the busy reply was not waited out").is_equal(1)
	assert_int(dialog.reimport_choice().item_count).is_equal(2)


## Review decision 12: one object or one point reads in the singular.
func test_a_count_of_one_reads_in_the_singular() -> void:
	var backend := _backend()
	var report := _las_report("EPSG:5514")
	report.result["counts"] = {"points": 1}
	backend.reply("import.inspect", [report])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_array(Array(dialog.report_texts())).contains(["1 point"])


## Review decision 12: a result with no transformation says "None needed".
func test_the_result_says_none_needed_without_a_transformation() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	await dialog.go_next()
	var texts := Array(dialog.result_texts())
	var index := texts.find("Transformation")
	assert_int(index).is_greater_equal(0)
	assert_str(String(texts[index + 1])).is_equal("None needed")


# --- the context kinds and the layer checklist (T-150 C) ----------------------------------------------------------------

const _FILE_GPKG := "/tmp/coypu_test/layers.gpkg"
const _LAYERS_REASON := "Keep at least one layer"


static func _formats_with_vector() -> IpcEnvelope:
	return _res({
		"readers": [
			{"format_id": "las", "kinds": ["terrain"], "suffixes": [".las", ".laz", ".zip"]},
			{"format_id": "gpkg", "kinds": ["buildings", "vegetation", "water"], "suffixes": [".gpkg"]},
		],
		"providers": [],
	})


## A GeoPackage report with the given counts (the `layer:<name>` keys among them) and kind.
static func _gpkg_report(counts: Dictionary, kind: String = "buildings") -> IpcEnvelope:
	return _res({
		"format_id": "gpkg",
		"kind": kind,
		"declared_crs": "EPSG:4326",
		"extent": [14.2, 50.2, 14.3, 50.3],
		"counts": counts,
		"suggested_settings": {
			"horizontal_crs": "EPSG:4326", "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": null, "point_classes": null, "display_resolution_m": null, "nodata": null, "layers": null,
		},
		"licence_hint": null,
		"warnings": [],
	})


func _vector_backend(report: IpcEnvelope) -> FakeBackend:
	var backend := _backend()
	backend.reply("import.formats", [_formats_with_vector()])
	backend.reply("import.inspect", [report])
	return backend


func test_the_context_kinds_and_models_are_offered_as_kinds_and_as_import_choices() -> void:
	assert_array(Array(ImportDialog.KIND_CHOICES)).contains_exactly(["terrain", "imagery", "buildings", "vegetation", "water", "models", "pointcloud", "reality_mesh"])
	assert_array(Array(ImportDialog.kind_titles())).contains_exactly(["Terrain", "Imagery", "Buildings", "Vegetation", "Water", "Models", "Point cloud", "Photogrammetric mesh"])
	assert_array(Array(ImportDialog.IMPORT_AS_CHOICES)).contains_exactly(["", "terrain", "imagery", "buildings", "vegetation", "water", "models", "pointcloud", "reality_mesh"])
	var backend := _backend()
	var dialog := _dialog(backend)
	dialog.prepare([])
	var choice := dialog.import_as_choice()
	assert_int(choice.item_count).is_equal(9)
	assert_str(choice.get_item_text(3)).is_equal("Buildings")
	assert_str(choice.get_item_text(4)).is_equal("Vegetation")
	assert_str(choice.get_item_text(5)).is_equal("Water")
	assert_str(choice.get_item_text(6)).is_equal("Models")
	assert_str(choice.get_item_text(7)).is_equal("Point cloud (scan)")


func test_a_geopackage_with_two_tables_shows_a_layer_checklist_with_every_layer_ticked() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 5, "layer:roads": 3, "layer:buildings": 2}))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_bool(dialog.layers_row().visible).is_true()
	var checks := dialog.layer_checks()
	assert_int(checks.size()).is_equal(2)
	assert_str(checks[0].text).is_equal("roads (3)")
	assert_str(checks[1].text).is_equal("buildings (2)")
	assert_bool(checks[0].button_pressed and checks[1].button_pressed).is_true()
	assert_array(Array(dialog.settings_snapshot()["layers"])).contains_exactly(["roads", "buildings"])
	assert_bool(dialog.primary_button().disabled).is_false()


func test_the_checked_layers_are_the_layers_sent_to_import_run() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 5, "layer:roads": 3, "layer:buildings": 2}))
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	dialog.layer_checks()[0].button_pressed = false
	assert_array(Array(dialog.settings_snapshot()["layers"])).contains_exactly(["buildings"])
	await dialog.go_next()
	var run := backend.params_of("import.run")[0] as Dictionary
	assert_array(Array((run["settings"] as Dictionary)["layers"])).contains_exactly(["buildings"])
	assert_str(String(run["kind"])).is_equal("buildings")


func test_a_file_with_one_table_shows_no_checklist_and_sends_no_layers() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 2, "layer:roads": 2}))
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_bool(dialog.layers_row().visible).is_false()
	assert_int(dialog.layer_checks().size()).is_equal(0)
	assert_bool(dialog.settings_snapshot().has("layers")).append_failure_message("a one-table file sent layers").is_false()
	await dialog.go_next()
	var run := backend.params_of("import.run")[0] as Dictionary
	assert_bool((run["settings"] as Dictionary).has("layers")).append_failure_message("import.run sent layers").is_false()


func test_unticking_every_layer_disables_import_with_a_reason_until_one_is_ticked_again() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 5, "layer:roads": 3, "layer:buildings": 2}))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	dialog.layer_checks()[0].button_pressed = false
	dialog.layer_checks()[1].button_pressed = false
	_assert_disabled_with_reason(dialog, _LAYERS_REASON)
	assert_array(Array(dialog.settings_snapshot()["layers"])).is_empty()
	dialog.layer_checks()[1].button_pressed = true
	assert_bool(dialog.primary_button().disabled).is_false()
	assert_array(Array(dialog.settings_snapshot()["layers"])).contains_exactly(["buildings"])


func test_a_vector_report_hides_the_raster_settings_and_counts_its_features() -> void:
	var backend := _vector_backend(_gpkg_report({"point": 1, "line": 2, "polygon": 3, "layer:roads": 6}))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_bool(dialog.resolution_row().visible).is_false()
	assert_bool(dialog.nodata_row().visible).is_false()
	assert_bool(dialog.layers_row().visible).is_false()
	assert_array(Array(dialog.report_texts())).contains(["6 features"])


func test_a_reader_of_several_kinds_shows_its_kind_as_text_and_says_where_to_change_it() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 1, "layer:roads": 1}, "water"))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_bool(dialog.kind_choice().visible).is_false()
	assert_str(dialog.kind_text().text).is_equal("Water")
	assert_bool(dialog.kind_text().visible).is_true()
	assert_str(dialog.kind_note().text).is_equal("This reader takes several kinds. To import these files as another kind, go back to the Source step and choose it under Import as.")
	assert_bool(dialog.kind_note().visible).is_true()


func test_import_as_sends_a_context_kind_to_inspect() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 1}, "vegetation"))
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.import_as_choice().select(4)
	dialog.import_as_choice().item_selected.emit(4)
	dialog.set_files(PackedStringArray([_FILE_GPKG]))
	await dialog.go_next()
	var first := backend.params_of("import.inspect")[0] as Dictionary
	assert_str(String(first.get("kind", ""))).is_equal("vegetation")
	assert_str(dialog.kind_text().text).is_equal("Vegetation")


# --- the wording and the layer checklist (T-150 C review fixes) -----------------------------------------------------------


static func _long_layer() -> String:
	return "layer_" + "n".repeat(114)


static func _two_table_counts(layer_name: String = "roads") -> Dictionary:
	return {"polygon": 5, "layer:" + layer_name: 3, "layer:buildings": 2}


func test_the_dialog_is_titled_import_data() -> void:
	var dialog := _dialog(_backend())
	assert_str(dialog.title).is_equal("Import data")


func test_every_city_model_format_has_a_name_a_reader_knows() -> void:
	for format: String in ["cityjson", "citygml", "inspire-bu"]:
		assert_bool(ImportDialog.format_labels().has(format)).append_failure_message(format).is_true()


func test_format_labels_name_geopackage_geojson_shapefile_and_osm_xml() -> void:
	assert_str(ImportDialog.format_label("gpkg")).is_equal("GeoPackage")
	assert_str(ImportDialog.format_label("geojson")).is_equal("GeoJSON")
	assert_str(ImportDialog.format_label("shapefile")).is_equal("Shapefile")
	assert_str(ImportDialog.format_label("osm-xml")).is_equal("OSM XML")


func test_the_terrain_and_imagery_note_shows_only_beside_the_kind_choice() -> void:
	var las_backend := _backend()
	las_backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var las_dialog := _dialog(las_backend)
	await _to_settings(las_dialog)
	assert_bool(las_dialog.kind_choice().visible).is_false()
	assert_bool(las_dialog.kind_definition_note().visible).append_failure_message("the terrain and imagery note shows beside a one-kind file").is_false()

	var tif_backend := _backend()
	tif_backend.reply("import.inspect", [_geotiff_report(null)])
	var tif_dialog := _dialog(tif_backend)
	await _to_settings(tif_dialog, PackedStringArray([_FILE_TIF]))
	assert_bool(tif_dialog.kind_choice().visible).is_true()
	assert_bool(tif_dialog.kind_definition_note().visible).append_failure_message("the terrain and imagery note is hidden beside the choice").is_true()
	assert_str(tif_dialog.kind_definition_note().text).is_equal("Terrain is a height surface; imagery is a picture laid on it.")


func test_a_vector_inspect_says_it_does_not_know_what_the_file_holds() -> void:
	var backend := _vector_backend(_gpkg_report(_two_table_counts()))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_array(Array(dialog.report_texts())).contains([
		"A vector file does not say what it holds. Change this under Import as on the Source step.",
	])


func test_the_kind_value_of_a_vector_file_is_the_kind_name_alone() -> void:
	var backend := _vector_backend(_gpkg_report(_two_table_counts()))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_array(Array(dialog.report_texts())).contains(["Buildings"])


func test_a_vector_kind_chosen_under_import_as_shows_no_detection_sentence() -> void:
	var backend := _vector_backend(_gpkg_report(_two_table_counts(), "buildings"))
	var dialog := _dialog(backend)
	dialog.prepare([])
	dialog.import_as_choice().select(3)
	dialog.import_as_choice().item_selected.emit(3)
	dialog.set_files(PackedStringArray([_FILE_GPKG]))
	await dialog.go_next()
	var texts := dialog.report_texts()
	assert_bool(texts.has("Buildings")).is_true()
	assert_bool(texts.has("A vector file does not say what it holds. Change this under Import as on the Source step.")).append_failure_message("a chosen kind shows the detection sentence").is_false()


func test_a_single_feature_is_counted_in_the_singular() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 1, "layer:roads": 1}))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_array(Array(dialog.report_texts())).contains(["1 feature"])
	assert_array(Array(dialog.report_texts())).not_contains(["1 features"])


func test_a_reimport_of_a_context_source_counts_features_and_says_so() -> void:
	var backend := _vector_backend(_gpkg_report({"polygon": 3}))
	var harbour := _source("src-1", "Harbour", "", "unknown")
	harbour["kind"] = "buildings"
	harbour["format_id"] = "gpkg"
	harbour["object_count"] = 3
	var one := harbour.duplicate()
	one["id"] = "src-2"
	one["name"] = "Single"
	one["object_count"] = 1
	backend.reply("source.list", [_res({"sources": [harbour, one]})])
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_str(dialog.reimport_choice().get_item_text(1)).is_equal("Harbour · 3 features")
	assert_str(dialog.reimport_choice().get_item_text(2)).is_equal("Single · 1 feature")
	assert_str(dialog.reimport_note().text).is_equal("Choose a source to refresh it: features that match keep their identifiers, and the source keeps its id.")


func test_a_two_table_file_then_a_one_table_file_sends_no_layers() -> void:
	var backend := _backend()
	backend.reply("import.formats", [_formats_with_vector()])
	backend.reply("import.inspect", [_gpkg_report(_two_table_counts()), _gpkg_report({"polygon": 2, "layer:roads": 2})])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	assert_bool(dialog.layers_row().visible).is_true()
	dialog.go_back()
	dialog.go_back()
	dialog.set_files(PackedStringArray([_FILE_GPKG.replace("layers", "roads")]))
	await dialog.go_next()
	await dialog.go_next()
	assert_bool(dialog.layers_row().visible).is_false()
	assert_bool(dialog.settings_snapshot().has("layers")).append_failure_message("the one-table file kept the layers of the last one").is_false()
	await dialog.go_next()
	var run := backend.params_of("import.run")[0] as Dictionary
	assert_bool((run["settings"] as Dictionary).has("layers")).append_failure_message("import.run sent layers").is_false()


func test_a_long_layer_name_is_cut_with_an_ellipsis_and_its_tooltip_has_the_whole_name() -> void:
	var backend := _vector_backend(_gpkg_report(_two_table_counts(_long_layer())))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	var check := dialog.layer_checks()[0]
	assert_int(check.text_overrun_behavior).is_equal(TextServer.OVERRUN_TRIM_ELLIPSIS)
	assert_str(check.tooltip_text).is_equal("%s (3)" % _long_layer())
	assert_str(check.text).is_equal("%s (3)" % _long_layer())


func test_a_120_character_layer_name_is_cut_and_keeps_the_dialog_width() -> void:
	assert_int(_long_layer().length()).is_equal(120)
	var short_width := await _settings_width(_two_table_counts("roads"))
	var long_width := await _settings_width(_two_table_counts(_long_layer()))
	assert_int(long_width).append_failure_message("a 120-character layer name widened the dialog").is_equal(short_width)


## The width of the window on Settings for a two-table file with `counts`, on a 1280 by 720 screen.
func _settings_width(counts: Dictionary) -> int:
	var backend := _vector_backend(_gpkg_report(counts))
	var dialog := _dialog(backend)
	dialog.screen_rect = Rect2i(0, 0, 1280, 720)
	dialog.popup_centered()
	await _to_settings(dialog, PackedStringArray([_FILE_GPKG]))
	await _frames(3)
	var width := dialog.size.x
	dialog.hide()
	return width


# --- Part B: the vegetation settings (T-155, launch note 2) ----------------------------------------------------------

## A vegetation report: the LAS fixture's counts and CRS, with the vegetation kind and the backend's two suggestions.
static func _vegetation_report() -> IpcEnvelope:
	return _res({
		"format_id": "las",
		"kind": "vegetation",
		"declared_crs": "EPSG:5514",
		"extent": [-746900.0, -1025200.0, -746500.0, -1025000.0],
		"counts": {"points": 1200, "sample_points": 1000, "sample_class_2": 600, "sample_class_6": 300, "sample_class_9": 100},
		"suggested_settings": {
			"horizontal_crs": "EPSG:5514", "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": null, "point_classes": null, "display_resolution_m": null, "nodata": null,
			"near_band_m": 150.0, "tree_spacing_m": 7.0,
		},
		"licence_hint": "",
		"warnings": [],
	})


func test_the_vegetation_fields_show_only_for_a_vegetation_import_with_the_backend_defaults() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_vegetation_report()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_bool(dialog.near_band_row().visible).is_true()
	assert_bool(dialog.tree_spacing_row().visible).is_true()
	assert_float(dialog.near_band_field().value()).is_equal(150.0)
	assert_float(dialog.tree_spacing_field().value()).is_equal(7.0)

	var terrain_backend := _backend_with_inspect(_las_report())
	var terrain := _dialog(terrain_backend)
	await _to_settings(terrain)
	assert_bool(terrain.near_band_row().visible).is_false()
	assert_bool(terrain.tree_spacing_row().visible).is_false()


func test_a_near_band_or_tree_spacing_out_of_range_blocks_import_with_its_reason() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_vegetation_report()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	_type(dialog.near_band_field(), "1200")
	_assert_disabled_with_reason(dialog, "The near band must be from 0 to 1000 m")
	_type(dialog.near_band_field(), "0")
	_type(dialog.tree_spacing_field(), "2")
	_assert_disabled_with_reason(dialog, "The tree spacing must be from 3 to 30 m")
	_type(dialog.tree_spacing_field(), "12")
	assert_float(dialog.settings_snapshot()["near_band_m"]).is_equal(0.0)
	assert_float(dialog.settings_snapshot()["tree_spacing_m"]).is_equal(12.0)


func test_the_vegetation_settings_sit_below_the_kind_row_of_the_settings_form() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_vegetation_report()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	var form := dialog.find_child("Form", true, false)
	var group := dialog.find_child("VegetationSettings", true, false)
	var kind_row: Node = form.find_child("Kind", true, false)  # the source page has a "Kind" row too (T-154 C)
	while kind_row.get_parent() != form:
		kind_row = kind_row.get_parent()
	assert_bool(group.get_parent() == form).is_true()
	assert_int(group.get_index()).is_greater(kind_row.get_index())


func test_the_near_band_below_zero_and_the_tree_spacing_above_thirty_block_import_with_their_reasons() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_vegetation_report()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	_type(dialog.near_band_field(), "-1")
	_assert_disabled_with_reason(dialog, "The near band must be from 0 to 1000 m")
	_type(dialog.near_band_field(), "0")
	_type(dialog.tree_spacing_field(), "31")
	_assert_disabled_with_reason(dialog, "The tree spacing must be from 3 to 30 m")
	_type(dialog.tree_spacing_field(), "30")
	assert_float(dialog.settings_snapshot()["tree_spacing_m"]).is_equal(30.0)


func test_the_backend_refusal_names_the_field_and_is_shown_as_it_is() -> void:
	var message := "tree_spacing_m must be between 3 and 30 m, got 40.0"
	assert_str(ImportDialog.plain_error("E_BAD_PARAMS", message)).is_equal(message)


func test_the_suggested_vegetation_settings_are_kept_and_the_defaults_are_the_backends() -> void:
	var settings := ImportDialog.normalised_settings({})
	assert_float(settings["near_band_m"]).is_equal(150.0)
	assert_float(settings["tree_spacing_m"]).is_equal(7.0)
	var edited := ImportDialog.normalised_settings({"near_band_m": 0.0, "tree_spacing_m": 30.0})
	assert_float(edited["near_band_m"]).is_equal(0.0)
	assert_float(edited["tree_spacing_m"]).is_equal(30.0)


func test_the_near_band_hint_is_the_one_the_launch_note_gives() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_vegetation_report()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	var shown := PackedStringArray()
	for label in dialog.near_band_row().find_children("*", "Label", true, false):
		shown.append((label as Label).text)
	assert_bool(shown.has("0 turns the near band off. A value below 6 m is widened to the 6 m track clearance.")).is_true()


## Review fix 2 (F1): the near band and the tree spacing share one row of the settings form, side by side, each with its hint under it.
func test_the_near_band_and_the_tree_spacing_share_one_row_side_by_side() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_vegetation_report()])
	var dialog := _dialog(backend)
	dialog.screen_rect = Rect2i(0, 0, 1600, 900)
	dialog.popup_centered()
	await _to_settings(dialog)
	await _frames(3)
	var pair := dialog.near_band_row().get_parent()
	assert_bool(pair is HBoxContainer).append_failure_message("the vegetation fields are not in one row").is_true()
	assert_bool(pair == dialog.tree_spacing_row().get_parent()).is_true()
	assert_float(dialog.near_band_row().global_position.y).is_equal_approx(dialog.tree_spacing_row().global_position.y, 0.5)
	assert_float(dialog.near_band_row().global_position.x).is_less(dialog.tree_spacing_row().global_position.x)


## D04b (round 3): the Name row sits directly below the Kind row, in the settings form.
func test_the_name_row_sits_directly_below_the_kind_row() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_vegetation_report()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	var form := dialog.find_child("Form", true, false)
	# The Kind row is the form's child that holds the Kind choice.
	var kind_row: Node = dialog.kind_choice()
	while kind_row.get_parent() != form:
		kind_row = kind_row.get_parent()
	assert_bool(dialog.name_row().get_parent() == form).is_true()
	assert_int(dialog.name_row().get_index()).append_failure_message("the Name row is at %d, not directly below Kind at %d" % [dialog.name_row().get_index(), kind_row.get_index()]) \
		.is_equal(kind_row.get_index() + 1)


## Review fix 2 (F1): at 1600 x 900, with each kind chosen, the Name row, hint included, lies fully inside the visible rect of the settings
## form's scroll, and that scroll does not scroll. The Licence row is reached by scrolling, so it is not asserted to be visible; when
## the form is taller than the scroll, the scroll's vertical bar shows that there is more below.
func test_name_lies_inside_the_settings_scroll_at_1600_by_900_for_every_kind() -> void:
	var reports := {
		"vegetation": _vegetation_report(),
		"water": _kind_report("water"),
		"buildings": _kind_report("buildings"),
		"terrain": _kind_report("terrain"),
	}
	for kind: String in reports:
		var report: IpcEnvelope = reports[kind]
		var backend := _backend_with_inspect(report)
		var dialog := _dialog(backend)
		dialog.screen_rect = Rect2i(0, 0, 1600, 900)
		dialog.popup_centered()
		await _to_settings(dialog)
		await _frames(3)
		var scroll := dialog.find_child("SettingsScroll", true, false) as ScrollContainer
		_assert_inside_scroll(scroll, dialog.name_row(), "%s, the Name row" % kind)
		var form := scroll.get_child(0) as Control
		var overflows := form.size.y > scroll.size.y
		assert_bool(not overflows or scroll.get_v_scroll_bar().visible) \
			.append_failure_message("%s: the form is %s px tall in a %s px scroll, and its vertical bar is hidden" % [kind, form.size.y, scroll.size.y]) \
			.is_true()
		# One popup at a time: a window still open would make the next one's exclusive child window an error.
		dialog.hide()
		await _frames(1)


## The margins of a row inside the visible rect of a scroll are measured and reported with a failure.
func _assert_inside_scroll(scroll: ScrollContainer, row: Control, where: String) -> void:
	var box := row.get_global_rect()
	var view := scroll.get_global_rect()
	var margins := "top %d, bottom %d, left %d, right %d" % [
		box.position.y - view.position.y, view.end.y - box.end.y, box.position.x - view.position.x, view.end.x - box.end.x,
	]
	assert_bool(view.encloses(box)).append_failure_message("%s is not fully inside the settings scroll (margins: %s)" % [where, margins]).is_true()
	assert_int(scroll.scroll_vertical).append_failure_message("%s: the settings scroll is scrolled by %s px" % [where, scroll.scroll_vertical]).is_equal(0)


## Review fix 2 (F7): the footer's refusal takes the error colour of each theme preset, as the inspect error does.
func test_the_footer_refusal_uses_the_error_colour_of_each_preset() -> void:
	for path: String in ["res://addons/coypu_shell/ui/theme/engineering_theme.tres", "res://addons/coypu_shell/ui/theme/sandbox_theme.tres"]:
		var theme := load(path) as Theme
		var backend := _backend_with_inspect(_las_report("EPSG:5514"))
		var dialog := _dialog(backend)
		dialog.theme = theme
		dialog.prepare([])
		dialog.set_files(PackedStringArray([_FILE_LAS]))
		await dialog.go_next()
		await dialog.go_next()
		await _frames(2)
		var field := dialog.horizontal_picker().line_edit()
		field.text = ""
		field.text_changed.emit("")
		await _frames(2)
		assert_bool(dialog.hint_label().visible).is_true()
		assert_str(dialog.hint_label().theme_type_variation).append_failure_message("%s: the footer refusal is not the error style" % path) \
			.is_equal("ErrorLabel")
		var shown := dialog.hint_label().get_theme_color(&"font_color")
		assert_bool(shown == theme.get_color(&"font_color", &"ErrorLabel")) \
			.append_failure_message("%s: the footer refusal is %s, not the theme's error colour" % [path, shown]).is_true()


static func _kind_report(kind: String) -> IpcEnvelope:
	return _res({
		"format_id": "las",
		"kind": kind,
		"declared_crs": "EPSG:5514",
		"extent": [-746900.0, -1025200.0, -746500.0, -1025000.0],
		"counts": {"points": 1200, "sample_points": 1000, "sample_class_2": 600, "sample_class_6": 300, "sample_class_9": 100},
		"suggested_settings": {
			"horizontal_crs": "EPSG:5514", "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": null, "point_classes": null, "display_resolution_m": null, "nodata": null,
		},
		"licence_hint": "",
		"warnings": [],
	})


func _backend_with_inspect(report: IpcEnvelope) -> FakeBackend:
	var backend := _backend()
	backend.reply("import.inspect", [report])
	return backend


## The OpenStreetMap source (T-154 C) as `import.formats` lists it: three kinds, under ODbL 1.0 with its attribution.
static func _osm_formats() -> IpcEnvelope:
	return _res({
		"readers": [{"format_id": "las", "kinds": ["terrain"], "suffixes": [".las"]}],
		"providers": [{
			"provider_id": "osm-overpass",
			"title": "OpenStreetMap (Overpass)",
			"description": "Buildings, woodland and water from OpenStreetMap.",
			"kinds": ["buildings", "vegetation", "water"],
			"licence": "ODbL 1.0",
			"attribution": "© OpenStreetMap contributors",
			"notices": [],
			"default_query": {"clip": _DMR_CLIP.duplicate(true)},
		}],
	})


func _osm_backend() -> FakeBackend:
	var backend := _backend()
	backend.reply("import.formats", [_osm_formats()])
	return backend


func test_the_osm_row_shows_its_licence_attribution_and_the_kinds_it_offers() -> void:
	var backend := _osm_backend()
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	assert_array(Array(dialog.provider_list_texts())).contains(
		["Licence: ODbL 1.0", "Attribution: © OpenStreetMap contributors", "Kinds: Buildings, Vegetation, Water"])


func test_an_osm_source_lets_the_user_choose_the_kind_it_imports() -> void:
	var backend := _osm_backend()
	backend.reply("import.inspect", [_provider_report("las", "water", {"sheets": 1, "bytes": 90000}, [])])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	assert_bool(dialog.provider_kind_row().visible).is_true()
	assert_int(dialog.provider_kind_choice().item_count).is_equal(3)
	dialog.provider_kind_choice().select(2)
	dialog.provider_kind_choice().item_selected.emit(2)
	assert_str(dialog.kind()).is_equal("water")
	await dialog.go_next()
	await dialog.go_next()
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["kind"])).is_equal("water")


func test_the_overpass_server_is_sent_with_the_osm_inspect_and_run() -> void:
	var backend := _osm_backend()
	backend.reply("import.inspect", [_provider_report("las", "buildings", {"sheets": 1, "bytes": 90000}, [])])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.overpass_endpoint = "http://127.0.0.1:8080/api/interpreter"
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	await dialog.go_next()
	var inspect: Dictionary = backend.params_of("import.inspect")[0]
	assert_str(String(inspect["query"]["endpoint"])).is_equal("http://127.0.0.1:8080/api/interpreter")
	await dialog.go_next()
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["query"]["endpoint"])).is_equal("http://127.0.0.1:8080/api/interpreter")


## The kind the user chose is the one that is sent and imported, even when the backend's reply names another (the reply
## answers for a file only): choosing Water imports Water, not the buildings the fake reply names.
func test_a_chosen_kind_is_sent_and_kept_when_the_inspect_reply_names_another() -> void:
	var backend := _osm_backend()
	backend.reply("import.inspect", [_provider_report("las", "buildings", {"sheets": 1, "bytes": 90000}, [])])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	dialog.provider_kind_choice().select(2)
	dialog.provider_kind_choice().item_selected.emit(2)
	await dialog.go_next()
	var inspect: Dictionary = backend.params_of("import.inspect")[0]
	assert_str(String(inspect["kind"])).is_equal("water")
	assert_str(dialog.kind()).is_equal("water")
	await dialog.go_next()
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["kind"])).is_equal("water")


## An online source says what it holds by its own kind, so the vector file sentence ("does not say what it holds") is not shown.
func test_an_online_source_report_gives_no_vector_file_sentence() -> void:
	var backend := _osm_backend()
	backend.reply("import.inspect", [_provider_report("las", "water", {"sheets": 1, "bytes": 90000}, [])])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	dialog.provider_kind_choice().select(2)
	dialog.provider_kind_choice().item_selected.emit(2)
	await dialog.go_next()
	assert_bool(dialog.report_texts().has("A vector file does not say what it holds. Change this under Import as on the Source step.")).is_false()


## A failed OpenStreetMap request points at the Settings server, the one thing the user can change.
func test_an_osm_failure_points_to_the_server_in_settings() -> void:
	var backend := _osm_backend()
	backend.reply("import.inspect", [_err("E_PROVIDER", "the server did not answer")])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	await dialog.go_next()
	assert_str(dialog.error_text()).contains("Check the server in Settings, under OpenStreetMap server.")


## T-154 C fix 2 (N11): a failed import of the OpenStreetMap source, on the Settings page, points at the server too.
func test_an_osm_run_failure_on_the_settings_page_points_to_the_server() -> void:
	var backend := _osm_backend()
	backend.reply("import.inspect", [_provider_report("las", "buildings", {"sheets": 1, "bytes": 90000}, [])])
	backend.reply("import.run", [_err("E_PROVIDER", "the server did not answer")])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	await dialog.go_next()
	await dialog.go_next()
	await dialog.go_next()
	assert_bool(dialog.settings_error_shown()).append_failure_message("the run failure did not reach the Settings page").is_true()
	assert_str(dialog.error_text()).contains("Check the server in Settings, under OpenStreetMap server.")


## T-154 C fix 2, nit 7: the hint follows the error with a full stop, unless the error already ends with one.
func test_the_server_hint_follows_a_sentence_with_a_full_stop_unless_it_has_one() -> void:
	var backend := _osm_backend()
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	assert_str(dialog._with_server_hint("the request was refused", "")).is_equal("the request was refused. " + "Check the server in Settings, under OpenStreetMap server.")
	assert_str(dialog._with_server_hint("the request was refused!", "")).is_equal("the request was refused! " + "Check the server in Settings, under OpenStreetMap server.")
	assert_str(dialog._with_server_hint("the request was refused?", "")).is_equal("the request was refused? " + "Check the server in Settings, under OpenStreetMap server.")


## T-154 C fix 3 (N2): a sentence whose backend key already names Settings gets no second hint (ADR 0019: keys decide).
func test_a_sentence_whose_key_names_settings_gets_no_second_hint() -> void:
	var backend := _osm_backend()
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	var sentence := "HTTP 502 from the Overpass server: try later, or choose another server in Settings."
	assert_str(dialog._with_server_hint(sentence, "osm.bad_gateway")).is_equal(sentence)
	assert_str(dialog._with_server_hint("", "")).is_equal("Check the server in Settings, under OpenStreetMap server.")


## T-154 C fix 2 (N3): the inspect sends the clip the user chose on the Source page, and the run sends the same clip. The
## clip is a bounding box, so the provider's default corridor could not stand in for it.
func test_the_inspect_sends_the_clip_the_user_chose_and_the_run_sends_it() -> void:
	var backend := _osm_backend()
	backend.reply("import.inspect", [_provider_report("las", "buildings", {"sheets": 1, "bytes": 90000}, [])])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.show_online_sources()
	dialog.choose_provider("osm-overpass")
	dialog.choose_clip(ImportDialog.CLIP_BBOX)
	var bounds := [-745000.0, -1040000.0, -744000.0, -1039000.0]
	var fields := dialog.bbox_fields()
	for index in bounds.size():
		fields[index].text = str(bounds[index])
		fields[index].text_changed.emit(fields[index].text)
	await dialog.go_next()
	var inspect_clip: Dictionary = backend.params_of("import.inspect")[0]["query"]["clip"]
	assert_str(String(inspect_clip["type"])).append_failure_message("the inspect did not send the chosen bounding box").is_equal("bbox")
	await dialog.go_next()
	await dialog.go_next()
	var run_clip: Dictionary = backend.params_of("import.run")[0]["query"]["clip"]
	assert_dict(inspect_clip).append_failure_message("the inspect and the run sent different clips").is_equal(run_clip)


## Re-import lock (T-156 B1): choosing files for a re-import locks the source choice on that source, takes its kind and format from
## `source.get`, inspects and runs with them and with the settings it was imported with, and a fresh open of the dialog lifts the lock.
func test_a_reimport_locks_the_source_and_takes_kind_format_and_settings_from_source_get() -> void:
	var backend := FakeBackend.new()
	backend.reply("import.formats", [_formats()])
	backend.reply("source.list", [_res({"sources": [_source("src-lock", "Kralupy DMR", "", "")]})])
	backend.reply("source.get", [_res({
		"id": "src-lock", "kind": "terrain", "format_id": "las", "name": "Kralupy DMR",
		"settings": {"horizontal_crs": "EPSG:4326"},
	})])
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_run_ok()])
	Session.set_source_request_override(backend.request)
	var dialog := _dialog(backend)
	dialog.prepare([])
	await dialog.begin_reimport("src-lock", [])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(dialog.reimport_choice().disabled).append_failure_message("the source choice is not locked").is_true()
	assert_int(dialog.reimport_choice().selected).is_equal(1)
	assert_str(dialog.reimport_choice().get_item_text(1)).is_equal("Kralupy DMR · 12 objects")
	assert_str(dialog.kind()).append_failure_message("the kind is not the source's").is_equal("terrain")
	await dialog.go_next()
	var inspect: Dictionary = backend.params_of("import.inspect")[0]
	assert_str(String(inspect["kind"])).append_failure_message("the inspect did not send the source's kind").is_equal("terrain")
	await dialog.go_next()
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_str(String(run["reimport_of"])).is_equal("src-lock")
	assert_str(String((run["settings"] as Dictionary)["horizontal_crs"])) \
		.append_failure_message("the run did not keep the source's settings").is_equal("EPSG:4326")
	dialog.prepare([])
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(dialog.reimport_choice().disabled).append_failure_message("a fresh open kept the lock").is_false()
	assert_int(dialog.reimport_choice().selected).is_equal(0)


# --- T-163 Part B: Cancel stops the running request ---------------------------------------------------------------

## The window's Cancel during an import sends `job.cancel` with the import's `job_id`, keeps the window open with "Stopping…" until the
## import's request ends, and then closes it. The cancel is told by its code: no failure is shown, and the Settings stay for a new try.
func test_cancel_during_an_import_shows_stopping_until_the_import_ends_then_closes() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var gate := Tick.new()
	backend.gates["import.run"] = gate
	backend.reply("import.run", [_err(Backend.CANCELLED_CODE, "")])
	backend.reply("job.cancel", [_res({"cancelled": true})])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)
	var messages: Array = []
	var handler := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(handler)

	dialog.go_next()
	await _frames(2)
	var job_id := String((backend.params_of("import.run")[0] as Dictionary).get("job_id", ""))
	assert_str(job_id).is_not_empty()
	assert_str(dialog.job_id()).is_equal(job_id)
	dialog.get_cancel_button().pressed.emit()
	await _frames(3)
	assert_array(backend.params_of("job.cancel")).is_equal([{"job_id": job_id}])
	assert_bool(dialog.visible).append_failure_message("the window closed before the import ended").is_true()
	assert_bool(dialog.is_stopping()).is_true()
	assert_str(dialog.busy_line()).contains(tr("Stopping…"))
	assert_bool(dialog.get_cancel_button().disabled).is_true()
	# A second Cancel (or Escape) while stopping sends nothing more and keeps the window.
	dialog.get_cancel_button().pressed.emit()
	await _frames(3)
	assert_int(backend.count("job.cancel")).is_equal(1)
	assert_bool(dialog.visible).is_true()

	gate.fired.emit()
	await _frames(3)
	EventBus.status_message.disconnect(handler)
	assert_bool(dialog.visible).append_failure_message("the window stayed after the import ended").is_false()
	assert_bool(dialog.is_stopping()).is_false()
	assert_bool(dialog.is_busy()).is_false()
	assert_bool(dialog.settings_error_shown()).is_false()
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SETTINGS)
	assert_array(messages).contains_exactly([tr("The import was stopped; nothing was imported")])
	assert_int(backend.count("source.get")).is_equal(0)


## A cancel the backend saw too late: the import finished. The window still closes when the request ends, and the outcome is kept for
## the next open, with the status line saying what was imported.
func test_cancel_after_the_import_finished_closes_and_keeps_the_outcome() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var gate := Tick.new()
	backend.gates["import.run"] = gate
	backend.reply("import.run", [_run_ok(12)])
	backend.reply("job.cancel", [_res({"cancelled": false})])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)
	var messages: Array = []
	var handler := func(text: String) -> void: messages.append(text)
	EventBus.status_message.connect(handler)
	dialog.go_next()
	await _frames(2)
	dialog.get_cancel_button().pressed.emit()
	await _frames(3)
	gate.fired.emit()
	await _frames(3)
	EventBus.status_message.disconnect(handler)
	assert_bool(dialog.visible).is_false()
	assert_array(messages).contains_exactly(["Imported 1 terrain source \"Kralupy DMR\" (12 objects added)"])
	dialog.prepare([])
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)


## Cancel during the inspection stops it too, and the window closes when the inspection's request ends; the next open starts afresh.
func test_cancel_during_an_inspection_stops_it_and_closes() -> void:
	var backend := _backend()
	var gate := Tick.new()
	backend.gates["import.inspect"] = gate
	backend.reply("import.inspect", [_err(Backend.CANCELLED_CODE, "")])
	backend.reply("job.cancel", [_res({"cancelled": true})])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	dialog.prepare([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	dialog.go_next()
	await _frames(2)
	var job_id := String((backend.params_of("import.inspect")[0] as Dictionary).get("job_id", ""))
	assert_str(job_id).is_not_empty()
	dialog.get_cancel_button().pressed.emit()
	await _frames(3)
	assert_array(backend.params_of("job.cancel")).is_equal([{"job_id": job_id}])
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.busy_line()).contains(tr("Stopping…"))
	gate.fired.emit()
	await _frames(3)
	assert_bool(dialog.visible).is_false()
	assert_str(dialog.error_text()).is_empty()
	assert_int(backend.count("source.list")).is_equal(0)
	dialog.prepare([])
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_SOURCE)


## Hiding the window by code is not the user's Cancel: the import runs on, and no `job.cancel` is sent.
func test_hiding_the_window_by_code_sends_no_cancel() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	var gate := Tick.new()
	backend.gates["import.run"] = gate
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.popup_centered()
	await _to_settings(dialog)
	dialog.go_next()
	await _frames(2)
	dialog.hide()
	await _frames(2)
	assert_bool(dialog.is_stopping()).is_false()
	gate.fired.emit()
	await _frames(3)
	assert_int(backend.count("job.cancel")).is_equal(0)
	assert_int(dialog.step()).is_equal(ImportDialog.STEP_RESULT)


## A Cancel while the import waits out a busy backend: the import is not sent again, and the window closes.
func test_cancel_during_a_busy_backoff_sends_the_import_no_more() -> void:
	var backend := _backend()
	backend.reply("import.inspect", [_las_report("EPSG:5514")])
	backend.reply("import.run", [_err("E_BUSY", "")])
	backend.reply("job.cancel", [_res({"cancelled": false})])
	var pause := Tick.new()
	var dialog := _dialog(backend)
	dialog.wait = func(_seconds: float) -> void: await pause.fired
	dialog.popup_centered()
	await _to_settings(dialog)
	dialog.go_next()
	await _frames(2)
	dialog.get_cancel_button().pressed.emit()
	await _frames(3)
	pause.fired.emit()
	await _frames(3)
	assert_int(backend.count("import.run")).is_equal(1)
	assert_bool(dialog.visible).is_false()
	assert_bool(dialog.is_busy()).is_false()


## The client tells a cancel by its code alone: an English message about a cancel under another code is a failure like any other.
func test_a_cancel_is_recognised_by_its_code_never_its_message() -> void:
	var cancelled := _err(Backend.CANCELLED_CODE, "")
	var worded := _err("E_INTERNAL", "'import.run' was cancelled")
	assert_bool(Backend.is_cancelled(cancelled)).is_true()
	assert_bool(Backend.is_cancelled(worded)).is_false()
	assert_bool(Backend.is_cancelled(_res({}))).is_false()


## A job id is new on every call and is in the backend's job-id alphabet, at most 64 characters.
func test_job_ids_are_unique_and_in_the_wire_alphabet() -> void:
	var pattern := RegEx.create_from_string("^[A-Za-z0-9_.:-]{1,64}$")
	var seen := {}
	for i in 50:
		var job_id := Backend.new_job_id()
		assert_object(pattern.search(job_id)).is_not_null()
		seen[job_id] = true
	assert_int(seen.size()).is_equal(50)


# --- T-246: an IFC model's placement ------------------------------------------------------------------------------------------

const _FILE_IFC := "/tmp/coypu_test/model.ifc"
const _INSERTION_REASON := "Enter the insertion point: the file has no map conversion, so the model is placed there"


static func _formats_with_ifc() -> IpcEnvelope:
	return _res({
		"readers": [
			{"format_id": "las", "kinds": ["terrain"], "suffixes": [".las", ".laz", ".zip"]},
			{"format_id": "ifc", "kinds": ["models"], "suffixes": [".ifc"]},
		],
		"providers": [],
	})


## An IFC model's report as the backend gives it: with a map conversion to `declared` (null for one without an EPSG code), or,
## when `placed` is false, without one and with the warning keyed `ifc.no_map_conversion`.
static func _ifc_report(placed: bool, declared: Variant = "EPSG:5514") -> IpcEnvelope:
	var refs: Array = [] if placed else [{"key": "ifc.no_map_conversion", "message": "the file has no map conversion"}]
	return _res({
		"format_id": "ifc",
		"kind": "models",
		"declared_crs": declared if placed else null,
		"extent": [-746900.0, -1025200.0, -746500.0, -1025000.0] if placed else [-10.0, -5.0, 10.0, 5.0],
		"counts": {"products": 5, "IfcWall": 3, "IfcSlab": 2},
		"suggested_settings": {
			"horizontal_crs": declared if placed else null, "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": null, "point_classes": null, "display_resolution_m": null, "nodata": null, "layers": null,
			"insertion_point": null, "insertion_rotation_deg": 0.0,
		},
		"licence_hint": null,
		"warnings": refs.map(func(ref: Dictionary) -> String: return ref["message"]),
		"warning_refs": refs,
	})


func _ifc_backend(report: IpcEnvelope) -> FakeBackend:
	var backend := _backend()
	backend.reply("import.formats", [_formats_with_ifc()])
	backend.reply("import.inspect", [report])
	backend.reply("import.run", [_run_ok()])
	return backend


func test_a_georeferenced_model_states_its_crs_and_imports_with_no_insertion_fields() -> void:
	var backend := _ifc_backend(_ifc_report(true))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_IFC]))
	assert_bool(dialog.model_box().visible).is_true()
	assert_bool(dialog.insertion_row().visible).is_false()
	assert_bool(dialog.rotation_field().is_visible_in_tree()).is_false()
	assert_bool(dialog.model_crs_note().visible).is_true()
	assert_str(dialog.model_crs_note().text).is_equal("Placed by the file's map conversion, in EPSG:5514.")
	assert_bool(dialog.primary_button().disabled).is_false()
	await dialog.go_next()
	var sent := backend.params_of("import.run")[0] as Dictionary
	assert_str(String(sent["kind"])).is_equal("models")
	var settings: Dictionary = sent["settings"]
	assert_bool(settings.has("insertion_point")).append_failure_message("a placed model sends no insertion point").is_false()
	assert_bool(settings.has("insertion_rotation_deg")).is_false()
	assert_str(String(settings["horizontal_crs"])).is_equal("EPSG:5514")


func test_a_model_whose_map_conversion_has_no_epsg_code_asks_for_the_crs_above() -> void:
	var backend := _ifc_backend(_ifc_report(true, null))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_IFC]))
	assert_bool(dialog.insertion_row().visible).is_false()
	assert_str(dialog.model_crs_note().text).is_equal(
		"Placed by the file's map conversion, whose coordinate system is not an EPSG code: choose it above.")
	_assert_disabled_with_reason(dialog, "Choose a coordinate system for this data")


func test_a_local_model_keeps_import_disabled_until_its_insertion_point_is_given_and_imports_at_it() -> void:
	var backend := _ifc_backend(_ifc_report(false))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_IFC]))
	assert_bool(dialog.model_box().visible).is_true()
	assert_bool(dialog.insertion_row().visible).is_true()
	assert_bool(dialog.model_crs_note().visible).is_false()
	# The point is in the project's coordinate system: the dialog takes it as the import's CRS.
	assert_str(dialog.horizontal_picker().code()).is_equal("EPSG:5514")
	var fields := dialog.insertion_fields()
	assert_int(fields.size()).is_equal(3)
	for field: NumberField in fields:
		assert_str(field.text).is_empty()
	assert_float(dialog.rotation_field().value()).is_equal(0.0)
	_assert_disabled_with_reason(dialog, _INSERTION_REASON)
	_type(fields[0], "-746412.125")
	_assert_disabled_with_reason(dialog, _INSERTION_REASON)
	_type(fields[1], "-1025100.5")
	_assert_disabled_with_reason(dialog, _INSERTION_REASON)
	_type(fields[2], "x")
	_assert_disabled_with_reason(dialog, _INSERTION_REASON)
	_type(fields[2], "182.75")
	assert_bool(dialog.primary_button().disabled).is_false()
	_type(dialog.rotation_field(), "400")
	_assert_disabled_with_reason(dialog, "The rotation must be from -360 to 360°")
	_type(dialog.rotation_field(), "12.5")
	assert_bool(dialog.primary_button().disabled).is_false()
	await dialog.go_next()
	assert_int(backend.count("import.run")).is_equal(1)
	var settings: Dictionary = (backend.params_of("import.run")[0] as Dictionary)["settings"]
	var point: Array = settings["insertion_point"]
	assert_int(point.size()).is_equal(3)
	assert_float(float(point[0])).is_equal_approx(-746412.125, 1e-6)
	assert_float(float(point[1])).is_equal_approx(-1025100.5, 1e-6)
	assert_float(float(point[2])).is_equal_approx(182.75, 1e-6)
	assert_float(float(settings["insertion_rotation_deg"])).is_equal_approx(12.5, 1e-9)
	assert_str(String(settings["horizontal_crs"])).is_equal("EPSG:5514")


func test_clearing_a_coordinate_of_the_insertion_point_disables_import_again() -> void:
	var backend := _ifc_backend(_ifc_report(false))
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_IFC]))
	var fields := dialog.insertion_fields()
	_type(fields[0], "1.0")
	_type(fields[1], "2.0")
	_type(fields[2], "3.0")
	assert_bool(dialog.primary_button().disabled).is_false()
	_type(fields[1], "")
	_assert_disabled_with_reason(dialog, _INSERTION_REASON)
	assert_bool(dialog.settings_snapshot()["insertion_point"] == null).is_true()


func test_another_kind_hides_the_model_rows_and_sends_no_insertion() -> void:
	var report := _las_report("EPSG:5514")
	(report.result["suggested_settings"] as Dictionary).merge({"insertion_point": null, "insertion_rotation_deg": 0.0}, true)
	var backend := _backend()
	backend.reply("import.inspect", [report])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog)
	assert_bool(dialog.model_box().visible).is_false()
	assert_bool(dialog.primary_button().disabled).is_false()
	await dialog.go_next()
	var settings: Dictionary = (backend.params_of("import.run")[0] as Dictionary)["settings"]
	assert_bool(settings.has("insertion_point")).is_false()
	assert_bool(settings.has("insertion_rotation_deg")).is_false()


## T-259: the cadastral map's layers are named, not counted, and only the layers the report suggests are ticked; the run sends them.
func test_the_cadastral_map_offers_its_named_layers_with_the_suggested_ones_ticked() -> void:
	var backend := _backend()
	var formats := _online_formats()
	(formats.result["providers"] as Array).append({
		"provider_id": "cuzk-cadastre-wms",
		"title": "ČÚZK cadastral map (WMS)",
		"description": "The parcel boundaries, numbers and buildings, drawn over the imagery.",
		"kinds": ["imagery"],
		"licence": "CC BY 4.0",
		"attribution": "© ČÚZK",
		"notices": [],
		"default_query": {"clip": _DMR_CLIP.duplicate(true)},
	})
	backend.reply("import.formats", [formats])
	var report := _provider_report("wms-descriptor", "imagery", {"layer:parcel_boundaries": 1, "layer:parcel_numbers": 1, "layer:buildings": 1}, [])
	(report.result["suggested_settings"] as Dictionary)["layers"] = ["parcel_boundaries", "parcel_numbers"]
	backend.reply("import.inspect", [report])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	dialog.prepare(_one_alignment(0.0, 1000.0))
	dialog.choose_provider("cuzk-cadastre-wms")
	assert_str(dialog.kind()).is_equal("imagery")
	await dialog.go_next()
	await dialog.go_next()
	var checks := dialog.layer_checks()
	assert_int(checks.size()).is_equal(3)
	assert_array(checks.map(func(check: CheckBox) -> String: return check.text)).contains_exactly(["Parcel boundaries", "Parcel numbers", "Buildings"])
	assert_array(checks.map(func(check: CheckBox) -> bool: return check.button_pressed)).contains_exactly([true, true, false])
	checks[2].button_pressed = true
	checks[1].button_pressed = false
	await dialog.go_next()
	var run: Dictionary = backend.params_of("import.run")[0]
	assert_array(Array(run["settings"]["layers"])).contains_exactly(["parcel_boundaries", "buildings"])


## T-283: a drawing declares no coordinate system, so the form takes the project's; its preview's ticks are the layers the import reads.
func test_a_drawing_takes_the_projects_crs_and_its_previews_layers() -> void:
	var backend := _backend()
	var report: Dictionary = _las_report(null).result.duplicate(true)
	report["format_id"] = "dxf"
	report["kind"] = "basemap"
	backend.reply("import.inspect", [_res(report)])
	backend.reply("source.list", [_res({"sources": []})])
	backend.reply("dxf.preview", [_res({
		"extent": [0.0, 0.0, 10.0, 10.0], "origin": [5.0, 5.0], "lines": 0, "lines_drawn": 0, "distance_m": null,
		"layers": [{"name": "PLAN", "colour": [255, 0, 0], "entities": 2}, {"name": "NOTES", "colour": [0, 0, 255], "entities": 1}],
	})])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray(["/data/site.dxf"]))
	await _frames(4)
	assert_str(String((backend.params_of("dxf.preview")[0] as Dictionary)["horizontal_crs"])).is_equal("EPSG:5514")
	dialog.dxf_preview().tick_all(false)
	assert_str(dialog.reason_for_step(ImportDialog.STEP_SETTINGS)).is_equal("Keep at least one layer")
	dialog.dxf_preview().layer_checks()[0].button_pressed = true
	await dialog.go_next()
	var settings: Dictionary = (backend.params_of("import.run")[0] as Dictionary)["settings"]
	assert_str(String(settings["horizontal_crs"])).is_equal("EPSG:5514")
	assert_array(settings["layers"]).is_equal(["PLAN"])


## Waits until the window is fitted, at most `limit` frames.
func _fitted(dialog: ImportDialog, limit := 30) -> void:
	await _frames(1)
	while dialog.is_fitting() and limit > 0:
		limit -= 1
		await _frames(1)
	assert_bool(dialog.is_fitting()).append_failure_message("the window is still being fitted").is_false()


## Moves the pointer to the screen point `at`, then presses and releases the left button there, as the OS sends it.
func _click_at(at: Vector2) -> void:
	Input.warp_mouse(at)
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await _frames(1)
	for pressed: bool in [true, false]:
		var button := InputEventMouseButton.new()
		button.button_index = MOUSE_BUTTON_LEFT
		button.pressed = pressed
		button.position = at
		button.global_position = at
		Input.parse_input_event(button)
		await _frames(1)


## F449: the list of formats answers while the pointer is on its way to a control (a backend still warming up answers late). The
## window the user dragged aside keeps its place, so the click opens the list it was aimed at.
func test_a_late_formats_reply_leaves_the_window_where_the_user_put_it() -> void:
	get_window().size = Vector2i(1280, 720)
	var backend := _online_backend()
	var gate := Tick.new()
	backend.gates["import.formats"] = gate
	var dialog := _dialog(backend)
	dialog.screen_rect = Rect2i(0, 0, 1280, 720)
	dialog.open([])
	dialog.set_files(PackedStringArray([_FILE_LAS]))
	await _fitted(dialog)
	dialog.position = Vector2i(40, 60)
	var choice := dialog.import_as_choice()
	var aim := choice.get_screen_position() + choice.size / 2.0
	assert_int(dialog.provider_count()).is_equal(0)

	gate.fired.emit()
	await _fitted(dialog)
	assert_int(dialog.provider_count()).is_greater(0)
	assert_vector(dialog.position).is_equal(Vector2i(40, 60))
	await _click_at(aim)
	assert_bool(choice.get_popup().visible).append_failure_message("the Import as list did not open").is_true()
	choice.get_popup().hide()


## A fit that keeps the window's size keeps its place; one that changes the size, here for the list of online sources, puts the window
## back in the middle.
func test_a_fit_moves_the_window_only_when_its_size_changes() -> void:
	get_window().size = Vector2i(1280, 720)
	var backend := _online_backend()
	var gate := Tick.new()
	backend.gates["import.formats"] = gate
	var dialog := _dialog(backend)
	dialog.screen_rect = Rect2i(0, 0, 1280, 720)
	dialog.open([])
	await _fitted(dialog)
	var small := dialog.size
	dialog.position = Vector2i(40, 60)
	# The same files again: the page is refreshed and fitted, and nothing in it changed.
	dialog.set_files(PackedStringArray())
	assert_bool(dialog.is_fitting()).is_true()
	await _fitted(dialog)
	assert_vector(dialog.size).is_equal(small)
	assert_vector(dialog.position).is_equal(Vector2i(40, 60))

	dialog.show_online_sources()
	gate.fired.emit()
	await _fitted(dialog)
	assert_int(dialog.size.y).is_greater(small.y)
	_assert_inside_1280_by_720(dialog, "the online sources")


# --- T-319: a photogrammetric mesh's placement --------------------------------------------------------------------------------

const _FILE_MESH := "/tmp/coypu_test/yard.obj"


## The dialog at the Settings step for a mesh the backend places in `place`.
func _mesh_dialog(place: Dictionary, declared: Variant = null) -> Array:
	var backend := _backend()
	backend.reply("import.formats", [_res({"readers": [{"format_id": "obj-mesh", "kinds": ["reality_mesh"], "suffixes": [".obj"]}], "providers": []})])
	backend.reply("import.inspect", [_res({
		"format_id": "obj-mesh", "kind": "reality_mesh", "declared_crs": declared, "extent": null, "counts": {"triangles": 1200, "pictures": 2},
		"suggested_settings": {
			"horizontal_crs": declared, "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0, "clip": null, "point_classes": null,
			"display_resolution_m": null, "nodata": null, "layers": null, "insertion_point": null, "insertion_rotation_deg": 0.0, "up_axis": null,
		},
		"licence_hint": null, "warnings": [], "warning_refs": [], "place": place,
	})])
	backend.reply("import.run", [_run_ok()])
	var dialog := _dialog(backend)
	await _to_settings(dialog, PackedStringArray([_FILE_MESH]))
	return [backend, dialog]


func test_a_mesh_with_an_offset_file_says_where_it_goes_and_sends_no_insertion() -> void:
	var made := await _mesh_dialog({"how": "offset", "point": [-740000.5, -1040000.25, 210.0], "file": "yard.xyz"}, "EPSG:5514")
	var dialog: ImportDialog = made[1]
	assert_bool(dialog.model_box().visible).is_true()
	assert_bool(dialog.insertion_row().visible).is_false()
	assert_str(dialog.model_crs_note().text).is_equal(
		"Placed by the offset file \"yard.xyz\": the mesh's origin goes to E %s, N %s, height %s m in EPSG:5514." % [
			Fmt.number(-740000.5, 3), Fmt.number(-1040000.25, 3), Fmt.number(210.0, 3)])
	assert_bool(dialog.primary_button().disabled).is_false()
	await dialog.go_next()
	var sent := (made[0] as FakeBackend).params_of("import.run")[0] as Dictionary
	assert_str(String(sent["kind"])).is_equal("reality_mesh")
	assert_bool((sent["settings"] as Dictionary).has("insertion_point")).is_false()
	assert_bool((sent["settings"] as Dictionary).has("up_axis")).is_false()


func test_a_mesh_in_map_coordinates_says_where_its_middle_is_in_the_system_chosen() -> void:
	var made := await _mesh_dialog({"how": "own", "point": [-740020.0, -1040020.0, 201.5], "file": null})
	var dialog: ImportDialog = made[1]
	_assert_disabled_with_reason(dialog, "Choose a coordinate system for this data")
	assert_str(dialog.model_crs_note().text).contains("the coordinate system chosen above").contains(Fmt.number(-740020.0, 3))


func test_the_place_of_a_mesh_follows_the_unit_the_up_axis_and_the_system() -> void:
	var made := await _mesh_dialog({"how": "own", "point": [150000.0, 100000.0, 0.0], "file": null}, "EPSG:5514")
	var backend: FakeBackend = made[0]
	var dialog: ImportDialog = made[1]
	assert_bool(dialog.insertion_row().visible).is_false()
	var asked := backend.count("import.inspect")
	# a unit that makes it a local mesh: the insertion fields come, and Import waits for them
	backend.reply("import.inspect", [_res({"place": {"how": "insertion", "point": null, "file": null}})])
	dialog.unit_field().set_value(0.001)
	dialog.unit_field().value_edited.emit(0.001)
	var params: Dictionary = backend.params_of("import.inspect")[-1]
	assert_int(backend.count("import.inspect")).is_equal(asked + 1)
	assert_float(float((params["settings"] as Dictionary)["linear_unit_m"])).is_equal_approx(0.001, 1e-12)
	assert_bool(dialog.insertion_row().visible).is_true()
	_assert_disabled_with_reason(dialog, "Enter the insertion point: nothing in the files says where the mesh lies")
	backend.reply("import.inspect", [_res({"place": {"how": "insertion", "point": [-740000.0, -1040000.0, 200.0], "file": null}})])
	for index in 3:
		_type(dialog.insertion_fields()[index], ["740000", "1040000", "200"][index])
	assert_str(dialog.model_crs_note().text).is_equal("Placed by the insertion point: the mesh's origin goes to E %s, N %s, height %s m in EPSG:5514." % [
		Fmt.number(-740000.0, 3), Fmt.number(-1040000.0, 3), Fmt.number(200.0, 3)])
	assert_bool(dialog.primary_button().disabled).is_false()
	# another up axis: the point is worked out again; what was typed stays while the fields are hidden
	backend.reply("import.inspect", [_res({"place": {"how": "own", "point": [1.0, 2.0, 3.0], "file": null}})])
	dialog.up_axis_choice().select(2)
	dialog.up_axis_choice().item_selected.emit(2)
	assert_str(String((backend.params_of("import.inspect")[-1] as Dictionary)["settings"]["up_axis"])).is_equal("Y")
	assert_bool(dialog.insertion_row().visible).is_false()
	assert_str(dialog.model_crs_note().text).contains(Fmt.number(3.0, 3))
	backend.reply("import.inspect", [_res({"place": {"how": "insertion", "point": null, "file": null}})])
	dialog.up_axis_choice().select(0)
	dialog.up_axis_choice().item_selected.emit(0)
	assert_bool(dialog.insertion_row().visible).is_true()
	assert_float(dialog.insertion_fields()[1].value()).is_equal_approx(1040000.0, 1e-9)


func test_settings_that_cannot_place_a_mesh_block_the_import_with_the_reason() -> void:
	var made := await _mesh_dialog({"how": "offset", "point": [-740000.5, -1040000.25, 210.0], "file": "metadata.xml"}, "EPSG:5514")
	var dialog: ImportDialog = made[1]
	(made[0] as FakeBackend).reply("import.inspect", [_envelope("err", {"code": "E_BAD_PARAMS", "message": "choose the other system"}, {})])
	dialog.horizontal_picker().set_code("EPSG:32633")
	dialog.horizontal_picker().code_changed.emit("EPSG:32633")
	assert_bool(dialog.primary_button().disabled).is_true()
	assert_str(dialog.primary_button().tooltip_text).contains("choose the other system")
	assert_str(dialog.model_crs_note().text).contains("choose the other system")


func test_only_the_last_answer_about_the_place_is_taken() -> void:
	var made := await _mesh_dialog({"how": "own", "point": [1.0, 2.0, 3.0], "file": null}, "EPSG:5514")
	var backend: FakeBackend = made[0]
	var dialog: ImportDialog = made[1]
	var gate := Tick.new()
	backend.gates["import.inspect"] = gate
	backend.reply("import.inspect", [_res({"place": {"how": "own", "point": [7.0, 7.0, 7.0], "file": null}}),
		_res({"place": {"how": "own", "point": [8.0, 8.0, 8.0], "file": null}})])
	dialog.unit_field().value_edited.emit(2.0)
	_assert_disabled_with_reason(dialog, "Finding out where the mesh lies with these settings…")
	dialog.unit_field().value_edited.emit(3.0)
	gate.fired.emit()
	assert_str(dialog.model_crs_note().text).contains(Fmt.number(8.0, 3))
	assert_bool(dialog.primary_button().disabled).is_false()


func test_a_mesh_without_a_place_needs_an_insertion_point_and_takes_the_up_axis() -> void:
	var made := await _mesh_dialog({"how": "insertion", "point": null, "file": null})
	var dialog: ImportDialog = made[1]
	assert_str(dialog.horizontal_picker().code()).is_equal("EPSG:5514")
	_assert_disabled_with_reason(dialog, "Enter the insertion point: nothing in the files says where the mesh lies")
	var fields := dialog.insertion_fields()
	for index in 3:
		_type(fields[index], ["-740000.0", "-1040000.0", "200.125"][index])
	dialog.up_axis_choice().select(2)
	dialog.up_axis_choice().item_selected.emit(2)
	assert_bool(dialog.primary_button().disabled).is_false()
	await dialog.go_next()
	var settings: Dictionary = ((made[0] as FakeBackend).params_of("import.run")[0] as Dictionary)["settings"]
	assert_float(float((settings["insertion_point"] as Array)[2])).is_equal_approx(200.125, 1e-9)
	assert_str(String(settings["up_axis"])).is_equal("Y")
