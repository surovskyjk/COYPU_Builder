class_name TimetableData
extends RefCounted
## The client's copy of one timetable (`timetable.get`), and the changes of it (T-311). A change is the parameters of one `timetable.edit`;
## [method apply] does to the copy what the backend does to the timetable, so the table shows a typed cell at once.
##
## A trip's times come as pairs, arrival and departure of every stop, NAN where it does not stop. Nothing here asks the backend or draws.

var id := ""
var name := ""
var revision := 0
var day_types: Array = []
var lines: Array = []
var trips := {}  # id -> TripDTO
var blocks := {}  # id -> BlockDTO

var _planned := {}  # "line|direction" -> pairs from a departure at 0
var _times := {}  # trip id -> pairs
var _held := {}  # trip id -> {day type: block id}
var _held_known := false


static func of(result: Dictionary) -> TimetableData:
	var out := TimetableData.new()
	var dto: Dictionary = result.get("timetable", {})
	out.id = String(result.get("id", ""))
	out.revision = int(result.get("revision", 0))
	out.name = String(dto.get("name", ""))
	out.day_types = dto.get("day_types", [])
	out._set_lines(dto.get("lines", []))
	for trip: Dictionary in dto.get("trips", []):
		out.trips[String(trip["id"])] = whole(trip)
	for block: Dictionary in dto.get("blocks", []):
		out.blocks[String(block["id"])] = block
	return out


## JSON gives every number as a float, and the backend refuses "3.0" for a count.
static func whole(trip: Dictionary) -> Dictionary:
	trip["number"] = int(trip["number"])
	trip["direction"] = int(trip.get("direction", 0))
	return trip


func _set_lines(new_lines: Array) -> void:
	lines = new_lines
	_planned.clear()
	_times.clear()
	for line: Dictionary in lines:
		for direction: Dictionary in line["directions"]:
			if direction.get("run") is Dictionary:
				direction["run"]["direction"] = int(direction["run"]["direction"])


# --- reading ------------------------------------------------------------------------------------------------------------------------------

func line_of(line_id: String) -> Dictionary:
	for line: Dictionary in lines:
		if String(line["id"]) == line_id:
			return line
	return {}


func direction_of(line_id: String, direction: int) -> Dictionary:
	var line := line_of(line_id)
	return line["directions"][direction] if not line.is_empty() and direction < (line["directions"] as Array).size() else {}


func stops_of(line_id: String, direction: int) -> Array:
	return direction_of(line_id, direction).get("stops", [])


func day_codes() -> PackedStringArray:
	var out := PackedStringArray()
	for day: Dictionary in day_types:
		out.append(String(day["code"]))
	return out


## The codes `typed` names, parted by spaces or commas, in the timetable's order; empty when one of them is not a day type here.
func parse_days(typed: String) -> Array:
	var wanted := typed.replace(",", " ").replace(";", " ").split(" ", false)
	var out: Array = []
	for code in day_codes():
		for word: String in wanted:
			if word.to_lower() == code.to_lower() and not out.has(code):
				out.append(code)
	var found := 0
	for word: String in wanted:
		found += int(out.any(func(code: String) -> bool: return code.to_lower() == word.to_lower()))
	return out if found == wanted.size() else []


## The planned times of a direction for a departure at 0, as pairs. At the ends arrival and departure are one.
func planned(line_id: String, direction: int) -> PackedFloat64Array:
	var key := "%s|%d" % [line_id, direction]
	if not _planned.has(key):
		_planned[key] = plan_of(stops_of(line_id, direction))
	return _planned[key]


static func plan_of(stops: Array) -> PackedFloat64Array:
	var out := PackedFloat64Array()
	var at := 0.0
	for i in stops.size():
		at += float(stops[i].get("run_s", 0.0)) if i > 0 else 0.0
		out.append(at)
		at += float(stops[i].get("dwell_s", 0.0)) if i > 0 and i < stops.size() - 1 else 0.0
		out.append(at)
	return out


## The arrival and departure of a trip at every stop of its direction.
func times_of(trip: Dictionary) -> PackedFloat64Array:
	var key := String(trip.get("id", ""))
	var held: Variant = _times.get(key)
	if held != null:
		return held
	var out := PackedFloat64Array()
	var given: Variant = trip.get("times")
	if given == null:
		out = planned(String(trip["line_id"]), int(trip["direction"])).duplicate()
		for i in out.size():
			out[i] += float(trip["departure_s"])
	else:
		for time: Variant in given:
			out.append(float(time["arrival_s"]) if time != null else NAN)
			out.append(float(time["departure_s"]) if time != null else NAN)
	if trips.has(key):
		_times[key] = out
	return out


## `trip` with the times `pairs`, null when they are the planned ones. Empty when it stops at fewer than two stops.
func with_times(trip: Dictionary, pairs: PackedFloat64Array) -> Dictionary:
	var out := trip.duplicate()
	var plan := planned(String(trip["line_id"]), int(trip["direction"]))
	return _store_times(out, pairs, plan)


static func _store_times(out: Dictionary, pairs: PackedFloat64Array, plan: PackedFloat64Array) -> Dictionary:
	var times: Array = []
	var first := NAN
	var served := 0
	for i in range(0, pairs.size(), 2):
		if is_nan(pairs[i + 1]):
			times.append(null)
			continue
		if is_nan(first):
			first = pairs[i + 1]
		served += 1
		times.append({"arrival_s": pairs[i], "departure_s": pairs[i + 1]})
	if served < 2:
		return {}
	# At the ends of a trip arrival and departure are one, the time that is shown there.
	for way: Array in [range(times.size()), range(times.size() - 1, -1, -1)]:
		for k: int in way:
			if times[k] != null:
				times[k]["arrival_s"] = times[k]["departure_s"]
				break
	out["departure_s"] = first
	out["times"] = null if _is_plan(pairs, plan, first) else times
	return out


static func _is_plan(pairs: PackedFloat64Array, plan: PackedFloat64Array, departure: float) -> bool:
	if pairs.size() != plan.size():
		return false
	for i in pairs.size():
		var outer := i == 0 or i == pairs.size() - 2  # an end stop's arrival is its departure
		if is_nan(pairs[i]) or not outer and absf(pairs[i] - departure - plan[i]) > 0.5:
			return false
	return true


## The first and the last stop a trip serves: their indices.
func ends_of(trip: Dictionary) -> Vector2i:
	var times := times_of(trip)
	var out := Vector2i(-1, -1)
	for i in times.size() / 2:
		if not is_nan(times[2 * i + 1]):
			out = Vector2i(i if out.x < 0 else out.x, i)
	return out


func departure_of(trip: Dictionary) -> float:
	return float(trip["departure_s"])


func arrival_of(trip: Dictionary) -> float:
	var end := ends_of(trip).y
	return times_of(trip)[2 * end] if end >= 0 else departure_of(trip)


func stop_name(trip: Dictionary, index: int) -> String:
	var stops := stops_of(String(trip["line_id"]), int(trip["direction"]))
	return String(stops[index]["name"]) if index >= 0 and index < stops.size() else ""


## The trips of a direction that run on `day` ("" for every day), by departure.
func trips_on(line_id: String, direction: int, day := "") -> Array[String]:
	var out: Array[String] = []
	for trip_id: String in trips:
		var trip: Dictionary = trips[trip_id]
		if trip["line_id"] == line_id and int(trip["direction"]) == direction and (day.is_empty() or (trip["day_types"] as Array).has(day)):
			out.append(trip_id)
	return sorted_trips(out)


func sorted_trips(ids: Array[String]) -> Array[String]:
	var keyed: Array = []
	for trip_id in ids:
		keyed.append([departure_of(trips[trip_id]), int(trips[trip_id]["number"]), trip_id])
	keyed.sort()
	var out: Array[String] = []
	for key: Array in keyed:
		out.append(key[2])
	return out


## The duty that has the trip on `day`, or "".
func block_of(trip_id: String, day: String) -> String:
	if not _held_known:
		_held.clear()
		for block_id: String in blocks:
			for held: String in blocks[block_id]["trips"]:
				if not _held.has(held):
					_held[held] = {}
				_held[held][String(blocks[block_id]["day_type"])] = block_id
		_held_known = true
	return String((_held.get(trip_id, {}) as Dictionary).get(day, ""))


func block_numbered(number: String, day: String) -> String:
	for block_id: String in blocks:
		if String(blocks[block_id]["day_type"]) == day and String(blocks[block_id]["number"]).to_lower() == number.to_lower():
			return block_id
	return ""


## The duties of a day type, by number, "2" before "10".
func blocks_on(day: String) -> Array[String]:
	var out: Array[String] = []
	for block_id: String in blocks:
		if String(blocks[block_id]["day_type"]) == day:
			out.append(block_id)
	out.sort_custom(func(a: String, b: String) -> bool:
		return String(blocks[a]["number"]).naturalnocasecmp_to(String(blocks[b]["number"])) < 0)
	return out


## The next number no duty of the day type has.
func free_block_number(day: String) -> String:
	var number := 1
	while not block_numbered(str(number), day).is_empty():
		number += 1
	return str(number)


# --- changing -----------------------------------------------------------------------------------------------------------------------------

## A new id for a trip or a duty, in the form the backend's own have. The backend keeps an id it does not hold yet.
static func new_id() -> String:
	var bytes := Crypto.new().generate_random_bytes(16)
	bytes[6] = (bytes[6] & 0x0f) | 0x40
	bytes[8] = (bytes[8] & 0x3f) | 0x80
	var hex := bytes.hex_encode()
	return "-".join(PackedStringArray([hex.substr(0, 8), hex.substr(8, 4), hex.substr(12, 4), hex.substr(16, 4), hex.substr(20)]))


## A new trip, on the planned times.
static func new_trip(line_id: String, direction: int, number: int, days: Array, departure_s: float) -> Dictionary:
	return {"id": new_id(), "line_id": line_id, "direction": direction, "number": number, "day_types": days, "departure_s": departure_s,
		"times": null, "trainset_id": null, "note": ""}


static func new_block(number: String, day: String) -> Dictionary:
	return {"id": new_id(), "number": number, "name": "", "day_type": day, "trainset_id": null, "pull_out_s": null, "pull_in_s": null,
		"trips": [], "note": ""}


## Moves a trip, a copy of a stored one, by `by` seconds.
static func shift(trip: Dictionary, by: float) -> void:
	trip["departure_s"] = float(trip["departure_s"]) + by
	if trip.get("times") == null:
		return
	var times: Array = []
	for time: Variant in trip["times"]:
		times.append(null if time == null else {"arrival_s": float(time["arrival_s"]) + by, "departure_s": float(time["departure_s"]) + by})
	trip["times"] = times


## Does an edit to the copy, as the backend does it.
func apply(edit: Dictionary) -> void:
	if edit.get("name") is String:
		name = edit["name"]
	if edit.get("day_types") is Array:
		day_types = edit["day_types"]
	if edit.get("lines") is Array:
		_set_lines((edit["lines"] as Array).duplicate(true))
		for trip_id: String in trips.keys():
			if line_of(String(trips[trip_id]["line_id"])).is_empty():
				_drop_trip(trip_id)
	for trip_id: String in edit.get("drop_trips", []):
		_drop_trip(trip_id)
	for trip: Dictionary in edit.get("put_trips", []):
		trips[String(trip["id"])] = trip
		_times.erase(String(trip["id"]))
	for block_id: String in edit.get("drop_blocks", []):
		blocks.erase(block_id)
	for block: Dictionary in edit.get("put_blocks", []):
		var known: Array[String] = []
		for trip_id: String in block["trips"]:
			if trips.has(trip_id):
				known.append(trip_id)
		block["trips"] = Array(sorted_trips(known))
		blocks[String(block["id"])] = block
	_held_known = false


func _drop_trip(trip_id: String) -> void:
	trips.erase(trip_id)
	_times.erase(trip_id)
	for block_id: String in blocks:
		if (blocks[block_id]["trips"] as Array).has(trip_id):
			var block: Dictionary = (blocks[block_id] as Dictionary).duplicate()
			block["trips"] = (block["trips"] as Array).filter(func(held: String) -> bool: return held != trip_id)
			blocks[block_id] = block


## The `put_blocks` that give each trip of `numbers` (trip id -> a duty's number, "" for none) its duty on `day`. A number no duty has makes
## one.
func assigned(numbers: Dictionary, day: String) -> Array:
	var put := {}
	var made := {}  # number in small letters -> the id of a new duty
	for trip_id: String in numbers:
		var number := String(numbers[trip_id])
		var from := block_of(trip_id, day)
		var to := ""
		if not number.is_empty():
			to = block_numbered(number, day)
			if to.is_empty():
				to = String(made.get(number.to_lower(), ""))
			if to.is_empty():
				var fresh := new_block(number, day)
				to = String(fresh["id"])
				made[number.to_lower()] = to
				put[to] = fresh
		if from == to:
			continue
		for part: String in [from, to]:
			if not part.is_empty() and not put.has(part):
				put[part] = (blocks[part] as Dictionary).duplicate(true)
		if not from.is_empty():
			(put[from]["trips"] as Array).erase(trip_id)
		if not to.is_empty():
			(put[to]["trips"] as Array).append(trip_id)
	return put.values()


## The `put_blocks` that take trips out of the duties of days they do not run on any more. `put` holds the changed trips by id, and
## `changed_blocks` the duties changed already.
func released(put: Dictionary, changed_blocks: Array) -> Array:
	var out := {}
	for block: Dictionary in changed_blocks:
		out[block["id"]] = block
	for trip_id: String in put:
		for code in day_codes():
			var held := block_of(trip_id, code)
			if held.is_empty() or (put[trip_id]["day_types"] as Array).has(code):
				continue
			if not out.has(held):
				out[held] = (blocks[held] as Dictionary).duplicate(true)
			(out[held]["trips"] as Array).erase(trip_id)
	return out.values()
