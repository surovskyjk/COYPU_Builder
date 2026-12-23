extends GdUnitTestSuite
## The Export glTF dialog and the list of an export's issues (T-291, items 2 and 3) against a stubbed backend: the form is checked before
## anything is sent, the range of one alignment, the layers and the terrain, the job's progress and its Cancel, a refusal shown in the
## dialog, and the issues with their entities, which a click selects.

const _ABSOLUTE := "/projects/model.glb"

var _sent: Array[Dictionary] = []
var _reply: IpcEnvelope
var _gate_open := true


func before_test() -> void:
	_sent.clear()
	_gate_open = true
	_reply = _envelope("res", {"path": _ABSOLUTE, "triangles": 1200, "skipped": [], "issues": _issues()})
	Session.selection().clear()


func after_test() -> void:
	Session.selection().clear()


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
		_reply = _envelope("err", {}, {"code": GltfExportDialog.CANCELLED_CODE, "message": "cancelled"})
		_gate_open = true
		return _envelope("res", {"cancelled": true})
	while not _gate_open:
		await get_tree().process_frame
	return _reply


func _issues() -> Array:
	var masts := []
	for index in 7:
		masts.append({"kind": "object", "id": "o-%d" % index, "name": "Mast %d" % index})
	return [
		{"key": "t291.outside", "message": "what lies outside the range is not written", "args": {}, "count": 9, "objects": masts},
		{"key": "t291.cables", "message": "cables are not written", "args": {}, "count": 1, "objects": [{"kind": "cable_route", "id": "c-1", "name": ""}]},
		{"key": "t291.terrain", "message": "the project has no terrain", "args": {}, "count": 1, "objects": []},
	]


func _dialog() -> GltfExportDialog:
	var dialog := GltfExportDialog.new()
	dialog.requester = _stub
	dialog.job_ids = func() -> String: return "job-1"
	add_child(dialog)
	auto_free(dialog)
	var variants: Array[Dictionary] = [
		{"id": "v-1", "name": "Base", "preferred": true},
		{"id": "v-2", "name": "Upgrade", "preferred": false},
	]
	var alignments: Array[Dictionary] = [
		{"alignment_id": "i-1", "name": "Imported", "design": false, "station_start": 0.0, "station_end": 10.0},
		{"alignment_id": "d-1", "name": "Main line", "design": true, "station_start": 100.0, "station_end": 900.0},
	]
	dialog.prepare(variants, "v-2", alignments)
	dialog.path_field().text = _ABSOLUTE
	return dialog


func _choose(choice: OptionButton, index: int) -> void:
	choice.select(index)
	choice.item_selected.emit(index)


# --- the form ---

func test_the_defaults_are_the_variant_shown_whole_with_every_layer_but_the_terrain() -> void:
	var dialog := _dialog()
	await dialog.run_export()
	assert_str(String(_sent[0]["method"])).is_equal("gltf.export")
	assert_dict(_sent[0]["params"]).is_equal({
		"path": _ABSOLUTE, "variant": "v-2", "terrain": false, "overwrite": false, "job_id": "job-1",
		"layers": ["tracks", "junctions", "corridors", "structures", "objects", "systems", "context"],
	})
	assert_bool(dialog.stretch_row().visible).is_false()


func test_a_stretch_of_an_alignment_starts_at_its_own_ends_and_goes_as_the_extent() -> void:
	var dialog := _dialog()
	assert_int(dialog.range_choice().item_count).is_equal(2)  # the whole variant and the one design; an import is not one
	_choose(dialog.range_choice(), 1)
	assert_bool(dialog.stretch_row().visible).is_true()
	var fields := dialog.stretch_fields()
	assert_float(fields[0].value()).is_equal(100.0)
	assert_float(fields[1].value()).is_equal(900.0)
	fields[0].set_value(250.0)
	fields[2].set_value(40.0)
	dialog.layer_check("terrain").button_pressed = true
	dialog.overwrite_check().button_pressed = true
	await dialog.run_export()
	var params: Dictionary = _sent[0]["params"]
	assert_dict(params["extent"]).is_equal({"along": {"alignment_id": "d-1", "station_from": 250.0, "station_to": 900.0, "margin_m": 40.0}})
	assert_bool(params["terrain"]).is_true()
	assert_array(params["layers"]).contains(["terrain"])
	assert_bool(params["overwrite"]).is_true()


func test_another_variant_is_exported_whole_because_its_alignments_are_not_loaded() -> void:
	var dialog := _dialog()
	_choose(dialog.range_choice(), 1)
	_choose(dialog.variant_choice(), 0)
	assert_int(dialog.range_choice().item_count).is_equal(1)
	assert_bool(dialog.stretch_row().visible).is_false()
	await dialog.run_export()
	assert_str(String(_sent[0]["params"]["variant"])).is_equal("v-1")
	assert_bool((_sent[0]["params"] as Dictionary).has("extent")).is_false()


func test_a_bad_form_is_refused_with_its_reason_and_nothing_is_sent() -> void:
	var good := {"path": _ABSOLUTE, "layers": ["tracks"], "alignment_id": "d-1", "station_from": 1.0, "station_to": 2.0, "margin_m": 0.0}
	assert_bool(GltfExportDialog.build_params(good)["ok"]).is_true()
	var cases := {
		"path": ["", "model.glb", "user://model.glb", "/projects/model.gltf"],
		"layers": [[]],
		"station_from": [NAN, 2.0, 3.0],
		"station_to": [NAN],
		"margin_m": [NAN, -1.0, 6000.0],
	}
	for key: String in cases:
		for value: Variant in cases[key]:
			var built := GltfExportDialog.build_params(good.merged({key: value}, true))
			assert_bool(built["ok"]).append_failure_message("%s = %s" % [key, value]).is_false()
			assert_str(String(built["error"])).is_not_empty()
	var dialog := _dialog()
	dialog.path_field().text = "model.glb"
	await dialog.run_export()
	assert_array(_sent).is_empty()
	assert_str(dialog.error_text()).is_not_empty()


# --- the job ---

func test_progress_follows_the_job_and_cancel_stops_it() -> void:
	var dialog := _dialog()
	_gate_open = false
	var outcomes: Array[Dictionary] = []
	var run := func() -> void: outcomes.append(await dialog.run_export())
	run.call()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(dialog.is_busy()).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	Backend.job_progress.emit("job-1", {"stage": "write", "done": 0, "total": 1})
	assert_str(dialog.progress_text()).is_equal(TranslationServer.translate("Writing the file…"))
	Backend.job_progress.emit("another-job", {"stage": "collect", "done": 0, "total": 1})
	assert_str(dialog.progress_text()).is_equal(TranslationServer.translate("Writing the file…"))
	dialog.cancel_job_button().pressed.emit()
	await await_millis(100)
	assert_dict(_sent[1]).is_equal({"method": "job.cancel", "params": {"job_id": "job-1"}})
	assert_array(outcomes).has_size(1)
	assert_bool(outcomes[0]["cancelled"]).is_true()
	assert_str(dialog.error_text()).is_equal(TranslationServer.translate("Cancelled: no file was written."))
	assert_bool(dialog.is_busy()).is_false()
	assert_bool(dialog.issues_list().visible).is_false()


func test_a_refusal_is_shown_and_the_dialog_can_run_again() -> void:
	var dialog := _dialog()
	var error := {"code": "E_BAD_PARAMS", "key": "gltf.overwrite_refused", "args": {"path": _ABSOLUTE}, "message": "the file exists"}
	_reply = _envelope("err", {}, error)
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(outcome["ok"]).is_false()
	assert_str(dialog.error_text()).is_equal(Messages.of_error(error))
	assert_bool(dialog.get_ok_button().disabled).is_false()


# --- the issues ---

func test_the_issues_show_their_counts_and_entities_and_a_click_selects_one() -> void:
	var dialog := _dialog()
	var summaries: Array[String] = []
	dialog.exported.connect(func(_result: Dictionary, summary: String) -> void: summaries.append(summary))
	await dialog.run_export()
	assert_int(summaries.size()).is_equal(1)
	assert_str(dialog.summary_text()).contains(Fmt.count(1200, true))
	var rows := dialog.issues_list().get_root().get_children()
	assert_int(rows.size()).is_equal(3)
	assert_str(rows[0].get_text(ExportIssues.COLUMN_MESSAGE)).is_equal("what lies outside the range is not written")
	assert_str(rows[0].get_text(ExportIssues.COLUMN_COUNT)).is_equal(Fmt.count(9, true))
	assert_bool(rows[0].collapsed).is_true()
	var masts := rows[0].get_children()
	assert_int(masts.size()).is_equal(8)  # the seven it names and the row that says two more
	assert_str(masts[7].get_text(ExportIssues.COLUMN_ENTITY)).contains(Fmt.count(2, true))
	masts[3].select(ExportIssues.COLUMN_MESSAGE)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_OBJECT))
	assert_str(Session.selection().id()).is_equal("o-3")
	# One entity stands on the issue's own row; one with no name is called by what it is.
	assert_str(rows[1].get_text(ExportIssues.COLUMN_ENTITY)).is_equal(TranslationServer.translate("Unnamed cable"))
	rows[1].select(ExportIssues.COLUMN_MESSAGE)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CABLE))
	assert_str(Session.selection().id()).is_equal("c-1")
	# An issue of nothing in the design selects nothing.
	rows[2].select(ExportIssues.COLUMN_MESSAGE)
	assert_str(Session.selection().id()).is_equal("c-1")


func test_a_whole_export_says_nothing_was_left_out() -> void:
	var dialog := _dialog()
	_reply = _envelope("res", {"path": _ABSOLUTE, "triangles": 1, "issues": []})
	await dialog.run_export()
	assert_bool(dialog.issues_list().visible).is_false()
	assert_str(dialog.summary_text()).contains(TranslationServer.translate("Nothing was left out."))


func test_every_design_kind_of_an_issue_has_its_selection() -> void:
	var kinds := {
		"alignment_design": SelectionState.KIND_ALIGNMENT, "object": SelectionState.KIND_OBJECT, "junction": SelectionState.KIND_JUNCTION,
		"structure": SelectionState.KIND_STRUCTURE, "cable": SelectionState.KIND_CABLE, "cable_route": SelectionState.KIND_CABLE,
		"place_label": SelectionState.KIND_LABEL, "sheet": SelectionState.KIND_NONE,
	}
	for kind: String in kinds:
		assert_str(String(ExportIssues.selection_kind(kind))).append_failure_message(kind).is_equal(String(kinds[kind]))
