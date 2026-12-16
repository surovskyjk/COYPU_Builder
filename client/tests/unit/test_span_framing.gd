extends GdUnitTestSuite
## T-207 A: the Compare dialog's Go to frames a changed span beside the open panels (F119). The span's two ends are inside the free part of
## the view, and the span fills at least half of it; a span fly-to that only centred the span's middle fails the fill.

const _SIZES := [Vector2i(1280, 800), Vector2i(1600, 900)]
var _FIRST := PackedFloat64Array([-120.0, 0.0, 0.0])
var _LAST := PackedFloat64Array([120.0, 0.0, 0.0])


func after_test() -> void:
	get_window().size = Vector2i(64, 64)


func _in_tree(node: Node) -> Node:
	add_child(node)
	auto_free(node)
	return node


## A rig looking along north (yaw 0), so the span runs across the view from left to right.
func _level_rig() -> OrbitCamera:
	var rig: OrbitCamera = _in_tree(OrbitCamera.new())
	rig.set_view(0.0, 0.35, 60.0)
	return rig


func _settled(rig: OrbitCamera, offset_px: Vector2, free: Vector2, view: Vector2) -> Camera3D:
	rig.hold_span(_FIRST, _LAST, offset_px, free, view)
	rig.update(10.0)
	var camera := rig.get("_camera") as Camera3D
	camera.make_current()
	await get_tree().process_frame
	return camera


func test_the_span_ends_are_inside_the_view_and_the_span_fills_half_of_its_width_at_both_sizes() -> void:
	for size: Vector2i in _SIZES:
		get_window().size = size
		await get_tree().process_frame
		var rig := _level_rig()
		var view := Vector2(size)
		var camera := await _settled(rig, Vector2.ZERO, view, view)
		var a := camera.unproject_position(Origin.local_of(_FIRST))
		var b := camera.unproject_position(Origin.local_of(_LAST))
		assert_bool(Rect2(Vector2.ZERO, view).has_point(a)).append_failure_message("%s: first end %s" % [str(size), str(a)]).is_true()
		assert_bool(Rect2(Vector2.ZERO, view).has_point(b)).append_failure_message("%s: last end %s" % [str(size), str(b)]).is_true()
		assert_float(absf(b.x - a.x)).append_failure_message("%s: span %.1f px" % [str(size), absf(b.x - a.x)]).is_greater_equal(view.x * 0.5)


func test_beside_a_panel_the_span_fits_the_free_part_and_its_middle_lands_in_its_centre() -> void:
	get_window().size = Vector2i(1280, 800)
	await get_tree().process_frame
	var rig := _level_rig()
	var view := Vector2(1280.0, 800.0)
	var free := Rect2(Vector2.ZERO, Vector2(640.0, 800.0))
	var offset := free.get_center() - view * 0.5
	var camera := await _settled(rig, offset, free.size, view)
	var a := camera.unproject_position(Origin.local_of(_FIRST))
	var b := camera.unproject_position(Origin.local_of(_LAST))
	assert_bool(free.has_point(a)).append_failure_message("first end %s outside the free part" % str(a)).is_true()
	assert_bool(free.has_point(b)).append_failure_message("last end %s outside the free part" % str(b)).is_true()
	assert_float(absf(b.x - a.x)).is_greater_equal(free.size.x * 0.5)
	assert_float((a.x + b.x) * 0.5).is_equal_approx(free.get_center().x, 1.0)


func test_a_zero_length_span_takes_the_nearest_distance_and_no_free_part_keeps_the_distance() -> void:
	var rig := _level_rig()
	rig.hold_span(_FIRST, _FIRST, Vector2.ZERO, Vector2(640.0, 800.0), Vector2(1280.0, 800.0))
	assert_float(rig.distance()).is_equal_approx(OrbitCamera.MIN_DISTANCE_M, 1e-6)
	var other := _level_rig()
	other.hold_span(_FIRST, _LAST, Vector2.ZERO, Vector2.ZERO, Vector2(1280.0, 800.0))
	assert_float(other.distance()).is_equal_approx(OrbitCamera.DEFAULT_DISTANCE_M, 1e-6)
