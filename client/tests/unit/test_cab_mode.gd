extends GdUnitTestSuite
## The cab ride (T-238 A, contract 4, acceptance 2): the origin rides the lead car's body times the cab's eye offset times the seat offset.
## A recentre puts the head at the eye point facing the direction of travel; the seat offset is not touched per frame, so the head moves
## freely from there; the ride follows the body through a shift of the render origin; without a run the cab is refused with its key. The
## lead car is posed by hand, turned and canted, a few kilometres from the base point, with the render origin shifted near it.

const _DT := 1.0 / 90.0
const _SHIFT := [4000.0, 0.0, -3000.0]
const _BODY_AT := [4120.0, 210.0, -3080.0]
const _BODY_YAW := 1.1
## A cant roll of about 0.1 rad, as a canted curve tilts the body.
const _BODY_ROLL := 0.1
## The head as the user stands in the cab: 0.3 m to the side of the tracking origin, turned 40°.
const _HEAD := Vector3(0.3, 1.2, 0.05)
const _HEAD_TURN_DEG := 40.0
const _SPEC := {
	"name": "Cab car",
	"length_m": 20.0,
	"width_m": 2.9,
	"height_m": 4.0,
	"floor_height_m": 1.1,
	"bogie_pivot_distance_m": 14.0,
	"bogie_wheelbase_m": 2.5,
	"wheel_diameter_m": 0.9,
	"mesh": null,
	"color": "#a0a0a0",
}


## A playback that says it is bound, and records the stations it is asked to seek.
class BoundPlayback extends PlaybackController:
	var seeks: Array[float] = []
	var playing := false

	func is_bound() -> bool:
		return true

	func seek_station(s: float) -> void:
		seeks.append(s)

	func is_playing() -> bool:
		return playing

	func rate() -> float:
		return 1.0


var _mock: MockXRInterface
var _rig: XrRig
var _trainset: TrainsetNode
var _playback: BoundPlayback
var _body_anchor := PackedFloat64Array(_BODY_AT)


func before_test() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_mock = MockXRInterface.register(true)
	_head(_HEAD, _HEAD_TURN_DEG)
	_rig = XrRig.new()
	add_child(_rig)
	_trainset = TrainsetNode.build({"trainset_id": "cab-test", "cars": [_SPEC.duplicate()]})
	add_child(_trainset)
	_playback = BoundPlayback.new()
	add_child(_playback)
	_body_anchor = PackedFloat64Array(_BODY_AT)
	_pose_body()
	_head(_HEAD, _HEAD_TURN_DEG)
	_rig.place_at(PackedFloat64Array(_SHIFT), 0.0)


func after_test() -> void:
	for node: Node in [_rig, _trainset, _playback]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _head(at: Vector3, turn_deg: float) -> void:
	_mock.set_head(Transform3D(Basis(Vector3.UP, deg_to_rad(turn_deg)), at))


## The body's basis: its heading, then its cant roll about its own length.
func _body_basis() -> Basis:
	return Basis(Vector3.UP, _BODY_YAW) * Basis(Vector3.FORWARD, _BODY_ROLL)


## Poses the lead car at the float64 body anchor, drawn under the render origin, as the playback does.
func _pose_body() -> void:
	var body := Transform3D(_body_basis(), Origin.local_of(_body_anchor))
	_trainset.car(0).apply_pose(body, body, body)


func _bind() -> void:
	_rig.bind_subject(_trainset, _playback, null)


## The head in the lead car's body frame: where it is relative to the car.
func _head_in_body() -> Vector3:
	var body := XrCabMode.body_transform(_trainset)
	return body.affine_inverse() * _rig.head_render()


func _eye_in_body() -> Vector3:
	return CabCamera.eye_offset(_SPEC)


## The head's view direction in the world.
func _head_forward() -> Vector3:
	return (_rig.basis * _rig.camera().basis * Vector3.FORWARD).normalized()


## Acceptance 2: after a recentre with the head 0.3 m to the side and turned 40°, the head is at the eye point within 1 cm and faces the
## direction of travel within 1°.
func test_a_recentre_puts_the_head_at_the_eye_point_facing_the_direction_of_travel() -> void:
	_bind()
	assert_bool(_rig.set_mode(XrRig.Mode.CAB)).is_true()
	_rig.advance(_DT)
	assert_float(_head_in_body().distance_to(_eye_in_body())).is_less(0.01)
	var travel := -XrCabMode.body_transform(_trainset).basis.z.normalized()
	assert_float(rad_to_deg(_head_forward().angle_to(travel))).is_less(1.0)
	# A later recentre after the user turned and stepped aside brings the head back.
	_head(_HEAD + Vector3(-0.4, 0.0, 0.3), -25.0)
	_rig.advance(_DT)
	assert_float(_head_in_body().distance_to(_eye_in_body())).is_greater(0.3)
	_rig.recentre()
	_rig.advance(_DT)
	assert_float(_head_in_body().distance_to(_eye_in_body())).is_less(0.01)
	assert_float(rad_to_deg(_head_forward().angle_to(-XrCabMode.body_transform(_trainset).basis.z))).is_less(1.0)


## The seat offset is set by a recentre, not per frame: a head that leans moves away from the eye point by the lean, in the car.
func test_the_head_moves_freely_from_the_eye_point_after_a_recentre() -> void:
	_bind()
	_rig.set_mode(XrRig.Mode.CAB)
	_rig.advance(_DT)
	var lean := Vector3(0.15, -0.05, -0.2)
	_head(_HEAD + lean, _HEAD_TURN_DEG)
	_rig.advance(_DT)
	assert_float(_head_in_body().distance_to(_eye_in_body())).is_equal_approx(lean.length(), 0.005)


## The ride follows the body as it moves and turns, and through a shift of the render origin: the head keeps its place in the car.
func test_the_ride_follows_the_body_through_a_shift() -> void:
	_bind()
	_rig.set_mode(XrRig.Mode.CAB)
	_rig.advance(_DT)
	var in_car := _head_in_body()
	for step in 6:
		_body_anchor = Origin.offset64(_body_anchor, _body_basis() * Vector3.FORWARD, 400.0)
		_pose_body()
		_rig.advance(_DT)
		assert_float(_head_in_body().distance_to(in_car)).is_less(0.01)
		if step == 3:
			var head := _rig.head_position64()
			Origin.shift_to(head[0], head[1], head[2])
			_pose_body()
			assert_float(_head_in_body().distance_to(in_car)).is_less(0.01)
	assert_float(_rig.head_render().length()).is_less(1300.0)


## A snap turn in the cab turns the view about the head, which stays at its place in the car.
func test_a_snap_turn_in_the_cab_keeps_the_head_in_place() -> void:
	_bind()
	_rig.set_mode(XrRig.Mode.CAB)
	_rig.advance(_DT)
	var in_car := _head_in_body()
	var forward_before := _head_forward()
	_mock.set_axis(XrInput.RIGHT, XrInput.STICK, Vector2(0.9, 0.0))
	_rig.advance(_DT)
	assert_float(_head_in_body().distance_to(in_car)).is_less(0.001)
	assert_float(rad_to_deg(_head_forward().angle_to(forward_before))).is_equal_approx(30.0, 0.5)


## Acceptance 2: without a run the cab is refused with its key, and the panel's Cab button is disabled with the key's sentence.
func test_without_a_run_the_cab_is_disabled_with_its_key() -> void:
	assert_str(_rig.mode_refusal(XrRig.Mode.CAB)).is_equal(XrRig.CAB_NO_RUN)
	assert_bool(_rig.set_mode(XrRig.Mode.CAB)).is_false()
	assert_int(_rig.mode).is_equal(XrRig.Mode.NONE)
	_rig.advance(_DT)
	var cab := _rig.panel().ui().button("Cab")
	assert_bool(cab.disabled).is_true()
	assert_str(cab.tooltip_text).is_equal(XrRig.reason_text(XrRig.CAB_NO_RUN))
	assert_str(XrRig.reason_text(XrRig.CAB_NO_RUN)).is_not_empty()
	_bind()
	assert_str(_rig.mode_refusal(XrRig.Mode.CAB)).is_equal("")
	assert_bool(cab.disabled).is_false()
	# A run unbound while riding leaves the cab.
	_rig.set_mode(XrRig.Mode.CAB)
	_rig.bind_subject(null, null, null)
	assert_int(_rig.mode).is_equal(XrRig.Mode.NONE)


## In the cab, Station jump seeks the playback to the station.
func test_a_station_jump_in_the_cab_seeks_the_playback() -> void:
	_bind()
	_rig.set_mode(XrRig.Mode.CAB)
	_rig.station_jump(13450.0)
	assert_array(_playback.seeks).is_equal([13450.0])


## The headset does not draw the lead car's own body in the cab, as the desktop cab does not.
func test_the_cab_hides_the_lead_cars_body_from_the_headset() -> void:
	_bind()
	_rig.set_mode(XrRig.Mode.CAB)
	assert_int(_rig.camera().cull_mask & Car.BODY_LAYER).is_equal(0)
	_rig.set_mode(XrRig.Mode.NONE)
	assert_int(_rig.camera().cull_mask & Car.BODY_LAYER).is_equal(Car.BODY_LAYER)


# --- T-327: the desk's keys and the ride in front of the train -------------------------------------------------------------


## The pointing hand's trigger presses the key its ray is on, once a pull, with the ray ending there; a pull that measures elsewhere measures nothing here.
func test_the_trigger_presses_a_key_of_the_desk() -> void:
	_bind()
	_rig.set_mode(XrRig.Mode.CAB)
	var ride: CabRide = auto_free(CabRide.new())
	add_child(ride)
	ride.setup(func() -> Camera3D: return _rig.camera(), func() -> bool: return _rig.mode == XrRig.Mode.CAB, func() -> bool: return false, Callable())
	ride.bind(_trainset, null, null)
	_rig.set_desk(ride)
	_rig.advance(_DT)
	ride.advance(_DT)
	var lead := ride.cab()
	for id in CabSwitches.IDS:
		var key: Vector3 = lead.global_transform * lead.model().keys[id].origin
		var to_tracking := _rig.global_transform.affine_inverse()
		var hand := to_tracking * (lead.global_transform * (lead.model().keys[id].origin + Vector3(0.02, 0.45, 0.35)))
		var aim := Transform3D(Basis.looking_at(to_tracking * key - hand), hand)
		_mock.set_hand(XrInput.RIGHT, aim, aim)
		var before := ride.switches.position(id)
		_mock.set_button(XrInput.RIGHT, &"trigger_click", false)
		_rig.advance(_DT)
		assert_str(String(ride.pointed())).is_equal(String(id))
		assert_bool(_rig.pointer().on_panel()).is_true()
		assert_int(ride.switches.position(id)).is_equal(before)
		_mock.set_button(XrInput.RIGHT, &"trigger_click", true)
		_rig.advance(_DT)
		_rig.advance(_DT)
		assert_int(ride.switches.position(id)).append_failure_message(String(id)).is_equal((before + 1) % int(CabSwitches.POSITIONS[id]))
	_mock.set_button(XrInput.RIGHT, &"trigger_click", false)


## In front of the train the head rides at the front's point, with the whole train behind it, and a run is needed as in the cab.
func test_the_ride_in_front_has_the_train_behind_it() -> void:
	assert_bool(_rig.set_mode(XrRig.Mode.FRONT)).is_false()
	_bind()
	assert_bool(_rig.set_mode(XrRig.Mode.FRONT)).is_true()
	_rig.advance(_DT)
	assert_float(_head_in_body().distance_to(FrontCamera.front_offset(_SPEC))).is_less(0.01)
	assert_float(rad_to_deg(_head_forward().angle_to(-XrCabMode.body_transform(_trainset).basis.z))).is_less(1.0)
	assert_float(_head_in_body().z).is_less(-_SPEC["length_m"] * 0.5 - 1.0)
	assert_int(_rig.camera().cull_mask & Car.BODY_LAYER).is_equal(Car.BODY_LAYER)
	assert_that(_rig.panel().ui().viewpoint()).is_equal(XrPanelUi.FRONT)
	_rig.station_jump(500.0)
	assert_array(_playback.seeks).is_equal([500.0])
	_rig.set_mode(XrRig.Mode.CAB)
	_rig.advance(_DT)
	assert_float(_head_in_body().distance_to(_eye_in_body())).is_less(0.01)
