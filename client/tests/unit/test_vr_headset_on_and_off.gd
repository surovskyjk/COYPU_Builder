extends GdUnitTestSuite
## The headset between the desk and the head (T-313, before the first session), through [MockXRInterface]'s session states: VR entered with
## the headset on the desk begins anew once it is worn; a session the runtime ended goes on in the mode and at the place left; the train
## stands while the headset is off; and VR starts on the ground, not in mid-air, when the desktop camera is high above it.

const _DT := 1.0 / 90.0
const _DESK := Transform3D(Basis(Vector3(0.0, 0.4, 0.9165151), Vector3(0.0, 0.9165151, -0.4), Vector3(-1.0, 0.0, 0.0)), Vector3(0.6, 0.75, -0.4))
const _HEAD := Vector3(0.2, 1.7, 0.1)
const _LENGTH := 2000.0
const _SPEC := {
	"name": "Car", "length_m": 20.0, "width_m": 2.9, "height_m": 4.0, "floor_height_m": 1.1, "bogie_pivot_distance_m": 14.0,
	"bogie_wheelbase_m": 2.5, "wheel_diameter_m": 0.9, "mesh": null, "color": "#a0a0a0",
}


## Flat ground at `y`, only where `|x| <= half_width`.
class Ground extends XrPointingCollision:
	var y := 0.0
	var half_width := INF

	func cast(from: Vector3, to: Vector3) -> Dictionary:
		if from.y < y or to.y > y or from.y == to.y:
			return {}
		var at := from.lerp(to, (from.y - y) / (from.y - to.y))
		if absf(at.x) > half_width:
			return {}
		return {"position": at, "normal": Vector3.UP, "entity_id": "", "kind": "terrain", "distance": from.distance_to(at)}


class FakePlayback extends PlaybackController:
	var playing := false
	var car: Car
	var station := 500.0

	func is_bound() -> bool:
		return true

	func toggle() -> void:
		playing = not playing

	func is_playing() -> bool:
		return playing

	func rate() -> float:
		return 1.0

	func lead_station() -> float:
		return station

	func seek_station(s: float) -> void:
		station = s
		var pose := Transform3D(Basis(), Vector3(0.0, 0.0, -s))
		car.apply_pose(pose, pose, pose)


var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _mock: MockXRInterface
var _ground: Ground
var _playback: FakePlayback
var _trainset: TrainsetNode


func before_test() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.shift_to(0.0, 0.0, 0.0)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	Origin.bind_world(_world)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())
	_session.set_process(false)
	_session.welcome_on_enter = true
	_mock = MockXRInterface.register(true)
	_ground = Ground.new()
	add_child(_ground)
	_rig().set_collision(_ground)
	_trainset = TrainsetNode.build({"trainset_id": "headset", "cars": [_SPEC.duplicate()]})
	_world.add_child(_trainset)
	_playback = FakePlayback.new()
	_playback.car = _trainset.car(0)
	_playback.seek_station(500.0)
	add_child(_playback)
	_session.bind_subject(_trainset, _playback, _straight(0.0))
	_look(PackedFloat64Array([3.0, 1.0, -300.0]), 0.0, 2.0)
	_mock.set_head(Transform3D(Basis(), _HEAD))


func after_test() -> void:
	for node: Node in [_session, _viewport, _playback, _ground]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.bind_world(null)
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


## A straight line along -Z at the height `y`.
func _straight(y: float) -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "line", "row_count": 2, "station_start": 0.0, "station_end": _LENGTH}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, _LENGTH]), "position": PackedVector3Array([Vector3(0.0, y, 0.0), Vector3(0.0, y, -_LENGTH)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]), "roll": PackedFloat32Array([0.0, 0.0]),
		"pitch": PackedFloat32Array([0.0, 0.0]), "cant_mm": PackedFloat32Array([0.0, 0.0]), "curvature": PackedFloat32Array([0.0, 0.0]),
		"gradient": PackedFloat32Array([0.0, 0.0]), "elevation": PackedFloat32Array([0.0, 0.0]),
	}
	return AlignmentTable.from_envelope(envelope)


## The desktop's orbit camera looking at `focus` from `distance` away, `pitch_deg` as the orbit counts it.
func _look(focus: PackedFloat64Array, pitch_deg: float, distance: float, yaw := 0.6) -> void:
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(yaw, deg_to_rad(pitch_deg), distance)
	orbit.hold_at(focus)
	orbit.update(1000.0)
	orbit.update(1000.0)


func _rig() -> XrRig:
	return _session.rig()


func _enter() -> void:
	assert_bool(_session.enter()).is_true()
	_rig().set_process(false)


## Frames of the app: the session's, then the rig's.
func _frames(count: int) -> void:
	for i in count:
		_session._process(_DT)
		if _rig().active:
			_rig().advance(_DT)


## The runtime ends the session, and the leave it causes has run.
func _sleep() -> void:
	_mock.end_session()
	await get_tree().process_frame
	await get_tree().process_frame


func _away(a: PackedFloat64Array, b: PackedFloat64Array) -> float:
	return Origin.length64(Origin.diff64(a, b))


# --- worn or on the desk ---

## Entered with the headset on the desk, nothing is taken from its pose there. Worn, and the head calm, the user stands where the desktop
## camera was, facing as it did, at their own height, with the welcome before them. That comes once, and not again when the headset is
## taken off and put on while the session goes on.
func test_vr_entered_on_the_desk_begins_anew_when_the_headset_is_worn() -> void:
	_mock.set_focused(false)
	_mock.set_head(_DESK)
	var eye := Origin.render_to_base(_cameras.active_camera().global_position)
	var yaw := XrSession.yaw_of(_cameras.active_camera().global_basis)
	_enter()
	_frames(300)
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.OFF)
	assert_float(_rig().lift()).is_equal(0.0)
	_mock.set_focused(true)
	# On its way to the head: worn, but not calm.
	for i in 30:
		_mock.set_head(Transform3D(Basis(Vector3.UP, 0.05 * i), Vector3(0.6 - 0.013 * i, 0.75 + 0.03 * i, -0.4)))
		_frames(1)
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.OFF)
	var head := Transform3D(Basis(Vector3.UP, 1.9), _HEAD)
	_mock.set_head(head)
	_frames(int(XrRig.SETTLE_S / _DT) + 3)
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.WELCOME)
	assert_float(_rig().lift()).is_equal(0.0)
	var at := _rig().head_position64()
	assert_float(at[0]).is_equal_approx(eye[0], 1e-3)
	assert_float(at[2]).is_equal_approx(eye[2], 1e-3)
	assert_float(at[1]).is_equal_approx(eye[1] - XrSession.EYE_HEIGHT_M + _HEAD.y, 1e-3)
	assert_float(angle_difference(_rig().head_yaw(), yaw)).is_equal_approx(0.0, 1e-3)
	var to_panel := _rig().panel().transform.origin - head.origin
	assert_vector(to_panel).is_equal_approx(-head.basis.z * XrWristPanel.WELCOME_M, Vector3.ONE * 1e-3)
	_rig().guide().close(_rig())
	_mock.set_focused(false)
	_frames(5)
	_mock.set_head(Transform3D(Basis(), _HEAD + Vector3(1.0, 0.0, 0.0)))
	_mock.set_focused(true)
	_frames(200)
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.OFF)
	assert_float(_away(_rig().head_position64(), at)).is_greater(0.5)


## A head that never keeps still is taken after a while, so that the welcome always comes.
func test_a_restless_head_settles_after_a_while() -> void:
	_mock.set_focused(false)
	_enter()
	_frames(2)
	_mock.set_focused(true)
	for i in int(XrRig.SETTLE_MOST_S / _DT) + 3:
		_mock.set_head(Transform3D(Basis(), _HEAD + Vector3(0.05 * (i % 2), 0.0, 0.0)))
		_frames(1)
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.WELCOME)


## A seated user, whose lift moves the anchor, stands where VR was entered too, not aside by the head's place in the room.
func test_a_seated_user_stands_where_vr_was_entered() -> void:
	var settings := UserSettings.new()
	settings.set_xr_flag(&"seated", true)
	_rig().set_settings(settings)
	var eye := Origin.render_to_base(_cameras.active_camera().global_position)
	_mock.set_head(Transform3D(Basis(), Vector3(0.7, 1.1, -0.5)))
	_enter()
	_frames(1)
	var at := _rig().head_position64()
	assert_float(at[0]).is_equal_approx(eye[0], 1e-3)
	assert_float(at[2]).is_equal_approx(eye[2], 1e-3)
	assert_float(at[1]).is_equal_approx(eye[1] - XrSession.EYE_HEIGHT_M + XrRig.STANDING_EYE_M, 1e-3)


## The train stands when the headset is taken off, and does not start again by itself.
func test_the_train_stands_while_the_headset_is_off() -> void:
	_enter()
	_frames(1)
	_rig().set_mode(XrRig.Mode.CAB)
	_playback.playing = true
	_frames(3)
	assert_bool(_playback.playing).is_true()
	_mock.set_focused(false)
	_frames(2)
	assert_bool(_playback.playing).is_false()
	_mock.set_focused(true)
	_frames(5)
	assert_bool(_playback.playing).is_false()
	assert_bool(_session.is_in_vr()).is_true()
	_playback.playing = true
	await _sleep()
	assert_bool(_playback.playing).is_false()


# --- the session ends and comes back ---

## The walk goes on at the spot left and facing the same way, wherever the user now stands in the room, with the measurement still there.
func test_the_walk_goes_on_where_it_was() -> void:
	_enter()
	_frames(1)
	_rig().guide().close(_rig())
	_rig().set_mode(XrRig.Mode.WALK)
	_rig().walk().teleport_to(_rig(), PackedFloat64Array([12.0, 0.0, -640.0]))
	_rig().turn_about_head(1.1)
	_rig().set_measuring(true)
	for z: float in [-650.0, -655.0]:
		_rig().measure().press({"position": PackedFloat64Array([0.0, 0.0, z])})
	_frames(1)
	var before := _rig().head_position64()
	var yaw := _rig().head_yaw()
	await _sleep()
	assert_bool(_session.is_in_vr()).is_false()
	assert_bool(_session.is_suspended()).is_true()
	assert_bool(_rig().measure().is_visible_in_tree()).is_false()
	_mock.set_focused(false)
	_mock.set_head(_DESK)
	_mock.start_session()
	_enter()
	_frames(20)
	_mock.set_focused(true)
	_mock.set_head(Transform3D(Basis(Vector3.UP, -0.8), _HEAD + Vector3(-0.9, 0.0, 0.6)))
	_frames(60)
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	assert_float(_away(_rig().head_position64(), before)).is_less(0.005)
	assert_float(angle_difference(_rig().head_yaw(), yaw)).is_equal_approx(0.0, 1e-3)
	assert_bool(_rig().is_measuring()).is_true()
	assert_float(float(_rig().measure().result()["distance"])).is_equal_approx(5.0, 1e-6)
	assert_bool(_rig().measure().is_visible_in_tree()).is_true()
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.OFF)
	# The user's own leave keeps nothing: the next VR begins at the desktop camera.
	_session.leave()
	assert_bool(_session.is_suspended()).is_false()
	assert_bool(_rig().measure().has_measurement()).is_false()
	_enter()
	_frames(1)
	assert_int(_rig().mode).is_equal(XrRig.Mode.NONE)
	assert_float(_rig().head_position64()[2]).is_equal_approx(Origin.render_to_base(_cameras.active_camera().global_position)[2], 1e-3)


## The cab is entered again, and the table shows the same model, at the same scale and from the same side.
func test_the_cab_and_the_table_go_on() -> void:
	_enter()
	_frames(1)
	_rig().set_mode(XrRig.Mode.CAB)
	await _sleep()
	_mock.start_session()
	_enter()
	_frames(1)
	assert_int(_rig().mode).is_equal(XrRig.Mode.CAB)
	assert_vector(_rig().head_render()).is_equal_approx(XrCabMode.eye_transform(_trainset).origin, Vector3.ONE * 1e-3)
	_rig().set_mode(XrRig.Mode.TABLE)
	_rig().table_mode().set_view(_rig(), 2000.0, 0.9)
	_rig().table_mode().move_focus(_rig(), PackedFloat64Array([5.0, 0.0, -900.0]))
	var yaw := _rig().head_yaw()
	await _sleep()
	_mock.set_head(Transform3D(Basis(Vector3.UP, 0.7), _HEAD))
	_mock.start_session()
	_enter()
	_frames(1)
	assert_int(_rig().mode).is_equal(XrRig.Mode.TABLE)
	assert_float(_rig().table_mode().denominator()).is_equal_approx(2000.0, 1e-6)
	assert_float(_away(_rig().table_mode().focus(), PackedFloat64Array([5.0, 0.0, -900.0]))).is_less(1e-3)
	assert_float(angle_difference(_rig().head_yaw(), yaw)).is_equal_approx(0.0, 1e-3)


# --- where VR begins ---

## A camera near the ground is where the user stands. One high above it starts them on the ground at the place it looked at, facing the
## same way; under the camera when there is no ground there; and on the track where it runs.
func test_a_high_camera_starts_on_the_ground_it_looked_at() -> void:
	_look(PackedFloat64Array([40.0, 0.0, -500.0]), 45.0, 200.0)
	var eye := Origin.render_to_base(_cameras.active_camera().global_position)
	assert_float(eye[1]).is_greater(50.0)
	_enter()
	_frames(1)
	var at := _rig().head_position64()
	assert_float(_away(at, PackedFloat64Array([40.0, _HEAD.y, -500.0]))).is_less(0.01)
	assert_float(angle_difference(_rig().head_yaw(), XrSession.yaw_of(_cameras.active_camera().global_basis))).is_equal_approx(0.0, 1e-3)
	_session.leave()
	var low := PackedFloat64Array([40.0, 1.8, -500.0])
	assert_float(_away(_session.starting_place(low, eye), PackedFloat64Array([40.0, 1.8 - XrSession.EYE_HEIGHT_M, -500.0]))).is_less(1e-3)


func test_without_ground_there_vr_starts_under_the_camera_or_on_the_track() -> void:
	var high := PackedFloat64Array([20.0, 90.0, -400.0])
	var far := PackedFloat64Array([300.0, 0.0, -700.0])
	_ground.half_width = 100.0
	assert_float(_away(_session.starting_place(high, far), PackedFloat64Array([20.0, 0.0, -400.0]))).is_less(1e-3)
	# The track runs on a bank 6 m high where the camera looks.
	_session.bind_subject(_trainset, _playback, _straight(6.0))
	assert_float(_away(_session.starting_place(high, PackedFloat64Array([1.0, 6.0, -700.0])), PackedFloat64Array([1.0, 6.0, -700.0]))).is_less(1e-3)
	# A camera in a cab on that bank is no higher above the track than it was.
	var cab := PackedFloat64Array([0.5, 8.9, -700.0])
	assert_float(_away(_session.starting_place(cab, cab), PackedFloat64Array([0.5, 8.9 - XrSession.EYE_HEIGHT_M, -700.0]))).is_less(1e-3)
	# No ground at all: the track's nearest point.
	_ground.half_width = -1.0
	assert_float(_away(_session.starting_place(high, far), PackedFloat64Array([0.0, 6.0, -700.0]))).is_less(1e-3)
	_session.bind_subject(null, null, null)
	assert_float(_away(_session.starting_place(high, far), PackedFloat64Array([20.0, 88.4, -400.0]))).is_less(1e-3)


func test_a_camera_on_the_train_starts_beside_the_track_on_the_cameras_side() -> void:
	for side: float in [1.0, -1.0]:
		var eye := PackedFloat64Array([side * 60.0, 80.0, -400.0])
		var at := _session.starting_place(eye, PackedFloat64Array([0.4, 1.5, -700.0]))
		assert_float(_away(at, PackedFloat64Array([side * XrWalkMode.SIDE_M, 0.0, -700.0]))).is_less(1e-3)


# --- the cab's new places are no motion ---

func test_a_place_chosen_in_the_cab_and_recentre_darken_nothing() -> void:
	_enter()
	_frames(1)
	_rig().set_mode(XrRig.Mode.CAB)
	_frames(5)
	_rig().station_jump(1400.0)
	for i in 30:
		_frames(1)
		assert_float(_rig().comfort().strength()).is_equal(0.0)
	assert_float(_rig().head_position64()[2]).is_less(-1300.0)
	_mock.set_head(Transform3D(Basis(Vector3.UP, 0.4), _HEAD + Vector3(0.8, 0.0, 0.5)))
	_rig().recentre()
	for i in 30:
		_frames(1)
		assert_float(_rig().comfort().strength()).is_equal(0.0)
