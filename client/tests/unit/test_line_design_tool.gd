extends GdUnitTestSuite
## "Make a design from this line" (T-283, contract 4): the clicked point goes to the backend in 64-bit floats whatever the render origin is,
## the terrain under the pointer is where the click lands, the report names the elements and the largest deviation, the ghost is placed
## through [Origin], and Make design sends the line that was shown.

const _BASE_E := -743210.123456789
const _BASE_N := -1043567.987654321
const _SHIFT := Vector3(12288.0, 0.0, -8192.0)
const _SIZE := Vector2i(800, 600)
const _CENTRE := Vector2(400.0, 300.0)
const _EXACT_M := 1e-3

var _sent: Array[Dictionary] = []
var _line: Dictionary


func before_test() -> void:
	_sent.clear()
	Origin.set_base_point(_BASE_E, _BASE_N, 200.0)
	_line = {
		"found": true, "source_id": "s-1", "key": "PLAN/12", "layer": "PLAN", "length_m": 400.0, "deviation_m": 0.0034, "pis": 3,
		"elements": [{"kind": "line", "length_m": 150.0, "radius_m": null}, {"kind": "arc", "length_m": 100.0, "radius_m": -300.0}],
		"points": [[_BASE_E + 20.0, _BASE_N + 10.0, 205.0], [_BASE_E + 60.0, _BASE_N + 10.0, 206.0]], "problem": "", "problem_text": "", "problem_args": {},
	}


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.clear_base_point()


func _stub(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	match method:
		"design.from_line":
			envelope.result = {"design_id": "d-9", "deviation_m": 0.0034}
		"dxf.placement":
			envelope.result = {"placement": [1.0, 0.1, 5.0, 6.0], "shift_m": 12.5, "turn_deg": 1.25, "scale": 1.5, "error_m": 0.0}
		_:
			envelope.result = _line
	return envelope


## The handles of a camera 100 m above `at` (base-relative) that looks straight down.
func _handles(at: Vector3) -> PiHandles:
	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	camera.far = 4000.0
	world.add_child(camera)
	camera.position = Origin.local(at.x, at.y + 100.0, at.z)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	camera.current = true
	var handles := PiHandles.new()
	handles.set_camera_source(func() -> Camera3D: return camera)
	world.add_child(handles)
	return handles


func _tool(at: Vector3, terrain_t := Callable()) -> LineDesignTool:
	var handles := _handles(at)
	var dialog := LineDesignDialog.new()
	add_child(dialog)
	auto_free(dialog)
	var tool := LineDesignTool.new()
	handles.get_parent().add_child(tool)
	tool.setup(handles, _stub, dialog, terrain_t)
	tool.begin()
	return tool


func test_a_click_far_from_the_base_point_lands_where_it_should() -> void:
	Origin.shift_to(_SHIFT.x, _SHIFT.y, _SHIFT.z)
	var tool := _tool(Vector3(12300.0, 0.0, -8200.0))
	assert_bool(await tool.pick(_CENTRE)).is_true()
	var params: Dictionary = _sent[0]["params"]
	assert_str(String(_sent[0]["method"])).is_equal("dxf.line_at")
	assert_float(absf(float(params["e"]) - (_BASE_E + 12300.0))).is_less(_EXACT_M)
	assert_float(absf(float(params["n"]) - (_BASE_N + 8200.0))).is_less(_EXACT_M)
	assert_float(float(params["radius_m"])).is_between(LineDesignTool.CATCH_MIN_M, LineDesignTool.CATCH_MAX_M)


func test_the_shown_terrain_stops_the_ray() -> void:
	var tool := _tool(Vector3.ZERO, func(_from: Vector3, _direction: Vector3, _max: float) -> float: return 40.0)
	var off_centre := _CENTRE + Vector2(200.0, 0.0)
	var on_terrain := tool.point_at(off_centre)
	var on_plane := _tool(Vector3.ZERO).point_at(off_centre)
	assert_float(float(on_terrain["e"]) - _BASE_E).is_less(float(on_plane["e"]) - _BASE_E - 1.0)


func test_the_report_and_the_ghost_show_the_design_and_make_design_sends_the_line() -> void:
	Origin.shift_to(_SHIFT.x, _SHIFT.y, _SHIFT.z)
	var tool := _tool(Vector3.ZERO)
	var made: Array[String] = []
	tool.created.connect(func(design_id: String, _result: Dictionary) -> void: made.append(design_id))
	await tool.pick_plan(_BASE_E, _BASE_N, 5.0)
	assert_str(LineDesignDialog.found_text(_line)).contains("3.4 mm")
	assert_str(LineDesignDialog.elements_text(_line["elements"])).is_equal("Straight, 150.00 m\nRight curve, R 300.00 m, 100.00 m")
	assert_int(tool.ghost().vertex_count()).is_equal(2)
	assert_vector(tool.ghost().position).is_equal_approx(Origin.local(20.0, 5.0, -10.0), Vector3.ONE * _EXACT_M)
	tool.dialog().name_field().text = "Siding"
	tool.dialog().reverse_check().button_pressed = true
	assert_bool(await tool.dialog().submit()).is_true()
	assert_dict(_sent[-1]["params"]).is_equal({"source_id": "s-1", "key": "PLAN/12", "name": "Siding", "tolerance_m": 0.02, "reverse": true})
	assert_array(made).is_equal(["d-9"] as Array[String])
	assert_bool(tool.is_active()).is_false()
	assert_int(tool.ghost().vertex_count()).is_equal(0)


func test_a_line_that_is_no_design_says_why_and_cannot_be_made() -> void:
	_line["problem"] = "no.such.key"
	_line["problem_text"] = "The line is too short."
	_line["points"] = []
	var tool := _tool(Vector3.ZERO)
	await tool.pick_plan(_BASE_E, _BASE_N, 5.0)
	assert_str(tool.dialog().error_text()).is_equal("The line is too short.")
	assert_bool(tool.dialog().get_ok_button().disabled).is_true()
	assert_bool(await tool.dialog().submit()).is_false()


func test_no_line_there_keeps_the_tool_and_esc_ends_it() -> void:
	_line = {"found": false}
	var tool := _tool(Vector3.ZERO)
	assert_bool(await tool.pick_plan(_BASE_E, _BASE_N, 5.0)).is_false()
	assert_bool(tool.is_active()).is_true()
	assert_bool(tool.dialog().visible).is_false()
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.pressed = true
	assert_bool(tool.handle_key(escape)).is_true()
	assert_bool(tool.is_active()).is_false()


func test_four_clicks_move_a_drawing_and_enter_after_two_shifts_it_only() -> void:
	Origin.shift_to(_SHIFT.x, _SHIFT.y, _SHIFT.z)
	var handles := _handles(Vector3(12300.0, 0.0, -8200.0))
	var dialog := DrawingMoveDialog.new()
	dialog.requester = _stub
	add_child(dialog)
	auto_free(dialog)
	var tool := DrawingMoveTool.new()
	handles.get_parent().add_child(tool)
	tool.setup(handles, dialog)
	var accepted: Array = []
	tool.move_accepted.connect(func(source_id: String, placement: Array) -> void: accepted.append([source_id, placement]))
	tool.begin("s-1")
	for offset: Vector2 in [Vector2.ZERO, Vector2(100, 0), Vector2(0, 100), Vector2(120, 100)]:
		assert_bool(tool.place_at(_CENTRE + offset)).is_true()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(tool.ghosts()[1].vertex_count()).is_equal(2)
	var params: Dictionary = _sent[0]["params"]
	assert_str(String(_sent[0]["method"])).is_equal("dxf.placement")
	assert_int((params["pairs"] as Array).size()).is_equal(2)
	var first: Array = params["pairs"][0]
	assert_float(absf(float(first[0]) - (_BASE_E + 12300.0))).is_less(_EXACT_M)
	assert_float(absf(float(first[1]) - (_BASE_N + 8200.0))).is_less(_EXACT_M)
	assert_float(float(first[2])).is_greater(float(first[0]))
	assert_bool(bool(params["keep_size"])).is_false()
	assert_str(dialog.text()).is_equal("Shift: 12.500 m\nTurn: 1.2500°\nScale: 1.500000")
	dialog.confirmed.emit()
	assert_array(accepted).is_equal([["s-1", [1.0, 0.1, 5.0, 6.0]]])
	assert_bool(tool.is_active()).is_false()
	assert_int(tool.ghosts()[0].vertex_count()).is_equal(0)
	dialog.hide()
	tool.begin("s-1")
	tool.place_at(_CENTRE)
	tool.place_at(_CENTRE + Vector2(10, 0))
	var enter := InputEventKey.new()
	enter.keycode = KEY_ENTER
	enter.pressed = true
	assert_bool(tool.handle_key(enter)).is_true()
	assert_int(((_sent[-1]["params"] as Dictionary)["pairs"] as Array).size()).is_equal(1)
	assert_bool(dialog.keep_size_check().visible).is_false()


## F417: the clicks reach the tool as pointer events; Backspace takes the last one back, one point alone opens nothing, and Esc ends it.
func test_the_picks_of_a_move_come_from_the_pointer_and_can_be_taken_back() -> void:
	var handles := _handles(Vector3.ZERO)
	var dialog := DrawingMoveDialog.new()
	dialog.requester = _stub
	add_child(dialog)
	auto_free(dialog)
	var tool := DrawingMoveTool.new()
	handles.get_parent().add_child(tool)
	tool.setup(handles, dialog)
	var ended := [0]
	tool.ended.connect(func() -> void: ended[0] += 1)
	var said: Array[String] = []
	var listen := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(listen)
	tool.begin("s-1")
	for button: MouseButton in [MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_LEFT]:
		var click := InputEventMouseButton.new()
		click.button_index = button
		click.pressed = true
		click.position = _CENTRE + Vector2(10.0 * tool.pick_count(), 0.0)
		(handles.get_parent() as SubViewport).push_input(click, true)
	assert_int(tool.pick_count()).is_equal(2)
	assert_int(tool.ghosts()[0].vertex_count()).is_equal(2)
	var press := func(code: Key) -> void:
		var key := InputEventKey.new()
		key.keycode = code
		key.pressed = true
		assert_bool(tool.handle_key(key)).is_true()
	press.call(KEY_BACKSPACE)
	assert_int(tool.pick_count()).is_equal(1)
	assert_int(tool.ghosts()[0].vertex_count()).is_equal(0)
	press.call(KEY_ENTER)
	assert_bool(dialog.visible).is_false()
	press.call(KEY_ESCAPE)
	EventBus.status_message.disconnect(listen)
	assert_array(said).is_equal([DrawingMoveTool.prompt(0), DrawingMoveTool.prompt(1), DrawingMoveTool.prompt(2), DrawingMoveTool.prompt(1), ""])
	assert_bool(tool.is_active()).is_false()
	assert_int(ended[0]).is_equal(1)
	assert_int(_sent.size()).is_equal(0)
