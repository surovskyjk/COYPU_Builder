extends GdUnitTestSuite
## The measure tool's panel, its text and its editor (T-202, contract items 1, 4, 5 and 6): the values shown are the reply's, through
## Fmt with millimetres on lengths; results stay until Clear and copy as text; the Review tab holds the command, M starts it from the
## app's keys, Esc twice leaves; the pointer is read in the 3D and in the plan view.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"

var _copied: Array[String] = []
var _calls: Array = []


func before_test() -> void:
	_copied.clear()
	_calls.clear()
	Fmt.set_decimal_separator("")


func after_test() -> void:
	Fmt.set_decimal_separator("")
	Origin.clear_base_point()


func _reply(points: Array, segments: Array, length: float, area: Variant = null) -> Dictionary:
	return {"seq": 0, "superseded": false, "points": points, "segments": segments, "length": length, "horizontal_length": length,
		"area": area, "closed": area != null}


func _point(s: Variant, y: float, z: float, cant: float = 0.0) -> Dictionary:
	return {"e": 1.0, "n": 2.0, "h": 3.0, "snap_kind": "axis", "target": null, "key": "", "message": "", "design_id": "d1", "s": s,
		"y": y, "z": z, "cant_mm": cant, "outside": false}


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	var points: Array = []
	for given: Dictionary in params["points"]:
		points.append(_point(float(given["e"]), 0.0, 0.0))
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = _reply(points, [], 0.0)
	envelope.error = {}
	return envelope


func test_lengths_show_millimetres_and_stations_km_to_the_millimetre() -> void:
	assert_str(MeasureText.length(12.3456)).is_equal("12.346 m")
	assert_str(MeasureText.station(1234.5678)).is_equal("km 1.234568")
	assert_str(MeasureText.area(200.0)).is_equal("200.000 m²")
	assert_str(MeasureText.grade(0.0125)).is_equal("12.50 ‰")
	assert_str(MeasureText.grade(null)).is_equal("–")
	assert_str(MeasureText.length(-0.0004)).is_equal("0.000 m")
	assert_str(MeasureText.length(-0.0006)).is_equal("-0.001 m")
	Fmt.set_decimal_separator(",")
	assert_str(MeasureText.length(3.0)).is_equal("3,000 m")


func test_a_point_on_a_design_reads_its_station_offset_height_and_cant() -> void:
	var text := MeasureText.point_on_design(_point(1500.25, -3.0, 0.0, 150.0))
	assert_str(text).is_equal("km 1.500250, offset -3.000 m, 0.000 m above the top of rail, cant 150 mm")
	assert_str(MeasureText.point_on_design(_point(null, 0.0, 0.0))).is_empty()
	assert_str(MeasureText.title(MeasureText.OFFSET, _reply([_point(10.0, -3.0, 0.0)], [], 0.0))).is_equal("Offset -3.000 m")


func test_a_distance_result_reads_the_backends_length_and_segment() -> void:
	var reply := _reply([_point(10.0, 0.0, 0.0), _point(20.0, 1.0, 0.0)],
		[{"length": 10.05, "horizontal": 10.0, "vertical": 1.0, "grade": 0.1}], 10.05)
	assert_str(MeasureText.title(MeasureText.DISTANCE, reply)).is_equal("Distance 10.050 m")
	var lines := MeasureText.result_lines(MeasureText.DISTANCE, reply, {"d1": "Main line"})
	assert_str(lines[0]).is_equal("Horizontal 10.000 m, rise 1.000 m, grade 100.00 ‰")
	assert_str(lines[1]).starts_with("Point 1 on Main line: km 0.010000")


func test_an_area_result_reads_its_area_and_perimeter() -> void:
	var reply := _reply([_point(null, 0.0, 0.0), _point(null, 0.0, 0.0), _point(null, 0.0, 0.0), _point(null, 0.0, 0.0)], [], 60.0, 200.0)
	assert_str(MeasureText.title(MeasureText.AREA, reply)).is_equal("Area 200.000 m²")
	assert_str(MeasureText.copy_text(MeasureText.AREA, reply)).is_equal("Area 200.000 m²\n4 corners\nPerimeter 60.000 m")


func test_the_running_value_says_how_the_point_snapped_and_why_a_height_was_kept() -> void:
	var last := _point(100.0, 0.0, 0.0)
	last["key"] = "measure.ground_not_available"
	last["message"] = "No terrain covers the point."
	var reply := _reply([_point(90.0, 0.0, 0.0), last], [{"length": 10.0, "horizontal": 10.0, "vertical": 0.0, "grade": 0.0}], 25.0)
	assert_str(MeasureText.running_title(MeasureText.PATH, reply)).is_equal("Path · track axis")
	var lines := MeasureText.running_lines(MeasureText.PATH, reply)
	assert_str(lines[0]).is_equal("Length 25.000 m")
	assert_str(lines[1]).is_equal("Last side 10.000 m, 0.00 ‰")
	assert_array(Array(lines)).contains(["No terrain covers the point: the pointer's height is kept."])


func test_the_panel_writes_its_settings_into_the_tool() -> void:
	var panel: MeasurePanel = auto_free(MeasurePanel.new())
	add_child(panel)
	var tool := MeasureTool.new(Callable(self, "_fake"))
	panel.bind(tool)
	var changes := [0]
	panel.settings_changed.connect(func() -> void: changes[0] += 1)
	panel.check(&"axis").button_pressed = true
	panel.check(&"track").button_pressed = false
	panel.height_button().select(1)
	panel.height_button().item_selected.emit(1)
	panel.step_field().value_edited.emit(5.0)
	assert_bool(tool.snap_axis).is_true()
	assert_bool(tool.snap_track).is_false()
	assert_str(tool.height_ref).is_equal("top_of_rail")
	assert_float(tool.station_step).is_equal(5.0)
	assert_int(changes[0]).is_equal(4)


func test_offset_chooses_the_selected_design_and_the_panel_shows_the_picker_only_then() -> void:
	var panel: MeasurePanel = auto_free(MeasurePanel.new())
	add_child(panel)
	var tool := MeasureTool.new(Callable(self, "_fake"))
	panel.bind(tool)
	panel.set_designs([{"id": "a", "name": "Main"}, {"id": "b", "name": "Branch"}], "b")
	assert_str(tool.design_id).is_equal("b")
	tool.begin(MeasureText.OFFSET)
	panel.sync_from_tool()
	assert_bool(panel.find_child("DesignRow", true, false).visible).is_true()
	panel.design_button().item_selected.emit(0)
	assert_str(tool.design_id).is_equal("a")
	tool.set_mode(MeasureText.PATH)
	panel.sync_from_tool()
	assert_bool(panel.find_child("DesignRow", true, false).visible).is_false()


func test_results_stay_until_cleared_and_copy_as_text() -> void:
	var panel: MeasurePanel = auto_free(MeasurePanel.new())
	add_child(panel)
	panel.set_copy_seam(func(text: String) -> void: _copied.append(text))
	var first := _reply([_point(null, 0.0, 0.0), _point(null, 0.0, 0.0)],
		[{"length": 5.0, "horizontal": 5.0, "vertical": 0.0, "grade": 0.0}], 5.0)
	var second := _reply([_point(null, 0.0, 0.0), _point(null, 0.0, 0.0), _point(null, 0.0, 0.0)], [], 30.0, 12.5)
	panel.add_result(MeasureText.DISTANCE, first)
	panel.add_result(MeasureText.AREA, second)
	assert_int(panel.result_count()).is_equal(2)
	panel.copy_result(0)
	panel.copy_all()
	assert_str(_copied[0]).is_equal(MeasureText.copy_text(MeasureText.DISTANCE, first))
	assert_str(_copied[0]).starts_with("Distance 5.000 m")
	assert_str(_copied[1]).is_equal(_copied[0] + "\n\n" + MeasureText.copy_text(MeasureText.AREA, second))
	var cleared := [0]
	panel.clear_requested.connect(func() -> void: cleared[0] += 1)
	(panel.find_child("Clear", true, false) as Button).pressed.emit()
	assert_int(cleared[0]).is_equal(1)
	panel.clear_results()
	assert_int(panel.result_count()).is_equal(0)
	assert_str(panel.all_text()).is_empty()


func test_the_review_tab_holds_measure_and_m_invokes_it() -> void:
	var host := Control.new()
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	var ribbon := shell.ribbon()
	assert_str(String(ribbon.tab_of(Ribbon.CMD_MEASURE))).is_equal(String(Ribbon.TAB_REVIEW))
	assert_object(ribbon.button(Ribbon.CMD_MEASURE).icon).is_not_null()
	ribbon.set_project_open(true)
	var key := InputEventKey.new()
	key.keycode = KEY_M
	key.pressed = true
	assert_str(String(ribbon.command_for_key(key))).is_equal(String(Ribbon.CMD_MEASURE))
	var received: Array[StringName] = []
	ribbon.command_invoked.connect(func(id: StringName) -> void: received.append(id))
	assert_bool(shell.call("_ribbon_key", key)).is_true()
	assert_array(received).is_equal([Ribbon.CMD_MEASURE])


func _editor(viewport: SubViewport) -> MeasureEditor:
	var editor: MeasureEditor = auto_free(MeasureEditor.new())
	add_child(editor)
	editor.setup(null, viewport, null)
	editor.set_request_override(Callable(self, "_fake"))
	return editor


func _viewport(camera: Camera3D) -> SubViewport:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(800, 600)
	viewport.add_child(camera)
	add_child(viewport)
	camera.current = true
	return viewport


func _key(code: Key) -> InputEventKey:
	var key := InputEventKey.new()
	key.keycode = code
	key.pressed = true
	return key


func test_the_command_toggles_the_tool_and_esc_twice_leaves_it() -> void:
	var camera := Camera3D.new()
	var viewport := _viewport(camera)
	camera.position = Vector3(0.0, 50.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	var editor := _editor(viewport)
	editor.on_command(Ribbon.CMD_MEASURE)
	assert_bool(editor.is_active()).is_true()
	assert_bool(editor.panel().visible).is_true()
	editor.tool().set_mode(MeasureText.PATH)
	editor.handle_world_event(_click(Vector2(400.0, 300.0)))
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(editor.tool().point_count()).is_equal(1)
	assert_bool(editor.handle_key(_key(KEY_ESCAPE))).is_true()
	assert_int(editor.tool().point_count()).is_equal(0)
	assert_bool(editor.is_active()).is_true()
	editor.handle_key(_key(KEY_ESCAPE))
	assert_bool(editor.is_active()).is_false()
	assert_bool(editor.ghost().visible).is_false()
	assert_bool(editor.handle_key(_key(KEY_ESCAPE))).is_false()
	editor.on_command(Ribbon.CMD_MEASURE)
	editor.on_command(Ribbon.CMD_MEASURE)
	assert_bool(editor.is_active()).is_false()


func _click(at: Vector2, double := false) -> InputEventMouseButton:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.double_click = double
	return press


## The plan view is the same view seen by an orthographic camera straight down: the pointer reads where it is, the camera's
## size giving the metres a pixel spans.
func test_the_pointer_is_read_in_the_plan_view_and_in_the_3d_view() -> void:
	Origin.set_base_point(-740000.0, -1040000.0, 200.0)
	var plan := Camera3D.new()
	plan.projection = Camera3D.PROJECTION_ORTHOGONAL
	plan.size = 60.0
	var viewport := _viewport(plan)
	plan.position = Vector3(10.0, 100.0, -20.0)
	plan.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	var editor := _editor(viewport)
	editor.set_pick_height(2.0)
	var centre := editor.pointer_hit(Vector2(400.0, 300.0))
	assert_float(centre[0]).is_equal_approx(-740000.0 + 10.0, 1e-4)
	assert_float(centre[1]).is_equal_approx(-1040000.0 + 20.0, 1e-4)
	assert_float(centre[2]).is_equal_approx(202.0, 1e-4)
	# 60 m over 600 px: 100 px to the right is 10 m east.
	var right := editor.pointer_hit(Vector2(500.0, 300.0))
	assert_float(right[0] - centre[0]).is_equal_approx(10.0, 1e-4)
	assert_float(MeasureGhost.metres_per_pixel(plan, Vector3.ZERO)).is_equal_approx(0.1, 1e-9)
	plan.projection = Camera3D.PROJECTION_PERSPECTIVE
	plan.rotation_degrees = Vector3(-60.0, 0.0, 0.0)
	var in_3d := editor.pointer_hit(Vector2(400.0, 300.0))
	var expected_north := -1040000.0 + 20.0 + 98.0 / tan(deg_to_rad(60.0))
	assert_float(in_3d[1]).is_equal_approx(expected_north, 1e-3)


func test_the_ghost_draws_the_points_closed_for_an_area() -> void:
	Origin.set_base_point(1000.0, 2000.0, 100.0)
	var ghost: MeasureGhost = auto_free(MeasureGhost.new())
	add_child(ghost)
	var points: Array[PackedFloat64Array] = [PackedFloat64Array([1000.0, 2000.0, 100.0]), PackedFloat64Array([1010.0, 2000.0, 100.0]),
		PackedFloat64Array([1010.0, 2020.0, 101.0])]
	ghost.show_points(points, true)
	assert_bool(ghost.is_closed()).is_true()
	assert_array(ghost.drawn_points()).is_equal([Vector3(0.0, 0.0, 0.0), Vector3(10.0, 0.0, 0.0), Vector3(10.0, 1.0, -20.0)])
	ghost.show_points(points.slice(0, 2), true)
	assert_bool(ghost.is_closed()).is_false()
	ghost.hide_ghost()
	assert_bool(ghost.visible).is_false()


func test_typed_keys_reach_the_tool_and_a_text_field_keeps_them() -> void:
	var camera := Camera3D.new()
	var viewport := _viewport(camera)
	camera.position = Vector3(0.0, 50.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	var editor := _editor(viewport)
	editor.start(MeasureText.PATH)
	editor.handle_world_event(_click(Vector2(400.0, 300.0)))
	await get_tree().process_frame
	await get_tree().process_frame
	var five := _key(KEY_5)
	five.unicode = 53
	assert_bool(editor.handle_key(five)).is_true()
	assert_str(editor.tool().typed_text(MeasureTool.LENGTH_FIELD)).is_equal("5")
	assert_bool(editor.handle_key(_key(KEY_TAB))).is_true()
	assert_str(String(editor.tool().typed_field())).is_equal(String(MeasureTool.ANGLE_FIELD))
	assert_str(MeasureEditor.typed_character(_key(KEY_KP_7))).is_equal("7")
	assert_str(MeasureEditor.typed_character(_key(KEY_A))).is_empty()


## In Sandbox the panels and the ribbon float over the view: the measure panel goes beside and under them, never over them.
func test_the_panel_keeps_clear_of_the_panels_floating_over_the_view() -> void:
	var view := Vector2(1280.0, 690.0)
	var box := Vector2(280.0, 290.0)
	assert_vector(MeasurePanel.free_corner(view, box, [])).is_equal(Vector2(12.0, 12.0))
	var layers := Rect2(12.0, 64.0, 260.0, 620.0)
	var ribbon := Rect2(358.0, 12.0, 564.0, 40.0)
	var inspector := Rect2(1008.0, 64.0, 260.0, 620.0)
	var at := MeasurePanel.free_corner(view, box, [layers, ribbon, inspector])
	assert_vector(at).is_equal(Vector2(284.0, 64.0))
	var placed := Rect2(at, box)
	for rect: Rect2 in [layers, ribbon, inspector]:
		assert_bool(rect.intersects(placed)).is_false()


## The view's input comes before the GUI's: a click on the panel is the panel's, and adds no point.
func test_a_click_on_the_panel_is_the_panels_and_adds_no_point() -> void:
	var camera := Camera3D.new()
	var viewport := _viewport(camera)
	camera.position = Vector3(0.0, 50.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	var editor := _editor(viewport)
	editor.start(MeasureText.PATH)
	await get_tree().process_frame
	var on_panel := editor.panel().get_global_rect().get_center()
	assert_bool(editor.over_own_controls(on_panel)).is_true()
	assert_bool(editor.handle_world_event(_click(on_panel))).is_false()
	await get_tree().process_frame
	assert_int(_calls.size()).is_equal(0)
	assert_int(editor.tool().point_count()).is_equal(0)
	assert_bool(editor.handle_world_event(_click(Vector2(700.0, 500.0)))).is_true()


## The running value's card trails the pointer and may lie under it: a click there still adds the point.
func test_a_click_under_the_running_value_s_card_still_adds_the_point() -> void:
	var camera := Camera3D.new()
	var viewport := _viewport(camera)
	camera.position = Vector3(0.0, 50.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	var editor := _editor(viewport)
	editor.start(MeasureText.PATH)
	editor.card().show_lines("Path", PackedStringArray(["Length 1.000 m"]))
	editor.card().follow(Vector2(600.0, 400.0), Vector2(viewport.size))
	await get_tree().process_frame
	var on_card := editor.card().get_global_rect().get_center()
	assert_bool(editor.panel().get_global_rect().has_point(on_card)).is_false()
	assert_int(editor.card().mouse_filter).is_equal(Control.MOUSE_FILTER_IGNORE)
	assert_bool(editor.over_own_controls(on_card)).is_false()
	assert_bool(editor.handle_world_event(_click(on_card))).is_true()
	await get_tree().process_frame
	assert_int(_calls.size()).is_greater(0)


## The running value's card keeps clear of a panel floating over the view: beside the Inspector it goes left of the pointer. The card's
## placement is the one every tool uses (T-199 item 19), so Measure has no placement of its own.
func test_the_running_value_s_card_moves_off_a_floating_panel() -> void:
	var area := Rect2(Vector2.ZERO, Vector2(1280.0, 720.0))
	var box := Vector2(260.0, 120.0)
	var inspector := Rect2(1008.0, 64.0, 260.0, 620.0)
	var pointer := Vector2(800.0, 300.0)
	var spot := PlacementCard.spot(pointer, box, area, [inspector] as Array[Rect2])
	assert_vector(spot).is_equal(Vector2(pointer.x - PlacementCard.OFFSET_PX.x - box.x, pointer.y + PlacementCard.OFFSET_PX.y))
	assert_bool(Rect2(spot, box).intersects(inspector)).is_false()
	assert_bool(Rect2(spot, box).has_point(pointer)).is_false()
	var free := Vector2(300.0, 300.0)
	assert_vector(PlacementCard.spot(free, box, area, [inspector] as Array[Rect2])).is_equal(free + PlacementCard.OFFSET_PX)
