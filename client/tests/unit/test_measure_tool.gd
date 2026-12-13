extends GdUnitTestSuite
## The measure tool (T-202, contract items 1 to 3, 5 and 6). A fake backend answers `measure.points` after 50 ms and records what it
## was sent; it answers each point at its input with the station its east, so a test can tell the replies apart, and lengths and
## areas it makes up. The tool keeps what the backend answers and never computes a value.

var _calls: Array = []
var _latency_sec := 0.05
var _in_flight := 0
var _ghost_in_flight_max := 0
var _measured: Array = []
var _refusals: Array[String] = []


func before_test() -> void:
	_calls.clear()
	_measured.clear()
	_refusals.clear()
	_latency_sec = 0.05
	_in_flight = 0
	_ghost_in_flight_max = 0


func _reply(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	envelope.error = {}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	var ghost := int(params.get("seq", 0)) > 0
	if ghost:
		_in_flight += 1
		_ghost_in_flight_max = maxi(_ghost_in_flight_max, _in_flight)
	await get_tree().create_timer(_latency_sec).timeout
	if ghost:
		_in_flight -= 1
	var points: Array = []
	for given: Dictionary in params["points"]:
		var snapped := bool(given["snap"])
		# A snapped point lands 0.25 m north of the pointer, so a test sees the tool keep the backend's point.
		var n := float(given["n"]) + (0.25 if snapped else 0.0)
		points.append({"e": float(given["e"]), "n": n, "h": float(given["h"]), "snap_kind": "axis" if snapped else "none",
			"target": null, "key": "", "message": "", "design_id": "d1", "s": float(given["e"]), "y": 0.0, "z": 0.0, "cant_mm": 0.0,
			"outside": false})
	var segments: Array = []
	for index in maxi(points.size() - 1, 0):
		segments.append({"length": 10.0 * (index + 1), "horizontal": 10.0 * (index + 1), "vertical": 0.0, "grade": 0.0})
	var closed := bool(params.get("closed", false)) and points.size() >= 3
	if closed:
		segments.append({"length": 7.0, "horizontal": 7.0, "vertical": 0.0, "grade": 0.0})
	return _reply({"seq": int(params.get("seq", 0)), "superseded": false, "points": points, "segments": segments,
		"length": 123.0, "horizontal_length": 120.0, "area": 42.0 if closed else null, "closed": closed})


func _tool(mode: StringName = MeasureText.DISTANCE) -> MeasureTool:
	var tool := MeasureTool.new(Callable(self, "_fake"))
	tool.measured.connect(func(m: StringName, reply: Dictionary) -> void: _measured.append({"mode": m, "reply": reply}))
	tool.refused.connect(func(sentence: String) -> void: _refusals.append(sentence))
	tool.begin(mode)
	return tool


func _ghosts() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return int(call["params"].get("seq", 0)) > 0)


func _commits() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return int(call["params"].get("seq", 0)) == 0)


func _wait(seconds: float) -> void:
	await get_tree().create_timer(seconds).timeout


func test_the_pointer_is_measured_with_the_snap_settings() -> void:
	var tool := _tool()
	tool.station_step = 5.0
	tool.snap_axis = true
	tool.height_ref = "top_of_rail"
	tool.set_pointer(100.25, -200.5, 3.0)
	assert_int(_ghosts().size()).is_equal(1)
	var params: Dictionary = _ghosts()[0]["params"]
	assert_str(String(_ghosts()[0]["method"])).is_equal("measure.points")
	assert_array(params["points"]).is_equal([{"e": 100.25, "n": -200.5, "h": 3.0, "snap": true}])
	assert_dict(params["snap"]).is_equal({"track": true, "station_step": 5.0, "offset_step": 0.0, "axis": true,
		"height_ref": "top_of_rail", "attach": false, "structure_ends": true})
	assert_bool(params.has("design_id")).is_false()
	assert_bool(bool(params["closed"])).is_false()


## Mutant "coalescing removed": a tool that sends every pointer move at once has many ghost requests in flight, and this fails.
func test_one_ghost_request_is_in_flight_and_the_newest_pointer_wins() -> void:
	var tool := _tool()
	for step in 40:
		tool.set_pointer(10.0 + step, 0.0, 0.0)
		await _wait(0.005)
	await _wait(0.2)
	assert_int(_ghost_in_flight_max).is_equal(1)
	assert_int(_ghosts().size()).is_less(40)
	var last: Dictionary = _ghosts()[-1]["params"]
	assert_float(float(last["points"][0]["e"])).is_equal(49.0)
	assert_float(float(tool.reply()["points"][0]["s"])).is_equal(49.0)


func test_each_ghost_request_carries_a_rising_sequence_number_above_the_clock() -> void:
	var tool := _tool()
	var before := Time.get_ticks_usec()
	tool.set_pointer(1.0, 0.0, 0.0)
	await _wait(0.12)
	tool.set_pointer(2.0, 0.0, 0.0)
	await _wait(0.12)
	var first := int(_ghosts()[0]["params"]["seq"])
	var second := int(_ghosts()[1]["params"]["seq"])
	assert_int(first).is_greater_equal(before)
	assert_int(second).is_greater(first)


func test_a_click_keeps_the_backends_snapped_point_and_distance_finishes_on_the_second() -> void:
	var tool := _tool()
	tool.set_pointer(10.0, 20.0, 1.0)
	await tool.click()
	assert_int(tool.point_count()).is_equal(1)
	assert_array(Array(tool.points()[0])).is_equal([10.0, 20.25, 1.0])
	tool.set_pointer(30.0, 20.0, 1.0)
	await tool.click()
	assert_int(_measured.size()).is_equal(1)
	assert_str(String(_measured[0]["mode"])).is_equal(String(MeasureText.DISTANCE))
	var final: Dictionary = _commits()[-1]["params"]
	assert_array(final["points"]).is_equal([{"e": 10.0, "n": 20.25, "h": 1.0, "snap": false}, {"e": 30.0, "n": 20.25, "h": 1.0, "snap": false}])
	assert_float(float(_measured[0]["reply"]["length"])).is_equal(123.0)
	assert_int(tool.point_count()).is_equal(0)
	assert_bool(tool.is_active()).is_true()


func test_a_path_ends_on_enter_and_measures_every_point() -> void:
	var tool := _tool(MeasureText.PATH)
	for e in [0.0, 10.0, 25.0]:
		tool.set_pointer(e, 0.0, 0.0)
		await tool.click()
	assert_int(_measured.size()).is_equal(0)
	await tool.finish()
	assert_int(_measured.size()).is_equal(1)
	var final: Dictionary = _commits()[-1]["params"]
	assert_int((final["points"] as Array).size()).is_equal(3)
	assert_bool(bool(final["closed"])).is_false()


func test_an_area_is_sent_closed_and_needs_three_corners() -> void:
	var tool := _tool(MeasureText.AREA)
	for e in [0.0, 10.0]:
		tool.set_pointer(e, 0.0, 0.0)
		await tool.click()
	assert_object(await tool.finish()).is_null()
	assert_int(_refusals.size()).is_equal(1)
	tool.set_pointer(10.0, 20.0, 0.0)
	await tool.click()
	await tool.finish()
	assert_bool(bool(_commits()[-1]["params"]["closed"])).is_true()
	assert_float(float(_measured[0]["reply"]["area"])).is_equal(42.0)


func test_the_ghost_of_an_area_asks_for_the_closed_polygon() -> void:
	var tool := _tool(MeasureText.AREA)
	tool.set_pointer(0.0, 0.0, 0.0)
	await tool.click()
	tool.set_pointer(5.0, 5.0, 0.0)
	await _wait(0.2)
	assert_bool(bool(_ghosts()[-1]["params"]["closed"])).is_true()


func test_offset_measures_one_point_against_the_chosen_design() -> void:
	var tool := _tool(MeasureText.OFFSET)
	tool.design_id = "design-7"
	tool.set_pointer(3.0, 4.0, 5.0)
	await tool.click()
	assert_int(_measured.size()).is_equal(1)
	for call: Dictionary in _calls:
		assert_str(String(call["params"].get("design_id", ""))).is_equal("design-7")


func test_a_typed_length_puts_the_point_along_the_pointer_level_with_the_last() -> void:
	var tool := _tool(MeasureText.PATH)
	tool.set_pointer(100.0, 200.0, 7.0)
	await tool.click()
	tool.set_pointer(103.0, 204.25, 9.0)
	for character in "12.5":
		assert_bool(tool.type_character(character)).is_true()
	var at := tool.constrained_point()
	# The pointer is 3 east and 4 north of the point the backend gave (100, 200.25): the direction (0.6, 0.8), 12.5 m along it.
	assert_float(at[0]).is_equal_approx(107.5, 1e-9)
	assert_float(at[1]).is_equal_approx(210.25, 1e-9)
	assert_float(at[2]).is_equal(7.0)
	await tool.click()
	assert_int(tool.point_count()).is_equal(2)
	assert_dict(_commits()[-1]["params"]["points"][0]).is_equal({"e": at[0], "n": at[1], "h": 7.0, "snap": false})
	assert_bool(tool.has_typed()).is_false()


func test_a_typed_angle_is_clockwise_from_north_and_takes_the_pointers_distance_along_it() -> void:
	var tool := _tool(MeasureText.PATH)
	tool.set_pointer(0.0, -0.25, 0.0)
	await tool.click()
	tool.switch_field()
	for character in "90":
		tool.type_character(character)
	tool.set_pointer(6.0, 3.0, 0.0)
	var along_angle := tool.constrained_point()
	assert_float(along_angle[0]).is_equal_approx(6.0, 1e-9)
	assert_float(along_angle[1]).is_equal_approx(0.0, 1e-9)
	tool.switch_field()
	for character in "2,5":
		tool.type_character(character)
	var both := tool.constrained_point()
	assert_float(both[0]).is_equal_approx(2.5, 1e-9)
	assert_float(both[1]).is_equal_approx(0.0, 1e-9)


func test_typing_needs_a_point_and_takes_only_a_number() -> void:
	var tool := _tool(MeasureText.PATH)
	assert_bool(tool.type_character("5")).is_false()
	tool.set_pointer(0.0, 0.0, 0.0)
	await tool.click()
	assert_bool(tool.type_character("x")).is_false()
	assert_bool(tool.type_character("5")).is_true()
	assert_bool(tool.erase()).is_true()
	assert_bool(tool.has_typed()).is_false()
	assert_bool(tool.erase()).is_true()
	assert_int(tool.point_count()).is_equal(0)
	assert_bool(tool.erase()).is_false()


func test_esc_cancels_the_measurement_and_a_second_esc_ends_the_tool() -> void:
	var tool := _tool(MeasureText.PATH)
	var ends := [0]
	tool.ended.connect(func() -> void: ends[0] += 1)
	tool.set_pointer(0.0, 0.0, 0.0)
	await tool.click()
	tool.set_pointer(5.0, 0.0, 0.0)
	await tool.click()
	assert_bool(tool.escape()).is_true()
	assert_int(tool.point_count()).is_equal(0)
	assert_bool(tool.is_active()).is_true()
	assert_bool(tool.escape()).is_false()
	assert_bool(tool.is_active()).is_false()
	assert_int(ends[0]).is_equal(1)
	assert_int(_measured.size()).is_equal(0)


func test_a_reply_for_the_points_before_a_cancel_is_not_drawn() -> void:
	var tool := _tool(MeasureText.PATH)
	tool.set_pointer(0.0, 0.0, 0.0)
	await tool.click()
	await _wait(0.12)
	tool.set_pointer(5.0, 0.0, 0.0)
	tool.escape()
	await _wait(0.12)
	var updates := tool.ghost_updates()
	tool.loop().receive_reply(PlacementPreviewLoop._last_seq + 5, _reply({"seq": 1, "points": [{"e": 0.0}, {"e": 5.0}]}))
	assert_int(tool.ghost_updates()).is_equal(updates)
	assert_bool(tool.reply().is_empty() or (tool.reply()["points"] as Array).size() == 1).is_true()


func test_ghost_points_are_the_committed_points_and_the_replys_next() -> void:
	var tool := _tool(MeasureText.PATH)
	tool.set_pointer(0.0, 0.0, 0.0)
	await tool.click()
	tool.set_pointer(5.0, 1.0, 2.0)
	await _wait(0.15)
	var drawn := tool.ghost_points()
	assert_int(drawn.size()).is_equal(2)
	assert_array(Array(drawn[1])).is_equal([5.0, 1.25, 2.0])


func test_a_refused_point_says_why_and_keeps_nothing() -> void:
	var tool := MeasureTool.new(func(_method: String, _params: Dictionary) -> IpcEnvelope:
		var envelope := IpcEnvelope.new()
		envelope.type = "err"
		envelope.result = {}
		envelope.error = {"code": "bad_params", "key": "measure.bad_point", "message": "A point has a coordinate that is not a number."}
		return envelope)
	tool.refused.connect(func(sentence: String) -> void: _refusals.append(sentence))
	tool.begin(MeasureText.DISTANCE)
	tool.set_pointer(1.0, 2.0, 3.0)
	await tool.click()
	assert_int(tool.point_count()).is_equal(0)
	assert_array(_refusals).is_equal(["A point has a coordinate that is not a number."])


func test_changing_the_mode_drops_the_measurement_in_progress() -> void:
	var tool := _tool(MeasureText.PATH)
	tool.set_pointer(0.0, 0.0, 0.0)
	await tool.click()
	tool.set_mode(MeasureText.AREA)
	assert_int(tool.point_count()).is_equal(0)
	assert_str(String(tool.mode())).is_equal(String(MeasureText.AREA))


func test_a_result_on_its_way_keeps_its_mode_and_what_was_started_since() -> void:
	var tool := _tool(MeasureText.OFFSET)
	tool.set_pointer(3.0, 4.0, 5.0)
	# Not awaited: the click runs on while the test goes on, as the app's input does.
	tool.call("click")
	await _wait(0.07)
	# The point is in, its measurement on its way: the user picks Path and clicks its first point.
	tool.set_mode(MeasureText.PATH)
	tool.set_pointer(10.0, 0.0, 0.0)
	await tool.click()
	await _wait(0.1)
	assert_int(_measured.size()).is_equal(1)
	assert_str(String(_measured[0]["mode"])).is_equal(String(MeasureText.OFFSET))
	assert_str(String(tool.mode())).is_equal(String(MeasureText.PATH))
	assert_int(tool.point_count()).is_equal(1)


func test_a_click_answered_after_esc_adds_no_point() -> void:
	var tool := _tool(MeasureText.PATH)
	tool.set_pointer(1.0, 2.0, 3.0)
	tool.call("click")
	tool.escape()
	await _wait(0.12)
	assert_int(tool.point_count()).is_equal(0)
	assert_bool(tool.is_active()).is_true()
