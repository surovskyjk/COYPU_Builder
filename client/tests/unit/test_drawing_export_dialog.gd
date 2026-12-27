extends GdUnitTestSuite
## The Export drawings dialog (T-221 A, contract 6) against a stub backend: the path is checked before anything is sent (absolute, not
## `res://` or `user://`), one `drawing.export` job per format in turn with the format's extension, overwrite only when ticked, the SVG
## note for several sheets, the job's progress, Cancel sending `job.cancel` and starting no other format, a refusal shown in the dialog,
## and the folder opened through its seam.

const _ABSOLUTE := "/projects/drawings/plan.pdf"

var _sent: Array[Dictionary] = []
var _replies: Dictionary = {}
var _gate_open := true
var _opened: Array[String] = []


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_opened.clear()
	_gate_open = true


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if method == "job.cancel":
		_gate_open = true
		return _envelope("res", {"cancelled": true})
	if method == "drawing.export":
		var waited := false
		while not _gate_open:
			waited = true
			await get_tree().process_frame
		if waited:
			return _envelope("err", {}, {"code": "E_CANCELLED", "message": "cancelled"})
		if _replies.has(String(params["format"])):
			return _replies[String(params["format"])]
		return _envelope("res", {"files": [params["path"]], "sheets": 2, "unplaced": 0, "issues": []})
	return _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "no reply for %s" % method})


func _dialog(selection := PackedStringArray(["s-1", "s-2"])) -> DrawingExportDialog:
	var dialog := DrawingExportDialog.new()
	dialog.requester = _stub
	var counter := [0]
	dialog.job_ids = func() -> String:
		counter[0] += 1
		return "job-%d" % counter[0]
	dialog.folder_opener = func(folder: String) -> void: _opened.append(folder)
	add_child(dialog)
	auto_free(dialog)
	dialog.prepare(selection, "set-1", "Kralupy")
	dialog.path_field().text = _ABSOLUTE
	return dialog


func _exports() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == "drawing.export":
			found.append(entry["params"])
	return found


func test_a_relative_path_is_refused_before_anything_is_sent() -> void:
	var form := {"path": "drawings/plan.pdf", "formats": ["pdf"], "scope": "selection", "sheet_ids": PackedStringArray(["s-1"])}
	assert_bool(bool(DrawingExportDialog.build_params(form)["ok"])).is_false()
	for path: String in ["", "plan.pdf", "res://plan.pdf", "user://plan.pdf"]:
		form["path"] = path
		assert_bool(bool(DrawingExportDialog.build_params(form)["ok"])).append_failure_message(path).is_false()
	var dialog := _dialog()
	dialog.path_field().text = "drawings/plan.pdf"
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(bool(outcome["ok"])).is_false()
	assert_str(dialog.error_text()).is_not_empty()
	assert_int(_sent.size()).is_equal(0)


func test_each_format_is_one_job_in_turn_with_its_own_extension_and_an_absolute_path() -> void:
	var dialog := _dialog()
	dialog.format_check("dxf").button_pressed = true
	dialog.format_check("svg").button_pressed = true
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(bool(outcome["ok"])).is_true()
	var exports := _exports()
	assert_int(exports.size()).is_equal(3)
	var formats: Array[String] = []
	for params in exports:
		formats.append(String(params["format"]))
		assert_bool(String(params["path"]).is_absolute_path()).is_true()
		assert_str(String(params["path"]).get_extension()).is_equal(String(params["format"]))
		assert_bool(bool(params["overwrite"])).is_false()
		assert_array(params["sheet_ids"]).is_equal(["s-1", "s-2"])
		assert_bool(params.has("sheet_set_id")).is_false()
	assert_array(formats).is_equal(["pdf", "dxf", "svg"] as Array[String])
	assert_array([exports[0]["job_id"], exports[1]["job_id"], exports[2]["job_id"]]).is_equal(["job-1", "job-2", "job-3"])
	assert_int(dialog.files_list().item_count).is_equal(3)
	assert_bool(dialog.open_folder_button().visible).is_true()


func test_the_whole_set_and_overwrite_go_as_ticked() -> void:
	var dialog := _dialog()
	dialog.scope_choice().select(1)
	dialog.overwrite_check().button_pressed = true
	await dialog.run_export()
	var params: Dictionary = _exports()[0]
	assert_str(String(params["sheet_set_id"])).is_equal("set-1")
	assert_bool(params.has("sheet_ids")).is_false()
	assert_bool(bool(params["overwrite"])).is_true()


func test_no_selection_offers_the_set_only_and_no_format_is_refused() -> void:
	var dialog := _dialog(PackedStringArray())
	assert_bool(dialog.scope_choice().is_item_disabled(0)).is_true()
	assert_str(String(dialog.scope_choice().get_item_metadata(dialog.scope_choice().selected))).is_equal(DrawingExportDialog.SCOPE_SET)
	dialog.format_check("pdf").button_pressed = false
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(bool(outcome["ok"])).is_false()
	assert_int(_sent.size()).is_equal(0)


func test_the_note_names_the_files_and_the_svg_files_per_sheet() -> void:
	var note := DrawingExportDialog.files_note(_ABSOLUTE, ["pdf", "svg"], 3)
	assert_str(note).contains("plan.pdf")
	assert_str(note).contains("plan.svg")
	assert_str(note).contains("plan-1.svg")
	assert_str(DrawingExportDialog.files_note(_ABSOLUTE, ["svg"], 1)).not_contains("plan-1.svg")
	assert_str(DrawingExportDialog.path_for("/a/b/plan.pdf", "dxf")).is_equal("/a/b/plan.dxf")
	assert_str(DrawingExportDialog.path_for("/a/b/plan", "svg")).is_equal("/a/b/plan.svg")


func test_a_png_goes_at_the_chosen_resolution_and_writes_a_file_per_sheet() -> void:
	var dialog := _dialog()
	assert_bool(dialog.resolution_choice().disabled).is_true()
	dialog.format_check("png").button_pressed = true
	assert_bool(dialog.resolution_choice().disabled).is_false()
	dialog.resolution_choice().select(DrawingExportDialog.RESOLUTIONS.find(600))
	assert_str(dialog.note_text()).contains("plan-1.png")
	await dialog.run_export()
	var exports := _exports()
	assert_int(exports.size()).is_equal(2)
	assert_bool(exports[0].has("dpi")).is_false()
	assert_str(String(exports[1]["format"])).is_equal("png")
	assert_int(int(exports[1]["dpi"])).is_equal(600)
	var plain := DrawingExportDialog.build_params({"path": _ABSOLUTE, "formats": ["png"], "scope": "set", "sheet_set_id": "set-1"})
	assert_int(int(plain["jobs"][0]["dpi"])).is_equal(300)


func test_progress_follows_the_running_job_only() -> void:
	var dialog := _dialog()
	_gate_open = false
	dialog.run_export()
	await get_tree().process_frame
	assert_str(dialog.job_id()).is_equal("job-1")
	dialog._on_job_progress("job-other", {"done": 9, "total": 10})
	assert_str(dialog.progress_text()).not_contains(Fmt.count(9, true))
	dialog._on_job_progress("job-1", {"done": 2, "total": 5})
	assert_str(dialog.progress_text()).contains(Fmt.count(2, true))
	assert_str(dialog.progress_text()).contains(Fmt.count(5, true))
	assert_bool(dialog.cancel_job_button().visible).is_true()
	assert_bool(Backend.job_progress.is_connected(dialog._on_job_progress)).is_true()
	await dialog.cancel_running()
	for i in 5:
		await get_tree().process_frame


func test_cancel_sends_job_cancel_for_the_running_job_and_starts_no_other_format() -> void:
	var dialog := _dialog()
	dialog.format_check("svg").button_pressed = true
	_gate_open = false
	var finished: Array[Dictionary] = []
	var run := func() -> void: finished.append(await dialog.run_export())
	run.call()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(dialog.is_busy()).is_true()
	await dialog.cancel_running()
	for i in 10:
		await get_tree().process_frame
		if not finished.is_empty():
			break
	assert_int(finished.size()).is_equal(1)
	assert_bool(bool(finished[0]["cancelled"])).is_true()
	var cancels: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == "job.cancel":
			cancels.append(entry["params"])
	assert_int(cancels.size()).is_equal(1)
	assert_str(String(cancels[0]["job_id"])).is_equal("job-1")
	assert_int(_exports().size()).is_equal(1)
	assert_str(dialog.error_text()).is_not_empty()
	assert_bool(dialog.is_busy()).is_false()


func test_a_refusal_is_shown_in_the_dialog_and_the_formats_left_are_not_started() -> void:
	var dialog := _dialog()
	dialog.format_check("dxf").button_pressed = true
	var error := {"code": "E_BAD_PARAMS", "key": "drawing.exists", "args": {"path": _ABSOLUTE}, "message": "the file exists"}
	_replies["pdf"] = _envelope("err", {}, error)
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(bool(outcome["ok"])).is_false()
	assert_bool(bool(outcome["cancelled"])).is_false()
	assert_str(dialog.error_text()).is_equal(Messages.of_error(error))
	assert_int(_exports().size()).is_equal(1)


## T-291 (F315): the issues of the sheets are listed after the export, one row a sentence with its sheets, a sheet written in two formats
## once; choosing a sheet's row names the sheet.
func test_the_issues_of_the_sheets_are_listed_and_a_click_names_the_sheet() -> void:
	var dialog := _dialog()
	dialog.sheet_names = {"s-1": "1 · Plan", "s-2": "2 · Profile"}
	dialog.format_check("dxf").button_pressed = true
	var issue := {"key": "drawing.no_such_key", "message": "a table does not fit", "args": {}}
	var other := {"key": "drawing.no_such_key_2", "message": "a scale does not fit", "args": {}, "sheet_id": "s-2"}
	var issues := [issue.merged({"sheet_id": "s-1"}), issue.merged({"sheet_id": "s-2"}), other]
	for format: String in ["pdf", "dxf"]:
		_replies[format] = _envelope("res", {"files": [_ABSOLUTE], "sheets": 2, "unplaced": 0, "issues": issues})
	var chosen: Array[String] = []
	dialog.sheet_chosen.connect(func(sheet_id: String) -> void: chosen.append(sheet_id))
	await dialog.run_export()
	assert_int(_exports().size()).is_equal(2)
	var rows := dialog.issues_list().get_root().get_children()
	assert_int(rows.size()).is_equal(2)
	assert_str(rows[0].get_text(ExportIssues.COLUMN_MESSAGE)).is_equal("a table does not fit")
	assert_str(rows[0].get_text(ExportIssues.COLUMN_COUNT)).is_equal(Fmt.count(2, true))
	assert_int(rows[0].get_child_count()).is_equal(2)
	assert_str(rows[1].get_text(ExportIssues.COLUMN_ENTITY)).is_equal("2 · Profile")
	rows[0].get_child(0).select(ExportIssues.COLUMN_MESSAGE)
	assert_array(chosen).is_equal(["s-1"] as Array[String])
	dialog.prepare(PackedStringArray(["s-1"]), "set-1", "Kralupy")
	assert_bool(dialog.issues_list().visible).is_false()


func test_open_folder_goes_through_the_seam_with_the_files_folder() -> void:
	var dialog := _dialog()
	await dialog.run_export()
	dialog.open_folder_button().pressed.emit()
	assert_array(_opened).is_equal([_ABSOLUTE.get_base_dir()] as Array[String])
