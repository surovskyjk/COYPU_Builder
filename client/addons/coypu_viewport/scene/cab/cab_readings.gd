class_name CabReadings
extends RefCounted
## Every value the driver's desk shows (T-327), read from the run, the line and the permitted speeds the project has. It computes nothing the backend
## owns: it looks values up and measures how far ahead along the line they lie. What the project does not have is NAN or an empty list,
## and the display then says so or shows nothing.

const AHEAD_M := 4000.0
const GRADIENT_STEP_M := 50.0
## A speed counts as lower from this much on, so that the noise of 32-bit columns is no restriction.
const LOWER_MS := 0.28
const KMH := 3.6
const NO_TARGET := &""
const TO_SPEED := &"speed"
const TO_STOP := &"stop"

const EMPTY := {
	"bound": false, "speed_ms": 0.0, "accel": 0.0, "force_kn": NAN, "force_top_kn": NAN, "permitted_ms": NAN, "tier": "", "provisional": false, "judged": false,
	"target": NO_TARGET, "target_m": NAN, "target_ms": NAN, "stop_name": "", "stop_m": NAN, "at_stop": false, "gradient": NAN,
	"gradients": [], "speeds": [], "stops_ahead": [], "stops": [], "time_s": 0.0, "plan_clock": false, "station_m": NAN, "top_ms": 0.0, "train": "", "run_is_old": false,
}


## The readings of `run` at the clock's time `t`. `line` is the track as it is now, null while it is read anew: then there are no gradients. `stops` are [method RunTable.stop_times]. `permitted` is `{tier, converged,
## station: PackedFloat64Array, speed_ms: PackedFloat64Array}`, or empty when the project has no permitted speed for this run's tier
## ([PermittedSpeeds]).
static func read(run: RunTable, line: AlignmentTable, stops: Array[Dictionary], t: float, permitted := {}) -> Dictionary:
	var out := EMPTY.duplicate(true)
	if run == null or run.row_count() == 0:
		return out
	var way := 1.0 if run.direction() >= 0 else -1.0
	var here := run.station_at(t)
	out["bound"] = true
	out["time_s"] = t
	out["station_m"] = here
	out["speed_ms"] = maxf(run.speed_at(t), 0.0)
	out["accel"] = run.accel_at(t)
	out["top_ms"] = run.top_speed()
	if run.has_forces():
		out["force_kn"] = run.traction_at(t) - absf(run.braking_at(t))
		out["force_top_kn"] = run.top_force()
	_read_stops(out, stops, t, here, way)
	if not permitted.is_empty():
		_read_permitted(out, permitted, here, way)
	if line != null and line.row_count() > 1:
		_read_gradients(out, line, here, way)
	if out["target"] == NO_TARGET or not is_nan(out["stop_m"]) and float(out["stop_m"]) < float(out["target_m"]):
		if not is_nan(out["stop_m"]):
			out["target"] = TO_STOP
			out["target_m"] = out["stop_m"]
			out["target_ms"] = 0.0
	return out


static func _read_stops(out: Dictionary, stops: Array[Dictionary], t: float, here: float, way: float) -> void:
	for entry: Dictionary in stops:
		var stop: Dictionary = entry["stop"]
		var name := String(stop.get("name", "")).strip_edges()
		var arrive := float(entry["arrive_s"])
		var depart := float(entry["depart_s"])
		var ahead := (float(stop.get("station_m", here)) - here) * way
		out["stops"].append({"name": name, "arrive_s": arrive, "depart_s": depart, "passed": depart < t})
		if t >= arrive and t <= depart:
			out["at_stop"] = true
			out["stop_name"] = name
		elif arrive > t and ahead >= 0.0:
			if is_nan(out["stop_m"]):
				out["stop_m"] = ahead
				if not out["at_stop"]:
					out["stop_name"] = name
			if ahead <= AHEAD_M:
				out["stops_ahead"].append({"name": name, "m": ahead})


## The permitted speed here, the changes ahead, and the first lower one: the least speed of the first fall ahead, where it is reached.
static func _read_permitted(out: Dictionary, permitted: Dictionary, here: float, way: float) -> void:
	var stations: PackedFloat64Array = permitted["station"]
	var speeds: PackedFloat64Array = permitted["speed_ms"]
	var now := speed_at(stations, speeds, here, way)
	if is_nan(now):
		return
	out["permitted_ms"] = now
	out["tier"] = String(permitted.get("tier", ""))
	out["provisional"] = not bool(permitted.get("converged", true))
	var n := stations.size()
	var i := 0 if way > 0.0 else n - 1
	var step := 1 if way > 0.0 else -1
	var held := now
	var falling := false
	while i >= 0 and i < n:
		var ahead := (stations[i] - here) * way
		var value := speeds[i]
		if ahead > 0.0:
			if out["target"] == NO_TARGET:
				if value < now - LOWER_MS:
					falling = true
				if falling and value > held - 1e-4:
					out["target"] = TO_SPEED
					out["target_ms"] = held
				elif falling:
					out["target_m"] = ahead
			if ahead <= AHEAD_M and absf(value - (held if out["speeds"].is_empty() else float(out["speeds"][-1]["ms"]))) > LOWER_MS:
				out["speeds"].append({"m": ahead, "ms": value})
			held = value
		if ahead > AHEAD_M and not falling:
			break
		i += step
	if falling and out["target"] == NO_TARGET:
		out["target"] = TO_SPEED
		out["target_ms"] = held
	top_up(out, speeds)


static func top_up(out: Dictionary, speeds: PackedFloat64Array) -> void:
	for value in speeds:
		out["top_ms"] = maxf(out["top_ms"], value)


## The speed at `station`: linear between the two stations around it. Where two share a station (a step) the one that lies ahead counts. NAN
## outside the line.
static func speed_at(stations: PackedFloat64Array, speeds: PackedFloat64Array, station: float, way: float) -> float:
	var n := mini(stations.size(), speeds.size())
	if n == 0 or station < stations[0] - RunTable.STATION_TOL_M or station > stations[n - 1] + RunTable.STATION_TOL_M:
		return NAN
	var i := stations.bsearch(station, way < 0.0)
	if way > 0.0:
		while i < n - 1 and stations[i + 1] <= station:
			i += 1
		if i < n and stations[i] <= station:
			return lerpf(speeds[i], speeds[i + 1], (station - stations[i]) / (stations[i + 1] - stations[i])) if i < n - 1 else speeds[i]
	if i <= 0:
		return speeds[0]
	if i >= n:
		return speeds[n - 1]
	var span := stations[i] - stations[i - 1]
	return speeds[i] if span <= 0.0 else lerpf(speeds[i - 1], speeds[i], (station - stations[i - 1]) / span)


## The gradients ahead as the train meets them, uphill positive, in whole per mille: `[from_m, to_m, permille]` each.
static func _read_gradients(out: Dictionary, line: AlignmentTable, here: float, way: float) -> void:
	var stations := line.stations()
	var column := line.gradient_column()
	if column.is_empty():
		return
	var last := stations.size() - 1
	out["gradient"] = line.sample(here).gradient * way * 1000.0
	var ahead := 0.0
	while ahead < AHEAD_M:
		var middle := here + (ahead + GRADIENT_STEP_M * 0.5) * way
		if middle < stations[0] or middle > stations[last]:
			break
		var value := roundi(_gradient(stations, column, middle) * way * 1000.0)
		var rows: Array = out["gradients"]
		if not rows.is_empty() and int(rows[-1][2]) == value:
			rows[-1][1] = ahead + GRADIENT_STEP_M
		else:
			rows.append([ahead, ahead + GRADIENT_STEP_M, value])
		ahead += GRADIENT_STEP_M


static func _gradient(stations: PackedFloat64Array, column: PackedFloat32Array, station: float) -> float:
	var i := clampi(stations.bsearch(station, false) - 1, 0, stations.size() - 2)
	var span := stations[i + 1] - stations[i]
	return column[i] if span <= 0.0 else lerpf(column[i], column[i + 1], clampf((station - stations[i]) / span, 0.0, 1.0))


## Where the power and brake controller stands for these readings, 1 full power to −1 full braking: the force over the run's greatest, or without
## forces the acceleration over 1 m/s². It follows the run; it is no command the project has.
static func lever(readings: Dictionary) -> float:
	var top := float(readings["force_top_kn"])
	if not is_nan(readings["force_kn"]) and top > 0.0:
		return clampf(float(readings["force_kn"]) / top, -1.0, 1.0)
	return clampf(float(readings["accel"]), -1.0, 1.0)
