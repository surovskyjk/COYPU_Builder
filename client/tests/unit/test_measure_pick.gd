extends GdUnitTestSuite
## The measure tool's 3D pick (T-233, Part B): a pointer hit on the drawing plane is a render-space point, and the request needs the
## base-relative point, so the hit is taken as render and the render origin O is added back. The check aims at a known base point and
## asks the measure editor's own pick for it, at O = 0 and after a shift of a few kilometres: the base point must come back within 1 mm
## in both. A pick that does not add O back (the mutant "measure pick without render_to_base") returns the point |O| away and fails the
## shifted case.

var _TARGET := PackedFloat64Array([1200.0, 8.0, -900.0])  # base-relative Godot point: x = E - E0, y = H - H0, z = -(N - N0)
const _SHIFT := Vector3(3000.0, 0.0, -2000.0)
const _TOL_M := 0.001

var _viewport: SubViewport
var _camera: Camera3D
var _editor: MeasureEditor


func before_test() -> void:
	_viewport = auto_free(SubViewport.new())
	_viewport.size = Vector2i(800, 600)
	add_child(_viewport)
	_camera = Camera3D.new()
	_viewport.add_child(_camera)
	_editor = auto_free(MeasureEditor.new())
	add_child(_editor)
	_editor.setup(null, _viewport, null)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


func test_a_pick_at_zero_origin_is_the_base_point_it_was_aimed_at() -> void:
	await _assert_pick_returns_the_target()


func test_a_pick_after_a_shift_of_a_few_kilometres_is_the_same_base_point() -> void:
	Origin.shift_to(_SHIFT.x, _SHIFT.y, _SHIFT.z)
	assert_float(Origin.length64(Origin.render_origin())).is_greater(1000.0)
	await _assert_pick_returns_the_target()


func _assert_pick_returns_the_target() -> void:
	var render := Origin.local_of(_TARGET)
	_editor.set_pick_height(_TARGET[1])
	_camera.global_position = render + Vector3(0.0, 40.0, 60.0)
	_camera.look_at(render, Vector3.UP)
	_camera.current = true
	await get_tree().process_frame
	var screen := _camera.unproject_position(render)
	var hit := _editor.pointer_hit(screen)
	assert_int(hit.size()).is_equal(3)
	var base := Origin.to_base64(hit[0], hit[1], hit[2])
	for axis in 3:
		assert_float(base[axis]).append_failure_message("axis %d of the pick: %s" % [axis, str(base)]).is_equal_approx(_TARGET[axis], _TOL_M)
