extends GdUnitTestSuite
## The held focus of the orbit camera and the fly-to of the camera manager (T-156 B1): the distance clamp of 80 to 400 m, the easing to the
## held point, the three ways following resumes (the F action, a station focus, a mode change), and the removed object's pin, which stands
## at its anchor for its time. No backend is involved.

const _POINT := Vector3(100.0, 5.0, -50.0)


func _in_tree(node: Node) -> Node:
	add_child(node)
	auto_free(node)
	return node


func test_a_held_focus_keeps_the_distance_between_eighty_and_four_hundred_metres() -> void:
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	# The default distance is 60 m, below the hold's minimum: the hold raises it to 80 m.
	rig.hold_at(_POINT)
	assert_float(rig.distance()).is_equal_approx(80.0, 0.001)
	# Zoomed out to 1 000 m, the hold brings it down to the maximum of 400 m.
	rig._zoom(1000.0 / 80.0)
	assert_float(rig.distance()).is_greater(400.0)
	rig.hold_at(_POINT)
	assert_float(rig.distance()).is_equal_approx(400.0, 0.001)


func test_the_held_focus_eases_to_the_held_point_and_stays_there() -> void:
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	rig.hold_at(_POINT)
	rig.update(10.0)
	assert_float(rig.focus_point().distance_to(_POINT)).is_less(0.01)
	assert_bool(rig.is_held()).is_true()


func test_following_resumes_on_the_follow_action_a_station_focus_or_a_mode_change() -> void:
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	var press := InputEventKey.new()
	press.keycode = KEY_F
	press.pressed = true
	rig.hold_at(_POINT)
	rig.handle_input(press)
	assert_bool(rig.is_held()).is_false()
	rig.hold_at(_POINT)
	rig.resume_follow()
	assert_bool(rig.is_held()).is_false()
	rig.hold_at(_POINT)
	rig.focus_station(0.0)
	assert_bool(rig.is_held()).is_false()
	rig.hold_at(_POINT)
	rig.activated()
	assert_bool(rig.is_held()).is_false()


func test_fly_to_switches_to_the_orbit_camera_and_holds_the_point() -> void:
	var manager: CameraManager = _in_tree(CameraManager.new())
	manager.set_mode(CameraManager.Mode.WAYSIDE)
	manager.fly_to(_POINT)
	assert_int(manager.mode()).is_equal(CameraManager.Mode.ORBIT)
	assert_bool(manager.is_held()).is_true()


func test_a_pin_stands_at_its_anchor_and_frees_after_its_time() -> void:
	var pin: ObjectPin = _in_tree(ObjectPin.new(Vector3(1.0, 2.0, 3.0), 5.0))
	assert_vector(pin.position).is_equal(Vector3(1.0, 2.0, 3.0))
	assert_float(pin.remaining_s()).is_equal_approx(5.0, 0.001)
	pin._process(3.0)
	assert_float(pin.remaining_s()).is_equal_approx(2.0, 0.001)
	assert_bool(pin.is_queued_for_deletion()).is_false()
	pin._process(3.0)
	assert_bool(pin.is_queued_for_deletion()).is_true()
