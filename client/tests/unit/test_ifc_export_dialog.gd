extends GdUnitTestSuite
## The Export IFC dialog (T-227, contract 3 and acceptance 6) against a stubbed backend: the path is checked before anything is
## sent, the form's defaults, the overwrite question, the result with its unmapped kinds and its findings by layer, the copy of a
## GlobalId, the job's progress, a refusal shown in the dialog, and Cancel sending `job.cancel` for the running job.

const _ABSOLUTE := "/projects/plan.ifc"
const _GID := "2tQ$kq9Xn0lPZ8Hc3fJb1a"

var _sent: Array[Dictionary] = []
var _replies: Dictionary = {}
var _gate_open := true
var _received_commands: Array[StringName] = []


func before_test() -> void:
	_sent.clear()
	_replies.clear()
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
	if method == "ifc.export":
		while not _gate_open:
			await get_tree().process_frame
	if _replies.has(method):
		var reply: Variant = _replies[method]
		if reply is Array:
			return (reply as Array).pop_front()
		return reply
	return _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "no reply for %s" % method})


func _dialog() -> IfcExportDialog:
	var dialog := IfcExportDialog.new()
	dialog.requester = _stub
	var counter := [0]
	dialog.job_ids = func() -> String:
		counter[0] += 1
		return "job-%d" % counter[0]
	dialog.overwrite_decider = func(_path: String) -> bool: return false
	add_child(dialog)
	auto_free(dialog)
	var variants: Array[Dictionary] = [
		{"id": "v-1", "name": "Base", "preferred": false},
		{"id": "v-2", "name": "Upgrade", "preferred": true},
	]
	dialog.prepare(variants)
	return dialog


func _methods() -> Array[String]:
	var found: Array[String] = []
	for entry in _sent:
		found.append(String(entry["method"]))
	return found


func _export_result() -> Dictionary:
	return {
		"path": _ABSOLUTE, "bytes": 1000, "products": 1234,
		"unmapped": [{"kind": "lamp", "count": 3}, {"kind": "bench", "count": 1}],
		"deferred": [], "warning_refs": [], "started_revision": 7,
		"issues": [
			{"key": "ifc.unmapped", "args": {"count": 3, "kind": "lamp"}, "message": "3 lamp entities have no IFC mapping and are not exported",
				"count": 3, "objects": [{"kind": "object", "id": "o-1", "name": "Lamp 1"}, {"kind": "object", "id": "o-2", "name": ""}]},
			{"key": "ifc.unmapped", "args": {"count": 1, "kind": "bench"}, "message": "1 bench entities have no IFC mapping and are not exported",
				"count": 1, "objects": [{"kind": "object", "id": "o-3", "name": "Bench"}]},
		],
	}


func _validation() -> Dictionary:
	return {
		"path": _ABSOLUTE,
		"findings": [
			{"layer": 1, "key": "ifc.schema_rule", "args": {"rule": "WR1"}, "message": "rule WR1 of IfcWall fails", "global_id": _GID},
			{"layer": 2, "key": "ifc.no_container", "args": {}, "message": "element has no spatial container", "global_id": "0ABCDEFGHIJKLMNOPQRSTU"},
			{"layer": 2, "key": "ifc.no_representation", "args": {}, "message": "element has no body", "global_id": null},
			{"layer": 3, "key": "ifc.alignment_mismatch", "args": {}, "message": "alignment does not read back", "global_id": "1ABCDEFGHIJKLMNOPQRSTU"},
		],
		"counts": {"1": 1, "2": 2, "3": 1},
	}


# --- the form, checked before anything is sent ---------------------------------------------------------------

func test_build_params_refuses_a_relative_and_a_non_ifc_path() -> void:
	for path: String in ["", "plan.ifc", "projects/plan.ifc", "./plan.ifc", "user://plan.ifc", "res://plan.ifc"]:
		var built := IfcExportDialog.build_params({"path": path})
		assert_bool(built["ok"]).append_failure_message(path).is_false()
		assert_str(String(built["error"])).append_failure_message(path).is_not_empty()
	for path: String in ["/projects/plan.txt", "/projects/plan", "/projects/plan.ifczip"]:
		assert_bool(IfcExportDialog.build_params({"path": path})["ok"]).append_failure_message(path).is_false()
	var built := IfcExportDialog.build_params({"path": _ABSOLUTE, "variant": "v-2", "terrain": true, "buffer_m": 80.0, "sleepers": "instances"})
	assert_bool(built["ok"]).is_true()
	assert_dict(built["params"]).is_equal({
		"path": _ABSOLUTE, "variant": "v-2", "overwrite": false,
		"options": {"terrain": true, "terrain_buffer_m": 80.0, "sleepers": "instances"},
	})


func test_a_picked_path_gets_the_ifc_extension_once() -> void:
	assert_str(IfcExportDialog.with_extension("/projects/plan")).is_equal("/projects/plan.ifc")
	assert_str(IfcExportDialog.with_extension("/projects/plan.IFC")).is_equal("/projects/plan.IFC")
	assert_str(IfcExportDialog.with_extension("/projects/plan.ifc")).is_equal("/projects/plan.ifc")


func test_a_terrain_buffer_outside_its_range_is_refused_only_with_the_terrain_on() -> void:
	assert_bool(IfcExportDialog.build_params({"path": _ABSOLUTE, "terrain": true, "buffer_m": 0.0})["ok"]).is_false()
	assert_bool(IfcExportDialog.build_params({"path": _ABSOLUTE, "terrain": true, "buffer_m": 6000.0})["ok"]).is_false()
	var off := IfcExportDialog.build_params({"path": _ABSOLUTE, "terrain": false, "buffer_m": 0.0})
	assert_bool(off["ok"]).is_true()
	assert_bool((off["params"]["options"] as Dictionary).has("terrain_buffer_m")).is_false()


func test_a_relative_path_is_refused_in_the_dialog_and_nothing_is_sent() -> void:
	var dialog := _dialog()
	dialog.path_field().text = "plan.ifc"
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(outcome["ok"]).is_false()
	assert_array(_sent).is_empty()
	assert_str(dialog.error_text()).is_equal(TranslationServer.translate("Enter the full path of the file, including its folder."))
	dialog.path_field().text = "/projects/plan.txt"
	await dialog.run_export()
	assert_array(_sent).is_empty()
	assert_str(dialog.error_text()).is_equal(TranslationServer.translate("The file name must end in .ifc."))


func test_the_defaults_are_the_preferred_variant_no_terrain_no_sleepers_and_validation_on() -> void:
	var dialog := _dialog()
	var form := dialog.collect_form()
	assert_str(String(form["variant"])).is_equal("v-2")
	assert_bool(form["terrain"]).is_false()
	assert_str(String(form["sleepers"])).is_equal(IfcExportDialog.SLEEPERS_NONE)
	assert_bool(dialog.validate_check().button_pressed).is_true()
	assert_bool(dialog.buffer_field().editable).is_false()
	dialog.terrain_check().button_pressed = true
	assert_bool(dialog.buffer_field().editable).is_true()


# --- the run and its result ------------------------------------------------------------------------------------

func test_an_export_then_its_validation_show_the_unmapped_kinds_and_the_findings_by_layer() -> void:
	var dialog := _dialog()
	dialog.path_field().text = _ABSOLUTE
	_replies["ifc.export"] = _envelope("res", _export_result())
	_replies["ifc.validate"] = _envelope("res", _validation())
	var summaries: Array[String] = []
	dialog.exported.connect(func(_result: Dictionary, summary: String) -> void: summaries.append(summary))
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(outcome["ok"]).is_true()
	assert_array(_methods()).is_equal(["ifc.export", "ifc.validate"])
	var sent: Dictionary = _sent[0]["params"]
	assert_str(String(sent["path"])).is_equal(_ABSOLUTE)
	assert_str(String(sent["variant"])).is_equal("v-2")
	assert_bool(sent["overwrite"]).is_false()
	assert_str(String(sent["job_id"])).is_equal("job-1")
	assert_dict(_sent[1]["params"]).is_equal({"path": _ABSOLUTE, "job_id": "job-2"})
	assert_bool(dialog.unmapped_label().visible).is_false()
	var issues := dialog.issues_list().get_root().get_children()
	assert_int(issues.size()).is_equal(2)
	assert_str(issues[0].get_text(ExportIssues.COLUMN_MESSAGE)).contains("lamp")
	assert_str(issues[0].get_text(ExportIssues.COLUMN_COUNT)).is_equal(Fmt.count(3, true))
	assert_str(issues[1].get_text(ExportIssues.COLUMN_ENTITY)).is_equal("Bench")
	assert_str(dialog.result_text()).contains(Fmt.count(1234, true))
	var root := dialog.findings_tree().get_root()
	var headings := root.get_children()
	assert_int(headings.size()).is_equal(3)
	assert_str(headings[0].get_text(0)).is_equal(IfcExportDialog.layer_heading(1, 1))
	assert_str(headings[1].get_text(0)).is_equal(IfcExportDialog.layer_heading(2, 2))
	assert_str(headings[2].get_text(0)).is_equal(IfcExportDialog.layer_heading(3, 1))
	assert_int(headings[1].get_child_count()).is_equal(2)
	var first := headings[0].get_child(0)
	assert_str(first.get_text(0)).is_equal(IfcExportDialog.finding_text(_validation()["findings"][0]))
	assert_str(first.get_text(1)).is_equal(_GID)
	assert_int(first.get_button_count(1)).is_equal(1)
	assert_str(dialog.copy_global_id(first)).is_equal(_GID)
	assert_str(headings[1].get_child(1).get_text(1)).is_empty()
	assert_str(dialog.copy_global_id(headings[1].get_child(1))).is_empty()
	assert_array(summaries).has_size(1)
	assert_str(summaries[0]).contains(TranslationServer.translate("%s findings") % Fmt.count(4, true))


func test_a_clean_export_says_every_kind_is_mapped_and_the_file_is_valid() -> void:
	var dialog := _dialog()
	dialog.path_field().text = _ABSOLUTE
	var result := _export_result()
	result["unmapped"] = []
	result["issues"] = []
	_replies["ifc.export"] = _envelope("res", result)
	_replies["ifc.validate"] = _envelope("res", {"path": _ABSOLUTE, "findings": [], "counts": {}})
	await dialog.run_export()
	assert_bool(dialog.unmapped_label().visible).is_true()
	assert_str(dialog.unmapped_label().text).is_equal(TranslationServer.translate("Every kind is mapped."))
	assert_bool(dialog.issues_list().visible).is_false()
	var children := dialog.findings_tree().get_root().get_children()
	assert_str(children[children.size() - 1].get_text(0)).is_equal(TranslationServer.translate("No findings: the file is valid."))


## T-265 and T-291: the export's info notes (the drawings left out, the tiny segments merged) are rows of the issues, each by its key.
func test_the_export_notes_are_issues_with_their_counts() -> void:
	var dialog := _dialog()
	dialog.path_field().text = _ABSOLUTE
	var result := _export_result()
	result["unmapped"] = []
	result["issues"] = [
		{"key": "ifc.drawings_skipped", "count": 35, "args": {"count": 35}, "message": "35 sheets and sheet sets are not written: drawings are exported as PDF and DXF"},
		{"key": "ifc.merged_segments", "count": 1, "args": {"count": 1}, "message": "1 alignment segments shorter than 1 mm are merged into their neighbours, so the alignments read back"},
	]
	_replies["ifc.export"] = _envelope("res", result)
	_replies["ifc.validate"] = _envelope("res", {"path": _ABSOLUTE, "findings": [], "counts": {}})
	await dialog.run_export()
	assert_bool(dialog.issues_list().visible).is_true()
	var rows := dialog.issues_list().get_root().get_children()
	assert_int(rows.size()).is_equal(2)
	assert_str(rows[0].get_text(ExportIssues.COLUMN_MESSAGE)).contains("drawings are exported as PDF and DXF")
	assert_str(rows[0].get_text(ExportIssues.COLUMN_COUNT)).is_equal(Fmt.count(35, true))
	assert_str(rows[1].get_text(ExportIssues.COLUMN_MESSAGE)).contains("shorter than 1 mm")
	assert_bool(dialog.unmapped_label().visible).is_true()


func test_without_validation_only_the_export_is_sent() -> void:
	var dialog := _dialog()
	dialog.path_field().text = _ABSOLUTE
	dialog.validate_check().button_pressed = false
	_replies["ifc.export"] = _envelope("res", _export_result())
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(outcome["ok"]).is_true()
	assert_array(_methods()).is_equal(["ifc.export"])
	assert_str(dialog.findings_tree().get_root().get_child(0).get_text(0)).is_equal(TranslationServer.translate("Not validated."))


func test_a_refusal_is_shown_in_the_dialog_by_its_key_and_the_dialog_stays_open() -> void:
	var dialog := _dialog()
	dialog.popup_centered()
	dialog.path_field().text = _ABSOLUTE
	var error := {"code": "E_BAD_PARAMS", "key": "ifc.path_in_project", "args": {"path": _ABSOLUTE}, "message": "the file is inside the project folder"}
	_replies["ifc.export"] = _envelope("err", {}, error)
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(outcome["ok"]).is_false()
	assert_bool(outcome["cancelled"]).is_false()
	assert_str(dialog.error_text()).is_equal(Messages.of_error(error))
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.is_busy()).is_false()
	assert_bool(dialog.get_ok_button().disabled).is_false()
	dialog.hide()


func test_an_existing_file_is_replaced_only_after_a_yes() -> void:
	var existing := ProjectSettings.globalize_path("user://t227_existing.ifc")
	var file := FileAccess.open(existing, FileAccess.WRITE)
	file.store_string("ISO-10303-21;\n")
	file.close()
	var dialog := _dialog()
	dialog.path_field().text = existing
	var asked: Array[String] = []
	dialog.overwrite_decider = func(path: String) -> bool:
		asked.append(path)
		return false
	var kept: Dictionary = await dialog.run_export()
	assert_bool(kept["cancelled"]).is_true()
	assert_array(asked).is_equal([existing])
	assert_array(_sent).is_empty()
	dialog.overwrite_decider = func(_path: String) -> bool: return true
	dialog.validate_check().button_pressed = false
	_replies["ifc.export"] = _envelope("res", _export_result())
	await dialog.run_export()
	assert_bool(_sent[0]["params"]["overwrite"]).is_true()
	DirAccess.remove_absolute(existing)


func test_the_backends_overwrite_refusal_asks_once_and_resends_with_overwrite() -> void:
	var dialog := _dialog()
	dialog.path_field().text = _ABSOLUTE
	dialog.validate_check().button_pressed = false
	var asked := [0]
	dialog.overwrite_decider = func(_path: String) -> bool:
		asked[0] += 1
		return true
	_replies["ifc.export"] = [
		_envelope("err", {}, {"code": "E_BAD_PARAMS", "key": IfcExportDialog.OVERWRITE_KEY, "args": {}, "message": "exists"}),
		_envelope("res", _export_result()),
	]
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(outcome["ok"]).is_true()
	assert_int(asked[0]).is_equal(1)
	assert_array(_methods()).is_equal(["ifc.export", "ifc.export"])
	assert_bool(_sent[0]["params"]["overwrite"]).is_false()
	assert_bool(_sent[1]["params"]["overwrite"]).is_true()


func test_cancel_sends_job_cancel_for_the_running_export() -> void:
	var dialog := _dialog()
	dialog.path_field().text = _ABSOLUTE
	_gate_open = false
	_replies["ifc.export"] = _envelope("err", {}, {"code": IfcExportDialog.CANCELLED_CODE, "message": "cancelled"})
	_replies["job.cancel"] = _envelope("res", {"cancelled": true})
	var outcomes: Array[Dictionary] = []
	var run := func() -> void: outcomes.append(await dialog.run_export())
	run.call()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(dialog.is_busy()).is_true()
	assert_bool(dialog.cancel_job_button().visible).is_true()
	Backend.job_progress.emit(dialog.job_id(), {"done": 40, "total": 120})
	assert_str(dialog.progress_text()).contains(Fmt.count(40, true))
	Backend.job_progress.emit("another-job", {"done": 1, "total": 2})
	assert_str(dialog.progress_text()).contains(Fmt.count(40, true))
	dialog.cancel_job_button().pressed.emit()
	await get_tree().process_frame
	var cancels := _sent.filter(func(entry: Dictionary) -> bool: return entry["method"] == "job.cancel")
	assert_array(cancels).has_size(1)
	assert_dict(cancels[0]["params"]).is_equal({"job_id": String(_sent[0]["params"]["job_id"])})
	_gate_open = true
	await await_millis(100)
	assert_array(outcomes).has_size(1)
	assert_bool(outcomes[0]["cancelled"]).is_true()
	assert_str(dialog.error_text()).is_equal(TranslationServer.translate("Cancelled: nothing was written."))
	assert_bool(dialog.is_busy()).is_false()
	assert_bool(_methods().has("ifc.validate")).is_false()


func test_a_cancelled_validation_says_the_file_was_written() -> void:
	var dialog := _dialog()
	dialog.path_field().text = _ABSOLUTE
	_replies["ifc.export"] = _envelope("res", _export_result())
	_replies["ifc.validate"] = _envelope("err", {}, {"code": IfcExportDialog.CANCELLED_CODE, "message": "cancelled"})
	var outcome: Dictionary = await dialog.run_export()
	assert_bool(outcome["cancelled"]).is_true()
	assert_str(dialog.error_text()).is_equal(TranslationServer.translate("Cancelled: the file was written but not validated."))
	assert_str(dialog.result_text()).contains(Fmt.count(1234, true))


func test_findings_of_an_unknown_layer_go_with_layer_2_and_the_texts_fall_back_to_english() -> void:
	var grouped := IfcExportDialog.findings_by_layer({"findings": [{"layer": 9, "key": "", "message": "odd"}, {"layer": 1}]})
	assert_int((grouped[1] as Array).size()).is_equal(1)
	assert_int((grouped[2] as Array).size()).is_equal(1)
	assert_int((grouped[3] as Array).size()).is_equal(0)
	assert_str(IfcExportDialog.finding_text({"key": "no.such.key", "args": null, "message": "plain English"})).is_equal("plain English")


# --- the IFC group of the Model tab -------------------------------------------------------------------------------

## The ribbon has no File menu: the IFC group on the Model tab, whose systems moved to the Equip tab (T-289; here the real group, as the Systems
## addon adds it), is one IFC button whose menu holds Export IFC…, Export glTF… (T-291) and Import IFC alignments… (F-1 of T-227: two labelled buttons took the tab past
## 1280 px). The button reads "IFC ▾" in both presets, with the menu mark of the Mode and Systems menus. The tab fits at 1280 and 1920 px in both presets, the Sandbox one with at least
## 150 px to spare, and each menu entry opens its own flow.
func test_the_ifc_group_closes_the_model_tab_and_the_tab_fits_at_1280_and_1920_px() -> void:
	var window_size := get_window().size
	for window_px: float in [1280.0, 1920.0]:
		get_window().size = Vector2i(int(window_px), 720)
		var host := Control.new()
		host.set_anchors_preset(Control.PRESET_TOP_LEFT)
		host.size = Vector2(window_px, 720.0)
		add_child(host)
		auto_free(host)
		var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
		host.add_child(shell)
		await get_tree().process_frame
		var ribbon := shell.ribbon()
		ribbon.add_group(Ribbon.SYSTEMS_GROUP, Ribbon.TAB_EQUIP, SystemsGroup.new())
		await get_tree().process_frame
		assert_array(ribbon.groups_of(Ribbon.TAB_MODEL)).is_equal([Ribbon.LIBRARY_GROUP, Ribbon.SNAP_GROUP, Ribbon.IFC_GROUP])
		var group := ribbon.find_child("IfcGroup", true, false) as Control
		assert_object(group).is_not_null()
		var menu_button := ribbon.button(Ribbon.CMD_IFC_MENU)
		assert_str(String(ribbon.tab_of(Ribbon.CMD_IFC_MENU))).is_equal(String(Ribbon.TAB_MODEL))
		assert_object(menu_button.get_parent().get_parent()).is_same(group)
		assert_object(menu_button.icon).is_not_null()
		assert_str(menu_button.tooltip_text).is_not_empty()
		for id: StringName in [Ribbon.CMD_IFC_EXPORT, Ribbon.CMD_GLTF_EXPORT, Ribbon.CMD_IFC_IMPORT_ALIGNMENTS]:
			assert_object(ribbon.button(id)).append_failure_message("%s is a menu entry, not a button" % id).is_null()
		for preset: StringName in [&"engineering", &"sandbox"]:
			shell.apply_preset(preset)
			ribbon.set_active_tab(Ribbon.TAB_MODEL)
			await get_tree().process_frame
			await get_tree().process_frame
			var width := ribbon.get_combined_minimum_size().x
			var limit := window_px - 24.0 if preset == &"engineering" else window_px
			var widths := PackedStringArray()
			for child: Node in group.get_parent().get_children():
				if child is Control and (child as Control).visible:
					widths.append("%s %.0f" % [child.name, (child as Control).get_combined_minimum_size().x])
			print("T-227 ribbon tab model in %s at %d px: %.1f px (limit %.1f, spare %.1f): %s" % [preset, int(window_px), width, limit,
				limit - width, ", ".join(widths)])
			assert_float(width).append_failure_message("%s at %d px" % [preset, int(window_px)]).is_less_equal(limit)
			if preset == &"sandbox" and window_px == 1280.0:
				assert_float(limit - width).append_failure_message("the sandbox Model tab keeps %.1f px" % (limit - width)).is_greater_equal(150.0)
			assert_str(menu_button.text).append_failure_message(String(preset)).is_equal("IFC" + Ribbon.MENU_MARK)
			assert_bool(menu_button.is_visible_in_tree()).append_failure_message(String(preset)).is_true()
			assert_float(menu_button.get_global_rect().end.x).is_less_equal(window_px)
		# The button opens the menu under it; each entry opens its own flow.
		_received_commands.clear()
		ribbon.command_invoked.connect(_on_command_spy)
		menu_button.pressed.emit()
		await get_tree().process_frame
		ribbon.command_invoked.disconnect(_on_command_spy)
		assert_array(_received_commands).is_equal([Ribbon.CMD_IFC_MENU])
		var menu := shell.ifc_menu()
		assert_bool(menu.visible).is_true()
		assert_int(menu.item_count).is_equal(4)
		assert_str(menu.get_item_text(menu.get_item_index(UiShell.IFC_MENU_SETTING_OUT))).is_equal("Setting-out table…")
		assert_str(menu.get_item_text(menu.get_item_index(UiShell.IFC_MENU_GLTF))).is_equal("Export glTF…")
		assert_str(menu.get_item_text(menu.get_item_index(UiShell.IFC_MENU_EXPORT))).is_equal("Export IFC…")
		assert_str(menu.get_item_text(menu.get_item_index(UiShell.IFC_MENU_IMPORT))).is_equal("Import IFC alignments…")
		assert_float(float(menu.position.y)).is_greater_equal(menu_button.get_global_rect().end.y - 1.0)
		menu.hide()
		shell.ifc_alignment_import().path_picker = func() -> String: return ""
		menu.id_pressed.emit(UiShell.IFC_MENU_EXPORT)
		assert_bool(shell.ifc_export_dialog().visible).is_true()
		shell.ifc_export_dialog().hide()
		menu.id_pressed.emit(UiShell.IFC_MENU_GLTF)
		assert_bool(shell.gltf_export_dialog().visible).is_true()
		shell.gltf_export_dialog().hide()
		menu.id_pressed.emit(UiShell.IFC_MENU_SETTING_OUT)
		assert_bool(shell.setting_out_dialog().visible).is_true()
		shell.setting_out_dialog().hide()
		menu.id_pressed.emit(UiShell.IFC_MENU_IMPORT)
		await get_tree().process_frame
		assert_bool(shell.ifc_alignment_import().is_busy()).is_false()
		shell.apply_preset(&"engineering")
	get_window().size = window_size



func _on_command_spy(id: StringName) -> void:
	_received_commands.append(id)
