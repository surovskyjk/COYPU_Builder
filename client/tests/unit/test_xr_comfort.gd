extends GdUnitTestSuite
## The comfort rules of VR (T-237, contract 6, acceptance 4): a snap turn is exactly the chosen angle about the head, a held stick turns
## once, smooth turning is 90°/s, nothing turns without input, and the vignette follows the rig's horizontal acceleration from 0.5 m/s².
## The rig is driven through [MockXRInterface] with the head off the origin, so a turn about the origin would move the head.

const _DT := 1.0 / 90.0
## The head stands off the XR origin, as a seated or walking user's does: a turn about the origin would carry it along a circle.
const _HEAD := Vector3(0.35, 1.6, -0.25)
const _ANCHOR := [120.0, 3.0, -480.0]
## A shift of the render origin by a few kilometres (the floating origin's rule for every placement path).
const _SHIFT := [3000.0, 0.0, -2000.0]

var _mock: MockXRInterface
var _rig: XrRig


func before_test() -> void:
	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(), _HEAD))
	_rig = XrRig.new()
	add_child(_rig)
	_mock.set_head(Transform3D(Basis(), _HEAD))


func after_test() -> void:
	if is_instance_valid(_rig):
		_rig.free()
	MockXRInterface.unregister()
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _anchor() -> PackedFloat64Array:
	return PackedFloat64Array(_ANCHOR)


func _stick(x: float) -> void:
	_mock.set_axis(XrInput.RIGHT, XrInput.STICK, Vector2(x, 0.0))


func _distance64(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	var d := Origin.diff64(a, b)
	return sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2])


func test_the_head_follows_the_mocks_head_pose() -> void:
	_rig.place_at(_anchor(), 0.0)
	assert_vector(_rig.camera().position).is_equal_approx(_HEAD, Vector3.ONE * 1e-6)


## Acceptance 4: one push turns exactly 30° (to the right, a negative yaw), and the head stays where it was within 1 mm.
func test_a_snap_turn_is_exactly_30_degrees_about_the_head() -> void:
	_rig.place_at(_anchor(), 0.4)
	var head_before := _rig.head_position64()
	_stick(0.8)
	_rig.advance(_DT)
	assert_float(_rig.yaw() - 0.4).is_equal_approx(-deg_to_rad(30.0), 1e-12)
	assert_float(_distance64(_rig.head_position64(), head_before)).is_less(0.001)
	assert_bool(_rig.basis.is_equal_approx(Basis(Vector3.UP, _rig.yaw()))).is_true()


func test_a_left_push_turns_to_the_left() -> void:
	_rig.place_at(_anchor(), 0.0)
	_stick(-0.9)
	_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(deg_to_rad(30.0), 1e-12)


## The snap turn about the head holds with the render origin a few kilometres away: the anchor is float64, the node re-placed.
func test_a_snap_turn_about_the_head_holds_with_the_origin_shifted() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_rig.place_at(_anchor(), 0.0)
	assert_vector(_rig.position).is_equal_approx(Origin.local_of(_anchor()), Vector3.ONE * 1e-3)
	var head_before := _rig.head_position64()
	_stick(0.8)
	_rig.advance(_DT)
	assert_float(_distance64(_rig.head_position64(), head_before)).is_less(0.001)
	assert_vector(Origin.local_of(_rig.head_position64())).is_equal_approx(_rig.head_render(), Vector3.ONE * 1e-3)


## Acceptance 4: a stick held past the threshold turns once; it turns again only after coming back inside 0.3.
func test_a_held_stick_turns_once() -> void:
	_rig.place_at(_anchor(), 0.0)
	_stick(0.95)
	for frame in 90:
		_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(-deg_to_rad(30.0), 1e-12)
	_stick(0.5)
	for frame in 10:
		_rig.advance(_DT)
	_stick(0.95)
	_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(-deg_to_rad(30.0), 1e-12)
	_stick(0.1)
	_rig.advance(_DT)
	_stick(0.95)
	_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(-deg_to_rad(60.0), 1e-12)


func test_the_snap_angle_comes_from_the_settings() -> void:
	var settings := UserSettings.new()
	settings.set_xr_snap_deg(45)
	_rig.comfort().apply_settings(settings)
	_rig.place_at(_anchor(), 0.0)
	_stick(0.8)
	_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(-deg_to_rad(45.0), 1e-12)


func test_the_comfort_defaults_are_a_30_degree_snap_no_smooth_turn_and_the_vignette_on() -> void:
	var comfort := XrComfort.new()
	comfort.apply_settings(UserSettings.new())
	assert_int(comfort.snap_deg).is_equal(30)
	assert_bool(comfort.smooth_turn).is_false()
	assert_bool(comfort.vignette_on).is_true()


func test_smooth_turning_is_90_degrees_a_second_when_switched_on() -> void:
	_rig.comfort().smooth_turn = true
	_rig.place_at(_anchor(), 0.0)
	var head_before := _rig.head_position64()
	_stick(1.0)
	for frame in 90:
		_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(-deg_to_rad(90.0), 1e-9)
	assert_float(_distance64(_rig.head_position64(), head_before)).is_less(0.001)
	_stick(0.2)
	_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(-deg_to_rad(90.0), 1e-9)


## Acceptance 4: 60 s of walking (the origin moving, the head swaying) without turn input leaves the yaw where it was.
func test_sixty_seconds_of_walking_without_turn_input_keeps_the_yaw() -> void:
	_rig.place_at(_anchor(), 0.7)
	var start := _rig.anchor()
	_stick(0.0)
	var frames := int(60.0 / _DT)
	for frame in frames:
		var t := float(frame) * _DT
		_mock.set_head(Transform3D(Basis(Vector3.UP, 0.3 * sin(t)), _HEAD + Vector3(0.05 * sin(2.0 * t), 0.02 * sin(3.0 * t), 0.0)))
		_rig.move_to(Origin.offset64(start, Vector3(1.4, 0.0, -0.3), t))
		_rig.advance(_DT)
	assert_float(_rig.yaw()).is_equal_approx(0.7, 1e-6)
	assert_float(_rig.basis.get_euler().y).is_equal_approx(0.7, 1e-6)


## A rig accelerated at `a` m/s² along x for `seconds`, then the vignette's strength.
func _accelerate(a: float, seconds: float = 2.0, axis: Vector3 = Vector3.RIGHT) -> float:
	_rig.place_at(_anchor(), 0.0)
	var start := _rig.anchor()
	for frame in int(seconds / _DT):
		var t := float(frame + 1) * _DT
		_rig.move_to(Origin.offset64(start, axis, 0.5 * a * t * t))
		_rig.advance(_DT)
	return _rig.comfort().strength()


## The dark edge is centred for each eye (T-313). The shade's quad hangs 0.1 m before the point between the eyes. Straight ahead of an eye,
## the angle counted from that point is 17.5° off, to opposite sides for the two eyes; counted from the eye, as the shader's VIEW does, it
## is 0. The mock is one eye wide, so the angles are computed here as the shader has them.
func test_the_vignettes_angle_is_counted_from_each_eye() -> void:
	var code := (_rig.vignette().material_override as ShaderMaterial).shader.code
	assert_str(code).contains("acos(clamp(normalize(VIEW).z, -1.0, 1.0))")
	for side: float in [-1.0, 1.0]:
		var eye := Vector3(side * MockXRInterface.DEFAULT_IPD_M * 0.5, 0.0, 0.0)
		var ahead := eye + Vector3(0.0, 0.0, -XrRig.VIGNETTE_DISTANCE_M)
		assert_float(rad_to_deg(acos(-ahead.normalized().z))).is_equal_approx(17.5, 0.1)
		assert_float(rad_to_deg(acos(clampf((eye - ahead).normalized().z, -1.0, 1.0)))).is_equal_approx(0.0, 0.05)
		# And 60° to either side of it is 60°, so the edge is where the shader's degrees say.
		for turn: float in [-60.0, 60.0]:
			var aside := eye + Basis(Vector3.UP, deg_to_rad(turn)) * Vector3(0.0, 0.0, -1.0) * XrRig.VIGNETTE_DISTANCE_M / cos(deg_to_rad(turn))
			assert_float(aside.z).is_equal_approx(-XrRig.VIGNETTE_DISTANCE_M, 1e-5)
			assert_float(rad_to_deg(acos((eye - aside).normalized().z))).is_equal_approx(60.0, 0.05)


## Acceptance 4: no vignette at 0.4 m/s², and a vignette above 0.5 m/s² that grows with the acceleration.
func test_the_vignette_is_zero_at_0_4_and_rises_above_0_5() -> void:
	assert_float(_accelerate(0.4)).is_equal(0.0)
	assert_bool(_rig.vignette().visible).is_false()
	var at_1 := _accelerate(1.0)
	assert_float(at_1).is_greater(0.0)
	assert_bool(_rig.vignette().visible).is_true()
	var at_1_3 := _accelerate(1.3)
	assert_float(at_1_3).is_greater(at_1)
	assert_float(_rig.comfort().acceleration()).is_equal_approx(1.3, 0.01)
	var material := _rig.vignette().material_override as ShaderMaterial
	assert_float(float(material.get_shader_parameter(XrComfort.STRENGTH_PARAM))).is_equal_approx(at_1_3, 1e-6)


func test_the_vignette_is_zero_at_rest_and_at_a_steady_speed() -> void:
	assert_float(_accelerate(0.0)).is_equal(0.0)
	_rig.place_at(_anchor(), 0.0)
	var start := _rig.anchor()
	for frame in 180:
		_rig.move_to(Origin.offset64(start, Vector3.RIGHT, 25.0 * float(frame) * _DT))
		_rig.advance(_DT)
	assert_float(_rig.comfort().strength()).is_equal(0.0)


func test_the_vignettes_strength_follows_the_contracts_formula() -> void:
	var comfort := XrComfort.new()
	assert_float(comfort.strength_for(0.0)).is_equal(0.0)
	assert_float(comfort.strength_for(0.5)).is_equal(0.0)
	assert_float(comfort.strength_for(1.0)).is_equal_approx(0.5 * comfort.max_strength, 1e-12)
	assert_float(comfort.strength_for(1.5)).is_equal_approx(comfort.max_strength, 1e-12)
	assert_float(comfort.strength_for(9.0)).is_equal_approx(comfort.max_strength, 1e-12)


func test_a_vertical_acceleration_gives_no_vignette() -> void:
	assert_float(_accelerate(2.0, 2.0, Vector3.UP)).is_equal(0.0)


## The filter's time constant is 0.25 s: a step to 1.5 m/s² reaches about 63 % of it after 0.25 s.
func test_the_acceleration_is_filtered_with_a_quarter_second_time_constant() -> void:
	_accelerate(1.5, 0.25 + 2.0 * _DT)
	assert_float(_rig.comfort().acceleration()).is_between(1.5 * 0.55, 1.5 * 0.72)


## Acceptance 4: switched off, the vignette stays 0 however hard the rig accelerates.
func test_the_vignette_switched_off_stays_zero() -> void:
	_rig.comfort().vignette_on = false
	assert_float(_accelerate(3.0)).is_equal(0.0)
	assert_bool(_rig.vignette().visible).is_false()


func test_a_turn_is_not_an_acceleration() -> void:
	_rig.place_at(_anchor(), 0.0)
	_stick(0.9)
	for frame in 30:
		_rig.advance(_DT)
		_stick(0.0 if frame % 2 == 0 else 0.9)
	assert_float(_rig.yaw()).is_not_equal(0.0)
	assert_float(_rig.comfort().strength()).is_equal(0.0)
