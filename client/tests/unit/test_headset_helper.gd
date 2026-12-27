extends GdUnitTestSuite
## The window *Connect a headset* and what opens it (T-324, contracts 1 and 6): the command, the button beside VR and the button in every message
## that says why VR did not start; the steps on screen, the test's button, Enter VR, and what the window shows while VR runs. The
## system is a stand-in, and no process of the app is started.


const ADVICE_SUITE := preload("res://tests/unit/test_headset_advice.gd")


class FakeReader extends Node:
	signal done(facts: Dictionary)
	var facts := {}
	var reads := 0

	func read() -> void:
		reads += 1
		done.emit.call_deferred(facts)


var _viewport: SubViewport
var _cameras: CameraManager
var _session: XrSession
var _desktop: XrDesktop
var _helper: XrHeadsetHelper
var _host: Control
var _reader: FakeReader
var _entered := 0


func before_test() -> void:
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(64, 64)
	add_child(_viewport)
	var world := Node3D.new()
	_viewport.add_child(world)
	_cameras = CameraManager.new()
	world.add_child(_cameras)
	_session = XrSession.new()
	add_child(_session)
	_session.setup(_cameras, _viewport, world, UserSettings.new())
	_session.set_args_seam(PackedStringArray())
	_session.set_runtime_seam(false)
	_host = Control.new()
	add_child(_host)
	var view := Control.new()
	_host.add_child(view)
	_desktop = XrDesktop.new()
	add_child(_desktop)
	_desktop.setup(_session, view, {"project_path": func() -> String: return "", "ready": func() -> bool: return true})
	_reader = FakeReader.new()
	_reader.facts = preload("res://tests/unit/test_headset_advice.gd")._facts()
	_helper = XrHeadsetHelper.new()
	add_child(_helper)
	_entered = 0
	_helper.setup(_session, func() -> void: _entered += 1, _host, _reader)
	_desktop.set_helper(_helper.open)
	_helper.dialog().choose("reference", XrHeadsetAdvice.CABLE)


func after_test() -> void:
	for node: Node in [_helper, _desktop, _session, _viewport, _host]:
		if is_instance_valid(node):
			node.free()
	MockXRInterface.unregister()
	Session.view().set_look(ViewState.ENGINEERING)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func _frames(count: int) -> void:
	for i in count:
		await get_tree().process_frame


## The command of the Help menu and the tour, and nothing else.
func test_the_command_opens_the_window_and_reads_the_pc() -> void:
	_helper.on_command(&"measure.start")
	assert_bool(_helper.dialog().visible).is_false()
	_helper.on_command(&"vr.connect")
	assert_bool(_helper.dialog().visible).is_true()
	assert_int(_reader.reads).is_equal(1)
	assert_bool(_helper.dialog().check_button().disabled).is_true()
	await _frames(2)
	assert_bool(_helper.dialog().check_button().disabled).is_false()
	assert_str((_helper.dialog().block(&"software")["state"] as Label).text).is_equal(tr("Done", "a step of connecting the headset"))
	assert_str(_helper.dialog().next_text()).is_equal(tr("Press Test the connection, then put the headset on within %s seconds.") % "20")
	assert_bool(_helper.dialog().test_button().theme_type_variation == &"PrimaryButton").is_true()
	assert_bool(_helper.dialog().enter_button().theme_type_variation == &"PrimaryButton").is_false()
	assert_bool(_helper.dialog().enter_button().disabled).is_false()
	_reader.facts["power"] = "battery"
	_helper.dialog().check_button().pressed.emit()
	await _frames(2)
	assert_int(_reader.reads).is_equal(2)
	assert_str((_helper.dialog().block(&"computer")["state"] as Label).text).is_equal(tr("To do", "a step of connecting the headset"))


## The button beside VR, and one in the message that says why VR did not start.
func test_the_buttons_that_open_it() -> void:
	var group: XrRibbonGroup = auto_free(XrRibbonGroup.new())
	add_child(group)
	group.setup(_session)
	assert_bool(group.connect_button().visible).is_false()
	group.set_helper(_helper.open)
	assert_bool(group.connect_button().visible).is_true()
	assert_object(group.connect_button().icon).is_not_null()
	group.connect_button().pressed.emit()
	assert_bool(_helper.dialog().visible).is_true()
	_helper.dialog().hide()
	_desktop.request_enter()
	assert_bool(_desktop.dialog().visible).is_true()
	assert_bool(_desktop.dialog().get_ok_button().visible).is_false()  # no runtime: a restart cannot help
	assert_str(_desktop.dialog().gui_get_focus_owner().name).is_equal("ConnectHeadset")
	(_desktop.dialog().find_child("ConnectHeadset", true, false) as Button).pressed.emit()
	assert_bool(_desktop.dialog().visible).is_false()
	assert_bool(_helper.dialog().visible).is_true()


## The bar over the 3D view offers it once waiting alone may not help.
func test_a_long_wait_offers_it_in_the_bar() -> void:
	MockXRInterface.register(false)
	_desktop.request_enter()
	var button := _desktop.bar().find_child("ConnectHeadset", true, false) as Button
	assert_bool(button.visible).is_false()
	_desktop._process(XrDesktop.OFFER_RESTART_S + 1.0)
	assert_bool(button.visible).is_true()


## The test runs, says how long, can be stopped, and its answer fills steps 3 and 4. Closing the window stops it.
func test_the_test_button() -> void:
	_helper.probe().command = preload("res://tests/unit/test_headset_probe.gd")._sleeper
	_helper.open()
	await _frames(2)
	var button := _helper.dialog().test_button()
	button.pressed.emit()
	assert_bool(_helper.probe().is_running()).is_true()
	assert_str(button.text).is_equal(tr("Stop the test"))
	await _frames(2)
	assert_str(_helper.dialog().next_text()).is_equal(tr("The headset's software starts. Have the headset ready. %s s of at most %s s.") % ["0", "60"])
	button.pressed.emit()  # the second press of a double click
	assert_bool(_helper.probe().is_running()).is_true()
	_helper._pressed_ms -= XrHeadsetHelper.PRESS_GAP_MS
	button.pressed.emit()
	assert_bool(_helper.probe().is_running()).is_false()
	assert_str(button.text).is_equal(tr("Test the connection"))
	_helper.probe().finished.emit(preload("res://tests/unit/test_headset_advice.gd")._answer())
	assert_str((_helper.dialog().block(&"controllers")["state"] as Label).text).is_equal(tr("Done", "a step of connecting the headset"))
	assert_str(_helper.dialog().next_text()).is_equal(tr("Everything is ready. Press Enter VR."))
	assert_bool(_helper.dialog().enter_button().theme_type_variation == &"PrimaryButton").is_true()
	_helper._pressed_ms -= XrHeadsetHelper.PRESS_GAP_MS
	button.pressed.emit()
	var pid := _helper.probe().pid()
	assert_bool(OS.is_process_running(pid)).is_true()
	_helper.dialog().hide()
	assert_bool(preload("res://tests/unit/test_headset_probe.gd")._is_gone(pid)).is_true()


## Each answer reads the PC again, since the test may have started the runtime. Check again drops an answer that has aged.
func test_an_answer_reads_the_pc_again_and_ages() -> void:
	_reader.facts["programs"] = []
	_helper.open()
	await _frames(2)
	_reader.facts = _reader.facts.duplicate()
	_reader.facts["programs"] = ["vrserver"]
	_helper.probe().finished.emit(ADVICE_SUITE._answer({"outcome": "asleep", "began": false, "worn": false}))
	assert_str(_helper.dialog().next_text()).starts_with("The headset is connected but asleep.")
	await _frames(2)
	assert_int(_reader.reads).is_equal(2)
	assert_str(_helper.report()).not_contains("is not running")
	_helper.dialog().check_button().pressed.emit()
	await _frames(2)
	assert_str(_helper.dialog().next_text()).starts_with("The headset is connected but asleep.")
	_helper._test_ms -= 301000
	_helper.dialog().check_button().pressed.emit()
	await _frames(2)
	assert_str(_helper.dialog().next_text()).starts_with("Press Test the connection")


## Coming back to Builder from the headset's software reads the PC again, only while the window is open.
func test_coming_back_to_the_app_reads_the_pc_again() -> void:
	_helper.notification(NOTIFICATION_APPLICATION_FOCUS_IN)
	assert_int(_reader.reads).is_equal(0)
	_reader.facts["programs"] = []
	_helper.open()
	await _frames(2)
	assert_str(_helper.dialog().next_text()).starts_with("Connect the headset first")
	_reader.facts["programs"] = ["vrserver"]
	_helper.notification(NOTIFICATION_APPLICATION_FOCUS_IN)
	await _frames(2)
	assert_int(_reader.reads).is_equal(1)  # not twice within five seconds
	_helper._read_ms -= XrHeadsetHelper.READ_GAP_MS
	_helper.notification(NOTIFICATION_APPLICATION_FOCUS_IN)
	await _frames(2)
	assert_int(_reader.reads).is_equal(2)
	assert_str(_helper.dialog().next_text()).starts_with("Press Test the connection")


## An hour after a good test the headset's software has been closed: coming back says so. The answer that no headset was found stays, since it says what to do.
func test_coming_back_drops_a_good_answer_that_no_longer_holds() -> void:
	_helper.open()
	await _frames(2)
	for case: Array in [[ADVICE_SUITE._answer(), "Connect the headset first"], [{"outcome": "no_instance", "initialised": false}, "No headset is connected yet"]]:
		_reader.facts = _reader.facts.duplicate()
		_reader.facts["programs"] = ["vrserver"]
		_helper.probe().finished.emit(case[0])
		await _frames(2)
		_reader.facts = _reader.facts.duplicate()
		_reader.facts["programs"] = []
		_helper._read_ms -= XrHeadsetHelper.READ_GAP_MS
		_helper.notification(NOTIFICATION_APPLICATION_FOCUS_IN)
		await _frames(2)
		assert_str(_helper.dialog().next_text()).starts_with(case[1])


## The reading that follows an answer never drops it, nor does one that began before it: that one is read again.
func test_an_answer_during_a_reading_is_kept() -> void:
	_reader.facts["programs"] = []
	_helper.open()
	assert_bool(_helper._reading).is_true()
	_helper._read_ms -= 1000
	_helper.probe().finished.emit(ADVICE_SUITE._answer())
	await _frames(4)
	assert_int(_reader.reads).is_equal(2)
	assert_str(_helper.dialog().next_text()).starts_with("Everything is ready.")


## Enter on the keyboard does the next thing, not Close; a test that found no headset leaves the list of what to press open.
func test_the_keyboard_and_the_list_after_a_refused_start() -> void:
	_helper.open()
	await _frames(2)
	var dialog := _helper.dialog()
	assert_object(dialog.gui_get_focus_owner()).is_same(dialog.test_button())
	_helper.probe().finished.emit({"outcome": "no_instance", "initialised": false})
	await _frames(2)
	assert_bool(dialog.how_lines().is_visible_in_tree()).is_true()
	_helper.probe().finished.emit(ADVICE_SUITE._answer())
	await _frames(2)
	assert_bool(dialog.how_lines().is_visible_in_tree()).is_false()
	assert_object(dialog.gui_get_focus_owner()).is_same(dialog.enter_button())


## The top's sentence is not said again in its step; the list folds once an answer came, and opens on a press.
func test_the_top_line_is_said_once_and_the_list_folds() -> void:
	_reader.facts["programs"] = []
	_helper.open()
	await _frames(2)
	var dialog := _helper.dialog()
	var said := (dialog.block(&"connection")["lines"] as Control).get_children().map(func(line: Label) -> String: return line.text)
	assert_array(said).not_contains([dialog.next_text()])
	assert_int(dialog.how_lines().get_child_count()).is_equal(5)
	assert_bool(dialog.how_lines().is_visible_in_tree()).is_true()
	_helper.probe().finished.emit(ADVICE_SUITE._answer())
	assert_bool(dialog.how_lines().is_visible_in_tree()).is_false()
	dialog.how_button().pressed.emit()
	assert_bool(dialog.how_lines().is_visible_in_tree()).is_true()
	await _frames(2)
	assert_bool(dialog.how_lines().is_visible_in_tree()).is_true()


## A session the runtime has given up: the window says so and offers the restart, in the button that enters VR else.
func test_a_lost_session_offers_the_restart() -> void:
	var mock := MockXRInterface.register(true)
	assert_bool(_session.enter()).is_true()
	mock.lose_session()
	_helper.open()
	await _frames(2)
	assert_str(_helper.dialog().next_text()).starts_with("The headset's software has ended the connection.")
	assert_str(_helper.dialog().enter_button().text).is_equal("Restart in VR mode")
	assert_bool(_helper.dialog().enter_button().disabled).is_false()
	_desktop.request_enter()
	assert_bool(_desktop.dialog().visible).is_true()
	assert_bool(_desktop.dialog().get_ok_button().visible).is_true()


func test_enter_vr_closes_the_window_and_goes_the_usual_way() -> void:
	_helper.open()
	_helper.dialog().enter_button().pressed.emit()
	assert_bool(_helper.dialog().visible).is_false()
	assert_int(_entered).is_equal(1)


## Contract 6: with VR on, the running session speaks, the test is off, and Enter VR has nothing to do.
func test_the_window_while_vr_runs() -> void:
	var mock := MockXRInterface.register(true)
	mock.set_hand(&"left", Transform3D.IDENTITY, Transform3D.IDENTITY)
	mock.set_hand(&"right", Transform3D.IDENTITY, Transform3D.IDENTITY)
	assert_bool(_session.enter()).is_true()
	_helper.open()
	await _frames(2)
	assert_bool(_helper.dialog().test_button().disabled).is_true()
	assert_bool(_helper.dialog().enter_button().disabled).is_true()
	_helper.toggle_test()
	assert_bool(_helper.probe().is_running()).is_false()
	var keys: Array = _helper.steps()[2]["lines"].map(func(line: Dictionary) -> String: return line["key"])
	assert_array(keys).contains(["live.on", "live.software", "live.rate"])
	assert_str(_helper.report()).contains("session.in_vr = true")


## Another headset gets the general instructions, and the choice stays for the next opening.
func test_the_choice_changes_the_instructions() -> void:
	_helper.open()
	await _frames(2)
	var texts := func() -> Array: return _helper.dialog().how_lines().get_children().map(func(line: Label) -> String: return line.text)
	var before: Array = texts.call()
	_helper.dialog().choose("other", XrHeadsetAdvice.WIRELESS)
	assert_array(texts.call()).is_not_equal(before)
	assert_str("\n".join(before)).contains("Steam Link")
	assert_str("\n".join(texts.call())).not_contains("Steam Link")
	assert_dict(_helper.dialog().choice()).is_equal({"headset": "other", "way": "wireless"})


## The buttons and the texts fit the window at the smallest size of the app, in both languages.
func test_nothing_is_cut_off() -> void:
	_helper.open()
	await _frames(3)
	var dialog := _helper.dialog()
	for button: Button in [dialog.enter_button(), dialog.test_button(), dialog.check_button(), dialog.copy_button(), dialog.get_ok_button()]:
		assert_float(button.get_global_rect().end.x).is_less_equal(float(dialog.size.x))
	assert_float(dialog.scroll().get_child(0).get_combined_minimum_size().x).is_less_equal(dialog.scroll().size.x)
