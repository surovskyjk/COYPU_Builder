extends GdUnitTestSuite
## The timeline bar (T-141): its readout formats, the markers and their tooltips, the scrub's drag, the no-run state, the focus of the
## transport controls, the rebuild rule of the scrub during play, the fit at 1280 by 680 and 1600 by 900 with the run picker heading the scrub
## row, and the transport keys. The keys are pushed
## through the viewport (review decision 4), so the GUI sees each one first; each reaches its transport call through a [UiShell] with a
## spy playback, and the Space behaviour is tested with a real [PlaybackController].
##
## A canned table (five rows 1 s apart, 10 m/s flat) and canned stops stand in for the backend. Nodes are freed with [method auto_free];
## the run's name is set with [method Session.set_import_coypu_result], which [method after_test] clears.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _RUN_ID := "timeline_bar_test_run"
const _RUN_NAME := "Test run for the bar"
const _OTHER_RUN_ID := "timeline_bar_test_run_b"
const _ALIGNMENT_ID := "bar_test_line"
const _HINT := "Compute runs on the Run tab, or open a COYPU run, to play a train here"
const _PICKER_STATES: Array[StringName] = [&"normal", &"hover", &"pressed", &"hover_pressed", &"disabled", &"focus"]
const _PICKER_COLOURS: Array[StringName] = [
	&"font_color", &"font_hover_color", &"font_pressed_color", &"font_hover_pressed_color", &"font_focus_color", &"font_disabled_color",
]

## Whether the test named the run: only then does [method after_test] clear the Session's runs (which emits signals).
var _named := false

## A stop at 10 m (arrives at 1 s, named), one at 30 m (arrives at 3 s, unnamed) and one at 500 m that the run never reaches.
const _STOPS := [
	{"station_m": 30.0, "dwell_s": 2.0, "name": "", "stop_id": "s2", "patterns": []},
	{"station_m": 10.0, "dwell_s": 1.0, "name": "Kralupy nad Vltavou", "stop_id": "s1", "patterns": []},
	{"station_m": 500.0, "dwell_s": 5.0, "name": "Never", "stop_id": "x", "patterns": []},
]


## Records the transport calls a shell makes, in place of a bound run. It reports itself bound, so the shell's keys reach it.
class SpyPlayback extends PlaybackController:
	var calls := PackedStringArray()

	func is_bound() -> bool:
		return true

	func duration() -> float:
		return 4.0

	func toggle() -> void:
		calls.append("toggle")

	func step(seconds: float) -> void:
		calls.append("step %s" % str(seconds))

	func seek(t: float) -> void:
		calls.append("seek %s" % str(t))

	func previous_stop() -> void:
		calls.append("previous_stop")

	func next_stop() -> void:
		calls.append("next_stop")

	func slower() -> void:
		calls.append("slower")

	func faster() -> void:
		calls.append("faster")


## Counts the key presses that reach the end of the unhandled-input chain. It sits at the top of the tree, so Godot calls it last, and only
## when no node below it handled the key (T-141 re-review: the test that proves a key was left unhandled).
class KeyProbe extends Node:
	var seen := 0

	func _unhandled_key_input(_event: InputEvent) -> void:
		seen += 1


## The window the test runner gives is 64 by 64 pixels, so a click on the bar would land outside it: the shell sets the window to its own
## size, and the runner's size is put back after each test.
var _window_size := Vector2i.ZERO


func before_test() -> void:
	_named = false
	_window_size = get_window().size


func after_test() -> void:
	get_window().size = _window_size
	if _named:
		Session.set_import_coypu_result({})
		Session.set(&"_trainsets", {})


func _alignment_table() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": _ALIGNMENT_ID, "row_count": 0, "station_start": 0.0, "station_end": 40.0}
	envelope.blobs = {}
	return AlignmentTable.from_envelope(envelope)


func _run_table(run_id: String = _RUN_ID) -> RunTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {
		"run_id": run_id,
		"dt": 1.0,
		"row_count": 5,
		"duration_s": 4.0,
		"direction": 1,
		"stops": _STOPS,
	}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, 10.0, 20.0, 30.0, 40.0]),
		"speed": PackedFloat32Array([10.0, 10.0, 10.0, 10.0, 10.0]),
		"accel": PackedFloat32Array([0.0, 0.0, 0.0, 0.0, 0.0]),
	}
	return RunTable.from_envelope(envelope)


## A controller bound to the canned run, paused at 0 s. It is in the tree, so its `_process` runs with the frames.
func _bound_controller(run_id: String = _RUN_ID) -> PlaybackController:
	var controller := PlaybackController.new()
	add_child(controller)
	auto_free(controller)
	var node := TrainsetNode.build({"trainset_id": "bar_test_trainset", "cars": []})
	auto_free(node)
	controller.bind(_alignment_table(), _run_table(run_id), node, TimelineState.new())
	return controller


## A bar in the tree, sized as a timeline tab, with `controller` bound to it.
func _make_bar(controller: PlaybackController) -> TimelineBar:
	var bar := TimelineBar.new()
	add_child(bar)
	auto_free(bar)
	bar.position = Vector2.ZERO
	bar.size = Vector2(900.0, 140.0)
	bar.bind_playback(controller)
	return bar


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## The shell in a host of `size`, the window the shell fills. The default is the 1600 by 900 the default preset is tested at.
func _make_shell(size: Vector2 = Vector2(1600.0, 900.0)) -> UiShell:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


## A key event. `alt` and `unicode` are for the AltGr layouts: on the Czech layout `[` is AltGr+F, which arrives as F with Ctrl and Alt held
## and the character `[` (91).
func _key(keycode: Key, shift: bool = false, ctrl: bool = false, pressed: bool = true, echo: bool = false, alt: bool = false, unicode: int = 0) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = pressed
	event.shift_pressed = shift
	event.ctrl_pressed = ctrl
	event.alt_pressed = alt
	event.echo = echo
	event.unicode = unicode
	return event


# --- the readout's formats ---------------------------------------------------------------------------------------------

func test_time_formats_below_and_above_one_hour() -> void:
	assert_str(Fmt.duration(0.0)).is_equal("0:00.0")
	assert_str(Fmt.duration(2.5)).is_equal("0:02.5")
	assert_str(Fmt.duration(65.3)).is_equal("1:05.3")
	assert_str(Fmt.duration(599.9)).is_equal("9:59.9")
	assert_str(Fmt.duration(3599.9)).is_equal("59:59.9")
	assert_str(Fmt.duration(3600.0)).is_equal("1:00:00")
	assert_str(Fmt.duration(3723.4)).is_equal("1:02:03")


func test_tick_labels_are_minutes_and_seconds() -> void:
	assert_str(Fmt.duration(0.0, true)).is_equal("0:00")
	assert_str(Fmt.duration(65.0, true)).is_equal("1:05")
	assert_str(Fmt.duration(3725.0, true)).is_equal("1:02:05")


func test_rates_read_as_the_menu_shows_them() -> void:
	assert_str(TimelineBar.rate_text(0.25)).is_equal("0.25×")
	assert_str(TimelineBar.rate_text(0.5)).is_equal("0.5×")
	assert_str(TimelineBar.rate_text(1.0)).is_equal("1×")
	assert_str(TimelineBar.rate_text(16.0)).is_equal("16×")


func test_speed_is_shown_in_km_per_hour_with_one_decimal() -> void:
	assert_str(Fmt.speed_kmh(20.11)).is_equal("72.4 km/h")
	assert_str(Fmt.speed_kmh(0.0)).is_equal("0.0 km/h")


func test_dwell_and_the_stop_tooltip() -> void:
	assert_str(TimelineBar.dwell_text(30.0)).is_equal("30 s")
	assert_str(TimelineBar.dwell_text(2.5)).is_equal("2.5 s")
	var named := {"station_m": 13000.0, "dwell_s": 30.0, "name": "Kralupy nad Vltavou"}
	assert_str(TimelineBar.stop_text(named)).is_equal("Kralupy nad Vltavou — km 13.000, dwell 30 s")
	var unnamed := {"station_m": 13000.0, "dwell_s": 30.0, "name": ""}
	assert_str(TimelineBar.stop_text(unnamed)).is_equal("Stop — km 13.000, dwell 30 s")


func test_the_hover_text_gives_the_time_and_the_station() -> void:
	assert_str(TimelineBar.hover_text(2.0, 20.0)).is_equal("0:02.0 · km 0.020")


# --- the readout and the run picker -------------------------------------------------------------------------------------

func test_the_readout_shows_time_station_and_speed_and_the_run_name_on_the_picker() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": _RUN_NAME, "alignment_id": _ALIGNMENT_ID}]})
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	assert_str(bar.time_label().text).is_equal("0:00.0 / 0:04.0")
	assert_str(bar.station_label().text).is_equal("km 0.000")
	assert_str(bar.speed_label().text).is_equal("36.0 km/h")
	assert_str(bar.run_picker().get_item_text(0)).is_equal(_RUN_NAME)

	controller.seek(2.5)
	assert_str(bar.time_label().text).is_equal("0:02.5 / 0:04.0")
	assert_str(bar.station_label().text).is_equal("km 0.025")


func test_the_rate_menu_follows_the_controller() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	assert_int(bar.rate_menu().get_item_count()).is_equal(7)
	assert_str(bar.rate_menu().get_item_text(0)).is_equal("0.25×")
	assert_str(bar.rate_menu().get_item_text(6)).is_equal("16×")
	assert_int(bar.rate_menu().selected).is_equal(2)
	controller.faster()
	assert_int(bar.rate_menu().selected).is_equal(3)
	controller.set_loop(true)
	assert_bool(bar.loop_button().button_pressed).is_true()


## T-280: the level crossings close for the train unless the switch is off, and the bar says so once per press.
func test_the_level_crossing_switch_shows_with_a_crossing_and_tells_each_press() -> void:
	var bar := _make_bar(_bound_controller())
	var told: Array[bool] = []
	bar.crossings_toggled.connect(func(on: bool) -> void: told.append(on))
	await _settle()
	assert_bool(bar.crossings_button().visible).is_false()
	bar.set_crossings_shown(true)
	assert_bool(bar.crossings_button().visible).is_true()
	assert_bool(bar.crossings_button().button_pressed).is_true()
	assert_bool(bar.crossings_button().disabled).is_false()
	bar.crossings_button().button_pressed = false
	bar.crossings_button().button_pressed = true
	assert_array(told).is_equal([false, true])


# --- the markers and their tooltips ---------------------------------------------------------------------------------------

func test_markers_sit_at_the_arrivals_and_an_unreached_stop_has_none() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	assert_int(scrub.stop_count()).append_failure_message("the 500 m stop is never reached").is_equal(2)
	if scrub.stop_count() != 2:
		return
	assert_float(scrub.arrival_s(0)).is_equal_approx(1.0, 1e-6)
	assert_float(scrub.departure_s(0)).is_equal_approx(2.0, 1e-6)
	assert_float(scrub.arrival_s(1)).is_equal_approx(3.0, 1e-6)
	assert_float(scrub.departure_s(1)).is_equal_approx(4.0, 1e-6)
	assert_float(scrub.x_for_time(1.0)).is_equal_approx(scrub.x_for_time(0.0) + (scrub.x_for_time(4.0) - scrub.x_for_time(0.0)) * 0.25, 1e-3)


func test_the_marker_tooltip_names_the_stop_and_the_hover_gives_the_time() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	assert_float(scrub.size.x).is_greater(200.0)
	assert_str(scrub.marker_tooltip(0)).is_equal("Kralupy nad Vltavou — km 0.010, dwell 1 s")
	assert_str(scrub.marker_tooltip(1)).is_equal("Stop — km 0.030, dwell 2 s")
	assert_str(scrub.tooltip_at(Vector2(scrub.x_for_time(1.0), 10.0))).is_equal(scrub.marker_tooltip(0))
	assert_str(scrub.tooltip_at(Vector2(scrub.x_for_time(2.0), 10.0))).is_equal("0:02.0 · km 0.020")


# --- the scrub ----------------------------------------------------------------------------------------------------------

func test_a_drag_pauses_the_run_and_the_release_resumes_it() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	controller.play()
	scrub.begin_drag_at(scrub.x_for_time(3.0))
	assert_bool(controller.is_playing()).append_failure_message("a press pauses").is_false()
	assert_float(controller.time()).is_equal_approx(3.0, 0.02)
	scrub.drag_to(scrub.x_for_time(1.0))
	assert_float(controller.time()).is_equal_approx(1.0, 0.02)
	assert_bool(controller.is_playing()).is_false()
	scrub.end_drag()
	assert_bool(controller.is_playing()).append_failure_message("a release resumes a run that played").is_true()


func test_a_drag_of_a_paused_run_leaves_it_paused() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	scrub.begin_drag_at(scrub.x_for_time(2.0))
	scrub.end_drag()
	assert_bool(controller.is_playing()).is_false()
	assert_float(controller.time()).is_equal_approx(2.0, 0.02)


# --- the no-run state ---------------------------------------------------------------------------------------------------

func test_without_a_run_the_bar_shows_the_hint_and_disables_its_controls() -> void:
	var bar := TimelineBar.new()
	add_child(bar)
	auto_free(bar)
	await _settle()
	assert_bool(bar.has_run()).is_false()
	assert_bool(bar.hint_label().visible).is_true()
	assert_str(bar.hint_label().text).is_equal(_HINT)
	assert_bool(bar.scrub_row().visible).is_false()
	assert_bool(bar.controls_enabled()).is_false()
	for button: Button in bar.transport_buttons():
		assert_bool(button.disabled).is_true()
	assert_bool(bar.rate_menu().disabled).is_true()


func test_binding_a_playback_enables_the_bar_and_hides_the_hint() -> void:
	var bar := TimelineBar.new()
	add_child(bar)
	auto_free(bar)
	await _settle()
	var controller := _bound_controller()
	bar.bind_playback(controller)
	await _settle()
	assert_bool(bar.has_run()).is_true()
	assert_bool(bar.hint_label().visible).is_false()
	assert_bool(bar.scrub_row().visible).is_true()
	assert_bool(bar.controls_enabled()).is_true()
	for button: Button in bar.transport_buttons():
		assert_bool(button.disabled).is_false()
	bar.bind_playback(null)
	assert_bool(bar.controls_enabled()).is_false()
	assert_bool(bar.hint_label().visible).is_true()


## T-162: the timeline's controls are reachable by Tab, and a click on a transport control keeps the view's focus, so it is marked so.
func test_the_timeline_controls_are_reachable_by_tab_and_the_transport_ones_keep_the_view_focus() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	for button: Button in bar.transport_buttons():
		assert_int(button.focus_mode).append_failure_message("%s is not reachable by Tab" % button.name).is_equal(Control.FOCUS_ALL)
		assert_bool(button.has_meta(UiShell.KEEPS_VIEW_FOCUS_META)).append_failure_message("%s" % button.name).is_true()
	assert_int(bar.rate_menu().focus_mode).is_equal(Control.FOCUS_ALL)
	assert_int(bar.run_picker().focus_mode).is_equal(Control.FOCUS_ALL)
	assert_int(bar.scrub().focus_mode).is_equal(Control.FOCUS_ALL)
	assert_bool(bar.scrub().has_meta(UiShell.KEEPS_VIEW_FOCUS_META)).is_true()


## T-162: Left and Right on the focused scrub row step the run by the plain-arrow step, as the transport's arrows do.
func test_left_and_right_on_the_focused_scrub_row_step_the_run() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	bar.scrub().grab_focus()
	assert_bool(bar.scrub().has_focus()).append_failure_message("the scrub row takes the focus (visible %s)" % bar.scrub().is_visible_in_tree()).is_true()
	controller.pause()
	await _settle()
	var before := controller.time()
	var steps: Array = []
	bar.scrub().key_stepped.connect(func(direction: int) -> void: steps.append(direction))
	_press(KEY_RIGHT)
	assert_array(steps).append_failure_message("the scrub row received the key").is_equal([1])
	assert_float(controller.time()).append_failure_message("Right on the scrub row").is_equal_approx(before + 1.0, 1e-3)
	_press(KEY_LEFT)
	assert_float(controller.time()).append_failure_message("Left on the scrub row").is_equal_approx(before, 1e-3)


func test_the_transport_buttons_call_the_controller() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	bar.play_button().pressed.emit()
	assert_bool(controller.is_playing()).is_true()
	assert_str(bar.play_button().tooltip_text).is_equal("Pause (Space)")
	bar.play_button().pressed.emit()
	assert_bool(controller.is_playing()).is_false()
	bar.to_end_button().pressed.emit()
	assert_float(controller.time()).is_equal_approx(4.0, 1e-6)
	bar.to_start_button().pressed.emit()
	assert_float(controller.time()).is_equal(0.0)
	bar.next_button().pressed.emit()
	assert_float(controller.time()).is_equal_approx(1.0, 1e-6)
	bar.next_button().pressed.emit()
	assert_float(controller.time()).is_equal_approx(3.0, 1e-6)
	bar.previous_button().pressed.emit()
	assert_float(controller.time()).is_equal_approx(1.0, 1e-6)


# --- the transport keys ---------------------------------------------------------------------------------------------------

func test_each_key_maps_to_its_transport_action() -> void:
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_SPACE)))).is_equal("toggle")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_LEFT)))).is_equal("step_back")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_RIGHT)))).is_equal("step_forward")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_LEFT, true)))).is_equal("jump_back")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_RIGHT, true)))).is_equal("jump_forward")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_LEFT, false, true)))).is_equal("previous_stop")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_RIGHT, false, true)))).is_equal("next_stop")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_HOME)))).is_equal("start")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_END)))).is_equal("end")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_BRACKETLEFT)))).is_equal("slower")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_BRACKETRIGHT)))).is_equal("faster")


func test_a_key_with_other_modifiers_or_a_release_asks_for_nothing() -> void:
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_SPACE, true)))).is_equal("")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_SPACE, false, true)))).is_equal("")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_HOME, true)))).is_equal("")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_SPACE, false, false, false)))).is_equal("")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_SPACE, false, false, true, true)))).is_equal("")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_A)))).is_equal("")


func test_an_arrow_key_may_repeat_and_the_other_keys_do_not() -> void:
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_LEFT, false, false, true, true)))).is_equal("step_back")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_HOME, false, false, true, true)))).is_equal("")


## Review decision 7: `[` and `]` match the character typed. On the Czech layout they are AltGr+F and AltGr+G, which Godot reports as the
## key with Ctrl and Alt held, so the modifiers do not rule them out. The keycode match stays for the layouts where they are plain keys.
func test_the_brackets_match_the_character_whatever_the_modifiers() -> void:
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_F, false, true, true, false, true, 91)))).is_equal("slower")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_G, false, true, true, false, true, 93)))).is_equal("faster")
	# The same keycodes without the character are the letters, and do nothing.
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_F, false, true, true, false, true, 0)))).is_equal("")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_G, false, true, true, false, true, 0)))).is_equal("")
	# The bracket character with Alt alone counts, but a repeat of it does not.
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_BRACKETLEFT, false, false, true, false, true, 91)))).is_equal("slower")
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_BRACKETRIGHT, false, false, true, true, false, 93)))).is_equal("")
	# Shift on the plain key still stops it: the character then is a brace.
	assert_str(String(UiShell.transport_action_for_key(_key(KEY_BRACKETLEFT, true)))).is_equal("")


## Review decision 4: a key goes through the viewport, as the platform delivers it, so the GUI sees it before the unhandled input.
func _press(keycode: Key, shift: bool = false, ctrl: bool = false) -> void:
	get_viewport().push_input(_key(keycode, shift, ctrl))


## A key tap, the press and then the release as a keyboard sends them: a focused button acts on the release (T-141 re-review).
func _tap(keycode: Key) -> void:
	_press(keycode)
	get_viewport().push_input(_key(keycode, false, false, false))


## A left click at the global point `at`: the press and the release, pushed through the viewport.
func _click_at(at: Vector2) -> void:
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.global_position = at
	get_viewport().push_input(press)
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	release.position = at
	release.global_position = at
	get_viewport().push_input(release)


func _click(control: Control) -> void:
	_click_at(control.get_global_rect().get_center())


func test_each_key_reaches_its_transport_call() -> void:
	var shell := await _make_shell()
	var spy := SpyPlayback.new()
	auto_free(spy)
	shell.bind_playback(spy)
	var cases := {
		KEY_SPACE: "toggle",
		KEY_LEFT: "step -1.0",
		KEY_RIGHT: "step 1.0",
		KEY_HOME: "seek 0.0",
		KEY_END: "seek 4.0",
		KEY_BRACKETLEFT: "slower",
		KEY_BRACKETRIGHT: "faster",
	}
	for keycode: Key in cases:
		spy.calls.clear()
		_press(keycode)
		assert_array(Array(spy.calls)).append_failure_message("key %d" % keycode).is_equal([cases[keycode]])
	spy.calls.clear()
	_press(KEY_LEFT, true)
	_press(KEY_RIGHT, true)
	_press(KEY_LEFT, false, true)
	_press(KEY_RIGHT, false, true)
	assert_array(Array(spy.calls)).is_equal(["step -10.0", "step 10.0", "previous_stop", "next_stop"])
	shell.bind_playback(null)


func test_no_transport_key_fires_with_a_text_field_focused() -> void:
	var shell := await _make_shell()
	var spy := SpyPlayback.new()
	auto_free(spy)
	shell.bind_playback(spy)
	var edit := LineEdit.new()
	shell.add_child(edit)
	await _settle()
	edit.grab_focus()
	await get_tree().process_frame
	assert_bool(shell.get_viewport().gui_get_focus_owner() == edit).is_true()
	assert_bool(shell.shortcuts_allowed()).is_false()
	_press(KEY_SPACE)
	_press(KEY_LEFT)
	_press(KEY_HOME)
	_press(KEY_BRACKETLEFT)
	assert_array(Array(spy.calls)).is_empty()
	edit.queue_free()
	shell.bind_playback(null)


func test_no_transport_key_fires_under_an_open_dialog_or_popover() -> void:
	var shell := await _make_shell()
	var spy := SpyPlayback.new()
	auto_free(spy)
	shell.bind_playback(spy)
	shell.show_dialog(&"settings")
	await _settle()
	_press(KEY_SPACE)
	assert_array(Array(spy.calls)).append_failure_message("a dialog is open").is_empty()
	shell.close_dialogs()
	await _settle()

	shell.data_sources_popover().popup()
	await _settle()
	_press(KEY_SPACE)
	assert_array(Array(spy.calls)).append_failure_message("the popover is open").is_empty()
	shell.close_data_sources()
	await _settle()
	_press(KEY_SPACE)
	assert_array(Array(spy.calls)).append_failure_message("both are closed again").is_equal(["toggle"])
	shell.bind_playback(null)


func test_no_transport_key_fires_during_a_project_switch() -> void:
	var shell := await _make_shell()
	var spy := SpyPlayback.new()
	auto_free(spy)
	shell.bind_playback(spy)
	shell.project_files().set(&"_busy", true)
	_press(KEY_SPACE)
	_press(KEY_END)
	assert_array(Array(spy.calls)).append_failure_message("a switch is in flight").is_empty()
	shell.project_files().set(&"_busy", false)
	_press(KEY_SPACE)
	assert_array(Array(spy.calls)).is_equal(["toggle"])
	shell.bind_playback(null)


## T-141 re-review: with no bound run the shell leaves Space unhandled, so it reaches the probe at the top of the tree; with a run it is
## handled and the probe does not see it (review decision 4a).
func test_without_a_bound_playback_the_keys_are_not_handled() -> void:
	var shell := await _make_shell()
	shell.bind_playback(null)
	var probe := KeyProbe.new()
	get_tree().root.add_child(probe)
	get_tree().root.move_child(probe, 0)
	auto_free(probe)
	_press(KEY_SPACE)
	assert_int(probe.seen).append_failure_message("Space was handled with no run").is_equal(1)
	var controller := _bound_controller()
	shell.bind_playback(controller)
	_press(KEY_SPACE)
	assert_int(probe.seen).append_failure_message("Space was not handled with a run").is_equal(1)
	assert_bool(controller.is_playing()).is_true()
	shell.bind_playback(null)


## Space toggles exactly once after a transport button was the last thing clicked: the button does not take the focus, so the key reaches
## the transport and not the button.
func test_space_toggles_exactly_once_after_a_transport_button_was_clicked() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	await _settle()
	_click(shell.timeline_bar().play_button())
	await _settle()
	assert_bool(controller.is_playing()).is_true()
	assert_bool(shell.timeline_bar().play_button().has_focus()).is_false()
	_press(KEY_SPACE)
	assert_bool(controller.is_playing()).append_failure_message("Space did not pause the run once").is_false()
	_press(KEY_SPACE)
	assert_bool(controller.is_playing()).is_true()
	shell.bind_playback(null)


## T-162: a click on a bottom tab or on a Profile selector focuses that panel's region, so the transport keys wait; a click on the view gives
## the keys back, and then Space toggles once and the arrows step.
func test_a_click_on_a_tab_or_a_profile_selector_holds_the_keys_until_the_view_is_clicked() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	await _settle()
	var tabs := shell.bottom_tabs().get_tab_bar()
	assert_int(tabs.focus_mode).append_failure_message("the bottom tab bar is not reachable by Tab").is_equal(Control.FOCUS_ALL)
	_click_at(tabs.get_global_rect().position + tabs.get_tab_rect(1).get_center())
	await _settle()
	assert_str(String(shell.bottom_tab())).is_equal("profile")
	assert_str(String(shell.focus_regions().current())).is_equal("bottom")
	_press(KEY_SPACE)
	assert_bool(controller.is_playing()).append_failure_message("Space with the bottom region focused").is_false()
	_click_at(shell.view_rect().get_center())
	await _settle()
	assert_str(String(shell.focus_regions().current())).is_equal("view")
	_press(KEY_SPACE)
	assert_bool(controller.is_playing()).append_failure_message("Space after the view click").is_true()
	controller.pause()
	controller.seek(0.0)
	_press(KEY_RIGHT)
	assert_float(controller.time()).append_failure_message("Right after the view click steps").is_equal_approx(1.0, 1e-6)

	for choice: OptionButton in [shell.profile_panel().window_choice(), shell.profile_panel().exaggeration_choice()]:
		assert_int(choice.focus_mode).append_failure_message("%s is not reachable by Tab" % choice.name).is_equal(Control.FOCUS_ALL)
		_click(choice)
		choice.get_popup().hide()
		await _settle()
		assert_str(String(shell.focus_regions().current())).append_failure_message("after a click on %s" % choice.name).is_equal("bottom")
		_click_at(shell.view_rect().get_center())
		await _settle()
		controller.seek(0.0)
		_press(KEY_SPACE)
		assert_bool(controller.is_playing()).append_failure_message("Space after a click on %s and the view" % choice.name).is_true()
		controller.pause()
	shell.bind_playback(null)


# --- the focus (T-141 re-review, decision 1) ----------------------------------------------------------------------------

## T-162 guard: a control takes keyboard focus only inside a focus region. Text fields and windows are not walked (a dialog or a popover holds its
## own keys). The Sources button is shown here, and the walk covers the hidden controls too, since a control can be shown later.
func _focusable_outside_regions(node: Node, regions: FocusRegions, found: PackedStringArray) -> void:
	if node is Window or node is LineEdit or node is TextEdit or node is SpinBox:
		return
	if node is Control and (node as Control).focus_mode != Control.FOCUS_NONE and _region_of(node, regions).is_empty():
		found.append(String(node.get_path()))
	for child: Node in node.get_children(true):
		_focusable_outside_regions(child, regions, found)


func _region_of(node: Node, regions: FocusRegions) -> StringName:
	for region: StringName in regions.names():
		var region_root := regions.root(region)
		if node == region_root or region_root.is_ancestor_of(node):
			return region
	return &""


## T-162 guard: an interactive control of a region (a button, a selector, a slider, a tree, a field) that takes no focus is unreachable by Tab.
## Internal children (a tree's scroll bars) are not walked: they are not the region's controls.
func _interactive_without_focus(node: Node, found: PackedStringArray) -> void:
	if node is Window:
		return
	if node is CanvasItem and not (node as CanvasItem).visible:
		return
	var interactive := node is BaseButton or node is Range or node is Tree or node is ItemList or node is LineEdit or node is TextEdit
	if interactive and node is Control and (node as Control).focus_mode == Control.FOCUS_NONE:
		found.append(String(node.get_path()))
	for child: Node in node.get_children():
		_interactive_without_focus(child, found)


## The guard (T-162, acceptance 6): no focusable control lies outside the four regions, every interactive control of a region takes focus,
## and the Tab cycle of each region reaches each of its focusable controls. Text fields and dialogs are exempt from the first rule, as before.
func test_every_focusable_control_is_in_a_region_and_every_region_control_is_reachable_by_tab() -> void:
	var shell := await _make_shell()
	shell.bind_playback(_bound_controller())
	var entries: Array[Dictionary] = [{"source_id": "a", "kind": "terrain", "name": "T", "attribution": "A", "notices": PackedStringArray()}]
	Session.set_data_sources(entries)
	await _settle()
	assert_bool(shell.attribution_button().visible).is_true()
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	await _settle()
	var regions := shell.focus_regions()
	var outside := PackedStringArray()
	_focusable_outside_regions(shell, regions, outside)
	assert_array(Array(outside)).append_failure_message("focusable controls outside a region: %s" % ", ".join(outside)).is_empty()
	for region: StringName in regions.names():
		var unfocusable := PackedStringArray()
		_interactive_without_focus(regions.root(region), unfocusable)
		assert_array(Array(unfocusable)).append_failure_message("%s: unreachable by Tab: %s" % [region, ", ".join(unfocusable)]).is_empty()
		var controls := regions.focusables(region)
		if controls.is_empty():
			continue
		regions.focus(region)
		var reached: Array[Control] = []
		for step in controls.size():
			var owner := get_viewport().gui_get_focus_owner()
			if not reached.has(owner):
				reached.append(owner)
			regions.cycle(true)
		assert_int(reached.size()).append_failure_message("%s: Tab reaches %d of %d controls" % [region, reached.size(), controls.size()]).is_equal(controls.size())
		assert_str(String(regions.current())).append_failure_message("Tab left the %s region" % region).is_equal(String(region))
	Session.set_data_sources([] as Array[Dictionary])
	shell.bind_playback(null)


## The 3D view and the Sources button take no focus, so after a click on either the first Right steps, Space toggles once, and the
## Data sources popover stays closed. The camera keys still work after a click in the view (review decision 1).
func test_after_a_click_on_the_view_or_the_sources_button_the_keys_reach_the_transport() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	var manager := CameraManager.new()
	shell.world_root().add_child(manager)
	shell.bind_camera_manager(manager)
	var entries: Array[Dictionary] = [{"source_id": "a", "kind": "terrain", "name": "T", "attribution": "A", "notices": PackedStringArray()}]
	Session.set_data_sources(entries)
	await _settle()

	_click_at(shell.view_rect().get_center())
	await _settle()
	assert_bool(shell.view_container().has_focus()).append_failure_message("a click on the view gives it the focus (T-162)").is_true()
	_press(KEY_RIGHT)
	assert_float(controller.time()).append_failure_message("Right after a click in the view").is_equal_approx(1.0, 1e-6)
	_tap(KEY_SPACE)
	assert_bool(controller.is_playing()).append_failure_message("Space after a click in the view").is_true()
	assert_bool(shell.data_sources_popover().visible).is_false()
	_press(KEY_3)
	assert_int(manager.mode()).append_failure_message("the camera key 3 after a click in the view").is_equal(CameraManager.Mode.CAB)
	controller.pause()
	controller.seek(0.0)

	_click(shell.attribution_button())
	await _settle()
	await _settle()
	assert_bool(shell.data_sources_popover().visible).append_failure_message("the click did not open the popover").is_true()
	shell.close_data_sources()
	# Past the reopen guard (200 ms after a hide), so a press that reaches the button can reopen the popover, as it did before this fix.
	await get_tree().create_timer(0.25).timeout
	_press(KEY_RIGHT)
	assert_float(controller.time()).append_failure_message("Right after a click on the Sources button").is_equal_approx(1.0, 1e-6)
	_tap(KEY_SPACE)
	# The popover opens deferred, a frame after the button's press, so the frames pass before the popover is read.
	await _settle()
	assert_bool(controller.is_playing()).append_failure_message("Space did not toggle once after the Sources button").is_true()
	assert_bool(shell.data_sources_popover().visible).append_failure_message("Space re-opened the popover").is_false()
	controller.pause()
	Session.set_data_sources([] as Array[Dictionary])
	shell.bind_playback(null)


# --- the cost of play ---------------------------------------------------------------------------------------------------

## The static content (the trace, the markers and the axis) is built at bind, and the row is not repainted while the run plays: the
## playhead moves as a child, and a readout value is formatted only when it changes. Counted over 100 frames of play (review decision 5:
## the count is of the formatting calls, so a removed value guard fails it).
func test_the_static_content_is_not_rebuilt_during_100_frames_of_play() -> void:
	var controller := _bound_controller()
	controller.set_rate(0.25)
	controller.set_loop(true)
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	var rebuilds := scrub.rebuild_count()
	var draws := scrub.draw_count()
	var writes := bar.writes()
	var formats := bar.formats()
	var playhead := scrub.playhead_x()

	controller.play()
	for _frame in 100:
		await get_tree().process_frame

	assert_bool(controller.is_playing()).is_true()
	assert_float(controller.time()).append_failure_message("the clock must move").is_greater(0.0)
	assert_float(scrub.playhead_x()).append_failure_message("the playhead must move").is_greater(playhead)
	assert_int(scrub.rebuild_count()).append_failure_message("the static content was rebuilt during play").is_equal(rebuilds)
	assert_int(scrub.draw_count()).append_failure_message("the scrub row was repainted during play").is_equal(draws)
	# At most one write per tenth of a second and per metre the clock and the station have moved, and one for the first value.
	var written := bar.writes() - writes
	var bound := int(controller.time() * 10.0) + int(controller.lead_station()) + 2
	assert_int(written).append_failure_message("the readout wrote %d texts, more than its %d changes" % [written, bound]).is_less_equal(bound)
	# One format per value that changed: the time and station ticks, and the speed, which does not move at this rate. Removing the value
	# guards formats three texts a frame, which is 300 here.
	var formatted := bar.formats() - formats
	var format_bound := int(controller.time() * 10.0) + int(controller.lead_station()) + 4
	assert_int(formatted).append_failure_message("the readout formatted %d texts, more than its %d changes" % [formatted, format_bound]).is_less_equal(format_bound)
	assert_int(formatted).append_failure_message("a played run must format its readout").is_greater(0)


## Review decision 1: the readout's values sit 12 px apart, km and speed are right-aligned, and the separators are gone.
func test_the_readout_spaces_its_values_and_drops_the_separators() -> void:
	var bar := _make_bar(_bound_controller())
	await _settle()
	var readout := bar.find_child("Readout", true, false) as HBoxContainer
	assert_object(readout).is_not_null()
	if readout == null:
		return
	# T-141 re-review: the gap is measured between the values' rects, not read back from the separation constant.
	var values: Array[Label] = [bar.time_label(), bar.station_label(), bar.speed_label()]
	for k in range(values.size() - 1):
		var gap := values[k + 1].get_global_rect().position.x - values[k].get_global_rect().end.x
		assert_float(gap).append_failure_message("the gap after %s is %.2f px" % [values[k].name, gap]).is_greater_equal(12.0 - 0.01)
	assert_int(readout.get_child_count()).append_failure_message("the readout holds more than its three values").is_equal(3)
	assert_int(bar.station_label().horizontal_alignment).is_equal(HORIZONTAL_ALIGNMENT_RIGHT)
	assert_int(bar.speed_label().horizontal_alignment).is_equal(HORIZONTAL_ALIGNMENT_RIGHT)
	assert_bool(bar.find_children("*", "VSeparator", true, false).is_empty()).is_true()


## Review decision 1: the time cell is sized from the bound run's duration, as the readout writes it (here 4 s), not from 88:88.8.
func test_the_time_cell_is_sized_from_the_runs_duration() -> void:
	var bar := _make_bar(_bound_controller())
	await _settle()
	var font := bar.time_label().get_theme_font(&"font")
	var font_size := bar.time_label().get_theme_font_size(&"font_size")
	var duration_text := font.get_string_size("0:04.0 / 0:04.0", HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	var sample_text := font.get_string_size("88:88.8 / 88:88.8", HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x
	assert_float(bar.time_label().custom_minimum_size.x).append_failure_message("the cell is the duration's width").is_equal(ceilf(duration_text))
	assert_bool(bar.time_label().custom_minimum_size.x < sample_text).append_failure_message("the old 88:88.8 sample is wider").is_true()


## The transport icons follow the preset's icon size (review decision 8), as the ribbon's do.
func test_the_transport_icons_follow_the_icon_size() -> void:
	var bar := _make_bar(_bound_controller())
	await _settle()
	bar.set_icon_size(20)
	for button: Button in bar.transport_buttons():
		assert_int(button.get_theme_constant(&"icon_max_width")).append_failure_message("%s" % button.name).is_equal(20)
	bar.set_icon_size(18)
	assert_int(bar.to_start_button().get_theme_constant(&"icon_max_width")).is_equal(18)


## Review decision 8: with no run the rate menu shows the normal rate, 1x.
func test_without_a_run_the_rate_menu_shows_1x() -> void:
	var bar := TimelineBar.new()
	add_child(bar)
	auto_free(bar)
	await _settle()
	assert_int(bar.rate_menu().selected).is_equal(2)
	assert_str(bar.rate_menu().get_item_text(bar.rate_menu().selected)).is_equal("1×")


## Review decision 8: a hidden bar does not follow the clock, and catches up when it shows again.
func test_a_hidden_bar_does_not_follow_the_clock_until_it_shows_again() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	bar.visible = false
	controller.seek(2.0)
	var formats := bar.formats()
	assert_str(bar.time_label().text).is_equal("0:00.0 / 0:04.0")
	assert_int(bar.formats()).is_equal(formats)
	bar.visible = true
	await _settle()
	assert_str(bar.time_label().text).is_equal("0:02.0 / 0:04.0")


## Review decision 8 (T-146 D): a run without a name of its own is listed by its trainset's name, and as "Run 1" when neither has a name.
func test_the_picker_names_a_run_by_its_trainset_and_then_as_run_n() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": "", "alignment_id": _ALIGNMENT_ID, "trainset_id": "bar_test_trainset"}]})
	var cache: Variant = Session.get(&"_trainsets")
	Session.set(&"_trainsets", {"bar_test_trainset": {"trainset_id": "bar_test_trainset", "name": "Consist A", "cars": []}})
	var bar := _make_bar(_bound_controller())
	await _settle()
	assert_str(bar.run_picker().get_item_text(0)).is_equal("Consist A")
	Session.set(&"_trainsets", {})
	bar.bind_playback(_bound_controller())
	await _settle()
	assert_str(bar.run_picker().get_item_text(0)).is_equal("Run 1")
	Session.set(&"_trainsets", cache)


## T-146 D: with one run the picker is the name label it replaces: flat, with no arrow, in the readout's font and colour in every state, and
## disabled. A single-run project looks as it did before the picker.
func test_with_one_run_the_picker_reads_as_the_name_label_did() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": _RUN_NAME, "alignment_id": _ALIGNMENT_ID, "trainset_id": ""}]})
	var bar := _make_bar(_bound_controller())
	await _settle()
	var picker := bar.run_picker()
	var label := bar.time_label()
	assert_int(picker.item_count).is_equal(1)
	assert_str(picker.get_item_text(0)).is_equal(_RUN_NAME)
	assert_bool(picker.disabled).is_true()
	for state: StringName in _PICKER_STATES:
		assert_bool(picker.get_theme_stylebox(state) is StyleBoxEmpty).append_failure_message("%s has a frame" % state).is_true()
	for colour: StringName in _PICKER_COLOURS:
		assert_bool(picker.get_theme_color(colour).is_equal_approx(label.get_theme_color(&"font_color"))).append_failure_message(
			"%s is not the readout's colour" % colour
		).is_true()
	assert_bool(picker.get_theme_font(&"font") == label.get_theme_font(&"font")).is_true()
	assert_int(picker.get_theme_font_size(&"font_size")).is_equal(label.get_theme_font_size(&"font_size"))
	assert_bool(picker.has_theme_icon_override(&"arrow")).append_failure_message("the arrow is not replaced").is_true()
	var arrow := picker.get_theme_icon(&"arrow").get_image()
	var drawn := 0
	for x in arrow.get_width():
		for y in arrow.get_height():
			if arrow.get_pixel(x, y).a > 0.0:
				drawn += 1
	assert_int(drawn).append_failure_message("the arrow draws %d pixels" % drawn).is_equal(0)
	assert_int(picker.get_theme_constant(&"arrow_margin")).is_equal(0)


## T-146 D: with two or more runs the picker has the theme's OptionButton frame and arrow, with no override, and it is enabled while a run is
## bound. Its frame is the theme's own, padding included, so it looks like the rate menu beside it.
func test_with_two_runs_the_picker_has_the_themes_frame_and_arrow() -> void:
	_two_runs()
	var bar := _make_bar(_bound_controller())
	await _settle()
	var picker := bar.run_picker()
	assert_bool(picker.disabled).is_false()
	assert_bool(picker.has_theme_icon_override(&"arrow")).is_false()
	assert_bool(picker.has_theme_constant_override(&"arrow_margin")).is_false()
	for colour: StringName in _PICKER_COLOURS:
		assert_bool(picker.has_theme_color_override(colour)).append_failure_message("%s is overridden" % colour).is_false()
	for state: StringName in _PICKER_STATES:
		assert_bool(picker.has_theme_stylebox_override(state)).append_failure_message("%s frame is overridden" % state).is_false()
	var frame := picker.get_theme_stylebox(&"normal") as StyleBoxFlat
	assert_object(frame).append_failure_message("the theme's normal frame is not a StyleBoxFlat").is_not_null()
	if frame != null:
		assert_float(frame.bg_color.a).is_greater(0.0)


## T-146 D: with no run the readout shows no name: the picker is empty and disabled, and it reads "No run" nowhere.
func test_with_no_run_the_picker_is_empty_and_disabled() -> void:
	_named = true
	Session.set_import_coypu_result({})
	var bar := _make_bar(_bound_controller())
	await _settle()
	var picker := bar.run_picker()
	assert_int(picker.item_count).is_equal(0)
	assert_str(picker.text).is_empty()
	assert_bool(picker.disabled).is_true()

	_two_runs()
	bar.bind_playback(null)
	await _settle()
	assert_int(picker.item_count).is_equal(0)
	assert_str(picker.text).is_empty()
	assert_bool(picker.disabled).is_true()


## T-146 D: the picker is never hidden. In a narrow bar its text clips, but it keeps its width and stays on the screen; in a wide one it does
## not grow past the transport column above it.
func test_the_picker_stays_visible_and_keeps_its_width_in_a_narrow_or_wide_bar() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": _RUN_NAME, "alignment_id": _ALIGNMENT_ID, "trainset_id": ""}]})
	var bar := _make_bar(_bound_controller())
	await _settle()
	bar.size = Vector2(300.0, 140.0)
	await _settle()
	var picker := bar.run_picker()
	assert_bool(picker.visible).append_failure_message("the picker is hidden at 300 px").is_true()
	assert_float(picker.size.x).append_failure_message("the picker is %.1f px at 300 px" % picker.size.x).is_greater_equal(
		picker.custom_minimum_size.x - 0.01
	)
	bar.size = Vector2(900.0, 140.0)
	await _settle()
	assert_float(picker.size.x).append_failure_message("the picker grew to %.1f px" % picker.size.x).is_equal_approx(picker.custom_minimum_size.x, 0.5)


## Review decision 8: a stop's tooltip shows over its shaded dwell span as well as over its tick.
func test_a_stop_tooltip_shows_over_its_span_as_well_as_its_tick() -> void:
	var bar := _make_bar(_bound_controller())
	await _settle()
	var scrub := bar.scrub()
	# The first stop (Kralupy) dwells from 1 s to 2 s, so 1.5 s is inside its span and far from either tick.
	assert_str(scrub.tooltip_at(Vector2(scrub.x_for_time(1.5), 10.0))).is_equal(scrub.marker_tooltip(0))
	# The second stop dwells from 3 s to 4 s.
	assert_str(scrub.tooltip_at(Vector2(scrub.x_for_time(3.5), 10.0))).is_equal(scrub.marker_tooltip(1))
	assert_str(scrub.tooltip_at(Vector2(scrub.x_for_time(2.5), 10.0))).is_equal("0:02.5 · km 0.025")


## Review decision 8: the axis ticks follow the time ladder, 1 to 30 s, then 1 to 30 min and 1 h, and past an hour a whole number of hours.
func test_the_tick_step_takes_the_first_ladder_step_that_fits() -> void:
	assert_array(Array(TimelineScrub.TICK_LADDER_S)).is_equal([1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0, 300.0, 600.0, 900.0, 1800.0, 3600.0])
	assert_float(_scrub_of_duration(1140.0).tick_step(800.0, 60.0)).is_equal(120.0)
	assert_float(_scrub_of_duration(1140.0).tick_step(800.0, 10.0)).is_equal(15.0)
	assert_float(_scrub_of_duration(4.0).tick_step(800.0, 60.0)).is_equal(1.0)
	assert_float(_scrub_of_duration(10800.0).tick_step(800.0, 60.0)).is_equal(900.0)
	assert_float(_scrub_of_duration(100000.0).tick_step(800.0, 60.0)).is_equal(10800.0)
	assert_float(_scrub_of_duration(1140.0).tick_step(0.0, 60.0)).is_equal(0.0)


## A scrub bound to a two-row run of `duration` seconds (not in the tree: the tick step needs no layout).
func _scrub_of_duration(duration: float) -> TimelineScrub:
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": "tick_test", "dt": duration, "row_count": 2, "duration_s": duration, "direction": 1, "stops": []}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, 10.0]),
		"speed": PackedFloat32Array([10.0, 10.0]),
		"accel": PackedFloat32Array([0.0, 0.0]),
	}
	var scrub := TimelineScrub.new()
	auto_free(scrub)
	scrub.bind_run(RunTable.from_envelope(envelope), [])
	return scrub


## Review decision 3: a resize while paused, and a preset switch, keep the playhead on its time.
func test_the_playhead_follows_a_resize_and_a_preset_switch_while_paused() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	await _settle()
	controller.seek(2.0)
	await _settle()
	var scrub := shell.timeline_bar().scrub()
	assert_float(scrub.playhead_x()).is_equal_approx(scrub.x_for_time(2.0), 0.5)
	(shell.get_parent() as Control).size = Vector2(1200.0, 680.0)
	await _settle()
	assert_float(scrub.playhead_x()).append_failure_message("after a resize").is_equal_approx(scrub.x_for_time(2.0), 0.5)
	shell.apply_preset(UiPreset.SANDBOX)
	await _settle()
	assert_float(scrub.playhead_x()).append_failure_message("after the preset switch").is_equal_approx(scrub.x_for_time(2.0), 0.5)
	shell.bind_playback(null)


## Review decision 8: a drag ends at a motion when the left button is no longer down, even if its release went elsewhere.
func test_a_drag_ends_at_a_motion_without_the_left_button() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	controller.play()
	scrub.begin_drag_at(scrub.x_for_time(3.0))
	assert_bool(scrub.is_dragging()).is_true()
	var motion := InputEventMouseMotion.new()
	motion.position = Vector2(scrub.x_for_time(1.0), scrub.plot_rect().position.y)
	motion.button_mask = 0
	scrub._gui_input(motion)
	assert_bool(scrub.is_dragging()).append_failure_message("the drag went on without the button").is_false()
	assert_bool(controller.is_playing()).append_failure_message("the run that played resumes at the end of the drag").is_true()


## Review decision 8: a window that loses focus ends the drag.
func test_a_drag_ends_when_the_window_loses_focus() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	scrub.begin_drag_at(scrub.x_for_time(2.0))
	assert_bool(scrub.is_dragging()).is_true()
	scrub.get_window().focus_exited.emit()
	assert_bool(scrub.is_dragging()).is_false()


## Review decision 8: a drag that ends at the end of the run leaves it there; the release does not start it again from 0.
func test_a_drag_to_the_end_does_not_restart_the_run_on_release() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	var scrub := bar.scrub()
	controller.play()
	scrub.begin_drag_at(scrub.x_for_time(4.0))
	scrub.end_drag()
	assert_float(controller.time()).is_equal_approx(4.0, 0.02)
	assert_bool(controller.is_playing()).append_failure_message("a release at the end does not play again").is_false()


## T-141 re-review: with loop on, a drag released at the end resumes a run that was playing, from 0, as the loop does.
func test_a_drag_released_at_the_end_with_loop_on_resumes_the_run() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	controller.set_loop(true)
	var scrub := bar.scrub()
	controller.play()
	scrub.begin_drag_at(scrub.x_for_time(4.0))
	scrub.end_drag()
	assert_bool(controller.is_playing()).append_failure_message("a loop released at the end did not resume").is_true()
	assert_float(controller.time()).append_failure_message("the run did not start again from 0").is_less(1.0)
	controller.pause()


## A bound run of no duration cannot play (T-141 re-review): the button stays on play and the clock stays at 0.
func _zero_duration_controller() -> PlaybackController:
	var envelope := IpcEnvelope.new()
	envelope.result = {"run_id": "zero_duration_run", "dt": 0.05, "row_count": 1, "duration_s": 0.0, "direction": 1, "stops": []}
	envelope.blobs = {"station": PackedFloat32Array([5.0]), "speed": PackedFloat32Array([0.0]), "accel": PackedFloat32Array([0.0])}
	var controller := PlaybackController.new()
	add_child(controller)
	auto_free(controller)
	var node := TrainsetNode.build({"trainset_id": "zero_duration_trainset", "cars": []})
	auto_free(node)
	controller.bind(_alignment_table(), RunTable.from_envelope(envelope), node, TimelineState.new())
	return controller


func test_play_on_a_run_of_zero_duration_keeps_the_button_on_play() -> void:
	var controller := _zero_duration_controller()
	var bar := _make_bar(controller)
	await _settle()
	_click(bar.play_button())
	await _settle()
	assert_bool(controller.is_playing()).is_false()
	assert_str(bar.play_button().tooltip_text).is_equal("Play (Space)")
	assert_float(controller.time()).is_equal(0.0)


## T-141 re-review: the floating cards are 260 px at 1280, 280 px at 1360, and 300 px from 1440 up (the bar's pill keeps its room).
func test_floating_card_width_is_260_at_1280_280_at_1360_and_300_from_1440() -> void:
	assert_float(UiShell.floating_card_width(1280.0)).is_equal_approx(260.0, 1e-6)
	assert_float(UiShell.floating_card_width(1360.0)).is_equal_approx(280.0, 1e-6)
	assert_float(UiShell.floating_card_width(1440.0)).is_equal_approx(300.0, 1e-6)
	assert_float(UiShell.floating_card_width(1920.0)).is_equal_approx(300.0, 1e-6)
	assert_float(UiShell.floating_card_width(1000.0)).is_equal_approx(260.0, 1e-6)


## T-141 re-review: `apply_preset` sets the transport icons to the preset's icon size, in both presets.
func test_the_transport_icons_follow_each_presets_icon_size() -> void:
	var shell := await _make_shell()
	shell.bind_playback(_bound_controller())
	await _settle()
	for preset_id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		shell.apply_preset(preset_id)
		await _settle()
		var expected := UiPreset.builtin(preset_id).icon_size_px
		for button: Button in shell.timeline_bar().transport_buttons():
			assert_int(button.get_theme_constant(&"icon_max_width")).append_failure_message("%s in %s" % [button.name, preset_id]).is_equal(expected)
	shell.bind_playback(null)


## Review decision 6: a run that plays past its end stops there, and the play button then shows play, not pause.
func test_the_bar_shows_play_again_when_the_run_reaches_its_end() -> void:
	var controller := _bound_controller()
	var bar := _make_bar(controller)
	await _settle()
	controller.play()
	controller.seek(3.99)
	controller._process(1.0)
	await _settle()
	assert_bool(controller.is_playing()).is_false()
	assert_str(bar.play_button().tooltip_text).is_equal("Play (Space)")


## Review decision 1 (1280 by 680): the bar fits its slot in both presets, and the Timeline panel crosses neither side panel.
func test_the_bar_fits_its_slot_at_1280_by_680_in_both_presets() -> void:
	var shell := await _make_shell(Vector2(1280.0, 680.0))
	shell.bind_playback(_bound_controller())
	await _settle()
	for preset_id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		shell.apply_preset(preset_id)
		await _settle()
		var timeline := shell.panel(&"timeline").get_global_rect()
		for side: StringName in [&"layers", &"inspector"]:
			var card := shell.panel(side).get_global_rect()
			assert_bool(timeline.intersects(card)).append_failure_message(
				"%s: the timeline panel %s runs into %s %s" % [preset_id, str(timeline), str(side), str(card)]
			).is_false()
		var needs := shell.timeline_bar().get_combined_minimum_size().x
		assert_float(needs).append_failure_message(
			"%s: the bar needs %.1f px, the tabs give %.1f" % [preset_id, needs, shell.bottom_tabs().size.x]
		).is_less_equal(shell.bottom_tabs().size.x)
	shell.bind_playback(null)


# --- the colours (review decision 2) ------------------------------------------------------------------------------------------

const _ENGINEERING_THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _SANDBOX_THEME := "res://addons/coypu_shell/ui/theme/sandbox_theme.tres"
## The 3D background of the main scene (scene/main.tscn), which a translucent Sandbox panel lets show through.
const _SCENE_BACKGROUND := Color(0.09, 0.1, 0.12)


func _luminance_of(c: Color) -> float:
	return 0.2126 * _linear_of(c.r) + 0.7152 * _linear_of(c.g) + 0.0722 * _linear_of(c.b)


func _linear_of(channel: float) -> float:
	return channel / 12.92 if channel <= 0.03928 else pow((channel + 0.055) / 1.055, 2.4)


func _contrast_of(a: Color, b: Color) -> float:
	var la := _luminance_of(a)
	var lb := _luminance_of(b)
	return (maxf(la, lb) + 0.05) / (minf(la, lb) + 0.05)


## The scrub's colours are theme tokens in both presets, so the Sandbox preset does not take the Engineering colours. Its axis labels reach
## 4.5:1 on the bar's background: the Engineering panel's fill, and the Sandbox pill's fill at its opacity over the scene behind it.
func test_the_scrub_colours_are_theme_tokens_and_its_labels_reach_4_5_to_1() -> void:
	var engineering := load(_ENGINEERING_THEME) as Theme
	var sandbox := load(_SANDBOX_THEME) as Theme
	for theme: Theme in [engineering, sandbox]:
		for item: String in ["trace", "span", "marker", "axis", "label", "playhead"]:
			assert_bool(theme.has_color(StringName(item), &"TimelineScrub")).append_failure_message("no TimelineScrub/%s" % item).is_true()

	var paper := (engineering.get_stylebox(&"panel", &"DockPanel") as StyleBoxFlat).bg_color
	var ratio_engineering := _contrast_of(engineering.get_color(&"label", &"TimelineScrub"), paper)
	assert_float(ratio_engineering).append_failure_message("Engineering labels are %.2f:1" % ratio_engineering).is_greater_equal(4.5)

	var pill := (sandbox.get_stylebox(&"panel", &"DockPanel") as StyleBoxFlat).bg_color
	var opacity := UiPreset.builtin(UiPreset.SANDBOX).panel_opacity
	var behind := Color(
		pill.r * opacity + _SCENE_BACKGROUND.r * (1.0 - opacity),
		pill.g * opacity + _SCENE_BACKGROUND.g * (1.0 - opacity),
		pill.b * opacity + _SCENE_BACKGROUND.b * (1.0 - opacity),
	)
	var ratio_sandbox := _contrast_of(sandbox.get_color(&"label", &"TimelineScrub"), behind)
	assert_float(ratio_sandbox).append_failure_message("Sandbox labels are %.2f:1" % ratio_sandbox).is_greater_equal(4.5)


# --- the run picker (T-146 D) -------------------------------------------------------------------------------------------

## Two runs in the Session. The first is `_RUN_ID` with `first_name`; the second has no name of its own, so its trainset names it.
## The trainset cache is set before the runs, so the picker that the runs change builds reads the names.
func _two_runs(first_name: String = "Alpha run", second_name: String = "") -> void:
	_named = true
	Session.set(&"_trainsets", {
		"pick_trainset_a": {"trainset_id": "pick_trainset_a", "name": "Consist A", "cars": []},
		"pick_trainset_b": {"trainset_id": "pick_trainset_b", "name": "Consist B", "cars": []},
	})
	Session.set_import_coypu_result({"runs": [
		{"run_id": _RUN_ID, "name": first_name, "alignment_id": _ALIGNMENT_ID, "trainset_id": "pick_trainset_a"},
		{"run_id": _OTHER_RUN_ID, "name": second_name, "alignment_id": _ALIGNMENT_ID, "trainset_id": "pick_trainset_b"},
	]})


## T-170 B2: a computed run carries "computed" after its name, a stale one "stale", a stale computed run both, and an imported current run
## none. The marks and the tooltip sentence come from `origin` and `stale`, so a run named like a mark carries none.
func test_the_picker_marks_a_computed_run_and_a_stale_one() -> void:
	_named = true
	Session.set(&"_trainsets", {"pick_trainset_a": {"trainset_id": "pick_trainset_a", "name": "Consist A", "cars": []}})
	Session.set_import_coypu_result({"runs": [
		{"run_id": _RUN_ID, "name": "computed", "alignment_id": _ALIGNMENT_ID, "trainset_id": "pick_trainset_a"},
		{"run_id": "mark_computed", "name": "Fresh", "alignment_id": _ALIGNMENT_ID, "trainset_id": "pick_trainset_a",
			"origin": "computed", "stale": false, "revision": 4},
		{"run_id": "mark_stale", "name": "Old", "alignment_id": _ALIGNMENT_ID, "trainset_id": "pick_trainset_a",
			"origin": "computed", "stale": true, "revision": 3},
		{"run_id": "mark_imported_stale", "name": "Moved", "alignment_id": _ALIGNMENT_ID, "trainset_id": "pick_trainset_a",
			"origin": "imported", "stale": true},
	]})
	var bar := _make_bar(_bound_controller())
	await _settle()
	var picker := bar.run_picker()
	assert_int(picker.item_count).is_equal(4)
	assert_array([picker.get_item_text(0), picker.get_item_text(1), picker.get_item_text(2), picker.get_item_text(3)]).is_equal(
		["computed", "Fresh · computed", "Old · computed, stale", "Moved · stale"])
	var summaries := Session.runs()
	for index in summaries.size():
		var tip := picker.get_popup().get_item_tooltip(index)
		var note := TimelineBar.run_mark_tip(summaries[index])
		assert_str(tip).starts_with("Consist A")
		if note.is_empty():
			assert_str(tip).is_equal("Consist A")
		else:
			assert_str(tip).is_equal("Consist A\n" + note)
	assert_str(TimelineBar.run_mark_tip(summaries[0])).is_empty()
	assert_str(TimelineBar.run_mark_tip(summaries[2])).contains("Compute runs again")
	assert_str(TimelineBar.run_mark_tip(summaries[3])).is_not_equal(TimelineBar.run_mark_tip(summaries[2]))
	assert_str(TimelineBar.run_mark_tip(summaries[1])).is_not_empty()


## T-170 B2: a newer run list that marks the computed run stale reaches the picker at once, and a new compute clears the mark again.
func test_the_stale_mark_follows_a_newer_run_list() -> void:
	_named = true
	var fresh := {"run_id": _RUN_ID, "name": "Run A", "alignment_id": _ALIGNMENT_ID, "trainset_id": "t", "origin": "computed", "stale": false}
	Session.set_import_coypu_result({"runs": [fresh]})
	var bar := _make_bar(_bound_controller())
	await _settle()
	assert_str(bar.run_picker().get_item_text(0)).is_equal("Run A · computed")
	assert_bool(bar.run_picker().self_modulate.is_equal_approx(Color.WHITE)).is_true()
	var stale := fresh.duplicate()
	stale["stale"] = true
	Session.set_import_coypu_result({"runs": [stale]})
	await _settle()
	assert_str(bar.run_picker().get_item_text(0)).is_equal("Run A · computed, stale")
	assert_float(bar.run_picker().self_modulate.a).append_failure_message("a stale bound run is not subdued").is_less(1.0)
	Session.set_import_coypu_result({"runs": [fresh]})
	await _settle()
	assert_str(bar.run_picker().get_item_text(0)).is_equal("Run A · computed")
	assert_bool(bar.run_picker().self_modulate.is_equal_approx(Color.WHITE)).append_failure_message("the fresh run stays subdued").is_true()


## T-146 D: the picker lists the runs by name, each with its trainset's name as its tooltip, and selects the bound run.
func test_the_run_picker_lists_the_runs_by_name_with_the_trainset_as_tooltip() -> void:
	_two_runs("Alpha run")
	var bar := _make_bar(_bound_controller())
	await _settle()
	var picker := bar.run_picker()
	assert_int(picker.item_count).is_equal(2)
	assert_str(picker.get_item_text(0)).is_equal("Alpha run")
	assert_str(picker.get_item_text(1)).is_equal("Consist B")
	assert_str(picker.get_popup().get_item_tooltip(0)).is_equal("Consist A")
	assert_str(picker.get_popup().get_item_tooltip(1)).is_equal("Consist B")
	assert_int(picker.selected).is_equal(0)
	assert_bool(picker.disabled).is_false()


## T-146 D: the picker selects the run the controller is bound to, whichever it is, and follows a rebind.
func test_the_run_picker_selects_the_bound_run_and_follows_a_rebind() -> void:
	_two_runs()
	var bar := _make_bar(_bound_controller(_OTHER_RUN_ID))
	await _settle()
	assert_int(bar.run_picker().selected).is_equal(1)
	bar.bind_playback(_bound_controller(_RUN_ID))
	await _settle()
	assert_int(bar.run_picker().selected).is_equal(0)


## T-146 D: the picker follows the project's runs. A second run gives it its frame and arrow, enabled; a project down to one run takes them back.
func test_the_picker_follows_the_runs_and_takes_its_frame_back_with_one_run() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": "Only run", "alignment_id": _ALIGNMENT_ID, "trainset_id": ""}]})
	var bar := _make_bar(_bound_controller())
	await _settle()
	var picker := bar.run_picker()
	assert_bool(picker.disabled).is_true()
	assert_bool(picker.has_theme_stylebox_override(&"normal")).is_true()

	_two_runs()
	await _settle()
	assert_int(picker.item_count).is_equal(2)
	assert_bool(picker.disabled).is_false()
	assert_bool(picker.get_theme_stylebox(&"normal") is StyleBoxFlat).append_failure_message("the frame is still flat").is_true()

	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": "Only run", "alignment_id": _ALIGNMENT_ID, "trainset_id": ""}]})
	await _settle()
	assert_int(picker.item_count).is_equal(1)
	assert_bool(picker.disabled).is_true()
	assert_bool(picker.has_theme_stylebox_override(&"normal")).is_true()


## T-146 D, real input: a click opens the picker, and a click on the open list says which run to bind. The bar itself does not move the clock.
func test_a_click_on_the_picker_says_which_run_to_bind() -> void:
	_two_runs()
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	await _settle()
	var chosen: Array = []
	shell.run_chosen.connect(func(run_id: String) -> void: chosen.append(run_id))
	var picker := shell.timeline_bar().run_picker()
	_click(picker)
	await _settle()
	assert_bool(picker.get_popup().visible).append_failure_message("a click did not open the picker").is_true()
	var popup := picker.get_popup()
	_click_at(Vector2(popup.position) + Vector2(popup.size) * Vector2(0.5, 0.75))
	await _settle()
	assert_array(chosen).append_failure_message("the choice did not reach the shell").is_equal([_OTHER_RUN_ID])
	assert_float(controller.time()).is_equal(0.0)
	shell.bind_playback(null)


## The picker's least width (T-146 D): its arrow, six digits of its font, and the widest of its frames, all read from the theme.
func _picker_least_width(picker: OptionButton) -> float:
	var font := picker.get_theme_font(&"font")
	var font_size := picker.get_theme_font_size(&"font_size")
	var six := ceilf(font.get_string_size("888888", HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x)
	var arrow := picker.get_theme_icon(&"arrow").get_width() + picker.get_theme_constant(&"arrow_margin")
	var frame := 0.0
	for state: StringName in _PICKER_STATES:
		frame = maxf(frame, picker.get_theme_stylebox(state).get_minimum_size().x)
	return arrow + six + frame


## The picker's width the transport column gives it (T-146 D): the five transport buttons' extent, gaps included, measured in the layout.
func _transport_column_of(bar: TimelineBar) -> float:
	return bar.to_end_button().get_global_rect().end.x - bar.to_start_button().get_global_rect().position.x


## T-146 D acceptance, at `window`, in both presets: the timeline panel, which grows with the bar, crosses neither side card and encloses the
## bar, so the bar fits its slot; the picker is as wide as the transport column or its least width,
## whichever is larger; its left edge is the first transport button's; the scrub keeps at least 60 % of the row; and no visible control in the
## bar reaches past the bar.
func _check_picker_fit(window: Vector2) -> void:
	_two_runs("A run with a long name that the picker has to clip to its width")
	var shell := await _make_shell(window)
	shell.bind_playback(_bound_controller())
	await _settle()
	for preset_id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		shell.apply_preset(preset_id)
		await _settle()
		var bar := shell.timeline_bar()
		var picker := bar.run_picker()
		var row := bar.scrub_row()
		var scrub := bar.scrub()
		var first := bar.to_start_button().get_global_rect()
		var column := _transport_column_of(bar)
		var least := _picker_least_width(picker)
		var wanted := maxf(column, least)
		var where := "%s at %s" % [preset_id, str(window)]

		var timeline := shell.panel(&"timeline").get_global_rect()
		for side: StringName in [&"layers", &"inspector"]:
			var card := shell.panel(side).get_global_rect()
			assert_bool(timeline.intersects(card)).append_failure_message(
				"%s: the timeline panel %s runs into %s %s" % [where, str(timeline), str(side), str(card)]
			).is_false()
		assert_bool(timeline.encloses(bar.get_global_rect().grow(0.5))).append_failure_message(
			"%s: the bar %s is not inside the timeline panel %s" % [where, str(bar.get_global_rect()), str(timeline)]
		).is_true()
		assert_float(picker.size.x).append_failure_message(
			"%s: the picker is %.2f px, the transport column %.2f and its least width %.2f" % [where, picker.size.x, column, least]
		).is_equal_approx(wanted, 0.5)
		assert_float(picker.get_global_rect().position.x).append_failure_message(
			"%s: the picker's left edge is %.2f, the first button's %.2f" % [where, picker.get_global_rect().position.x, first.position.x]
		).is_equal_approx(first.position.x, 0.5)
		assert_float(scrub.size.x).append_failure_message(
			"%s: the scrub is %.1f px of a %.1f px row" % [where, scrub.size.x, row.size.x]
		).is_greater_equal(row.size.x * 0.6)
		var bar_rect := bar.get_global_rect().grow(0.5)
		for control: Control in bar.find_children("*", "Control", true, false):
			if not control.is_visible_in_tree():
				continue
			assert_bool(bar_rect.encloses(control.get_global_rect())).append_failure_message(
				"%s: %s %s reaches past the bar %s" % [where, control.name, str(control.get_global_rect()), str(bar_rect)]
			).is_true()
	shell.bind_playback(null)


## T-146 D acceptance at 1280 by 680, in both presets.
func test_the_run_picker_fits_1280_by_680_in_both_presets() -> void:
	await _check_picker_fit(Vector2(1280.0, 680.0))


## T-146 D acceptance at 1600 by 900, in both presets.
func test_the_run_picker_fits_1600_by_900_in_both_presets() -> void:
	await _check_picker_fit(Vector2(1600.0, 900.0))


## T-146 D mutant: a picker held at its least width, not at the transport column above it, fails here. At 1600 by 900 the column is wider
## than the least width in both presets, so the picker must be as wide as the column.
func test_the_picker_follows_the_transport_column_and_is_not_held_at_its_least_width() -> void:
	_two_runs("A run with a long name that the picker has to clip to its width")
	var shell := await _make_shell(Vector2(1600.0, 900.0))
	shell.bind_playback(_bound_controller())
	await _settle()
	for preset_id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		shell.apply_preset(preset_id)
		await _settle()
		var bar := shell.timeline_bar()
		var picker := bar.run_picker()
		var column := _transport_column_of(bar)
		var least := _picker_least_width(picker)
		assert_bool(column > least + 20.0).append_failure_message(
			"%s: the column %.1f px is not clearly wider than the least width %.1f px" % [preset_id, column, least]
		).is_true()
		assert_float(picker.size.x).append_failure_message(
			"%s: the picker is %.2f px, the transport column %.2f px" % [preset_id, picker.size.x, column]
		).is_equal_approx(column, 0.5)
	shell.bind_playback(null)


## T-146 D: a change of the transport icons' size changes the buttons' width, and the picker follows the column at once.
func test_the_picker_follows_the_column_when_the_icon_size_changes() -> void:
	_two_runs()
	var shell := await _make_shell(Vector2(1600.0, 900.0))
	shell.bind_playback(_bound_controller())
	await _settle()
	var bar := shell.timeline_bar()
	var before := _transport_column_of(bar)
	bar.set_icon_size(30)
	await _settle()
	var after := _transport_column_of(bar)
	assert_float(after).append_failure_message("the larger icons did not widen the column (%.1f px both)" % after).is_greater(before)
	assert_float(bar.run_picker().size.x).append_failure_message(
		"the picker is %.2f px after the icon size change, the column %.2f" % [bar.run_picker().size.x, after]
	).is_equal_approx(after, 0.5)
	shell.bind_playback(null)


## T-146 D mutant: a picker shown with no run fails here. With no run bound the scrub row, and the picker in it, are hidden, and they show
## again when a run is bound.
func test_the_picker_and_its_scrub_row_are_hidden_with_no_run() -> void:
	_two_runs()
	var bar := TimelineBar.new()
	add_child(bar)
	auto_free(bar)
	await _settle()
	assert_bool(bar.scrub_row().visible).append_failure_message("the scrub row shows with no run").is_false()
	assert_bool(bar.run_picker().is_visible_in_tree()).append_failure_message("the picker shows with no run").is_false()
	bar.bind_playback(_bound_controller())
	await _settle()
	assert_bool(bar.run_picker().is_visible_in_tree()).append_failure_message("the picker is hidden with a run").is_true()
	bar.bind_playback(null)
	await _settle()
	assert_bool(bar.scrub_row().visible).is_false()
	assert_bool(bar.run_picker().is_visible_in_tree()).append_failure_message("the picker shows after the run is unbound").is_false()


## T-146 D review F1: a run that names no trainset is listed disabled, with the reason as its tooltip, and a click on it chooses nothing. The
## run that can play stays enabled, and is the one the picker selects.
func test_a_run_that_names_no_trainset_is_listed_disabled_and_says_why() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [
		{"run_id": _RUN_ID, "name": "Unplayable", "alignment_id": _ALIGNMENT_ID, "trainset_id": ""},
		{"run_id": _OTHER_RUN_ID, "name": "Playable", "alignment_id": _ALIGNMENT_ID, "trainset_id": "pick_trainset_b"},
	]})
	var shell := await _make_shell()
	shell.bind_playback(_bound_controller(_OTHER_RUN_ID))
	await _settle()
	var chosen: Array = []
	shell.run_chosen.connect(func(run_id: String) -> void: chosen.append(run_id))
	var picker := shell.timeline_bar().run_picker()
	var popup := picker.get_popup()
	assert_bool(popup.is_item_disabled(0)).append_failure_message("the run with no trainset is enabled").is_true()
	assert_bool(popup.is_item_disabled(1)).append_failure_message("the playable run is disabled").is_false()
	assert_str(popup.get_item_tooltip(0)).is_equal("This run has no trainset.")
	assert_int(picker.selected).is_equal(1)
	_click(picker)
	await _settle()
	assert_bool(popup.visible).append_failure_message("a click did not open the picker").is_true()
	_click_at(Vector2(popup.position) + Vector2(popup.size) * Vector2(0.5, 0.25))
	await _settle()
	assert_array(chosen).append_failure_message("a disabled run was chosen").is_empty()
	assert_int(picker.selected).is_equal(1)
	shell.bind_playback(null)


## T-146 D review item 2: with one run the flat name starts under the first transport icon, in both presets and after a change of the icon
## size. The icon is left-aligned in its button, so it starts at the button's left edge plus the button's left content inset; the name's first
## glyph starts at the picker's left edge plus its own left content inset, the text being left-aligned. Both come from the controls, and the
## test pins the two alignments they rest on, so a centred name or icon would fail here.
func test_the_flat_name_starts_under_the_first_transport_icon_in_both_presets() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": _RUN_NAME, "alignment_id": _ALIGNMENT_ID, "trainset_id": ""}]})
	var shell := await _make_shell(Vector2(1280.0, 680.0))
	shell.bind_playback(_bound_controller())
	await _settle()
	for preset_id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		shell.apply_preset(preset_id)
		await _settle()
		_assert_name_under_first_icon(shell.timeline_bar(), "%s" % preset_id)
		shell.timeline_bar().set_icon_size(30)
		await _settle()
		_assert_name_under_first_icon(shell.timeline_bar(), "%s at icon 30 px" % preset_id)
	shell.bind_playback(null)


## The flat name's first glyph against the first transport icon, both from the controls (T-146 D review item 2): see the test above.
func _assert_name_under_first_icon(bar: TimelineBar, where: String) -> void:
	var first := bar.to_start_button()
	var picker := bar.run_picker()
	assert_int(first.icon_alignment).append_failure_message("%s: the icon is not left-aligned" % where).is_equal(HORIZONTAL_ALIGNMENT_LEFT)
	assert_int(picker.alignment).append_failure_message("%s: the name is not left-aligned" % where).is_equal(HORIZONTAL_ALIGNMENT_LEFT)
	var icon_x := first.get_global_rect().position.x + first.get_theme_stylebox(&"normal").get_content_margin(SIDE_LEFT)
	var glyph_x := picker.get_global_rect().position.x + picker.get_theme_stylebox(&"normal").get_content_margin(SIDE_LEFT)
	assert_float(absf(glyph_x - icon_x)).append_failure_message(
		"%s: the name starts at %.2f px, the icon at %.2f px" % [where, glyph_x, icon_x]
	).is_less_equal(1.0)


## T-146 D review item 3: a picker whose least width is wider than the transport column stays at that least width, so its arrow and its six
## digits are not cut. The buttons keep their minimum, so a large font makes the least width the wider of the two.
func test_the_picker_is_never_narrower_than_its_least_width() -> void:
	_two_runs()
	var shell := await _make_shell(Vector2(1600.0, 900.0))
	shell.bind_playback(_bound_controller())
	await _settle()
	var bar := shell.timeline_bar()
	var picker := bar.run_picker()
	picker.add_theme_font_size_override(&"font_size", 48)
	bar.set_icon_size(8)
	await _settle()
	var column := _transport_column_of(bar)
	var least := _picker_least_width(picker)
	assert_bool(least > column + 20.0).append_failure_message(
		"the least width %.1f px does not exceed the column %.1f px, so the floor does not bind" % [least, column]
	).is_true()
	assert_float(picker.size.x).append_failure_message(
		"the picker is %.2f px, its least width %.2f px" % [picker.size.x, least]
	).is_equal_approx(least, 0.5)
	shell.bind_playback(null)


## T-146 D review item 3: the flat picker takes the readout's text colour of the preset in force, so a preset switch recolours it. The two
## presets' readouts must differ, or the test could not see a stale colour.
func test_the_flat_picker_takes_each_presets_readout_colour() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": _RUN_NAME, "alignment_id": _ALIGNMENT_ID, "trainset_id": ""}]})
	var shell := await _make_shell(Vector2(1280.0, 680.0))
	shell.bind_playback(_bound_controller())
	await _settle()
	var bar := shell.timeline_bar()
	var picker := bar.run_picker()
	var readouts: Array[Color] = []
	for preset_id: StringName in [UiPreset.ENGINEERING, UiPreset.SANDBOX]:
		shell.apply_preset(preset_id)
		await _settle()
		var readout := bar.time_label().get_theme_color(&"font_color")
		readouts.append(readout)
		for colour: StringName in _PICKER_COLOURS:
			assert_bool(picker.get_theme_color(colour).is_equal_approx(readout)).append_failure_message(
				"%s: %s is %s, the readout is %s" % [preset_id, colour, str(picker.get_theme_color(colour)), str(readout)]
			).is_true()
	assert_bool(readouts[0].is_equal_approx(readouts[1])).append_failure_message("the two presets read the same colour").is_false()
	shell.bind_playback(null)


## T-146 D review item 3: a theme change on its own restyles the flat picker. A preset switch also resizes the icons, which restyles the picker
## too, so this test changes only the theme of the bar, and the picker must follow the readout of each theme in turn.
func test_a_theme_change_alone_recolours_the_flat_picker() -> void:
	_named = true
	Session.set_import_coypu_result({"runs": [{"run_id": _RUN_ID, "name": _RUN_NAME, "alignment_id": _ALIGNMENT_ID, "trainset_id": ""}]})
	var bar := _make_bar(_bound_controller())
	await _settle()
	var picker := bar.run_picker()
	var readouts: Array[Color] = []
	for theme_path: String in [_ENGINEERING_THEME, _SANDBOX_THEME]:
		bar.theme = load(theme_path) as Theme
		await _settle()
		var readout := bar.time_label().get_theme_color(&"font_color")
		readouts.append(readout)
		for colour: StringName in _PICKER_COLOURS:
			assert_bool(picker.get_theme_color(colour).is_equal_approx(readout)).append_failure_message(
				"%s: %s is %s, the readout is %s" % [theme_path, colour, str(picker.get_theme_color(colour)), str(readout)]
			).is_true()
	assert_bool(readouts[0].is_equal_approx(readouts[1])).append_failure_message("the two themes read the same colour").is_false()


# --- the keyboard gate (T-162) ---------------------------------------------------------------------------------------------

## Moves the focus into `region` and lets the frame settle, as the keyboard does.
func _focus_on(shell: UiShell, region: StringName) -> void:
	assert_bool(shell.focus_regions().focus(region)).append_failure_message("%s takes the focus" % region).is_true()
	await _settle()


func test_the_shell_starts_with_the_view_focused() -> void:
	var shell := await _make_shell()
	assert_str(String(shell.focus_regions().current())).is_equal("view")
	assert_object(get_viewport().gui_get_focus_owner()).is_same(shell.view_container())


## Acceptance 2: with Layers focused, Space, the arrows, Home, End, V, 1, 2, 3 and F reach neither the transport, the view nor the cameras.
func test_with_layers_focused_no_view_key_reaches_the_transport_the_view_or_the_cameras() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	var cameras := CameraManager.new()
	add_child(cameras)
	auto_free(cameras)
	shell.bind_camera_manager(cameras)
	await _settle()
	controller.pause()
	var before := controller.time()
	var mode_before := cameras.mode()
	var view_before := Session.view().mode()
	await _focus_on(shell, &"layers")
	for keycode: Key in [KEY_SPACE, KEY_LEFT, KEY_RIGHT, KEY_HOME, KEY_END, KEY_V, KEY_1, KEY_2, KEY_3, KEY_F]:
		_press(keycode)
	await _settle()
	assert_bool(controller.is_playing()).append_failure_message("Space reached the transport").is_false()
	assert_float(controller.time()).append_failure_message("the arrows, Home or End reached the transport").is_equal_approx(before, 1e-6)
	assert_int(cameras.mode()).append_failure_message("a camera key reached the cameras").is_equal(mode_before)
	assert_str(String(Session.view().mode())).append_failure_message("V reached the view").is_equal(String(view_before))
	assert_str(String(shell.focus_regions().current())).append_failure_message("a key moved the focus").is_equal("layers")
	shell.bind_playback(null)


## Acceptance 2: with the view focused, the arrows step the run and never move the GUI focus.
func test_with_the_view_focused_the_arrows_step_the_run_and_never_move_the_gui_focus() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	await _settle()
	controller.pause()
	controller.seek(0.0)
	await _focus_on(shell, &"view")
	_press(KEY_RIGHT)
	await _settle()
	assert_float(controller.time()).append_failure_message("Right steps the run").is_equal_approx(1.0, 1e-3)
	for keycode: Key in [KEY_DOWN, KEY_UP, KEY_LEFT, KEY_RIGHT]:
		_press(keycode)
		await _settle()
		assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("the key %s moved the GUI focus" % keycode).is_same(shell.view_container())
	shell.bind_playback(null)


## Acceptance 2: Tab never leaves the focused region, and Shift+Tab goes back within it.
func test_tab_and_shift_tab_never_leave_the_focused_region() -> void:
	var shell := await _make_shell()
	await _focus_on(shell, &"layers")
	for i in 9:
		_press(KEY_TAB)
		await _settle()
		assert_str(String(shell.focus_regions().current())).append_failure_message("Tab left the layers region").is_equal("layers")
	_press(KEY_TAB, true)
	await _settle()
	assert_str(String(shell.focus_regions().current())).append_failure_message("Shift+Tab left the layers region").is_equal("layers")


## Acceptance 3: F6 leaves a text field, which loses the focus; a dialog blocks F6 and the camera keys.
func test_f6_leaves_a_text_field_and_an_open_dialog_blocks_f6_and_the_camera_keys() -> void:
	var shell := await _make_shell()
	# The transport controls are enabled only with a bound run, and the bottom region has a focusable control only then (T-162).
	shell.bind_playback(_bound_controller())
	await _settle()
	var edit := LineEdit.new()
	shell.focus_regions().root(&"inspector").add_child(edit)
	auto_free(edit)
	await _settle()
	edit.grab_focus()
	await _settle()
	assert_bool(edit.has_focus()).is_true()
	_press(KEY_F6)
	await _settle()
	assert_bool(edit.has_focus()).append_failure_message("F6 left the field focused").is_false()
	assert_str(String(shell.focus_regions().current())).is_equal("bottom")

	var cameras := CameraManager.new()
	add_child(cameras)
	auto_free(cameras)
	shell.bind_camera_manager(cameras)
	await _focus_on(shell, &"view")
	shell.open_settings()
	await _settle()
	assert_bool(shell.settings_dialog().visible).is_true()
	var region := shell.focus_regions().current()
	var mode_before := cameras.mode()
	# The open window takes the key before the shell does, so the gate is driven directly: it must refuse F6 and the camera key too.
	shell._unhandled_key_input(_key(KEY_F6))
	shell._unhandled_key_input(_key(KEY_2))
	await _settle()
	assert_str(String(shell.focus_regions().current())).append_failure_message("F6 moved the focus under a dialog").is_equal(String(region))
	assert_int(cameras.mode()).append_failure_message("a camera key acted under a dialog").is_equal(mode_before)
	shell.close_dialogs()
	await _settle()
	shell.bind_playback(null)


## Acceptance 3: a text field still blocks the ribbon's shortcut, as it blocks the File shortcuts.
func test_a_text_field_still_blocks_a_ribbon_shortcut() -> void:
	var shell := await _make_shell()
	var edit := LineEdit.new()
	shell.focus_regions().root(&"inspector").add_child(edit)
	auto_free(edit)
	await _settle()
	edit.grab_focus()
	await _settle()
	_press(KEY_COMMA, false, true)
	await _settle()
	assert_bool(shell.settings_dialog().visible).append_failure_message("Ctrl+, opened Settings from a text field").is_false()
	assert_bool(edit.has_focus()).is_true()


## Acceptance 2 (the ribbon's shortcuts): a shortcut that is not a view key works from another region, as the File shortcuts do.
func test_a_ribbon_shortcut_that_is_not_a_view_key_works_from_layers() -> void:
	var shell := await _make_shell()
	await _focus_on(shell, &"layers")
	_press(KEY_COMMA, false, true)
	await _settle()
	assert_bool(shell.settings_dialog().visible).is_true()
	shell.close_dialogs()
	await _settle()


## Acceptance 5: rebinding transport_toggle to P makes P play and Space do nothing.
func test_rebinding_transport_toggle_to_p_makes_p_play_and_space_do_nothing() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	await _focus_on(shell, &"view")
	controller.pause()
	var original := InputMap.action_get_events(&"transport_toggle")
	InputMap.action_erase_events(&"transport_toggle")
	var p := InputEventKey.new()
	p.keycode = KEY_P
	p.physical_keycode = KEY_P
	InputMap.action_add_event(&"transport_toggle", p)
	_press(KEY_SPACE)
	assert_bool(controller.is_playing()).append_failure_message("Space played after the rebinding").is_false()
	_press(KEY_P)
	assert_bool(controller.is_playing()).append_failure_message("P did not play after the rebinding").is_true()
	controller.pause()
	InputMap.action_erase_events(&"transport_toggle")
	for event: InputEvent in original:
		InputMap.action_add_event(&"transport_toggle", event)
	shell.bind_playback(null)


## Escape returns the focus to the view from any region, and the view keeps it.
func test_escape_returns_the_focus_to_the_view_from_a_region() -> void:
	var shell := await _make_shell()
	await _focus_on(shell, &"inspector")
	_press(KEY_ESCAPE)
	await _settle()
	assert_str(String(shell.focus_regions().current())).is_equal("view")


# --- the round-3 focus rules (T-162) -------------------------------------------------------------------------------------

## T-162 (F6 dead end): with no run bound, F6 still visits every region in order and wraps, and Shift+F6 goes back the same way.
func test_f6_visits_every_region_in_order_with_no_run_bound_and_wraps() -> void:
	var shell := await _make_shell()
	await _settle()
	assert_str(String(shell.focus_regions().current())).is_equal("view")
	var forward := PackedStringArray()
	for _step in 4:
		_press(KEY_F6)
		await _settle()
		forward.append(String(shell.focus_regions().current()))
	assert_array(Array(forward)).append_failure_message("F6 order without a run").is_equal(["layers", "inspector", "bottom", "view"])
	var backward := PackedStringArray()
	for _step in 4:
		_press(KEY_F6, true)
		await _settle()
		backward.append(String(shell.focus_regions().current()))
	assert_array(Array(backward)).append_failure_message("Shift+F6 order without a run").is_equal(["bottom", "inspector", "layers", "view"])


## T-162 (acceptance 6, round 3): the bottom tab bar is reached by F6 and by Tab; Right switches to Profile; Tab then reaches the Profile
## tab's first control.
func test_the_bottom_tab_bar_is_reached_by_f6_and_tab_and_the_arrows_switch_to_profile() -> void:
	var shell := await _make_shell()
	await _settle()
	var bar := shell.bottom_tabs().get_tab_bar()
	_press(KEY_F6)
	_press(KEY_F6)
	_press(KEY_F6)
	await _settle()
	assert_str(String(shell.focus_regions().current())).is_equal("bottom")
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("F6 did not reach the tab bar").is_same(bar)
	_press(KEY_RIGHT)
	await _settle()
	assert_str(String(shell.bottom_tab())).append_failure_message("Right did not switch to Profile").is_equal("profile")
	_press(KEY_TAB)
	await _settle()
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("Tab after the tab bar").is_same(shell.profile_panel().window_choice())
	assert_str(String(shell.focus_regions().current())).is_equal("bottom")


## Every control of the timeline bar that a click takes keeps the view's focus (T-162, round 3): the transport buttons, the rate, the run
## picker and the scrub row. The walk takes the internal children too.
func test_every_control_of_the_timeline_bar_keeps_the_view_focus_on_a_click() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	await _settle()
	var bar := shell.timeline_bar()
	assert_bool(bar.rate_menu().has_meta(UiShell.KEEPS_VIEW_FOCUS_META)).append_failure_message("the rate control").is_true()
	assert_bool(bar.run_picker().has_meta(UiShell.KEEPS_VIEW_FOCUS_META)).append_failure_message("the run picker").is_true()
	var without := PackedStringArray()
	_controls_without_view_keep(bar, without)
	assert_array(Array(without)).append_failure_message("bottom controls a click takes from the view: %s" % ", ".join(without)).is_empty()
	shell.bind_playback(null)


func _controls_without_view_keep(node: Node, found: PackedStringArray) -> void:
	var control := node as Control
	var takes_click := node is BaseButton or node is TimelineScrub
	if control != null and takes_click and control.focus_mode != Control.FOCUS_NONE and not control.has_meta(UiShell.KEEPS_VIEW_FOCUS_META):
		found.append(String(node.get_path()))
	for child: Node in node.get_children(true):
		_controls_without_view_keep(child, found)


## T-162 (round 3, item 2): in the Sandbox style the view is full-bleed; a click on Play keeps the view's focus, and Right then steps the run.
func _check_play_click(preset: StringName) -> void:
	var shell := await _make_shell()
	shell.apply_preset(preset)
	await _settle()
	await _settle()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	await _settle()
	await _focus_on(shell, &"view")
	_click(shell.timeline_bar().play_button())
	await _settle()
	assert_str(String(shell.focus_regions().current())).append_failure_message("%s: a click on Play took the focus from the view" % preset).is_equal("view")
	assert_bool(controller.is_playing()).append_failure_message("%s: Play did not play" % preset).is_true()
	controller.pause()
	controller.seek(0.0)
	await _settle()
	_press(KEY_RIGHT)
	await _settle()
	assert_float(controller.time()).append_failure_message("%s: Right after a click on Play" % preset).is_equal_approx(1.0, 1e-3)
	shell.bind_playback(null)


func test_a_click_on_play_keeps_the_view_focus_and_right_steps_the_run_in_the_engineering_style() -> void:
	await _check_play_click(UiPreset.ENGINEERING)


func test_a_click_on_play_keeps_the_view_focus_and_right_steps_the_run_in_the_sandbox_style() -> void:
	await _check_play_click(UiPreset.SANDBOX)


## A click on a panel's own text (not a control) focuses that panel's region, in both presets (T-162, round 3, item 2): in the Sandbox style
## the view is under the panel, and the smaller rectangle wins.
func _check_panel_clicks(preset: StringName) -> void:
	var shell := await _make_shell()
	shell.apply_preset(preset)
	await _settle()
	await _settle()
	await _focus_on(shell, &"view")
	_click(shell.inspector_panel().field(&"name").get_parent().get_node("Caption"))
	await _settle()
	assert_str(String(shell.focus_regions().current())).append_failure_message("%s: a click on the Inspector heading" % preset).is_equal("inspector")
	var title := _label_titled(shell.panel(UiShell.PANEL_LAYERS), "Layers")
	_click(title)
	await _settle()
	assert_str(String(shell.focus_regions().current())).append_failure_message("%s: a click on the Layers header" % preset).is_equal("layers")
	assert_object(shell.layers_panel().tree().get_selected()).append_failure_message("%s: a header click highlighted a row" % preset).is_null()
	assert_str(String(Session.selection().kind())).is_empty()
	_click_view_centre(shell)
	await _settle()
	assert_str(String(shell.focus_regions().current())).is_equal("view")


func _label_titled(node: Node, text: String) -> Label:
	for label: Node in node.find_children("*", "Label", true, false):
		if (label as Label).text == text and (label as Label).is_visible_in_tree():
			return label as Label
	return null


func _click_view_centre(shell: UiShell) -> void:
	_click_at(shell.view_rect().get_center())


func test_a_click_on_a_panel_focuses_that_panel_in_the_engineering_style() -> void:
	await _check_panel_clicks(UiPreset.ENGINEERING)


func test_a_click_on_a_panel_focuses_that_panel_in_the_sandbox_style() -> void:
	await _check_panel_clicks(UiPreset.SANDBOX)


## T-162 (round 3, item 1 and 2): the region under a click is the smallest one that holds it, so a panel over the view wins and the view
## takes a point in no panel.
func test_region_at_answers_the_smallest_region_under_the_point() -> void:
	var shell := await _make_shell()
	shell.apply_preset(UiPreset.SANDBOX)
	await _settle()
	await _settle()
	var inside_view := shell.view_rect().position + Vector2(4.0, 4.0)
	assert_str(String(shell._region_at(shell.inspector_panel().field(&"name").get_parent().get_node("Caption").get_global_rect().get_center()))).is_equal("inspector")
	assert_str(String(shell._region_at(inside_view))).is_equal("view")


## T-162 (round 3, item 8): a project opening gives the view the focus, whatever had it: a panel's control, a text field.
func test_a_project_opening_focuses_the_view_whatever_had_focus() -> void:
	var shell := await _make_shell()
	await _focus_on(shell, &"layers")
	EventBus.project_changed.emit()
	await _settle()
	assert_str(String(shell.focus_regions().current())).append_failure_message("after a project opened from Layers").is_equal("view")
	var edit := LineEdit.new()
	shell.inspector_panel().add_child(edit)
	auto_free(edit)
	await _settle()
	edit.grab_focus()
	await _settle()
	EventBus.project_changed.emit()
	await _settle()
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("after a project opened from a text field").is_same(shell.view_container())


## T-162 (round 3, item 10): the control a region remembers is not chosen once it is disabled: after the run is unbound, F6 does not land on
## the disabled Play button.
func test_the_remembered_play_button_is_not_the_landing_control_after_the_run_is_unbound() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	await _settle()
	var play := shell.timeline_bar().play_button()
	play.grab_focus()
	await _settle()
	assert_object(get_viewport().gui_get_focus_owner()).is_same(play)
	shell.bind_playback(null)
	await _settle()
	assert_bool(play.disabled).is_true()
	await _focus_on(shell, &"view")
	assert_bool(shell.focus_regions().focus(&"bottom")).is_true()
	await _settle()
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("the landing control of the bottom region is the disabled Play").is_not_same(play)
	assert_str(String(shell.focus_regions().current())).is_equal("bottom")


## T-162 (round 3, item 10): with the Profile tab current, the Rate button is hidden, so a focus into the bottom region does not land on it.
func test_with_the_profile_tab_current_focus_does_not_land_on_the_hidden_rate_button() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	await _settle()
	var rate := shell.timeline_bar().rate_menu()
	rate.grab_focus()
	await _settle()
	assert_object(get_viewport().gui_get_focus_owner()).is_same(rate)
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	await _settle()
	await _focus_on(shell, &"view")
	assert_bool(shell.focus_regions().focus(&"bottom")).is_true()
	await _settle()
	var owner := get_viewport().gui_get_focus_owner()
	assert_object(owner).append_failure_message("nothing took the focus in the bottom region").is_not_null()
	assert_object(owner).append_failure_message("the focus landed on the hidden Rate button").is_not_same(rate)
	shell.bind_playback(null)


## T-162 (round 3, item 1): a key pressed while a dialog is open, through the viewport's own input path, does not move the focus: the
## shell's `_input` honours the open dialog as its unhandled input does.
func test_tab_under_an_open_dialog_does_not_move_the_focus_through_the_input_path() -> void:
	var shell := await _make_shell()
	await _focus_on(shell, &"layers")
	var before: Control = get_viewport().gui_get_focus_owner()
	shell.open_settings()
	await _settle()
	assert_bool(shell.settings_dialog().visible).is_true()
	_press(KEY_TAB)
	await _settle()
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("Tab under an open dialog moved the focus").is_same(before)
	shell.close_dialogs()
	await _settle()


## T-162 (round 3, item 1): F6 under an open dialog does not move the region. F6 is not checked against the focus owner's window, so only the
## shell's modal guard in `_input` keeps it still.
func test_f6_under_an_open_dialog_does_not_move_the_region() -> void:
	var shell := await _make_shell()
	await _focus_on(shell, &"layers")
	shell.open_settings()
	await _settle()
	assert_bool(shell.settings_dialog().visible).is_true()
	_press(KEY_F6)
	await _settle()
	assert_str(String(shell.focus_regions().current())).append_failure_message("F6 under an open dialog moved the region").is_equal("layers")
	shell.close_dialogs()


## T-162 (round 3, item 7): the "View" indicator keeps its place: the status row does not shift when the view gains or loses the keys.
func test_the_view_indicator_does_not_shift_the_status_row() -> void:
	var shell := await _make_shell()
	await _settle()
	var segments := shell.get_node("Chrome/StatusBar/Segments") as HBoxContainer
	var indicator := shell.find_children("ViewFocusIndicator", "Label", true, false)[0] as Label
	assert_float(indicator.custom_minimum_size.x).append_failure_message("the indicator reserves no width").is_greater(0.0)
	assert_str(indicator.text).is_equal("View")
	var with_view := _segment_rects(segments)
	await _focus_on(shell, &"layers")
	assert_str(indicator.text).is_empty()
	var with_layers := _segment_rects(segments)
	assert_array(with_layers).append_failure_message("the status row shifted when the view lost the keys").is_equal(with_view)
	await _focus_on(shell, &"view")
	assert_str(indicator.text).is_equal("View")


func _segment_rects(segments: HBoxContainer) -> Array:
	var rects: Array = []
	for child: Node in segments.get_children():
		if child is Control:
			rects.append((child as Control).get_global_rect())
	return rects


## T-175: in the plan view Space is the pan modifier (Space+drag), so it does not toggle the run there; back in 3D it toggles again.
func test_in_the_plan_view_space_pans_and_does_not_toggle_the_run() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	var cameras := CameraManager.new()
	add_child(cameras)
	auto_free(cameras)
	cameras.install_rig(CameraManager.Mode.PLAN, PlanViewMode.new())
	shell.bind_camera_manager(cameras)
	await _settle()
	cameras.set_mode(CameraManager.Mode.PLAN)
	_press(KEY_SPACE)
	assert_bool(controller.is_playing()).append_failure_message("Space toggled the run in the plan view").is_false()
	cameras.set_mode(CameraManager.Mode.ORBIT)
	_press(KEY_SPACE)
	assert_bool(controller.is_playing()).append_failure_message("Space did not toggle the run back in 3D").is_true()
	shell.bind_playback(null)
