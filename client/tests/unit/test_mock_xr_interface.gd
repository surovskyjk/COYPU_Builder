extends GdUnitTestSuite
## The scripted XR interface (T-237, contract 7): its views, eye size, eye distance and field of view; its trackers under OpenXR's
## names; the inputs a test sets, read back through [XrInput] by the names of the default action map (acceptance 3); and its removal,
## which leaves nothing registered.


func after_test() -> void:
	MockXRInterface.unregister()


func test_the_mock_reports_two_views_its_eye_size_and_refresh_rate() -> void:
	var mock := MockXRInterface.register()
	assert_str(String(mock.get_name())).is_equal("Mock")
	assert_int(mock.get_view_count()).is_equal(2)
	assert_that(mock.get_render_target_size()).is_equal(Vector2(2064, 2208))
	assert_float(mock.ipd_m).is_equal_approx(0.063, 1e-9)
	assert_float(mock.get_display_refresh_rate()).is_equal_approx(90.0, 1e-9)
	assert_bool(mock.is_initialized()).is_true()


func test_register_makes_the_mock_the_primary_interface_and_unregister_leaves_nothing() -> void:
	var mock := MockXRInterface.register()
	assert_object(XRServer.primary_interface).is_same(mock)
	assert_object(XRServer.get_tracker(&"head")).is_not_null()
	assert_object(XRServer.get_tracker(&"left_hand")).is_instanceof(XRControllerTracker)
	assert_object(XRServer.get_tracker(&"right_hand")).is_instanceof(XRControllerTracker)
	MockXRInterface.unregister()
	assert_object(XRServer.primary_interface).is_null()
	assert_object(XRServer.find_interface("Mock")).is_null()
	assert_object(XRServer.get_tracker(&"head")).is_null()
	assert_object(XRServer.get_tracker(&"left_hand")).is_null()


func test_the_field_of_view_is_104_by_96_degrees_and_symmetric() -> void:
	var mock := MockXRInterface.register()
	var values := mock._get_projection_for_view(0, 1.0, 0.1, 1000.0)
	assert_int(values.size()).is_equal(16)
	# A symmetric frustum: the centre terms are zero, and the scale terms are 1 / tan(half the angle).
	assert_float(values[8]).is_equal_approx(0.0, 1e-9)
	assert_float(values[9]).is_equal_approx(0.0, 1e-9)
	# The engine's projection is single precision: the angles hold to a ten-thousandth of a degree.
	assert_float(rad_to_deg(2.0 * atan(1.0 / values[0]))).is_equal_approx(104.0, 1e-4)
	assert_float(rad_to_deg(2.0 * atan(1.0 / values[5]))).is_equal_approx(96.0, 1e-4)


func test_the_eyes_sit_half_the_eye_distance_either_side_of_the_head() -> void:
	var mock := MockXRInterface.register()
	mock.set_head(Transform3D(Basis(), Vector3(0.2, 1.7, -0.3)))
	var left := mock._get_transform_for_view(0, Transform3D.IDENTITY)
	var right := mock._get_transform_for_view(1, Transform3D.IDENTITY)
	assert_float(left.origin.distance_to(right.origin)).is_equal_approx(0.063, 1e-6)
	assert_vector(left.origin.lerp(right.origin, 0.5)).is_equal_approx(Vector3(0.2, 1.7, -0.3), Vector3.ONE * 1e-6)
	assert_float(right.origin.x - left.origin.x).is_greater(0.0)


func test_the_session_is_scripted_and_emits_the_openxr_signal_names() -> void:
	var mock := MockXRInterface.register()
	var seen: Array[String] = []
	mock.session_begun.connect(func() -> void: seen.append("begun"))
	mock.session_stopping.connect(func() -> void: seen.append("stopping"))
	assert_bool(mock.is_session_running()).is_false()
	mock.start_session()
	assert_bool(mock.is_session_running()).is_true()
	mock.end_session()
	assert_bool(mock.is_session_running()).is_false()
	assert_array(seen).contains_exactly(["begun", "stopping"])


func test_the_head_pose_is_published_on_the_head_tracker() -> void:
	var mock := MockXRInterface.register()
	var head := Transform3D(Basis(Vector3.UP, 0.4), Vector3(0.1, 1.5, 0.2))
	mock.set_head(head)
	var tracker := XRServer.get_tracker(&"head") as XRPositionalTracker
	assert_bool(tracker.get_pose(&"default").transform.is_equal_approx(head)).is_true()


## Acceptance 3: every input name of contract 4 is read through [XrInput] as the mock set it.
func test_every_input_name_is_read_by_its_action_name() -> void:
	var mock := MockXRInterface.register()
	var input := XrInput.new()
	var aim := Transform3D(Basis(Vector3.RIGHT, -0.3), Vector3(0.2, 1.2, -0.4))
	var grip := Transform3D(Basis(), Vector3(0.2, 1.1, -0.3))
	mock.set_hand(XrInput.RIGHT, aim, grip)
	assert_bool(input.pose(XrInput.RIGHT, &"aim").is_equal_approx(aim)).is_true()
	assert_bool(input.pose(XrInput.RIGHT, &"grip").is_equal_approx(grip)).is_true()
	for side in XrInput.SIDES:
		for input_name in XrInput.BUTTONS:
			mock.set_button(side, input_name, true)
			input.update()
			assert_bool(input.pressed(side, input_name)).override_failure_message("%s %s" % [side, input_name]).is_true()
			mock.set_button(side, input_name, false)
			input.update()
			assert_bool(input.pressed(side, input_name)).is_false()
		mock.set_axis(side, XrInput.STICK, Vector2(0.25, -0.5))
		assert_vector(input.axis(side)).is_equal_approx(Vector2(0.25, -0.5), Vector2.ONE * 1e-6)
		for input_name in XrInput.FLOATS:
			mock.set_float(side, input_name, 0.75)
			assert_float(input.value(side, input_name)).is_equal_approx(0.75, 1e-6)


## Acceptance 3: a button held over many frames is just pressed on its first frame only.
func test_a_held_button_gives_one_just_pressed() -> void:
	var mock := MockXRInterface.register()
	var input := XrInput.new()
	input.update()
	mock.set_button(XrInput.LEFT, &"trigger_click", true)
	var count := 0
	for frame in 30:
		input.update()
		if input.just_pressed(XrInput.LEFT, &"trigger_click"):
			count += 1
	assert_int(count).is_equal(1)
	mock.set_button(XrInput.LEFT, &"trigger_click", false)
	input.update()
	mock.set_button(XrInput.LEFT, &"trigger_click", true)
	input.update()
	assert_bool(input.just_pressed(XrInput.LEFT, &"trigger_click")).is_true()


func test_the_inputs_read_as_nothing_without_a_tracker() -> void:
	var input := XrInput.new()
	input.update()
	assert_bool(input.pressed(XrInput.LEFT, &"trigger_click")).is_false()
	assert_that(input.axis(XrInput.RIGHT)).is_equal(Vector2.ZERO)
	assert_float(input.value(XrInput.RIGHT, &"trigger")).is_equal(0.0)
	assert_that(input.pose(XrInput.RIGHT, &"aim")).is_equal(Transform3D.IDENTITY)


## The tracker and input names the rig reads are the engine's default OpenXR action map's, which the project's action map holds.
func test_the_input_names_are_actions_of_the_projects_action_map() -> void:
	var path := String(ProjectSettings.get_setting("xr/openxr/default_action_map", ""))
	assert_str(path).is_equal("res://addons/coypu_xr/openxr_action_map.tres")
	var map := load(path) as OpenXRActionMap
	assert_object(map).is_not_null()
	var names: Array[String] = []
	for action_set: OpenXRActionSet in map.action_sets:
		for action: OpenXRAction in action_set.actions:
			names.append(action.resource_name)
	var wanted: Array[String] = ["aim_pose", "grip_pose", "primary", "trigger", "grip"]
	for input_name in XrInput.BUTTONS:
		wanted.append(String(input_name))
	for input_name in wanted:
		assert_bool(names.has(input_name)).override_failure_message("%s missing" % input_name).is_true()


func test_the_project_keeps_openxr_off_by_default_and_the_multiview_shaders_on() -> void:
	assert_bool(bool(ProjectSettings.get_setting("xr/openxr/enabled", true))).is_false()
	assert_bool(bool(ProjectSettings.get_setting("xr/openxr/startup_alert", true))).is_false()
	assert_bool(bool(ProjectSettings.get_setting("xr/shaders/enabled", false))).is_true()
