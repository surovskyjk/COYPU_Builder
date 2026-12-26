extends GdUnitTestSuite
## The two timetables as tables (T-311 B, criterion 3): what a typed cell, a paste, a shift and a moved trip change, each as one
## `timetable.edit`, against [TimetableFixture]'s backend. Line 7 has 4 stops 2 min apart with 20 s of dwell at the inner ones: a trip from
## 6:00 is at 6:02:20, 6:04:40 and 6:06:40.

const F := LineSheet.FIXED
const FIRST := 3  # the first stop's row

var _backend: TimetableFixture
var _store: TimetableStore
var _line: LineSheet
var _grid: SheetGrid


func _open(dto: Dictionary, day := "W") -> void:
	_backend = TimetableFixture.new()
	_store = auto_free(_backend.store_of(dto))
	add_child(_store)
	await _store.refresh()
	_line = LineSheet.new(_store)
	_line.show_line("line-7", 0, day)
	_grid = auto_free(SheetGrid.new())
	_grid.size = Vector2(900.0, 400.0)
	add_child(_grid)
	_grid.set_model(_line)


func _put(cell: Vector2i, typed: String) -> void:
	_grid.go_to(cell)
	_grid.commit([[cell, typed]])
	await _store.drained()


func _column(column: int) -> Array:
	return range(FIRST, FIRST + _line.stops().size()).map(func(row: int) -> String: return _line.text(Vector2i(column, row)))


func _trip(id: String) -> Dictionary:
	for trip: Dictionary in _backend.timetables["tt"]["trips"]:
		if trip["id"] == id:
			return trip
	return {}


func test_the_table_shows_stops_trips_and_planned_times() -> void:
	await _open(TimetableFixture.timetable())
	assert_array(_column(F)).is_equal(["6:00", "6:02:20", "6:04:40", "6:06:40"])
	assert_str(_line.text(Vector2i(F + 1, 0))).is_equal("3")
	assert_str(_line.text(Vector2i(F, 1))).is_equal("W")
	assert_str(_line.text(Vector2i(0, FIRST + 1)) + _line.text(Vector2i(1, FIRST + 1)) + _line.text(Vector2i(2, FIRST + 1))).is_equal("Stop 2220")
	assert_int(_line.trip_ids().size()).is_equal(3)
	_line.show_line("line-7", 0, "Su")
	assert_int(_line.trip_ids().size()).is_equal(0)
	_line.show_line("line-7", 0, "")
	_line.arrivals = true
	_line.arrange()
	assert_str(_line.text(Vector2i(F, FIRST + 1)) + " " + _line.text(Vector2i(F, FIRST + 2))).is_equal("6:02 6:02:20")


func test_a_departure_moves_a_trip_on_planned_times_and_another_stop_changes_alone() -> void:
	await _open(TimetableFixture.timetable())
	await _put(Vector2i(F, FIRST), "605")
	assert_array(_column(F)).is_equal(["6:05", "6:07:20", "6:09:40", "6:11:40"])
	assert_that(_trip("t0-0")["times"]).is_null()
	await _put(Vector2i(F, FIRST + 1), "608")
	assert_array(_column(F)).is_equal(["6:05", "6:08", "6:09:40", "6:11:40"])
	assert_float(_trip("t0-0")["times"][1]["arrival_s"]).is_equal(22060.0)  # it still dwells 20 s
	await _put(Vector2i(F, FIRST + 1), "6:07:20")
	assert_that(_trip("t0-0")["times"]).override_failure_message("the planned times again are no times of its own").is_null()
	await _put(Vector2i(F, FIRST + 2), "|")
	assert_str(_line.text(Vector2i(F, FIRST + 2))).is_equal("|")
	assert_that(_trip("t0-0")["times"][2]).is_null()
	# A stop left out at the end is empty: the trip ends before it.
	await _put(Vector2i(F, FIRST + 3), "")
	assert_array(_column(F)).is_equal(["6:05", "6:07:20", "", ""])
	var told: Array = []
	_line.said.connect(func(text: String) -> void: told.append(text))
	await _put(Vector2i(F, FIRST), "")
	assert_array(told).has_size(1)  # one stop is no trip
	assert_int(_backend.sent("timetable.edit").size()).is_equal(5)


func test_a_wrong_text_is_never_sent() -> void:
	await _open(TimetableFixture.timetable())
	for wrong: Array in [[Vector2i(F, FIRST), "6:75"], [Vector2i(F, 0), "x"], [Vector2i(F, 1), "Mo"], [Vector2i(1, FIRST + 1), "-3"],
			[Vector2i(2, FIRST + 1), "x"], [Vector2i(0, FIRST), ""]]:
		await _put(wrong[0], wrong[1])
		assert_str(_grid.reason_of(wrong[0])).override_failure_message(str(wrong)).is_not_empty()
	assert_array(_backend.sent("timetable.edit")).is_empty()
	assert_int(_grid.wrong_count()).is_equal(6)


## Typed in an empty column: first the number, then a time at any stop.
func test_a_time_in_an_empty_column_makes_a_trip() -> void:
	await _open(TimetableFixture.timetable())
	await _put(Vector2i(F + 3, 0), "41")
	assert_array(_backend.sent("timetable.edit")).is_empty()
	assert_str(_line.text(Vector2i(F + 3, 0))).is_equal("41")
	await _put(Vector2i(F + 3, FIRST + 1), "732:20")
	assert_int(_grid.wrong_count()).is_equal(1)
	await _put(Vector2i(F + 3, FIRST + 1), "7:32:20")
	assert_array(_column(F + 3)).is_equal(["7:30", "7:32:20", "7:34:40", "7:36:40"])
	assert_str(_line.text(Vector2i(F + 3, 0))).is_equal("41")
	await _put(Vector2i(F + 4, FIRST), "8")
	assert_str(_line.text(Vector2i(F + 4, 0))).is_equal("43")  # the next number
	var made: Dictionary = _backend.sent("timetable.edit")[1]["put_trips"][0]
	assert_str(made["line_id"]).is_equal("line-7")
	assert_array(made["day_types"]).is_equal(["W"])
	assert_that(made["times"]).is_null()


## Criterion 3: 200 trips by 24 stops from a spreadsheet are one command, and an undo takes them all back.
func test_a_paste_of_two_hundred_trips_is_one_command() -> void:
	await _open(TimetableFixture.timetable(24, 1))
	var rows: Array[PackedStringArray] = []
	for stop in 24:
		var row := PackedStringArray()
		for trip in 200:
			var at := 18000 + 240 * trip + 180 * stop  # another speed than the planned one
			row.append("%d:%02d" % [at / 3600, at / 60 % 60] if stop != 5 or trip != 7 else "|")
		rows.append(row)
	_grid.go_to(Vector2i(F + 1, FIRST))
	var from := Time.get_ticks_usec()
	_grid.paste_text(SheetText.format(rows))
	var took := (Time.get_ticks_usec() - from) / 1000.0
	print("budget paste of 200 x 24 cells: %.1f ms" % took)
	assert_float(took).is_less(TimingBudget.scaled(self, 400.0))
	await _store.drained()
	var sent := _backend.sent("timetable.edit")
	assert_int(sent.size()).is_equal(1)
	assert_int((sent[0]["put_trips"] as Array).size()).is_equal(200)
	assert_int(_backend.timetables["tt"]["trips"].size()).is_equal(202)
	assert_str(_line.text(Vector2i(F + 1 + 199, FIRST + 23))).is_equal("19:25")
	assert_str(_line.text(Vector2i(F + 1 + 7, FIRST + 5))).is_equal("|")
	_store.on_document_changed(_backend.undo())
	await await_millis(50)
	while not _store.is_idle():
		await get_tree().process_frame
	assert_int(_store.data.trips.size()).is_equal(2)
	_line.follow()
	assert_int(_line.trip_ids().size()).is_equal(1)
	assert_int(_backend.sent("timetable.edit").size()).is_equal(1)


## A whole table from a spreadsheet: the stops' names in the first column, and trips beside them that do not all go to the end.
func test_a_paste_makes_stops_too() -> void:
	var dto := TimetableFixture.timetable(2, 0)
	await _open(dto)
	_grid.go_to(Vector2i(0, FIRST))
	var asked: Array = []
	_grid.asked.connect(func(question: String, action: Callable) -> void: asked.append([question, action]))
	_grid.paste_text("Mill\t\t\t6:00\t6:30\nPark\t2\t\t6:02\t6:33\nHill\t3\t30\t6:06\t\nWood\t4\t\t6:10\t")
	await _store.drained()
	assert_array(_backend.sent("timetable.edit")).override_failure_message("no stop is made without a yes").is_empty()
	assert_str(asked[0][0]).contains("2 more stops").contains("Hill, Wood")
	asked[0][1].call()
	await _store.drained()
	assert_array(_backend.sent("timetable.edit")).has_size(1)
	assert_array(_line.stops().map(func(stop: Dictionary) -> String: return stop["name"])).is_equal(["Mill", "Park", "Hill", "Wood"])
	assert_float(_line.stops()[2]["dwell_s"]).is_equal(30.0)
	assert_array(_column(F)).is_equal(["6:00", "6:02", "6:06", "6:10"])
	assert_array(_column(F + 1)).is_equal(["6:30", "6:33", "", ""])
	assert_that(_store.data.trips[_line.trip_ids()[1]]["times"][3]).is_null()


func _message_of(text: String) -> Array:
	var told: Array = []
	var hear := func(message: String) -> void: told.append(message)
	_grid.message.connect(hear)
	_grid.paste_text(text)
	_grid.message.disconnect(hear)
	return told


## Numbers over the times and names before them: each time goes to its stop and trip, wherever the cursor stands.
func test_a_table_from_a_spreadsheet_goes_to_its_stops_and_trips() -> void:
	for at: Vector2i in [Vector2i(F, 0), Vector2i(0, 0), Vector2i(F + 1, FIRST)]:
		await _open(TimetableFixture.timetable())
		_grid.go_to(at)
		var told := _message_of("Zastávka\tStaničení\t5\t41\nJede\t\tW\tSu\nSTOP  1\t0\t6:21\t7:01\nŠtop 2\t500\t6:24\t7:04\nstop 4\t900\t6:29\t|")
		await _store.drained()
		assert_array(told).has_size(1)
		assert_str(told[0]).contains("2 trips")
		assert_array(_backend.sent("timetable.edit")).has_size(1)
		assert_array(_column(F + 2)).override_failure_message(str(at)).is_equal(["6:21", "6:24", "6:24:40", "6:29"])
		assert_array(_column(F)).is_equal(["6:00", "6:02:20", "6:04:40", "6:06:40"])
		var made: Dictionary = _backend.timetables["tt"]["trips"][-1]
		assert_int(int(made["number"])).is_equal(41)
		assert_array(made["day_types"]).is_equal(["Su"])
		assert_array(_column(F + 3).slice(0, 2)).is_equal(["7:01", "7:04"])
		assert_int(_line.stops().size()).is_equal(4)
		assert_int(_grid.wrong_count()).is_equal(0)


func test_a_paste_that_does_not_fit_is_refused_as_a_whole() -> void:
	await _open(TimetableFixture.timetable())
	_grid.go_to(Vector2i(F, 0))
	assert_str(_message_of("Stop\t1\nStop 1\t6:01\nStop 2\t6:03\nHarbour\t6:05")[0]).contains("Harbour")
	assert_str(_message_of("Mill\t6:01\nHarbour\t6:03")[0]).contains("Mill")
	assert_str(_message_of("1\t3\n6:01\t6:11\n6:03\t6:13")[0]).contains("2 rows of times").contains("4 stops")
	await _store.drained()
	assert_array(_backend.sent("timetable.edit")).is_empty()
	assert_int(_grid.wrong_count()).is_equal(0)
	# Numbers with a time for every stop go under the numbers' row and not into the days.
	assert_array(_message_of("1\t3\n6:01\t6:11\n6:03\t6:13\n6:05\t6:15\n6:07\t6:17")).is_empty()
	await _store.drained()
	assert_array(_column(F)).is_equal(["6:01", "6:03", "6:05", "6:07"])
	assert_array(_column(F + 1)).is_equal(["6:11", "6:13", "6:15", "6:17"])
	assert_str(_line.text(Vector2i(F, 1))).is_equal("W")


## A copy of the table itself, names, planned times and all, goes back cell by cell.
func test_a_copy_of_the_table_pastes_onto_itself() -> void:
	await _open(TimetableFixture.timetable())
	_grid.select_range(Vector2i.ZERO, Vector2i(F + 2, FIRST + 3))
	var copied := _grid.copy_text()
	_grid.go_to(Vector2i.ZERO)
	_grid.paste_text(copied.replace("6:06:40", "6:08"))
	await _store.drained()
	assert_array(_column(F)).is_equal(["6:00", "6:02:20", "6:04:40", "6:08"])
	assert_array(_backend.sent("timetable.edit")).has_size(1)


func test_a_time_after_midnight_is_typed_as_the_clock_shows_it() -> void:
	await _open(TimetableFixture.timetable())
	await _put(Vector2i(F, FIRST), "2355")
	await _put(Vector2i(F, FIRST + 2), "0:02")
	assert_array(_column(F)).is_equal(["23:55", "23:57:20", "24:02", "24:01:40"])
	_grid.go_to(Vector2i(F + 1, FIRST))
	_grid.paste_text("23:50\n23:58\n0:03\n0:06")
	await _store.drained()
	assert_array(_column(F + 1)).is_equal(["23:50", "23:58", "24:03", "24:06"])


## Ctrl+S in an open cell takes its text over first.
func test_the_save_key_takes_the_open_cell_over() -> void:
	await _open(TimetableFixture.timetable())
	var saves: Array = []
	_grid.save_wanted.connect(func() -> void: saves.append(_line.text(Vector2i(F, FIRST))))
	_grid.go_to(Vector2i(F, FIRST))
	_grid.begin_edit("605", true)
	var key := InputEventKey.new()
	key.keycode = KEY_S
	key.ctrl_pressed = true
	key.pressed = true
	_grid._on_editor_input(key)
	assert_array(saves).is_equal(["6:05"])
	assert_bool(_grid.is_editing()).is_false()
	var window: TimetableWindow = auto_free(TimetableWindow.new())
	add_child(window)
	window.save_wanted.connect(func() -> void: saves.append("window"))
	window.show()
	window._input(key)
	assert_array(saves).is_equal(["6:05", "window"])


func test_plus_five_shifts_the_chosen_cells_and_whole_trips_stay_on_the_plan() -> void:
	await _open(TimetableFixture.timetable())
	_grid.select_range(Vector2i(F, FIRST), Vector2i(F + 1, FIRST + 3))
	_grid.fill_range("+5")
	await _store.drained()
	assert_array(_column(F)).is_equal(["6:05", "6:07:20", "6:09:40", "6:11:40"])
	assert_array(_column(F + 1)).is_equal(["6:15", "6:17:20", "6:19:40", "6:21:40"])
	assert_that(_trip("t0-1")["times"]).is_null()
	assert_array(_backend.sent("timetable.edit")).has_size(1)
	# From a stop on, a delay.
	assert_bool(_line.shift_trips(["t0-0"] as Array[String], 60.0, 2)).is_true()
	assert_array(_column(F)).is_equal(["6:05", "6:07:20", "6:10:40", "6:12:40"])
	assert_bool(_line.shift_trips(["t0-0"] as Array[String], -36000.0)).is_false()


func test_a_stop_goes_and_comes_with_the_trips_own_times() -> void:
	await _open(TimetableFixture.timetable())
	await _put(Vector2i(F, FIRST + 3), "6:08")
	_line.insert_stop(1)
	await _store.drained()
	assert_array(_column(F)).is_equal(["6:00", "|", "6:02:20", "6:04:40", "6:08"])
	assert_int((_trip("t0-0")["times"] as Array).size()).is_equal(5)
	assert_that(_trip("t1-0")["times"]).is_null()
	assert_bool(_line.remove_rows(FIRST + 1, FIRST + 1)).is_true()
	await _store.drained()
	assert_array(_column(F)).is_equal(["6:00", "6:02:20", "6:04:40", "6:08"])
	assert_bool(_line.remove_rows(FIRST, FIRST + 2)).is_true()  # one stop would be left: refused
	assert_int(_line.stops().size()).is_equal(4)
	_line.plan_from("t0-0")
	await _store.drained()
	assert_float(_line.stops()[3]["run_s"]).is_equal(200.0)


func test_columns_go_trips_come_and_go_back() -> void:
	await _open(TimetableFixture.timetable())
	_grid.select_range(Vector2i(F, 0), Vector2i(F + 1, _line.rows() - 1))
	_grid.clear_selection()
	await _store.drained()
	assert_array(_backend.sent("timetable.edit")[0]["drop_trips"]).is_equal(["t0-0", "t0-1"])
	assert_array(_line.trip_ids()).is_equal(["t0-2"])
	_line.copy_back(["t0-2"] as Array[String], 300.0)
	await _store.drained()
	var back: Dictionary = _backend.sent("timetable.edit")[1]["put_trips"][0]
	assert_float(back["departure_s"]).is_equal(21600.0 + 1200.0 + 400.0 + 300.0)
	assert_int(int(back["number"])).is_equal(6)
	assert_int(int(back["direction"])).is_equal(1)


func test_a_refused_edit_is_told_and_read_again() -> void:
	await _open(TimetableFixture.timetable())
	var told: Array = []
	_store.said.connect(func(text: String) -> void: told.append(text))
	_store.changed.connect(func(moved: bool) -> void:
		if moved:
			_line.follow())
	_backend.refuse_next = "no room"
	_grid.commit([[Vector2i(F, FIRST), "7:00"]])
	assert_str(_line.text(Vector2i(F, FIRST))).is_equal("7:00")  # at once
	_grid.commit([[Vector2i(F, FIRST), "7:05"]])
	await _store.drained()
	while not _store.is_idle():
		await get_tree().process_frame
	assert_str(told[0]).contains("no room")
	assert_str(_line.text(Vector2i(F, FIRST))).is_equal("6:00")
	assert_array(_backend.sent("timetable.edit")).has_size(1)


# --- the vehicles ---------------------------------------------------------------------------------------------------------------------------

func _open_vehicles() -> VehicleSheet:
	var dto := TimetableFixture.timetable()
	dto["blocks"] = [TimetableFixture.duty("b10", "10", ["t0-1"]), TimetableFixture.duty("b2", "2", ["t0-0", "t1-1"])]
	dto["blocks"][1]["pull_out_s"] = 20700.0
	await _open(dto)
	var sheet := VehicleSheet.new(_store)
	sheet.show_day("W")
	_grid.set_model(sheet)
	return sheet


func _names(sheet: VehicleSheet) -> String:
	var out := PackedStringArray()
	for row in sheet.rows():
		var kind: StringName = sheet._rows[row][0]
		out.append({VehicleSheet.BLOCK_ROW: "D" + sheet.text(Vector2i(0, row)), VehicleSheet.TRIP_ROW: sheet.text(Vector2i(1, row)), VehicleSheet.NEW_ROW: "+",
			VehicleSheet.FREE_ROW: "free"}[kind])
	return " ".join(out)


func test_the_duties_with_their_trips_and_layovers() -> void:
	var sheet := await _open_vehicles()
	assert_str(_names(sheet)).is_equal("D2 1 4 D10 3 + free 2 5 6")
	assert_str(sheet.text(Vector2i(VehicleSheet.DEPARTS, 0))).is_equal("5:45")
	assert_str(sheet.text(Vector2i(VehicleSheet.FROM, 1)) + sheet.text(Vector2i(VehicleSheet.TO, 1))).is_equal("Stop 1Stop 4")
	# Trip 1 arrives 6:06:40, trip 4 departs 6:11.
	assert_str(sheet.text(Vector2i(VehicleSheet.LAYOVER, 1))).is_equal("4:20")
	assert_str(sheet.text(Vector2i(VehicleSheet.LAYOVER, 2))).is_empty()


## Down the list of trips without a duty: a number, Enter, a number, Enter. Each trip goes to its duty, and the cursor to the next trip.
func test_typing_duty_numbers_down_the_list_misses_no_trip() -> void:
	var sheet := await _open_vehicles()
	_grid.grab_focus()
	_grid.go_to(Vector2i(0, sheet.row_of_trip("t1-0")))
	for typed: String in ["2", "10", "11"]:
		_grid.begin_edit(typed, true)
		_grid.end_edit(Vector2i.DOWN)
	await _store.drained()
	assert_str(_names(sheet)).is_equal("D2 1 2 4 D10 3 5 D11 6 +")
	assert_array(_backend.sent("timetable.edit")).has_size(3)
	assert_array(_backend.timetables["tt"]["blocks"].map(func(block: Dictionary) -> int: return block["trips"].size())).is_equal([2, 3, 1])


func test_a_dragged_trip_goes_to_the_duty_it_is_dropped_on() -> void:
	var sheet := await _open_vehicles()
	sheet.drop(1, 1, sheet.row_of_trip("t0-1"))
	await _store.drained()
	assert_str(_names(sheet)).is_equal("D2 4 D10 1 3 + free 2 5 6")
	sheet.drop(sheet.row_of_trip("t0-1"), sheet.row_of_trip("t0-1"), sheet.rows() - 1)
	assert_str(_names(sheet)).is_equal("D2 4 D10 1 + free 2 3 5 6")
	for row in sheet.rows():
		if sheet._rows[row][0] == VehicleSheet.NEW_ROW:
			sheet.drop(sheet.row_of_trip("t1-0"), sheet.row_of_trip("t1-0"), row)
			break
	assert_str(_names(sheet)).is_equal("D1 2 D2 4 D10 1 + free 3 5 6")
	# Delete on the row of a duty: its trips stay.
	sheet.remove_rows(sheet.row_of_block("b10"), sheet.row_of_block("b10"))
	await _store.drained()
	assert_str(_names(sheet)).is_equal("D1 2 D2 4 + free 1 3 5 6")


func test_the_depot_times_and_a_number_that_is_taken() -> void:
	var sheet := await _open_vehicles()
	_grid.commit([[Vector2i(VehicleSheet.ARRIVES, 0), "2510"], [Vector2i(VehicleSheet.NOTE, 0), "short"]])
	await _store.drained()
	assert_float(_backend.timetables["tt"]["blocks"][1]["pull_in_s"]).is_equal(90600.0)
	assert_str(sheet.text(Vector2i(VehicleSheet.LAYOVER, 0))).is_equal("19:25 h")
	_grid.commit([[Vector2i(0, 0), "10"]])
	assert_str(_grid.reason_of(Vector2i(0, 0))).is_not_empty()
	_grid.commit([[Vector2i(VehicleSheet.DEPARTS, 1), "6:01"]])
	assert_float(_store.data.trips["t0-0"]["departure_s"]).is_equal(21660.0)


## The duty of a trip in the line timetable, and a day that is taken from a trip.
func test_the_duty_and_the_days_are_typed_in_the_line_timetable_too() -> void:
	await _open_vehicles()
	_grid.set_model(_line)
	assert_str(_line.text(Vector2i(F, 2))).is_equal("2")
	await _put(Vector2i(F, 2), "10")
	assert_str(_store.data.block_of("t0-0", "W")).is_equal("b10")
	await _put(Vector2i(F, 1), "Su")
	assert_str(_store.data.block_of("t0-0", "W")).is_empty()
	assert_array(_trip("t0-0")["day_types"]).is_equal(["Su"])
	assert_array(_backend.sent("timetable.edit")).has_size(2)


## A vehicle is typed by its name; another name is refused.
func test_a_vehicle_is_typed_by_its_name() -> void:
	var sheet := await _open_vehicles()
	VehicleNames.set_names({"v1": "Blue tram", "v2": "Red tram"})
	var cell := Vector2i(VehicleSheet.VEHICLE, 0)
	_grid.commit([[cell, "red TRAM"]])
	await _store.drained()
	assert_str(_store.data.blocks["b2"]["trainset_id"]).is_equal("v2")
	assert_str(sheet.text(cell)).is_equal("Red tram")
	_grid.commit([[cell, "Green tram"]])
	assert_str(_grid.reason_of(cell)).is_not_empty()
	_grid.commit([[cell, ""]])
	assert_that(_store.data.blocks["b2"]["trainset_id"]).is_null()
	VehicleNames.set_names({})
