extends TourLiveSuite
## Lesson 6 of the tutorial (T-323, acceptance criterion 1): sheets, a legend, a PDF and an IFC file, with real clicks, then with
## *Show me*.


func _file(file_name: String) -> String:
	DirAccess.make_dir_recursive_absolute("user://t323")
	return ProjectSettings.globalize_path("user://t323/%s" % file_name)


func _show_sheet() -> void:
	var page: SheetsPage = main.sheets_editor().page()
	var list := page.sheet_list()
	await until(func() -> bool: return page.canvas().has_sheet())
	var close: Button = main.sheets_editor().generation_dialog().get_cancel_button()
	var wanted: Dictionary = tour().registry().find(["sheets.list"], get_window())
	assert_object(wanted["control"]).append_failure_message("the open dialog's own button is what to press first").is_same(close)
	await press(close)
	await frames(10)
	assert_bool(main.sheets_editor().generation_dialog().visible).is_false()
	if not list.is_visible_in_tree():
		await command(Ribbon.CMD_SHEETS)
		await frames(10)
	await until(func() -> bool: return page.canvas().has_sheet())  # the list is filled again as the first sheet comes
	await frames(30)
	var row := list.get_root().get_first_child().get_first_child().get_next()
	await click_row(list, row, true)


func _key_plan() -> void:
	var page: SheetsPage = main.sheets_editor().page()
	await until(func() -> bool: return page.canvas().has_sheet())
	await press(page.edit_button())
	await choose(page.edit_button().get_popup(), "New viewport")
	await choose(page.new_viewport_menu(), "Key plan")
	await frames(5)
	var from := (await ring_centre()) - Vector2(80.0, 60.0)
	await drag(from, Vector2(160.0, 120.0), MOUSE_BUTTON_LEFT, MOUSE_BUTTON_MASK_LEFT)


func test_the_lesson_goes_on_by_itself_as_each_step_is_done(timeout := 900000) -> void:
	await open_scene()
	await make_practice("drawings_and_exports")
	if is_failure():
		return
	var sheets: SheetsEditor = main.sheets_editor()
	var ifc := shell().ifc_export_dialog()
	await walk("drawings_and_exports", {
		"generate": func() -> void: await command(Ribbon.CMD_SHEETS_GENERATE),
		"sheets": func() -> void:
			await until(func() -> bool: return not String(sheets.generation_dialog().collect_form().get("drawing_set", "")).is_empty())
			await frames(10)
			await press(sheets.generation_dialog().get_ok_button()),
		"show": _show_sheet,
		"key_plan": _key_plan,
		"export": func() -> void: await command(Ribbon.CMD_SHEETS_EXPORT),
		"pdf": func() -> void:
			sheets.export_dialog().path_field().text = _file("tram.pdf")
			await press(sheets.export_dialog().get_ok_button()),
		"ifc": func() -> void:
			sheets.export_dialog().hide()
			await frames(5)
			shell().ribbon().set_active_tab(Ribbon.TAB_MODEL)
			await frames(5)
			await press(shell().ribbon().menu(&"ifc"))
			await choose(shell().ifc_menu(), "Export IFC"),
		"write": func() -> void:
			ifc.path_field().text = _file("tram.ifc")
			await frames(10)
			await press(ifc.get_ok_button()),
	})
	assert_bool(FileAccess.file_exists("user://t323/tram.pdf")).is_true()
	assert_bool(FileAccess.file_exists("user://t323/tram.ifc")).is_true()
	ifc.hide()
	# The dialogs the lesson pointed into gave up their hold on all clicks for the card. Closed, they have it back.
	var made: SetGenerationDialog = main.sheets_editor().generation_dialog()
	assert_bool(made.visible).is_false()
	assert_bool(made.exclusive).is_true()


func test_show_me_does_every_step(timeout := 900000) -> void:
	await start_over_in_czech()
	await make_practice("drawings_and_exports")
	if is_failure():
		return
	await walk("drawings_and_exports", {}, true)
	assert_bool(main.sheets_editor().export_dialog().overwrite_check().button_pressed).append_failure_message("the user's next export would replace files").is_false()
	assert_bool(FileAccess.file_exists("user://tutorial/tram.ifc")).is_true()
	shell().ifc_export_dialog().hide()
