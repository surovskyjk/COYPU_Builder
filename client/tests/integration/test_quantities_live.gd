extends GdUnitTestSuite
## Quantities against the real backend (T-214 A, acceptance criteria 1 to 4). The Kralupy LandXML is imported into a new project, its
## longest alignment is derived into a design, 50 catenary masts are placed on it as one array, the example WBS template is applied and the
## example price list is active. A [QuantitiesEditor] without the shell computes and shows them; the backend and its answers are real.
## `after()` shuts the backend down and drops the Session's caches (F189).

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _WBS_RELATIVE_PATH := "../backend/packages/design/src/coypu_design/wbs/catalogue/example_wbs.yaml"
const _MAST := "catenary_mast_h"
const _MAST_CODE := "item.catenary_mast_h.count"
const _MASTS := 50
const _SPACING_M := 20.0
const _WAIT_SEC := 60.0
const _STALE_BUDGET_MS := 200.0
const _KEYS: Array[String] = ["wbs:1", "track"]

var _design_id := ""
var _masts: Array[String] = []
var _list := ""
var _editor: QuantitiesEditor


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
	var s_from := ceilf(float(stations[0]) / 10.0) * 10.0 + 500.0
	var spec := {"kind": "array", "alignment": design, "s_from": s_from, "s_to": s_from + _SPACING_M * float(_MASTS - 1), "spacing": _SPACING_M,
		"offset_y": 3.5}
	if (await Backend.request("generator.create", {"kind": "array", "ref": _MAST, "spec": spec})).type != "res":
		return
	for item: Variant in (await Backend.request("object.list", {})).result.get("objects", []):
		_masts.append(String(item.get("id", "")))
	var template := FileAccess.get_file_as_string(root.path_join(_WBS_RELATIVE_PATH).simplify_path())
	if (await Backend.request("wbs.apply_template", {"text": template})).type != "res":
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


## Acceptance criterion 2: an edit to a VPI shows the stale marker within 200 ms of its reply, and Compute clears it.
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
	var edited := await Backend.request("design.edit", {"design_id": _design_id, "edit": edit})
	var replied := Time.get_ticks_usec()
	assert_str(edited.type).append_failure_message("design.edit: %s" % str(edited.error)).is_equal("res")
	assert_bool(await _until(func() -> bool: return _editor.group().stale_marker().visible)).is_true()
	var elapsed_ms := float(Time.get_ticks_usec() - replied) / 1000.0
	print("T-214 A stale marker %.1f ms after the edit's reply" % elapsed_ms)
	assert_float(elapsed_ms).is_less_equal(TimingBudget.scaled(self, _STALE_BUDGET_MS))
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
