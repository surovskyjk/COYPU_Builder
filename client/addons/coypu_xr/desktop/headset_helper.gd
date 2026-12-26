class_name XrHeadsetHelper
extends Node
## *Connect a headset…* (T-324): leads from a headset in its box to VR, and finds the fault when it does not work. This node owns the window
## ([XrHeadsetDialog]), the reading of the system ([XrHeadsetFacts]) and the test ([XrHeadsetProbe]), and gives their facts to
## [XrHeadsetAdvice]. It opens on the command [constant COMMAND], from the button beside VR, from the Help menu, and from every message that
## says why VR did not start.
##
## It changes nothing in the system, and starts the test only when its button is pressed.

const COMMAND := &"vr.connect"
## While VR runs the window follows the session this often.
const LIVE_EVERY_S := 1.0
## A second press of the test's button within this time is the end of a double click.
const PRESS_GAP_MS := 1000
## Coming back to the app reads the PC again at most this often.
const READ_GAP_MS := 5000

var _session: XrSession
var _enter := Callable()
var _reader: Node
var _probe := XrHeadsetProbe.new()
var _dialog: XrHeadsetDialog
var _facts := XrHeadsetFacts.unknown()
var _test := {}
var _test_ms := 0
var _pressed_ms := -PRESS_GAP_MS
var _reading := false
var _read_ms := -READ_GAP_MS
var _again := false  # a reading that has to follow the running one
var _asked := false
var _returned := false
var _since_s := 0.0


func _ready() -> void:
	set_process(_dialog != null and _dialog.visible)


## `enter` is what *Enter VR* of the window calls ([method XrDesktop.request_enter]). `host` is the node the window goes under, for its theme.
## `reader` stands in for [XrHeadsetFacts] in a test.
func setup(session: XrSession, enter: Callable, host: Node, reader: Node = null) -> void:
	name = "XrHeadsetHelper"
	_session = session
	_enter = enter
	_reader = reader if reader != null else XrHeadsetFacts.new()
	add_child(_reader)
	add_child(_probe)
	_reader.connect(&"done", _on_facts)
	_probe.finished.connect(_on_answer)
	_dialog = XrHeadsetDialog.new()
	host.add_child(_dialog)
	_dialog.enter_requested.connect(_on_enter)
	_dialog.check_requested.connect(check)
	_dialog.test_requested.connect(toggle_test)
	_dialog.copy_requested.connect(copy_report)
	_dialog.choice_changed.connect(_show)
	_dialog.visibility_changed.connect(_on_visibility)
	for change: Signal in [session.entered, session.left, session.availability_changed]:
		change.connect(_show)


## The ribbon's and the Help menu's commands come through here.
func on_command(id: StringName) -> void:
	if id == COMMAND:
		open()


func dialog() -> XrHeadsetDialog:
	return _dialog


func probe() -> XrHeadsetProbe:
	return _probe


func open() -> void:
	_show()
	_dialog.open()
	check()


## The user asks for the PC's facts again. An old answer of the test goes with it ([method XrHeadsetAdvice.still_counts]).
func check() -> void:
	_asked = true
	_read()


func _read() -> void:
	if _reading:
		_again = true
		return
	_reading = true
	_read_ms = Time.get_ticks_msec()
	_reader.call(&"read")
	_show()


## Starts the test, or ends the one that runs. While Builder itself holds the runtime there is nothing to test.
func toggle_test() -> void:
	var now := Time.get_ticks_msec()
	if now - _pressed_ms < PRESS_GAP_MS:
		return
	_pressed_ms = now
	if _probe.is_running():
		_probe.stop()
	elif live_facts(_session).is_empty():
		_test = {}
		_probe.start()
	_show()


func steps() -> Array[Dictionary]:
	return XrHeadsetAdvice.steps(_facts, _dialog.choice(), _test, live_facts(_session))


func report() -> String:
	return XrHeadsetReport.text_of(_facts, _dialog.choice(), _test, live_facts(_session), steps())


func copy_report() -> void:
	DisplayServer.clipboard_set(report())
	EventBus.status_message.emit(tr("The report on the headset is on the clipboard."))
	_dialog.say_copied()


## What the app's own OpenXR session tells, or an empty Dictionary while the app has none: [method XrHeadsetTestScene.facts_of] with `in_vr`, whether the
## runtime has given the session up for good (`lost`), whether the refresh rate was asked for (`asked`), and the frame times of the last second.
static func live_facts(session: XrSession) -> Dictionary:
	var interface := XrSession.xr_interface()
	if interface == null or not interface.is_initialized():
		return {}
	var out := XrHeadsetTestScene.facts_of(interface)
	if String(out["runtime"]).is_empty():
		out["runtime"] = String(interface.get_name())
	out["in_vr"] = session.is_in_vr()
	out["lost"] = XrSession.session_lost(interface)
	if session.is_in_vr():
		out["asked"] = bool(session.refresh_report().get("asked", false))
		out.merge(session.monitor().live())
	return out


## Shows these facts and this answer in place of the read ones, for the pictures of the manual.
func show_facts(facts: Dictionary, test: Dictionary) -> void:
	_facts = facts
	_test = test
	_test_ms = Time.get_ticks_msec()
	_show()


func _show() -> void:
	if _dialog == null:
		return
	var live := live_facts(_session)
	var all := steps()
	_dialog.show_steps(all, XrHeadsetAdvice.next_of(all, _test, live), {"reading": _reading, "looking": _asked and _test.is_empty(),
		"testing": _probe.is_running(), "held": not live.is_empty(), "in_vr": _session.is_in_vr(), "outcome": _test.get("outcome", "")})
	if _probe.is_running():
		_dialog.show_progress(_probe.elapsed_s(), _probe.heard())


func _on_facts(facts: Dictionary) -> void:
	_reading = false
	_facts = facts
	var now := Time.get_ticks_msec()
	# A reading from before the answer says nothing about it. Coming back drops only an answer that found the headset: the others say what to do.
	if _read_ms >= _test_ms and (_asked or (_returned and bool(_test.get("initialised", false)))) \
			and not XrHeadsetAdvice.still_counts(facts, (now - _test_ms) * 0.001):
		_test = {}
	_asked = false
	_returned = false
	if _again:
		_again = false
		_read()
	_show()


func _on_answer(answer: Dictionary) -> void:
	_test = answer
	_test_ms = Time.get_ticks_msec()
	_asked = false  # what was asked before the answer does not judge it
	_returned = false
	_read()  # the test may have started the runtime, or ended with it
	_show()


func _on_enter() -> void:
	_probe.stop()
	_dialog.hide()
	_enter.call()


## A closed window needs no test and no reading.
func _on_visibility() -> void:
	if not _dialog.visible:
		_probe.stop()
	set_process(_dialog.visible)


## The user comes back from the headset's software: what it changed shows without *Check again*.
func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_FOCUS_IN and _dialog != null and _dialog.visible and not _probe.is_running() \
			and not _reading and Time.get_ticks_msec() - _read_ms >= READ_GAP_MS:
		_returned = true
		_read()
		_show()


func _process(delta: float) -> void:
	if _probe.is_running():
		_dialog.show_progress(_probe.elapsed_s(), _probe.heard())
	_since_s += delta
	if _since_s >= LIVE_EVERY_S:
		_since_s = 0.0
		if not live_facts(_session).is_empty():
			_show()
