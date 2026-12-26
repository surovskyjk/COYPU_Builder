extends GdUnitTestSuite
## The Generate set dialog (T-221 A, contract 5) against a stub backend: the designs of the active variant only, the range in metres
## checked before anything is sent and kept in float64, the drawing sets from `drawing.templates`, the plan's issues shown after the set
## is made, and a refusal shown in the dialog with the form kept.

const _END := 6359.876543  # a station a float32 would round

var _sent: Array[Dictionary] = []
var _replies: Dictionary = {}


func before_test() -> void:
	_sent.clear()
	_replies.clear()


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if _replies.has(method):
		return _replies[method]
	if method == "drawing.templates":
		return _envelope("res", {"templates": [
			{"hash": "h-default", "kind": "drawing_set", "name": "Track drawings (example)", "builtin": true},
			{"hash": "h-mine", "kind": "drawing_set", "name": "Mine", "builtin": false},
			{"hash": "h-sheet", "kind": "sheet", "name": "A1 landscape", "builtin": true},
		]})
	return _envelope("res", {})


static func _alignments() -> Array[Dictionary]:
	return [
		{"alignment_id": "a-1", "name": "Imported track", "station_start": 0.0, "station_end": 9000.0, "design": false},
		{"alignment_id": "d-1", "name": "Main line", "station_start": 1000.0, "station_end": _END, "design": true},
		{"alignment_id": "d-2", "name": "Siding", "station_start": 200.0, "station_end": 800.0, "design": true},
	]


func _dialog() -> SetGenerationDialog:
	var session := SheetsSession.new()
	session.set_request_override(_stub)
	add_child(session)
	auto_free(session)
	var dialog := SetGenerationDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.setup(session)
	dialog.requester = _stub
	dialog.prepare(_alignments(), "d-2")
	for i in 3:
		await get_tree().process_frame
	return dialog


func _methods(method: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == method:
			found.append(entry)
	return found


func test_only_the_designs_of_the_active_variant_are_offered_and_the_active_one_is_chosen() -> void:
	var designs := SetGenerationDialog.designs_of(_alignments())
	assert_int(designs.size()).is_equal(2)
	var dialog := await _dialog()
	assert_int(dialog.alignment_choice().item_count).is_equal(2)
	assert_str(dialog.alignment_choice().get_item_text(dialog.alignment_choice().selected)).is_equal("Siding · design")
	assert_float(dialog.from_field().value()).is_equal(200.0)
	assert_float(dialog.to_field().value()).is_equal(800.0)
	assert_str(dialog.from_field().text).is_equal(Fmt.station(200.0, SetGenerationDialog.STATION_DECIMALS))
	assert_str(dialog.to_field().text).is_equal(Fmt.station(800.0, SetGenerationDialog.STATION_DECIMALS))


## An index sheet is asked for by its box alone, and a set generated again keeps the one it has: the box is not offered then (T-284).
func test_an_index_sheet_is_asked_for_a_new_set_only() -> void:
	var dialog := await _dialog()
	assert_bool(dialog.index_sheet_box().visible).is_true()
	assert_bool((SetGenerationDialog.build_params(dialog.collect_form())["params"] as Dictionary).has("index_sheet")).is_false()
	dialog.index_sheet_box().button_pressed = true
	assert_bool(SetGenerationDialog.build_params(dialog.collect_form())["params"]["index_sheet"]).is_true()
	dialog._set_mode("set-1", "Stretch")
	assert_bool(dialog.index_sheet_box().visible).is_false()
	assert_bool((SetGenerationDialog.build_params(dialog.collect_form())["params"] as Dictionary).has("index_sheet")).is_false()


## A design made while the dialog is open is offered at once; the chosen design and its entered range stay as they are.
func test_a_design_made_while_the_dialog_is_open_is_offered_and_the_chosen_one_kept() -> void:
	var dialog := await _dialog()
	var imported_only: Array[Dictionary] = [_alignments()[0]]
	var one_design: Array[Dictionary] = [_alignments()[0], _alignments()[1]]
	dialog.prepare(imported_only, "")
	assert_int(dialog.alignment_choice().item_count).is_equal(0)
	dialog.update_alignments(one_design)
	assert_int(dialog.alignment_choice().item_count).is_equal(1)
	assert_str(String(dialog.alignment_choice().get_item_metadata(dialog.alignment_choice().selected))).is_equal("d-1")
	assert_float(dialog.from_field().value()).is_equal(1000.0)
	dialog.from_field().set_value(2500.0)
	dialog.update_alignments(_alignments())
	assert_int(dialog.alignment_choice().item_count).is_equal(2)
	assert_str(String(dialog.alignment_choice().get_item_metadata(dialog.alignment_choice().selected))).is_equal("d-1")
	assert_float(dialog.from_field().value()).is_equal(2500.0)
	assert_str(dialog.from_field().text).is_equal(Fmt.station(2500.0, SetGenerationDialog.STATION_DECIMALS))


func test_the_drawing_sets_come_from_the_templates_with_the_imported_ones_marked() -> void:
	var dialog := await _dialog()
	assert_int(dialog.set_choice().item_count).is_equal(2)
	assert_str(String(dialog.set_choice().get_item_metadata(0))).is_equal("h-default")
	assert_str(dialog.set_choice().get_item_text(0)).is_equal("Example drawing set in English (built-in)")
	assert_int(dialog.builtin_set_index()).is_equal(0)
	assert_str(dialog.set_choice().get_item_text(1)).contains("Mine")
	assert_str(dialog.set_choice().get_item_text(1)).is_not_equal("Mine")


## T-254: `drawing.templates` lists the built-in set, which is offered by its hash; no set is offered by a name the list does not hold.
func test_the_listed_built_in_set_is_generated_by_its_hash_and_no_name_is_offered() -> void:
	var dialog := await _dialog()
	assert_int(dialog.set_choice().selected).is_equal(0)
	_replies["drawing.generate_set"] = _envelope("res", {"sheet_set_id": "set-1", "sheet_ids": ["s-1"], "issues": []})
	var outcome: Dictionary = await dialog.run()
	assert_bool(bool(outcome["ok"])).is_true()
	assert_str(String(_methods("drawing.generate_set")[0]["params"]["drawing_set"])).is_equal("h-default")
	_replies["drawing.templates"] = _envelope("res", {"templates": [
		{"hash": "h-mine", "kind": "drawing_set", "name": "Mine", "builtin": false},
		{"hash": "h-sheet", "kind": "sheet", "name": "A1 landscape", "builtin": true},
	]})
	var without := await _dialog()
	assert_int(without.set_choice().item_count).is_equal(1)
	assert_str(String(without.set_choice().get_item_metadata(0))).is_equal("h-mine")
	assert_int(without.builtin_set_index()).is_equal(-1)


## T-315: the example set comes in English and in Czech, and the dialog starts with the one in the interface's language; a set the user
## chose is kept.
func test_the_dialog_starts_with_the_example_set_in_the_interfaces_language() -> void:
	_replies["drawing.templates"] = _envelope("res", {"templates": [
		{"hash": "h-en", "kind": "drawing_set", "name": "Track drawings (example)", "builtin": true, "language": "en"},
		{"hash": "h-cs", "kind": "drawing_set", "name": "Výkresy trati (příklad)", "builtin": true, "language": "cs"},
	]})
	var before := TranslationServer.get_locale()
	for pick: Array in [["en", "h-en"], ["cs", "h-cs"]]:
		TranslationServer.set_locale(pick[0])
		var dialog := await _dialog()
		var choice := dialog.set_choice()
		assert_str(String(choice.get_item_metadata(choice.selected))).is_equal(pick[1])
		assert_int(dialog.builtin_set_index()).is_equal(choice.selected)
		choice.select(0)
		dialog.prepare(_alignments(), "d-2")
		assert_int(choice.selected).is_equal(0)
	TranslationServer.set_locale(before)


func test_the_form_is_checked_before_anything_is_sent() -> void:
	var whole := PackedFloat64Array([1000.0, _END])
	var good := {"drawing_set": "h", "alignment": "d-1", "s_from": 1000.0, "s_to": _END, "range": whole, "name": ""}
	assert_bool(bool(SetGenerationDialog.build_params(good)["ok"])).is_true()
	var cases := {
		"no set": {"drawing_set": ""},
		"no design": {"alignment": ""},
		"no start": {"s_from": NAN},
		"no end": {"s_to": NAN},
		"reversed": {"s_from": 2000.0, "s_to": 1500.0},
		"empty": {"s_from": 1500.0, "s_to": 1500.0},
		"before the start": {"s_from": 999.0},
		"after the end": {"s_to": _END + 0.001},
	}
	for label: String in cases:
		var form := good.duplicate()
		form.merge(cases[label], true)
		var built := SetGenerationDialog.build_params(form)
		assert_bool(bool(built["ok"])).append_failure_message(label).is_false()
		assert_str(String(built["error"])).append_failure_message(label).is_not_empty()
	var dialog := await _dialog()
	dialog.from_field().set_value(900.0)
	var outcome: Dictionary = await dialog.run()
	assert_bool(bool(outcome["ok"])).is_false()
	assert_str(dialog.error_text()).is_not_empty()
	assert_int(_methods("drawing.generate_set").size()).is_equal(0)


func test_the_range_keeps_the_designs_float64_end() -> void:
	var whole := SetGenerationDialog.range_of(_alignments()[1])
	assert_float(whole[1]).is_equal(_END)
	var dialog := await _dialog()
	dialog.alignment_choice().select(0)
	dialog.alignment_choice().item_selected.emit(0)
	var form := dialog.collect_form()
	assert_float(float(form["s_to"])).is_equal(_END)
	var built := SetGenerationDialog.build_params(form)
	assert_bool(bool(built["ok"])).append_failure_message(str(built.get("error", ""))).is_true()
	assert_float(float(built["params"]["s_to"])).is_equal(_END)


func test_generating_sends_the_form_and_shows_the_plans_issues() -> void:
	var dialog := await _dialog()
	dialog.name_field().text = "  Siding drawings "
	_replies["drawing.generate_set"] = _envelope("res", {"sheet_set_id": "set-9", "sheet_ids": ["s-1", "s-2", "s-3"],
		"issues": [{"key": "drawing.no_profile", "args": {"s": 250.0}}]})
	var generated: Array[Dictionary] = []
	dialog.generated.connect(func(result: Dictionary) -> void: generated.append(result))
	var outcome: Dictionary = await dialog.run()
	assert_bool(bool(outcome["ok"])).is_true()
	var sent: Dictionary = _methods("drawing.generate_set")[0]["params"]
	assert_dict(sent).is_equal({"drawing_set": "h-default", "alignment": "d-2", "s_from": 200.0, "s_to": 800.0, "name": "Siding drawings"})
	assert_int(generated.size()).is_equal(1)
	assert_str(dialog.result_text()).contains(Fmt.count(3, true))
	assert_int(dialog.issues_list().item_count).is_equal(1)
	assert_str(dialog.issues_list().get_item_text(0)).is_equal(IssuesStrip.issue_text({"key": "drawing.no_profile", "args": {"s": 250.0}}))
	assert_bool(dialog.is_busy()).is_false()


## T-268 contract 7 (F360): Regenerate… opens the form for an existing set, names it and says what is kept; its Regenerate sends
## `drawing.generate_set` with `replace` and without a name, so the set keeps its own. Generate set… afterwards makes a new set again.
func test_regenerating_a_set_sends_replace_after_the_dialog_names_the_set_and_what_is_kept() -> void:
	var dialog := await _dialog()
	dialog.prepare_regenerate(_alignments(), "d-2", "set-7", "Siding drawings")
	assert_str(dialog.replaced_set()).is_equal("set-7")
	assert_str(dialog.ok_button_text).is_equal("Regenerate")
	assert_str(dialog.hint_text()).contains("\"Siding drawings\"")
	assert_str(dialog.hint_text()).contains("codes")
	assert_str(dialog.hint_text()).contains("title block")
	assert_bool(dialog.name_field().visible).is_false()
	dialog.name_field().text = "Ignored"
	_replies["drawing.generate_set"] = _envelope("res", {"sheet_set_id": "set-7", "sheet_ids": ["s-1"], "issues": []})
	var outcome: Dictionary = await dialog.run()
	assert_bool(bool(outcome["ok"])).is_true()
	assert_dict(_methods("drawing.generate_set")[0]["params"]).is_equal(
		{"drawing_set": "h-default", "alignment": "d-2", "s_from": 200.0, "s_to": 800.0, "replace": "set-7"})
	dialog.prepare(_alignments(), "d-2")
	assert_str(dialog.replaced_set()).is_empty()
	assert_str(dialog.ok_button_text).is_equal("Generate")
	assert_bool(dialog.name_field().visible).is_true()
	assert_bool(SetGenerationDialog.build_params(dialog.collect_form())["params"].has("replace")).is_false()


func test_a_refusal_is_shown_in_the_dialog_with_the_form_kept() -> void:
	var dialog := await _dialog()
	var error := {"code": "E_BAD_PARAMS", "key": "drawing.set_changed", "args": {}, "message": "the drawing set changed"}
	_replies["drawing.generate_set"] = _envelope("err", {}, error)
	var outcome: Dictionary = await dialog.run()
	assert_bool(bool(outcome["ok"])).is_false()
	assert_str(dialog.error_text()).is_equal(Messages.of_error(error))
	assert_str(dialog.result_text()).is_empty()
	assert_float(dialog.to_field().value()).is_equal(800.0)
