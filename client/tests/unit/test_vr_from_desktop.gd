extends GdUnitTestSuite
## VR from a normal start (T-313, contract 7, acceptance 1): the arguments the app is started again with, the view that comes back, a
## message for each thing that can be missing, and [XrDesktop]'s flow through the seams a test gives it: the question about unsaved
## changes, the restart, the wait for the headset and the bar with Recentre and Leave VR. Also the VR choices of the desktop's Settings and
## the places of the line.

var _viewport: SubViewport
var _world: Node3D
var _cameras: CameraManager
var _session: XrSession
var _settings: UserSettings
var _desktop: XrDesktop
var _host: Control
var _calls: Array = []
var _saved := true


func before_test() -> void:
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	_world = Node3D.new()
	_viewport.add_child(_world)
	_cameras = CameraManager.new()
	_world.add_child(_cameras)
	_settings = UserSettings.new()
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, _world, _settings)
	_session.set_args_seam(PackedStringArray())
	_session.set_runtime_seam(true)
	_host = Control.new()
	add_child(_host)
	var view := Control.new()
	view.size = Vector2(800, 600)
	_host.add_child(view)
	_calls = []
	_saved = true
	_desktop = XrDesktop.new()
	add_child(_desktop)
	_desktop.setup(_session, view, {
		"confirm_close": func() -> bool:
			_calls.append("ask")
			return _saved,
		"project_path": func() -> String: return "/projects/Trať 1.coypub",
		"view_state": func() -> Dictionary: return {"eye": [1.5, 2.0, -3.0], "forward": [0.0, -0.5, -1.0], "distance": 80.0, "time": 12.0},
		"show_view": func(view_state: Dictionary) -> void: _calls.append(["view", view_state]),
		"ready": func() -> bool: return true,
		"restart": func(args: PackedStringArray) -> void: _calls.append(["restart", args]),
		"hand_over": func(args: PackedStringArray) -> void: _calls.append(["hand_over", args])})


func after_test() -> void:
	for node: Node in [_desktop, _session, _viewport, _host]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	XrRestart.take()
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


## Acceptance 1: the arguments of the restart: VR mode for the engine and for the app, the same project, and nothing of this start that
## belongs to it alone (its backend, a capture, a route).
func test_the_restarts_arguments() -> void:
	var args := XrRestart.arguments("/checkout/client", "/projects/Trať 1.coypub",
			PackedStringArray(["--attach", "--backend-url", "ws://127.0.0.1:1", "--profile-idealised", "--project", "old.xml", "--vr"]))
	assert_array(Array(args)).contains_exactly(["--path", "/checkout/client", "--xr-mode", "on", "--", "--profile-idealised", "--vr", "--vr-resume",
		"--project", "/projects/Trať 1.coypub"])
	# An exported build has no --path, and a project without a file none either.
	assert_array(Array(XrRestart.arguments("", "", PackedStringArray()))).contains_exactly(["--xr-mode", "on", "--", "--vr", "--vr-resume"])
	# The window comes back on the screen it was on.
	assert_array(Array(XrRestart.arguments("", "", PackedStringArray(), 2))).contains_exactly(["--screen", "2", "--xr-mode", "on", "--",
		"--vr", "--vr-resume"])
	var parsed := CliArgs.parse(args.slice(args.find("--") + 1))
	assert_bool(bool(parsed["vr"])).is_true()
	assert_bool(bool(parsed["vr_resume"])).is_true()
	assert_str(parsed["project"]).is_equal("/projects/Trať 1.coypub")
	assert_bool(XrSession.vr_mode_requested(args)).is_true()
	assert_bool(DirAccess.dir_exists_absolute(XrRestart.project_dir())).is_true()


## T-326: the VR software ends, in VR or on the desktop: VR is left, and the project goes to a normal start, once and without a question.
func test_the_end_of_the_vr_software_hands_over_to_a_normal_start(in_vr: bool, _test_parameters := [[true], [false]]) -> void:
	var mock := MockXRInterface.register(true)
	await get_tree().process_frame
	if in_vr:
		assert_bool(_session.enter()).is_true()
	var heard := []
	_session.runtime_quit.connect(func() -> void: heard.append(_session.is_in_vr()))
	mock.quit_runtime()
	mock.instance_exiting.emit()
	for _frame in 5:
		await get_tree().process_frame
	assert_array(heard).is_equal([false])
	assert_bool(_viewport.use_xr).is_false()
	assert_bool(_desktop.is_waiting()).is_false()
	assert_bool(_desktop.is_handing_over()).is_true()
	assert_int(_calls.size()).is_equal(1)
	assert_str(_calls[0][0]).is_equal("hand_over")
	var parsed := CliArgs.parse((_calls[0][1] as PackedStringArray).slice((_calls[0][1] as PackedStringArray).find("--") + 1))
	assert_bool(bool(parsed.get("vr_left", false))).is_true()
	assert_bool(parsed.has("vr") or parsed.has("vr_resume")).is_false()
	assert_str(parsed["project"]).is_equal("/projects/Trať 1.coypub")
	assert_float(float(XrRestart.take()["time"])).is_equal(12.0)
	_desktop.request_enter()
	assert_bool(_desktop.dialog().visible).is_false()


## A session that only stops, or that is lost while the runtime lives, is waited for as before.
func test_a_session_that_stops_hands_nothing_over() -> void:
	var mock := MockXRInterface.register(true)
	_session.enter()
	mock.end_session()
	for _frame in 5:
		await get_tree().process_frame
	assert_bool(_desktop.is_waiting()).is_true()
	assert_array(_calls).is_empty()


## The start that takes over shows the view and does not enter VR.
func test_the_start_that_takes_over_only_shows_the_view() -> void:
	MockXRInterface.register(true)
	_desktop.resume({"time": 5.0}, false)
	for _frame in 6:
		await get_tree().process_frame
	assert_array(_calls).is_equal([["view", {"time": 5.0}]])
	assert_bool(_session.is_in_vr()).is_false()


func test_the_arguments_of_the_start_that_takes_over() -> void:
	var args := XrRestart.desktop_arguments("/checkout/client", "/projects/a.coypub",
			PackedStringArray(["--profile-idealised", "--project", "old.xml", "--vr", "--vr-resume"]), 1, true)
	assert_array(Array(args)).contains_exactly(["--path", "/checkout/client", "--screen", "1", "--maximized", "--", "--profile-idealised",
		"--vr-left", "--project", "/projects/a.coypub"])
	assert_bool(XrSession.vr_mode_requested(args)).is_false()


## `--read-only` belongs to the project the app was started with, so an editable one opened since comes back editable.
func test_read_only_goes_along_only_with_a_read_only_project() -> void:
	var args := PackedStringArray(["--read-only", "--profile-idealised"])
	assert_array(XrRestart.args_for_open_project(args, false)).is_equal(PackedStringArray(["--profile-idealised"]))
	assert_array(XrRestart.args_for_open_project(args, true)).is_equal(args)
	assert_array(XrRestart.args_for_open_project(PackedStringArray(["--profile-idealised"]), true)).is_equal(
			PackedStringArray(["--profile-idealised"]))


## The view goes through the file once, to the last digit, and an old one is not used.
func test_the_view_comes_back_once() -> void:
	var view := {"eye": [2400.123456789, 12.0, -3100.5], "time": 900.25}
	assert_bool(XrRestart.keep(view)).is_true()
	var back := XrRestart.take()
	assert_float(float(back["eye"][0])).is_equal_approx(2400.123456789, 1e-9)
	assert_float(float(back["time"])).is_equal(900.25)
	assert_dict(XrRestart.take()).is_empty()
	var file := FileAccess.open(XrRestart.RESUME_PATH, FileAccess.WRITE)
	file.store_string(JSON.stringify({"at": Time.get_unix_time_from_system() - 4000.0, "time": 1.0}))
	file.close()
	assert_dict(XrRestart.take()).is_empty()


## The camera stands and looks after the restart as before it.
func test_the_camera_stands_where_it_stood() -> void:
	var orbit := _cameras.get_node("OrbitCamera") as OrbitCamera
	orbit.set_view(0.7, 0.3, 90.0)
	orbit.hold_at(PackedFloat64Array([1200.0, 8.0, -900.0]))
	orbit.update(1000.0)
	var before := _cameras.active_camera().global_transform
	var view := XrRestart.view_of(_cameras, null)
	orbit.set_view(-2.0, 1.0, 400.0)
	orbit.hold_at(PackedFloat64Array([0.0, 0.0, 0.0]))
	orbit.update(1000.0)
	assert_bool(XrRestart.show_view(view, _cameras, null)).is_true()
	orbit.update(1.0 / 60.0)
	var after := _cameras.active_camera().global_transform
	assert_vector(after.origin).is_equal_approx(before.origin, Vector3.ONE * 0.01)
	assert_float((-after.basis.z).dot(-before.basis.z)).is_greater(0.9999)
	assert_bool(XrRestart.show_view({"eye": "broken"}, _cameras, null)).is_false()


## Acceptance 1: a sentence of its own for each thing that can be missing.
func test_each_missing_thing_has_its_own_message() -> void:
	var sentences := {}
	for key: String in [XrSession.NOT_VR_MODE, XrSession.NO_RUNTIME, XrSession.NO_HEADSET, XrSession.NO_SESSION]:
		var text := XrSession.reason_text(key)
		assert_str(text).is_not_empty()
		sentences[text] = true
	assert_int(sentences.size()).is_equal(4)
	_session.set_args_seam(PackedStringArray(["--vr"]))
	assert_str(_session.unavailable_reason()).is_equal(XrSession.NO_HEADSET)
	_session.set_runtime_seam(false)
	assert_str(_session.unavailable_reason()).is_equal(XrSession.NO_RUNTIME)


## From a normal start Enter VR explains the restart, asks about unsaved changes, and starts the app again with the project; a Cancel of
## that question keeps the app as it is.
func test_enter_vr_from_a_normal_start_restarts_in_vr_mode() -> void:
	_desktop.request_enter()
	assert_bool(_desktop.dialog().visible).is_true()
	assert_str(_desktop.dialog().dialog_text).is_equal(XrDesktop.restart_text("/projects/Trať 1.coypub"))
	_saved = false
	await _desktop._on_confirmed()
	assert_array(_calls).contains_exactly(["ask"])
	_saved = true
	await _desktop._on_confirmed()
	assert_int(_calls.size()).is_equal(3)
	assert_str(_calls[2][0]).is_equal("restart")
	assert_array(Array(_calls[2][1])).contains(["--xr-mode", "--vr", "--vr-resume", "/projects/Trať 1.coypub"])
	assert_float(float(XrRestart.take()["time"])).is_equal(12.0)
	assert_str(XrDesktop.restart_text("")).is_not_equal(XrDesktop.restart_text("x"))


## T-343: a project that `--read-only` opened stays read-only through the restart.
func test_enter_vr_keeps_a_read_only_start() -> void:
	ProjectFiles._read_only_start = "/projects/Trať 1.coypub"
	Session.set_project_state({"project_id": "p", "name": "Trať 1", "path": "/projects/Trať 1.coypub", "read_only": true})
	await _desktop._on_confirmed()
	assert_array(Array(_calls[1][1])).contains(["--read-only"])
	ProjectFiles._read_only_start = ""
	Session.replace_project({}, PackedStringArray())


## T-343: the start that takes over when the VR software ended keeps it read-only too, and only for the project that the switch opened.
@warning_ignore("unused_parameter")
func test_a_hand_over_keeps_a_read_only_start(started_with: String, kept: bool, test_parameters := [
		["/projects/Trať 1.coypub", true], ["/projects/another.coypub", false]]) -> void:
	ProjectFiles._read_only_start = started_with
	Session.set_project_state({"project_id": "p", "name": "Trať 1", "path": "/projects/Trať 1.coypub", "read_only": true})
	_desktop._on_runtime_quit()
	ProjectFiles._read_only_start = ""
	Session.replace_project({}, PackedStringArray())
	assert_str(_calls[0][0]).is_equal("hand_over")
	assert_bool((_calls[0][1] as PackedStringArray).has("--read-only")).is_equal(kept)


func test_enter_vr_says_what_is_missing() -> void:
	_session.set_runtime_seam(false)
	_desktop.request_enter()
	assert_str(_desktop.dialog().dialog_text).is_equal(XrSession.reason_text(XrSession.NO_RUNTIME))
	_desktop.dialog().hide()
	_session.set_runtime_seam(true)
	_session.set_args_seam(PackedStringArray(["--vr"]))
	_desktop.request_enter()
	assert_str(_desktop.dialog().dialog_text).is_equal(XrSession.reason_text(XrSession.NO_HEADSET))


## After the restart the view comes back, the bar says that the app waits for the headset, and VR begins when its session runs. The bar
## then offers Recentre and Leave VR; while it waits it offers Cancel.
func test_after_the_restart_vr_begins_when_the_headset_is_ready() -> void:
	var mock := MockXRInterface.register(false)
	_desktop.resume({"eye": [0.0, 0.0, 0.0]})
	for i in 6:
		await get_tree().process_frame
	assert_str(_calls[0][0]).is_equal("view")
	assert_bool(_desktop.is_waiting()).is_true()
	assert_bool(_desktop.bar().visible).is_true()
	(_desktop.bar().find_child("Cancel", true, false) as Button).pressed.emit()
	assert_bool(_desktop.bar().visible).is_false()
	_desktop.request_enter()
	assert_bool(_desktop.is_waiting()).is_true()
	mock.start_session()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_session.is_in_vr()).is_true()
	assert_bool(_desktop.bar().visible).is_true()
	var recentre := _desktop.bar().find_child("Recentre", true, false) as Button
	assert_bool(recentre.visible).is_true()
	_session.rig().move_to(PackedFloat64Array([900.0, 0.0, 0.0]))
	recentre.pressed.emit()
	assert_float(absf(_session.rig().anchor()[0])).is_less(100.0)
	(_desktop.bar().find_child("LeaveVr", true, false) as Button).pressed.emit()
	assert_bool(_session.is_in_vr()).is_false()
	assert_bool(_desktop.bar().visible).is_false()


## The headset taken off and asleep ends VR; the app waits for it, and VR goes on by itself when it comes back. The user's own leave does not
## wait, and Cancel gives the kept place up.
func test_vr_comes_back_by_itself_after_the_headset_slept() -> void:
	var mock := MockXRInterface.register(true)
	_desktop.request_enter()
	assert_bool(_session.is_in_vr()).is_true()
	mock.end_session()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_session.is_in_vr()).is_false()
	assert_bool(_desktop.is_waiting()).is_true()
	assert_str(_desktop.bar_text()).is_equal(tr("Put the headset on. VR begins when it is ready."))
	mock.start_session()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_session.is_in_vr()).is_true()
	assert_bool(_desktop.is_waiting()).is_false()
	_session.leave()
	await get_tree().process_frame
	assert_bool(_desktop.is_waiting()).is_false()
	assert_bool(_session.is_in_vr()).is_false()
	_session.enter()
	mock.end_session()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_session.is_suspended()).is_true()
	(_desktop.bar().find_child("Cancel", true, false) as Button).pressed.emit()
	assert_bool(_session.is_suspended()).is_false()
	assert_bool(_desktop.is_waiting()).is_false()


## Waiting alone does not help when the runtime has given the session up, nor when the headset has not come for long: the bar then offers the
## restart, through the same dialog as Enter VR.
func test_a_lost_session_and_a_long_wait_offer_the_restart() -> void:
	var mock := MockXRInterface.register(false)
	_desktop.request_enter()
	var restart := _desktop.bar().find_child("Restart", true, false) as Button
	assert_bool(restart.visible).is_false()
	_desktop._process(XrDesktop.OFFER_RESTART_S - 1.0)
	assert_bool(restart.visible).is_false()
	_desktop._process(1.5)
	assert_bool(restart.visible).is_true()
	mock.start_session()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_session.is_in_vr()).is_true()
	assert_bool(restart.visible).is_false()
	mock.lose_session()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(_desktop.is_waiting()).is_true()
	assert_bool(restart.visible).is_true()
	assert_str(_desktop.bar_text()).is_not_equal(tr("Put the headset on. VR begins when it is ready."))
	restart.pressed.emit()
	assert_bool(_desktop.dialog().visible).is_true()
	assert_str(_desktop.dialog().dialog_text).is_equal(XrDesktop.restart_text("/projects/Trať 1.coypub"))
	await _desktop._on_confirmed()
	assert_str(_calls[1][0]).is_equal("restart")


## The ribbon's Enter VR is always enabled once the app gives it a starter.
func test_enter_vr_is_always_enabled_with_a_starter() -> void:
	var group: XrRibbonGroup = auto_free(XrRibbonGroup.new())
	add_child(group)
	group.setup(_session)
	assert_bool(group.enter_button().disabled).is_true()
	group.set_starter(_desktop.request_enter)
	assert_bool(group.enter_button().disabled).is_false()
	group.enter_button().pressed.emit()
	assert_bool(_desktop.dialog().visible).is_true()


## The desktop's Settings keep the same choices, and show those made in VR.
func test_the_settings_keep_the_choices_of_vr() -> void:
	var row: VrSettingsRow = auto_free(VrSettingsRow.new())
	add_child(row)
	row.bind(_settings)
	for choice: Array in [["Hand", 1], ["Posture", 1], ["Turn", 3], ["TextSize", 2]]:
		var button := row.find_child(choice[0], true, false) as OptionButton
		button.select(choice[1])
		button.item_selected.emit(choice[1])
	(row.find_child("Labels", true, false) as CheckBox).button_pressed = true
	(row.find_child("Vignette", true, false) as CheckBox).button_pressed = false
	assert_bool(_settings.xr_flag(&"left_handed") and _settings.xr_flag(&"seated") and _settings.xr_flag(&"labels")).is_true()
	assert_bool(_settings.xr_smooth_turn()).is_true()
	assert_bool(_settings.xr_vignette()).is_false()
	assert_float(_settings.xr_text_scale()).is_equal(1.4)
	_settings.set_xr_flag(&"seated", false)
	_settings.set_xr_smooth_turn(false)
	_settings.set_xr_snap_deg(45)
	row.refresh()
	assert_int((row.find_child("Posture", true, false) as OptionButton).selected).is_equal(0)
	assert_int((row.find_child("Turn", true, false) as OptionButton).selected).is_equal(2)


## The places: the start, the stops, the structures in their middle and the junctions of this line, by chainage; others are left out.
func test_the_places_of_a_line() -> void:
	var places := XrPlaces.gather("a", 100.0, 2000.0, [{"name": "Lhota", "station_m": 900.0}, {"name": "", "station_m": 1500.0}],
			[{"name": "Bridge 1", "alignment_id": "a", "s_from": 300.0, "s_to": 340.0}, {"name": "Elsewhere", "alignment_id": "b", "s_from": 1.0, "s_to": 2.0}],
			[{"family_name": "Turnout 1:9", "placement": {"main": "a", "station": 700.0}}, {"family_name": "Far", "placement": {"main": "a", "station": 9000.0}}])
	assert_array(places.map(func(place: Dictionary) -> String: return place["name"])) \
			.contains_exactly(["Start", "Bridge 1", "Turnout 1:9", "Lhota", "Stop"])
	assert_float(float(places[1]["station_m"])).is_equal(320.0)
