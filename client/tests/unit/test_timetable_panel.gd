extends GdUnitTestSuite
## The timetable's panel with its two tabs, choices, issues, numbers and dialogs (T-311 B, criterion 3), against [TimetableFixture]'s backend.

var _backend: TimetableFixture
var _store: TimetableStore
var _panel: TimetablePanel


func _open(dto := {}) -> void:
	_backend = TimetableFixture.new()
	if dto.is_empty():
		_store = auto_free(TimetableStore.new())
		_store.requester = _backend.request
	else:
		_store = auto_free(_backend.store_of(dto))
	add_child(_store)
	_panel = auto_free(TimetablePanel.new())
	_panel.setup(_store)
	_panel.size = Vector2(1100.0, 420.0)
	add_child(_panel)
	await _store.refresh()
	await get_tree().process_frame


func _idle() -> void:
	await _store.drained()
	while not _store.is_idle():
		await get_tree().process_frame


func _checked() -> void:
	await _store.check()


func test_an_empty_project_leads_to_a_timetable_and_its_line() -> void:
	await _open()
	assert_str(_panel.empty_text()).is_not_empty()
	assert_bool(_panel.grid().visible).is_false()
	await _panel.make_timetable("Summer")
	assert_array(_backend.sent("timetable.set")[0]["timetable"]["day_types"].map(func(day: Dictionary) -> String: return day["code"])).is_equal(["W", "Sa", "Su"])
	assert_str(_store.data.name).is_equal("Summer")
	var line: TimetableLineDialog = _panel.dialogs()[1]
	line.open_new()
	line.stops_field().text = "Mill"
	assert_bool(await line.submit()).is_false()
	assert_str(line.error_text()).is_not_empty()
	line.stops_field().text = "Mill\nPark; 2; 20\nHill; 1:30"
	line.number_field().text = "7"
	assert_bool(await line.submit()).is_true()
	await _idle()
	assert_str(_panel.empty_text()).is_empty()
	assert_bool(_panel.grid().visible).is_true()
	assert_int(_panel.line_sheet.stops().size()).is_equal(3)
	assert_int(_store.data.lines[0]["directions"].size()).is_equal(2)
	assert_array(_backend.sent("timetable.edit")).has_size(1)
	# The same number again is refused in the dialog.
	line.open_new()
	line.number_field().text = "7"
	line.stops_field().text = "A\nB; 2"
	assert_bool(await line.submit()).is_false()


func test_the_choices_and_the_tabs_show_their_table() -> void:
	await _open(TimetableFixture.timetable())
	assert_object(_panel.grid().model()).is_same(_panel.line_sheet)
	_panel.show_line("line-7", 1, "W")
	assert_int(_panel.direction()).is_equal(1)
	assert_str(_panel.grid().model().text(Vector2i(0, 3))).is_equal("Stop 4")
	_panel.show_tab(TimetablePanel.VEHICLE_TAB)
	assert_object(_panel.grid().model()).is_same(_panel.vehicle_sheet)
	assert_str(_panel.day()).is_equal("W")
	_panel.show_tab(TimetablePanel.LINE_TAB)
	assert_int(_panel.direction()).is_equal(1)
	await _checked()
	assert_str(_panel.numbers_text()).is_equal("6 trips · 2 vehicles · 12.5 h")
	assert_str(_panel._numbers.tooltip_text).starts_with("W: 6 trips · 2 vehicles · 0 duties · 12.5 h · 1,234.0 km".replace("1,234.0", Fmt.number(1234.0, 1)))


## Issues stand beside the table and mark their cells; a click goes to the cell, in the tab, direction and day it is in.
func test_a_click_on_an_issue_goes_to_its_cell() -> void:
	var dto := TimetableFixture.timetable()
	dto["blocks"] = [TimetableFixture.duty("b1", "1", ["t0-0", "t0-1"])]
	await _open(dto)
	var issue := {"key": "", "args": {}, "message": "the trip is faster than its run", "severity": "warning", "trip_id": "t1-2", "block_id": null, "stop_index": 2,
		"day_type": null}
	_backend.issues = [issue, issue.merged({"severity": "error", "message": "the layover is short", "trip_id": "t0-1", "block_id": "b1", "stop_index": null,
		"day_type": "W"}, true)]
	await _checked()
	assert_int(_panel.issues_list().item_count).is_equal(2)
	assert_str(_panel.issues_list().get_item_text(0)).is_equal("The trip is faster than its run")
	_panel.go_to_issue(0)
	assert_int(_panel.direction()).is_equal(1)
	assert_that(_panel.grid().cursor()).is_equal(Vector2i(LineSheet.FIXED + 2, 3 + 2))
	assert_int(_panel.line_sheet.mark(_panel.grid().cursor())).is_equal(SheetModel.MARK_WARNING)
	assert_str(_panel.said_text()).contains("faster")
	_panel.go_to_issue(1)
	assert_int(_panel.tab()).is_equal(TimetablePanel.VEHICLE_TAB)
	assert_that(_panel.grid().cursor()).is_equal(Vector2i(VehicleSheet.TRIP, _panel.vehicle_sheet.row_of_trip("t0-1")))
	assert_int(_panel.vehicle_sheet.mark(_panel.grid().cursor())).is_equal(SheetModel.MARK_ERROR)


func test_add_trips_shows_what_it_will_add_and_adds_that() -> void:
	await _open(TimetableFixture.timetable())
	var add: AddTripsDialog = _panel.dialogs()[3]
	add.open(_panel.line_sheet)
	await await_millis(400)
	assert_int(add.trips().size()).is_equal(13)
	assert_str(add.told()).contains("13 trips, numbers 7–31: 6:00, 6:10")
	add.fields()[2].text = "x"
	add.fields()[2].text_changed.emit("x")
	assert_bool(add.get_ok_button().disabled).is_true()
	assert_bool(await add.submit()).is_false()
	add.fields()[2].text = "30"
	assert_bool(await add.submit()).is_true()
	await _idle()
	assert_int(_store.data.trips.size()).is_equal(6 + 5)
	assert_array(_backend.sent("timetable.edit")).has_size(1)


func test_shift_copy_back_and_times_from_a_run() -> void:
	await _open(TimetableFixture.timetable())
	_panel.grid().go_to(Vector2i(0, 4))
	_panel.run(TimetablePanel.TRIPS_SHIFT)
	assert_str(_panel.said_text()).contains("Choose trips first")
	_panel.grid().select_range(Vector2i(LineSheet.FIXED, 4), Vector2i(LineSheet.FIXED + 1, 4))
	_panel.run(TimetablePanel.TRIPS_SHIFT)
	var shift: ShiftTripsDialog = _panel.dialogs()[4]
	assert_bool(shift.from_stop_box().visible).is_true()
	shift.by_field().text = "5 min"
	assert_bool(await shift.submit()).is_false()
	shift.by_field().text = "-5"
	assert_bool(await shift.submit()).is_true()
	await _idle()
	assert_float(_store.data.trips["t0-1"]["departure_s"]).is_equal(21900.0)
	_panel.run(TimetablePanel.TRIPS_BACK)
	assert_bool(await shift.submit()).is_true()
	await _idle()
	assert_int(_store.data.trips.size()).is_equal(8)
	# A run's times, rounded up to 10 s; as it has another number of stops, its names come too.
	var times: RunTimesDialog = _panel.dialogs()[2]
	times.open(_panel.line_sheet)
	await times.read()
	times._round.select(1)
	assert_bool(await times.submit()).is_true()
	await _idle()
	assert_array(_panel.line_sheet.stops().map(func(stop: Dictionary) -> Array: return [stop["name"], stop["run_s"]])) \
		.is_equal([["Mill", 0.0], ["Stop 2", 80.0], ["Park", 100.0]])


func test_make_duties_tells_how_many_before_it_stores_them() -> void:
	var dto := TimetableFixture.timetable()
	dto["blocks"] = [TimetableFixture.duty("b9", "9", ["t0-0"])]
	await _open(dto)
	var duties: DutiesDialog = _panel.dialogs()[5]
	duties.open("W", "line-7")
	await duties.read()
	assert_str(duties.told()).contains("1 duty for 6 trips on day type W. 1 duty that is there now is replaced.")
	assert_array(_backend.sent("timetable.edit")).is_empty()
	assert_bool(await duties.submit()).is_true()
	await _idle()
	assert_array(_store.data.blocks.keys()).is_equal(["made"])
	assert_int(_panel.tab()).is_equal(TimetablePanel.VEHICLE_TAB)


func test_show_as_trains_tells_what_has_no_run_and_takes_the_same_plan_again() -> void:
	await _open(TimetableFixture.timetable())
	var made: Array = []
	_panel.plan_made.connect(func(plan_id: String) -> void: made.append(plan_id))
	var trains: ShowTrainsDialog = _panel.dialogs()[6]
	trains.plan_ids = func() -> Array: return ["plan"]
	trains.open("W")
	trains.to_field().text = "6:00"
	assert_bool(await trains.submit()).is_false()
	trains.to_field().text = "8:00"
	assert_bool(await trains.submit()).is_true()
	assert_array(made).is_equal(["plan"])
	assert_str(_panel.said_text()).contains("5 trains from 7:00 on.").contains("1 trip has no run and is left out: 2")
	assert_bool(_backend.sent("timetable.to_plan")[0].has("plan_id")).is_false()
	await trains.submit()
	assert_str(_backend.sent("timetable.to_plan")[1]["plan_id"]).is_equal("plan")


func test_a_day_type_with_another_code_takes_its_trips_along() -> void:
	var dto := TimetableFixture.timetable()
	dto["blocks"] = [TimetableFixture.duty("b1", "1", ["t0-0"])]
	await _open(dto)
	var days: DayTypesDialog = _panel.dialogs()[7]
	days.open()
	days._list[0]["code"].text = "su"
	assert_bool(await days.submit()).is_false()  # twice, but for the letters' size
	days._list[0]["code"].text = "X"
	assert_bool(await days.submit()).is_true()
	await _idle()
	assert_array(_store.data.trips["t0-0"]["day_types"]).is_equal(["X"])
	assert_str(_store.data.blocks["b1"]["day_type"]).is_equal("X")
	days.open()
	days._list[0]["was"] = ""  # taken out: its trips would run on no day
	assert_bool(await days.submit()).is_false()


## The panel is one node in the dock and in the window; undo's keys work in both.
func test_the_menus_items_are_all_known() -> void:
	await _open(TimetableFixture.timetable())
	_panel._list_timetables()
	var popup := _panel._file
	assert_str(popup.get_item_text(popup.item_count - 1)).is_equal("Summer")
	assert_bool(popup.is_item_checked(popup.item_count - 1)).is_true()
	_panel._list_timetables()
	assert_int(popup.item_count).is_equal(9)
	_panel.run(TimetablePanel.VIEW_ARRIVALS)
	assert_bool(_panel.line_sheet.arrivals).is_true()
	assert_int(_panel.line_sheet.rows()).is_equal(3 + 2 * 4 + 1 - 2)
	_panel.grid().go_to(Vector2i(0, 4))
	_panel.run(TimetablePanel.STOP_INSERT)
	await _idle()
	assert_int(_panel.line_sheet.stops().size()).is_equal(5)


func _menu_item(command: int) -> int:
	return _panel.more_button().get_popup().get_item_index(command)


func test_the_switch_shows_the_other_table_and_its_command() -> void:
	await _open(TimetableFixture.timetable())
	assert_bool(_panel.tab_button(TimetablePanel.LINE_TAB).button_pressed).is_true()
	assert_bool(_panel.add_trips_button().visible).is_true()
	_panel.tab_button(TimetablePanel.VEHICLE_TAB).button_pressed = true
	_panel.tab_button(TimetablePanel.VEHICLE_TAB).pressed.emit()
	assert_int(_panel.tab()).is_equal(TimetablePanel.VEHICLE_TAB)
	assert_bool(_panel.tab_button(TimetablePanel.LINE_TAB).button_pressed).is_false()
	assert_bool(_panel.add_trips_button().visible).is_false()
	assert_bool(_panel._duties.visible).is_true()


func test_every_command_is_in_the_menu_and_can_be_used_where_it_applies() -> void:
	await _open(TimetableFixture.timetable())
	var menu := _panel.more_button().get_popup()
	_panel._ready_menu()
	for command: int in [TimetablePanel.MENU_LINE, TimetablePanel.MENU_TRIPS, TimetablePanel.SHOW_TRAINS, TimetablePanel.VIEW_ISSUES,
			TimetablePanel.VIEW_ARRIVALS, TimetablePanel.VIEW_DETAILS, TimetablePanel.VIEW_WINDOW]:
		assert_int(_menu_item(command)).is_greater_equal(0)
		assert_bool(menu.is_item_disabled(_menu_item(command))).is_false()
	var held := {_panel._file: [TimetablePanel.NEW, TimetablePanel.RENAME, TimetablePanel.DAY_TYPES, TimetablePanel.DELETE, TimetablePanel.IMPORT, TimetablePanel.EXPORT],
		_panel._line_menu: [TimetablePanel.LINE_NEW, TimetablePanel.LINE_EDIT, TimetablePanel.LINE_TIMES, TimetablePanel.STOP_INSERT, TimetablePanel.STOP_TIMING,
			TimetablePanel.LINE_DELETE],
		_panel._trips: [TimetablePanel.TRIPS_SHIFT, TimetablePanel.TRIPS_BACK, TimetablePanel.TRIPS_PLAN, TimetablePanel.TRIPS_SORT, TimetablePanel.TRIPS_DELETE]}
	for submenu: PopupMenu in held:
		for command: int in held[submenu]:
			assert_int(submenu.get_item_index(command)).is_greater_equal(0)
			assert_bool(submenu.is_item_disabled(submenu.get_item_index(command))).is_false()
	menu.id_pressed.emit(TimetablePanel.VIEW_DETAILS)
	_panel._ready_menu()
	assert_bool(menu.is_item_checked(_menu_item(TimetablePanel.VIEW_DETAILS))).is_true()
	_panel.show_tab(TimetablePanel.VEHICLE_TAB)
	_panel._ready_menu()
	assert_bool(menu.is_item_disabled(_menu_item(TimetablePanel.MENU_TRIPS))).is_true()
	assert_bool(menu.is_item_disabled(_menu_item(TimetablePanel.SHOW_TRAINS))).is_false()


func test_without_a_line_the_menu_leads_to_one() -> void:
	await _open()
	_panel._ready_menu()
	assert_bool(_panel.more_button().visible).is_true()
	assert_bool(_panel.more_button().get_popup().is_item_disabled(_menu_item(TimetablePanel.MENU_LINE))).is_true()
	await _panel.make_timetable("Summer")
	_panel._ready_menu()
	assert_bool(_panel.more_button().get_popup().is_item_disabled(_menu_item(TimetablePanel.MENU_LINE))).is_false()
	assert_bool(_panel._line_menu.is_item_disabled(_panel._line_menu.get_item_index(TimetablePanel.LINE_NEW))).is_false()
	assert_bool(_panel._line_menu.is_item_disabled(_panel._line_menu.get_item_index(TimetablePanel.LINE_DELETE))).is_true()


func test_the_issues_show_under_the_table_only_when_there_are_some() -> void:
	await _open(TimetableFixture.timetable())
	_panel.size.x = 660.0
	await get_tree().process_frame
	assert_bool(_panel._issues_button.visible).is_false()
	_backend.issues = [{"key": "", "args": {}, "message": "two trips have the same number", "severity": "error", "trip_id": "t1-2", "block_id": null, "stop_index": null,
		"day_type": null}]
	await _checked()
	assert_bool(_panel._issues_button.visible).is_true()
	assert_object(_panel._issues_button.icon).is_same(CoypuLook.painted_sign(&"error", CoypuLook.of(_panel, &"error")))
	assert_bool(_panel.side().visible).is_false()
	_panel.run(TimetablePanel.VIEW_ISSUES)
	assert_bool(_panel.side().visible).is_true()
	# All choices fit in one row beside the command.
	assert_float(_panel._switch.get_parent().get_combined_minimum_size().x).is_less_equal(660.0)


func test_what_an_import_read_and_left_out_is_told() -> void:
	assert_str(TimetableFilesDialog.read_text({"name": "Summer", "lines": 1, "trips": 12, "blocks": 3, "skipped_count": 0})) \
		.is_equal("Read Summer: 1 line, 12 trips, 3 duties.")
	assert_str(TimetableFilesDialog.skipped_text({"sheet": "Line 7", "line": 14, "key": "", "args": {}, "message": "it has no time"})) \
		.is_equal("Line 7, row 14: it has no time")


## One broken timetable does not keep the others from opening, says why it is broken, and can be deleted.
func test_a_timetable_that_cannot_be_read_is_told_and_can_be_deleted() -> void:
	_backend = TimetableFixture.new()
	_store = auto_free(TimetableStore.new())
	_store.requester = _backend.request
	_backend.timetables = {"bad": TimetableFixture.timetable(), "tt": TimetableFixture.timetable()}
	_backend.broken = {"bad": "a time of 630:00 is outside the service day"}
	add_child(_store)
	_panel = auto_free(TimetablePanel.new())
	_panel.setup(_store)
	add_child(_panel)
	await _store.refresh()
	assert_str(_store.data.id).is_equal("tt")
	_panel._open_entry(_store.entries()[0])
	assert_str(_panel._confirm.dialog_text).contains("630:00")
	assert_str(_store.data.id).is_equal("tt")
	_panel._confirm.confirmed.emit()
	await _store.drained()
	await get_tree().process_frame
	assert_str(_backend.sent("timetable.delete")[0]["id"]).is_equal("bad")


func _answer(from_export: bool, removed := 0, skipped: Array = []) -> Dictionary:
	var none := {"added": 0, "changed": 0, "removed": 0, "removed_names": []}
	return {"name": "Summer", "from_export": from_export, "format": "xlsx", "lines": 1, "trips": 6 - removed, "blocks": 0, "skipped": skipped,
		"skipped_count": skipped.size(), "notes": [], "changes": {"lines": none, "stops": none, "blocks": none,
		"trips": {"added": 1, "changed": 2, "removed": removed, "removed_names": ["3", "5"].slice(0, removed)}}}


func _import_dialog(answers: Dictionary) -> TimetableFilesDialog:
	await _open(TimetableFixture.timetable())
	_backend.imports = answers
	var files: TimetableFilesDialog = _panel.dialogs()[8]
	files.open_import()
	return files


## An export of the open timetable is read into it unless the user says otherwise, and nothing is deleted without a yes.
func test_an_import_that_deletes_asks_first() -> void:
	var files := await _import_dialog({"/data/a.xlsx": [_answer(true), _answer(true, 2)]})
	assert_bool(files._replace.button_pressed).is_false()
	files.path_field().text = "/data/a.xlsx"
	assert_bool(await files.submit()).is_false()
	assert_bool(files._replace.button_pressed).override_failure_message("shown before it is used").is_true()
	assert_str(files.told()).contains("The file holds Summer")
	assert_bool(await files.submit()).is_false()
	assert_str(files.told()).contains("Added: 1 trip. Changed: 2 trips. Deleted: 2 trips (3, 5).")
	assert_str(files.ok_button_text).is_equal("Import and delete")
	assert_array(_backend.sent("timetable.import").map(func(call_: Dictionary) -> bool: return bool(call_.get("dry_run", false)))).is_equal([true, true])
	assert_bool(await files.submit()).is_false()  # it stays open with what it did
	var last: Dictionary = _backend.sent("timetable.import")[-1]
	assert_bool(last.has("dry_run")).is_false()
	assert_str(last["id"]).is_equal("tt")
	assert_str(files.told()).contains("Deleted: 2 trips (3, 5).")
	assert_str(files.ok_button_text).is_equal("Close")
	assert_bool(await files.submit()).is_true()


func test_an_import_that_deletes_nothing_is_stored_and_told_at_once() -> void:
	var row := {"sheet": "Line 7", "line": 6, "column": 7, "kept": true, "key": "", "args": {}, "message": "trip 1: 'x' is not a time"}
	var files := await _import_dialog({"/data/a.xlsx": [_answer(true), _answer(true, 0, [row])], "/data/b.csv": [_answer(false), {}]})
	await files._on_file("/data/a.xlsx")
	assert_bool(files._replace.button_pressed).is_true()
	assert_bool(await files.submit()).is_false()
	assert_int(_backend.sent("timetable.import").size()).is_equal(3)
	assert_str(files.told()).contains("Deleted: nothing.")
	assert_str(files._skipped.get_item_text(0)).is_equal("Line 7, cell G6: trip 1: 'x' is not a time. The timetable keeps what it had.")
	# A file of another program makes a timetable of its own, and a choice of the user's stays.
	files.open_import()
	await files._on_file("/data/b.csv")
	assert_bool(files._replace.button_pressed).is_false()
	files._replace.button_pressed = false
	files._replace.toggled.emit(false)
	await files._on_file("/data/a.xlsx")
	assert_bool(files._replace.button_pressed).is_false()


func test_a_refused_import_is_told_and_changes_nothing() -> void:
	var files := await _import_dialog({"/data/a.xlsx": [_answer(true), {"refused": "Line 7!G4 could not be read"}]})
	await files._on_file("/data/a.xlsx")
	assert_bool(await files.submit()).is_false()
	assert_str(files.error_text()).contains("Line 7!G4")
	assert_bool(_backend.sent("timetable.import").all(func(call_: Dictionary) -> bool: return bool(call_.get("dry_run", false)))).is_true()


func test_trips_of_a_part_of_the_line_are_not_said_to_have_no_run() -> void:
	await _open(TimetableFixture.timetable())
	var told := ShowTrainsDialog.told_of({"trains": 1, "start_s": 25200.0, "without_run": [], "part_only": ["t0-1"]}, _store.data)
	assert_str(told).is_equal("1 train from 7:00 on. 1 trip serves only a part of the line and is left out: 3")


## A typed cell is shown at once in a timetable of 5 000 trips, in both tabs.
func test_a_typed_cell_in_a_full_timetable_is_quick() -> void:
	var dto := TimetableFixture.timetable(24, 0)
	for k in 5000:
		dto["trips"].append({"id": "x%d" % k, "line_id": "line-7", "direction": k % 2, "number": k + 1, "day_types": ["W"], "departure_s": 18000.0 + 12.0 * k,
			"times": null, "trainset_id": null, "note": ""})
		if k % 20 == 0:
			dto["blocks"].append(TimetableFixture.duty("d%d" % k, str(k / 20 + 1), []))
		dto["blocks"][-1]["trips"].append("x%d" % k)
	await _open(dto)
	_panel.show_line("line-7", 0, "W")
	for tab: int in [TimetablePanel.LINE_TAB, TimetablePanel.VEHICLE_TAB]:
		_panel.show_tab(tab)
		var times: Array = []
		for k in 10:
			var cell := Vector2i(LineSheet.FIXED + 5 + k, 5) if tab == TimetablePanel.LINE_TAB else Vector2i(0, 5 + k)
			var typed := "%d:59" % (6 + k) if tab == TimetablePanel.LINE_TAB else str(100 + k)
			var from := Time.get_ticks_usec()
			_panel.grid().go_to(cell)
			_panel.grid().commit([[cell, typed]])
			times.append((Time.get_ticks_usec() - from) / 1000.0)
			await get_tree().process_frame
		TimingBudget.assert_within_budget(self, times, 100.0, "a typed cell in tab %d of 5 000 trips" % tab)
	await _idle()
