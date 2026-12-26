class_name ShiftTripsDialog
extends TimetableDialog
## Shift… and Copy to the other direction… (T-311): both ask for minutes and work on the chosen trips.

var sheet: LineSheet
var _trips: Array[String] = []
var _stop := 0
var _copy := false
var _by := LineEdit.new()
var _from_stop := CheckBox.new()


func _init() -> void:
	super()
	name = "ShiftTripsDialog"
	add_field(tr("Minutes"), _by)
	_body.add_child(_from_stop)
	_body.move_child(_from_stop, 1)


func by_field() -> LineEdit:
	return _by


func from_stop_box() -> CheckBox:
	return _from_stop


## Asks by how much the trips move; `stop` is the one the cursor is on, from which they can move alone.
func open_shift(for_sheet: LineSheet, trips: Array[String], stop: int) -> void:
	_open(for_sheet, trips, false)
	_stop = stop
	title = tr("Shift trips")
	ok_button_text = tr("Shift")
	_by.text = "+5"
	_by.tooltip_text = tr("+5 is five minutes later, -5 earlier, +30s half a minute later")
	_from_stop.visible = stop > 0
	_from_stop.button_pressed = false
	if stop > 0:
		_from_stop.text = tr("Only from %s on") % sheet.stops()[stop]["name"]
	tell(tr_n("%s trip is shifted.", "%s trips are shifted.", trips.size()) % Fmt.count(trips.size()))
	_show_it()


## Asks how long the vehicle stands at the end before the trip back.
func open_copy(for_sheet: LineSheet, trips: Array[String]) -> void:
	_open(for_sheet, trips, true)
	title = tr("Copy to the other direction")
	ok_button_text = tr("Copy")
	_by.text = "5"
	_by.tooltip_text = tr("The layover: how many minutes after a trip arrives the trip back departs")
	_from_stop.visible = false
	tell(tr_n("%s trip back is made, on the planned times and with the next number.", "%s trips back are made, on the planned times and with the next numbers.",
		trips.size()) % Fmt.count(trips.size()))
	_show_it()


func _open(for_sheet: LineSheet, trips: Array[String], copy: bool) -> void:
	sheet = for_sheet
	_trips = trips
	_copy = copy


func _show_it() -> void:
	popup_here()
	_by.grab_focus()
	_by.select_all()


func _submit() -> bool:
	if _copy:
		var layover := ClockText.parse_minutes(_by.text)
		if is_nan(layover) or _by.text.strip_edges().is_empty():
			refuse(tr("Write minutes: 5, 2.5 or 2:30."))
			return false
		sheet.copy_back(_trips, layover)
		return true
	var typed := _by.text.strip_edges()
	var by := ClockText.parse_shift(typed if typed.begins_with("+") or typed.begins_with("-") else "+" + typed)
	if is_nan(by):
		refuse(tr("Write minutes with a sign: +5 or -5, or seconds: +30s."))
		return false
	if not sheet.shift_trips(_trips, by, _stop if _from_stop.visible and _from_stop.button_pressed else 0):
		refuse(tr("A trip would leave the day, 0:00 to 30:00."))
		return false
	return true
