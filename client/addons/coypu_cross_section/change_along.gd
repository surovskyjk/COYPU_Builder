class_name ChangeAlong
extends RefCounted
## What *Change from here to there* and *Split here* / *Join here* write into a parameter's table (T-321), as plain functions on the table
## held when they are called: an edit that waited for another one is built on what that one left.
##
## A change is a dictionary `{start, from, auto, to, over, stay, end, unit}`: it starts at the station `start` with the value `from` (`auto`:
## what the table says there), reaches the typed value `to` after `over` metres, and, when `stay` is not NAN, goes back `stay` metres later.
## `end` is the region's last station.
##
## Outside the change the table's values stay what they were. *Back* returns to what the table says where the way back ends. Without it the new
## value holds until one length `over` before the next later point, then runs to that point's value; without room for that, straight to it.

const EPS := 1e-9


## The new value a person typed for a value that was `before` (an expression): `{text, error}`, one of them empty. A sign makes it a
## difference; an equals sign makes it the value itself, also a negative one.
static func typed_value(typed: String, before: String, unit: String) -> Dictionary:
	var body := SectionValues.stored(typed)
	if body.begins_with("="):
		body = body.substr(1).strip_edges()
		return {"text": body, "error": "" if not body.is_empty() else TranslationServer.translate("Type the new value after the equals sign.")}
	if not (body.begins_with("+") or body.begins_with("-") or body.begins_with("−")):
		return {"text": body, "error": ""}
	var part := body.substr(1).strip_edges()
	var sign_of := 1.0 if body.begins_with("+") else -1.0
	var amount := SectionValues.number_of(part)
	var base := SectionValues.number_of(before)
	if is_nan(amount) or is_nan(base):
		return _refused(TranslationServer.translate("This difference cannot be read. Type it with its unit, such as +5 cm, or type the new value itself."))
	var held_symbol := SectionValues.symbol_of(before)
	var symbol := SectionValues.symbol_of(part)
	if SectionValues.is_slope(before) or SectionValues.is_slope(part):
		return _refused(TranslationServer.translate("A difference to a slope written 1:n is not clear. Type the new slope itself, such as 1:1.25."))
	if symbol.is_empty():
		if held_symbol in ["%", "‰"]:
			return _refused(TranslationServer.translate("Is this a number or %s? Type the difference with its unit, such as +1 %s.") % [held_symbol, held_symbol])
		amount *= float(SectionValues.UNITS.get(held_symbol, 1.0))
	elif symbol in ["%", "‰"]:
		if not unit.is_empty():
			amount *= base  # five per cent of a length
		elif not held_symbol in ["%", "‰"]:
			return _refused(TranslationServer.translate("Per cent of what is not clear for a plain number. Type the new value itself."))
	elif SectionValues.kind_of(symbol) != SectionValues.kind_of(held_symbol):
		return _refused(TranslationServer.translate("The difference has another unit than the value: type it in the same kind of unit."))
	return {"text": SectionValues.text_like(base + sign_of * amount, before, unit), "error": ""}


static func _refused(sentence: String) -> Dictionary:
	return {"text": "", "error": sentence}


static func _point(station: float, value: String) -> Dictionary:
	return {"station": station, "value": value}


static func _before(points: Array, station: float) -> Array:
	return points.filter(func(point: Dictionary) -> bool: return float(point["station"]) < station - SectionValues.MIN_STEP_M)


static func _after(points: Array, station: float) -> Array:
	return points.filter(func(point: Dictionary) -> bool: return float(point["station"]) > station + SectionValues.MIN_STEP_M)


## What the table `points` says at `station`, as an expression in the form of its points; "" when it holds none, or one cannot be read.
static func said_at(points: Array, station: float, unit: String) -> String:
	for point: Dictionary in points:
		if absf(float(point["station"]) - station) <= SectionValues.MIN_STEP_M:
			return String(point["value"])
	var pairs := SectionValues.numbers(points)
	if pairs.is_empty():
		return ""
	var value := SectionValues.value_at(pairs, station)
	for index in pairs.size():
		if absf(float(pairs[index][1]) - value) < EPS:
			return String((points[index] as Dictionary)["value"])
	return SectionValues.text_like(value, String((points[0] as Dictionary)["value"]), unit)


## The table after `change` on the table `points`: `{points, error, from, to, back, kind, next, end_value}`. `points` is empty when `error`
## says why; the others word it ([method sentence]).
static func built(points: Array, change: Dictionary) -> Dictionary:
	var unit := String(change.get("unit", ""))
	var start := float(change["start"])
	var over := float(change["over"])
	var stay := float(change.get("stay", NAN))
	var end := float(change["end"])
	var table_there := said_at(points, start, unit)
	var from := SectionValues.stored(String(change["from"]))
	if bool(change.get("auto", false)) and not table_there.is_empty():
		from = table_there
	var typed := typed_value(String(change["to"]), from, unit)
	var to := String(typed["text"])
	var out := {"points": [], "error": String(typed["error"]), "from": from, "to": to, "back": "", "kind": &"stays", "next": {}, "end_value": ""}
	if from.is_empty() or to.is_empty() or _equal(from, to):
		if String(out["error"]).is_empty():
			out["error"] = TranslationServer.translate("Type the new value.")
		return out
	if start >= end - SectionValues.MIN_STEP_M:
		out["error"] = TranslationServer.translate("The change must start before the region's end.")
		return out
	var full := start + over
	var made: Array = [_point(start, from), _point(full, to)]
	var last := full
	if not is_nan(stay):
		last = full + stay + over
		# A table goes back to what it says where the way back ends, so nothing changes after it.
		var back := from if table_there.is_empty() else said_at(points, last, unit)
		out["back"] = back
		out["kind"] = &"back"
		if stay >= SectionValues.MIN_STEP_M:
			made.append(_point(full + stay, to))
		made.append(_point(last, back))
	else:
		var later := _after(points, full)
		if not later.is_empty():
			var next: Dictionary = later[0]
			out["next"] = next
			out["kind"] = &"straight"
			if float(next["station"]) - over > full + SectionValues.MIN_STEP_M:
				made.append(_point(float(next["station"]) - over, to))
				out["kind"] = &"until"
	var clipped := clip(made, end)
	if clipped.size() != made.size() or not is_equal_approx(float((clipped[-1] as Dictionary)["station"]), float((made[-1] as Dictionary)["station"])):
		out["end_value"] = String((clipped[-1] as Dictionary)["value"])
	elif float(out["next"].get("station", -INF)) > end + SectionValues.MIN_STEP_M:
		out["end_value"] = said_at(made + [out["next"]], end, unit)
	var table := _before(points, start)
	table.append_array(clipped)
	table.append_array(_after(points, last))
	out["points"] = table.duplicate(true)
	return out


static func _equal(a: String, b: String) -> bool:
	return a == b or absf(SectionValues.number_of(a) - SectionValues.number_of(b)) < EPS


## `made` cut at the region's last station `end`: what would lie past it is one point at the end with the value the line has there.
static func clip(made: Array, end: float) -> Array:
	if float((made[-1] as Dictionary)["station"]) <= end + SectionValues.MIN_STEP_M or SectionValues.numbers(made).is_empty():
		return made
	var out := _before(made, end)
	out.append(_point(end, said_at(made, end, "")))
	return out


## The table that goes from the bed's state `now` at `start` to the state `to` ("0" one bed, "1" two) over `over` metres. The points that
## follow go up to the first that has the new state already, so a later way back stays.
static func turned(points: Array, start: float, now: String, to: String, over: float, end: float) -> Array:
	var table := _before(points, start)
	var full := start + over
	table.append_array(clip([_point(start, now), _point(full, to)], end))
	var later := _after(points, full)
	for index in later.size():
		if _equal(String((later[index] as Dictionary)["value"]), to):
			table.append_array(later.slice(index))
			break
	return table.duplicate(true)


## The sentence under the dialog's graph: what `result` ([method built]) will be along the track.
static func sentence(points: Array, change: Dictionary, result: Dictionary) -> String:
	var start := float(change["start"])
	var full := start + float(change["over"])
	var from := SectionValues.shown(String(result["from"]))
	var to := SectionValues.shown(String(result["to"]))
	var there := said_at(points, start, String(change.get("unit", "")))
	var head := TranslationServer.translate("%s up to %s", "a value and a station: the beginning of a sentence") % [from, Fmt.station(start)]
	if not _before(points, start).is_empty():
		if _equal(String(result["from"]), there):
			head = TranslationServer.translate("As the table says up to %s", "a station: the beginning of a sentence") % Fmt.station(start)
		else:
			head = TranslationServer.translate("%s at %s", "a value and a station: the beginning of a sentence") % [from, Fmt.station(start)]
	var text := ""
	var next: Dictionary = result["next"]
	match result["kind"]:
		&"back":
			var turn := full + float(change["stay"])
			var last := turn + float(change["over"])
			if _after(points, last).is_empty() and _equal(String(result["back"]), String(result["from"])):
				text = TranslationServer.translate("%s, %s from %s to %s, and %s again from %s.", "the beginning; a value, two stations; a value, a station") % [
					head, to, Fmt.station(full), Fmt.station(turn), SectionValues.shown(String(result["back"])), Fmt.station(last)]
			else:
				text = _until(head, to, full, turn, String(result["back"]), last)
		&"until":
			var at := float(next["station"])
			text = _until(head, to, full, at - float(change["over"]), String(next["value"]), at)
		&"straight":
			text = TranslationServer.translate("%s, %s at %s, then straight to %s at %s, as the table says.",
				"the beginning; a value, a station; a value, a station") % [head, to, Fmt.station(full),
				SectionValues.shown(String(next["value"])), Fmt.station(float(next["station"]))]
		_:
			text = TranslationServer.translate("%s and %s from %s on.", "the beginning; a value, a station") % [head, to, Fmt.station(full)]
	if not String(result["end_value"]).is_empty():
		text += " " + TranslationServer.translate("The region ends at %s: the value there is %s.") % [Fmt.station(float(change["end"])),
			SectionValues.shown(String(result["end_value"]))]
	return text


static func _until(head: String, to: String, full: float, turn: float, value: String, at: float) -> String:
	return TranslationServer.translate("%s, %s from %s to %s, then %s from %s on, as the table says.",
		"the beginning; a value, two stations; a value, a station") % [head, to, Fmt.station(full), Fmt.station(turn), SectionValues.shown(value), Fmt.station(at)]
