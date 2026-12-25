class_name TimetableLineDialog
extends TimetableDialog
## A new line, or the open line's number, name and runs (T-311). A new line takes its stops from the text, one in a line with the minutes from
## the stop before after a tab or a semicolon, so a list copied from a spreadsheet goes in as it is. The stops and times of a run fill it.

## The line `line_id` was made or changed.
signal stored(line_id: String)

const MODES: Array[String] = ["light_rail_tram", "trolleybus", "road_service", "heavy_rail"]

var _line_id := ""
var _number := LineEdit.new()
var _name := LineEdit.new()
var _mode := option()
var _colour := ColorPickerButton.new()
var _runs: Array[OptionButton] = [option(), option()]
var _stops := TextEdit.new()
var _stops_caption := Label.new()
var _back := CheckBox.new()
var _filled := {}  # the stops of the last run read: {text, stops, run}


func _init() -> void:
	super()
	name = "TimetableLineDialog"
	_number.max_length = 12
	_name.max_length = 80
	add_field(tr("Number"), _number)
	add_field(tr("Name"), _name)
	for mode in MODES:
		_mode.add_item(mode_name(mode))
	add_field(tr("Mode"), _mode)
	_colour.edit_alpha = false
	_colour.color = Color("#1f77b4")
	add_field(tr("Colour"), _colour)
	add_field(tr("Run there"), _runs[0], tr("The computed run that plays the trips of the first direction in 3D"))
	add_field(tr("Run back"), _runs[1], tr("The computed run that plays the trips of the second direction in 3D"))
	_runs[0].item_selected.connect(func(_index: int) -> void: fill_from_run())
	_stops_caption.text = tr("Stops, one in a line, with the minutes from the stop before after a tab or a semicolon")
	_stops_caption.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_stops_caption.custom_minimum_size.x = WIDTH_PX - 40.0
	_stops.custom_minimum_size.y = 170.0
	_stops.placeholder_text = tr("Main Station\nMarket Square; 2\nHospital; 1:30")
	_back.text = tr("Trips go back over the same stops")
	_back.button_pressed = true
	for control: Control in [_stops_caption, _stops, _back]:
		_body.add_child(control)
		_body.move_child(control, _told.get_index())


static func mode_name(mode: String) -> String:
	match mode:
		"heavy_rail":
			return TranslationServer.translate("Railway")
		"trolleybus":
			return TranslationServer.translate("Trolleybus")
		"road_service":
			return TranslationServer.translate("Bus")
	return TranslationServer.translate("Tram")


func number_field() -> LineEdit:
	return _number


func stops_field() -> TextEdit:
	return _stops


func open_new() -> void:
	_line_id = ""
	title = tr("New line")
	ok_button_text = tr("Add")
	var number := 1
	while store.data.lines.any(func(line: Dictionary) -> bool: return String(line["number"]) == str(number)):
		number += 1
	_number.text = str(number)
	_name.text = ""
	_stops.text = ""
	_filled = {}
	_back.text = tr("Trips go back over the same stops")
	_show_new(true)
	for button in _runs:
		fill_runs(button)
	popup_here()
	_number.grab_focus()
	_number.select_all()


func open_line(line_id: String) -> void:
	var line := store.data.line_of(line_id)
	if line.is_empty():
		return
	_line_id = line_id
	title = tr("Line %s") % line["number"]
	ok_button_text = tr("Apply")
	_number.text = String(line["number"])
	_name.text = String(line.get("name", ""))
	_mode.select(maxi(MODES.find(String(line.get("mode", ""))), 0))
	if line.get("colour") is String:
		_colour.color = Color(String(line["colour"]))
	var ways: Array = line["directions"]
	_show_new(false)
	for way in 2:
		var run: Variant = ways[way].get("run") if way < ways.size() else null
		fill_runs(_runs[way], String(run["run_id"]) if run is Dictionary and run.get("run_id") is String else "")
		_runs[way].disabled = way >= ways.size()
	_back.visible = ways.size() == 1
	_back.text = tr("Add the way back over the same stops")
	_back.button_pressed = false
	popup_here()


func _show_new(fresh: bool) -> void:
	_stops_caption.visible = fresh
	_stops.visible = fresh
	_back.visible = fresh
	_back.button_pressed = fresh
	_runs[1].disabled = false


## The stops a text lists; empty when a time in it is wrong or there are fewer than two.
static func parse_stops(text: String) -> Array:
	var out: Array = []
	for row: String in text.split("\n", false):
		if row.strip_edges().is_empty():
			continue
		var parts := row.replace(";", "\t").split("\t")
		var run := parts[1].strip_edges() if parts.size() > 1 else ""
		var dwell := parts[2].strip_edges() if parts.size() > 2 else ""
		var run_s := ClockText.parse_minutes(run) if not run.is_empty() else 0.0
		if parts[0].strip_edges().is_empty() or is_nan(run_s) or not dwell.is_empty() and not dwell.is_valid_int():
			return []
		out.append({"stop_id": null, "name": parts[0].strip_edges(), "station": null, "run_s": run_s if not out.is_empty() else 0.0,
			"dwell_s": float(dwell.to_int()), "timing_point": false})
	return out if out.size() >= 2 else []


## The stops of the way back: the same in the other order, each leg with the time it takes there.
static func turned(stops: Array) -> Array:
	var out: Array = []
	for i in range(stops.size() - 1, -1, -1):
		var stop: Dictionary = (stops[i] as Dictionary).duplicate()
		stop["run_s"] = float(stops[i + 1]["run_s"]) if i + 1 < stops.size() else 0.0
		# A stop of the way there is another platform, and lies on another track.
		stop["stop_id"] = null
		stop["station"] = null
		out.append(stop)
	return out


## Coroutine. Fills the stops of a new line from the run chosen for the way there.
func fill_from_run() -> void:
	var run_id := chosen(_runs[0])
	if not _line_id.is_empty() or run_id.is_empty():
		return
	var found := await store.result_of("timetable.running_times", {"run_id": run_id})
	if found.has("error"):
		refuse(String(found["error"]))
		return
	var stops := RunTimesDialog.stops_of(found, 1.0)
	var rows := PackedStringArray()
	for stop: Dictionary in stops:
		rows.append("%s; %s; %d" % [stop["name"], ClockText.minutes_text(float(stop["run_s"])), int(stop["dwell_s"])])
	_stops.text = "\n".join(rows)
	_filled = {"text": _stops.text, "stops": stops}


## Coroutine. What a line's direction keeps of the run chosen in `button`, or null.
func _run_of(button: OptionButton) -> Variant:
	var run_id := chosen(button)
	if run_id.is_empty() or button.disabled:
		return null
	var found := await store.result_of("timetable.running_times", {"run_id": run_id})
	if found.get("run") is Dictionary:
		found["run"]["direction"] = int(found["run"]["direction"])
		return found["run"]
	return null


func _submit() -> bool:
	var number := _number.text.strip_edges()
	if number.is_empty():
		refuse(tr("Give the line a number."))
		return false
	for other: Dictionary in store.data.lines:
		if String(other["number"]) == number and String(other["id"]) != _line_id:
			refuse(tr("There is a line %s already.") % number)
			return false
	var lines := store.data.lines.duplicate(true)
	var line := {}
	if _line_id.is_empty():
		var stops: Array = _filled["stops"] if _filled.get("text", "") == _stops.text and not _filled.is_empty() else parse_stops(_stops.text)
		if stops.size() < 2:
			refuse(tr("List two stops at least, each with its minutes after a semicolon: Market Square; 2"))
			return false
		line = {"id": TimetableData.new_id(), "directions": [{"name": "", "stops": stops, "run": null}]}
		lines.append(line)
	else:
		for held: Dictionary in lines:
			if String(held["id"]) == _line_id:
				line = held
	if line.is_empty():
		return true  # taken out meanwhile
	if _back.visible and _back.button_pressed and (line["directions"] as Array).size() == 1:
		line["directions"].append({"name": "", "stops": turned(line["directions"][0]["stops"]), "run": null})
	for way in (line["directions"] as Array).size():
		var before: Variant = line["directions"][way].get("run")
		var before_id := String(before["run_id"]) if before is Dictionary and before.get("run_id") is String else ""
		if chosen(_runs[way]) != before_id:
			line["directions"][way]["run"] = await _run_of(_runs[way])
	line["number"] = number
	line["name"] = _name.text.strip_edges()
	line["mode"] = MODES[maxi(_mode.selected, 0)]
	line["colour"] = "#" + _colour.color.to_html(false)
	store.edit({"lines": lines}, true)
	stored.emit(String(line["id"]))
	return true
