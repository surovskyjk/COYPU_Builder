extends GdUnitTestSuite
## The strip along the line (T-351): the sides and the points of the curvature, the speed at a stop, a run against the chainage, and the names
## under it. The run and the table are canned; the client only draws what the backend baked.

const _STOPS := [
	{"station_m": 1000.0, "dwell_s": 2.0, "name": "Alfa", "stop_id": "a"},
	{"station_m": 1020.0, "dwell_s": 2.0, "name": "Beta with a long name", "stop_id": "b"},
	{"station_m": 1040.0, "dwell_s": 2.0, "name": "Gama", "stop_id": "c"},
]


func _run(stations: Array, speeds: Array, direction := 1, stops: Array = []) -> RunTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": "r", "dt": 1.0, "row_count": stations.size(), "duration_s": float(stations.size() - 1), "direction": direction, "stops": stops}
	envelope.blobs = {"station": PackedFloat32Array(stations), "speed": PackedFloat32Array(speeds), "accel": PackedFloat32Array()}
	return RunTable.from_envelope(envelope)


func _strip(run: RunTable, width := 800.0) -> TimelineScrub:
	var strip: TimelineScrub = auto_free(TimelineScrub.new())
	add_child(strip)
	strip.size = Vector2(width, 110.0)
	strip.bind_run(run, run.stop_times())
	return strip


func test_a_right_curve_is_above_the_line_and_a_left_one_below() -> void:
	var stations := PackedFloat64Array()
	var curvature := PackedFloat32Array()
	for metre in 1001:
		stations.append(float(metre))
		# The backend's curvature is positive to the left: a ramp to a left curve of 500 m, then a right one of 1000 m.
		var value := 0.0
		if metre >= 100 and metre <= 400:
			value = 0.002 * minf(minf((metre - 100) / 50.0, (400 - metre) / 50.0), 1.0)
		elif metre >= 600 and metre <= 900:
			value = -0.001
		curvature.append(value)
	var points := TimelineScrub.curve_points(stations, curvature, 0.0, 1000.0)
	assert_int(points.size()).append_failure_message("straight parts keep their ends only").is_between(8, 20)
	assert_float(points[0].x).is_equal(0.0)
	assert_float(points[points.size() - 1].x).is_equal(1000.0)
	for at: Array in [[50.0, 0.0], [125.0, -0.5], [250.0, -1.0], [500.0, 0.0], [750.0, 0.5], [950.0, 0.0]]:
		assert_float(_at(points, at[0])).append_failure_message("at %s m" % at[0]).is_equal_approx(at[1], 0.02)


func _at(points: PackedVector2Array, station: float) -> float:
	for k in points.size() - 1:
		if station >= points[k].x and station <= points[k + 1].x and points[k + 1].x > points[k].x:
			return lerpf(points[k].y, points[k + 1].y, (station - points[k].x) / (points[k + 1].x - points[k].x))
	return NAN


func test_a_line_without_a_curve_or_without_a_table_has_no_points() -> void:
	assert_int(TimelineScrub.curve_points(PackedFloat64Array([0.0, 10.0]), PackedFloat32Array([0.0, 0.0]), 0.0, 10.0).size()).is_equal(0)
	assert_int(TimelineScrub.curve_points(PackedFloat64Array(), PackedFloat32Array(), 0.0, 10.0).size()).is_equal(0)
	assert_int(_strip(_run([0.0, 10.0], [5.0, 5.0])).curves().size()).is_equal(0)


func test_the_speed_stands_over_the_chainage_and_is_zero_at_a_stop() -> void:
	var strip := _strip(_run([0.0, 10.0, 10.0, 10.0, 30.0], [10.0, 0.0, 0.0, 0.0, 20.0], 1, [{"station_m": 10.0, "dwell_s": 2.0, "name": "A"}]))
	var at_stop := INF
	for point: Vector2 in strip.trace():
		if is_equal_approx(point.x, 10.0):
			at_stop = minf(at_stop, point.y)
	assert_float(at_stop).is_equal_approx(0.0, 1e-4)
	assert_float(strip.trace()[strip.trace().size() - 1].y).is_equal_approx(1.0, 1e-4)
	assert_float(strip.stop_x(0)).is_equal_approx(strip.x_for_station(10.0), 0.01)


func test_a_run_against_the_chainage_moves_to_the_left() -> void:
	var strip := _strip(_run([40.0, 30.0, 20.0, 10.0], [10.0, 10.0, 10.0, 10.0], -1))
	var plot := strip.plot_rect()
	assert_float(strip.x_for_time(0.0)).is_equal_approx(plot.end.x, 0.01)
	assert_float(strip.x_for_time(3.0)).is_equal_approx(plot.position.x, 0.01)
	for seconds: float in [0.5, 1.0, 2.5]:
		assert_float(strip.time_at_x(strip.x_for_time(seconds))).is_equal_approx(seconds, 0.01)
	assert_float(strip.time_at_x(-50.0)).is_equal_approx(3.0, 0.01)
	assert_float(strip.time_at_x(5000.0)).is_equal_approx(0.0, 0.01)


func test_the_names_do_not_overlap_and_the_ends_stay() -> void:
	var stations: Array = []
	var speeds: Array = []
	for k in 41:
		stations.append(1000.0 + k)
		speeds.append(1.0)
	var run := _run(stations, speeds, 1, _STOPS)
	for width: float in [900.0, 220.0]:
		var strip := _strip(run, width)
		var names := strip.names()
		var texts := names.map(func(entry: Dictionary) -> String: return entry["text"])
		assert_array(texts).contains(["Alfa", "Gama"])
		assert_bool(texts.has("Beta with a long name")).is_equal(width > 500.0)
		for k in names.size() - 1:
			assert_float(float(names[k + 1]["x"])).is_greater(float(names[k]["x"]) + float(names[k]["width"]))
		for entry: Dictionary in names:
			assert_float(float(entry["x"])).is_greater_equal(0.0)
			assert_float(float(entry["x"]) + float(entry["width"])).is_less_equal(width)


func test_a_run_without_names_has_the_chainage_of_its_ends() -> void:
	var texts := _strip(_run([1000.0, 1500.0], [5.0, 5.0])).names().map(func(entry: Dictionary) -> String: return entry["text"])
	assert_array(texts).is_equal(["km 1.000", "km 1.500"])
