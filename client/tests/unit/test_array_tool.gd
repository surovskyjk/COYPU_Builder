extends GdUnitTestSuite
## The Array tool (T-193, contract item 2). A fake backend snaps the pointer to "track-1" with the pointer's east as the station and
## its north as the offset, and answers `generator.preview` with one row per 50 m of the spec's range. The first click takes the
## start, the second the end; the side and offset follow the pointer; the spacing is a constant or a table; the ghost draws the
## preview's rows as sent; Enter commits one `generator.create` with the spec the ghost shows.

const REF := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"

var _calls: Array = []
var _latency_sec := 0.02
var _ghosts: Array = []
var _off_track := false


func before_test() -> void:
	_calls.clear()
	_ghosts.clear()
	_latency_sec = 0.02
	_off_track = false


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(_latency_sec).timeout
	var seq := int(params.get("seq", 0))
	match method:
		"object.preview":
			var pointer: Dictionary = params["pointer"]
			if _off_track:
				return _reply({"seq": seq, "snap_kind": "free", "placement": {"kind": "world", "e": pointer["e"], "n": pointer["n"], "h": 0.0}})
			return _reply({"seq": seq, "snap_kind": "track", "track_id": "track-1", "s": float(pointer["e"]), "y": float(pointer["n"]),
				"placement": {"kind": "lrs", "alignment_id": "track-1", "s": float(pointer["e"]), "y": float(pointer["n"])},
				"mesh_keys": ["k1"]}, {"transforms": PackedFloat32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0])})
		"generator.preview":
			var spec: Dictionary = params["spec"]
			var count := int((float(spec["s_to"]) - float(spec["s_from"])) / 50.0) + 1
			var rows := PackedFloat32Array()
			var slots: Array = []
			for index in count:
				rows.append_array([1, 0, 0, float(spec["s_from"]) + 50.0 * index, 0, 1, 0, 0.5, 0, 0, 1, -float(spec["offset_y"])])
				slots.append("s%d" % index)
			return _reply({"seq": seq, "slots": slots, "groups": [{"mesh_key": "k1", "first": 0, "count": count, "slots": slots}]},
				{"transforms": rows})
		"generator.create":
			return _reply({"generator_id": "generator-1", "revision": 9, "created": 3})
	return _reply({})


func _on_ghost(stage: StringName, reply: Dictionary, envelope: IpcEnvelope) -> void:
	_ghosts.append({"stage": stage, "reply": reply, "rows": envelope.blobs.get("transforms", PackedFloat32Array())})


func _tool() -> ArrayTool:
	var tool := ArrayTool.new(Callable(self, "_fake"), Callable(self, "_on_ghost"))
	tool.begin({"sha256": REF, "name": "catenary_mast_assembly"})
	return tool


func _wait(seconds: float = 0.1) -> void:
	await get_tree().create_timer(seconds).timeout


func _calls_of(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method)


## Moves the pointer to (station, offset) and waits for the snap.
func _point(tool: ArrayTool, s: float, y: float) -> void:
	tool.set_pointer(s, y, 0.0)
	await _wait()


func test_two_clicks_take_the_track_and_the_station_range() -> void:
	var tool := _tool()
	await _point(tool, 1000.0, 3.2)
	assert_bool(tool.click()).is_true()
	assert_int(tool.stage()).is_equal(ArrayTool.Stage.END)
	assert_str(tool.track_id()).is_equal("track-1")
	await _point(tool, 1200.0, 3.2)
	assert_bool(tool.click()).is_true()
	assert_int(tool.stage()).is_equal(ArrayTool.Stage.ADJUST)
	var spec := tool.spec()
	assert_str(String(spec["alignment"])).is_equal("track-1")
	assert_float(float(spec["s_from"])).is_equal(1000.0)
	assert_float(float(spec["s_to"])).is_equal(1200.0)
	assert_int(int(spec["side"])).is_equal(1)
	assert_float(float(spec["offset_y"])).is_equal(3.2)


func test_a_click_off_a_track_takes_nothing() -> void:
	var tool := _tool()
	_off_track = true
	await _point(tool, 1000.0, 3.2)
	assert_bool(tool.click()).is_false()
	assert_int(tool.stage()).is_equal(ArrayTool.Stage.START)


func test_the_side_and_offset_follow_the_pointer() -> void:
	var tool := _tool()
	await _point(tool, 1000.0, 3.2)
	tool.click()
	await _point(tool, 1300.0, 3.2)
	tool.click()
	await _point(tool, 1250.0, -4.5)
	var spec := tool.spec()
	assert_int(int(spec["side"])).is_equal(-1)
	assert_float(float(spec["offset_y"])).is_equal(4.5)
	assert_float(float(spec["s_to"])).is_equal(1300.0)


func test_the_end_before_the_start_still_runs_from_the_lower_station() -> void:
	var tool := _tool()
	await _point(tool, 1400.0, 2.0)
	tool.click()
	await _point(tool, 1100.0, 2.0)
	tool.click()
	assert_float(float(tool.spec()["s_from"])).is_equal(1100.0)
	assert_float(float(tool.spec()["s_to"])).is_equal(1400.0)


func test_the_spacing_reads_a_constant_and_a_table() -> void:
	assert_float(float(ArrayTool.parse_spacing("60"))).is_equal(60.0)
	assert_float(float(ArrayTool.parse_spacing(" 62,5 "))).is_equal(62.5)
	assert_array(ArrayTool.parse_spacing("0: 45; 2000: 60")).is_equal(
		[{"radius_min_m": 0.0, "spacing_m": 45.0}, {"radius_min_m": 2000.0, "spacing_m": 60.0}])
	assert_array(ArrayTool.parse_spacing("0:45, 2000:60")).is_equal(
		[{"radius_min_m": 0.0, "spacing_m": 45.0}, {"radius_min_m": 2000.0, "spacing_m": 60.0}])
	for wrong in ["", "0", "-5", "abc", "0: 45; 2000", "0: -1"]:
		assert_object(ArrayTool.parse_spacing(wrong)).append_failure_message(wrong).is_null()


func test_the_ghost_is_the_generator_preview_drawn_as_sent() -> void:
	var tool := _tool()
	await _point(tool, 1000.0, 3.2)
	tool.click()
	await _point(tool, 1200.0, 3.2)
	tool.click()
	assert_bool(tool.set_spacing_text("0: 45; 2000: 60")).is_true()
	await _wait(0.2)
	var previews := _calls_of("generator.preview")
	assert_int(previews.size()).is_greater(0)
	var last: Dictionary = previews[-1]["params"]
	assert_str(String(last["kind"])).is_equal("array")
	assert_str(String(last["ref"])).is_equal(REF)
	assert_array(last["spec"]["spacing"]).is_equal([{"radius_min_m": 0.0, "spacing_m": 45.0}, {"radius_min_m": 2000.0, "spacing_m": 60.0}])
	assert_int(tool.array_loop().max_in_flight()).is_equal(1)
	var shown: Dictionary = _ghosts.filter(func(ghost: Dictionary) -> bool: return ghost["stage"] == &"array")[-1]
	var ghost: PlacementGhost = auto_free(PlacementGhost.new())
	add_child(ghost)
	ghost.show_groups(shown["reply"]["groups"], shown["rows"])
	assert_int(ghost.instance_count()).is_equal(5)
	assert_array(Array(ghost.buffer("k1"))).is_equal(Array(shown["rows"] as PackedFloat32Array))


func test_enter_commits_one_create_with_the_spec_the_ghost_shows() -> void:
	var tool := _tool()
	await _point(tool, 1000.0, 3.2)
	tool.click()
	await _point(tool, 1200.0, -3.2)
	tool.click()
	tool.set_spacing_text("60")
	await _wait(0.2)
	var shown_spec: Dictionary = _calls_of("generator.preview")[-1]["params"]["spec"]
	var envelope := await tool.commit()
	assert_str(envelope.type).is_equal("res")
	var creates := _calls_of("generator.create")
	assert_int(creates.size()).is_equal(1)
	assert_dict(creates[0]["params"]["spec"]).is_equal(shown_spec)
	assert_str(String(creates[0]["params"]["kind"])).is_equal("array")
	assert_bool(tool.is_active()).is_false()


func test_nothing_is_committed_before_the_end_is_clicked() -> void:
	var tool := _tool()
	await _point(tool, 1000.0, 3.2)
	tool.click()
	assert_object(await tool.commit()).is_null()
	assert_int(_calls_of("generator.create").size()).is_equal(0)


func test_esc_cancels_without_a_command() -> void:
	var tool := _tool()
	await _point(tool, 1000.0, 3.2)
	tool.click()
	tool.cancel()
	await _wait(0.1)
	assert_bool(tool.is_active()).is_false()
	assert_int(_calls_of("generator.create").size()).is_equal(0)


func test_the_readout_names_the_range_side_and_count() -> void:
	var tool := _tool()
	await _point(tool, 1000.0, 3.2)
	tool.click()
	await _point(tool, 1200.0, -3.2)
	tool.click()
	await _wait(0.2)
	var text := "\n".join(tool.readout())
	assert_str(text).contains("%s to %s" % [Fmt.station(1000.0), Fmt.station(1200.0)])
	assert_str(text).contains("Offset %s right" % Fmt.length_m(3.2))
	assert_str(text).contains("5 objects")
