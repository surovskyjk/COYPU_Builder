extends GdUnitTestSuite
## Quantities against the real backend (T-214 A, acceptance criteria 1 to 4; T-214 B, criteria 5 to 7). The Kralupy LandXML is imported
## into a new project, its longest alignment is derived into a design, 50 catenary masts are placed on it as one array, the example WBS
## template is applied and the example price list is active. A [QuantitiesEditor] without the shell computes and shows them; the backend
## and its answers are real. Part B's tests run last, in order: the WBS, the station ranges, the export, and the comparison with a new
## variant that holds a turnout. `after()` shuts the backend down and drops the Session's caches (F189).

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _MAST := "catenary_mast_h"
const _MAST_CODE := "item.catenary_mast_h.count"
const _MASTS := 50
const _SPACING_M := 20.0
const _WAIT_SEC := 60.0
const _STALE_BUDGET_MS := 200.0
const _STALE_EDITS := 10
const _KEYS: Array[String] = ["wbs:1", "track"]
const _TURNOUT := "heavy_rail_turnout_r300_1in9"
const _TURNOUT_STATION := 5000.0

var _design_id := ""
var _masts: Array[String] = []
var _list := ""
var _editor: QuantitiesEditor
var _station_range := Vector2.ZERO


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	if (await Backend.request("project.new", {})).type != "res":
		return
	var root := ProjectSettings.globalize_path("res://")
	var imported := await Backend.request("import.landxml", {"path": root.path_join(_XML_RELATIVE_PATH).simplify_path()})
	if imported.type != "res":
		return
	var alignment_id := ""
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest and not bool(entry.get("design", false)):
			longest = float(entry.get("length", 0.0))
			alignment_id = String(entry.get("alignment_id", ""))
	var derived := await Backend.request("design.derive", {"alignment_id": alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return
	var design := String(derived.result.get("design_id", ""))
	var table := await Backend.request("alignment.frame_table", {"alignment_id": design, "spacing_m": 5.0})
	var stations: PackedFloat32Array = table.blobs.get("station", PackedFloat32Array())
	if stations.size() < 4:
		return
	_station_range = Vector2(float(stations[0]), float(stations[stations.size() - 1]))
	var s_from := ceilf(float(stations[0]) / 10.0) * 10.0 + 500.0
	var spec := {"kind": "array", "alignment": design, "s_from": s_from, "s_to": s_from + _SPACING_M * float(_MASTS - 1), "spacing": _SPACING_M,
		"offset_y": 3.5}
	if (await Backend.request("generator.create", {"kind": "array", "ref": _MAST, "spec": spec})).type != "res":
		return
	for item: Variant in (await Backend.request("object.list", {})).result.get("objects", []):
		_masts.append(String(item.get("id", "")))
	if (await Backend.request("wbs.apply_template", {"builtin": QuantitiesSession.EXAMPLE_WBS})).type != "res":
		return
	var lists := await Backend.request("pricelist.list", {})
	var builtin: Array = lists.result.get("builtin", [])
	if builtin.is_empty():
		return
	_list = String((builtin[0] as Dictionary).get("hash", ""))
	if (await Backend.request("pricelist.set_active", {"hash": _list})).type != "res":
		return
	_design_id = design
	print("T-214 A live: design %s, %d masts from %.1f m, %.1f m long" % [design.left(8), _masts.size(), s_from, longest])


func after() -> void:
	Backend.shutdown()
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.clear_base_point()
	Session.selection().clear()
	Session._drop_project_caches()


func before_test() -> void:
	_editor = QuantitiesEditor.new()
	add_child(_editor)
	_editor.setup(null, null, null)
	_editor.set_component_source(func(entity_id: String) -> Dictionary:
		return {"kind": SelectionState.KIND_OBJECT, "name": "Mast %d" % (_masts.find(entity_id) + 1), "position": null} \
			if _masts.has(entity_id) else {})


func after_test() -> void:
	_editor.queue_free()
	Session.selection().clear()
	await get_tree().process_frame


func _ready_or_skip() -> bool:
	assert_str(_design_id).append_failure_message("the Kralupy project with its masts, WBS and price list was not built").is_not_empty()
	assert_int(_masts.size()).is_equal(_MASTS)
	return not _design_id.is_empty() and _masts.size() == _MASTS


func _until(condition: Callable) -> bool:
	var deadline := Time.get_ticks_msec() + int(_WAIT_SEC * 1000.0)
	while not bool(condition.call()) and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return bool(condition.call())


## Coroutine. Computes through the editor, as the Compute button does, and returns the reply.
func _compute() -> IpcEnvelope:
	var envelope := await _editor.compute()
	assert_object(envelope).is_not_null()
	if envelope != null:
		assert_str(envelope.type).append_failure_message("quantities.compute: %s" % str(envelope.error)).is_equal("res")
	return envelope


## The Total row's quantity text of each code.
func _total_texts() -> Dictionary:
	var texts := {}
	var total := _editor.panel().total_row()
	if total == null:
		return texts
	for row: TreeItem in total.get_children():
		texts[String(row.get_metadata(QuantitiesPanel.COL_CODE)["code"])] = row.get_text(QuantitiesPanel.COL_QUANTITY)
	return texts


## Acceptance criteria 1 and 2: Compute shows its progress on the button and fills the table; every number shown is the backend's value
## through Fmt; grouped by WBS then track, the Total row is the same as ungrouped.
func test_compute_shows_progress_fills_the_table_and_a_grouping_keeps_the_total() -> void:
	if not _ready_or_skip():
		return
	var texts: Array[String] = []
	_editor.session().compute_changed.connect(func() -> void: texts.append(_editor.group().compute_button().text))
	await _compute()
	print("T-214 A compute button: %s" % ", ".join(texts))
	assert_str(texts[0]).starts_with("Cancel")
	assert_str(texts[-1]).is_equal("Compute quantities")
	assert_bool(await _until(func() -> bool: return _editor.session().has_result() and not _editor.session().is_stale())).is_true()
	var ungrouped := _total_texts()
	assert_bool(ungrouped.has(_MAST_CODE)).is_true()
	assert_str(String(ungrouped[_MAST_CODE])).is_equal(Fmt.number(float(_MASTS), 0))
	assert_bool(ungrouped.has("track.length")).is_true()
	var flat_total: Array = _editor.session().result().get("total", [])
	await _editor.session().set_grouping(PackedStringArray(_KEYS))
	var answer := _editor.session().result()
	assert_array(answer.get("keys", [])).is_equal(_KEYS)
	assert_int((answer.get("groups", []) as Array).size()).is_greater(1)
	assert_dict(_total_texts()).is_equal(ungrouped)
	for index in flat_total.size():
		var flat: Dictionary = flat_total[index]
		var grouped: Dictionary = (answer["total"] as Array)[index]
		assert_str(String(grouped["code"])).is_equal(String(flat["code"]))
		assert_float(float(grouped["value"])).is_equal_approx(float(flat["value"]), 1e-9 * maxf(1.0, absf(float(flat["value"]))))
	# Every group's code row shows the backend's float through Fmt with its unit's decimals.
	var rows := 0
	for group: Dictionary in answer["groups"]:
		for item: Dictionary in group["sums"]:
			var row := _editor.panel().find_row(PackedStringArray(group["labels"]), String(item["code"]))
			assert_object(row).is_not_null()
			if row != null:
				assert_str(row.get_text(QuantitiesPanel.COL_QUANTITY)).is_equal(
					Fmt.number(float(item["value"]), QuantitiesSession.decimals_of(String(item["dimension"]))))
				rows += 1
	print("T-214 A live table: %d groups, %d code rows, %d codes in total" % [(answer["groups"] as Array).size(), rows, flat_total.size()])
	assert_int(rows).is_greater(2)


## Acceptance criterion 2: an edit to a VPI shows the stale marker within 200 ms of its reply, and Compute clears it. The edit is made
## ten times: each undo but the last brings the computed quantities back, and the marker goes.
func test_an_edit_to_a_vpi_shows_the_stale_marker_within_200_ms_and_compute_clears_it() -> void:
	if not _ready_or_skip():
		return
	await _compute()
	await _editor.session().refresh()
	assert_bool(_editor.group().stale_marker().visible).is_false()
	var design := await Backend.request("design.get", {"design_id": _design_id})
	var vpis: Array = design.result.get("vpis", [])
	assert_int(vpis.size()).is_greater_equal(3)
	var edit := {"kind": "move_vpi", "index": 1, "station": float(vpis[1]["station"]), "height": float(vpis[1]["height"]) + 0.5}
	var shown: Array[float] = []
	for attempt in _STALE_EDITS:
		if attempt > 0:
			assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
			assert_bool(await _until(func() -> bool: return not _editor.group().stale_marker().visible)).is_true()
		var edited := await Backend.request("design.edit", {"design_id": _design_id, "edit": edit})
		var replied := Time.get_ticks_usec()
		assert_str(edited.type).append_failure_message("design.edit: %s" % str(edited.error)).is_equal("res")
		assert_bool(await _until(func() -> bool: return _editor.group().stale_marker().visible)).is_true()
		shown.append(float(Time.get_ticks_usec() - replied) / 1000.0)
	TimingBudget.assert_within_budget(self, shown, _STALE_BUDGET_MS, "the stale marker after the edit's reply")
	assert_bool(_editor.panel().stale_label().visible).is_true()
	await _compute()
	assert_bool(await _until(func() -> bool: return not _editor.group().stale_marker().visible)).is_true()
	assert_bool(_editor.session().is_stale()).is_false()


## Acceptance criterion 3: with the example list active, the estimate tab's total and each line's amount are `estimate.get`'s text exactly,
## and the Unpriced count is the backend's.
func test_the_estimate_total_and_the_unpriced_count_are_the_backend_s() -> void:
	if not _ready_or_skip():
		return
	await _compute()
	await _editor.session().set_grouping(PackedStringArray(_KEYS))
	assert_bool(await _until(func() -> bool: return not _editor.session().estimate().is_empty())).is_true()
	var direct := await Backend.request("estimate.get", {"group_by": _KEYS})
	assert_str(direct.type).append_failure_message("estimate.get: %s" % str(direct.error)).is_equal("res")
	var panel := _editor.panel()
	var total := panel.estimate_row("total")
	assert_object(total).is_not_null()
	assert_str(total.get_text(QuantitiesPanel.COL_AMOUNT)).is_equal(String(direct.result["total"]))
	assert_str(panel.total_row().get_text(QuantitiesPanel.COL_AMOUNT)).is_equal(String(direct.result["priced_total"]))
	# The example list leaves only the side slopes' and the ditches' surfaces unpriced, which need a corridor on terrain; this project
	# has none, so the backend's count is 0 here and the unit test covers a count above it.
	var unpriced: Array = direct.result.get("unpriced", [])
	var title := "Estimate" if unpriced.is_empty() else "Estimate · %s unpriced" % Fmt.count(unpriced.size())
	assert_str(panel.tabs().get_tab_title(QuantitiesPanel.TAB_ESTIMATE)).is_equal(title)
	var heading := panel.estimate_row("unpriced")
	assert_int(heading.get_child_count() if heading != null else 0).is_equal(unpriced.size())
	var lines: Array = direct.result.get("lines", [])
	assert_int(lines.size()).is_greater(0)
	for line: Dictionary in lines:
		var row := panel.estimate_row("line", String(line["code"]))
		assert_object(row).append_failure_message(String(line["code"])).is_not_null()
		if row != null:
			var amounts := lines.filter(func(other: Dictionary) -> bool: return other["code"] == line["code"]).map(
				func(other: Dictionary) -> String: return String(other["amount"]))
			assert_array(amounts).contains([row.get_text(QuantitiesPanel.COL_AMOUNT)])
	print("T-214 A estimate: total %s %s, %d lines, %d unpriced codes" % [direct.result["total"], direct.result["currency"],
		(direct.result["lines"] as Array).size(), unpriced.size()])


## Acceptance criterion 4: selecting the masts' count row selects all 50 masts of the array, asking for the records once; selecting one
## mast highlights that row.
func test_the_masts_row_selects_all_50_masts_and_one_mast_highlights_the_row() -> void:
	if not _ready_or_skip():
		return
	await _compute()
	await _editor.session().set_grouping(PackedStringArray(_KEYS))
	_editor.show_panel(true)
	var panel := _editor.panel()
	var labels := PackedStringArray()
	for group: Dictionary in _editor.session().result().get("groups", []):
		for item: Dictionary in group["sums"]:
			if String(item["code"]) == _MAST_CODE:
				labels = PackedStringArray(group["labels"])
	assert_array(Array(labels)).append_failure_message("no group holds the masts").is_not_empty()
	var reads := _editor.session().record_reads()
	assert_bool(panel.select_row(labels, _MAST_CODE)).is_true()
	assert_bool(await _until(func() -> bool: return _editor.selected_entities().size() == _MASTS)).is_true()
	var selected := Array(_editor.selected_entities())
	selected.sort()
	var expected := _masts.duplicate()
	expected.sort()
	assert_array(selected).is_equal(expected)
	assert_bool(_masts.has(Session.selection().id())).is_true()
	assert_int(_editor.session().record_reads()).is_equal(reads + 1)
	Session.selection().select(SelectionState.KIND_OBJECT, _masts[7])
	assert_bool(await _until(func() -> bool: return not panel.highlighted_items().is_empty())).is_true()
	var codes: Array = []
	for item: TreeItem in panel.highlighted_items():
		codes.append(String(item.get_metadata(QuantitiesPanel.COL_CODE)["code"]))
	assert_array(codes).contains([_MAST_CODE])
	assert_object(panel.find_row(labels, _MAST_CODE).get_custom_bg_color(QuantitiesPanel.COL_CODE)).is_equal(QuantitiesPanel.HIGHLIGHT_COLOUR)
	assert_array(Array(_editor.session().group_by())).is_equal(_KEYS)
	assert_int(_editor.session().record_reads()).is_equal(reads + 1)


# --- Part B ---------------------------------------------------------------------------------------------------------

## Acceptance criterion 5: a node created in the WBS editor and the first mast assigned to it, then both undone, restore `wbs.list` and
## the mast's effective code; the Inspector's row shows the backend's reason, `rule <n>` before and `explicit` while assigned.
func test_b_a_new_node_assigned_and_undone_restores_the_list_and_the_reason() -> void:
	if not _ready_or_skip():
		return
	var mast := _masts[0]
	var listed := await Backend.request("wbs.list", {})
	var effective := await Backend.request("wbs.effective", {"ids": [mast]})
	assert_str(effective.type).append_failure_message(str(effective.error)).is_equal("res")
	var before: Dictionary = (effective.result["items"] as Array)[0]
	assert_str(String(before["why"])).starts_with("rule ")
	var row := WbsInspectorSection.new()
	add_child(row)
	auto_free(row)
	_editor.set("_wbs_section", row)
	await _editor.read_wbs_row(mast)
	assert_str(row.why()).is_equal(String(before["why"]))
	assert_str(row.code_label().text).is_equal(String(before["code"]))
	var dialog := _editor.wbs_editor()
	await dialog.open()
	assert_int(dialog.codes().size()).is_equal((listed.result["nodes"] as Array).size())
	dialog.begin(WbsEditor.MODE_ADD)
	var code := dialog.code_field().text
	dialog.name_field().text = "Live test node"
	var made := await dialog.apply_form()
	assert_str(made.type).append_failure_message(str(made.error)).is_equal("res")
	_editor.set("_entities", PackedStringArray([mast]))
	var assigned := await dialog.assign_selection()
	assert_str(assigned.type).append_failure_message(str(assigned.error)).is_equal("res")
	assert_int(int(assigned.result["changed"])).is_equal(1)
	await _editor.read_wbs_row(mast)
	assert_str(row.why()).is_equal("explicit")
	assert_str(row.code_label().text).is_equal(code)
	print("T-214 B live WBS: the mast went from %s (%s) to %s (explicit)" % [before["code"], before["why"], code])
	assert_str((await dialog.undo()).type).is_equal("res")
	assert_str((await dialog.undo()).type).is_equal("res")
	var after_list := await Backend.request("wbs.list", {})
	assert_array(after_list.result["nodes"]).is_equal(listed.result["nodes"])
	var after_effective := await Backend.request("wbs.effective", {"ids": [mast]})
	assert_dict((after_effective.result["items"] as Array)[0]).is_equal(before)
	await _editor.read_wbs_row(mast)
	assert_str(row.why()).is_equal(String(before["why"]))
	dialog.hide()
	_editor.set("_wbs_section", null)


## Acceptance criterion 6, the ranges: two breakpoints split the design's track length into three rows, whose backend sums equal the
## unsplit total; the panel shows the three under the code.
func test_b_two_breakpoints_split_the_track_into_three_rows_that_sum_to_the_total() -> void:
	if not _ready_or_skip():
		return
	await _compute()
	await _editor.session().set_grouping(PackedStringArray(["code", "range"]))
	var unsplit := 0.0
	for item: Dictionary in _editor.session().result()["total"]:
		if String(item["code"]) == "track.length":
			unsplit = float(item["value"])
	assert_float(unsplit).is_greater(0.0)
	var span := _station_range.y - _station_range.x
	var stations := PackedFloat64Array([roundf(_station_range.x + span / 3.0), roundf(_station_range.x + 2.0 * span / 3.0)])
	await _editor.set_breakpoints(_design_id, stations)
	var answer := _editor.session().result()
	var parts: Array[float] = []
	for group: Dictionary in answer["groups"]:
		if String((group["labels"] as Array)[0]) != "track.length":
			continue
		for item: Dictionary in group["sums"]:
			parts.append(float(item["value"]))
	print("T-214 B live ranges at %s: %s, unsplit %.6f" % [str(stations), str(parts), unsplit])
	assert_int(parts.size()).is_equal(3)
	var summed := 0.0
	for part: float in parts:
		summed = summed + part
	assert_float(summed).is_equal_approx(unsplit, 1e-9 * unsplit)
	var level := _editor.panel().find_row(PackedStringArray(["track.length"]), "")
	assert_object(level).is_not_null()
	if level != null:
		assert_int(level.get_child_count()).is_equal(3)
	await _editor.set_breakpoints(_design_id, PackedFloat64Array())
	assert_object(_editor.session().breakpoint_params()).is_null()


## Acceptance criterion 7: the dialog writes CSV and XLSX to a temporary folder; writing again over the CSV asks first and sends nothing,
## the backend itself refuses without `overwrite`, and Replace writes it.
func test_b_the_report_is_written_in_both_formats_and_never_overwritten_unasked() -> void:
	if not _ready_or_skip():
		return
	await _compute()
	await _editor.session().set_grouping(PackedStringArray(_KEYS))
	var folder := ProjectSettings.globalize_path("user://t214b_live_report")
	DirAccess.make_dir_recursive_absolute(folder)
	for file in DirAccess.get_files_at(folder):
		DirAccess.remove_absolute(folder.path_join(file))
	var dialog := _editor.export_dialog()
	_editor.open_export()
	for format: int in [0, 1]:
		dialog.format_choice().select(format)
		dialog.format_choice().item_selected.emit(format)
		dialog.path_field().text = folder.path_join("quantities." + ReportExportDialog.FORMATS[format])
		var written := await dialog.submit()
		assert_object(written).is_not_null()
		if written == null:
			return
		assert_str(written.type).append_failure_message(str(written.error)).is_equal("res")
		var files: Array = written.result.get("files", [])
		assert_int(files.size()).is_greater(0)
		for file: Dictionary in files:
			assert_bool(FileAccess.file_exists(String(file["path"]))).append_failure_message(String(file["path"])).is_true()
			assert_int(int(file["bytes"])).is_greater(0)
		assert_bool(dialog.open_folder_button().visible).is_true()
		print("T-214 B live report %s: %s" % [ReportExportDialog.FORMATS[format], str(files)])
	var csv := folder.path_join("quantities.csv")
	var sent := dialog.requests()
	dialog.format_choice().select(0)
	dialog.format_choice().item_selected.emit(0)
	dialog.path_field().text = csv
	dialog.path_field().text_changed.emit(csv)
	assert_object(await dialog.submit()).is_null()
	assert_int(dialog.requests()).is_equal(sent)
	assert_bool(dialog.overwrite_dialog().visible).is_true()
	var refused := await Backend.request("report.export", dialog.params(csv, false))
	assert_str(refused.type).is_equal("err")
	assert_str(String(refused.error.get("key", ""))).is_equal(ReportExportDialog.OVERWRITE_REFUSED)
	var replaced := await dialog.confirm_overwrite()
	assert_str(replaced.type).append_failure_message(str(replaced.error)).is_equal("res")
	dialog.hide()
	for file in DirAccess.get_files_at(folder):
		DirAccess.remove_absolute(folder.path_join(file))
	DirAccess.remove_absolute(folder)


## Acceptance criterion 6, the comparison: a new variant with a turnout placed in it, compared from the first, marks the turnout's count
## as in B only. Runs last: it leaves the second variant in the project.
func test_b_a_turnout_added_in_a_new_variant_is_marked_only_in_b() -> void:
	if not _ready_or_skip():
		return
	var base := await Backend.request("variant.list", {})
	var variant_a := String(base.result.get("active", ""))
	var created := await Backend.request("variant.create", {"name": "With a turnout"})
	assert_str(created.type).append_failure_message(str(created.error)).is_equal("res")
	var variant_b := String(created.result.get("id", ""))
	assert_str((await Backend.request("variant.activate", {"id": variant_b})).type).is_equal("res")
	await Session.fetch_variants()
	var info := await Backend.request("project.get", {})
	var main := ""
	for entry: Dictionary in info.result.get("alignments", []):
		if bool(entry.get("design", false)):
			main = String(entry["alignment_id"])
	assert_str(main).is_not_empty()
	var station := _TURNOUT_STATION if _station_range.x < _TURNOUT_STATION and _TURNOUT_STATION < _station_range.y \
		else (_station_range.x + _station_range.y) / 2.0
	var placed := await Backend.request("junction.place", {"family": _TURNOUT,
		"placement": {"main": main, "station": station, "hand": "left", "direction": 1}})
	assert_str(placed.type).append_failure_message(str(placed.error)).is_equal("res")
	await _compute()
	assert_str((await Backend.request("variant.activate", {"id": variant_a})).type).is_equal("res")
	await Session.fetch_variants()
	assert_str(Session.active_variant_id()).is_equal(variant_a)
	await _compute()
	await _editor.session().set_grouping(PackedStringArray())
	assert_str(_editor.session().variant_id()).is_equal(variant_a)
	await _editor.panel().choose_compare(variant_b)
	assert_bool(await _until(func() -> bool: return not _editor.session().comparison().is_empty() \
		or not _editor.session().compare_error().is_empty())).is_true()
	assert_dict(_editor.session().compare_error()).is_empty()
	var found := _editor.session().comparison()
	assert_str(String(found["variant_a"])).is_equal(variant_a)
	assert_str(String(found["variant_b"])).is_equal(variant_b)
	var turnout := {}
	for item: Dictionary in found["total"]:
		if String(item["code"]) == "junction.count":
			turnout = item
	print("T-214 B live comparison: junction.count %s" % str(turnout))
	assert_float(float(turnout.get("a", -1.0))).is_equal(0.0)
	assert_float(float(turnout.get("b", 0.0))).is_equal(1.0)
	var view := _editor.panel().compare_view()
	var row := view.find_row("code", PackedStringArray(), "junction.count")
	assert_object(row).is_not_null()
	if row != null:
		assert_str(String(row.get_metadata(QuantitiesCompareView.COL_CHANGE))).is_equal(CompareDialog.STATE_ADDED)
		assert_str(row.get_text(QuantitiesCompareView.COL_CHANGE)).is_equal(CompareDialog.filter_text(CompareDialog.STATE_ADDED))
	await _editor.panel().choose_compare("")
