extends GdUnitTestSuite
## The wrist panel (T-238 A, contract 1, acceptance 1), in VR through [MockXRInterface]: the right hand's ray aimed at each control's
## centre, with the trigger pressed and released, triggers it through the panel's [SubViewport]: Play starts the playback, the speed
## buttons change the rate, the number pad types a station, and Leave VR leaves. A ray outside the quad sends no event. The panel shows
## while the left palm faces the head and hides otherwise, and the left menu button pins it. The session's own VR wiring is checked here
## too: while in VR the track's level of detail is chosen from the head, not from the desktop rig's camera (a T-237 finding).

const _DT := 1.0 / 90.0
const _FOCUS := [2400.0, 12.0, -3100.0]
const _SHIFT := [2000.0, 0.0, -3000.0]
const _HEAD := Vector3(0.05, 1.6, 0.1)
## The left hand's grip in front of the chest, below the head.
const _GRIP_AT := Vector3(-0.12, 1.15, -0.3)


## A playback that is bound and keeps its own play state and rate, as the transport does.
class FakePlayback extends PlaybackController:
	var playing := false
	var rate_index := 2

	func is_bound() -> bool:
		return true

	func lead_station() -> float:
		return 15433.0

	func current_speed() -> float:
		return 20.0

	func toggle() -> void:
		playing = not playing

	func is_playing() -> bool:
		return playing

	func faster() -> void:
		rate_index = mini(rate_index + 1, RATES.size() - 1)

	func slower() -> void:
		rate_index = maxi(rate_index - 1, 0)

	func rate() -> float:
		return RATES[rate_index]


## A corridor that records where its level of detail was chosen from.
class LodProbe extends TrackCorridor:
	var seen := Vector3(INF, INF, INF)

	func update_lod(camera_position: Vector3) -> void:
		seen = camera_position


var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _mock: MockXRInterface
var _playback: FakePlayback
var _stations: Array[float] = []


func before_test() -> void:
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_world.name = "World"
	_viewport.add_child(_world)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())
	_mock = MockXRInterface.register(true)
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(-0.6, deg_to_rad(-25.0), 150.0)
	orbit.hold_at(PackedFloat64Array(_FOCUS))
	orbit.update(1000.0)
	_mock.set_head(Transform3D(Basis(), _HEAD))
	assert_bool(_session.enter()).is_true()
	_rig().active = false
	_playback = FakePlayback.new()
	add_child(_playback)
	_session.bind_subject(null, _playback, null)
	_stations.clear()
	_rig().panel().ui().station_entered.connect(func(s: float) -> void: _stations.append(s))
	_palm(true)
	_aim_away()
	_rig().advance(_DT)
	await get_tree().process_frame
	await get_tree().process_frame


func after_test() -> void:
	for node: Node in [_session, _viewport, _playback]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _rig() -> XrRig:
	return _session.rig()


func _panel() -> XrWristPanel:
	return _rig().panel()


## The left grip with its palm (+X) turned to the head, or away from it.
func _palm(facing: bool) -> void:
	var to_head := (_HEAD - _GRIP_AT).normalized()
	var x := to_head if facing else -to_head
	var y := (Vector3.UP - x * x.dot(Vector3.UP)).normalized()
	var grip := Transform3D(Basis(x, y, x.cross(y)), _GRIP_AT)
	_mock.set_hand(XrInput.LEFT, grip, grip)


## The right hand's aim pose at `from`, pointing along `direction` (the tracking space).
func _aim(from: Vector3, direction: Vector3) -> void:
	var aim := Transform3D(Basis.looking_at(direction, Vector3.UP), from)
	_mock.set_hand(XrInput.RIGHT, aim, aim)


func _aim_away() -> void:
	_aim(Vector3(0.25, 1.2, -0.3), Vector3(0.3, -0.2, -1.0))


## The right hand's ray aimed at the centre of the control `control_name`, from 0.3 m in front of the panel.
func _aim_at(control_name: String) -> void:
	_panel().ui().reveal(control_name)
	var pixel := _panel().ui().centre_of(control_name)
	var on_panel := _panel().point_of(pixel)
	var normal := _panel().transform.basis.z.normalized()
	_aim(on_panel + normal * 0.3, -normal)


func _trigger(pressed: bool) -> void:
	_mock.set_button(XrInput.RIGHT, &"trigger_click", pressed)


## Aims at the control, then presses and releases the trigger, a frame each.
func _press(control_name: String) -> void:
	_aim_at(control_name)
	_rig().advance(_DT)
	_trigger(true)
	_rig().advance(_DT)
	_trigger(false)
	_rig().advance(_DT)


## Acceptance 1: Play starts the playback, and the button then says Pause.
func test_play_starts_the_playback() -> void:
	var play := _panel().ui().button("Play")
	var text_before := play.text
	_press("Play")
	assert_bool(_playback.is_playing()).is_true()
	assert_str(play.text).is_not_equal(text_before)
	_press("Play")
	assert_bool(_playback.is_playing()).is_false()


## Acceptance 1: the speed buttons change the rate, and the panel shows the current rate.
func test_the_speed_buttons_change_the_rate() -> void:
	_press("Faster")
	assert_float(_playback.rate()).is_equal(2.0)
	assert_str(_panel().ui().rate_text()).is_equal(Fmt.number(2.0, -1) + "×")
	_press("Slower")
	_press("Slower")
	assert_float(_playback.rate()).is_equal(0.5)
	assert_str(_panel().ui().rate_text()).is_equal(Fmt.number(0.5, -1) + "×")


## The page Place shows where the bound run's train is, and its speed (T-355).
func test_the_page_shows_the_train_of_the_run() -> void:
	assert_float(_panel().ui().place_shown()).is_equal(15433.0)
	var shown: Label = _panel().ui().find_child("TrainText", true, false)
	assert_str(shown.text).contains("72 km/h").contains(Fmt.station(15433.0))


## The number pad types a chainage in km, and Go asks for that station in metres.
func test_the_number_pad_types_a_station_and_go_jumps_to_it() -> void:
	_panel().ui().show_page(XrPanelUi.KEYPAD)
	await get_tree().process_frame
	await get_tree().process_frame
	for key: String in ["Key1", "Key3", "KeyPoint", "Key4", "Key5", "Key9", "Back"]:
		_press(key)
	assert_str(_panel().ui().entry()).is_equal("13.45")
	_press("Go")
	assert_int(_stations.size()).is_equal(1)
	assert_float(_stations[0]).is_equal_approx(13450.0, 1e-6)
	assert_str(_panel().ui().entry()).is_equal("")


## The panel, the ray on it and its dot are drawn over everything, in that order: the ray meets the panel behind a wall too, so it must be
## seen there. A controller held before the panel is drawn over it, one beside it as before.
func test_the_panel_the_ray_and_the_dot_are_drawn_over_everything_in_order() -> void:
	var last := 0
	for node: MeshInstance3D in [_panel().get_node("Quad"), _rig().pointer().get_node("Line"), _rig().pointer().get_node("Dot")]:
		var material := node.material_override as BaseMaterial3D
		assert_bool(material.no_depth_test).override_failure_message(node.name).is_true()
		assert_int(material.render_priority).override_failure_message(node.name).is_greater(last)
		last = material.render_priority
	var hand := _rig().hand_model(XrInput.RIGHT).material_override as ShaderMaterial
	var panel := _panel().transform
	_aim(panel.origin + panel.basis.z.normalized() * 0.15, Vector3.FORWARD)
	_rig().advance(_DT)
	assert_int(hand.render_priority).is_equal(XrHandModel.BEFORE_PANEL)
	assert_int(XrHandModel.BEFORE_PANEL).is_between(int(_panel().get_node("Quad").material_override.render_priority) + 1, last - 2)
	for away: Vector3 in [panel.basis.z.normalized() * 0.15 + panel.basis.x.normalized() * 0.6, panel.basis.z.normalized() * -0.15]:
		_aim(panel.origin + away, Vector3.FORWARD)
		_rig().advance(_DT)
		assert_int(hand.render_priority).is_equal(0)


## The panel's button closes a panel that only the palm shows, as it closes any other, and then opens it.
func test_the_button_closes_a_panel_shown_by_the_palm() -> void:
	_rig().panel().to_wrist()
	_palm(false)
	_rig().advance(_DT)
	_palm(true)
	_rig().advance(_DT)
	assert_bool(_panel().visible).is_true()
	for shown: bool in [false, true, false]:
		_mock.set_button(XrInput.LEFT, &"by_button", true)
		_rig().advance(_DT)
		_mock.set_button(XrInput.LEFT, &"by_button", false)
		_rig().advance(_DT)
		assert_bool(_panel().visible).is_equal(shown)


## Acceptance 1: Leave VR leaves.
func test_leave_vr_leaves() -> void:
	assert_bool(_session.is_in_vr()).is_true()
	_press("LeaveVr")
	assert_bool(_session.is_in_vr()).is_false()


## Walk from the panel enters the walkthrough; Cab is disabled without a consist, so pressing it does nothing.
func test_the_viewpoint_buttons_switch_the_mode() -> void:
	_press("Cab")
	assert_int(_rig().mode).is_equal(XrRig.Mode.NONE)
	_press("Walk")
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	assert_str(String(_panel().ui().viewpoint())).is_equal("walk")


## Acceptance 1: a ray outside the quad sends no event, and one inside does.
func test_a_ray_outside_the_quad_sends_no_event() -> void:
	var before := _panel().event_count()
	var pixel := Vector2(XrPanelUi.SIZE_PX.x + 40.0, XrPanelUi.SIZE_PX.y * 0.5)
	var beside := _panel().point_of(pixel)
	var normal := _panel().transform.basis.z.normalized()
	_aim(beside + normal * 0.3, -normal)
	_trigger(true)
	_rig().advance(_DT)
	_trigger(false)
	_rig().advance(_DT)
	assert_int(_panel().event_count()).is_equal(before)
	assert_bool(_rig().pointer().on_panel()).is_false()
	_aim_at("Play")
	_rig().advance(_DT)
	assert_int(_panel().event_count()).is_greater(before)
	assert_bool(_rig().pointer().on_panel()).is_true()


## Acceptance 1: the panel shows while the left palm faces the head and hides otherwise; the menu button pins it.
func test_the_panel_shows_while_the_palm_faces_the_head() -> void:
	assert_bool(_panel().visible).is_true()
	_palm(false)
	_rig().advance(_DT)
	assert_bool(_panel().visible).is_false()
	_mock.set_button(XrInput.LEFT, &"menu_button", true)
	_rig().advance(_DT)
	_mock.set_button(XrInput.LEFT, &"menu_button", false)
	_rig().advance(_DT)
	assert_bool(_panel().visible).is_true()
	assert_bool(_panel().is_pinned()).is_true()
	# The panel faces the head.
	var to_head := (_HEAD - _panel().transform.origin).normalized()
	assert_float(_panel().transform.basis.z.normalized().dot(to_head)).is_greater(0.999)


## The panel is a quad of 0.32 × 0.24 m showing a viewport of 1024 × 768 px, and the timing line reads the monitor's last second.
func test_the_panel_size_and_the_timing_line() -> void:
	assert_vector((_panel().get_node("Quad") as MeshInstance3D).mesh.get_aabb().size).is_equal_approx(Vector3(0.32, 0.24, 0.0), Vector3.ONE * 1e-6)
	assert_vector(Vector2(_panel().viewport().size)).is_equal(Vector2(1024, 768))
	_panel().ui().set_timing({"gpu_ms": 7.25, "cpu_main_ms": 3.0, "cpu_render_ms": 4.5})
	assert_str(_panel().ui().timing_text()).contains(Fmt.number(7.25, 1)).contains(Fmt.number(4.5, 1))


## While in VR the camera manager chooses the track's level of detail from the head; after leaving, from its own rig's camera again.
func test_in_vr_the_track_detail_follows_the_head() -> void:
	var probe: LodProbe = auto_free(LodProbe.new())
	_cameras._corridor = probe
	_mock.set_head(Transform3D(Basis(), _HEAD + Vector3(40.0, 0.0, -25.0)))
	_rig().advance(_DT)
	_cameras._process(0.0)
	assert_vector(probe.seen).is_equal_approx(_rig().head_render(), Vector3.ONE * 1e-4)
	assert_float(probe.seen.distance_to(_cameras.active_camera().global_position)).is_greater(10.0)
	_session.leave()
	_cameras._process(0.0)
	assert_vector(probe.seen).is_equal_approx(_cameras.active_camera().global_position, Vector3.ONE * 1e-4)
	_cameras._corridor = null
