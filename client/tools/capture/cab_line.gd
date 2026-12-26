class_name CabLine
extends RefCounted
## A made-up line and a made-up run on it for the driver's cab (T-327): curves, gradients, stops and permitted speeds with every case the desk shows. The
## tests and the pictures use it; no value is a real line's.

const STEP_M := 5.0
const LENGTH_M := 6000.0
## Where the curvature reaches a new value (1/m, to the left positive), linear in between.
const _CURVES: Array[Vector2] = [Vector2(0, 0), Vector2(700, 0), Vector2(800, 0.0016), Vector2(1300, 0.0016), Vector2(1400, 0), Vector2(1900, 0),
	Vector2(2000, -0.0011), Vector2(2900, -0.0011), Vector2(3000, 0), Vector2(6000, 0)]
## From where the gradient is so many per mille in the direction of rising stations.
const _GRADES: Array[Vector2] = [Vector2(0, 0), Vector2(500, 8), Vector2(1200, 14), Vector2(1900, -6), Vector2(2600, -17), Vector2(3400, 0), Vector2(4300, 5)]
## From where the permitted speed is so many km/h.
const SPEEDS: Array[Vector2] = [Vector2(0, 80), Vector2(900, 120), Vector2(2100, 70), Vector2(3000, 140), Vector2(4800, 100)]
const STOPS := [["Dolní Lhota", 60.0, 30.0], ["Lhota zastávka", 1700.0, 30.0], ["Horní Lhota", 3900.0, 45.0], ["Nová Ves", 5800.0, 0.0]]


static func _between(points: Array[Vector2], s: float) -> float:
	for i in points.size() - 1:
		if s <= points[i + 1].x:
			return lerpf(points[i].y, points[i + 1].y, clampf((s - points[i].x) / (points[i + 1].x - points[i].x), 0.0, 1.0))
	return points[-1].y


static func _held(points: Array[Vector2], s: float) -> float:
	var value := points[0].y
	for p in points:
		if s >= p.x:
			value = p.y
	return value


static func line() -> AlignmentTable:
	var n := int(LENGTH_M / STEP_M) + 1
	var blobs := {"station": PackedFloat32Array(), "position": PackedVector3Array(), "rotation": PackedFloat32Array(), "roll": PackedFloat32Array(), "pitch": PackedFloat32Array(),
		"cant_mm": PackedFloat32Array(), "curvature": PackedFloat32Array(), "gradient": PackedFloat32Array(), "elevation": PackedFloat32Array()}
	var at := Vector3.ZERO
	var yaw := 0.0
	for i in n:
		var s := i * STEP_M
		var curvature := _between(_CURVES, s)
		var grade := _held(_GRADES, s) / 1000.0
		var cant := curvature * 1500.0 / 0.0016 * 0.05
		var basis := Basis(Vector3.UP, yaw) * Basis(Vector3.RIGHT, atan(grade)) * Basis(Vector3.BACK, asin(cant / 1500.0))
		var turn := basis.get_rotation_quaternion()
		blobs["station"].append(s)
		blobs["position"].append(at)
		blobs["rotation"].append_array(PackedFloat32Array([turn.x, turn.y, turn.z, turn.w]))
		blobs["roll"].append(asin(cant / 1500.0))
		blobs["pitch"].append(atan(grade))
		blobs["cant_mm"].append(cant)
		blobs["curvature"].append(curvature)
		blobs["gradient"].append(grade)
		blobs["elevation"].append(at.y)
		yaw += curvature * STEP_M
		at += Vector3(-sin(yaw), grade, -cos(yaw)) * STEP_M
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "made-up-line", "row_count": n, "station_start": 0.0, "station_end": LENGTH_M}
	envelope.blobs = blobs
	return AlignmentTable.from_envelope(envelope)


## The permitted speeds as [method CabReadings.read] takes them.
static func permitted(tier := "I130") -> Dictionary:
	var stations := PackedFloat64Array()
	var speeds := PackedFloat64Array()
	for i in SPEEDS.size():
		var to := SPEEDS[i + 1].x if i + 1 < SPEEDS.size() else LENGTH_M
		stations.append_array(PackedFloat64Array([SPEEDS[i].x, to]))
		speeds.append_array(PackedFloat64Array([SPEEDS[i].y / 3.6, SPEEDS[i].y / 3.6]))
	return {"tier": tier, "converged": true, "station": stations, "speed_ms": speeds}


## The same as the backend's answer to `speeds.get`.
static func speeds_reply(tier := "I130", stale := false) -> IpcEnvelope:
	var speeds := permitted(tier)
	var reply := IpcEnvelope.new()
	reply.type = "res"
	reply.result = {"stale": stale, "tiers": [{"tier": tier, "converged": true, "offset": 0, "count": speeds["station"].size()}]}
	reply.blobs = {"station": PackedFloat32Array(Array(speeds["station"])), "speed": PackedFloat32Array(Array(speeds["speed_ms"]))}
	return reply


## A run from the first stop to the last, `direction` +1 or −1, that keeps to the permitted speeds.
static func run(direction := 1, with_forces := true) -> RunTable:
	var step := 2.0
	var from: float = STOPS[0][1]
	var count := int((float(STOPS[-1][1]) - from) / step)
	var stops := STOPS.duplicate()
	if direction < 0:
		stops.reverse()
	var speeds := PackedFloat64Array()
	speeds.resize(count + 1)
	for i in count + 1:
		var s := from + (i if direction > 0 else count - i) * step
		speeds[i] = (_held(SPEEDS, s) - 4.0) / 3.6
		for stop: Array in stops:
			if absf(s - float(stop[1])) < step * 0.5:
				speeds[i] = 0.0
	for i in range(1, count + 1):
		speeds[i] = minf(speeds[i], sqrt(speeds[i - 1] ** 2 + 2.0 * 0.55 * step))
	for i in range(count - 1, -1, -1):
		speeds[i] = minf(speeds[i], sqrt(speeds[i + 1] ** 2 + 2.0 * 0.6 * step))
	var blobs := {"station": PackedFloat32Array(), "speed": PackedFloat32Array(), "accel": PackedFloat32Array(), "f_traction": PackedFloat32Array(), "f_braking": PackedFloat32Array()}
	var listed := []
	var next := 0
	var i := 0
	var travelled := 0.0
	var t := 0.0
	var dt := 0.5
	var speed := 0.0
	while next < stops.size():
		var station := from + (travelled if direction > 0 else count * step - travelled)
		if travelled >= absf(float(stops[next][1]) - float(stops[0][1])) - 0.6:
			var wait := float(stops[next][2])
			listed.append({"name": stops[next][0], "station_m": stops[next][1], "dwell_s": wait, "arrive_s": t, "depart_s": t + wait})
			for k in int(wait / dt) + 1:
				_add_row(blobs, float(stops[next][1]), 0.0, 0.0, with_forces)
				t += dt
			travelled = absf(float(stops[next][1]) - float(stops[0][1]))
			speed = 0.0
			next += 1
		i = clampi(int(travelled / step), 0, count - 1)
		var wanted := maxf(lerpf(speeds[i], speeds[i + 1], clampf(travelled / step - i, 0.0, 1.0)), 0.6)
		_add_row(blobs, station, wanted, (wanted - speed) / dt, with_forces)
		speed = wanted
		travelled += wanted * dt
		t += dt
	if not with_forces:
		blobs.erase("f_traction")
		blobs.erase("f_braking")
	var rows: int = blobs["station"].size()
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": "made-up-run", "dt": dt, "row_count": rows, "duration_s": (rows - 1) * dt, "direction": direction, "stops": listed}
	envelope.blobs = blobs
	return RunTable.from_envelope(envelope)


static func _add_row(blobs: Dictionary, station: float, speed: float, accel: float, forces: bool) -> void:
	accel = clampf(accel, -0.9, 0.8)
	blobs["station"].append(station)
	blobs["speed"].append(speed)
	blobs["accel"].append(accel)
	if forces:
		var force := 170.0 * accel + (8.0 + speed * 0.4 if speed > 0.0 else 0.0)
		blobs["f_traction"].append(maxf(force, 0.0))
		blobs["f_braking"].append(maxf(-force, 0.0))


## A set of the vehicle catalogue as a `TrainsetDTO`, by its file's name. `folder` is the catalogue's.
static func trainset(file: String, folder := "../shared/catalogue/vehicles") -> Dictionary:
	var set_spec: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("%s/%s.json" % [folder, file]))
	set_spec["trainset_id"] = file
	set_spec["length_m"] = 0.0
	for car: Dictionary in set_spec["cars"]:
		set_spec["length_m"] += float(car["length_m"]) + float(set_spec["coupling_gap_m"])
	set_spec["length_m"] -= float(set_spec["coupling_gap_m"])
	return set_spec
