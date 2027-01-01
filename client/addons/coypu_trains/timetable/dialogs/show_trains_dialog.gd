class_name ShowTrainsDialog
extends TimetableDialog
## Show as trains… (T-311): the trips of a part of a day become a service plan (T-295), which plays in 3D and is drawn as a time-distance
## diagram. The plan made last from the same timetable is replaced.

## The plan `plan_id` was made; `told` says what of the timetable it holds.
signal made(plan_id: String, told: String)

## `() -> Array` of the ids of the plans there are.
var plan_ids := Callable()
var _day := ""
var _from := LineEdit.new()
var _to := LineEdit.new()
var _plans := {}  # timetable id -> the plan made from it


func _init() -> void:
	super()
	name = "ShowTrainsDialog"
	title = tr("Show as trains")
	ok_button_text = tr("Show")
	add_field(tr("Departures from"), _from)
	add_field(tr("to"), _to)
	_from.text = "7:00"
	_to.text = "8:00"


func from_field() -> LineEdit:
	return _from


func to_field() -> LineEdit:
	return _to


func open(day: String) -> void:
	_day = day
	tell(tr("The trips of day type %s that depart in this time run in the 3D view and in the Trains tab. Their direction needs a run: ⋯, Line, Properties.") % day)
	popup_here()
	_from.grab_focus()
	_from.select_all()


func _submit() -> bool:
	var from := clock_in(_from, tr("Departures from"))
	var to := clock_in(_to, tr("to")) if not is_nan(from) else NAN
	if is_nan(to):
		return false
	if to <= from:
		refuse(tr("The end is before the start."))
		return false
	var params := {"id": store.data.id, "day_type": _day, "from_s": from, "to_s": to}
	var before := String(_plans.get(store.data.id, ""))
	if not before.is_empty() and plan_ids.is_valid() and (plan_ids.call() as Array).has(before):
		params["plan_id"] = before
	var found := await store.result_of("timetable.to_plan", params)
	if found.has("error"):
		refuse(String(found["error"]))
		return false
	_plans[store.data.id] = String(found["plan_id"])
	made.emit(String(found["plan_id"]), told_of(found, store.data))
	return true


## What was made, in words, with the trips left out: those without a run, and those that serve only a part of the line.
static func told_of(found: Dictionary, data: TimetableData) -> String:
	var trains := int(found["trains"])
	var out: String = TranslationServer.translate_plural("%s train from %s on.", "%s trains from %s on.", trains) \
		% [Fmt.count(trains), ClockText.text(float(found.get("start_s", 0.0)))]
	var without: Array = found.get("without_run", [])
	if not without.is_empty():
		out += " " + TranslationServer.translate_plural("%s trip has no run and is left out: %s", "%s trips have no run and are left out: %s", without.size()) \
			% [Fmt.count(without.size()), _numbers(without, data)]
	var parts: Array = found.get("part_only", [])
	if not parts.is_empty():
		out += " " + TranslationServer.translate_plural("%s trip serves only a part of the line and is left out: %s",
			"%s trips serve only a part of the line and are left out: %s", parts.size()) % [Fmt.count(parts.size()), _numbers(parts, data)]
	return out


static func _numbers(ids: Array, data: TimetableData) -> String:
	var numbers := PackedStringArray()
	for trip_id: String in ids.slice(0, 5):
		numbers.append(str(int((data.trips.get(trip_id, {"number": 0}) as Dictionary)["number"])))
	return ", ".join(numbers) + (", …" if ids.size() > 5 else "")
