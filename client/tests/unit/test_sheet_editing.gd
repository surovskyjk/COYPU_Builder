extends GdUnitTestSuite
## Editing a sheet on the Sheets page (T-258, contract 8, acceptance criterion 9, against a stub backend that keeps what it is sent):
## Sheet properties… shows the template's user fields editable and the derived ones read-only, and sends the fields and the revision
## rows by `sheet.set`, which a second opening reads back; Viewport options… sends a viewport's scale, base map, context and legend
## by `viewport.set`, warns of a scale off the preferred series, and edits a notes viewport's text; New viewport → Notes adds a notes
## viewport by `viewport.add` and opens its options.

var _sent: Array[Dictionary] = []
var _replies := {}  # method -> IpcEnvelope
var _sheet := {}  # the stub's sheet `s-1`, as `sheet.get` answers it


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_sheet = {
		"id": "s-1", "variant_id": "v", "sheet_set_id": "set-1", "position": 0, "number": 4, "title": "Plan 1", "template": "h-a1",
		"style": "neutral", "fields": {"drawn_by": "A. Drafter", "custom.kept": "kept"},
		"revisions": [{"rev": "1", "date": "2026-11-02", "description": "First issue", "by": "AD"}],
		"viewports": [
			{"id": "v1", "kind": "plan", "rect": [20, 100, 600, 400], "scale_n": 1000, "options": {"base_map": false, "basemap_style": "x"}},
			{"id": "v2", "kind": "notes", "rect": [25, 15, 170, 60], "scale_n": 1, "options": {"text": "Old notes"}},
		],
		"next_viewport": 3,
	}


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
	match method:
		"sheet_set.list":
			return _envelope("res", {"sets": [{"id": "set-1", "name": "Stretch", "fields": {}, "sheets": [
				{"id": "s-1", "number": 4, "title": "Plan 1", "position": 0, "template": "h-a1", "template_name": "A1 landscape",
					"viewports": (_sheet["viewports"] as Array).size(), "stale": false}]}]})
		"drawing.templates":
			return _envelope("res", {"templates": [
				{"hash": "h-a1", "kind": "sheet", "name": "A1 landscape", "builtin": true, "paper": "A1", "user_fields": [
					{"key": "legal_owner", "label": "Legal owner"}, {"key": "drawn_by", "label": "Drawn by"},
					{"key": "approved_by", "label": "Approved by"}]},
				{"hash": "h-style", "kind": "drawing_style", "name": "Track drawings", "builtin": true},
			]})
		"sheet.get":
			return _envelope("res", _sheet.duplicate(true))
		"sheet.set":
			for key: String in ["fields", "revisions"]:
				if params.has(key):
					_sheet[key] = params[key].duplicate(true)
			return _envelope("res", {"sheet_id": "s-1"})
		"viewport.set":
			for viewport: Dictionary in _sheet["viewports"]:
				if viewport["id"] == params["viewport_id"]:
					for key: String in ["scale_n", "options"]:
						if params.has(key):
							viewport[key] = params[key]
			return _envelope("res", {"sheet_id": "s-1", "viewport_id": params["viewport_id"]})
		"viewport.add":
			var added: Dictionary = (params["viewport"] as Dictionary).duplicate(true)
			added["id"] = "v%d" % int(_sheet["next_viewport"])
			_sheet["next_viewport"] = int(_sheet["next_viewport"]) + 1
			(_sheet["viewports"] as Array).append(added)
			return _envelope("res", {"sheet_id": "s-1", "viewport_id": added["id"]})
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


## Waits up to 60 frames for `condition`: the menu's handler opens the dialog as a coroutine.
func _wait(condition: Callable) -> bool:
	for i in 60:
		if condition.call():
			return true
		await get_tree().process_frame
	return bool(condition.call())


func _page() -> SheetsPage:
	var session := SheetsSession.new()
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
	page.show_sheet("s-1")
	await _frames(3)
	return page


func test_the_toolbar_offers_sheet_properties_viewport_options_and_new_viewport_notes() -> void:
	var page := await _page()
	assert_object(page.toolbar().get_node_or_null("EditSheet")).is_same(page.edit_button())
	var menu := page.edit_button().get_popup()
	# T-221 B added Dimension ▸ and the Arrange item after them (test_viewport_tool checks those).
	assert_int(menu.item_count).is_equal(7)
	assert_str(menu.get_item_text(0)).is_equal("Sheet properties…")
	assert_str(menu.get_item_text(1)).is_equal("Viewport options…")
	assert_str(menu.get_item_text(2)).is_equal("Title block of the set…")
	assert_str(menu.get_item_text(3)).is_equal("New viewport")
	assert_object(menu.get_item_submenu_node(3)).is_same(page.new_viewport_menu())
	var popup := page.new_viewport_menu()
	assert_int(popup.item_count).is_equal(7)  # T-282 added the wiring scheme
	assert_str(popup.get_item_text(5)).is_equal("Notes")
	# Choosing Sheet properties… in the menu opens the dialog for the shown sheet.
	menu.id_pressed.emit(menu.get_item_id(0))
	assert_bool(await _wait(func() -> bool: return page.properties_dialog().visible)).is_true()
	page.properties_dialog().hide()
	for window: Window in [page.properties_dialog(), page.options_dialog(), page.title_block_dialog()]:
		assert_bool(page.windows().has(window)).is_true()
		assert_bool(page.is_ancestor_of(window)).is_true()


func test_sheet_properties_edit_the_user_fields_and_show_the_derived_ones_read_only() -> void:
	var page := await _page()
	await page.open_sheet_properties()
	var dialog := page.properties_dialog()
	assert_bool(dialog.visible).is_true()
	var edits := dialog.field_edits()
	assert_array(edits.keys()).contains_exactly(["legal_owner", "drawn_by", "approved_by"])
	assert_str((edits["drawn_by"] as LineEdit).text).is_equal("A. Drafter")
	var derived := dialog.derived_grid()
	var values := PackedStringArray()
	for child in derived.get_children():
		if child is LineEdit:
			assert_bool((child as LineEdit).editable).is_false()
			values.append((child as LineEdit).text)
	assert_array(Array(values)).contains_exactly(["Plan 1", "4", "1", "2026-11-02", "Stretch"])
	(edits["approved_by"] as LineEdit).text = "  C. Approver "
	(edits["drawn_by"] as LineEdit).text = ""
	var reply := await dialog.apply()
	assert_str(reply.type).is_equal("res")
	var params: Dictionary = _methods("sheet.set")[0]["params"]
	assert_dict(params["fields"]).is_equal({"custom.kept": "kept", "approved_by": "C. Approver"})
	assert_bool(dialog.visible).is_false()
	# The change persists: a second opening reads it back.
	await page.open_sheet_properties()
	assert_str((dialog.field_edits()["approved_by"] as LineEdit).text).is_equal("C. Approver")
	assert_str((dialog.field_edits()["drawn_by"] as LineEdit).text).is_empty()
	dialog.hide()


func test_sheet_properties_add_edit_and_remove_revision_rows() -> void:
	var page := await _page()
	await page.open_sheet_properties()
	var dialog := page.properties_dialog()
	assert_int(dialog.revision_rows().size()).is_equal(1)
	dialog.add_revision()
	dialog.add_revision()
	assert_int(dialog.revision_rows().size()).is_equal(3)
	assert_str((dialog.revision_rows()[1]["rev"] as LineEdit).text).is_equal("2")
	assert_str((dialog.revision_rows()[2]["rev"] as LineEdit).text).is_equal("3")
	(dialog.revision_rows()[1]["date"] as LineEdit).text = "2026-12-01"
	(dialog.revision_rows()[1]["description"] as LineEdit).text = "Levels revised"
	(dialog.revision_rows()[0]["by"] as LineEdit).text = "XY"
	dialog.remove_revision(2)
	await _frames(1)
	assert_int(dialog.revision_rows().size()).is_equal(2)
	await dialog.apply()
	var rows: Array = _methods("sheet.set")[0]["params"]["revisions"]
	assert_array(rows).is_equal([
		{"rev": "1", "date": "2026-11-02", "description": "First issue", "by": "XY"},
		{"rev": "2", "date": "2026-12-01", "description": "Levels revised", "by": ""},
	])
	await page.open_sheet_properties()
	assert_int(dialog.revision_rows().size()).is_equal(2)
	assert_str((dialog.revision_rows()[1]["description"] as LineEdit).text).is_equal("Levels revised")
	dialog.hide()


func test_a_revision_row_without_an_iso_date_is_refused_in_the_dialog() -> void:
	var built := SheetPropertiesDialog.build_params("s-1", {}, {}, [{"rev": "A", "date": "1.12.2026"}])
	assert_bool(bool(built["ok"])).is_false()
	assert_str(String(built["error"])).contains("YYYY-MM-DD")
	built = SheetPropertiesDialog.build_params("s-1", {}, {}, [{"rev": "", "date": "2026-12-01"}])
	assert_bool(bool(built["ok"])).is_false()
	built = SheetPropertiesDialog.build_params("s-1", {"a": "1"}, {"a": " ", "b": "2"}, [])
	assert_dict(built["params"]).is_equal({"sheet_id": "s-1", "fields": {"b": "2"}, "revisions": []})


func test_a_refused_sheet_set_keeps_the_dialog_open_with_the_reason() -> void:
	var page := await _page()
	await page.open_sheet_properties()
	var dialog := page.properties_dialog()
	_replies["sheet.set"] = _envelope("err", {}, {"code": "E_INVALID_PARAMS", "message": "sheet.fields"})
	await dialog.apply()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.error_label().visible).is_true()
	assert_str(dialog.error_label().text).is_not_empty()
	dialog.hide()


func test_the_preferred_scales_are_one_two_or_five_times_a_power_of_ten() -> void:
	for scale_n: int in [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]:
		assert_bool(ViewportOptionsDialog.preferred_scale(scale_n)).append_failure_message(str(scale_n)).is_true()
	for scale_n: int in [0, 3, 25, 250, 750, 1250, 2500, 3000]:
		assert_bool(ViewportOptionsDialog.preferred_scale(scale_n)).append_failure_message(str(scale_n)).is_false()


func test_viewport_options_send_the_scale_base_map_context_and_legend_and_keep_other_options() -> void:
	var page := await _page()
	await page.open_viewport_options("v1")
	var dialog := page.options_dialog()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.scale_box().visible).is_true()
	assert_bool(dialog.notes_edit().visible).is_false()
	assert_bool(dialog.scale_warning().visible).is_false()
	dialog.scale_box().value = 250
	assert_bool(dialog.scale_warning().visible).is_true()
	assert_str(dialog.scale_warning().text).contains("1:250")
	assert_float(dialog.get_contents_minimum_size().y).is_less(600.0)
	dialog.scale_box().value = 500
	assert_bool(dialog.scale_warning().visible).is_false()
	dialog.base_map_box().button_pressed = true
	dialog.context_box("water").button_pressed = true
	dialog.context_box("buildings").button_pressed = true
	dialog.legend_box().button_pressed = false
	var reply := await dialog.apply()
	assert_str(reply.type).is_equal("res")
	var params: Dictionary = _methods("viewport.set")[0]["params"]
	assert_dict(params).is_equal({"sheet_id": "s-1", "viewport_id": "v1", "scale_n": 500, "options": {
		"base_map": true, "basemap_style": "x", "context": "buildings,water", "legend": false}})
	# The change persists: a second opening reads it back.
	await page.open_viewport_options("v1")
	assert_float(dialog.scale_box().value).is_equal(500.0)
	assert_bool(dialog.base_map_box().button_pressed).is_true()
	assert_bool(dialog.context_box("water").button_pressed).is_true()
	assert_bool(dialog.context_box("vegetation").button_pressed).is_false()
	assert_bool(dialog.legend_box().button_pressed).is_false()
	# A preferred scale is still sent at 1:250: the warning never refuses it.
	dialog.scale_box().value = 250
	dialog.legend_box().button_pressed = true
	await dialog.apply()
	params = _methods("viewport.set")[1]["params"]
	assert_int(int(params["scale_n"])).is_equal(250)
	assert_bool((params["options"] as Dictionary).has("legend")).is_false()
	dialog.hide()


func test_viewport_options_edit_a_notes_viewports_text() -> void:
	var page := await _page()
	await page.open_viewport_options("v2")
	var dialog := page.options_dialog()
	assert_bool(dialog.notes_edit().visible).is_true()
	assert_bool(dialog.scale_box().is_visible_in_tree()).is_false()
	assert_bool(dialog.base_map_box().visible).is_false()
	assert_bool(dialog.legend_box().visible).is_false()
	assert_str(dialog.notes_edit().text).is_equal("Old notes")
	# The wrapping caption has a width, so the dialog stays short enough for its buttons to show at 1280 x 800.
	assert_float(dialog.get_contents_minimum_size().y).is_less(600.0)
	var text := "General notes.\n\n- Levels in metres.\n- Stations in metres.\n\n1. Read with the cross-sections."
	dialog.notes_edit().text = text
	await dialog.apply()
	var params: Dictionary = _methods("viewport.set")[0]["params"]
	assert_dict(params).is_equal({"sheet_id": "s-1", "viewport_id": "v2", "options": {"text": text}})
	await page.open_viewport_options("v2")
	assert_str(dialog.notes_edit().text).is_equal(text)
	dialog.notes_edit().text = "x".repeat(ViewportOptionsDialog.MAX_NOTE_CHARS + 1)
	var refused := await dialog.apply()
	assert_object(refused).is_null()
	assert_int(_methods("viewport.set").size()).is_equal(1)
	assert_bool(dialog.error_label().visible).is_true()
	dialog.hide()


func test_new_viewport_notes_adds_a_notes_viewport_and_opens_its_options() -> void:
	var page := await _page()
	var reply := await page.add_notes_viewport()
	assert_str(reply.type).is_equal("res")
	var params: Dictionary = _methods("viewport.add")[0]["params"]
	assert_str(String(params["sheet_id"])).is_equal("s-1")
	var viewport: Dictionary = params["viewport"]
	assert_str(String(viewport["kind"])).is_equal("notes")
	assert_dict(viewport["options"]).is_equal({"text": ""})
	assert_int((viewport["rect"] as Array).size()).is_equal(4)
	var dialog := page.options_dialog()
	assert_bool(dialog.visible).is_true()
	assert_str(String(dialog.chosen_viewport().get("id", ""))).is_equal("v3")
	assert_bool(dialog.notes_edit().visible).is_true()
	dialog.hide()


func test_a_new_notes_viewport_fits_a_small_sheet() -> void:
	assert_array(SheetsPage.notes_rect(Vector2(841.0, 594.0))).is_equal([25.0, 15.0, 170.0, 60.0])
	var small := SheetsPage.notes_rect(Vector2(210.0, 297.0))
	assert_float(float(small[2])).is_equal_approx(63.0, 1e-9)
	assert_float(float(small[3])).is_equal_approx(60.0, 1e-9)


func test_with_no_sheet_shown_the_strip_says_to_show_one() -> void:
	var session := SheetsSession.new()
	session.set_request_override(_stub)
	add_child(session)
	auto_free(session)
	var page := SheetsPage.new()
	add_child(page)
	auto_free(page)
	page.setup(session)
	await page.open_sheet_properties()
	assert_bool(page.properties_dialog().visible).is_false()
	assert_object(await page.add_notes_viewport()).is_null()
	assert_int(_methods("viewport.add").size()).is_equal(0)
