extends GdUnitTestSuite
## The 3D picks of the object library and of the systems editor (T-233, Part B) after a shift of the render origin: each pointer hit is a
## render-space point on a plane whose height is base-relative, and must come back as the base point that was aimed at, within 1 mm, at
## O = 0 and after a shift of a few kilometres with a vertical component. The same check for the measure tool is in test_measure_pick.gd,
## and the draw tool's plane in test_draw_design_tool.gd.

var _TARGET := PackedFloat64Array([1200.0, 8.0, -900.0])  # base-relative Godot point: x = E - E0, y = H - H0, z = -(N - N0)
const _SHIFT := Vector3(3000.0, 500.0, -2000.0)
const _TOL_M := 0.001

var _viewport: SubViewport
var _camera: Camera3D
var _library: LibraryEditor
var _systems: SystemsEditor


func before_test() -> void:
	_viewport = auto_free(SubViewport.new())
	_viewport.size = Vector2i(800, 600)
	add_child(_viewport)
	_camera = Camera3D.new()
	_viewport.add_child(_camera)
	_library = auto_free(LibraryEditor.new())
	add_child(_library)
	_library.setup(null, _viewport, null)
	_systems = auto_free(SystemsEditor.new())
	add_child(_systems)
	_systems.setup(null, _viewport, null, _library)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


func test_a_library_pick_at_zero_origin_is_the_base_point_it_was_aimed_at() -> void:
	_library.set_pick_height(_TARGET[1])
	await _assert_pick_returns_the_target(_library.pointer_hit)


func test_a_library_pick_after_a_shift_is_the_same_base_point() -> void:
	Origin.shift_to(_SHIFT.x, _SHIFT.y, _SHIFT.z)
	assert_float(Origin.length64(Origin.render_origin())).is_greater(1000.0)
	_library.set_pick_height(_TARGET[1])
	await _assert_pick_returns_the_target(_library.pointer_hit)


func test_a_systems_pick_at_zero_origin_is_the_base_point_it_was_aimed_at() -> void:
	_systems.set_pick_height(_TARGET[1])
	await _assert_pick_returns_the_target(_systems.pointer_hit)


func test_a_systems_pick_after_a_shift_is_the_same_base_point() -> void:
	Origin.shift_to(_SHIFT.x, _SHIFT.y, _SHIFT.z)
	assert_float(Origin.length64(Origin.render_origin())).is_greater(1000.0)
	_systems.set_pick_height(_TARGET[1])
	await _assert_pick_returns_the_target(_systems.pointer_hit)


func _assert_pick_returns_the_target(pick: Callable) -> void:
	var render := Origin.local_of(_TARGET)
	_camera.global_position = render + Vector3(0.0, 40.0, 60.0)
	_camera.look_at(render, Vector3.UP)
	_camera.current = true
	await get_tree().process_frame
	var screen := _camera.unproject_position(render)
	var hit: PackedFloat64Array = pick.call(screen)
	assert_int(hit.size()).is_equal(3)
	if hit.size() != 3:
		return
	var base := Origin.to_base64(hit[0], hit[1], hit[2])
	for axis in 3:
		assert_float(base[axis]).append_failure_message("axis %d of the pick: %s" % [axis, str(base)]).is_equal_approx(_TARGET[axis], _TOL_M)
