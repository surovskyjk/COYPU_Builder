extends GdUnitTestSuite
## T-207 A: the plan view keeps its focus after a layout change (F109): a floating panel or a dock moves the free part of the view, and
## a window resize moves its centre. The ground point the view was framed on stays at the free part's centre, at the same height of
## view (the scale is the same).

var _POINT := PackedFloat64Array([400.0, 0.0, -250.0])
const _SIZE_M := 900.0


class FakeShell extends Node:
	var offset := Vector2.ZERO

	func framing_offset_px() -> Vector2:
		return offset


func after_test() -> void:
	get_window().size = Vector2i(64, 64)


func _in_tree(node: Node) -> Node:
	add_child(node)
	auto_free(node)
	return node


func _screen_of_focus(plan: PlanViewMode) -> Vector2:
	plan.update(0.0)
	var camera := plan.camera()
	camera.make_current()
	return camera.unproject_position(Origin.local_of(_POINT))


func test_a_floating_panel_moves_the_focus_with_the_free_part_and_keeps_the_scale() -> void:
	get_window().size = Vector2i(1280, 800)
	await get_tree().process_frame
	var shell: FakeShell = _in_tree(FakeShell.new())
	shell.add_to_group(ViewClearance.SHELL_GROUP)
	var plan: PlanViewMode = _in_tree(PlanViewMode.new())
	plan.frame_point(_POINT, _SIZE_M)
	var view := Vector2(1280.0, 800.0)
	assert_float(_screen_of_focus(plan).x).is_equal_approx(view.x * 0.5, 1.0)
	shell.offset = Vector2(-320.0, 0.0)
	var screen := _screen_of_focus(plan)
	assert_float(screen.x).append_failure_message("after the panel: %s" % str(screen)).is_equal_approx(view.x * 0.5 - 320.0, 1.0)
	assert_float(screen.y).is_equal_approx(view.y * 0.5, 1.0)
	assert_float(plan.view_size()).is_equal_approx(_SIZE_M, 1e-9)


func test_a_window_resize_keeps_the_framed_point_at_the_centre_of_the_free_part() -> void:
	get_window().size = Vector2i(1280, 800)
	await get_tree().process_frame
	var shell: FakeShell = _in_tree(FakeShell.new())
	shell.add_to_group(ViewClearance.SHELL_GROUP)
	var plan: PlanViewMode = _in_tree(PlanViewMode.new())
	plan.frame_point(_POINT, _SIZE_M)
	_screen_of_focus(plan)
	get_window().size = Vector2i(1600, 900)
	await get_tree().process_frame
	var screen := _screen_of_focus(plan)
	assert_float(screen.x).is_equal_approx(800.0, 1.0)
	assert_float(screen.y).is_equal_approx(450.0, 1.0)
	assert_float(plan.view_size()).is_equal_approx(_SIZE_M, 1e-9)


func test_a_pan_then_a_layout_change_keeps_the_panned_station_framed_on_the_free_part() -> void:
	get_window().size = Vector2i(1280, 800)
	await get_tree().process_frame
	var shell: FakeShell = _in_tree(FakeShell.new())
	shell.add_to_group(ViewClearance.SHELL_GROUP)
	var plan: PlanViewMode = _in_tree(PlanViewMode.new())
	plan.frame_point(_POINT, _SIZE_M)
	plan.pan_by(Vector2(120.0, -60.0))
	var before := _screen_of_focus(plan)
	shell.offset = Vector2(200.0, 0.0)
	var after := _screen_of_focus(plan)
	assert_float(after.x - before.x).is_equal_approx(200.0, 1.0)
	assert_float(after.y - before.y).is_equal_approx(0.0, 1.0)


func test_nothing_moves_before_a_focus_was_framed() -> void:
	get_window().size = Vector2i(1280, 800)
	await get_tree().process_frame
	var shell: FakeShell = _in_tree(FakeShell.new())
	shell.add_to_group(ViewClearance.SHELL_GROUP)
	var plan: PlanViewMode = _in_tree(PlanViewMode.new())
	shell.offset = Vector2(-300.0, 0.0)
	plan.update(0.0)
	assert_vector(plan.centre()).is_equal_approx(Vector3.ZERO, Vector3(1e-9, 1e-9, 1e-9))
