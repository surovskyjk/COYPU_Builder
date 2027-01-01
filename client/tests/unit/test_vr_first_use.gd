extends GdUnitTestSuite
## VR that explains itself (T-313, acceptance 1), through [MockXRInterface]: the welcome and the five steps of Show me how, which each wait
## for the user's own act; the labels' life; every button of [XrActions] doing what its row says, in the hands of a right- and a
## left-handed user; the angles of the panel's targets and texts; the vibrations; a jump's facing and its refusals, the train among them;
## and the one way back in every mode, for a standing and a seated user.

const _DT := 1.0 / 90.0
const _HEAD := Vector3(0.05, 1.6, 0.1)
const _GRIP := Vector3(0.12, 1.15, -0.3)
const _AIM := Vector3(0.25, 1.2, -0.3)
const _LENGTH := 2000.0
const _SETTINGS := "user://vr_first_use_settings.cfg"
const _SPEC := {
	"name": "Car", "length_m": 20.0, "width_m": 2.9, "height_m": 4.0, "floor_height_m": 1.1, "bogie_pivot_distance_m": 14.0,
	"bogie_wheelbase_m": 2.5, "wheel_diameter_m": 0.9, "mesh": null, "color": "#a0a0a0",
}


## Flat ground at `y`, with a wall of ground missing where `|x| < hole`.
class Ground extends XrPointingCollision:
	var y := 0.0
	var kind := "terrain"
	var normal := Vector3.UP
	var present := true

	func cast(from: Vector3, to: Vector3) -> Dictionary:
		if not present or from.y < y or to.y > y or from.y == to.y:
			return {}
		var at := from.lerp(to, (from.y - y) / (from.y - to.y))
		return {"position": at, "normal": normal, "entity_id": "", "kind": kind, "distance": from.distance_to(at)}


class FakePlayback extends PlaybackController:
	var playing := false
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


var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _settings: UserSettings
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
	_settings = UserSettings.new(_SETTINGS)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, _settings)
	_session.set_args_seam(PackedStringArray())
	_session.set_process(false)
	_mock = MockXRInterface.register(true)
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(0.0, deg_to_rad(30.0), 60.0)
	orbit.hold_at(PackedFloat64Array([30.0, 5.0, -500.0]))
	orbit.update(1000.0)
	_ground = Ground.new()
	add_child(_ground)
	_rig().set_collision(_ground)
	_trainset = TrainsetNode.build({"trainset_id": "first-use", "cars": [_SPEC.duplicate()]})
	_world.add_child(_trainset)
	var pose := Transform3D(Basis(), Vector3(0.0, 0.0, -490.0))
	_trainset.car(0).apply_pose(pose, pose, pose)
	_playback = FakePlayback.new()
	add_child(_playback)
	_session.bind_subject(_trainset, _playback, _straight())
	_mock.set_head(Transform3D(Basis(), _HEAD))
	_rest()


func after_test() -> void:
	if FileAccess.file_exists(_SETTINGS):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(_SETTINGS))
	for node: Node in [_session, _viewport, _playback, _ground]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Origin.bind_world(null)
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	TranslationServer.set_locale("en")


func _straight() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "line", "row_count": 2, "station_start": 0.0, "station_end": _LENGTH}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, _LENGTH]), "position": PackedVector3Array([Vector3.ZERO, Vector3(0.0, 0.0, -_LENGTH)]),
		"rotation": PackedFloat32Array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]), "roll": PackedFloat32Array([0.0, 0.0]),
		"pitch": PackedFloat32Array([0.0, 0.0]), "cant_mm": PackedFloat32Array([0.0, 0.0]), "curvature": PackedFloat32Array([0.0, 0.0]),
		"gradient": PackedFloat32Array([0.0, 0.0]), "elevation": PackedFloat32Array([0.0, 0.0]),
	}
	return AlignmentTable.from_envelope(envelope)


func _rig() -> XrRig:
	return _session.rig()


func _ui() -> XrPanelUi:
	return _rig().panel().ui()


func _enter(welcome := false) -> void:
	_session.welcome_on_enter = welcome
	assert_bool(_session.enter()).is_true()
	_rig().set_process(false)
	_frames(1)


func _frames(count: int, delta := _DT) -> void:
	for i in count:
		_rig().advance(delta)


## Both hands at rest: neither palm faces the head, and the head does not look at them.
func _rest() -> void:
	for side in XrInput.SIDES:
		var across := -1.0 if side == XrInput.LEFT else 1.0
		var pose := Transform3D(Basis(), Vector3(across * 0.35, 0.75, -0.1))
		_mock.set_hand(side, pose, pose)


func _press(side: StringName, button: StringName, frames := 1, delta := _DT) -> void:
	_mock.set_button(side, button, true)
	_frames(frames, delta)
	_mock.set_button(side, button, false)
	_frames(1)


func _stick(side: StringName, value: Vector2, frames := 1) -> void:
	_mock.set_axis(side, XrInput.STICK, value)
	_frames(frames)


## The ray of `side` on the button `button_name` of the panel, and the trigger pressed and let go.
func _press_on_panel(button_name: String, side := XrInput.RIGHT) -> void:
	_ui().reveal(button_name)
	await get_tree().process_frame
	var panel := _rig().panel()
	var target := panel.point_of(_ui().centre_of(button_name))
	var normal := panel.transform.basis.z.normalized()
	var aim := Transform3D(Basis.looking_at(-normal, Vector3.UP), target + normal * 0.3)
	_mock.set_hand(side, aim, aim)
	_frames(1)
	_press(side, &"trigger_click")


func _aim_down(side := XrInput.RIGHT, pitch_deg := -30.0) -> void:
	var aim := Transform3D(Basis(Vector3.RIGHT, deg_to_rad(pitch_deg)), _AIM)
	_mock.set_hand(side, aim, aim)


## The head's floor point relative to the ground under it.
func _eyes_above_ground() -> float:
	return _rig().head_position64()[1] - _ground.y


# --- the welcome and the five steps ---

func test_entering_shows_the_welcome_in_front_at_eye_height() -> void:
	_enter(true)
	var panel := _rig().panel()
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.WELCOME)
	assert_bool(panel.visible).is_true()
	assert_bool(_ui().guide_pages().is_welcome()).is_true()
	assert_vector(panel.transform.origin).is_equal_approx(_HEAD + Vector3(0.0, 0.0, -1.5), Vector3.ONE * 1e-4)
	assert_float(panel.transform.basis.z.normalized().dot(Vector3.BACK)).is_greater(0.999)


func test_the_welcomes_ways_go_where_they_say_and_close_it() -> void:
	for way: Array in [["WelcomeCab", XrRig.Mode.CAB], ["WelcomeWalk", XrRig.Mode.WALK], ["WelcomeTable", XrRig.Mode.TABLE],
			["WelcomeClose", XrRig.Mode.NONE]]:
		_enter(true)
		await _press_on_panel(way[0])
		assert_int(_rig().mode).override_failure_message(way[0]).is_equal(way[1])
		assert_bool(_rig().guide().is_open()).is_false()
		_rest()
		_frames(1)
		assert_bool(_rig().panel().visible).is_false()
		_session.leave()


## Without a run the cab cannot be entered, and the welcome says why under the ways.
func test_the_welcome_says_why_the_cab_is_closed() -> void:
	_session.bind_subject(null, null, null)
	_enter(true)
	assert_bool(_ui().button("WelcomeCab").disabled).is_true()
	assert_str((_ui().guide_pages().find_child("CabNote", true, false) as Label).text).is_equal(XrRig.reason_text(XrRig.CAB_NO_RUN))


## The five steps, each done by the user's own act, and none before it.
func test_the_five_steps_each_wait_for_the_users_act() -> void:
	_enter(true)
	await _press_on_panel("WelcomeShow")
	var guide := _rig().guide()
	var done := func() -> void: _frames(1, XrGuide.DONE_S + 0.1)
	assert_int(guide.state()).is_equal(XrGuide.State.STEPS)
	assert_int(guide.step()).is_equal(XrGuide.Step.PRESS)
	_frames(60)
	assert_int(guide.step()).is_equal(XrGuide.Step.PRESS)
	await _press_on_panel("TryMe")
	done.call()
	assert_int(guide.step()).is_equal(XrGuide.Step.MOVE)
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	_rest()
	_frames(200)
	assert_int(guide.step()).is_equal(XrGuide.Step.MOVE)
	_aim_down()
	_stick(XrInput.RIGHT, Vector2(0.0, 1.0), 3)
	_stick(XrInput.RIGHT, Vector2.ZERO, 2)
	done.call()
	assert_int(guide.step()).is_equal(XrGuide.Step.TURN)
	_frames(60)
	assert_int(guide.step()).is_equal(XrGuide.Step.TURN)
	_stick(XrInput.RIGHT, Vector2(1.0, 0.0), 2)
	_stick(XrInput.RIGHT, Vector2.ZERO, 2)
	done.call()
	assert_int(guide.step()).is_equal(XrGuide.Step.PANEL)
	_rest()
	_press(XrInput.LEFT, &"menu_button", 2)
	assert_bool(_rig().panel().visible).is_false()
	assert_int(guide.step()).is_equal(XrGuide.Step.PANEL)
	_press(XrInput.LEFT, &"by_button", 2)
	assert_bool(_rig().panel().visible).is_true()
	done.call()
	assert_int(guide.step()).is_equal(XrGuide.Step.TABLE)
	assert_int(_rig().mode).is_equal(XrRig.Mode.TABLE)
	for side in XrInput.SIDES:
		_mock.set_button(side, &"grip_click", true)
	_frames(2)
	for step in 10:
		for side in XrInput.SIDES:
			var at := Vector3((-1.0 if side == XrInput.LEFT else 1.0) * (0.35 + 0.02 * step), 0.75, -0.1)
			_mock.set_hand(side, Transform3D(Basis(), at), Transform3D(Basis(), at))
		_frames(1)
	done.call()
	assert_int(guide.state()).is_equal(XrGuide.State.WELCOME)
	assert_bool(_settings.xr_flag(&"guide_offered")).is_true()


func test_every_step_can_be_skipped_and_the_whole_ended() -> void:
	_enter(true)
	_ui().button("WelcomeShow").pressed.emit()
	for index in XrGuide.STEP_COUNT:
		assert_int(_rig().guide().step()).is_equal(index)
		assert_str(_ui().guide_pages().step_text()).is_not_empty()
		_ui().button("StepSkip").pressed.emit()
		_frames(1)
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.WELCOME)
	_ui().button("WelcomeShow").pressed.emit()
	_ui().button("StepEnd").pressed.emit()
	assert_bool(_rig().guide().is_open()).is_false()


## Offered once: the first welcome marks Show me how, a later one does not, and Help keeps it.
func test_show_me_how_is_offered_once_and_stays_on_help() -> void:
	_enter(true)
	assert_bool(bool(_ui().button("WelcomeShow").get_meta(&"chosen", false))).is_true()
	_press(XrInput.LEFT, &"by_button", 2)
	assert_bool(_rig().guide().is_open()).is_false()
	_session.leave()
	_enter(true)
	assert_bool(bool(_ui().button("WelcomeShow").get_meta(&"chosen", false))).is_false()
	_ui().button("ShowMe").pressed.emit()
	assert_int(_rig().guide().state()).is_equal(XrGuide.State.STEPS)


# --- the hands and the labels ---

## The controllers stand at their grip poses, a pressed button lights up and moves, and one that is not seen fades out with a sentence.
func test_the_controllers_follow_the_hands_and_fade_without_tracking() -> void:
	_enter()
	var model := _rig().hand_model(XrInput.RIGHT)
	_frames(60)
	assert_bool(model.visible).is_true()
	assert_float(model.shown()).is_equal(1.0)
	assert_vector(model.transform.origin).is_equal_approx(Vector3(0.35, 0.75, -0.1), Vector3.ONE * 1e-5)
	assert_float(model.glow_of(XrActions.TRIGGER)).is_equal(0.0)
	_mock.set_float(XrInput.RIGHT, &"trigger", 0.6)
	_frames(1)
	assert_float(model.glow_of(XrActions.TRIGGER)).is_equal_approx(0.6, 1e-5)
	assert_str(_ui().status_text()).is_empty()
	_mock.lose_hand(XrInput.RIGHT)
	_frames(int(XrHandModel.FADE_S / _DT * 0.5))
	assert_float(model.shown()).is_between(0.2, 0.8)
	_frames(60)
	assert_bool(model.visible).is_false()
	assert_str(_ui().status_text()).is_equal(XrRig.tracking_text()).is_not_empty()
	assert_bool(_rig().labels().is_shown(XrInput.RIGHT)).is_false()


## The runtime's own models are asked for only where the engine offers them: never with the scripted interface. A side the runtime draws
## hides the neutral model.
func test_the_runtimes_models_replace_the_neutral_ones() -> void:
	_enter()
	assert_bool(XrRuntimeModels.offered(_mock)).is_false()
	assert_int(_rig().runtime_models().get_child_count()).is_equal(0)
	_frames(5)
	var model := _runtime_model(XrInput.LEFT, ["left_controller", "trigger", "SqueezeGrip", "thumbstick_root", "x_button", "button_y", "menu"])
	_rig().runtime_models().count(XrInput.LEFT, 1, model)
	_frames(1)
	assert_bool(_rig().hand_model(XrInput.LEFT).visible).is_false()
	assert_bool(_rig().hand_model(XrInput.RIGHT).visible).is_true()
	assert_bool(model.visible).is_true()


## A label's line ends on the button that is drawn, wherever the runtime's model has it and however the hand is held (T-326).
func test_a_label_points_at_the_runtimes_button() -> void:
	_enter()
	var names := ["trigger", "SqueezeGrip", "thumbstick_root", "a_button", "button_b"]
	var model := _runtime_model(XrInput.RIGHT, names)
	_rig().runtime_models().count(XrInput.RIGHT, 1, model)
	for pose: Transform3D in [Transform3D(Basis(), Vector3(0.2, 1.2, -0.3)), Transform3D(Basis(Vector3.UP, 1.1), Vector3(-0.4, 1.0, 0.2))]:
		model.transform = pose
		_frames(1)
		for index in names.size():
			var control: StringName = [XrActions.TRIGGER, XrActions.GRIP, XrActions.STICK, XrActions.LOWER, XrActions.UPPER][index]
			assert_vector(_rig().hand_model(XrInput.RIGHT).anchor_of(control)).is_equal_approx(pose * _part_at(index), Vector3.ONE * 1e-4)
	# It goes: our own controller is drawn, and its own places hold again.
	_rig().runtime_models().count(XrInput.RIGHT, -1, model)
	_frames(1)
	assert_bool(_rig().hand_model(XrInput.RIGHT).visible).is_true()
	assert_dict(_rig().hand_model(XrInput.RIGHT).places).is_empty()


## A model that does not say where its buttons are is not drawn: a label would miss them.
func test_a_model_without_named_buttons_gives_way_to_our_own() -> void:
	_enter()
	var model := _runtime_model(XrInput.RIGHT, ["trigger", "SqueezeGrip", "thumbstick_root", "mesh_04", "button_b"])
	_rig().runtime_models().count(XrInput.RIGHT, 1, model)
	_frames(1)
	assert_bool(model.visible).is_false()
	assert_bool(_rig().hand_model(XrInput.RIGHT).visible).is_true()


## A model that is put together a little after it was announced is taken then.
func test_a_model_that_comes_in_parts_is_waited_for() -> void:
	_enter()
	var root := _runtime_model(XrInput.RIGHT, [])
	_rig().runtime_models().count(XrInput.RIGHT, 1, root)
	_frames(3)
	assert_bool(_rig().hand_model(XrInput.RIGHT).visible).is_true()
	var whole := _runtime_model(XrInput.RIGHT, ["trigger", "SqueezeGrip", "thumbstick_root", "a_button", "button_b"])
	whole.reparent(root)
	_frames(2)
	assert_bool(root.visible).is_true()
	assert_bool(_rig().hand_model(XrInput.RIGHT).visible).is_false()


func test_the_names_of_a_models_parts() -> void:
	for name: String in ["ButtonA", "a_button", "button.a"]:
		assert_str(String(XrRuntimeModels.control_named(name, XrInput.RIGHT))).is_equal(String(XrActions.LOWER))
	for name: String in ["base", "a_trigger", "touchpad", "strap", "x_button"]:
		assert_str(String(XrRuntimeModels.control_named(name, XrInput.RIGHT))).is_empty()


## A model as the runtime gives it: parts with a mesh off their own origin, not where our controller has its buttons.
func _runtime_model(side: StringName, parts: Array) -> Node3D:
	var root := Node3D.new()
	_rig().runtime_models().add_child(root)
	for index in parts.size():
		var part := Node3D.new()
		part.name = parts[index]
		root.add_child(part)
		var drawn := MeshInstance3D.new()
		var box := BoxMesh.new()
		box.size = Vector3.ONE * 0.01
		drawn.mesh = box
		drawn.position = _part_at(index)
		part.add_child(drawn)
	return root


static func _part_at(index: int) -> Vector3:
	return Vector3(0.03 * index, 0.05, 0.1)


## The labels' life: the first 20 s of a mode, then only while the user looks at a raised controller for half a second, or with Help.
func test_the_labels_show_at_first_then_on_a_look_then_with_help() -> void:
	_enter()
	var labels := _rig().labels()
	assert_bool(labels.is_shown(XrInput.LEFT)).is_true()
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_true()
	_frames(19, 1.0)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_true()
	_frames(2, 1.0)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_false()
	# A controller raised before the eyes, looked at.
	var raised := Transform3D(Basis(), _HEAD + Vector3(0.02, -0.03, -0.4))
	_mock.set_hand(XrInput.RIGHT, raised, raised)
	_frames(4, 0.1)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_false()
	_frames(2, 0.1)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_true()
	assert_bool(labels.is_shown(XrInput.LEFT)).is_false()
	_rest()
	_frames(6, 0.1)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_false()
	# Another mode shows them again, and Help keeps them.
	_rig().set_mode(XrRig.Mode.WALK)
	_frames(1)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_true()
	_frames(25, 1.0)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_false()
	_press(XrInput.LEFT, &"ax_button")
	_frames(25, 1.0)
	assert_bool(labels.is_shown(XrInput.RIGHT)).is_true()


## X hides the labels in the first seconds too, also while the user looks at the controller to find X, and a later look brings them back.
func test_help_hides_the_labels_of_the_first_seconds() -> void:
	_enter()
	var labels := _rig().labels()
	var raised := Transform3D(Basis(), _HEAD + Vector3(0.02, -0.03, -0.4))
	_mock.set_hand(XrInput.LEFT, raised, raised)
	_frames(10, 0.1)
	assert_bool(labels.is_shown(XrInput.LEFT) and labels.is_shown(XrInput.RIGHT)).is_true()
	_press(XrInput.LEFT, &"ax_button")
	_frames(20, 0.1)
	assert_bool(labels.is_shown(XrInput.LEFT) or labels.is_shown(XrInput.RIGHT)).is_false()
	assert_bool(_settings.xr_flag(&"labels")).is_false()
	_rest()
	_frames(2, 0.1)
	_mock.set_hand(XrInput.LEFT, raised, raised)
	_frames(7, 0.1)
	assert_bool(labels.is_shown(XrInput.LEFT)).is_true()


## The labels are the table's rows of the present mode, on both hands, and Help lists the same.
func test_the_labels_and_help_are_the_tables_rows() -> void:
	_enter()
	for mode: XrRig.Mode in [XrRig.Mode.NONE, XrRig.Mode.WALK, XrRig.Mode.CAB, XrRig.Mode.TABLE]:
		_rig().set_mode(mode)
		_frames(1)
		for side in XrInput.SIDES:
			var rows := XrActions.rows(mode, side, XrInput.RIGHT)
			var wanted := PackedStringArray(rows.map(func(row: Dictionary) -> String: return XrActions.label(row["id"])))
			assert_array(Array(_rig().labels().texts(side))).is_equal(Array(wanted))
			for row in rows:
				assert_str(_ui().help_text(side)).contains(XrActions.sentence(row["id"]))


## A hand at the edge of the view has its labels on the inner side, so that they stay in sight, and one before the eyes on the outer side.
func test_the_labels_stay_in_sight_at_the_edge_of_the_view() -> void:
	_enter()
	for degrees: Array in [[5.0, false], [21.0, false], [28.0, true], [21.0, true], [5.0, false]]:
		var pose := Transform3D(Basis(), _HEAD + Vector3(tan(deg_to_rad(degrees[0])) * 0.5, -0.3, -0.5))
		_mock.set_hand(XrInput.RIGHT, pose, pose)
		_frames(1)
		assert_bool(_rig().labels().is_inner(XrInput.RIGHT)).override_failure_message("at %s°" % degrees[0]).is_equal(degrees[1])


## A label's text is at least 1° high at any distance of the hand, and larger with the user's text size.
func test_a_labels_text_is_large_enough_at_any_distance() -> void:
	var labels: XrButtonLabels = auto_free(XrButtonLabels.new())
	for distance: float in [0.3, 0.5, 0.8]:
		assert_float(rad_to_deg(2.0 * atan(labels.line_height(distance) * 0.5 / distance))).is_greater_equal(XrPanelStyle.TEXT_DEG)
	var before := labels.line_height(0.5)
	labels.text_scale = 1.4
	assert_float(labels.line_height(0.5)).is_greater(before * 1.3)


## The limit of 40 draw calls (T-313, Limits): the surfaces of every visible node the hands, the labels, the ray and the panel draw, a
## label's outline counted as one more, in every mode with Help on.
func test_the_hands_labels_and_panel_stay_within_their_draw_calls() -> void:
	_enter()
	_rig().labels().always = true
	for mode: XrRig.Mode in [XrRig.Mode.WALK, XrRig.Mode.CAB, XrRig.Mode.TABLE]:
		_rig().set_mode(mode)
		_rig().panel().place_in_room(Transform3D(Basis(), _HEAD))
		_frames(2)
		var draws := 0
		for node: Node in _rig().find_children("*", "VisualInstance3D", true, false):
			if not (node as VisualInstance3D).is_visible_in_tree():
				continue
			if node is Label3D:
				draws += 1 if (node as Label3D).outline_size == 0 else 2
			elif node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
				draws += (node as MeshInstance3D).mesh.get_surface_count()
		assert_int(draws).override_failure_message("mode %d: %d draws" % [mode, draws]).is_between(8, 40)


# --- what each button does ---

## Acceptance 1: each action of the table is used in its modes: the button on the hand the table names does what the row says, for a
## right-handed and a left-handed user.
func test_every_action_of_the_table_works(left_handed: bool, test_parameters := [[false], [true]]) -> void:
	_settings.set_xr_flag(&"left_handed", left_handed)
	_enter()
	var pointing := XrInput.LEFT if left_handed else XrInput.RIGHT
	var holding := XrInput.RIGHT if left_handed else XrInput.LEFT
	assert_str(String(_rig().input().pointing)).is_equal(String(pointing))
	var seen := {}
	for row in XrActions.TABLE:
		for mode: XrRig.Mode in row["modes"]:
			_rest()
			_stick(pointing, Vector2.ZERO, 2)
			_rig().set_measuring(false)
			_rig().panel().to_wrist()
			assert_bool(_rig().set_mode(mode)).is_true()
			_frames(1)
			var note := "%s in mode %d" % [row["id"], mode]
			match row["id"]:
				&"press":
					_rig().panel().to_wrist(true)
					_frames(1)
					await _press_on_panel("Play", pointing)
					assert_bool(_playback.playing).override_failure_message(note).is_true()
					_playback.playing = false
				&"measure_point":
					_rig().set_measuring(true)
					_aim_down(pointing, -60.0)
					_mock.take_pulses()
					_press(pointing, &"trigger_click")
					assert_int(_mock.take_pulses().size()).override_failure_message(note).is_greater(0)
				&"markup_point":
					assert_str(String(_rig().input().pointing)).is_equal(String(pointing))  # MarkupTool reads the same role (test_markup_tool)
				&"move":
					var before := _rig().walk().jump_count()
					_aim_down(pointing)
					_stick(pointing, Vector2(0.0, 1.0), 2)
					_stick(pointing, Vector2.ZERO, 1)
					assert_int(_rig().walk().jump_count()).override_failure_message(note).is_equal(before + 1)
				&"turn":
					var turns := _rig().turn_count()
					_stick(pointing, Vector2(1.0, 0.0), 2)
					assert_int(_rig().turn_count()).override_failure_message(note).is_equal(turns + 1)
				&"play":
					_press(pointing, &"ax_button")
					assert_bool(_playback.playing).override_failure_message(note).is_true()
					_playback.playing = false
				&"grab":
					var focus := _rig().table_mode().focus()
					for side in XrInput.SIDES:
						_mock.set_button(side, &"grip_click", true)
						_frames(1)
						var moved := Transform3D(Basis(), Vector3(0.2, 0.75, -0.3))
						_mock.set_hand(side, moved, moved)
						_frames(1)
						_mock.set_button(side, &"grip_click", false)
						_frames(1)
						assert_float(Origin.length64(Origin.diff64(_rig().table_mode().focus(), focus))).override_failure_message(note).is_greater(1.0)
						focus = _rig().table_mode().focus()
				&"panel", &"panel_menu":
					var side := holding if row["id"] == &"panel" else XrInput.LEFT
					var button: StringName = XrActions.CONTROLS[row["control"]]
					_press(side, button, 3)
					assert_bool(_rig().panel().visible).override_failure_message(note).is_true()
					_press(side, button, 3)
					assert_bool(_rig().panel().visible).override_failure_message(note).is_false()
				&"recentre":
					_rig().panel().place_in_room(Transform3D(Basis(Vector3.UP, PI), _HEAD))
					_press(holding, &"by_button", 10, 0.1)
					assert_float(_rig().panel().transform.origin.z).override_failure_message(note).is_less(_HEAD.z - 0.5)
				&"help":
					# The labels of the mode's first seconds go, then they stay on, then they go again.
					assert_bool(_rig().labels().is_shown(pointing)).override_failure_message(note).is_true()
					for shown: bool in [false, true, false]:
						_press(holding, &"ax_button")
						assert_bool(_rig().labels().is_shown(pointing)).override_failure_message(note).is_equal(shown)
						assert_bool(_rig().labels().always).override_failure_message(note).is_equal(shown)
				_:
					fail("no check for %s" % row["id"])
			seen[row["id"]] = true
	assert_int(seen.size()).is_equal(XrActions.TABLE.size())


# --- the panel ---

## Every target of every page is at least 2.5° wide and high, and every text at least 1.0° high, at the panel's distance.
func test_the_targets_and_the_texts_are_large_enough() -> void:
	_enter(true)
	assert_float(XrPanelStyle.degrees(XrPanelStyle.NOTE_PX)).is_greater_equal(XrPanelStyle.TEXT_DEG)
	var names := _ui().button_names()
	assert_int(names.size()).is_greater(50)
	_ui().set_places(_many_places())
	for button_name: String in names:
		_ui().reveal(button_name)
		await get_tree().process_frame
		var rect := _ui().button(button_name).get_global_rect()
		assert_float(XrPanelStyle.degrees(minf(rect.size.x, rect.size.y))).override_failure_message("%s: %s" % [button_name, rect.size]) \
				.is_greater_equal(XrPanelStyle.TARGET_DEG)
	for control: Control in _ui().find_children("*", "Label", true, false) + _ui().find_children("*", "Button", true, false):
		var font := control.get_theme_font_size(&"font_size")
		assert_float(XrPanelStyle.degrees(font)).override_failure_message("%s: %d px" % [control.name, font]).is_greater_equal(XrPanelStyle.TEXT_DEG)
	# The panel in the room is larger by its distance, so a pixel covers the same angle.
	var panel := _rig().panel()
	for distance: float in [XrWristPanel.WELCOME_M, XrWristPanel.ROOM_M]:
		panel.place_in_room(Transform3D(Basis(), _HEAD), distance)
		var width := panel.point_of(Vector2(XrPanelStyle.SIZE_PX.x, 0.0)).distance_to(panel.point_of(Vector2.ZERO))
		assert_float(rad_to_deg(2.0 * atan(width * 0.5 / distance))).is_equal_approx(XrPanelStyle.degrees(XrPanelStyle.SIZE_PX.x), 0.1)


## No caption is cut and no page runs over the panel's foot, in English and in Czech.
func test_every_text_fits_its_place(locale: String, test_parameters := [["en"], ["cs"]]) -> void:
	TranslationServer.set_locale(locale)
	var ui: XrPanelUi = auto_free(XrPanelUi.new())
	add_child(ui)
	ui.set_places(_many_places().slice(0, 7))
	ui.set_choices(_rig().choice_texts())
	ui.set_cab_enabled(false, XrRig.reason_text(XrRig.CAB_NO_RUN))
	for tool: StringName in [&"", &"measure", &"markup"]:
		for mode: XrRig.Mode in [XrRig.Mode.CAB, XrRig.Mode.WALK, XrRig.Mode.TABLE, XrRig.Mode.NONE]:
			ui.set_help(mode, XrInput.RIGHT, tool)
			ui.show_page(XrPanelUi.HELP)
			await get_tree().process_frame
			await get_tree().process_frame
			_assert_rows_fit(ui.find_child("HelpPage", true, false), "Help %d %s" % [mode, tool])
	for page: Array in [[XrPanelUi.GO, "GoPage"], [XrPanelUi.PLACES, "PlacesPage"], [XrPanelUi.KEYPAD, "KeypadPage"], [XrPanelUi.TOOLS, "ToolsPage"], [XrPanelUi.LOOK, "LookPage"],
			[XrPanelUi.MAP, "MapPage"], [XrPanelUi.FIGURES, "FiguresPage"]]:
		ui.show_page(page[0])
		await get_tree().process_frame
		_assert_rows_fit(ui.find_child(page[1], true, false), page[1])
	ui.guide_pages().show_welcome(true, XrInput.LEFT)
	await get_tree().process_frame
	await get_tree().process_frame
	_assert_rows_fit(ui.find_child("Welcome", true, false), "Welcome")
	for step in XrGuide.STEP_COUNT:
		ui.guide_pages().show_step(step, XrGuide.STEP_COUNT, XrGuide.title_of(step), XrGuide.text_of(step), step == 0)
		await get_tree().process_frame
		await get_tree().process_frame
		_assert_rows_fit(ui.find_child("Step", true, false), "Step %d" % step)
	var missing := _rig().tour().missing(_rig(), XrTourChapters.Chapter.REMARK)
	ui.guide_pages().show_chapters(_chapter_rows(missing), true)
	await get_tree().process_frame
	await get_tree().process_frame
	_assert_rows_fit(ui.find_child("Chapters", true, false), "Chapters")
	for button_name: String in ui.button_names():
		var button := ui.button(button_name)
		if button.text.is_empty():
			continue
		if button.autowrap_mode != TextServer.AUTOWRAP_OFF:
			ui.reveal(button_name)
			await get_tree().process_frame
			var high := button.get_theme_font(&"font").get_multiline_string_size(button.text, HORIZONTAL_ALIGNMENT_LEFT, button.size.x - 16.0,
					button.get_theme_font_size(&"font_size")).y
			assert_float(high).override_failure_message("%s: '%s' needs %.0f px" % [button_name, button.text, high]).is_less_equal(84.0)
			continue
		var width := button.get_theme_font(&"font").get_string_size(button.text, HORIZONTAL_ALIGNMENT_LEFT, -1, button.get_theme_font_size(&"font_size")).x
		assert_float(width).override_failure_message("%s: '%s' needs %.0f px of %.0f" % [button_name, button.text, width, button.size.x - 16.0]) \
				.is_less_equal(button.size.x - 16.0)


func _chapter_rows(missing: String) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for chapter: XrTourChapters.Chapter in XrTourChapters.STEPS:
		out.append({"title": XrTourChapters.title_of(chapter), "missing": missing if chapter == XrTourChapters.Chapter.REMARK
				else XrRig.reason_text(XrRig.CAB_NO_RUN) if chapter == XrTourChapters.Chapter.RIDE else "", "taken": chapter == 0})
	return out


func _assert_rows_fit(page: Node, what: String) -> void:
	var rows := page.get_node("Rows") as VBoxContainer
	assert_float(rows.get_combined_minimum_size().y).override_failure_message("%s: %.0f px of %.0f" % [what, rows.get_combined_minimum_size().y,
			(page as Control).size.y - rows.offset_top + rows.offset_bottom]).is_less_equal((page as Control).size.y - rows.offset_top + rows.offset_bottom)


func _many_places() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for index in 14:
		out.append({"name": "Dolní Lhota %d" % index, "station_m": 12000.0 + index * 100.0})
	return out


## The ray onto a button and a press are each felt, in the pointing hand only; a disabled button is not felt, and says why it is disabled.
func test_hover_and_press_are_felt_and_a_disabled_button_says_why() -> void:
	_session.bind_subject(null, null, _straight())
	_enter()
	_rig().panel().to_wrist(true)
	_frames(1)
	_mock.take_pulses()
	await _press_on_panel("Walk")
	var pulses := _mock.take_pulses()
	assert_int(pulses.size()).is_equal(2)
	for pulse in pulses:
		assert_str(String(pulse["tracker"])).is_equal("right_hand")
		assert_str(String(pulse["action"])).is_equal("haptic")
	assert_float(float(pulses[1]["amplitude"])).is_greater(float(pulses[0]["amplitude"]))
	await _press_on_panel("Cab")
	assert_int(_mock.take_pulses().size()).is_equal(0)
	assert_str(_ui().status_text()).is_equal(XrRig.reason_text(XrRig.CAB_NO_RUN))
	_rest()
	_frames(1)
	assert_str(_ui().status_text()).is_empty()


## The panel put into the room stays there when the hand moves, comes along with a turn, and goes back to the wrist.
func test_the_panel_can_be_placed_in_the_room() -> void:
	_enter()
	_press(XrInput.LEFT, &"by_button", 2)
	await _press_on_panel("Place")
	var panel := _rig().panel()
	assert_bool(panel.is_placed()).is_true()
	var at := panel.transform
	_rest()
	_frames(10)
	assert_that(panel.transform).is_equal(at)
	assert_bool(panel.visible).is_true()
	_ui().button("Place").pressed.emit()
	_frames(1)
	assert_bool(panel.is_placed()).is_false()
	assert_bool(panel.visible).is_true()


## A place on Go goes there: from no mode the walk begins beside the track at it.
func test_a_place_begins_the_walk_there() -> void:
	_rig().set_places(func() -> Array[Dictionary]: return XrPlaces.gather("line", 0.0, _LENGTH,
			[{"name": "Lhota", "station_m": 1200.0}], [], []))
	_enter()
	assert_array(Array(_ui().shown_places())).contains_exactly(["Start, " + Fmt.station(0.0), "Lhota, " + Fmt.station(1200.0)])
	assert_bool(_ui().strip().has_line()).is_true()
	assert_array(_ui().strip().names().map(func(entry: Dictionary) -> String: return entry["text"])).contains_exactly(["Lhota"])
	_ui().button("Place1").pressed.emit()
	assert_int(_rig().mode).is_equal(XrRig.Mode.WALK)
	assert_float(_rig().head_position64()[2]).is_equal_approx(-1200.0, 0.01)
	assert_float(_rig().head_position64()[0]).is_equal_approx(XrWalkMode.SIDE_M, 0.01)


# --- moving ---

## Turning the stick while aiming turns the user by that angle at the landing, and not before; straight forward keeps the heading.
func test_the_sticks_angle_is_the_way_one_faces_after_the_jump() -> void:
	_enter()
	_rig().set_mode(XrRig.Mode.WALK)
	_aim_down()
	_frames(1)
	var yaw := _rig().head_yaw()
	_stick(XrInput.RIGHT, Vector2(0.0, 1.0), 2)
	_stick(XrInput.RIGHT, Vector2(1.0, 0.0), 2)
	assert_float(angle_difference(yaw, _rig().head_yaw())).is_equal_approx(0.0, 1e-5)
	# The stick passes back through a smaller push on its way to the middle.
	_stick(XrInput.RIGHT, Vector2(0.0, 0.5), 1)
	_stick(XrInput.RIGHT, Vector2.ZERO, 2)
	assert_float(rad_to_deg(angle_difference(yaw, _rig().head_yaw()))).is_equal_approx(-90.0, 0.1)
	yaw = _rig().head_yaw()
	_stick(XrInput.RIGHT, Vector2(0.05, 1.0), 2)
	_stick(XrInput.RIGHT, Vector2.ZERO, 2)
	assert_float(rad_to_deg(angle_difference(yaw, _rig().head_yaw()))).is_equal_approx(0.0, 0.1)


## A refused place says why: nothing in reach, too steep, no ground, and the train, which the arc does not pass through.
func test_a_refused_place_says_why() -> void:
	_enter()
	_rig().set_mode(XrRig.Mode.WALK)
	_frames(1)
	_aim_down()
	var reasons := {}
	var try := func(name: String) -> void:
		_stick(XrInput.RIGHT, Vector2(0.0, 1.0), 2)
		reasons[name] = _rig().arc().shown_reason()
		var before := _rig().walk().jump_count()
		_stick(XrInput.RIGHT, Vector2.ZERO, 2)
		reasons[name + " jumped"] = _rig().walk().jump_count() != before
	try.call("fine")
	_ground.normal = Vector3(1.0, 0.5, 0.0).normalized()
	try.call("steep")
	_ground.normal = Vector3.UP
	_ground.kind = "context"
	try.call("roof")
	_ground.present = false
	try.call("nothing")
	_ground.present = true
	_ground.kind = "terrain"
	# Beside the train, aimed level at its side.
	_rig().walk().place_beside_track(_rig(), 490.0)
	var level := Transform3D(Basis(Vector3.UP, PI * 0.5), _AIM)
	_mock.set_hand(XrInput.RIGHT, level, level)
	try.call("train")
	assert_str(reasons["fine"]).is_empty()
	assert_bool(reasons["fine jumped"]).is_true()
	assert_str(reasons["steep"]).is_equal(TeleportArc.reason_text(TeleportArc.STEEP))
	assert_str(reasons["roof"]).is_equal(TeleportArc.reason_text(TeleportArc.NOT_GROUND))
	assert_str(reasons["nothing"]).is_equal(TeleportArc.reason_text(TeleportArc.NOTHING))
	assert_str(reasons["train"]).is_equal(TeleportArc.reason_text(TeleportArc.NOT_GROUND))
	for name: String in ["steep", "roof", "nothing", "train"]:
		assert_bool(reasons[name + " jumped"]).override_failure_message(name).is_false()
		assert_str(reasons[name]).is_not_empty()


## Whoever finds themselves inside a car gets out with one jump, and cannot land in the car again.
func test_a_jump_out_of_a_car_is_allowed() -> void:
	_enter()
	_rig().set_mode(XrRig.Mode.WALK)
	_rig().walk().teleport_to(_rig(), PackedFloat64Array([0.0, 0.0, -490.0]))
	_frames(1)
	_mock.set_hand(XrInput.RIGHT, Transform3D(Basis(Vector3.RIGHT, deg_to_rad(-88.0)), _AIM), Transform3D(Basis(), _AIM))
	_stick(XrInput.RIGHT, Vector2(0.0, 1.0), 2)
	assert_str(_rig().arc().shown_reason()).is_equal(TeleportArc.reason_text(TeleportArc.NOT_GROUND))
	var aside := Transform3D(Basis(Vector3.UP, -PI * 0.5) * Basis(Vector3.RIGHT, deg_to_rad(20.0)), _AIM)
	_mock.set_hand(XrInput.RIGHT, aside, aside)
	_stick(XrInput.RIGHT, Vector2(0.0, 1.0), 2)
	assert_str(_rig().arc().shown_reason()).is_empty()
	_stick(XrInput.RIGHT, Vector2.ZERO, 2)
	assert_float(absf(_rig().head_position64()[0])).is_greater(1.45)


## Leaving the cab for a walk stands the user beside the train, on the ground, outside every car.
func test_leaving_the_cab_stands_one_beside_the_train() -> void:
	_enter()
	_rig().set_mode(XrRig.Mode.CAB)
	_frames(2)
	_ui().button("Walk").pressed.emit()
	_frames(1)
	var head := _rig().head_render()
	var body := _trainset.car(0).body()
	assert_bool((body.global_transform.affine_inverse() * AABB(head, Vector3.ONE * 0.01)).intersects(body.get_aabb())).is_false()
	assert_float(absf(head.x)).is_greater(2.0)
	assert_float(_eyes_above_ground()).is_equal_approx(_HEAD.y, 1e-3)


## Recentre, held on the panel's button, brings the user back from an odd position in every mode.
func test_recentre_brings_the_user_back_in_every_mode() -> void:
	_enter()
	var entry := _rig().head_position64()
	_rig().move_to(Origin.offset64(_rig().anchor(), Vector3(50.0, 30.0, 20.0)))
	_press(XrInput.LEFT, &"menu_button", 10, 0.1)
	assert_float(Origin.length64(Origin.diff64(_rig().head_position64(), entry))).is_less(0.02)
	assert_bool(_rig().panel().visible).override_failure_message("holding the button must not open the panel").is_false()
	_rig().set_mode(XrRig.Mode.WALK)
	_rig().move_to(Origin.offset64(_rig().anchor(), Vector3.UP * 7.0))
	_press(XrInput.LEFT, &"by_button", 10, 0.1)
	assert_float(_eyes_above_ground()).is_equal_approx(_HEAD.y, 1e-3)
	# Off the drawn world: back to where one last stood.
	var stood := _rig().head_position64()
	_ground.present = false
	_rig().move_to(Origin.offset64(_rig().anchor(), Vector3(500.0, -40.0, 0.0)))
	_rig().recentre()
	assert_float(Origin.length64(Origin.diff64(_rig().head_position64(), stood))).is_less(0.02)
	_ground.present = true
	_rig().set_mode(XrRig.Mode.TABLE)
	_mock.set_head(Transform3D(Basis(Vector3.UP, PI * 0.5), _HEAD + Vector3(2.0, 0.0, 1.0)))
	_mock.recentre_pose()
	await get_tree().process_frame
	var to_table := _rig().table_mode().table_top() - _rig().table_mode().room() * _rig().camera().position
	assert_float(Vector2(to_table.x, to_table.z).length()).is_equal_approx(XrTableMode.DISTANCE_M, 1e-3)
	assert_float((_rig().table_mode().room().basis * -_rig().camera().basis.z).dot(Vector3(to_table.x, 0.0, to_table.z).normalized())).is_greater(0.999)


# --- for everyone ---

## A seated user's eyes stand at a standing person's height over the ground, after entering, a jump and a Recentre; standing up again in the
## settings puts them back.
func test_a_seated_users_eyes_are_raised_to_standing_height() -> void:
	_settings.set_xr_flag(&"seated", true)
	_mock.set_head(Transform3D(Basis(), Vector3(0.05, 1.15, 0.1)))
	_enter()
	_rig().set_mode(XrRig.Mode.WALK)
	_frames(1)
	assert_float(_eyes_above_ground()).is_equal_approx(XrRig.STANDING_EYE_M, 1e-3)
	_aim_down()
	_stick(XrInput.RIGHT, Vector2(0.0, 1.0), 2)
	_stick(XrInput.RIGHT, Vector2.ZERO, 2)
	assert_float(_eyes_above_ground()).is_equal_approx(XrRig.STANDING_EYE_M, 1e-3)
	_mock.set_head(Transform3D(Basis(), Vector3(0.05, 1.05, 0.1)))
	_rig().recentre()
	assert_float(_eyes_above_ground()).is_equal_approx(XrRig.STANDING_EYE_M, 1e-3)
	_rig().set_mode(XrRig.Mode.TABLE)
	var eyes := _rig().table_mode().room() * _rig().camera().position
	assert_float(eyes.y - _rig().table_mode().table_top().y).is_equal_approx(XrRig.STANDING_EYE_M - XrTableMode.TOP_HEIGHT_M, 1e-3)
	_rig().set_mode(XrRig.Mode.WALK)
	_ui().button("LookPosture").pressed.emit()
	assert_bool(_settings.xr_flag(&"seated")).is_false()
	assert_float(_eyes_above_ground()).is_equal_approx(1.05, 1e-3)


## The choices of the panel go through their values, are kept in the settings, and act at once.
func test_the_panels_choices_change_and_keep_the_settings() -> void:
	_enter()
	var turn := _ui().button("LookTurn")
	var seen: Array[String] = []
	for i in 4:
		seen.append(turn.text)
		turn.pressed.emit()
	assert_str(turn.text).is_equal(seen[0])
	assert_int(seen.reduce(func(unique: Dictionary, text: String) -> Dictionary:
		unique[text] = true
		return unique, {}).size()).is_equal(4)
	_ui().button("LookHand").pressed.emit()
	assert_str(String(_rig().input().pointing)).is_equal("left")
	_ui().button("LookVignette").pressed.emit()
	assert_bool(_rig().comfort().vignette_on).is_false()
	_ui().button("LookTextSize").pressed.emit()
	assert_float(_rig().text_scale()).is_equal(1.2)
	var again := UserSettings.new(_SETTINGS)
	assert_bool(again.xr_flag(&"left_handed")).is_true()
	assert_bool(again.xr_vignette()).is_false()
	assert_float(again.xr_text_scale()).is_equal(1.2)


## The mirror's left-handed wrist panel: it shows when the right palm faces the head.
func test_the_right_wrist_holds_the_panel_of_a_left_handed_user() -> void:
	_settings.set_xr_flag(&"left_handed", true)
	_enter()
	var to_head := (_HEAD - _GRIP).normalized()
	var x := -to_head
	var y := (Vector3.UP - x * x.dot(Vector3.UP)).normalized()
	var grip := Transform3D(Basis(x, y, x.cross(y)), _GRIP)
	_mock.set_hand(XrInput.RIGHT, grip, grip)
	_frames(1)
	assert_bool(_rig().panel().visible).is_true()
	assert_float(_rig().panel().transform.origin.distance_to(_GRIP)).is_less(0.25)
