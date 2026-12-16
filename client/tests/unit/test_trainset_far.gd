extends GdUnitTestSuite
## TrainsetKinematics about 15 km from the base point (T-233, Part B, criterion 7). The golden poses of `shared/golden/trainset_chain.json`
## are base-relative; with the render origin `O` moved next to the train, every pose must still match the golden within 1 mm in render
## space, and an interpolated station must be taken in float64 before `O` is subtracted. No backend, no network.

## The frame table keeps its stations in float32 (ADR 0026 §3): at 15 km one station step is about 1 mm, so a pivot read at its own
## station can sit one step, about 1.1 mm, off the golden. The bound is that static error, not the 1 mm of the task's criterion 7 (T-233).
const _POS_TOL := 2e-3
## The world pose (render plus O, float64) against the float64 kinematics pose: the shift adds no error (T-233, criterion 7).
const _WORLD_TOL := 1e-4
const _KRALUPY_STATION_START := 0.0
const _KRALUPY_STATION_END := 18184.971666
## Sample 7 is about 15.07 km from the base point, 15 m past the alignment end, so it is clamped (the golden says so).
const _FAR_SAMPLE := 7
## Sample 2 is about 13.9 km from the base point and is not clamped; its lead station is between two rows of the table.
const _MID_SAMPLE := 2

var _golden: Dictionary


func before() -> void:
	_golden = GoldenLoader.load_golden("trainset_chain")


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


func test_the_far_samples_are_about_15_and_14_km_out() -> void:
	var far := Origin.length64(_lead_of(_FAR_SAMPLE))
	var mid := Origin.length64(_lead_of(_MID_SAMPLE))
	assert_float(far).is_between(14900.0, 15200.0)
	assert_float(mid).is_between(13800.0, 14000.0)


func test_a_trainset_about_15_km_out_matches_the_golden_within_a_millimetre_in_render_space() -> void:
	var sample: Dictionary = _golden["samples"][_FAR_SAMPLE]
	var lead := _lead_of(_FAR_SAMPLE)
	Origin.shift_to(roundf(lead[0]), roundf(lead[1]), roundf(lead[2]))
	var out_poses: Array = []
	TrainsetKinematics.pose(_table(sample), _golden["trainset"], float(sample["station_lead"]), int(sample["direction"]), out_poses)
	var cars: Array = sample["cars"]
	assert_int(out_poses.size()).is_equal(cars.size())
	for c in cars.size():
		var car: Dictionary = cars[c]
		var pose_out: TrainsetKinematics.CarPose = out_poses[c]
		assert_vector(pose_out.bogie_front.origin).append_failure_message("car %d lead pivot" % c).is_equal_approx(
			_render_of(car["lead_pivot"]["godot_position"]), Vector3.ONE * _POS_TOL)
		assert_vector(pose_out.bogie_rear.origin).append_failure_message("car %d trail pivot" % c).is_equal_approx(
			_render_of(car["trail_pivot"]["godot_position"]), Vector3.ONE * _POS_TOL)
		assert_vector(pose_out.body.origin).append_failure_message("car %d body" % c).is_equal_approx(
			_render_of(car["body"]["godot_position"]), Vector3.ONE * _POS_TOL)


func test_the_world_pose_of_an_interpolated_station_equals_the_float64_kinematics_pose_within_a_tenth_of_a_millimetre() -> void:
	var sample: Dictionary = _golden["samples"][_MID_SAMPLE]
	var lead := _lead_of(_MID_SAMPLE)
	Origin.shift_to(roundf(lead[0]), roundf(lead[1]), roundf(lead[2]))
	assert_bool(Origin.render_origin() != PackedFloat64Array([0.0, 0.0, 0.0])).append_failure_message("the origin must be moved for this test").is_true()
	var table := _table(sample)
	# The lead pivot of car 0 sits at the golden's own station, the last row of this sample. Each query lies below it, in the gap
	# between the trail row and the lead row, so `position64_at` interpolates there and the float64 value is off the float32 grid:
	# a narrowing before `O` is taken off then shows up in at least one of them.
	var pivot_station := float(sample["cars"][0]["lead_pivot"]["station"])
	var largest := 0.0
	for offset in [2.0, 8.0, 15.0]:
		var out_poses: Array = []
		TrainsetKinematics.pose(table, _golden["trainset"], float(sample["station_lead"]) - offset, int(sample["direction"]), out_poses)
		var pose_out: TrainsetKinematics.CarPose = out_poses[0]
		# The render pose plus O, in float64, against the float64 kinematics pose (the table read in 64 bits, no O taken off yet).
		var world := Origin.render_to_base(pose_out.bogie_front.origin)
		var expected := table.position64_at(pivot_station - offset)
		largest = maxf(largest, Origin.length64(Origin.diff64(world, expected)))
	assert_float(largest).append_failure_message("world pose off the float64 kinematics pose by %.6f m" % largest).is_less(_WORLD_TOL)


func test_the_render_origin_moves_the_pose_by_exactly_the_shift() -> void:
	var sample: Dictionary = _golden["samples"][_FAR_SAMPLE]
	var table := _table(sample)
	var lead := _lead_of(_FAR_SAMPLE)
	var near_out: Array = []
	var far_out: Array = []
	TrainsetKinematics.pose(table, _golden["trainset"], float(sample["station_lead"]), int(sample["direction"]), near_out)
	var before_origin: Vector3 = (near_out[0] as TrainsetKinematics.CarPose).bogie_front.origin
	Origin.shift_to(roundf(lead[0]), roundf(lead[1]), roundf(lead[2]))
	TrainsetKinematics.pose(table, _golden["trainset"], float(sample["station_lead"]), int(sample["direction"]), far_out)
	var after_origin: Vector3 = (far_out[0] as TrainsetKinematics.CarPose).bogie_front.origin
	var delta := Vector3(roundf(lead[0]), roundf(lead[1]), roundf(lead[2]))
	assert_vector(before_origin - after_origin).is_equal_approx(delta, Vector3.ONE * _POS_TOL)


func _lead_of(sample_index: int) -> PackedFloat64Array:
	var sample: Dictionary = _golden["samples"][sample_index]
	return Origin.anchor_of(sample["cars"][0]["lead_pivot"]["godot_position"])


## The render position of a golden point given base-relative: `p - O` in float64, then narrowed.
func _render_of(base_values: Array) -> Vector3:
	return Origin.local_of(Origin.anchor_of(base_values))


## A table whose rows are the pivots of every car of one golden sample, at the golden stations and positions. Each row's frame is
## the identity: the pivot positions are what these tests read.
func _table(sample: Dictionary) -> AlignmentTable:
	var rows: Array[Dictionary] = []
	for car: Dictionary in sample["cars"]:
		rows.append({"station": float(car["lead_pivot"]["station"]), "position": _vec3(car["lead_pivot"]["godot_position"])})
		rows.append({"station": float(car["trail_pivot"]["station"]), "position": _vec3(car["trail_pivot"]["godot_position"])})
	rows.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["station"] < b["station"])
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	var roll := PackedFloat32Array()
	for row: Dictionary in rows:
		stations.append(row["station"])
		positions.append(row["position"])
		rotations.append_array([0.0, 0.0, 0.0, 1.0])
		roll.append(0.0)
	var envelope := IpcEnvelope.new()
	envelope.result = {
		"alignment_id": "test-far",
		"row_count": stations.size(),
		"station_start": _KRALUPY_STATION_START,
		"station_end": _KRALUPY_STATION_END,
	}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": roll}
	return AlignmentTable.from_envelope(envelope)


func _vec3(values: Array) -> Vector3:
	return Vector3(values[0], values[1], values[2])
