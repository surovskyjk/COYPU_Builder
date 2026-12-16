extends GdUnitTestSuite
## A fly-to with a screen offset (T-156 B2): the held focus moves so the target lands that many pixels right of the view's centre, at the
## same height, at both window sizes the report is checked at. A hold without an offset keeps the B1 behaviour exactly.

var _POINT := PackedFloat64Array([100.0, 5.0, -50.0])
const _SIZES := [Vector2i(1280, 720), Vector2i(1600, 900)]


func after_test() -> void:
	get_window().size = Vector2i(64, 64)


func _in_tree(node: Node) -> Node:
	add_child(node)
	auto_free(node)
	return node


func _settled_rig(offset_px: Vector2) -> OrbitCamera:
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	rig.hold_at(_POINT, offset_px)
	rig.update(10.0)
	return rig


func test_an_offset_puts_the_target_that_many_pixels_right_of_the_centre_at_both_sizes() -> void:
	for size: Vector2i in _SIZES:
		get_window().size = size
		await get_tree().process_frame
		var rig := _settled_rig(Vector2(200.0, 0.0))
		var camera := rig.get("_camera") as Camera3D
		camera.make_current()
		await get_tree().process_frame
		var screen := camera.unproject_position(Origin.local_of(_POINT))
		var centre := Vector2(size) * 0.5
		assert_float(screen.x).append_failure_message("%s: x %.1f" % [str(size), screen.x]).is_equal_approx(centre.x + 200.0, 1.0)
		assert_float(screen.y).append_failure_message("%s: y %.1f" % [str(size), screen.y]).is_equal_approx(centre.y, 1.0)


func test_a_negative_offset_puts_the_target_left_of_the_centre() -> void:
	get_window().size = Vector2i(1280, 720)
	await get_tree().process_frame
	var rig := _settled_rig(Vector2(-150.0, 0.0))
	var camera := rig.get("_camera") as Camera3D
	camera.make_current()
	await get_tree().process_frame
	assert_float(camera.unproject_position(Origin.local_of(_POINT)).x).is_equal_approx(640.0 - 150.0, 1.0)


## T-199 item 1: a vertical offset moves the target down the view (the focus moves up), so a target can be framed above or below the centre.
func test_a_vertical_offset_puts_the_target_below_the_centre_by_that_many_pixels() -> void:
	get_window().size = Vector2i(1280, 720)
	await get_tree().process_frame
	var rig := _settled_rig(Vector2(0.0, 120.0))
	var camera := rig.get("_camera") as Camera3D
	camera.make_current()
	await get_tree().process_frame
	var screen := camera.unproject_position(Origin.local_of(_POINT))
	assert_float(screen.x).is_equal_approx(640.0, 1.0)
	assert_float(screen.y).is_equal_approx(360.0 + 120.0, 1.0)


func test_no_offset_holds_the_point_at_the_centre_as_before() -> void:
	get_window().size = Vector2i(1280, 720)
	await get_tree().process_frame
	var rig := _settled_rig(Vector2.ZERO)
	var camera := rig.get("_camera") as Camera3D
	camera.make_current()
	await get_tree().process_frame
	var screen := camera.unproject_position(Origin.local_of(_POINT))
	assert_float(screen.x).is_equal_approx(640.0, 1.0)
	assert_float(screen.y).is_equal_approx(360.0, 1.0)
	assert_float(Origin.length64(Origin.diff64(rig.focus_point64(), _POINT))).is_less(0.01)


func test_the_fly_to_passes_its_offset_to_the_orbit_camera() -> void:
	var manager: CameraManager = _in_tree(CameraManager.new())
	manager.set_mode(CameraManager.Mode.WAYSIDE)
	manager.fly_to(_POINT, Vector2(80.0, 0.0))
	assert_int(manager.mode()).is_equal(CameraManager.Mode.ORBIT)
	assert_bool(manager.is_held()).is_true()
	# The held focus is the point moved across the view: 80 px at 80 m is about 13.6 m, to the left of the point's own position.
	assert_float(Origin.length64(Origin.diff64(manager.focus_point64(), _POINT))).is_greater(1.0)
