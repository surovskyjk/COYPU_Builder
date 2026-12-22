extends GdUnitTestSuite
## Title block of the set… on the Sheets page (T-263, contract 1, against a stub backend that keeps what it is sent): the dialog lists
## the user fields of the templates the set's sheets use, each once and without the sheet's code, then the date of issue, with the
## set's values and nothing filled in for the user; Apply sends one `sheet_set.set_title_block` with every listed field, an emptied one
## empty; a date of issue that is not YYYY-MM-DD and a refusal keep the dialog open with the reason; the list's menu and Edit sheet ▾
## open it for the set.

var _sent: Array[Dictionary] = []
var _replies := {}  # method -> IpcEnvelope
var _set_fields := {}  # the stub's set `set-1` title block
var _session: SheetsSession


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_set_fields = {"drawn_by": "S. Drafter"}


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _summary(id: String, number: int, template: String) -> Dictionary:
	return {"id": id, "number": number, "title": "Plan %d" % number, "position": number - 1, "template": template,
		"template_name": "A1 landscape", "viewports": 0, "stale": false}


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if _replies.has(method):
		return _replies[method]
	match method:
		"sheet_set.list":
			return _envelope("res", {"sets": [{"id": "set-1", "name": "Stretch", "fields": _set_fields.duplicate(),
				"sheets": [_summary("s-1", 1, "h-a1"), _summary("s-2", 2, "h-a3"), _summary("s-3", 3, "h-a1")]}]})
		"drawing.templates":
			return _envelope("res", {"templates": [
				{"hash": "h-a1", "kind": "sheet", "name": "A1 landscape", "builtin": true, "paper": "A1", "user_fields": [
					{"key": "legal_owner", "label": "Legal owner"}, {"key": "sheet.code", "label": "Identification number"},
					{"key": "drawn_by", "label": "Drawn by"}]},
				{"hash": "h-a3", "kind": "sheet", "name": "A3 landscape", "builtin": true, "paper": "A3", "user_fields": [
					{"key": "drawn_by", "label": "Drawn by"}, {"key": "approved_by", "label": "Approved by"}]},
				{"hash": "h-unused", "kind": "sheet", "name": "A0 landscape", "builtin": true, "paper": "A0", "user_fields": [
					{"key": "unused", "label": "Unused"}]},
				{"hash": "h-style", "kind": "drawing_style", "name": "Track drawings", "builtin": true},
			]})
		"sheet_set.set_title_block":
			for key: String in params["title_block"]:
				var value := String(params["title_block"][key])
				if value.is_empty():
					_set_fields.erase(key)
				else:
					_set_fields[key] = value
			return _envelope("res", {"sheet_set_id": params["sheet_set_id"]})
		"sheet.get":
			return _envelope("res", {"id": params["sheet_id"], "variant_id": "v", "sheet_set_id": "set-1", "position": 0, "number": 1,
				"title": "Plan 1", "template": "h-a1", "style": "h-style", "fields": {}, "revisions": [], "viewports": [], "next_viewport": 1})
		"drawing.compose":
			return _envelope("err", {}, {"code": "E_CANCELLED", "message": ""})
	return _envelope("res", {})


func _methods(method: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == method:
			found.append(entry)
	return found


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


func _wait(condition: Callable) -> bool:
	for i in 60:
		if condition.call():
			return true
		await get_tree().process_frame
	return bool(condition.call())


func _page() -> SheetsPage:
	var session := SheetsSession.new()
	_session = session
	session.set_request_override(_stub)
	add_child(session)
	auto_free(session)
	var page := SheetsPage.new()
	page.size = Vector2(1280, 800)
	add_child(page)
	auto_free(page)
	page.setup(session)
	await session.refresh_list()
	await session.refresh_templates()
	await _frames(2)
	return page


func test_the_form_lists_the_sets_template_fields_once_without_the_code_then_the_date_of_issue() -> void:
	var templates: Array[Dictionary] = [
		{"hash": "a", "user_fields": [{"key": "x", "label": "X"}, {"key": "sheet.code", "label": "Code"}, {"key": "y", "label": "Y"}]},
		{"hash": "b", "user_fields": [{"key": "y", "label": "Y again"}, {"key": "z", "label": "Z"}]},
		{"hash": "c", "user_fields": [{"key": "never", "label": "Never"}]},
	]
	var fields := TitleBlockDialog.form_fields(templates, PackedStringArray(["b", "a"]))
	var keys: Array = []
	for spec: Dictionary in fields:
		keys.append(spec["key"])
	assert_array(keys).is_equal(["y", "z", "x", "sheet.date"])
	assert_str(String(fields[0]["label"])).is_equal("Y again")


func test_title_block_shows_the_sets_values_and_invents_none() -> void:
	var page := await _page()
	await page.open_title_block("set-1")
	var dialog := page.title_block_dialog()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.set_id()).is_equal("set-1")
	var edits := dialog.field_edits()
	assert_array(edits.keys()).contains_exactly(["legal_owner", "drawn_by", "approved_by", "sheet.date"])
	assert_str((edits["drawn_by"] as LineEdit).text).is_equal("S. Drafter")
	for key: String in ["legal_owner", "approved_by", "sheet.date"]:
		assert_str((edits[key] as LineEdit).text).is_empty()
	dialog.hide()


func test_apply_sends_one_command_with_every_field_and_a_second_opening_reads_it_back() -> void:
	var page := await _page()
	var session: SheetsSession = _session
	await page.open_title_block("set-1")
	var dialog := page.title_block_dialog()
	var edits := dialog.field_edits()
	(edits["approved_by"] as LineEdit).text = "  B. Approver "
	(edits["drawn_by"] as LineEdit).text = ""
	(edits["sheet.date"] as LineEdit).text = "2026-12-01"
	var reply := await dialog.apply()
	assert_str(reply.type).is_equal("res")
	var sent := _methods("sheet_set.set_title_block")
	assert_int(sent.size()).is_equal(1)
	assert_dict(sent[0]["params"]).is_equal({"sheet_set_id": "set-1", "title_block": {
		"legal_owner": "", "drawn_by": "", "approved_by": "B. Approver", "sheet.date": "2026-12-01"}})
	assert_bool(dialog.visible).is_false()
	await session.refresh_list()
	await page.open_title_block("set-1")
	assert_str((dialog.field_edits()["approved_by"] as LineEdit).text).is_equal("B. Approver")
	assert_str((dialog.field_edits()["drawn_by"] as LineEdit).text).is_empty()
	dialog.hide()


func test_a_date_of_issue_that_is_not_iso_is_refused_in_the_dialog_and_nothing_is_sent() -> void:
	var page := await _page()
	await page.open_title_block("set-1")
	var dialog := page.title_block_dialog()
	(dialog.field_edits()["sheet.date"] as LineEdit).text = "1.12.2026"
	assert_object(await dialog.apply()).is_null()
	assert_array(_methods("sheet_set.set_title_block")).is_empty()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.error_label().text).contains("YYYY-MM-DD")
	dialog.hide()


func test_a_refusal_keeps_the_dialog_open_with_the_reason() -> void:
	var page := await _page()
	await page.open_title_block("set-1")
	var dialog := page.title_block_dialog()
	_replies["sheet_set.set_title_block"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "refused",
		"key": "sheet_set.title_block_date", "args": {"value": "x"}})
	await dialog.apply()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.error_label().visible).is_true()
	assert_str(dialog.error_label().text).is_not_empty()
	dialog.hide()


func test_the_lists_menu_and_edit_sheet_open_title_block_for_the_set() -> void:
	var page := await _page()
	var list := page.sheet_list()
	list.set_shown("s-2")
	assert_bool(SheetList.enabled_actions(list.selected_target(), true, 1, 3).has(SheetList.ACTION_TITLE_BLOCK)).is_true()
	list.run_action(SheetList.ACTION_TITLE_BLOCK)
	assert_bool(await _wait(func() -> bool: return page.title_block_dialog().visible)).is_true()
	assert_str(page.title_block_dialog().set_id()).is_equal("set-1")
	page.title_block_dialog().hide()
	page.show_sheet("s-1")
	await _frames(3)
	var menu := page.edit_button().get_popup()
	menu.id_pressed.emit(SheetsPage.EDIT_TITLE_BLOCK)
	assert_bool(await _wait(func() -> bool: return page.title_block_dialog().visible)).is_true()
	assert_str(page.title_block_dialog().set_id()).is_equal("set-1")
	page.title_block_dialog().hide()
	assert_bool(page.windows().has(page.title_block_dialog())).is_true()
	assert_bool(page.is_ancestor_of(page.title_block_dialog())).is_true()


func test_with_no_set_the_title_block_is_not_offered() -> void:
	assert_bool(SheetList.enabled_actions({}, false, -1, 0).has(SheetList.ACTION_TITLE_BLOCK)).is_false()
	assert_str(String(SheetList.action_labels()[SheetList.ACTION_TITLE_BLOCK])).is_equal("Title block…")
