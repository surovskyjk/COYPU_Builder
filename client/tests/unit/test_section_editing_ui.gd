extends GdUnitTestSuite
## Section regions and section editing in the Inspector (T-180, contracts 3 and 4, acceptance criteria 2 and 5): the region list edits
## send the whole list with `section.assign`; `other_track` offers the design's derived tracks; a form change sends only its own
## parameter; a refusal shows `line:column` and the sentence and puts the old expression back; the text dialog saves with
## `section.replace_text`, lists a refusal's position and jumps to it on a click; a built-in section is read only with "Duplicate to edit".

const DESIGN := "design-e"
const REF := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const NEXT_REF := "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
const BUILTIN := "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"

var _calls: Array = []
var _replies: Dictionary = {}


func before_test() -> void:
	_calls = []
	_replies = {}


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	if method != "design.get":  # an edit reads the regions first (T-321)
		_calls.append([method, params.duplicate(true)])
	if _replies.has(method):
		var reply: Variant = _replies[method]
		return reply.call(params) if reply is Callable else reply
	return ChecksFakes.envelope("res", {})


static func region(s0: float, s1: float, ref := REF, bindings := {}, transition := 0.0) -> Dictionary:
	return {"station_from": s0, "station_to": s1, "section_ref": ref, "bindings": bindings, "parameter_overrides": {}, "transition_m": transition}


static func sections() -> Array:
	return [
		{"name": "double", "source": "project", "section_ref": REF, "title": "Double", "mode": "heavy_rail", "roles": ["other_track"]},
		{"name": "single", "source": "builtin", "section_ref": BUILTIN, "title": "Single", "mode": "heavy_rail", "roles": []},
	]


func _panel(regions: Array, cursor := NAN) -> SectionRegionsPanel:
	var panel := SectionRegionsPanel.new()
	add_child(panel)
	auto_free(panel)
	panel.set_request(_request)
	panel.show_regions(DESIGN, regions, sections(), [{"id": "parallel-1", "name": "Track 2"}], Vector2(0.0, 1000.0), cursor)
	_replies["section.assign"] = func(params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 5, "regions": params["regions"]})
	return panel


## Contract 3: split at the cursor makes two regions of the same content, the second starting with no transition; merge joins a region
## and the next under the first's content; delete removes one. Each is one `section.assign` of the whole list.
func test_split_merge_and_delete_each_send_the_whole_list() -> void:
	var panel := _panel([region(0.0, 1000.0, REF, {"other_track": "parallel-1"}, 30.0)], 400.0)
	await panel.split_at_cursor(0)
	assert_int(_calls.size()).is_equal(1)
	var sent: Array = _calls[0][1]["regions"]
	assert_int(sent.size()).is_equal(2)
	assert_float(float(sent[0]["station_to"])).is_equal(400.0)
	assert_float(float(sent[1]["station_from"])).is_equal(400.0)
	assert_float(float(sent[1]["transition_m"])).is_equal(0.0)
	assert_float(float(sent[0]["transition_m"])).is_equal(30.0)
	assert_dict(sent[1]["bindings"]).is_equal({"other_track": "parallel-1"})
	await panel.merge_with_next(0)
	var merged: Array = _calls[1][1]["regions"]
	assert_int(merged.size()).is_equal(1)
	assert_float(float(merged[0]["station_to"])).is_equal(1000.0)
	await panel.delete_region(0)
	assert_array(_calls[2][1]["regions"]).is_empty()


## Contract 3: a split needs the cursor inside the region; without it nothing is sent and the panel says what to do.
func test_a_split_without_the_cursor_inside_sends_nothing() -> void:
	var panel := _panel([region(0.0, 1000.0)])
	await panel.split_at_cursor(0)
	assert_array(_calls).is_empty()
	assert_str(panel.error_text()).is_not_empty()


## Contract 3: Add appends a region from the last one's end to the design's end, with the last region's section.
func test_add_appends_a_region_to_the_design_s_end() -> void:
	var panel := _panel([region(0.0, 600.0)])
	await panel.add_region()
	var sent: Array = _calls[0][1]["regions"]
	assert_int(sent.size()).is_equal(2)
	assert_float(float(sent[1]["station_from"])).is_equal(600.0)
	assert_float(float(sent[1]["station_to"])).is_equal(1000.0)
	assert_str(String(sent[1]["section_ref"])).is_equal(REF)


## Contract 3: `other_track` offers the design's derived tracks, and choosing one binds it.
func test_other_track_offers_the_derived_tracks() -> void:
	var panel := _panel([region(0.0, 1000.0)])
	var picker := panel.find_child("Binding", true, false) as OptionButton
	assert_object(picker).is_not_null()
	assert_int(picker.item_count).is_equal(2)
	assert_str(picker.get_item_text(1)).is_equal("Track 2")
	picker.select(1)
	picker.item_selected.emit(1)
	await get_tree().process_frame
	assert_dict(_calls[0][1]["regions"][0]["bindings"]).is_equal({"other_track": "parallel-1"})


## A refusal of `section.assign` shows its sentence and keeps the regions shown.
func test_a_refused_assign_keeps_the_regions_and_shows_the_sentence() -> void:
	var panel := _panel([region(0.0, 1000.0)], 500.0)
	_replies["section.assign"] = ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "the regions overlap"})
	await panel.split_at_cursor(0)
	assert_int(panel.regions().size()).is_equal(1)
	assert_str(panel.error_text()).is_equal("the regions overlap")


## T-317: what the assignment found of the second track stands below the regions, until an assignment that finds nothing or another design.
func test_an_assignment_says_where_the_second_track_lies_elsewhere() -> void:
	var panel := _panel([region(0.0, 1000.0)], 500.0)
	var note := {"key": "", "args": {}, "message": "region 1: the other track lies 4.750 m away and the section declares 4.000 m",
		"station_from": 0.0, "station_to": 1000.0}
	var reply := func(notes: Array) -> Callable:
		return func(params: Dictionary) -> IpcEnvelope:
			return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 5, "regions": params["regions"], "notes": notes})
	_replies["section.assign"] = reply.call([note, note])
	await panel.split_at_cursor(0)
	assert_str(panel.notes_text()).is_equal(String(note["message"]) + "\n" + String(note["message"]))
	_replies["section.assign"] = reply.call([])
	await panel.merge_with_next(0)
	assert_str(panel.notes_text()).is_empty()
	_replies["section.assign"] = reply.call([note])
	await panel.split_at_cursor(0)
	panel.show_regions(DESIGN, panel.regions(), sections(), [], Vector2(0.0, 1000.0))
	assert_str(panel.notes_text()).is_not_empty()
	panel.show_regions("another-design", panel.regions(), sections(), [], Vector2(0.0, 1000.0))
	assert_str(panel.notes_text()).is_empty()


static func text_result(ref: String, read_only: bool, expression := "4.0 m") -> Dictionary:
	return {"section_ref": ref, "name": "double", "title": "Double", "mode": "heavy_rail", "source": "builtin" if read_only else "project",
		"read_only": read_only, "text": "parameters:\n  half: %s\n" % expression,
		"parameters": [{"name": "half", "expression": expression, "value": 4.0, "unit": "m"},
			{"name": "ratio", "expression": "\"1.5\"", "value": 1.5, "unit": ""}]}


func _form(read_only := false) -> SectionParameterForm:
	var form := SectionParameterForm.new()
	add_child(form)
	auto_free(form)
	form.set_request(_request)
	_replies["section.get_text"] = func(params: Dictionary) -> IpcEnvelope:
		var ref := String(params["section_ref"])
		return ChecksFakes.envelope("res", text_result(ref, read_only and ref == REF, "4.5 m" if ref == NEXT_REF else "4.0 m"))
	return form


## Contract 4 and acceptance criterion 2: the form shows the expressions as typed with their values and units; a change sends exactly that
## parameter, and the form follows the section's new reference.
func test_a_form_change_sends_only_its_own_parameter_and_follows_the_new_reference() -> void:
	var form := _form()
	await form.show_section(REF, DESIGN)
	assert_str(form.field("half").text).is_equal("4.0 m")
	assert_str(form.field("ratio").text).is_equal("\"1.5\"")
	var value := form.find_child("Value", true, false) as Label
	assert_str(value.text).is_equal("= %s m" % Fmt.number(4.0, 3))
	_replies["section.update_parameters"] = ChecksFakes.envelope("res", {"section_ref": NEXT_REF, "previous_ref": REF, "revision": 4,
		"designs": [DESIGN], "text": ""})
	var changed: Array = []
	form.section_changed.connect(func(old: String, new: String) -> void: changed.append([old, new]))
	await form.commit("half", "4.5 m")
	var update: Array = _calls.filter(func(call: Array) -> bool: return call[0] == "section.update_parameters")
	assert_int(update.size()).is_equal(1)
	assert_dict(update[0][1]).is_equal({"section_ref": REF, "values": {"half": "4.5 m"}})
	assert_array(changed).is_equal([[REF, NEXT_REF]])
	assert_str(form.section_ref()).is_equal(NEXT_REF)
	assert_str(form.field("half").text).is_equal("4.5 m")


## An unchanged expression sends nothing.
func test_an_unchanged_expression_sends_nothing() -> void:
	var form := _form()
	await form.show_section(REF, DESIGN)
	_calls = []
	await form.commit("half", "4.0 m")
	assert_array(_calls).is_empty()


## Acceptance criterion 5: a refusal (a unit error here) shows `line:column` and the sentence, and puts the old expression back.
func test_a_refusal_shows_its_position_and_sentence_and_keeps_the_old_value() -> void:
	var form := _form()
	await form.show_section(REF, DESIGN)
	_replies["section.update_parameters"] = ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "x:9:9: unit",
		"key": SectionParameterForm.REFUSED_KEY, "args": {"line": 9, "column": 9, "sentence": "'half' must be a length, not a ratio"}})
	form.field("half").text = "4.5"
	await form.commit("half", "4.5")
	assert_str(form.error_of("half")).is_equal("9:9: 'half' must be a length, not a ratio")
	assert_str(form.field("half").text).is_equal("4.0 m")
	assert_str(form.section_ref()).is_equal(REF)


## Contract 4: a built-in section is read only, and "Duplicate to edit" copies it for this design and shows the copy.
func test_a_built_in_section_is_read_only_and_duplicate_to_edit_shows_the_copy() -> void:
	var form := _form(true)
	await form.show_section(REF, DESIGN)
	assert_bool(form.is_read_only()).is_true()
	assert_bool(form.field("half").editable).is_false()
	assert_bool(form.duplicate_button().visible).is_true()
	_calls = []
	await form.commit("half", "9 m")
	assert_array(_calls).is_empty()
	_replies["section.duplicate"] = ChecksFakes.envelope("res", {"section_ref": NEXT_REF, "previous_ref": REF, "revision": 3,
		"designs": [DESIGN], "text": ""})
	await form.duplicate_section()
	assert_dict(_calls[0][1]).is_equal({"section_ref": REF, "design_id": DESIGN})
	assert_str(form.section_ref()).is_equal(NEXT_REF)
	assert_bool(form.is_read_only()).is_false()
	assert_bool(form.field("half").editable).is_true()


## Contract 4 and acceptance criterion 5: the text dialog saves the whole text with `section.replace_text`; a refusal (a YAML syntax error
## here) lists `line:column` and the sentence, changes nothing, and a click on it puts the caret there.
func test_the_text_dialog_saves_lists_a_refusal_and_jumps_to_it() -> void:
	var dialog := SectionTextDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.set_request(_request)
	dialog.open(REF, "parameters:\n  half: 4.0 m\n  ratio: \"1.5\"\n", false, "double")
	dialog.editor().text = "parameters:\n  half: [4.0 m\n  ratio: \"1.5\"\n"
	_replies["section.replace_text"] = ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "bad",
		"key": SectionTextDialog.REFUSED_KEY, "args": {"line": 3, "column": 8, "sentence": "a flow sequence is not closed"}})
	await dialog.save()
	assert_int(dialog.errors().item_count).is_equal(1)
	assert_str(dialog.errors().get_item_text(0)).is_equal("3:8: a flow sequence is not closed")
	assert_str(dialog.section_ref()).is_equal(REF)
	dialog.errors().item_clicked.emit(0, Vector2.ZERO, MOUSE_BUTTON_LEFT)
	assert_int(dialog.editor().get_caret_line()).is_equal(2)
	assert_int(dialog.editor().get_caret_column()).is_equal(7)
	var saved: Array = []
	dialog.saved.connect(func(old: String, new: String) -> void: saved.append([old, new]))
	dialog.editor().text = "parameters:\n  half: 5.0 m\n  ratio: \"1.5\"\n"
	_replies["section.replace_text"] = ChecksFakes.envelope("res", {"section_ref": NEXT_REF, "previous_ref": REF, "revision": 6,
		"designs": [DESIGN], "text": ""})
	await dialog.save()
	assert_str(String(_calls[-1][1]["text"])).is_equal("parameters:\n  half: 5.0 m\n  ratio: \"1.5\"\n")
	assert_array(saved).is_equal([[REF, NEXT_REF]])
	assert_int(dialog.errors().item_count).is_equal(0)


## A built-in section opens read only in the text dialog, and Save sends nothing.
func test_a_built_in_section_opens_read_only_in_the_text_dialog() -> void:
	var dialog := SectionTextDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.set_request(_request)
	dialog.open(BUILTIN, "name: single\n", true)
	assert_bool(dialog.editor().editable).is_false()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	await dialog.save()
	assert_array(_calls).is_empty()
