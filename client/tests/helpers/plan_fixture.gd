class_name PlanFixture
extends RefCounted
## A straight, level track and runs on it, for the tests of the service plans (T-295). The track goes along the scene's +x from `at_x`, a row
## every 10 m, and a run goes at 10 m/s but for a dwell, so every expected place and time is worked out by hand.

const GOLDEN := 1e-3
const SPEED := 10.0
const DT := 0.5


static func table(alignment_id: String, length_m := 2000.0, z := 0.0, at_x := 0.0) -> AlignmentTable:
	var rows := int(length_m / 10.0) + 1
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	var zeros := PackedFloat32Array()
	zeros.resize(rows)
	var turn := Basis.looking_at(Vector3.RIGHT, Vector3.UP).get_rotation_quaternion()
	for i in rows:
		stations.append(10.0 * i)
		positions.append(Vector3(at_x + 10.0 * i, 0.0, z))
		rotations.append_array([turn.x, turn.y, turn.z, turn.w])
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": alignment_id, "row_count": rows, "station_start": 0.0, "station_end": length_m}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": PackedInt32Array()}
	return AlignmentTable.from_envelope(envelope)


## A run of `length_m` from station `from`, with a stop of `dwell_s` at `stop_m` from its start, or none.
static func run(run_id: String, direction := 1, from := 0.0, length_m := 1000.0, stop_m := -1.0, dwell_s := 0.0, stop_name := "Stop") -> RunTable:
	var total := length_m / SPEED + (dwell_s if stop_m >= 0.0 else 0.0)
	var station := PackedFloat32Array()
	var speed := PackedFloat32Array()
	var rows := roundi(total / DT) + 1
	for i in rows:
		var t := i * DT
		var gone := t * SPEED
		var stands := false
		if stop_m >= 0.0 and gone >= stop_m:
			stands = t < stop_m / SPEED + dwell_s
			gone = maxf(stop_m, gone - dwell_s * SPEED)
		station.append(from + direction * gone)
		speed.append(0.0 if stands else SPEED)
	var stops: Array = []
	if stop_m >= 0.0:
		stops.append({"station_m": from + direction * stop_m, "dwell_s": dwell_s, "name": stop_name, "stop_id": run_id, "patterns": [],
			"arrive_s": stop_m / SPEED, "depart_s": stop_m / SPEED + dwell_s})
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": run_id, "dt": DT, "row_count": rows, "duration_s": total, "direction": direction, "stops": stops}
	envelope.blobs = {"station": station, "speed": speed, "accel": PackedFloat32Array()}
	return RunTable.from_envelope(envelope)


static func trainset(cars := 1, trainset_id := "tram") -> Dictionary:
	var specs: Array = []
	for i in cars:
		specs.append({"name": "Car", "length_m": 20.0, "width_m": 2.5, "height_m": 3.5, "floor_height_m": 0.4, "bogie_pivot_distance_m": 12.0,
			"bogie_wheelbase_m": 1.8, "wheel_diameter_m": 0.6, "color": "#8a1f1f"})
	return {"trainset_id": trainset_id, "spec_key": "test_tram", "name": "Test tram", "mode": "tram", "gauge_mm": 1435.0, "coupling_gap_m": 0.0,
		"length_m": 20.0 * cars, "cars": specs}


static func train(run_table: RunTable, alignment: AlignmentTable, start_s: float, span_s: float, cars := 1) -> PlanTrain:
	var out := PlanTrain.new()
	out.run = run_table.shifted(start_s, span_s)
	out.table = alignment
	out.trainset = trainset(cars)
	out.name = "%s at %s" % [run_table.run_id(), start_s]
	return out
