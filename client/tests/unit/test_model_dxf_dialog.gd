extends GdUnitTestSuite
## The Model as DXF dialog (T-283, contract 3) against a stub backend: the path and the layers are checked before anything is sent, the
## layer map and a station range go as the form holds them, the reply is shown by layer with what was left out, a refusal is shown, and
## Cancel sends `job.cancel`.

const _PATH := "/projects/model/kralupy"
const _LAYERS := [
	{"key": "alignment", "name": "Axis", "colour": "#ff0000", "on": true},
	{"key": "rail", "name": "Rails", "colour": "#808080", "on": true},
	{"key": "terrain", "name": "Ground", "colour": "#00ff00", "on": false},
]

var _sent: Array[Dictionary] = []
var _reply: IpcEnvelope
var _gate_open := true


func before_test() -> void:
	_sent.clear()
	_gate_open = true
	_reply = _envelope("res", {
		"path": _PATH + ".dxf", "bytes": 10, "entities": 7,
		"written": [{"key": "alignment", "name": "Axis", "entities": 7}],
		"left_out": [{"key": "no.such.key", "message": "it has no geometry", "name": "Bridge 1", "count": 2, "args": {}}],
	})


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"export.model_dxf_layers":
			return _envelope("res", {"layers": _LAYERS})
		"job.cancel":
			_gate_open = true
			return _envelope("res", {"cancelled": true})
	var held := not _gate_open
	while not _gate_open:
		await get_tree().process_frame
	return _envelope("err", {}, {"code": "E_CANCELLED", "message": "cancelled"}) if held else _reply


func _dialog() -> ModelDxfDialog:
	var dialog := ModelDxfDialog.new()
	dialog.requester = _stub
	dialog.job_ids = func() -> String: return "job-1"
	add_child(dialog)
	auto_free(dialog)
	await dialog.prepare([{
		"alignment_id": "d-1", "name": "Main track", "mode": "heavy_rail", "design": true, "station_start": 100.0, "station_end": 900.0, "length": 800.0,
	}] as Array[Dictionary])
	dialog.path_field().text = _PATH
	return dialog


func _exports() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == "export.model_dxf":
			found.append(entry["params"])
	return found


func test_a_bad_path_and_an_empty_layer_choice_send_nothing() -> void:
	var dialog := await _dialog()
	for path: String in ["", "model.dxf", "res://model.dxf"]:
		dialog.path_field().text = path
		assert_bool(bool((await dialog.run_export())["ok"])).append_failure_message(path).is_false()
		assert_str(dialog.error_text()).is_not_empty()
	dialog.path_field().text = _PATH
	for key in dialog.layer_keys():
		(dialog.layer_row(key)["on"] as CheckBox).button_pressed = false
	assert_bool(bool((await dialog.run_export())["ok"])).is_false()
	assert_int(_exports().size()).is_equal(0)


func test_the_layer_map_goes_as_the_form_holds_it() -> void:
	var dialog := await _dialog()
	assert_array(Array(dialog.layer_keys())).is_equal(["alignment", "rail", "terrain"])
	(dialog.layer_row("alignment")["name"] as LineEdit).text = "My axis"
	(dialog.layer_row("rail")["on"] as CheckBox).button_pressed = false
	dialog.dimension_choice().select(1)
	dialog.overwrite_check().button_pressed = true
	assert_bool(bool((await dialog.run_export())["ok"])).is_true()
	var params: Dictionary = _exports()[0]
	assert_str(String(params["path"])).is_equal(_PATH + ".dxf")
	assert_str(String(params["dimension"])).is_equal("3d")
	assert_bool(bool(params["overwrite"])).is_true()
	assert_bool(params.has("alignment_id")).is_false()
	assert_str(String(params["job_id"])).is_equal("job-1")
	assert_array(params["layers"]).is_equal([
		{"key": "alignment", "name": "My axis", "on": true, "colour": "#ff0000"},
		{"key": "rail", "name": "Rails", "on": false, "colour": "#808080"},
		{"key": "terrain", "name": "Ground", "on": false, "colour": "#00ff00"},
	])


func test_a_station_range_needs_a_design_and_starts_at_its_own_ends() -> void:
	var dialog := await _dialog()
	assert_bool(dialog.range_fields()[0].get_parent().visible).is_false()
	dialog.alignment_choice().select(1)
	dialog.alignment_choice().item_selected.emit(1)
	assert_float(dialog.range_fields()[0].value()).is_equal_approx(100.0, 1e-6)
	assert_float(dialog.range_fields()[1].value()).is_equal_approx(900.0, 1e-6)
	dialog.range_check().button_pressed = true
	dialog.range_fields()[0].set_value(950.0)
	assert_bool(bool((await dialog.run_export())["ok"])).is_false()
	dialog.range_fields()[0].set_value(250.0)
	assert_bool(bool((await dialog.run_export())["ok"])).is_true()
	var params: Dictionary = _exports()[0]
	assert_str(String(params["alignment_id"])).is_equal("d-1")
	assert_float(float(params["station_from"])).is_equal_approx(250.0, 1e-6)
	assert_float(float(params["station_to"])).is_equal_approx(900.0, 1e-6)


func test_the_report_names_what_was_written_and_what_was_not() -> void:
	var dialog := await _dialog()
	await dialog.run_export()
	assert_str(dialog.report_text()).contains("7 entities written to kralupy.dxf")
	assert_str(dialog.report_text()).contains("Alignments (Axis): 7")
	assert_str(dialog.report_text()).not_contains("no geometry")
	# T-291: what was not written is a row of the issues, with its entity.
	var rows := dialog.issues_list().get_root().get_children()
	assert_int(rows.size()).is_equal(1)
	assert_str(rows[0].get_text(ExportIssues.COLUMN_MESSAGE)).is_equal("it has no geometry")
	assert_str(rows[0].get_text(ExportIssues.COLUMN_COUNT)).is_equal(Fmt.count(2, true))
	assert_str(rows[0].get_child(0).get_text(ExportIssues.COLUMN_ENTITY)).is_equal("Bridge 1")


func test_a_refusal_is_shown_and_a_cancel_sends_the_job() -> void:
	var dialog := await _dialog()
	_reply = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "The file exists."})
	assert_bool(bool((await dialog.run_export())["ok"])).is_false()
	assert_str(dialog.error_text()).is_equal("The file exists.")
	_gate_open = false
	dialog.run_export()
	await get_tree().process_frame
	assert_bool(dialog.is_busy()).is_true()
	await dialog.cancel_running()
	for frame in 5:
		await get_tree().process_frame
	assert_bool(dialog.is_busy()).is_false()
	assert_str(String(_sent[-1]["method"])).is_equal("job.cancel")
	assert_str(String((_sent[-1]["params"] as Dictionary)["job_id"])).is_equal("job-1")
