extends GdUnitTestSuite
## The Draw design tool (T-176, contract item 3 and the architect's decision 4): a click places a point on the drawing plane, kept
## in 64-bit floats from the pick to the request; a hit behind the camera or past its far plane places nothing; Enter and a double
## click finish, Backspace removes the last point, Esc cancels; a refused design keeps the points and shows the backend's sentence.

const _BASE_E := -743210.123456789
const _BASE_N := -1043567.987654321
const _SIZE := Vector2i(800, 600)
const _CENTRE := Vector2(400.0, 300.0)
## Away from the base point, the float32 spacing of a Křovák easting is 0.0625 m: a narrowed point is off by up to half of it.
const _EXACT_M := 1e-4

var _sent: Array[Dictionary] = []
var _reply: IpcEnvelope


func before_test() -> void:
	_sent.clear()
	_reply = null
	Origin.set_base_point(_BASE_E, _BASE_N, 200.0)


func after_test() -> void:
	Origin.clear_base_point()


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	return _reply


func _envelope(type: String, result: Dictionary, error: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	return envelope


## A tool over a camera at `at` that looks straight down (or up, with `looking_up`), with the far plane `far`.
func _tool(at: Vector3, looking_up := false, far := 4000.0) -> DrawDesignTool:
	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	camera.far = far
	world.add_child(camera)
	camera.position = at
	camera.rotation_degrees = Vector3(90.0 if looking_up else -90.0, 0.0, 0.0)
	camera.current = true
	var handles := PiHandles.new()
	handles.set_camera_source(func() -> Camera3D: return camera)
	world.add_child(handles)
	var tool := DrawDesignTool.new()
	world.add_child(tool)
	tool.setup(handles, Callable(self, "_fake"))
	tool.begin("Design 1")
	return tool


func _key(keycode: Key) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.pressed = true
	return event


func test_a_click_keeps_its_plan_position_in_64_bits_to_the_request() -> void:
	var tool := _tool(Vector3(0.5, 100.0, -0.25))
	assert_bool(tool.place_at(_CENTRE)).is_true()
	var point: PackedFloat64Array = tool.points()[0]
	var expected_e := _BASE_E + 0.5
	var expected_n := _BASE_N + 0.25
	assert_float(absf(point[0] - expected_e)).is_less(_EXACT_M)
	assert_float(absf(point[1] - expected_n)).is_less(_EXACT_M)
	# The check means something: the same value narrowed to a Vector3 component misses by more than the tolerance.
	assert_float(absf(Vector3(expected_e, 0.0, 0.0).x - expected_e)).is_greater(_EXACT_M)
	tool.place_at(_CENTRE + Vector2(100.0, 0.0))
	_reply = _envelope("res", {"design_id": "d-1"})
	await tool.finish()
	var params: Dictionary = _sent[0]["params"]
	assert_str(String(_sent[0]["method"])).is_equal("design.create_from_points")
	assert_str(String(params["name"])).is_equal("Design 1")
	var first: Array = params["points"][0]
	assert_float(absf(float(first[0]) - expected_e)).is_less(_EXACT_M)
	assert_float(absf(float(first[1]) - expected_n)).is_less(_EXACT_M)
	assert_bool(params.has("template")).is_false()


func test_a_hit_behind_the_camera_or_past_the_far_plane_places_nothing() -> void:
	var up := _tool(Vector3(0.0, 100.0, 0.0), true)
	assert_bool(up.place_at(_CENTRE)).is_false()
	assert_int(up.point_count()).is_equal(0)
	var short := _tool(Vector3(0.0, 100.0, 0.0), false, 50.0)
	assert_bool(short.place_at(_CENTRE)).is_false()
	assert_int(short.point_count()).is_equal(0)


func test_backspace_removes_the_last_point_and_esc_cancels_without_a_request() -> void:
	var tool := _tool(Vector3(0.0, 100.0, 0.0))
	tool.place_at(_CENTRE)
	tool.place_at(_CENTRE + Vector2(50.0, 0.0))
	tool.place_at(_CENTRE + Vector2(50.0, 50.0))
	assert_bool(tool.handle_key(_key(KEY_BACKSPACE))).is_true()
	assert_int(tool.point_count()).is_equal(2)
	assert_int(tool.local_points().size()).is_equal(2)
	var cancels := {"count": 0}
	tool.cancelled.connect(func() -> void: cancels["count"] = int(cancels["count"]) + 1)
	assert_bool(tool.handle_key(_key(KEY_ESCAPE))).is_true()
	assert_bool(tool.is_active()).is_false()
	assert_int(tool.point_count()).is_equal(0)
	assert_int(int(cancels["count"])).is_equal(1)
	assert_array(_sent).is_empty()
	assert_bool(tool.handle_key(_key(KEY_BACKSPACE))).is_false()


func test_enter_finishes_and_a_made_design_ends_the_tool() -> void:
	var tool := _tool(Vector3(0.0, 100.0, 0.0))
	var made := {"id": ""}
	tool.created.connect(func(id: String) -> void: made["id"] = id)
	for step in 4:
		tool.place_at(_CENTRE + Vector2(40.0 * step, 15.0 * (step % 2)))
	_reply = _envelope("res", {"design_id": "d-9"})
	assert_bool(tool.handle_key(_key(KEY_ENTER))).is_true()
	await await_millis(50)
	assert_int(_sent.size()).is_equal(1)
	assert_int((_sent[0]["params"]["points"] as Array).size()).is_equal(4)
	assert_str(String(made["id"])).is_equal("d-9")
	assert_bool(tool.is_active()).is_false()


func test_a_double_click_finishes_without_placing_another_point() -> void:
	var tool := _tool(Vector3(0.0, 100.0, 0.0))
	tool.place_at(_CENTRE)
	tool.place_at(_CENTRE + Vector2(60.0, 0.0))
	_reply = _envelope("res", {"design_id": "d-2"})
	var click := InputEventMouseButton.new()
	click.button_index = MOUSE_BUTTON_LEFT
	click.pressed = true
	click.double_click = true
	click.position = _CENTRE + Vector2(120.0, 0.0)
	tool._input(click)
	await await_millis(50)
	assert_int((_sent[0]["params"]["points"] as Array).size()).is_equal(2)


func test_a_refused_design_keeps_the_points_and_gives_the_sentence() -> void:
	var tool := _tool(Vector3(0.0, 100.0, 0.0))
	tool.place_at(_CENTRE)
	tool.place_at(_CENTRE + Vector2(60.0, 0.0))
	tool.place_at(_CENTRE + Vector2(0.0, 5.0))
	var sentence := "the curve at PI 1 reaches 900.0 m past the start point"
	_reply = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": sentence})
	var heard := {"text": ""}
	tool.refused.connect(func(text: String) -> void: heard["text"] = text)
	await tool.finish()
	assert_str(String(heard["text"])).is_equal(sentence)
	assert_str(tool.last_sentence()).is_equal(sentence)
	assert_bool(tool.is_active()).is_true()
	assert_int(tool.point_count()).is_equal(3)


func test_one_point_is_not_sent() -> void:
	var tool := _tool(Vector3(0.0, 100.0, 0.0))
	tool.place_at(_CENTRE)
	await tool.finish()
	assert_array(_sent).is_empty()
	assert_bool(tool.is_active()).is_true()
	assert_str(tool.last_sentence()).is_not_empty()


func test_a_template_name_goes_with_the_request() -> void:
	var tool := _tool(Vector3(0.0, 100.0, 0.0))
	tool.begin("Tram line", "tram")
	tool.place_at(_CENTRE)
	tool.place_at(_CENTRE + Vector2(60.0, 0.0))
	assert_str(String(tool.request_params().get("template", ""))).is_equal("tram")
	assert_str(String(tool.request_params().get("name", ""))).is_equal("Tram line")


func test_the_drawing_plane_is_the_base_height_after_a_vertical_shift() -> void:
	Origin.shift_to(0.0, 500.0, 0.0)
	var tool := _tool(Vector3(0.5, 600.0, -0.25))
	assert_bool(tool.place_at(_CENTRE)).is_true()
	var anchor: PackedFloat64Array = tool.get("_anchors")[0]
	# The plane is the base point's height: a render plane at 0 would sit 500 m higher, at base height 500.
	assert_float(absf(anchor[1])).append_failure_message("the point's base height is %f" % anchor[1]).is_less(_EXACT_M)
	Origin.shift_to(0.0, 0.0, 0.0)
