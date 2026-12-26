class_name TimetableFixture
extends RefCounted
## A tram line that is worked out by hand, and a backend that keeps timetables in memory, for the tests of the timetable's tables (T-311). The
## stops are 2 minutes apart and a trip dwells 20 s at each inner one, so a trip of `n` stops takes `120 (n - 1) + 20 (n - 2)` seconds.

const LEG_S := 120.0
const DWELL_S := 20.0

var timetables := {}  # id -> TimetableDTO
var revision := 0
var calls: Array = []  # [method, params]
var issues: Array = []
## The next edit is refused with this message, once.
var refuse_next := ""
## What `timetable.import` answers, by the file's path: [the look without a timetable, the import into the open one].
var imports := {}
## The timetables that cannot be read: id -> the reason.
var broken := {}
var _undo: Array = []


static func stops(count: int, from_name := "Stop") -> Array:
	var out: Array = []
	for i in count:
		out.append({"stop_id": null, "name": "%s %d" % [from_name, i + 1], "station": 500.0 * i, "run_s": LEG_S if i > 0 else 0.0,
			"dwell_s": DWELL_S if i > 0 and i < count - 1 else 0.0, "timing_point": i == 0})
	return out


## Line 7 with `count` stops each way and a trip each way every ten minutes from 6:00, numbered 1, 3, 5 and 2, 4, 6.
static func timetable(count := 4, trips := 3) -> Dictionary:
	var back := stops(count)
	back.reverse()
	for i in count:
		back[i]["run_s"] = LEG_S if i > 0 else 0.0
		back[i]["timing_point"] = false
	var out := {"name": "Summer", "day_types": [{"code": "W", "name": "Working days"}, {"code": "Su", "name": "Sunday"}],
		"lines": [{"id": "line-7", "number": "7", "name": "Mill", "mode": "light_rail_tram", "colour": "#1f77b4", "directions": [
			{"name": "", "stops": stops(count), "run": null}, {"name": "", "stops": back, "run": null}]}],
		"trips": [], "blocks": []}
	for way in 2:
		for k in trips:
			out["trips"].append({"id": "t%d-%d" % [way, k], "line_id": "line-7", "direction": way, "number": 2 * k + 1 + way, "day_types": ["W"],
				"departure_s": 21600.0 + 600.0 * k + 60.0 * way, "times": null, "trainset_id": null, "note": ""})
	return out


static func duty(id: String, number: String, trips: Array, day := "W") -> Dictionary:
	return {"id": id, "number": number, "name": "", "day_type": day, "trainset_id": null, "pull_out_s": null, "pull_in_s": null, "trips": trips, "note": ""}


## A store on this backend with `dto` stored in it as the timetable "tt". It is not read yet.
func store_of(dto: Dictionary) -> TimetableStore:
	timetables["tt"] = dto
	var out := TimetableStore.new()
	out.requester = request
	return out


func sent(method: String) -> Array:
	return calls.filter(func(call_: Array) -> bool: return call_[0] == method).map(func(call_: Array) -> Dictionary: return call_[1])


## Coroutine. The backend: a frame later, with the numbers as JSON brings them.
func request(method: String, params: Dictionary) -> IpcEnvelope:
	calls.append([method, JSON.parse_string(JSON.stringify(params))])
	await (Engine.get_main_loop() as SceneTree).process_frame
	var reply := IpcEnvelope.new()
	reply.type = "res"
	match method:
		"timetable.list":
			var entries: Array = []
			for id: String in timetables:
				entries.append({"id": id, "name": timetables[id]["name"], "day_types": timetables[id]["day_types"], "lines": timetables[id]["lines"].size(),
					"trips": timetables[id]["trips"].size(), "blocks": timetables[id]["blocks"].size()})
				if broken.has(id):
					entries[-1]["problem"] = {"key": "", "args": {}, "message": broken[id]}
			reply.result = {"revision": revision, "timetables": entries}
		"timetable.get":
			reply.result = {"id": params["id"], "revision": revision, "timetable": (timetables[params["id"]] as Dictionary).duplicate(true)}
		"timetable.set":
			revision += 1
			timetables["made-%d" % revision] = (params["timetable"] as Dictionary).duplicate(true)
			reply.result = {"id": "made-%d" % revision, "revision": revision}
		"timetable.edit":
			if not refuse_next.is_empty():
				reply.type = "err"
				reply.error = {"code": "E_BAD_PARAMS", "message": refuse_next}
				refuse_next = ""
			else:
				_undo.append((timetables[params["id"]] as Dictionary).duplicate(true))
				_edit(timetables[params["id"]], params.duplicate(true))
				revision += 1
				reply.result = {"id": params["id"], "revision": revision, "trip_ids": [], "block_ids": []}
		"timetable.check":
			reply.result = {"revision": revision, "issues": issues, "issue_count": issues.size(), "summary": [{"day_type": "W",
				"trips": timetables[params["id"]]["trips"].size(), "vehicles": 2, "blocks": timetables[params["id"]]["blocks"].size(),
				"vehicle_hours": 12.5, "kilometres": 1234.0}]}
		"timetable.generate":
			var made: Array = []
			var at := float(params["first_s"])
			while at <= float(params["last_s"]):
				made.append({"id": "g%d" % made.size(), "line_id": params["line_id"], "direction": params["direction"],
					"number": params["number_from"] + made.size() * params["number_step"], "day_types": params["day_types"], "departure_s": at, "times": null,
					"trainset_id": null, "note": ""})
				at += float(params["headway_s"])
			reply.result = {"trips": JSON.parse_string(JSON.stringify(made))}
		"timetable.make_blocks":
			reply.result = {"blocks": [duty("made", "1", timetables[params["id"]]["trips"].map(func(trip: Dictionary) -> String: return trip["id"]))],
				"replaces": timetables[params["id"]]["blocks"].map(func(block: Dictionary) -> String: return block["id"])}
		"timetable.running_times":
			reply.result = {"revision": revision, "run": {"run_id": "run", "alignment_id": "a", "trainset_id": "v", "direction": 1.0}, "stops": [
				{"stop_id": "s1", "name": "Mill", "station": 0.0, "run_s": 0.0, "dwell_s": 0.0}, {"stop_id": "s2", "name": "", "station": 400.0, "run_s": 71.0,
				"dwell_s": 15.0}, {"stop_id": "s3", "name": "Park", "station": 900.0, "run_s": 100.0, "dwell_s": 0.0}]}
		"timetable.import":
			var answer: Dictionary = imports[params["path"]][1 if params.has("id") else 0]
			if answer.has("refused"):
				reply.type = "err"
				reply.error = {"code": "E_BAD_PARAMS", "message": answer["refused"]}
			else:
				reply.result = answer.merged({"id": params.get("id", "tt"), "revision": revision, "dry_run": params.get("dry_run", false)}, true)
		"timetable.to_plan":
			reply.result = {"plan_id": "plan", "revision": revision, "services": 2, "trains": 5, "start_s": params["from_s"], "without_run": ["t1-0"]}
		_:
			reply.type = "err"
			reply.error = {"code": "E_UNKNOWN_METHOD", "message": method}
	return reply


## Takes the last edit back, as the backend's undo does, and gives the event that tells of it.
func undo() -> Dictionary:
	timetables["tt"] = _undo.pop_back()
	revision += 1
	return {"revision": revision, "added": [], "changed": ["tt"], "removed": [], "own": true}


static func _edit(dto: Dictionary, params: Dictionary) -> void:
	for part: String in ["name", "day_types", "lines"]:
		if params.has(part):
			dto[part] = params[part]
	for part: String in ["trips", "blocks"]:
		for one: Dictionary in params.get("put_" + part, []):
			var at: int = (dto[part] as Array).find_custom(func(held: Dictionary) -> bool: return held["id"] == one["id"])
			if at >= 0:
				dto[part][at] = one
			else:
				dto[part].append(one)
		dto[part] = (dto[part] as Array).filter(func(held: Dictionary) -> bool: return not (params.get("drop_" + part, []) as Array).has(held["id"]))
