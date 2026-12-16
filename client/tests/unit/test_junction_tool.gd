extends GdUnitTestSuite
## The junction tool (T-188, contract item 2; acceptance criteria 4 and 10). A fake backend answers each request after 50 ms and
## records what it was sent; the picks are handed in as the editor hands them. The station snaps to 1 m, to 0.1 m with Shift, not at
## all with Alt; the hand is the pointer's side seen in the direction; Tab flips the direction and Esc goes to idle; one preview is in
## flight at a time with a rising sequence number, and the newest position wins; a crossover fixes its main track first; a diamond
## snaps to the nearest crossing of two tracks within 20 m.

const SHA := "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"
const TURNOUT := {"name": "heavy_rail_turnout_r300_1in9", "kind": "turnout", "mode": "heavy_rail", "sha256": SHA,
	"radius_m": 300.0, "crossing_ratio": 9.0, "a_m": 16.6, "b_m": 16.6}

var _calls: Array = []
var _latency_sec := 0.05
var _superseded_for := -1
var _refuse_place := false


func before_test() -> void:
	_calls.clear()
	_latency_sec = 0.05
	_superseded_for = -1
	_refuse_place = false


func _reply(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	envelope.error = {}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(_latency_sec).timeout
	if method == "junction.place":
		if _refuse_place:
			var refused := IpcEnvelope.new()
			refused.type = "err"
			refused.result = {}
			refused.blobs = {}
			refused.error = {"code": "E_BAD_PARAMS", "key": "junction.tracks_too_close", "args": {"spacing": 3.5, "minimum": 4.0},
				"message": "the tracks are 3.5 m apart; this crossover needs 4 m"}
			return refused
		return _reply({"junction_id": "junction-1", "revision": 9, "status": "ok", "legs": {}, "node_ids": [], "warnings": [],
			"warning_refs": []})
	var seq := int(params.get("seq", 0))
	if seq == _superseded_for:
		return _reply({"seq": seq, "superseded": true})
	return _reply({"seq": seq, "feasible": true, "placement_station": float(params["placement"]["station"]), "legs": [], "rails": [],
		"bearer_count": 0, "extent": [], "warnings": [], "warning_refs": []})


func _tool(family: Dictionary = TURNOUT) -> JunctionTool:
	var tool := JunctionTool.new(Callable(self, "_fake"))
	tool.start(family)
	return tool


func _previews() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "junction.preview")


func _pick(track: String, station: float, side: int) -> Dictionary:
	return {"track": track, "station": station, "side": side, "station_start": 1000.0, "station_end": 3500.0}


func _wait(seconds: float) -> void:
	await get_tree().create_timer(seconds).timeout


func _key(code: Key) -> InputEventKey:
	var key := InputEventKey.new()
	key.keycode = code
	key.pressed = true
	return key


func _editor() -> JunctionEditor:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(640, 360)
	add_child(viewport)
	var editor: JunctionEditor = auto_free(JunctionEditor.new())
	add_child(editor)
	editor.setup(null, viewport, null)
	editor.set_request_override(Callable(self, "_fake"))
	return editor


## A straight frame table of `count` rows, 1 m apart, from `start` (a world point) along the unit `direction` in plan.
static func _straight(id: String, start: Vector3, direction: Vector3, count: int, station_start: float = 0.0) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	for i in count:
		stations.append(station_start + float(i))
		positions.append(start + direction * float(i))
		rotations.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": id, "row_count": count, "station_start": station_start, "station_end": station_start + count - 1}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations}
	return AlignmentTable.from_envelope(envelope)


func test_the_kinds_map_to_the_ribbons_tools() -> void:
	assert_str(String(JunctionTool.tool_of("turnout"))).is_equal("turnout")
	assert_str(String(JunctionTool.tool_of("symmetrical_turnout"))).is_equal("turnout")
	assert_str(String(JunctionTool.tool_of("crossover"))).is_equal("crossover")
	assert_str(String(JunctionTool.tool_of("scissors"))).is_equal("scissors")
	assert_str(String(JunctionTool.tool_of("diamond"))).is_equal("diamond")
	assert_str(String(JunctionTool.tool_of("single_slip"))).is_equal("slip")
	assert_str(String(JunctionTool.tool_of("double_slip"))).is_equal("slip")
	assert_str(String(JunctionTool.tool_of("unknown"))).is_empty()


func test_the_station_snaps_to_a_metre_to_a_tenth_with_shift_and_not_with_alt() -> void:
	var tool := _tool()
	tool.hover(_pick("main", 1234.567, 1))
	assert_float(float(tool.placement()["station"])).is_equal_approx(1235.0, 1e-9)
	tool.hover(_pick("main", 1234.567, 1), true, false)
	assert_float(float(tool.placement()["station"])).is_equal_approx(1234.6, 1e-9)
	tool.hover(_pick("main", 1234.567, 1), false, true)
	assert_float(float(tool.placement()["station"])).is_equal_approx(1234.567, 1e-9)
	assert_float(JunctionTool.snap(1234.449, false, false)).is_equal_approx(1234.0, 1e-9)
	assert_float(JunctionTool.snap(1234.449, true, false)).is_equal_approx(1234.4, 1e-9)
	await _wait(0.3)


## Mutant "the hand taken from the wrong side": a hand from the opposite side fails both halves.
func test_the_hand_follows_the_pointers_side_seen_in_the_direction() -> void:
	var tool := _tool()
	tool.hover(_pick("main", 1500.0, 1))
	assert_str(String(tool.placement()["hand"])).is_equal("left")
	tool.hover(_pick("main", 1500.0, -1))
	assert_str(String(tool.placement()["hand"])).is_equal("right")
	tool.flip_direction()
	assert_int(int(tool.placement()["direction"])).is_equal(-1)
	assert_str(String(tool.placement()["hand"])).is_equal("left")
	tool.hover(_pick("main", 1500.0, 1))
	assert_str(String(tool.placement()["hand"])).is_equal("right")
	assert_str(JunctionTool.hand_of(1, 1)).is_equal("left")
	assert_str(JunctionTool.hand_of(-1, 1)).is_equal("right")
	assert_str(JunctionTool.hand_of(1, -1)).is_equal("right")
	assert_str(JunctionTool.hand_of(-1, -1)).is_equal("left")
	await _wait(0.3)


## The side on the screen: the view's y runs down, so a pointer above a line running right is on its left.
func test_the_side_on_screen_is_left_above_a_line_running_right() -> void:
	assert_int(JunctionPicks.side_on_screen(Vector2(1, 0), Vector2(0, -5))).is_equal(1)
	assert_int(JunctionPicks.side_on_screen(Vector2(1, 0), Vector2(0, 5))).is_equal(-1)
	assert_int(JunctionPicks.side_on_screen(Vector2(-1, 0), Vector2(0, 5))).is_equal(1)


## Mutant "Tab ignored": the editor's Tab must flip the direction, and the next preview carries it.
func test_tab_flips_the_direction_and_the_preview_follows() -> void:
	var editor := _editor()
	editor.tool().start(TURNOUT)
	editor.tool().hover(_pick("main", 1500.0, 1))
	await _wait(0.12)
	assert_bool(editor.handle_key(_key(KEY_TAB))).is_true()
	assert_int(editor.tool().direction()).is_equal(-1)
	await _wait(0.12)
	var last: Dictionary = _previews()[-1]["params"]
	assert_int(int(last["placement"]["direction"])).is_equal(-1)
	assert_str(String(last["placement"]["hand"])).is_equal("right")
	assert_bool(editor.handle_key(_key(KEY_TAB))).is_true()
	assert_int(editor.tool().direction()).is_equal(1)
	await _wait(0.12)


func test_esc_goes_to_idle_and_a_reply_after_it_is_dropped() -> void:
	var editor := _editor()
	editor.tool().start(TURNOUT)
	var drawn: Array = []
	editor.tool().preview_drawn.connect(func(reply: Dictionary, _envelope: IpcEnvelope) -> void: drawn.append(reply))
	editor.tool().hover(_pick("main", 1500.0, 1))
	assert_bool(editor.handle_key(_key(KEY_ESCAPE))).is_true()
	assert_int(editor.tool().state()).is_equal(JunctionTool.State.IDLE)
	assert_bool(editor.tool().is_active()).is_false()
	await _wait(0.12)
	assert_int(drawn.size()).is_equal(0)
	assert_bool(editor.handle_key(_key(KEY_ESCAPE))).is_false()


## Mutant "two previews in flight": a tool that sends while one is in flight has two out at once, and this fails.
func test_at_most_one_preview_is_in_flight_and_the_newest_position_wins() -> void:
	var tool := _tool()
	for step in 40:
		tool.hover(_pick("main", 1100.0 + 2.0 * step, 1))
		assert_int(tool.in_flight()).is_less_equal(1)
		await _wait(0.005)
	await _wait(0.2)
	assert_int(tool.max_in_flight()).is_equal(1)
	assert_int(_previews().size()).is_less(40)
	var last: Dictionary = _previews()[-1]["params"]
	assert_float(float(last["placement"]["station"])).is_equal(1178.0)
	assert_float(float(tool.last_reply()["placement_station"])).is_equal(1178.0)


func test_a_superseded_or_older_reply_is_not_drawn() -> void:
	var tool := _tool()
	var drawn: Array = []
	tool.preview_drawn.connect(func(reply: Dictionary, _envelope: IpcEnvelope) -> void: drawn.append(reply))
	tool.hover(_pick("main", 1300.0, 1))
	await _wait(0.12)
	assert_int(drawn.size()).is_equal(1)
	var newest := tool.sent_seqs()[-1]
	tool.receive_reply(newest - 1, _reply({"seq": newest - 1, "feasible": true}))
	tool.receive_reply(newest + 1, _reply({"seq": newest + 1, "superseded": true}))
	assert_int(drawn.size()).is_equal(1)


func test_a_crossover_fixes_its_main_track_first_then_previews_with_the_second() -> void:
	var family := TURNOUT.duplicate()
	family["kind"] = "crossover"
	family["name"] = "heavy_rail_crossover_r300_1in9"
	var tool := _tool(family)
	tool.hover(_pick("main", 1400.2, -1))
	await _wait(0.08)
	assert_int(_previews().size()).is_equal(0)
	assert_str(tool.main()).is_equal("main")
	await tool.click()
	assert_int(tool.state()).is_equal(JunctionTool.State.SECOND)
	assert_float(tool.station()).is_equal(1400.0)
	tool.hover(_pick("main", 1420.0, 1))
	assert_dict(tool.placement()).is_empty()
	tool.hover(_pick("parallel", 1402.0, 1))
	await _wait(0.08)
	var params: Dictionary = _previews()[-1]["params"]["placement"]
	assert_str(String(params["main"])).is_equal("main")
	assert_float(float(params["station"])).is_equal(1400.0)
	assert_str(String(params["second"])).is_equal("parallel")
	assert_str(String(params["hand"])).is_equal("left")


func test_a_click_places_and_a_refusal_keeps_the_tool_with_its_sentence() -> void:
	var tool := _tool()
	var placed: Array = []
	tool.placed.connect(func(id: String, _envelope: IpcEnvelope) -> void: placed.append(id))
	tool.hover(_pick("main", 1500.0, 1))
	await _wait(0.08)
	_refuse_place = true
	await tool.click()
	assert_int(tool.state()).is_equal(JunctionTool.State.HOVER)
	assert_str(tool.refusal()).contains("apart")
	assert_int(placed.size()).is_equal(0)
	_refuse_place = false
	await tool.click()
	assert_int(tool.state()).is_equal(JunctionTool.State.IDLE)
	assert_array(placed).is_equal(["junction-1"])
	var place_calls := _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "junction.place")
	assert_int(place_calls.size()).is_equal(2)
	assert_str(String(place_calls[1]["params"]["family"])).is_equal(SHA)
	assert_dict(place_calls[1]["params"]["placement"]).is_equal(
		{"main": "main", "station": 1500.0, "kind": "", "hand": "left", "direction": 1, "second": null})


func test_a_symmetrical_turnout_goes_to_the_nearer_track_end() -> void:
	var family := TURNOUT.duplicate()
	family["kind"] = "symmetrical_turnout"
	var tool := _tool(family)
	tool.hover(_pick("main", 3400.0, 1))
	assert_float(float(tool.placement()["station"])).is_equal(3500.0)
	assert_int(int(tool.placement()["direction"])).is_equal(1)
	tool.hover(_pick("main", 1100.0, 1))
	assert_float(float(tool.placement()["station"])).is_equal(1000.0)
	assert_int(int(tool.placement()["direction"])).is_equal(-1)
	await _wait(0.3)


func test_the_diamond_snaps_to_the_nearest_crossing_within_20_m() -> void:
	# "main" runs east along z = 0 from x = 0; "crossing" runs at 1:9 through (100, 0, 0).
	var heading := Vector3(9.0, 0.0, -1.0).normalized()
	var tracks := {
		"main": _straight("main", Vector3.ZERO, Vector3(1, 0, 0), 301, 1000.0),
		"crossing": _straight("crossing", Vector3(100, 0, 0) - heading * 100.0, heading, 201, 0.0),
	}
	var near := JunctionPicks.crossing_near(Vector3(112.0, 0.0, 6.0), tracks, 20.0, "main")
	assert_dict(near).is_not_empty()
	assert_str(String(near["track"])).is_equal("main")
	assert_str(String(near["second"])).is_equal("crossing")
	assert_float(float(near["station"])).is_equal_approx(1100.0, 1e-3)
	assert_float(float(near["distance_m"])).is_equal_approx(Vector2(12.0, 6.0).length(), 1e-3)
	var preferred := JunctionPicks.crossing_near(Vector3(112.0, 0.0, 6.0), tracks, 20.0, "crossing")
	assert_str(String(preferred["track"])).is_equal("crossing")
	assert_float(float(preferred["station"])).is_equal_approx(100.0, 1e-3)
	assert_dict(JunctionPicks.crossing_near(Vector3(125.0, 0.0, 0.0), tracks, 20.0, "main")).is_empty()
	var family := TURNOUT.duplicate()
	family["kind"] = "diamond"
	var tool := _tool(family)
	tool.hover(near)
	await _wait(0.08)
	var params: Dictionary = _previews()[-1]["params"]["placement"]
	assert_str(String(params["main"])).is_equal("main")
	assert_str(String(params["second"])).is_equal("crossing")
	assert_float(float(params["station"])).is_equal_approx(1100.0, 1e-3)


## A sentence writes its stations as the app writes stations, a list of them (which the backend sends joined with ", ") too, and a
## track the mirror does not name keeps its id; an argument that is not a number stays as sent.
func test_a_sentence_writes_its_stations_in_km_and_keeps_an_unknown_track() -> void:
	var sentence := JunctionMessages.text("junction.main_not_uniform", {"track": "no-such-design", "stations": "3423.784223189, 3573.78"}, "")
	assert_str(sentence).contains(Fmt.station(3423.784223189))
	assert_str(sentence).contains(Fmt.station(3573.78) + ".")
	assert_str(sentence).contains("“no-such-design”")
	assert_str(sentence).not_contains("3423.784223189")
	assert_str(JunctionMessages.text("junction.bad_station", {"station": "abc"}, "")).contains("abc")
	assert_str(JunctionMessages.text("junction.outside_track", {"lo": 10.0, "hi": 20.5, "track": "t"}, "")).contains(Fmt.station(20.5))


func test_the_crossing_pick_is_the_same_after_a_shift_of_the_render_origin() -> void:
	# The same tracks as above; the pointer's point is given in render space, so it is the base point less the origin O (T-233).
	Origin.shift_to(400.0, 0.0, 0.0)
	var heading := Vector3(9.0, 0.0, -1.0).normalized()
	var tracks := {
		"main": _straight("main", Vector3.ZERO, Vector3(1, 0, 0), 301, 1000.0),
		"crossing": _straight("crossing", Vector3(100, 0, 0) - heading * 100.0, heading, 201, 0.0),
	}
	var near := JunctionPicks.crossing_near(Vector3(112.0 - 400.0, 0.0, 6.0), tracks, 20.0, "main")
	assert_dict(near).is_not_empty()
	assert_str(String(near["track"])).is_equal("main")
	assert_str(String(near["second"])).is_equal("crossing")
	assert_float(float(near["station"])).is_equal_approx(1100.0, 1e-3)
	Origin.shift_to(0.0, 0.0, 0.0)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


func test_the_track_under_the_pointer_is_the_same_after_a_shift_of_the_render_origin() -> void:
	# The base point (150, 0, 0) lies on "main" at station 1150; the view is aimed at its render point (T-233, Part B).
	Origin.shift_to(400.0, 0.0, 0.0)
	var viewport := SubViewport.new()
	viewport.size = Vector2i(800, 600)
	add_child(viewport)
	auto_free(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	var render := Origin.local_of(PackedFloat64Array([150.0, 0.0, 0.0]))
	camera.global_position = render + Vector3(0.0, 40.0, 60.0)
	camera.look_at(render, Vector3.UP)
	camera.current = true
	await get_tree().process_frame
	var screen := camera.unproject_position(render)
	var tracks := {"main": _straight("main", Vector3.ZERO, Vector3(1, 0, 0), 301, 1000.0)}
	var pick := JunctionPicks.new().track_under(camera, Vector2(800, 600), screen, tracks)
	assert_str(String(pick.get("track", ""))).is_equal("main")
	assert_float(float(pick.get("station", NAN))).is_equal_approx(1150.0, 0.5)
	Origin.shift_to(0.0, 0.0, 0.0)
