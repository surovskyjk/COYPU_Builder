extends GdUnitTestSuite
## The held focus of the orbit camera and the fly-to of the camera manager (T-156 B1): the distance clamp of 80 to 400 m, the easing to the
## held point, the three ways following resumes (the F action, a station focus, a mode change), and the removed object's pin, which stands
## at its anchor for its time. No backend is involved.

var _POINT := PackedFloat64Array([100.0, 5.0, -50.0])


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
	assert_float(Origin.length64(Origin.diff64(rig.focus_point64(), _POINT))).is_less(0.01)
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
	var pin: ObjectPin = _in_tree(ObjectPin.new(PackedFloat64Array([1.0, 2.0, 3.0]), 5.0))
	assert_vector(pin.position).is_equal(Vector3(1.0, 2.0, 3.0))
	assert_float(pin.remaining_s()).is_equal_approx(5.0, 0.001)
	pin._process(3.0)
	assert_float(pin.remaining_s()).is_equal_approx(2.0, 0.001)
	assert_bool(pin.is_queued_for_deletion()).is_false()
	pin._process(3.0)
	assert_bool(pin.is_queued_for_deletion()).is_true()


## A straight alignment of `station_end` metres named `alignment_id`, as the backend's table gives it.
func _straight_table(alignment_id: String, station_end: float) -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": alignment_id, "row_count": 2, "station_start": 0.0, "station_end": station_end}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, station_end]),
		"position": PackedVector3Array([Vector3.ZERO, Vector3(0.0, 0.0, -station_end)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]),
		"roll": PackedFloat32Array([0.0, 0.0]),
		"pitch": PackedFloat32Array([0.0, 0.0]),
		"cant_mm": PackedFloat32Array([0.0, 0.0]),
		"curvature": PackedFloat32Array([0.0, 0.0]),
		"gradient": PackedFloat32Array([0.0, 0.0]),
		"elevation": PackedFloat32Array([0.0, 0.0]),
	}
	return AlignmentTable.from_envelope(envelope)


## T-199 item 21: a Go to made while a corridor rebuild runs keeps its framing when the rebuild binds. The rebuild binds the alignment
## already focused, so the focus the user chose stays.
func test_a_go_to_made_during_a_rebuild_keeps_its_framing_after_the_rebuild_binds() -> void:
	var table := _straight_table("unit-test-rebuild", 1000.0)
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	rig.bind_corridor(null, table)
	rig.hold_at(_POINT)
	rig.bind_corridor(null, table)
	rig.update(10.0)
	assert_bool(rig.is_held()).is_true()
	assert_float(Origin.length64(Origin.diff64(rig.focus_point64(), _POINT))).is_less(0.01)


## A bind of another alignment still starts at that alignment's start: only a rebuild of the focused one keeps the focus.
func test_a_bind_of_another_alignment_still_starts_at_its_start() -> void:
	var first := _straight_table("unit-test-first", 1000.0)
	var second := _straight_table("unit-test-second", 1000.0)
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	rig.bind_corridor(null, first)
	rig.hold_at(_POINT)
	rig.bind_corridor(null, second)
	rig.update(10.0)
	assert_bool(rig.is_held()).is_false()
	assert_vector(rig.focus_point()).is_equal_approx(second.position_at(second.station_start()), Vector3.ONE * 0.01)


## A project open or new project resets the focus even for an alignment with the same id (T-199 item 21, decision): the project's epoch
## changed, so the bind is not a rebuild of this project's track.
func test_a_project_change_resets_the_focus_even_for_the_same_alignment_id() -> void:
	var table := _straight_table("unit-test-project", 1000.0)
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	rig.bind_corridor(null, table)
	rig.hold_at(_POINT)
	var epoch: int = Session.project_epoch()
	Session.set("_epoch", epoch + 1)
	rig.bind_corridor(null, _straight_table("unit-test-project", 1000.0))
	Session.set("_epoch", epoch)
	rig.update(10.0)
	assert_bool(rig.is_held()).is_false()
	assert_vector(rig.focus_point()).is_equal_approx(table.position_at(table.station_start()), Vector3.ONE * 0.01)
