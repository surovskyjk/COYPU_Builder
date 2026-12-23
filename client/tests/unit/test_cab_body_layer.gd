extends GdUnitTestSuite
## Cab view body layer (T-161, F66): the cab camera never draws a car's own body. The body meshes sit on `Car.BODY_LAYER`, the cab's
## cull mask leaves that layer out, and the orbit and wayside cameras keep Godot's default mask. The eye offset comes from the lead car's
## own spec, so a Session cache drop cannot move it to rail level (T-161 G2). Pure construction, no backend, no live tree: the cull mask,
## the mesh layers and the camera position are plain properties.

## The engine's default cull mask: all twenty visual layers.
const _DEFAULT_CULL_MASK := 1048575

## `shared/catalogue/vehicles/tram_generic.json`'s first module, verbatim (the same car as `test_camera_rigs.gd`).
const _SPEC_A := {
	"name": "Tram module A",
	"length_m": 8.5,
	"width_m": 2.4,
	"height_m": 3.4,
	"floor_height_m": 0.35,
	"bogie_pivot_distance_m": 6.0,
	"bogie_wheelbase_m": 1.8,
	"wheel_diameter_m": 0.6,
	"mesh": null,
	"color": "#a0a0a0",
}

## Distinct from `_SPEC_A` so that a reversed consist shows the reversal: a 2.2 m eye at floor 0.6 m (the default).
const _SPEC_B := {
	"name": "Module B",
	"length_m": 12.0,
	"width_m": 2.6,
	"height_m": 3.6,
	"floor_height_m": 0.6,
	"bogie_pivot_distance_m": 8.0,
	"bogie_wheelbase_m": 2.2,
	"wheel_diameter_m": 0.8,
	"mesh": null,
	"color": "#4080c0",
}

const _SPEC_C := {
	"name": "Module C",
	"length_m": 17.0,
	"width_m": 2.9,
	"height_m": 4.0,
	"floor_height_m": 0.6,
	"bogie_pivot_distance_m": 11.0,
	"bogie_wheelbase_m": 2.5,
	"wheel_diameter_m": 0.9,
	"mesh": null,
	"color": "#c04040",
}


func _consist(specs: Array) -> TrainsetNode:
	var cars: Array = []
	for spec in specs:
		cars.append((spec as Dictionary).duplicate())
	return auto_free(TrainsetNode.build({"trainset_id": "t161-consist", "cars": cars}))


func test_the_body_layer_is_visual_layer_twenty_only() -> void:
	assert_int(Car.BODY_LAYER).is_equal(1 << 18)


func test_the_cab_camera_mask_is_the_default_mask_without_the_body_layer() -> void:
	var cab: CabCamera = auto_free(CabCamera.new())
	assert_int(cab.camera().cull_mask).is_equal(1048575 & ~Car.BODY_LAYER)


func test_the_cab_camera_mask_keeps_visual_layer_one() -> void:
	var cab: CabCamera = auto_free(CabCamera.new())
	assert_int(cab.camera().cull_mask & 1).is_equal(1)


func test_the_orbit_and_wayside_masks_are_the_default_mask() -> void:
	var orbit: OrbitCamera = auto_free(OrbitCamera.new())
	var wayside: WaysideCamera = auto_free(WaysideCamera.new())
	assert_int(orbit.camera().cull_mask).is_equal(_DEFAULT_CULL_MASK)
	assert_int(wayside.camera().cull_mask).is_equal(_DEFAULT_CULL_MASK)


func test_the_cab_rig_builds_exactly_one_camera_so_its_constructor_ran_once() -> void:
	var cab: CabCamera = auto_free(CabCamera.new())
	assert_int(cab.get_child_count()).is_equal(1)
	assert_object(cab.camera()).is_not_null()


func test_every_car_body_of_a_consist_is_on_the_body_layer_alone() -> void:
	var trainset := _consist([_SPEC_A, _SPEC_B, _SPEC_C])
	assert_int(trainset.car_count()).is_equal(3)
	for i in trainset.car_count():
		assert_int(trainset.car(i).body().layers).append_failure_message(
			"car %d's body should be on the body layer only" % i
		).is_equal(Car.BODY_LAYER)


func test_a_reversed_consist_with_distinct_specs_leads_with_the_first_spec_of_the_list_and_keeps_the_layer() -> void:
	var trainset := _consist([_SPEC_C, _SPEC_B, _SPEC_A])
	assert_float(trainset.car(0).length()).append_failure_message(
		"the lead car of the reversed consist should be the car built from the first spec of the list"
	).is_equal_approx(_SPEC_C["length_m"], 1e-6)
	assert_float(trainset.car(2).length()).is_equal_approx(_SPEC_A["length_m"], 1e-6)
	for i in trainset.car_count():
		assert_int(trainset.car(i).body().layers & Car.BODY_LAYER).is_equal(Car.BODY_LAYER)


func test_the_cab_camera_draws_no_body_of_any_car_of_the_consist() -> void:
	var trainset := _consist([_SPEC_A, _SPEC_B, _SPEC_C])
	var cab: CabCamera = auto_free(CabCamera.new())
	for i in trainset.car_count():
		var body_layers := trainset.car(i).body().layers
		assert_int(body_layers & cab.camera().cull_mask).append_failure_message(
			"the cab's cull mask should exclude car %d's body" % i
		).is_equal(0)


## T-161 G2: the eye is the lead car's spec height (floor 0.6 m + 1.6 m = 2.2 m), even when the Session cache holds no copy of the consist.
func test_the_cab_eye_stays_at_the_spec_height_after_the_session_cache_is_dropped() -> void:
	var trainset := _consist([_SPEC_B, _SPEC_A])
	Session._trainsets.clear()
	var cab: CabCamera = auto_free(CabCamera.new())
	cab.bind_subject(trainset, null)
	cab.activated()
	assert_float(cab.camera().position.y).append_failure_message(
		"the eye should sit at the spec's floor height plus 1.6 m, not at rail level after a cache drop"
	).is_equal_approx(2.2, 1e-6)
	assert_vector(cab.camera().position).is_equal_approx(CabCamera.eye_offset(_SPEC_B), Vector3(1e-6, 1e-6, 1e-6))


## The editing overlays have a layer of their own (T-276): switching them on does not put the lead car's body into the cab view, and switching
## them off does not take the trains out of the other views.
func test_the_overlay_switch_never_touches_the_bodies() -> void:
	assert_int(Car.BODY_LAYER & ViewLook.OVERLAY_LAYER).is_equal(0)
	var camera: Camera3D = auto_free(Camera3D.new())
	camera.cull_mask = CabCamera.ALL_LAYERS & ~Car.BODY_LAYER
	ViewLook.set_camera_overlays(camera, true)
	assert_int(camera.cull_mask & Car.BODY_LAYER).is_equal(0)
	camera.cull_mask = CabCamera.ALL_LAYERS
	ViewLook.set_camera_overlays(camera, false)
	assert_int(camera.cull_mask & Car.BODY_LAYER).is_equal(Car.BODY_LAYER)
