extends GdUnitTestSuite
## The table-top's gestures (T-238 B, contract 6, acceptance 6), pure maths: two hands moved apart by a factor of 2 halve the denominator,
## turning them by 30° about their midpoint turns the yaw by 30° and keeps the world point under the midpoint there, hands at different
## heights never tilt the model, and the denominator clamps to the closest scale and 20 000. One hand drags the focus by its horizontal motion times the
## denominator. The hands are given in float64, as the gesture takes them.

const _FOCUS := [14820.0, 186.0, -6310.0]
const _TOP := [0.4, 0.9, -0.7]
const _YAW := 0.7


func _gesture() -> TableGesture:
	return TableGesture.new(PackedFloat64Array(_FOCUS), PackedFloat64Array(_TOP), _YAW, 500.0)


static func _at(x: float, y: float, z: float) -> PackedFloat64Array:
	return PackedFloat64Array([x, y, z])


## The two hands `half` apart either side of `mid` along the angle `angle` about the vertical, the right hand `rise` higher.
static func _pair(mid: PackedFloat64Array, half: float, angle: float, rise: float = 0.0) -> Array:
	var along := TableGesture.turned(half, 0.0, angle)
	return [_at(mid[0] - along[0], mid[1] - rise * 0.5, mid[2] - along[1]), _at(mid[0] + along[0], mid[1] + rise * 0.5, mid[2] + along[1])]


static func _grip(gesture: TableGesture, pair: Array) -> void:
	gesture.update(true, pair[0], true, pair[1])


static func _distance64(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	return Origin.length64(Origin.diff64(a, b))


## Acceptance 6: two hands moved apart by a factor of 2 halve the denominator; the world point under their midpoint stays under it.
func test_two_hands_moved_apart_by_a_factor_of_two_halve_the_denominator() -> void:
	var gesture := _gesture()
	var mid := _at(0.55, 1.0, -0.6)
	var held := gesture.room_to_world64(mid)
	_grip(gesture, _pair(mid, 0.1, 0.3))
	assert_float(gesture.denominator).is_equal(500.0)
	_grip(gesture, _pair(mid, 0.15, 0.3))
	_grip(gesture, _pair(mid, 0.2, 0.3))
	assert_float(gesture.denominator).is_equal_approx(250.0, 1e-9)
	var now := gesture.room_to_world64(mid)
	assert_float(Vector2(now[0] - held[0], now[2] - held[2]).length()).is_less(1e-9)
	assert_float(gesture.yaw).is_equal_approx(_YAW, 1e-12)


## Acceptance 6: turning the hands by 30° about their midpoint turns the yaw by 30° within 1e-9, about that midpoint.
func test_rotating_the_hands_by_30_degrees_turns_the_yaw_by_30_degrees() -> void:
	var gesture := _gesture()
	var mid := _at(0.3, 1.05, -0.45)
	var held := gesture.room_to_world64(mid)
	for step in 4:
		_grip(gesture, _pair(mid, 0.18, 0.2 + deg_to_rad(10.0) * step))
	assert_float(gesture.yaw - _YAW).is_equal_approx(deg_to_rad(30.0), 1e-9)
	assert_float(gesture.denominator).is_equal_approx(500.0, 1e-9)
	var now := gesture.room_to_world64(mid)
	assert_float(Vector2(now[0] - held[0], now[2] - held[2]).length()).is_less(1e-6)
	# The other way turns it back.
	for step in range(3, -1, -1):
		_grip(gesture, _pair(mid, 0.18, 0.2 + deg_to_rad(10.0) * step))
	assert_float(gesture.yaw).is_equal_approx(_YAW, 1e-9)


## Acceptance 6: hands at different heights, rising and falling while they turn and spread, never tilt the model: the world node's up
## axis stays vertical within 1e-6, and its other axes level.
func test_hands_at_different_heights_never_tilt_the_model() -> void:
	var gesture := _gesture()
	var mid := _at(0.35, 1.1, -0.5)
	var focus_render := Vector3(3.0, -1.0, 2.0)
	for step in 12:
		var rise := 0.05 + 0.04 * step
		_grip(gesture, _pair(Origin.offset64(mid, Vector3(0.01, 0.02 * step, -0.01) * step), 0.15 + 0.01 * step, 0.1 * step, rise))
		var basis := gesture.world_transform_at(focus_render).basis
		assert_float(basis.y.normalized().angle_to(Vector3.UP)).append_failure_message("tilted at step %d" % step).is_less(1e-6)
		assert_float(absf(basis.x.normalized().y)).is_less(1e-6)
		assert_float(absf(basis.z.normalized().y)).is_less(1e-6)
	assert_float(absf(gesture.yaw - _YAW)).is_greater(0.5)
	assert_float(gesture.focus[1]).is_equal(_FOCUS[1])


## Acceptance 6: the denominator clamps to the closest scale, 10 (T-340), and 20 000, by the hands and by the presets.
func test_the_denominator_clamps_to_10_and_20000() -> void:
	var gesture := _gesture()
	var mid := _at(0.4, 1.0, -0.7)
	_grip(gesture, _pair(mid, 0.05, 0.0))
	_grip(gesture, _pair(mid, 0.5, 0.0))
	assert_float(gesture.denominator).is_equal_approx(50.0, 1e-9)
	gesture.release()
	_grip(gesture, _pair(mid, 0.05, 0.0))
	_grip(gesture, _pair(mid, 0.5, 0.0))
	assert_float(gesture.denominator).is_equal(TableGesture.MIN_DENOMINATOR)
	for time in 4:
		gesture.release()
		_grip(gesture, _pair(mid, 0.5, 0.0))
		_grip(gesture, _pair(mid, 0.03, 0.0))
	assert_float(gesture.denominator).is_equal(TableGesture.MAX_DENOMINATOR)
	gesture.set_denominator(5.0)
	assert_float(gesture.denominator).is_equal(10.0)
	gesture.set_denominator(1.0e6)
	assert_float(gesture.denominator).is_equal(20000.0)
	gesture.set_denominator(2000.0)
	assert_float(gesture.denominator).is_equal(2000.0)
	assert_float(TableGesture.new(PackedFloat64Array(_FOCUS), PackedFloat64Array(_TOP), 0.0, 5.0).denominator).is_equal(10.0)


## Contract 6: one hand's grip moves the focus by its horizontal motion times the denominator, against the motion and turned by the
## model's yaw, so the world point under the hand stays under it. Its height never changes the focus.
func test_one_hand_drags_the_focus_by_its_horizontal_motion_times_the_denominator() -> void:
	var gesture := _gesture()
	var from := _at(0.5, 1.0, -0.6)
	var to := _at(0.62, 1.2, -0.68)
	var under := gesture.room_to_world64(from)
	gesture.update(false, PackedFloat64Array(), true, from)
	assert_float(_distance64(gesture.focus, PackedFloat64Array(_FOCUS))).is_equal(0.0)
	gesture.update(false, PackedFloat64Array(), true, to)
	var moved := Origin.diff64(gesture.focus, PackedFloat64Array(_FOCUS))
	var expected := TableGesture.turned(to[0] - from[0], to[2] - from[2], -_YAW)
	assert_float(moved[0]).is_equal_approx(-expected[0] * 500.0, 1e-9)
	assert_float(moved[1]).is_equal(0.0)
	assert_float(moved[2]).is_equal_approx(-expected[1] * 500.0, 1e-9)
	assert_float(sqrt(moved[0] * moved[0] + moved[2] * moved[2])).is_equal_approx(sqrt(0.12 * 0.12 + 0.08 * 0.08) * 500.0, 1e-6)
	var now := gesture.room_to_world64(to)
	assert_float(Vector2(now[0] - under[0], now[2] - under[2]).length()).is_less(1e-9)


## A grip moves nothing in the frame it starts, nor does a hand released; letting one of two hands go leaves the other dragging.
func test_a_grip_moves_nothing_in_the_frame_it_starts() -> void:
	var gesture := _gesture()
	gesture.update(true, _at(0.2, 1.0, -0.5), false, PackedFloat64Array())
	assert_float(_distance64(gesture.focus, PackedFloat64Array(_FOCUS))).is_equal(0.0)
	gesture.update(true, _at(0.2, 1.0, -0.5), true, _at(0.5, 1.0, -0.5))
	assert_float(gesture.denominator).is_equal(500.0)
	assert_float(gesture.yaw).is_equal(_YAW)
	gesture.update(false, PackedFloat64Array(), true, _at(0.6, 1.0, -0.5))
	var moved := Origin.diff64(gesture.focus, PackedFloat64Array(_FOCUS))
	assert_float(Vector2(moved[0], moved[2]).length()).is_equal_approx(0.1 * 500.0, 1e-9)
	gesture.update(false, PackedFloat64Array(), false, PackedFloat64Array())
	var kept := gesture.focus.duplicate()
	gesture.update(false, _at(9.0, 9.0, 9.0), false, _at(-9.0, 9.0, 9.0))
	assert_float(_distance64(gesture.focus, kept)).is_equal(0.0)


## Contract 6: the world node's transform puts the focus at the table's centre, and its inverse is the gesture's room-to-world map.
func test_the_world_transform_puts_the_focus_at_the_table_centre() -> void:
	var gesture := _gesture()
	var focus_render := Vector3(0.4, -0.3, 0.2)
	var world := gesture.world_transform_at(focus_render)
	assert_vector(world * focus_render).is_equal_approx(Vector3(_TOP[0], _TOP[1], _TOP[2]), Vector3.ONE * 1e-6)
	assert_float(world.basis.get_scale().x).is_equal_approx(1.0 / 500.0, 1e-9)
	var room := Vector3(0.9, 1.6, 0.1)
	var mapped := world.affine_inverse() * room
	var truth := gesture.room_to_world64(PackedFloat64Array([room.x, room.y, room.z]))
	# The map's float64 answer, taken to render space by the same focus offset.
	var expected := Vector3(truth[0] - _FOCUS[0] + focus_render.x, truth[1] - _FOCUS[1] + focus_render.y, truth[2] - _FOCUS[2] + focus_render.z)
	assert_vector(mapped).is_equal_approx(expected, Vector3.ONE * 1e-3)


## T-340, acceptance 1: at 1:10, 12 km from the base point, a pinch keeps the world point under the hands' middle to 1e-6 m in the room, and
## stops at the closest scale the user allows.
func test_a_pinch_close_by_is_exact_and_stops_at_the_chosen_scale() -> void:
	var gesture := TableGesture.new(PackedFloat64Array(_FOCUS), PackedFloat64Array(_TOP), _YAW, 40.0, 20.0)
	var mid := _at(0.62, 1.0, -0.55)
	var held := gesture.room_to_world64(mid)
	for step in 60:
		_grip(gesture, _pair(mid, 0.1 + 0.004 * step, 0.01 * step))
		var now := gesture.room_to_world64(mid)
		assert_float(Vector2(now[0] - held[0], now[2] - held[2]).length() / gesture.denominator).is_less(1e-6)
	assert_float(gesture.denominator).is_equal(20.0)
	gesture.set_closest(50.0)
	assert_float(gesture.denominator).is_equal(50.0)
	gesture.set_closest(10.0)
	gesture.set_denominator(10.0)
	assert_float(gesture.denominator).is_equal(10.0)


## T-340: two hands closer together than [constant TableGesture.MIN_SPAN_M] mean no angle and no ratio: they do not spin or scale the model.
func test_hands_that_nearly_touch_neither_turn_nor_scale() -> void:
	var gesture := _gesture()
	var mid := _at(0.4, 1.0, -0.7)
	_grip(gesture, _pair(mid, 0.02, 0.0))
	_grip(gesture, _pair(mid, 0.004, 1.4))
	_grip(gesture, _pair(mid, 0.02, 2.8))
	assert_float(gesture.denominator).is_equal(500.0)
	assert_float(gesture.yaw).is_equal(_YAW)


## T-340: the focus goes to the ground under it calmly, once it is more than 2 cm of the room away, and then stays.
func test_the_focus_follows_the_ground_without_trembling() -> void:
	var gesture := TableGesture.new(PackedFloat64Array(_FOCUS), PackedFloat64Array(_TOP), 0.0, 10.0)
	gesture.follow_ground(_FOCUS[1] + 0.15, 0.011)
	assert_float(gesture.focus[1]).append_failure_message("1.5 cm of the room is left alone").is_equal(_FOCUS[1])
	gesture.follow_ground(NAN, 0.011)
	assert_float(gesture.focus[1]).is_equal(_FOCUS[1])
	var before := gesture.focus[1]
	for frame in 200:
		gesture.follow_ground(_FOCUS[1] + 3.0, 0.011)
		assert_float(gesture.focus[1]).is_between(before, _FOCUS[1] + 3.0)
		assert_float((gesture.focus[1] - before) / 10.0).append_failure_message("a jump of more than 3 cm in a frame").is_less(0.03)
		before = gesture.focus[1]
	assert_float(gesture.focus[1]).is_equal_approx(_FOCUS[1] + 3.0, 0.021)
