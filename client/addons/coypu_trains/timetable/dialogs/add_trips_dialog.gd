class_name AddTripsDialog
extends TimetableDialog
## Add trips… (T-311): a trip every so many minutes from a first to a last departure. The backend makes them, the dialog shows them, and Add
## stores the ones shown.

const PREVIEW_DELAY_S := 0.25

var sheet: LineSheet
var _first := LineEdit.new()
var _last := LineEdit.new()
var _every := LineEdit.new()
var _number := NumberField.new()
var _step := NumberField.new()
var _days := LineEdit.new()
var _vehicle := option()
var _trips: Array = []
var _serial := 0


func _init() -> void:
	super()
	name = "AddTripsDialog"
	title = tr("Add trips")
	ok_button_text = tr("Add")
	add_field(tr("First departure"), _first, tr("630, 6:30 or 6.30"))
	add_field(tr("Last departure"), _last, tr("No trip departs after it"))
	add_field(tr("Every [min]"), _every, tr("The time between two departures: 10, 7.5 or 7:30"))
	add_field(tr("Numbers from"), _number)
	add_field(tr("Number step"), _step)
	add_field(tr("Days", "timetable"), _days, tr("The codes of the day types, parted by spaces"))
	add_field(tr("Vehicle"), _vehicle)
	for field: LineEdit in [_first, _last, _every, _number, _step, _days]:
		field.text_changed.connect(func(_text: String) -> void: preview())
	_vehicle.item_selected.connect(func(_index: int) -> void: preview())


func open(for_sheet: LineSheet) -> void:
	sheet = for_sheet
	var data := store.data
	_days.text = sheet.day if not sheet.day.is_empty() else String(data.day_codes()[0])
	var ids := data.trips_on(sheet.line_id, sheet.direction)
	var highest := 0
	for trip_id in ids:
		highest = maxi(highest, int(data.trips[trip_id]["number"]))
	_number.set_value(highest + 2 if highest > 0 else 1 + sheet.direction)
	if _first.text.is_empty():
		_first.text = "6:00"
		_last.text = "8:00"
		_every.text = "10"
		_step.set_value(2)
	fill_vehicles(_vehicle)
	_trips = []
	popup_here()
	_first.grab_focus()
	_first.select_all()
	preview()


## The fields, in the order they are shown: first, last, every, numbers from, step, days.
func fields() -> Array[LineEdit]:
	return [_first, _last, _every, _number, _step, _days]


func trips() -> Array:
	return _trips


## The parameters of `timetable.generate` the fields stand for; empty while one of them is wrong.
func params() -> Dictionary:
	var first := ClockText.parse(_first.text)
	var last := ClockText.parse(_last.text)
	var every := ClockText.parse_minutes(_every.text) if not _every.text.strip_edges().is_empty() else NAN
	var days := store.data.parse_days(_days.text)
	if is_nan(first) or is_nan(last) or is_nan(every) or every < 10.0 or days.is_empty() or not _number.is_valid() or not _step.is_valid():
		return {}
	var out := {"id": store.data.id, "line_id": sheet.line_id, "direction": sheet.direction, "day_types": days, "first_s": first, "last_s": last,
		"headway_s": every, "number_from": roundi(_number.value()), "number_step": roundi(_step.value())}
	if not chosen(_vehicle).is_empty():
		out["trainset_id"] = chosen(_vehicle)
	return out


## Coroutine. Shows the trips the fields ask for, once the typing rests.
func preview() -> void:
	_serial += 1
	var serial := _serial
	_trips = []
	get_ok_button().disabled = true
	refuse("")
	if is_inside_tree():
		await get_tree().create_timer(PREVIEW_DELAY_S).timeout
	if serial == _serial:
		await _read(serial)


func _read(serial: int) -> void:
	var wanted := params()
	if wanted.is_empty():
		tell(tr("Give the first and the last departure, the minutes between them, the numbers and the days."))
		return
	var found := await store.result_of("timetable.generate", wanted)
	if serial != _serial:
		return
	if found.has("error"):
		tell("")
		refuse(String(found["error"]))
		return
	_trips = found["trips"]
	get_ok_button().disabled = _trips.is_empty()
	tell(told_of(_trips))


## The trips in words: how many, their departures, the first eight and the last, and their numbers.
static func told_of(trips_: Array) -> String:
	if trips_.is_empty():
		return TranslationServer.translate("No trip departs in this time.")
	var times := PackedStringArray()
	for i in trips_.size():
		if i < 8 or i == trips_.size() - 1:
			times.append(ClockText.text(float(trips_[i]["departure_s"])))
		elif i == 8:
			times.append("…")
	return TranslationServer.translate_plural("%s trip, number %s: %s", "%s trips, numbers %s: %s", trips_.size()) % [Fmt.count(trips_.size()),
		str(int(trips_[0]["number"])) if trips_.size() == 1 else "%d–%d" % [int(trips_[0]["number"]), int(trips_[-1]["number"])], ", ".join(times)]


func _submit() -> bool:
	if _trips.is_empty():
		_serial += 1  # the timer that waits has nothing left to do
		await _read(_serial)
	if _trips.is_empty():
		return false
	sheet.add_trips(_trips)
	return true
