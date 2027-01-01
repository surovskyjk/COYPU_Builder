class_name TimetablePanel
extends VBoxContainer
## The timetable editor (T-311): the line timetable and the vehicle timetable as tables ([SheetGrid] on [LineSheet] and [VehicleSheet]), the
## choice of line, direction and day type, the commands, the issues beside the table and the day's numbers under it.
##
## As the COYPU manual has it since T-361, the choices and the command used most stand in one row, and every other command is in the menu
## at its end.
##
## The panel stands in the bottom dock and can be put into a window of its own ([signal window_wanted]); it is the same node in both.

## The plan `plan_id` was made from the timetable and is to be shown.
signal plan_made(plan_id: String)
## The panel is to go into its window, or back.
signal window_wanted()
## Ctrl+S in a cell: the project is to be saved.
signal save_wanted()

const LINE_TAB := 0
const VEHICLE_TAB := 1
const EVERY_DAY := ""
const SIDE_PX := 250.0
const SIDE_WIDE_PX := 360.0  # in a window or a wide dock
const SIDE_LEAST_PX := 900.0  # from this width on the issues are shown from the start

const NEW := 100
const RENAME := 101
const DELETE := 102
const DAY_TYPES := 103
const IMPORT := 104
const EXPORT := 105
const LINE_NEW := 200
const LINE_EDIT := 201
const LINE_TIMES := 202
const LINE_DELETE := 203
const CUT := 300
const COPY := 301
const PASTE := 302
const FILL_DOWN := 303
const FILL_RIGHT := 304
const TRIPS_SHIFT := 400
const TRIPS_BACK := 401
const TRIPS_PLAN := 402
const TRIPS_SORT := 403
const TRIPS_DELETE := 404
const STOP_INSERT := 500
const STOP_DELETE := 501
const STOP_TIMING := 502
const DUTY_LEAVE := 600
const DUTY_DELETE := 601
const VIEW_ARRIVALS := 700
const VIEW_DETAILS := 701
const VIEW_WINDOW := 702
const VIEW_ISSUES := 703
const SHOW_TRAINS := 800
const MENU_TIMETABLE := 900
const MENU_LINE := 901
const MENU_TRIPS := 902
const LINE_LEAST_PX := 68.0
const LINE_MOST_PX := 130.0
## What a choice has beside its text: its edges, the arrow and the room for an ellipsis.
const CHOICE_EDGE_PX := 62.0

var store: TimetableStore
var line_sheet: LineSheet
var vehicle_sheet: VehicleSheet

var _grid := SheetGrid.new()
var _tab := LINE_TAB
var _switch := HBoxContainer.new()
var _tab_buttons: Array[Button] = [Button.new(), Button.new()]
var _room := Control.new()
var _more := MenuButton.new()
var _file := PopupMenu.new()
var _line := TimetableDialog.option()
var _line_menu := PopupMenu.new()
var _way := TimetableDialog.option()
var _day := TimetableDialog.option()
var _add := Button.new()
var _trips := PopupMenu.new()
var _duties := Button.new()
var _issues_button := Button.new()
var _side := VBoxContainer.new()
var _issues := ItemList.new()
var _issues_note := Label.new()
var _said := Label.new()
var _numbers := Label.new()
var _menu := PopupMenu.new()
var _empty := VBoxContainer.new()
var _empty_text := Label.new()
var _empty_new := Button.new()
var _empty_import := Button.new()
var _confirm := ConfirmationDialog.new()
var _on_confirm := Callable()

var _name_dialog := TimetableNameDialog.new()
var _line_dialog := TimetableLineDialog.new()
var _times_dialog := RunTimesDialog.new()
var _add_dialog := AddTripsDialog.new()
var _shift_dialog := ShiftTripsDialog.new()
var _duties_dialog := DutiesDialog.new()
var _show_dialog := ShowTrainsDialog.new()
var _days_dialog := DayTypesDialog.new()
var _files_dialog := TimetableFilesDialog.new()

var _in_window := false
var _side_chosen := false  # the user opened or closed the issues, so the width does not decide
var _naming_new := false
var _wanted_line := ""  # the line to show once the timetable is read


func _init() -> void:
	name = "Timetable"
	add_theme_constant_override(&"separation", 4)


func setup(from: TimetableStore) -> void:
	store = from
	line_sheet = LineSheet.new(store)
	vehicle_sheet = VehicleSheet.new(store)
	_build()
	for sheet: SheetModel in [line_sheet, vehicle_sheet]:
		sheet.said.connect(say)
	store.listed.connect(_show_state)
	store.opened.connect(_on_opened)
	store.changed.connect(_on_changed)
	store.checked.connect(_on_checked)
	store.said.connect(say)
	_show_state()


# --- what is shown ------------------------------------------------------------------------------------------------------------------------

func grid() -> SheetGrid:
	return _grid


func tab() -> int:
	return _tab


func show_tab(index: int) -> void:
	_set_tab(index)
	_on_tab(index)


func _set_tab(index: int) -> void:
	_tab = index
	_tab_buttons[index].set_pressed_no_signal(true)
	_tab_buttons[1 - index].set_pressed_no_signal(false)


func line_id() -> String:
	return TimetableDialog.chosen(_line)


func direction() -> int:
	return maxi(_way.selected, 0)


## The day type chosen, "" for every day.
func day() -> String:
	return TimetableDialog.chosen(_day)


## A day type for what needs one: the chosen one, else the first.
func one_day() -> String:
	if not day().is_empty():
		return day()
	return String(store.data.day_types[0]["code"]) if store.data != null else ""


func said_text() -> String:
	return _said.text


func numbers_text() -> String:
	return _numbers.text


func issues_list() -> ItemList:
	return _issues


func side() -> Control:
	return _side


## The button of the panel while there is nothing to show: a timetable's first, or a line's (T-323).
func empty_button() -> Button:
	return _empty_new


func add_trips_button() -> Button:
	return _add


func tab_button(index: int) -> Button:
	return _tab_buttons[index]


func more_button() -> MenuButton:
	return _more


func dialogs() -> Array[TimetableDialog]:
	return [_name_dialog, _line_dialog, _times_dialog, _add_dialog, _shift_dialog, _duties_dialog, _show_dialog, _days_dialog, _files_dialog]


func empty_text() -> String:
	return _empty_text.text if _empty.visible else ""


func say(text: String, kind := &"WarningLabel") -> void:
	_said.text = text
	_said.tooltip_text = text
	_said.theme_type_variation = &"MutedLabel" if text.is_empty() else kind  # no sign without words


## Shows a line, a direction and a day type in the line timetable.
func show_line(wanted: String, way := 0, wanted_day := EVERY_DAY) -> void:
	_fill_choices(wanted, way, wanted_day)
	show_tab(LINE_TAB)
	_show_line_sheet()


func _on_opened() -> void:
	_fill_choices(_wanted_line)
	_wanted_line = ""
	_side_chosen = false
	_fit_side()
	_grid.set_model(null)
	_show_state()
	if store.data != null and not store.data.lines.is_empty():
		_on_tab(_tab)


## Another read of the timetable, or an edit: the choices follow, then the table that is shown.
func _on_changed(moved: bool) -> void:
	_fill_choices(line_id() if _wanted_line.is_empty() else _wanted_line, direction(), day())
	if not _wanted_line.is_empty() and line_id() == _wanted_line:
		_wanted_line = ""
		_show_line_sheet()
	elif moved:
		if tab() == LINE_TAB:
			if line_sheet.line_id != line_id() or line_sheet.direction != direction() or line_sheet.day != day():
				_show_line_sheet()
			else:
				line_sheet.follow()
		else:
			vehicle_sheet.arrange()
	_show_state()
	_tell_cell()


func _on_checked() -> void:
	for sheet: SheetModel in [line_sheet, vehicle_sheet]:
		if sheet == _grid.model():
			sheet.call(&"mark_issues")
	_grid.redraw_cells()
	_issues.clear()
	for issue: Dictionary in store.issues():
		var text := issue_text(issue)
		var item := _issues.add_item(text)
		_issues.set_item_tooltip(item, text)
		if [StateNote.FAILED, StateNote.WARNING].has(StringName(String(issue["severity"]))):
			var state := StringName(String(issue["severity"]))
			_issues.set_item_icon(item, CoypuLook.painted_sign(state, CoypuLook.of(self, state)))
		_issues.set_item_custom_fg_color(item, {"error": get_theme_color(&"font_color", &"ErrorLabel"),
			"warning": get_theme_color(&"font_color", &"WarningLabel")}.get(String(issue["severity"]), get_theme_color(&"font_color", &"MutedLabel")))
	var count := store.issue_count()
	_issues_button.text = tr("Issues (%s)") % Fmt.count(count)
	_issues_button.icon = null  # the sign of the worst, and none for what is only told
	for severity: StringName in [StateNote.WARNING, StateNote.FAILED]:
		if store.issues().any(func(issue: Dictionary) -> bool: return issue["severity"] == String(severity)):
			_issues_button.icon = CoypuLook.painted_sign(severity, CoypuLook.of(self, severity))
	_show_state()
	_issues_note.text = tr("No issue found.") if count == 0 else tr_n("%s issue. Click it to go there.", "%s issues. Click one to go there.", count) \
		% Fmt.count(count)
	_tell_numbers()


static func issue_text(issue: Dictionary) -> String:
	var text := Messages.text(String(issue["key"]), issue.get("args", {}), String(issue.get("message", "")))
	return text.left(1).to_upper() + text.substr(1)


## The day's numbers, which stay in sight under the table.
func _tell_numbers() -> void:
	var numbers := store.summary(one_day()) if store.data != null else {}
	_numbers.text = short_numbers_of(numbers)
	_numbers.tooltip_text = numbers_of(numbers)
	var without := int(numbers.get("trips_without_length", 0))
	if without > 0:
		_numbers.tooltip_text += "\n" + tr_n("The kilometres leave out %s trip: the stops of its direction have no place on a run.",
			"The kilometres leave out %s trips: the stops of their directions have no place on a run.", without) % Fmt.count(without)


## The three numbers that are always in sight; the tooltip has the day, the duties and the kilometres too ([method numbers_of]).
static func short_numbers_of(summary: Dictionary) -> String:
	if summary.is_empty():
		return ""
	var trips := int(summary["trips"])
	var vehicles := int(summary["vehicles"])
	return " · ".join([TranslationServer.translate_plural("%s trip", "%s trips", trips) % Fmt.count(trips, true),
		TranslationServer.translate_plural("%s vehicle", "%s vehicles", vehicles) % Fmt.count(vehicles),
		TranslationServer.translate("%s h") % Fmt.number(float(summary["vehicle_hours"]), 1)])


static func numbers_of(summary: Dictionary) -> String:
	if summary.is_empty():
		return ""
	var trips := int(summary["trips"])
	var vehicles := int(summary["vehicles"])
	var blocks := int(summary["blocks"])
	var parts := PackedStringArray([String(summary["day_type"]) + ":",
		TranslationServer.translate_plural("%s trip", "%s trips", trips) % Fmt.count(trips, true),
		TranslationServer.translate_plural("%s vehicle", "%s vehicles", vehicles) % Fmt.count(vehicles),
		TranslationServer.translate_plural("%s duty", "%s duties", blocks) % Fmt.count(blocks),
		TranslationServer.translate("%s h") % Fmt.number(float(summary["vehicle_hours"]), 1),
		TranslationServer.translate("%s km") % Fmt.number(float(summary["kilometres"]), 1)])
	return parts[0] + " " + " · ".join(parts.slice(1))


## What the table shows when it is empty, and what can be pressed.
func _show_state() -> void:
	var there := store.data != null
	var has_line := there and not store.data.lines.is_empty()
	_empty.visible = not has_line
	_grid.visible = has_line
	_empty_new.text = tr("New timetable…") if not there else tr("New line…")
	_empty_text.text = tr("A timetable holds the trips of the lines and the duties of the vehicles. Make one, or read it from a spreadsheet.") if not there \
		else tr("The timetable has no line yet. Add one with its stops.")
	_switch.visible = has_line
	_day.visible = has_line
	for control: Control in [_line, _way, _add]:
		control.visible = has_line and _tab == LINE_TAB
	_duties.visible = has_line and _tab == VEHICLE_TAB
	_side.visible = has_line and _issues_button.button_pressed
	_issues_button.visible = has_line and store.issue_count() > 0
	_numbers.visible = has_line
	_fit_bar()
	if not has_line:
		say("")


func _fill_choices(wanted_line := "", way := 0, wanted_day := EVERY_DAY) -> void:
	_line.clear()
	_line.custom_minimum_size.x = LINE_LEAST_PX
	_way.clear()
	_day.clear()
	if store.data == null:
		return
	for line: Dictionary in store.data.lines:
		var text := tr("Line %s", "timetable") % String(line["number"])
		# The number of a line is always in sight, whatever room its name has.
		var number_px := _line.get_theme_font(&"font").get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, _line.get_theme_font_size(&"font_size")).x
		_line.custom_minimum_size.x = clampf(number_px + CHOICE_EDGE_PX, _line.custom_minimum_size.x, LINE_MOST_PX)
		if not String(line.get("name", "")).is_empty():
			text += " " + String(line["name"])
		_line.add_item(text)
		_line.set_item_metadata(_line.item_count - 1, String(line["id"]))
		if String(line["id"]) == wanted_line:
			_line.select(_line.item_count - 1)
	var line := store.data.line_of(line_id())
	for index in (line.get("directions", []) as Array).size():
		_way.add_item(way_text(line["directions"][index]))
	if way < _way.item_count:
		_way.select(way)
	if tab() == LINE_TAB:
		_day.add_item(tr("Every day"))
		_day.set_item_metadata(0, EVERY_DAY)
	for day_type: Dictionary in store.data.day_types:
		var name_ := String(day_type.get("name", ""))
		_day.add_item(String(day_type["code"]) if name_.is_empty() else name_ + " (" + String(day_type["code"]) + ")")
		_day.set_item_metadata(_day.item_count - 1, String(day_type["code"]))
		if String(day_type["code"]) == wanted_day:
			_day.select(_day.item_count - 1)
	for button: OptionButton in [_line, _way, _day]:
		button.tooltip_text = button.get_item_text(button.selected) if button.selected >= 0 else ""
	_fit_bar()


## A direction as it is chosen: its name, else from where to where.
static func way_text(way: Dictionary) -> String:
	var name_ := String(way.get("name", ""))
	return name_ if not name_.is_empty() else "%s → %s" % [way["stops"][0]["name"], way["stops"][-1]["name"]]


func _on_tab(index: int) -> void:
	if store.data == null:
		return
	_fill_choices(line_id(), direction(), one_day() if index == VEHICLE_TAB else day())
	_show_state()
	if index == LINE_TAB:
		_show_line_sheet()
	else:
		vehicle_sheet.show_day(one_day())
		_grid.set_model(vehicle_sheet)
	_on_checked()
	_tell_cell()


func _show_line_sheet() -> void:
	line_sheet.show_line(line_id(), direction(), day())
	_grid.set_model(line_sheet)
	_tell_numbers()


## The line under the table: the refused text's reason, else what the cell is.
func _tell_cell() -> void:
	if _grid.model() == null or _grid.columns() == 0:
		return
	var cell := _grid.cursor()
	var reason := _grid.reason_of(cell)
	if reason.is_empty():
		var chosen := _grid.selection().size
		reason = _grid.model().tip(cell).replace("\n", " · ") if chosen == Vector2i.ONE else tr("%s × %s cells") % [Fmt.count(chosen.y), Fmt.count(chosen.x)]
		_said.theme_type_variation = &"MutedLabel"
	else:
		_said.theme_type_variation = &"ErrorLabel"
	_said.text = reason
	_said.tooltip_text = reason


# --- the commands -------------------------------------------------------------------------------------------------------------------------

## The trips of the columns chosen.
func chosen_trips() -> Array[String]:
	var out: Array[String] = []
	var chosen := _grid.selection()
	for column in range(chosen.position.x, chosen.end.x):
		var trip := line_sheet.trip_at(column)
		if not trip.is_empty():
			out.append(String(trip["id"]))
	return out


## The stop of the cursor's row, or -1.
func _chosen_stop() -> int:
	var row: Array = line_sheet._row(_grid.cursor().y)
	return int(row[1]) if row[0] == LineSheet.STOP_ROW else -1


## Does what a menu's item asks for.
func run(command: int) -> void:
	match command:
		NEW:
			_naming_new = true
			_name_dialog.ask(tr("New timetable"), tr("Make"), tr("Timetable %s") % Fmt.count(store.entries().size() + 1))
		RENAME:
			_naming_new = false
			_name_dialog.ask(tr("Rename the timetable"), tr("Rename"), store.data.name)
		DELETE:
			_ask(tr("Delete the timetable %s? An undo brings it back.") % store.data.name, tr("Delete"), _delete)
		DAY_TYPES:
			_days_dialog.open()
		IMPORT:
			_files_dialog.open_import()
		EXPORT:
			_files_dialog.open_export(line_id(), one_day())
		LINE_NEW:
			_line_dialog.open_new()
		LINE_EDIT:
			_line_dialog.open_line(line_id())
		LINE_TIMES:
			_times_dialog.open(line_sheet)
		LINE_DELETE:
			_ask(tr("Delete line %s with its trips? An undo brings it back.") % store.data.line_of(line_id()).get("number", ""), tr("Delete"), _delete_line)
		CUT, COPY:
			DisplayServer.clipboard_set(_grid.copy_text())
			if command == CUT:
				_grid.clear_selection()
		PASTE:
			_grid.paste_text(DisplayServer.clipboard_get())
		FILL_DOWN, FILL_RIGHT:
			_grid.fill(command == FILL_RIGHT)
		TRIPS_SORT:
			line_sheet.arrange()
		STOP_INSERT:
			line_sheet.insert_stop(_chosen_stop() if _chosen_stop() >= 0 else line_sheet.stops().size())
		STOP_DELETE:
			line_sheet.remove_rows(_grid.selection().position.y, _grid.selection().end.y - 1)
		STOP_TIMING:
			if _chosen_stop() >= 0:
				line_sheet.toggle_timing_point(_chosen_stop())
		DUTY_LEAVE, DUTY_DELETE:
			vehicle_sheet.remove_rows(_grid.selection().position.y, _grid.selection().end.y - 1)
		VIEW_WINDOW:
			window_wanted.emit()
		VIEW_ARRIVALS, VIEW_DETAILS:
			if command == VIEW_ARRIVALS:
				line_sheet.arrivals = not line_sheet.arrivals
			else:
				line_sheet.details = not line_sheet.details
			line_sheet.arrange()
		VIEW_ISSUES:
			_issues_button.button_pressed = not _issues_button.button_pressed
			_choose_side()
		SHOW_TRAINS:
			_show_dialog.open(one_day())
		_:
			if command >= 1000:
				_open_entry(store.entries()[command - 1000])
			else:
				_run_trips(command)


func _run_trips(command: int) -> void:
	var trips := chosen_trips()
	if trips.is_empty():
		say(tr("Choose trips first: a cell in each one's column, or the letters above them."))
		return
	match command:
		TRIPS_SHIFT:
			_shift_dialog.open_shift(line_sheet, trips, _chosen_stop())
		TRIPS_BACK:
			_shift_dialog.open_copy(line_sheet, trips)
		TRIPS_PLAN:
			line_sheet.plan_from(trips[0])
			say(tr("The line's planned times are those of trip %s now.") % str(int(store.data.trips[trips[0]]["number"])), &"MutedLabel")
		TRIPS_DELETE:
			line_sheet.drop_trips(trips)


func _ask(question: String, button: String, action: Callable, title := "") -> void:
	_confirm.title = title if not title.is_empty() else tr("Delete?")
	_confirm.dialog_text = question
	_confirm.ok_button_text = button
	_on_confirm = action
	_confirm.popup_centered()


## Opens a timetable of the menu. One that cannot be read can only be deleted.
func _open_entry(entry: Dictionary) -> void:
	if entry.get("problem") == null:
		store.open(String(entry["id"]))
		return
	_ask(tr("The timetable %s cannot be read: %s. Delete it? An undo brings it back.") % [entry["name"], Messages.ref_text(entry["problem"])], tr("Delete"),
		_delete.bind(String(entry["id"])))


func _delete(timetable_id := "") -> void:
	var found := await store.result_of("timetable.delete", {"id": store.data.id if timetable_id.is_empty() else timetable_id})
	if found.has("error"):
		say(String(found["error"]))
	else:
		await store.refresh()


func _delete_line() -> void:
	var gone := line_id()
	store.edit({"lines": store.data.lines.filter(func(line: Dictionary) -> bool: return String(line["id"]) != gone)}, true)


## Coroutine. Makes a timetable of this name with the usual day types, opens it and asks for its first line.
func make_timetable(text: String) -> void:
	var found := await store.result_of("timetable.set", {"timetable": {"name": text, "day_types": DayTypesDialog.usual(), "lines": [], "trips": [], "blocks": []}})
	if found.has("error"):
		say(String(found["error"]))
		return
	await store.refresh()
	if await store.open(String(found["id"])) and is_visible_in_tree():
		_line_dialog.open_new()


func _on_named(text: String) -> void:
	if _naming_new:
		make_timetable(text)
	else:
		store.edit({"name": text})
		store.refresh()


## Goes to the cell an issue is about.
func go_to_issue(index: int) -> void:
	var issue: Dictionary = store.issues()[index]
	var trip: Dictionary = store.data.trips.get(issue.get("trip_id"), {}) if issue.get("trip_id") != null else {}
	var stop := LineSheet._stop_of(issue)
	if issue.get("block_id") != null or stop < 0 and issue.get("day_type") != null:
		if issue.get("day_type") != null:
			_fill_choices(line_id(), direction(), String(issue["day_type"]))
		elif issue.get("block_id") != null and store.data.blocks.has(issue["block_id"]):
			_fill_choices(line_id(), direction(), String(store.data.blocks[issue["block_id"]]["day_type"]))
		show_tab(VEHICLE_TAB)
		var row := vehicle_sheet.row_of_trip(String(trip["id"])) if not trip.is_empty() else vehicle_sheet.row_of_block(String(issue.get("block_id")))
		if row >= 0:
			_grid.go_to(Vector2i(VehicleSheet.TRIP if not trip.is_empty() else VehicleSheet.DUTY, row))
	elif not trip.is_empty():
		var shown := day() if (trip["day_types"] as Array).has(day()) else EVERY_DAY
		if tab() != LINE_TAB or line_id() != trip["line_id"] or direction() != int(trip["direction"]) or day() != shown:
			_set_tab(LINE_TAB)
			show_line(String(trip["line_id"]), int(trip["direction"]), shown)
		var column := line_sheet.column_of(String(trip["id"]))
		if column >= 0:
			_grid.go_to(Vector2i(column, line_sheet.row_of(stop) if stop >= 0 else 0))
	_grid.grab_focus()


# --- building -----------------------------------------------------------------------------------------------------------------------------

func _build() -> void:
	_build_bar()
	var middle := HBoxContainer.new()
	middle.size_flags_vertical = Control.SIZE_EXPAND_FILL
	middle.add_theme_constant_override(&"separation", 6)
	add_child(middle)
	_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	middle.add_child(_grid)
	_build_empty(middle)
	_side.custom_minimum_size.x = SIDE_PX
	_side.add_theme_constant_override(&"separation", 4)
	middle.add_child(_side)
	_issues_note.theme_type_variation = &"MutedLabel"
	_issues_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_issues_note.custom_minimum_size.x = SIDE_PX
	_side.add_child(_issues_note)
	_issues.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_issues.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_issues.item_selected.connect(go_to_issue)
	_side.add_child(_issues)
	var foot := HBoxContainer.new()
	foot.add_theme_constant_override(&"separation", 10)
	add_child(foot)
	_said.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_said.clip_text = true
	_said.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_said.mouse_filter = Control.MOUSE_FILTER_PASS
	_numbers.mouse_filter = Control.MOUSE_FILTER_PASS
	_numbers.theme_type_variation = &"MutedLabel"
	_issues_button.toggle_mode = true
	_issues_button.theme_type_variation = &"SegmentButton"
	_button(_issues_button, tr("Issues (%s)") % "0", tr("What the check found, beside the table"), _choose_side)
	foot.add_child(_said)
	foot.add_child(_issues_button)
	foot.add_child(_numbers)
	_grid.selection_changed.connect(_tell_cell)
	_grid.wrong_changed.connect(_tell_cell)
	_grid.message.connect(say)
	_grid.menu_requested.connect(_open_menu)
	_grid.asked.connect(func(question: String, action: Callable) -> void: _ask(question, tr("Add"), action, tr("Paste")))
	_grid.save_wanted.connect(func() -> void: save_wanted.emit())
	_menu.id_pressed.connect(run)
	add_child(_menu)
	_build_dialogs()
	resized.connect(_fit_side)


func _build_bar() -> void:
	var bar := HBoxContainer.new()
	bar.add_theme_constant_override(&"separation", 6)
	add_child(bar)
	_switch.add_theme_constant_override(&"separation", -1)
	var names := [tr("Line", "timetable tab"), tr("Vehicle", "timetable tab")]
	var tips := [tr("Line timetable") + ": " + tr("the stops with the times of each trip"), tr("Vehicle timetable") + ": " + tr("the vehicles' duties with their trips")]
	var group := ButtonGroup.new()
	for index: int in [LINE_TAB, VEHICLE_TAB]:
		var button := _tab_buttons[index]
		button.toggle_mode = true
		button.button_group = group
		button.theme_type_variation = &"SegmentButton"
		_button(button, names[index], tips[index], show_tab.bind(index))
		_switch.add_child(button)
	_set_tab(LINE_TAB)
	for button: OptionButton in [_line, _way, _day]:
		button.custom_minimum_size.x = LINE_LEAST_PX
		button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		button.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS_FORCE
	bar.resized.connect(_fit_bar)
	_line.item_selected.connect(func(_index: int) -> void: show_line(line_id(), 0, day()))
	_way.item_selected.connect(func(_index: int) -> void: show_line(line_id(), direction(), day()))
	_day.item_selected.connect(func(_index: int) -> void: _on_tab(_tab))
	_room.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_room.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_button(_add, tr("Add trips…"), tr("A trip every so many minutes, from a first to a last departure"), func() -> void: _add_dialog.open(line_sheet))
	_button(_duties, tr("Make duties…"), tr("The fewest vehicles that can run the day's trips"), func() -> void: _duties_dialog.open(one_day(), line_id()))
	_build_menu()
	for control: Control in [_switch, _line, _way, _day, _room, _add, _duties, _more]:
		bar.add_child(control)


## Each choice is as wide as its text while there is room, and the rest stands before the commands; without room they shorten alike.
func _fit_bar() -> void:
	var bar := _switch.get_parent() as HBoxContainer
	var free := bar.size.x + float(bar.get_theme_constant(&"separation"))
	for control: Control in [_switch, _add, _duties, _more]:
		if control.visible:
			free -= control.get_combined_minimum_size().x + bar.get_theme_constant(&"separation")
	var wanted := 0.0
	for button: OptionButton in [_line, _way, _day]:
		if button.visible:
			var px := button.get_theme_font(&"font").get_string_size(button.text, HORIZONTAL_ALIGNMENT_LEFT, -1, button.get_theme_font_size(&"font_size")).x
			button.size_flags_stretch_ratio = maxf(px + CHOICE_EDGE_PX, 1.0)
			wanted += button.size_flags_stretch_ratio
			free -= bar.get_theme_constant(&"separation")
	if wanted > free:  # the line then needs its number only
		_line.size_flags_stretch_ratio = _line.custom_minimum_size.x
	_room.visible = free - wanted > bar.get_theme_constant(&"separation")
	_room.size_flags_stretch_ratio = maxf(free - wanted - bar.get_theme_constant(&"separation"), 1.0)


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and is_node_ready() and store != null and store.data != null:
		_on_checked()  # the signs of the issues have the colours of the look


func _build_menu() -> void:
	_more.text = "⋯"
	_more.flat = false
	_more.focus_mode = Control.FOCUS_ALL
	_more.tooltip_text = tr("More commands of the timetable")
	_more.accessibility_name = _more.tooltip_text
	_fill(_file, [[NEW, tr("New timetable…")], [RENAME, tr("Rename…")], [DAY_TYPES, tr("Day types…")], [DELETE, tr("Delete…")], [],
		[IMPORT, tr("Import…")], [EXPORT, tr("Export…")]])
	_fill(_line_menu, [[LINE_NEW, tr("New line…")], [LINE_EDIT, tr("Properties…")], [LINE_TIMES, tr("Times from a run…")], [],
		[STOP_INSERT, tr("Insert a stop above the cursor")], [STOP_TIMING, tr("Timing point, or not")], [], [LINE_DELETE, tr("Delete the line…")]])
	_fill(_trips, [[TRIPS_SHIFT, tr("Shift…")], [TRIPS_BACK, tr("Copy to the other direction…")],
		[TRIPS_PLAN, tr("Take the planned times from this trip")], [], [TRIPS_SORT, tr("Sort by time")], [], [TRIPS_DELETE, tr("Delete the trips")]])
	var menu := _more.get_popup()
	menu.add_submenu_node_item(tr("Timetable"), _file, MENU_TIMETABLE)
	menu.add_submenu_node_item(tr("Line", "timetable"), _line_menu, MENU_LINE)
	menu.add_submenu_node_item(tr("Trips", "timetable"), _trips, MENU_TRIPS)
	menu.add_separator()
	menu.add_item(tr("Show as trains…"), SHOW_TRAINS)
	menu.set_item_tooltip(-1, tr("Plays the trips of a part of the day in 3D"))
	menu.add_separator()
	for item: Array in [[VIEW_ISSUES, tr("Issues beside the table")], [VIEW_ARRIVALS, tr("Arrivals and departures")],
			[VIEW_DETAILS, tr("Vehicles and notes of the trips")], [VIEW_WINDOW, tr("Own window")]]:
		menu.add_check_item(item[1], item[0])
	menu.id_pressed.connect(run)
	_more.about_to_popup.connect(_ready_menu)


## What can be done now, and what is switched on.
func _ready_menu() -> void:
	var menu := _more.get_popup()
	var has_line := store.data != null and not store.data.lines.is_empty()
	var on_line := has_line and _tab == LINE_TAB
	menu.set_item_tooltip(menu.get_item_index(MENU_TIMETABLE), store.data.name if store.data != null else "")
	for item: Array in [[MENU_LINE, on_line or store.data != null and not has_line], [MENU_TRIPS, on_line], [SHOW_TRAINS, has_line], [VIEW_ISSUES, has_line],
			[VIEW_ARRIVALS, on_line], [VIEW_DETAILS, on_line], [VIEW_WINDOW, has_line]]:
		menu.set_item_disabled(menu.get_item_index(item[0]), not item[1])
	for index in _line_menu.item_count:
		_line_menu.set_item_disabled(index, not has_line and _line_menu.get_item_id(index) != LINE_NEW)
	for item: Array in [[VIEW_ISSUES, _issues_button.button_pressed], [VIEW_ARRIVALS, line_sheet.arrivals], [VIEW_DETAILS, line_sheet.details], [VIEW_WINDOW, _in_window]]:
		menu.set_item_checked(menu.get_item_index(item[0]), item[1])
	_list_timetables()


func _choose_side() -> void:
	_side_chosen = true
	_show_state()


func _build_empty(parent: Control) -> void:
	_empty.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_empty.alignment = BoxContainer.ALIGNMENT_CENTER
	_empty.add_theme_constant_override(&"separation", 10)
	_empty_text.theme_type_variation = &"MutedLabel"
	_empty_text.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_empty_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_empty.add_child(_empty_text)
	var row := HBoxContainer.new()
	row.alignment = BoxContainer.ALIGNMENT_CENTER
	row.add_theme_constant_override(&"separation", 8)
	_empty.add_child(row)
	_empty_new.pressed.connect(func() -> void: run(NEW if store.data == null else LINE_NEW))
	_empty_import.text = tr("Import…")
	_empty_import.pressed.connect(func() -> void: run(IMPORT))
	row.add_child(_empty_new)
	row.add_child(_empty_import)
	parent.add_child(_empty)


func _build_dialogs() -> void:
	for dialog in dialogs():
		dialog.store = store
		add_child(dialog)
	_confirm.exclusive = false
	_confirm.confirmed.connect(func() -> void: _on_confirm.call())
	add_child(_confirm)
	_name_dialog.named.connect(_on_named)
	_line_dialog.stored.connect(func(stored_id: String) -> void: show_line(stored_id, 0, day()))
	_duties_dialog.made.connect(func(layover_s: float) -> void:
		store.min_layover_s = layover_s
		show_tab(VEHICLE_TAB))
	_show_dialog.made.connect(func(plan_id: String, told: String) -> void:
		say(told)
		EventBus.status_message.emit(told)
		plan_made.emit(plan_id))
	_files_dialog.imported.connect(func(timetable_id: String) -> void:
		await store.refresh()
		await store.open(timetable_id))


func show_dialog() -> ShowTrainsDialog:
	return _show_dialog


## The panel stands in its window now, or in the dock again.
func set_in_window(inside: bool) -> void:
	_in_window = inside


func _button(button: Button, text: String, tip: String, action: Callable) -> void:
	button.text = text
	button.tooltip_text = tip
	button.pressed.connect(action)


## Fills a menu with `[id, text]` items; an empty one is a line between them.
func _fill(menu: PopupMenu, items: Array) -> void:
	for item: Array in items:
		if item.is_empty():
			menu.add_separator()
		else:
			menu.add_item(item[1], item[0])
	menu.id_pressed.connect(run)


## The project's timetables stand under the commands of their menu, the open one checked.
func _list_timetables() -> void:
	var popup := _file
	while popup.item_count > 7:
		popup.remove_item(popup.item_count - 1)
	for id: int in [RENAME, DAY_TYPES, DELETE, EXPORT]:
		popup.set_item_disabled(popup.get_item_index(id), store.data == null)
	if store.entries().is_empty():
		return
	popup.add_separator()
	for index in store.entries().size():
		var entry: Dictionary = store.entries()[index]
		popup.add_radio_check_item(String(entry["name"]), 1000 + index)
		popup.set_item_auto_translate_mode(popup.item_count - 1, Node.AUTO_TRANSLATE_MODE_DISABLED)
		popup.set_item_checked(popup.item_count - 1, store.data != null and String(entry["id"]) == store.data.id)


func _open_menu(_cell: Vector2i, at: Vector2) -> void:
	_menu.clear()
	for item: Array in [[CUT, tr("Cut")], [COPY, tr("Copy")], [PASTE, tr("Paste")], [], [FILL_DOWN, tr("Fill down")], [FILL_RIGHT, tr("Fill right")], []] \
			+ (_line_items() if tab() == LINE_TAB else [[DUTY_LEAVE, tr("Take the trips out of their duty")], [DUTY_DELETE, tr("Delete the duty, keep its trips")]]):
		if item.is_empty():
			_menu.add_separator()
		else:
			_menu.add_item(item[1], item[0])
	_menu.reset_size()
	_menu.position = Vector2i(_grid.get_screen_position() + at)
	_menu.popup()


func _line_items() -> Array:
	if _grid.cursor().x < LineSheet.FIXED:
		return [[STOP_INSERT, tr("Insert a stop above the cursor")], [STOP_TIMING, tr("Timing point, or not")], [STOP_DELETE, tr("Delete the stops")]]
	return [[TRIPS_SHIFT, tr("Shift…")], [TRIPS_BACK, tr("Copy to the other direction…")], [TRIPS_PLAN, tr("Take the planned times from this trip")],
		[TRIPS_DELETE, tr("Delete the trips")]]


func _fit_side() -> void:
	_side.custom_minimum_size.x = SIDE_WIDE_PX if size.x >= 1100.0 else SIDE_PX
	if not _side_chosen and _issues_button.button_pressed != (size.x >= SIDE_LEAST_PX):
		_issues_button.set_pressed_no_signal(size.x >= SIDE_LEAST_PX)
	_show_state()
