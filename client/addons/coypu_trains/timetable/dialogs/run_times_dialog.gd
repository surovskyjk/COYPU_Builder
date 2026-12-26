class_name RunTimesDialog
extends TimetableDialog
## Times from a run… (T-311): the stops and the planned times of a direction from a computed run, rounded up so that a trip is never planned
## faster than its vehicle can go.

const ROUNDS: Array[float] = [1.0, 10.0, 30.0, 60.0]

var sheet: LineSheet
var _run := option()
var _round := option()
var _only_times := CheckBox.new()
var _found := {}


func _init() -> void:
	super()
	name = "RunTimesDialog"
	title = tr("Times from a run")
	ok_button_text = tr("Take the times")
	add_field(tr("Run"), _run)
	for step in ROUNDS:
		_round.add_item(tr("%s s") % Fmt.count(int(step)))
	add_field(tr("Round up to"), _round, tr("Each time from stop to stop is rounded up to this step"))
	_only_times.text = tr("Keep the stops' names")
	_body.add_child(_only_times)
	_body.move_child(_only_times, 1)
	_run.item_selected.connect(func(_index: int) -> void: read())
	_round.item_selected.connect(func(_index: int) -> void: _tell())


func open(for_sheet: LineSheet) -> void:
	sheet = for_sheet
	_found = {}
	var run: Variant = store.data.direction_of(sheet.line_id, sheet.direction).get("run")
	fill_runs(_run, String(run["run_id"]) if run is Dictionary and run.get("run_id") is String else "")
	_run.remove_item(0)
	if _run.item_count == 0:
		tell(tr("The project has no run. Compute one first, in the Animate tab."))
	elif _run.selected < 0:
		_run.select(0)
	get_ok_button().disabled = true
	popup_here()
	if _run.item_count > 0:
		read()


## Coroutine. Reads the times of the chosen run.
func read() -> void:
	get_ok_button().disabled = true
	var found := await store.result_of("timetable.running_times", {"run_id": chosen(_run)})
	if found.has("error"):
		_found = {}
		tell("")
		refuse(String(found["error"]))
		return
	refuse("")
	_found = found
	get_ok_button().disabled = (found["stops"] as Array).size() < 2
	var same := (found["stops"] as Array).size() == sheet.stops().size()
	_only_times.disabled = not same
	_only_times.button_pressed = same
	_tell()


func _tell() -> void:
	if _found.is_empty():
		return
	var stops := stops_of(_found, ROUNDS[maxi(_round.selected, 0)])
	if stops.size() < 2:
		tell(tr("The run stops at fewer than two stops, so it gives no times."))
		return
	var plan := TimetableData.plan_of(stops)
	tell(tr_n("%s stop from %s to %s, %s min", "%s stops from %s to %s, %s min", stops.size()) % [Fmt.count(stops.size()), stops[0]["name"],
		stops[-1]["name"], ClockText.minutes_text(plan[-1])])


## The stops of a line from `timetable.running_times`, each time rounded up to `step` seconds.
static func stops_of(found: Dictionary, step: float) -> Array:
	var out: Array = []
	for stop: Dictionary in found.get("stops", []):
		var name_ := String(stop.get("name", "")).strip_edges()
		out.append({"stop_id": stop.get("stop_id"), "name": name_ if not name_.is_empty() else TranslationServer.translate("Stop %s") % str(out.size() + 1),
			"station": stop.get("station"), "run_s": ceilf(float(stop["run_s"]) / step - 1e-6) * step if not out.is_empty() else 0.0,
			"dwell_s": float(stop["dwell_s"]), "timing_point": false})
	return out


func _submit() -> bool:
	if _found.is_empty():
		return false
	var stops := stops_of(_found, ROUNDS[maxi(_round.selected, 0)])
	var before := sheet.stops()
	if _only_times.button_pressed and before.size() == stops.size():
		for i in stops.size():
			stops[i]["name"] = before[i]["name"]
			stops[i]["timing_point"] = before[i].get("timing_point", false)
	sheet.take_stops(stops, _found.get("run"))
	return true
