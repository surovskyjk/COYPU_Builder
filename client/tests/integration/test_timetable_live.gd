extends GdUnitTestSuite
## A timetable in the whole app against the real backend (T-311, criteria 3 and 4): a line from a run, trips every ten minutes, a typed cell and
## its undo, duties, the check's numbers, and the trips from 7:00 to 8:00 as trains.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 30.0
const _FIXTURE := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _MAIN := "res://scene/main.tscn"


func before() -> void:
	Backend.start()
	assert_bool(await _until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)).is_true()


func after() -> void:
	Backend.shutdown()
	Session._drop_project_caches()
	Origin.clear_base_point()


func _until(condition: Callable, seconds := _WAIT_SEC) -> bool:
	var deadline := Time.get_ticks_msec() + int(seconds * 1000.0)
	while not bool(condition.call()) and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return bool(condition.call())


func test_a_timetable_is_typed_checked_undone_and_played() -> void:
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	var main: Node = auto_free((load(_MAIN) as PackedScene).instantiate())
	get_tree().root.add_child(main)
	assert_bool(await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(_FIXTURE).simplify_path())).is_true()
	assert_bool(await _until(func() -> bool: return main.is_scene_ready() and main.playback() != null, _READY_TIMEOUT_SEC * 4.0)).is_true()
	if main.playback() == null:
		return
	var editor: TimetableEditor = main.run_plans().timetable()
	var panel := editor.panel()
	var store := editor.store()
	assert_array(_calls_before_it_is_shown(store)).is_empty()
	main.shell().select_bottom_tab(TimetableEditor.TAB)
	assert_bool(await _until(func() -> bool: return store.sent("timetable.list") > 0 and store.is_idle())).is_true()
	assert_str(panel.empty_text()).is_not_empty()

	# A timetable, and a line with the stops of the run.
	await panel.make_timetable("Summer")
	assert_object(store.data).is_not_null()
	var line: TimetableLineDialog = panel.dialogs()[1]
	assert_bool(line.visible).is_true()
	line._runs[0].select(1)
	await line.fill_from_run()
	assert_str(line.error_text()).is_empty()
	assert_bool(await line.submit()).override_failure_message(line.error_text()).is_true()
	await store.drained()
	assert_int(panel.line_sheet.stops().size()).override_failure_message(panel.said_text()).is_greater_equal(2)
	assert_object(store.data.direction_of(panel.line_id(), 0).get("run")).is_not_null()

	# Trips from 6:00 to 9:00 every ten minutes.
	var add: AddTripsDialog = panel.dialogs()[3]
	add.open(panel.line_sheet)
	add.fields()[1].text = "9:00"
	assert_bool(await add.submit()).override_failure_message(add.error_text()).is_true()
	await store.drained()
	assert_int(store.data.trips.size()).is_equal(19)
	assert_str(panel.said_text()).not_contains("not stored")

	# One typed cell, one step of undo.
	var grid := panel.grid()
	var cell := Vector2i(LineSheet.FIXED + 1, LineSheet.new(store).frozen_rows())
	assert_str(grid.model().text(cell)).is_equal("6:10")
	grid.go_to(cell)
	grid.grab_focus()
	grid.begin_edit("612", true)
	grid.end_edit(Vector2i.DOWN)
	await store.drained()
	assert_str(grid.model().text(cell)).is_equal("6:12")
	var undo := InputEventKey.new()
	undo.keycode = KEY_Z
	undo.physical_keycode = KEY_Z
	undo.ctrl_pressed = true
	undo.pressed = true
	get_tree().root.push_input(undo)
	assert_bool(await _until(func() -> bool: return grid.model().text(cell) == "6:10")).is_true()
	assert_int(store.data.trips.size()).is_equal(19)

	# The same panel in the window, where the keys of undo work too, and back.
	editor.toggle_window()
	assert_bool(editor.window().visible and editor.window().is_ancestor_of(panel)).is_true()
	grid.go_to(cell)
	grid.commit([[cell, "6:13"]])
	await store.drained()
	editor.window()._input(undo)
	assert_bool(await _until(func() -> bool: return grid.model().text(cell) == "6:10")).is_true()
	editor.toggle_window()
	assert_bool(editor.window().visible).is_false()
	assert_bool(panel.is_visible_in_tree()).is_true()

	# Duties, and the numbers under the table.
	var duties: DutiesDialog = panel.dialogs()[5]
	duties.open("W", panel.line_id())
	await duties.read()
	assert_str(duties.error_text()).is_empty()
	assert_bool(await duties.submit()).is_true()
	await store.drained()
	assert_int(store.data.blocks.size()).is_greater(0)
	assert_int(panel.tab()).is_equal(TimetablePanel.VEHICLE_TAB)
	assert_int(panel.vehicle_sheet.free_count()).is_equal(0)
	assert_bool(await _until(func() -> bool: return int(store.summary("W").get("trips", 0)) == 19 and int(store.summary("W")["blocks"]) > 0)).is_true()
	assert_str(panel.numbers_text()).contains("19 trips")

	# Criterion 4: from 7:00 to before 8:00 depart six trips.
	var shown: ShowTrainsDialog = panel.dialogs()[6]
	shown.open("W")
	assert_bool(await shown.submit()).override_failure_message(shown.error_text()).is_true()
	assert_bool(await _until(func() -> bool: return main.run_plans().is_playing())).is_true()
	assert_int(main.run_plans().playback().trains().size()).is_equal(6)
	assert_that(main.shell().bottom_tab()).is_equal(RunPlansEditor.TAB)
	assert_bool(main.run_plans().panel().view().line_count() == 6).is_true()

	# A file both ways.
	var files: TimetableFilesDialog = panel.dialogs()[8]
	for format: String in ["csv", "xlsx", "gtfs"]:
		files.open_export(panel.line_id(), "W")
		files.format_option().select(TimetableFilesDialog.FORMATS.find(format))
		var path: String = ProjectSettings.globalize_path("user://timetable_live") + TimetableFilesDialog.ENDINGS[format]
		files.path_field().text = path
		assert_bool(await files.submit()).override_failure_message("%s: %s" % [format, files.error_text()]).is_true()
		files.open_import()
		await files._on_file(path)
		assert_bool(files._replace.button_pressed).override_failure_message("an export of the open timetable goes into it").is_true()
		files._replace.button_pressed = false
		assert_bool(await files.submit()).override_failure_message("%s: %s %s" % [format, files.error_text(), files.told()]).is_true()
		assert_bool(await _until(func() -> bool: return store.is_idle() and store.data.trips.size() == 19)).is_true()
	assert_int(store.entries().size()).is_equal(4)
	# Into the open timetable: the same file again changes nothing, and says so.
	files.open_import()
	await files._on_file(ProjectSettings.globalize_path("user://timetable_live.xlsx"))
	assert_bool(await files.submit()).is_false()
	assert_str(files.told()).contains("Added: nothing. Changed: nothing. Deleted: nothing.")
	files.hide()
	# A PDF is only written.
	files.open_export(panel.line_id(), "W")
	files.format_option().select(TimetableFilesDialog.FORMATS.find("pdf"))
	var pdf := ProjectSettings.globalize_path("user://timetable_live.pdf")
	files.path_field().text = pdf
	assert_bool(await files.submit()).override_failure_message("pdf: %s" % files.error_text()).is_true()
	assert_str(FileAccess.get_file_as_bytes(pdf).slice(0, 5).get_string_from_ascii()).is_equal("%PDF-")

	# Ctrl+S in an open cell saves the project with what is typed there.
	assert_bool(await main.shell().project_files().save_to(ProjectSettings.globalize_path("user://timetable_live.coypub"))).is_true()
	assert_bool(bool(Session.project_state().get("dirty", true))).is_false()
	panel.show_tab(TimetablePanel.LINE_TAB)
	var typed := Vector2i(LineSheet.FIXED, panel.line_sheet.row_of(0))
	panel.grid().go_to(typed)
	panel.grid().begin_edit("5:58", true)
	var edits := store.sent("timetable.edit")
	panel.save_wanted.emit()
	assert_bool(await _until(func() -> bool: return store.sent("timetable.edit") > edits and not bool(Session.project_state().get("dirty", true)))).is_true()
	assert_bool(panel.grid().is_editing()).is_false()
	assert_str(panel.line_sheet.text(typed)).is_equal("5:58")


static func _calls_before_it_is_shown(store: TimetableStore) -> Array:
	return store._requests.keys()
