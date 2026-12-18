extends GdUnitTestSuite
## A review topic's camera between the view and the world (T-230, contract 2, acceptance criteria 1 and 7): the 20 cameras of
## `shared/golden/bcf_camera.json` both ways in float64 with the render origin shifted by kilometres, the round trip through a
## [Camera3D], a camera 15 km out, and Go to viewpoint: a perspective camera through the orbit rig, an orthogonal one through the plan
## view.

const POSITION_TOLERANCE_M := 1e-6
const DIRECTION_TOLERANCE := 1e-9
## The render origin of the golden comparisons: a few kilometres from the base point, so a conversion that forgets it is off by kilometres.
const SHIFTED_ORIGIN := [3000.0, -20.0, -4000.0]
## A camera about 15 km from the base point (base-relative, Godot axes). Its z is 0.47 mm off in float32, so a conversion that narrows the
## base-relative position before the origin is subtracted misses it.
const FAR_GODOT := [9000.7, 35.25, -12000.73]
const FAR_FLOAT32_ERROR_M := 4.6e-4
## What a camera drawn beside the render origin keeps through a [Camera3D] (float32 render coordinates of a metre or so).
const NEAR_ORIGIN_TOLERANCE_M := 1e-5
const ANGLE_TOLERANCE_DEG := 0.01

var _golden: Dictionary
var _saved_base: Array = []
var _had_base := false


func before() -> void:
	_golden = GoldenLoader.load_golden("bcf_camera")


func before_test() -> void:
	_had_base = Origin.has_base_point()
	_saved_base = [Origin._base_easting, Origin._base_northing, Origin._base_height]
	var base: Dictionary = _golden["base_point"]
	Origin.set_base_point(float(base["easting"]), float(base["northing"]), float(base["height"]))


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	if _had_base:
		Origin.set_base_point(_saved_base[0], _saved_base[1], _saved_base[2])
	else:
		Origin.clear_base_point()


static func _f64(values: Array) -> PackedFloat64Array:
	return PackedFloat64Array([float(values[0]), float(values[1]), float(values[2])])


static func _distance(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	return sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


static func _world_of(camera: Dictionary) -> Dictionary:
	var world: Dictionary = camera["world"]
	return ReviewCamera.from_wire({
		"kind": camera["kind"], "position": world["position"], "direction": world["direction"], "up": world["up"],
		"field_of_view": camera["field_of_view"], "view_to_world_scale": camera["view_to_world_scale"],
	})


static func _angle_deg(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	var va := Vector3(a[0], a[1], a[2]).normalized()
	var vb := Vector3(b[0], b[1], b[2]).normalized()
	return rad_to_deg(va.angle_to(vb))


func _camera_in_tree() -> Camera3D:
	var camera := Camera3D.new()
	add_child(camera)
	auto_free(camera)
	return camera


# --- acceptance criterion 1 -----------------------------------------------------------------------------------------

## The 20 golden cameras: (E, N, H) to base-relative Godot axes and back in float64, with the render origin kilometres away, within 1e-6 m
## and 1e-9 in direction; the wire form keeps the lens.
func test_the_twenty_golden_cameras_convert_both_ways_within_a_micrometre() -> void:
	Origin.shift_to(SHIFTED_ORIGIN[0], SHIFTED_ORIGIN[1], SHIFTED_ORIGIN[2])
	var cameras: Array = _golden["cameras"]
	assert_int(cameras.size()).is_equal(20)
	for index in cameras.size():
		var camera: Dictionary = cameras[index]
		var godot: Dictionary = camera["godot"]
		var world := _world_of(camera)
		var base := ReviewCamera.to_base(world)
		assert_float(_distance(base["position"], _f64(godot["position"]))).append_failure_message("camera %d to Godot" % index) \
			.is_less(POSITION_TOLERANCE_M)
		assert_float(_distance(base["direction"], _f64(godot["direction"]))).append_failure_message("camera %d direction" % index) \
			.is_less(DIRECTION_TOLERANCE)
		assert_float(_distance(base["up"], _f64(godot["up"]))).append_failure_message("camera %d up" % index).is_less(DIRECTION_TOLERANCE)
		var back := ReviewCamera.from_base({
			"position": _f64(godot["position"]), "direction": _f64(godot["direction"]), "up": _f64(godot["up"])})
		var expected: Dictionary = camera["world"]
		assert_float(_distance(back["position"], _f64(expected["position"]))).append_failure_message("camera %d to world" % index) \
			.is_less(POSITION_TOLERANCE_M)
		assert_float(_distance(back["direction"], _f64(expected["direction"]))).is_less(DIRECTION_TOLERANCE)
		assert_float(_distance(back["up"], _f64(expected["up"]))).is_less(DIRECTION_TOLERANCE)
		var wire := ReviewCamera.to_wire(world)
		assert_str(String(wire["kind"])).is_equal(String(camera["kind"]))
		assert_that(wire["field_of_view"]).is_equal(camera["field_of_view"])
		assert_that(wire["view_to_world_scale"]).is_equal(camera["view_to_world_scale"])


## Each golden camera through a [Camera3D] and back, the render origin beside it as the floating origin keeps it: position within
## 0.01 mm, direction and up within a microradian, the projection and the lens kept.
func test_each_golden_camera_survives_a_camera3d_round_trip() -> void:
	var node := _camera_in_tree()
	var cameras: Array = _golden["cameras"]
	for index in cameras.size():
		var camera: Dictionary = cameras[index]
		var at: Array = (camera["godot"] as Dictionary)["position"]
		Origin.shift_to(float(at[0]) + 3.0, float(at[1]) - 2.0, float(at[2]) + 4.0)
		var world := _world_of(camera)
		ReviewCamera.to_godot(world, node)
		var back := ReviewCamera.from_godot(node)
		assert_str(String(back["kind"])).is_equal(String(world["kind"]))
		assert_float(_distance(back["position"], world["position"])).append_failure_message("camera %d" % index) \
			.is_less(NEAR_ORIGIN_TOLERANCE_M)
		assert_float(_distance(back["direction"], world["direction"])).append_failure_message("camera %d direction" % index).is_less(1e-6)
		assert_float(_distance(back["up"], world["up"])).append_failure_message("camera %d up" % index).is_less(1e-6)
		if String(world["kind"]) == ReviewCamera.ORTHOGONAL:
			assert_float(float(back["scale"])).is_equal_approx(float(world["scale"]), 1e-5)
		else:
			assert_float(float(back["fov_deg"])).is_equal_approx(float(world["fov_deg"]), 1e-4)


## A camera about 15 km from the base point, the render origin left at the base point: the round trip through a [Camera3D] keeps it
## within 1 mm.
func test_a_camera_15_km_out_round_trips_within_a_millimetre() -> void:
	var node := _camera_in_tree()
	var base := _f64(FAR_GODOT)
	var world := {
		"kind": ReviewCamera.PERSPECTIVE, "position": Origin.from_render64(base), "direction": PackedFloat64Array([0.6, -0.8, -0.0]),
		"up": PackedFloat64Array([0.0, 0.0, 1.0]), "fov_deg": 60.0,
	}
	assert_float(_distance(ReviewCamera.to_base(world)["position"], base)).is_less(POSITION_TOLERANCE_M)
	ReviewCamera.to_godot(world, node)
	var back := ReviewCamera.from_godot(node)
	assert_float(_distance(back["position"], world["position"])).is_less(1e-3)
	assert_float(_angle_deg(back["direction"], world["direction"])).is_less(ANGLE_TOLERANCE_DEG)


## Mutant 1 (the camera converted with float32 before the origin is added): with the render origin beside the 15 km camera, its place
## in the view and its place read back are within 0.01 mm. Narrowing the base-relative position first loses 0.47 mm on z.
func test_with_the_origin_beside_it_a_15_km_camera_keeps_a_hundredth_of_a_millimetre() -> void:
	var node := _camera_in_tree()
	var base := _f64(FAR_GODOT)
	assert_float(absf(float(Vector3(base[0], base[1], base[2]).z) - base[2])).append_failure_message(
		"the probe no longer tells float32 from float64").is_greater(FAR_FLOAT32_ERROR_M)
	Origin.shift_to(base[0] - 1.0, base[1], base[2] + 1.0)
	var origin := Origin.render_origin()
	var world := {
		"kind": ReviewCamera.PERSPECTIVE, "position": Origin.from_render64(Origin.diff64(base, origin)),
		"direction": PackedFloat64Array([0.0, 1.0, -0.2]), "up": PackedFloat64Array([0.0, 0.0, 1.0]), "fov_deg": 50.0,
	}
	ReviewCamera.to_godot(world, node)
	var drawn := node.global_position
	var expected := Origin.diff64(base, origin)
	assert_float(_distance(PackedFloat64Array([drawn.x, drawn.y, drawn.z]), expected)).is_less(NEAR_ORIGIN_TOLERANCE_M)
	var back := ReviewCamera.from_godot(node)
	assert_float(_distance(back["position"], world["position"])).is_less(NEAR_ORIGIN_TOLERANCE_M)


func test_world_and_godot_axes_swap_as_the_invariant_says() -> void:
	var godot := ReviewCamera.godot_vector(PackedFloat64Array([1.0, 2.0, 3.0]))
	assert_vector(godot).is_equal(Vector3(1.0, 3.0, -2.0))
	var world := ReviewCamera.world_vector(godot)
	assert_array(Array(world)).is_equal([1.0, 2.0, 3.0])


func test_a_camera_that_keeps_its_width_reports_its_vertical_field_of_view() -> void:
	var node := _camera_in_tree()
	node.keep_aspect = Camera3D.KEEP_WIDTH
	node.fov = 90.0
	var size := node.get_viewport().get_visible_rect().size
	var expected := rad_to_deg(2.0 * atan(tan(deg_to_rad(45.0)) * size.y / size.x))
	assert_float(ReviewCamera.vertical_fov(node)).is_equal_approx(expected, 1e-4)


# --- Go to viewpoint (contract 2, mutant 3) -------------------------------------------------------------------------

func _manager() -> CameraManager:
	var manager := CameraManager.new()
	manager.follow_enabled = false
	manager.install_rig(CameraManager.Mode.PLAN, PlanViewMode.new())
	add_child(manager)
	auto_free(manager)
	return manager


func _rig(manager: CameraManager, mode: CameraManager.Mode) -> CameraRig:
	return manager.camera_for(mode).get_parent() as CameraRig


## Mutant 3 (Go to viewpoint ignoring orthogonal cameras): an orthogonal camera looking down is shown in the plan view, at its height
## of view, centred under it and turned so its up is up; the plan camera then stands where the topic's did.
func test_an_orthogonal_viewpoint_is_shown_in_the_plan_view() -> void:
	Origin.shift_to(SHIFTED_ORIGIN[0], SHIFTED_ORIGIN[1], SHIFTED_ORIGIN[2])
	var manager := _manager()
	var world := {
		"kind": ReviewCamera.ORTHOGONAL, "position": Origin.from_render64(Origin.diff64(PackedFloat64Array([2400.5, 512.0, -3300.25]),
			Origin.render_origin())),
		"direction": PackedFloat64Array([0.0, 0.0, -1.0]), "up": PackedFloat64Array([1.0, 0.0, 0.0]), "scale": 180.0,
	}
	var mode := ReviewCamera.apply_viewpoint(world, manager)
	assert_int(mode).is_equal(CameraManager.Mode.PLAN)
	assert_int(manager.mode()).is_equal(CameraManager.Mode.PLAN)
	var plan := _rig(manager, CameraManager.Mode.PLAN)
	assert_float(float(plan.call(&"view_size"))).is_equal_approx(180.0, 1e-9)
	assert_int(int(plan.call(&"quarter"))).is_equal(1)
	plan.update(0.0)
	var shown := ReviewCamera.from_godot(manager.active_camera())
	assert_str(String(shown["kind"])).is_equal(ReviewCamera.ORTHOGONAL)
	assert_float(_distance(shown["position"], world["position"])).is_less(1e-3)
	assert_float(_angle_deg(shown["direction"], world["direction"])).is_less(ANGLE_TOLERANCE_DEG)
	assert_float(_angle_deg(shown["up"], world["up"])).is_less(ANGLE_TOLERANCE_DEG)
	assert_float(float(shown["scale"])).is_equal_approx(180.0, 1e-4)


## A perspective camera is shown through the orbit rig, from the plan view too: the 3D view comes back, the camera stands at the topic's
## position within 1 mm and looks along its direction within 0.01°.
func test_a_perspective_viewpoint_is_shown_through_the_orbit_rig_within_a_millimetre() -> void:
	Origin.shift_to(SHIFTED_ORIGIN[0], SHIFTED_ORIGIN[1], SHIFTED_ORIGIN[2])
	var manager := _manager()
	manager.set_mode(CameraManager.Mode.PLAN)
	var direction := Vector3(0.5, -0.35, -0.8).normalized()
	var world := {
		"kind": ReviewCamera.PERSPECTIVE, "position": Origin.from_render64(Origin.diff64(PackedFloat64Array([3150.37, 61.2, -3890.73]),
			Origin.render_origin())),
		"direction": ReviewCamera.world_vector(direction), "up": PackedFloat64Array([0.0, 0.0, 1.0]), "fov_deg": 75.0,
	}
	var mode := ReviewCamera.apply_viewpoint(world, manager)
	assert_int(mode).is_equal(CameraManager.Mode.ORBIT)
	assert_int(manager.mode()).is_equal(CameraManager.Mode.ORBIT)
	_rig(manager, CameraManager.Mode.ORBIT).update(0.016)
	var shown := ReviewCamera.from_godot(manager.active_camera())
	assert_float(_distance(shown["position"], world["position"])).is_less(1e-3)
	assert_float(_angle_deg(shown["direction"], world["direction"])).is_less(ANGLE_TOLERANCE_DEG)


func test_the_plan_quarter_is_the_one_nearest_the_up_vector() -> void:
	assert_int(ReviewCamera.plan_quarter(Vector3(0.0, 0.0, -1.0))).is_equal(0)
	assert_int(ReviewCamera.plan_quarter(Vector3(1.0, 0.0, 0.0))).is_equal(1)
	assert_int(ReviewCamera.plan_quarter(Vector3(0.1, 0.0, 1.0))).is_equal(2)
	assert_int(ReviewCamera.plan_quarter(Vector3(-1.0, 0.0, 0.2))).is_equal(3)
	assert_int(ReviewCamera.plan_quarter(Vector3.UP)).is_equal(0)
