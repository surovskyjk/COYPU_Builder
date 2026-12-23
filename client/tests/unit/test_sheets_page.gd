extends GdUnitTestSuite
## The sheet page's list and its dialogs (T-221 A, contract 2, against a stub backend): the page's windows live in the tree, New sheet
## sends `sheet.create` with the dialog's choices and opens the new sheet, the list's menu renames, deletes and moves sheets, and several
## sheets can be selected for an export of the selection; the zoom readout reads on the page's backdrop.

var _sent: Array[Dictionary] = []
var _replies := {}  # method -> IpcEnvelope


func before_test() -> void:
	_sent.clear()
	_replies.clear()


func _envelope(type: String, result: Variant, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


func _list() -> Dictionary:
	var sheets: Array = []
	for index in 3:
		var id := "s-%d" % (index + 1)
		sheets.append({"id": id, "number": index + 1, "title": "Sheet %d" % (index + 1), "position": index, "template": "t",
			"template_name": "A1 landscape", "viewports": 1, "stale": false})
	return {"sets": [{"id": "set-1", "name": "Stretch", "fields": {}, "sheets": sheets}]}


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if _replies.has(method):
		return _replies[method]
	match method:
		"sheet_set.list":
			return _envelope("res", _list())
		"drawing.templates":
			return _envelope("res", {"templates": [
				{"hash": "h-a1", "kind": "sheet", "name": "A1 landscape", "builtin": true, "paper": "A1"},
				{"hash": "h-a3", "kind": "sheet", "name": "A3 landscape", "builtin": true, "paper": "A3"},
				{"hash": "h-style", "kind": "drawing_style", "name": "Track drawings", "builtin": true},
			]})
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
	await _frames(2)
	return page


func test_the_pages_windows_are_in_the_tree_so_none_is_left_an_orphan() -> void:
	var page := await _page()
	for window: Window in page.windows():
		assert_bool(window.is_inside_tree()).append_failure_message(String(window.name)).is_true()
		assert_bool(page.is_ancestor_of(window)).append_failure_message(String(window.name)).is_true()


func test_new_sheet_sends_the_dialogs_title_template_and_style_and_opens_the_new_sheet() -> void:
	var page := await _page()
	page.open_new_sheet("")
	await _frames(4)
	var dialog := page.new_sheet_dialog()
	assert_bool(dialog.visible).is_true()
	var fields := page.new_sheet_fields()
	var template := fields["template"] as OptionButton
	var style := fields["style"] as OptionButton
	assert_int(template.item_count).is_equal(2)
	assert_int(style.item_count).is_equal(1)
	template.select(1)
	(fields["title"] as LineEdit).text = "  Junction detail "
	var opened: Array[String] = []
	page.sheet_requested.connect(func(sheet_id: String) -> void: opened.append(sheet_id))
	_replies["sheet.create"] = _envelope("res", {"sheet_id": "s-new"})
	await page.create_sheet()
	var params: Dictionary = _methods("sheet.create")[0]["params"]
	assert_dict(params).is_equal({"sheet_set_id": "set-1", "title": "Junction detail", "template": "h-a3", "style": "h-style"})
	assert_array(opened).contains_exactly(["s-new"])
	assert_bool(dialog.visible).is_false()


func test_a_refused_new_sheet_keeps_the_dialog_open_with_the_reason() -> void:
	var page := await _page()
	page.open_new_sheet("set-1")
	await _frames(4)
	_replies["sheet.create"] = _envelope("err", {}, {"code": "E_INVALID_PARAMS", "message": "title"})
	await page.create_sheet()
	var error := page.new_sheet_fields()["error"] as Label
	assert_bool(error.visible).is_true()
	assert_str(error.text).is_not_empty()
	assert_bool(page.new_sheet_dialog().visible).is_true()
	page.new_sheet_dialog().hide()


func test_the_lists_menu_renames_deletes_and_moves_a_sheet() -> void:
	var page := await _page()
	var list := page.sheet_list()
	list.set_shown("s-2")
	await page.submit_prompt(SheetList.ACTION_RENAME, list.selected_target(), "Plan north")
	assert_dict(_methods("sheet.set")[0]["params"]).is_equal({"sheet_id": "s-2", "title": "Plan north"})
	list.run_action(SheetList.ACTION_MOVE_UP)
	await _frames(3)
	assert_dict(_methods("sheet.reorder")[0]["params"]).is_equal({"sheet_set_id": "set-1", "sheet_ids": ["s-2", "s-1", "s-3"]})
	await page.delete_target(list.selected_target())
	assert_dict(_methods("sheet.delete")[0]["params"]).is_equal({"sheet_id": "s-2"})


func test_several_sheets_can_be_selected_for_an_export_of_the_selection() -> void:
	var page := await _page()
	var list := page.sheet_list()
	assert_int(list.select_mode).is_equal(Tree.SELECT_MULTI)
	list.set_shown("s-1")
	list.row_of("s-3").select(SheetList.COLUMN_TITLE)
	assert_array(Array(list.selected_sheet_ids())).contains_exactly(["s-1", "s-3"])
	# A refresh of the list keeps both selected.
	list.refresh()
	assert_array(Array(list.selected_sheet_ids())).contains_exactly(["s-1", "s-3"])
	# Showing a sheet selects it alone, the whole row.
	list.set_shown("s-2")
	assert_array(Array(list.selected_sheet_ids())).contains_exactly(["s-2"])
	for column in list.columns:
		assert_bool(list.row_of("s-2").is_selected(column)).is_true()
	# A click selects one cell; the row follows it, and a click that deselects it clears the row.
	var row := list.row_of("s-1")
	row.select(SheetList.COLUMN_STATE)
	list.multi_selected.emit(row, SheetList.COLUMN_STATE, true)
	assert_bool(row.is_selected(SheetList.COLUMN_TITLE)).is_true()
	assert_bool(row.is_selected(SheetList.COLUMN_STATE)).is_true()
	row.deselect(SheetList.COLUMN_STATE)
	list.multi_selected.emit(row, SheetList.COLUMN_STATE, false)
	assert_bool(row.is_selected(SheetList.COLUMN_TITLE)).is_false()
	assert_array(Array(list.selected_sheet_ids())).contains_exactly(["s-2"])


## T-268 contract 5 (F359): a set's or a sheet's name too long for the list is cut with an ellipsis, its tooltip holds it whole, and the
## sheet's number leads its row; the set's tooltip counts its sheets with a plural form.
func test_a_long_name_is_cut_with_an_ellipsis_and_its_tooltip_holds_it_whole() -> void:
	var page := await _page()
	var list := page.sheet_list()
	var set_row := list.get_root().get_first_child()
	var sheet_row := list.row_of("s-2")
	for row: TreeItem in [set_row, sheet_row]:
		assert_int(row.get_text_overrun_behavior(SheetList.COLUMN_TITLE)).is_equal(TextServer.OVERRUN_TRIM_ELLIPSIS)
	assert_str(set_row.get_tooltip_text(SheetList.COLUMN_TITLE)).contains("Stretch")
	assert_str(set_row.get_tooltip_text(SheetList.COLUMN_TITLE)).contains(tr_n("%s sheet", "%s sheets", 3) % Fmt.count(3, true))
	assert_str(SheetList.set_tooltip({"name": "One", "sheets": [{}]})).ends_with(tr_n("%s sheet", "%s sheets", 1) % Fmt.count(1, true))
	assert_str(SheetList.set_tooltip({"name": "One", "sheets": [{}]})).ends_with(": 1 sheet")
	assert_str(sheet_row.get_tooltip_text(SheetList.COLUMN_TITLE)).contains(SheetList.sheet_label({"number": 2, "title": "Sheet 2"}))
	assert_str(sheet_row.get_text(SheetList.COLUMN_TITLE)).starts_with(Fmt.count(2, true) + " ·")


## T-268 contract 7 (F360): a set's menu offers Regenerate…, a sheet's does not; it asks the editor for that set.
func test_a_sets_menu_offers_regenerate_and_asks_for_the_set() -> void:
	var page := await _page()
	var list := page.sheet_list()
	assert_array(SheetList.enabled_actions({"kind": "set", "id": "set-1", "set": "set-1"}, true, -1, 0)).contains([SheetList.ACTION_REGENERATE])
	assert_array(SheetList.enabled_actions({"kind": "sheet", "id": "s-1", "set": "set-1"}, true, 0, 3)).not_contains([SheetList.ACTION_REGENERATE])
	assert_str(String(SheetList.action_labels()[SheetList.ACTION_REGENERATE])).is_equal("Regenerate…")
	var asked: Array[String] = []
	page.regenerate_requested.connect(func(set_id: String) -> void: asked.append(set_id))
	list.deselect_all()
	list.get_root().get_first_child().select(SheetList.COLUMN_TITLE)
	list.run_action(SheetList.ACTION_REGENERATE)
	assert_array(asked).contains_exactly(["set-1"])


## The zoom readout sits on the page's backdrop, which no preset colours: it wears the buttons' face beside it, so it reads in every preset.
func test_the_zoom_readout_wears_the_buttons_face_so_it_reads_on_the_backdrop() -> void:
	var page := await _page()
	var label := page.toolbar().get_node("Zoom") as Label
	assert_bool(label.has_theme_stylebox_override(&"normal")).is_true()
	assert_object(label.get_theme_stylebox(&"normal")).is_same(page.get_theme_stylebox(&"normal", &"Button"))
	assert_that(label.get_theme_color(&"font_color")).is_equal(page.get_theme_color(&"font_color", &"Button"))


## F390: the readout names a zoom before any sheet is shown, so it is not empty while a dialog is open over the page.
func test_the_zoom_readout_is_never_empty() -> void:
	var bare := SheetsPage.new()
	add_child(bare)
	auto_free(bare)
	assert_str(bare.zoom_label().text).is_not_empty()
	var page := await _page()
	assert_bool(page.canvas().has_sheet()).is_false()
	assert_str(page.zoom_label().text).ends_with("%")
	page.open_new_sheet("set-1")
	await _frames(2)
	assert_bool(page.new_sheet_dialog().visible).is_true()
	assert_str(page.zoom_label().text).ends_with("%")
	page.new_sheet_dialog().hide()


## F359: the two states of a sheet share one icon column; its tooltip says each of them.
func test_a_sheets_state_is_an_icon_whose_tooltip_names_it() -> void:
	var page := await _page()
	var list := page.sheet_list()
	var row := list.row_of("s-2")
	assert_int(list.columns).is_equal(2)
	assert_object(row.get_icon(SheetList.COLUMN_STATE)).is_null()
	list._show_state(row, 0, true)
	assert_object(row.get_icon(SheetList.COLUMN_STATE)).is_same(SheetList.STALE_ICON)
	assert_str(row.get_tooltip_text(SheetList.COLUMN_STATE)).is_equal(SheetList.state_tooltip(0, true))
	list._show_state(row, 3, false)
	assert_object(row.get_icon(SheetList.COLUMN_STATE)).is_same(SheetList.UNPLACED_ICON)
	assert_str(row.get_tooltip_text(SheetList.COLUMN_STATE)).is_equal("3 labels could not be placed")
	assert_str(SheetList.state_tooltip(1, true)).is_equal("1 label could not be placed\n" + SheetList.state_tooltip(0, true))
	assert_str(SheetList.state_tooltip(0, false)).is_empty()


## The list's edge is dragged to a width, which is told once the button is released; the toolbar keeps its least width whatever is
## asked, and a double click brings the default back.
func test_dragging_the_lists_edge_changes_its_width_and_keeps_the_toolbar_whole() -> void:
	var page := await _page()
	var chosen: Array[float] = []
	page.list_width_chosen.connect(func(width: float) -> void: chosen.append(width))
	var before := page.side_panel().size.x
	assert_float(before).is_equal(SheetsPage.LIST_W_PX)
	var edge := page.side_edge()
	_drag_edge(edge, 70.0)
	assert_float(page.side_panel().size.x).is_equal_approx(before + 70.0, 0.5)
	assert_array(chosen).has_size(1)
	assert_float(chosen[0]).is_equal_approx(before + 70.0, 0.5)
	_drag_edge(edge, 5000.0)
	assert_float(page.canvas_fit_area().size.x).is_greater_equal(page.toolbar().get_combined_minimum_size().x - 0.5)
	assert_float(chosen[1]).is_equal_approx(page.side_panel().size.x, 0.5)
	_drag_edge(edge, -5000.0)
	assert_float(page.side_panel().size.x).is_equal(maxf(SheetsPage.LIST_LEAST_W_PX, page.side_panel().get_combined_minimum_size().x))
	var click := InputEventMouseButton.new()
	click.button_index = MOUSE_BUTTON_LEFT
	click.pressed = true
	click.double_click = true
	edge.gui_input.emit(click)
	assert_float(page.side_panel().size.x).is_equal(SheetsPage.LIST_W_PX)
	assert_float(chosen.back()).is_equal(0.0)


func _drag_edge(edge: Control, by: float) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	edge.gui_input.emit(press)
	var motion := InputEventMouseMotion.new()
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT
	motion.position = Vector2(by, 4.0)
	edge.gui_input.emit(motion)
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	edge.gui_input.emit(release)


## The dragged width is the user's: it is written to the settings and read again; a width that is no number is ignored.
func test_the_lists_width_is_kept_in_the_user_settings() -> void:
	var path := "user://test_sheet_list_settings.cfg"
	var settings := UserSettings.new(path)
	assert_float(settings.sheet_list_width()).is_equal(0.0)
	settings.set_sheet_list_width(NAN)
	settings.set_sheet_list_width(-3.0)
	assert_float(settings.sheet_list_width()).is_equal(0.0)
	settings.set_sheet_list_width(345.0)
	assert_bool(settings.save()).is_true()
	assert_float(UserSettings.new(path).sheet_list_width()).is_equal(345.0)
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
