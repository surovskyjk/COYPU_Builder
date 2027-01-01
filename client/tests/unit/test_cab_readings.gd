extends GdUnitTestSuite
## What the driver's desk shows (T-327, acceptance 2), over the made-up line and runs of [CabLine]: the next lower speed, the stop, the gradients as the
## train meets them, both ways along the line, and nothing where the project has nothing.

const _KMH := 3.6

var _line := CabLine.line()


## The run's time at which it is at `station` on its way.
func _time_at(run: RunTable, station: float) -> float:
	return run.time_at_station(station)


func _read(run: RunTable, station: float, permitted: Dictionary) -> Dictionary:
	return CabReadings.read(run, _line, run.stop_times(), _time_at(run, station), permitted)


func test_the_next_lower_speed_is_found_ahead_and_a_higher_one_is_no_target() -> void:
	var read := _read(CabLine.run(), 1950.0, CabLine.permitted())
	assert_float(float(read["permitted_ms"]) * _KMH).is_equal_approx(120.0, 0.01)
	assert_that(read["target"]).is_equal(CabReadings.TO_SPEED)
	assert_float(read["target_m"]).is_equal_approx(150.0, 2.0)
	assert_float(float(read["target_ms"]) * _KMH).is_equal_approx(70.0, 0.01)
	# From 70 km/h the line goes up to 140 first; the fall to 100 at 4 800 m lies behind the stop at 3 900 m.
	read = _read(CabLine.run(), 2500.0, CabLine.permitted())
	assert_that(read["target"]).is_equal(CabReadings.TO_STOP)
	assert_float(read["target_m"]).is_equal_approx(1400.0, 2.0)
	assert_str(read["stop_name"]).is_equal("Horní Lhota")


## Against the stations the restriction of 70 km/h begins at 3 000 m and the 140 before it is the train's own.
func test_the_way_back_meets_the_same_speeds_from_the_other_side() -> void:
	var read := _read(CabLine.run(-1), 3500.0, CabLine.permitted())
	assert_float(float(read["permitted_ms"]) * _KMH).is_equal_approx(140.0, 0.01)
	assert_that(read["target"]).is_equal(CabReadings.TO_SPEED)
	assert_float(read["target_m"]).is_equal_approx(500.0, 2.0)
	assert_float(float(read["target_ms"]) * _KMH).is_equal_approx(70.0, 0.01)
	assert_float(read["stop_m"]).is_equal_approx(1800.0, 2.0)
	assert_str(read["stop_name"]).is_equal("Lhota zastávka")


func test_the_speeds_ahead_are_listed_where_they_change() -> void:
	var read := _read(CabLine.run(), 1950.0, CabLine.permitted())
	var speeds: Array = read["speeds"].map(func(row: Dictionary) -> Array: return [float(row["m"]) + 1950.0, roundi(float(row["ms"]) * _KMH)])
	assert_int(speeds.size()).is_equal(3)
	for i in 3:
		assert_float(speeds[i][0]).is_equal_approx([2100.0, 3000.0, 4800.0][i], 2.0)
		assert_int(speeds[i][1]).is_equal([70, 140, 100][i])


## A gradual fall counts as one: its lowest speed, at the place where it is reached.
func test_a_sloping_fall_is_one_target() -> void:
	var permitted := {"tier": "K", "converged": false, "station": PackedFloat64Array([0, 1000, 1200, 1400, 3000, 3100, 6000]),
		"speed_ms": PackedFloat64Array([30, 30, 25, 20, 20, 35, 35])}
	var read := _read(CabLine.run(), 800.0, permitted)
	assert_float(read["target_m"]).is_equal_approx(600.0, 2.0)
	assert_float(read["target_ms"]).is_equal_approx(20.0, 1e-6)
	assert_bool(read["provisional"]).is_true()


func test_the_gradients_are_those_the_train_meets() -> void:
	var up := _read(CabLine.run(), 1500.0, {})
	assert_float(up["gradient"]).is_equal_approx(14.0, 0.01)
	assert_int(up["gradients"][0][2]).is_equal(14)
	var down := _read(CabLine.run(-1), 1500.0, {})
	assert_float(down["gradient"]).is_equal_approx(-14.0, 0.01)
	assert_int(down["gradients"][0][2]).is_equal(-14)
	# The strip has no gap and no overlap, and ends with the line.
	var end := 0.0
	for row: Array in up["gradients"]:
		assert_float(row[0]).is_equal_approx(end, 1e-6)
		end = row[1]
	assert_float(end).is_less_equal(CabReadings.AHEAD_M)


func test_a_train_standing_at_a_stop_says_so_and_looks_to_the_next() -> void:
	var run := CabLine.run()
	var stops := run.stop_times()
	var read := CabReadings.read(run, _line, stops, float(stops[1]["arrive_s"]) + 5.0, CabLine.permitted())
	assert_bool(read["at_stop"]).is_true()
	assert_str(read["stop_name"]).is_equal("Lhota zastávka")
	assert_float(read["speed_ms"]).is_equal_approx(0.0, 0.01)
	assert_str(CabSheet.target_text(read)).is_equal("At the stop: Lhota zastávka")
	assert_int(read["stops"].size()).is_equal(4)
	assert_bool(read["stops"][0]["passed"]).is_true()
	assert_bool(read["stops"][1]["passed"]).is_false()


## Nothing is invented: no permitted speed without one for the run, no force without the run's, and nothing at all without a run.
func test_what_the_project_does_not_have_is_not_there() -> void:
	var read := _read(CabLine.run(1, false), 1950.0, {})
	assert_bool(is_nan(read["permitted_ms"])).is_true()
	assert_str(read["tier"]).is_empty()
	assert_array(read["speeds"]).is_empty()
	assert_bool(is_nan(read["force_kn"])).is_true()
	assert_that(read["target"]).is_equal(CabReadings.TO_STOP)
	var nothing := CabReadings.read(null, _line, [], 10.0)
	assert_bool(nothing["bound"]).is_false()
	for key: String in ["permitted_ms", "target_m", "stop_m", "gradient", "force_kn"]:
		assert_bool(is_nan(nothing[key])).append_failure_message(key).is_true()


func test_the_permitted_speed_is_the_runs_own_and_only_while_it_holds() -> void:
	var reply := CabLine.speeds_reply("I130")
	var found := PermittedSpeeds.profiles_of(reply.result, reply.blobs, INF)
	assert_array(found.keys()).is_equal(["I130"])
	assert_dict(found["I130"]).contains_keys(["station", "speed_ms", "tier"])
	var before := Session._runs.duplicate()
	Session._runs.assign([{"run_id": "a", "alignment_id": "line", "tier": "K", "stale": false}, {"run_id": "b", "alignment_id": "line", "tier": "K", "stale": true},
		{"run_id": "c", "alignment_id": "line", "tier": null}])
	assert_str(PermittedSpeeds.run_tier("a", "line")).is_equal("K")
	assert_str(PermittedSpeeds.run_tier("a", "other")).is_empty()
	assert_str(PermittedSpeeds.run_tier("b", "line")).is_empty()
	assert_str(PermittedSpeeds.run_tier("c", "line")).is_empty()
	# Only a run that Builder computed for the design as it stands is told that it goes too fast.
	assert_bool(PermittedSpeeds.judges("a", "line")).is_false()
	Session._runs[0]["origin"] = "imported"
	assert_bool(PermittedSpeeds.judges("a", "line")).is_false()
	Session._runs[0]["origin"] = "computed"
	assert_bool(PermittedSpeeds.judges("a", "line")).is_true()
	Session._runs[0]["stale"] = true
	assert_bool(PermittedSpeeds.judges("a", "line")).is_false()
	Session._runs.assign(before)


func test_the_line_speed_cuts_the_permitted_speeds_where_they_pass_it() -> void:
	var permitted := {"tier": "K", "converged": true, "station": PackedFloat64Array([0.0, 100.0, 200.0, 200.0, 300.0]),
		"speed_ms": PackedFloat64Array([10.0, 30.0, 30.0, 15.0, 25.0])}
	var cut := PermittedSpeeds.capped(permitted, 20.0)
	assert_array(Array(cut["station"])).is_equal([0.0, 50.0, 100.0, 200.0, 200.0, 250.0, 300.0])
	assert_array(Array(cut["speed_ms"])).is_equal([10.0, 20.0, 20.0, 20.0, 15.0, 20.0, 20.0])
	assert_str(cut["tier"]).is_equal("K")
	assert_dict(PermittedSpeeds.capped(permitted, INF)).is_equal(permitted)


## A track that is no design has no line speed. A backend that did not answer says nothing, so no speed is shown that might be too high.
func test_the_line_speed_is_known_or_asked_again() -> void:
	var reply := IpcEnvelope.new()
	reply.type = "res"
	reply.result = {"line_speed_kmh": 90.0}
	assert_float(PermittedSpeeds.line_speed_of(reply)).is_equal_approx(25.0, 1e-9)
	reply.result = {"line_speed_kmh": null}
	assert_bool(is_inf(PermittedSpeeds.line_speed_of(reply))).is_true()
	reply.type = "err"
	reply.error = {"code": "E_NOT_FOUND"}
	assert_bool(is_inf(PermittedSpeeds.line_speed_of(reply))).is_true()
	reply.error = {"code": "E_INTERNAL"}
	assert_bool(is_nan(PermittedSpeeds.line_speed_of(reply))).is_true()
	assert_bool(is_nan(PermittedSpeeds.line_speed_of(null))).is_true()


func test_the_speed_at_a_step_is_the_one_ahead() -> void:
	var stations := PackedFloat64Array([0, 100, 100, 200])
	var speeds := PackedFloat64Array([10, 10, 20, 20])
	assert_float(CabReadings.speed_at(stations, speeds, 100.0, 1.0)).is_equal_approx(20.0, 1e-9)
	assert_float(CabReadings.speed_at(stations, speeds, 100.0, -1.0)).is_equal_approx(10.0, 1e-9)
	assert_float(CabReadings.speed_at(stations, speeds, 50.0, 1.0)).is_equal_approx(10.0, 1e-9)
	assert_float(CabReadings.speed_at(stations, speeds, 150.0, -1.0)).is_equal_approx(20.0, 1e-9)
	assert_bool(is_nan(CabReadings.speed_at(stations, speeds, 250.0, 1.0))).is_true()


func test_the_lever_follows_the_run() -> void:
	var read := CabReadings.EMPTY.duplicate()
	read.merge({"force_kn": -60.0, "force_top_kn": 120.0, "accel": 0.4}, true)
	assert_float(CabReadings.lever(read)).is_equal_approx(-0.5, 1e-9)
	read["force_kn"] = NAN
	assert_float(CabReadings.lever(read)).is_equal_approx(0.4, 1e-9)


## The dial holds the greatest speed; the strip runs from the train to 4 km; the clock is never called the time of the day.
## One rounding of a distance for the desk and the map's card.
func test_a_distance_is_rounded_as_one_reads_it() -> void:
	for case: Array in [[8.4, "8 m"], [99.4, "99 m"], [99.6, "100 m"], [931.0, "930 m"], [994.0, "990 m"], [996.0, "1.00 km"], [1254.0, "1.25 km"], [12340.0, "12.3 km"]]:
		assert_str(Fmt.distance(case[0])).is_equal(case[1])
		var figures := FigureSet.new()
		figures.has_next_stop = true
		figures.next_stop_m = case[0]
		assert_str(FigureText.value(FigureText.NEXT_STOP, figures)).starts_with(case[1] + " · ")
		var read := CabReadings.EMPTY.duplicate()
		read["target"] = CabReadings.TO_STOP
		read["target_m"] = case[0]
		assert_str(CabSheet.target_text(read)).is_equal("Stop in " + String(case[1]))
	assert_str(Fmt.signed(0.94, 1)).is_equal("+0.9")
	assert_str(Fmt.signed(-0.94, 1)).is_equal(Fmt.MINUS + "0.9")
	assert_str(Fmt.signed(0.04, 1)).is_equal("0.0")


func test_the_displays_scales_and_words() -> void:
	assert_int(CabSheet.dial_of(120.0 / _KMH)).is_equal(140)
	assert_int(CabSheet.dial_of(140.0 / _KMH)).is_equal(140)
	assert_int(CabSheet.dial_of(500.0 / _KMH)).is_equal(400)
	assert_float(CabSheet.plan_height(0.0)).is_equal(0.0)
	assert_float(CabSheet.plan_height(CabReadings.AHEAD_M)).is_equal_approx(1.0, 1e-9)
	assert_float(CabSheet.nice_top(130.0)).is_equal_approx(150.0, 1e-6)
	assert_str(CabSheet.time_text({"time_s": 75.0, "plan_clock": false})).starts_with("Run time")
	assert_str(CabSheet.time_text({"time_s": 75.0, "plan_clock": true})).starts_with("Plan's time")
