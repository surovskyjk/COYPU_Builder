class_name XrHeadsetProbe
extends Node
## *Test the connection* (T-324, contract 1.3): a second, small process of the app in VR mode ([XrHeadsetTestScene]) asks the OpenXR
## runtime for the headset, writes what it hears to a file and ends. This node starts it, waits, and turns the file and the process's log
## into one answer. The app itself never touches the runtime, so a runtime that hangs or crashes takes only that process with it.
##
## [signal finished] comes at most [constant LIMIT_S] after [method start], in every case. The process is ended by its own number: at the
## limit, by [method stop], and when this node leaves the tree, as when the app closes. The headset's software it may have started stays.
##
## The answer: `{outcome, detail, seconds, …}` with the fields the process wrote ([method XrHeadsetTestScene.facts_of]). `detail` is OpenXR's own
## name of the error, for the report.

signal finished(answer: Dictionary)

const LIMIT_S := 57.0
## What the user is told: with [constant CLOSE_S] everything is over by then. It leaves the wearer [constant XrHeadsetTestScene.WEAR_S] after a runtime
## that needs half a minute for its first start.
const HARD_END_S := 60
## How long the process may take to close after its last word.
const CLOSE_S := 1.5
## The last test's log stays here, for whoever has to look closer.
const LAST_LOG := "last_test.log"
const SCENE := "res://addons/coypu_xr/desktop/headset_test.tscn"

## The outcomes.
const ANSWERED := "answered"        # the session began and the headset is worn
const ASLEEP := "asleep"            # the headset is known, but its session does not run, or nobody wears it
const NO_RUNTIME := "no_runtime"    # the runtime could not be loaded
const NO_INSTANCE := "no_instance"  # it was loaded and refused to begin, as some do without a headset
const NO_HEADSET := "no_headset"    # the runtime runs, without a headset
const GRAPHICS := "graphics"        # the runtime and the graphics card or its driver do not fit
const NO_SESSION := "no_session"    # the headset is known, but the runtime refused the session
const TIMEOUT := "timeout"
const FAILED := "failed"            # the process did not start, or ended without a word

## What the engine's log says, in this order, and the outcome it means. The text after it holds OpenXR's name of the error in brackets.
const SIGNS: Array[Array] = [
	["OpenXR: Failed to get system for our form factor", NO_HEADSET],
	["OpenXR: Failed to create session", NO_SESSION],
	["graphics requirements", GRAPHICS],
	["OpenXR: Failed to create Vulkan", GRAPHICS],
	["OpenXR: Failed to obtain Vulkan", GRAPHICS],
	["OpenXR: Unsupported rendering device", GRAPHICS],
	["OpenXR: Failed to enumerate number of extension properties", NO_RUNTIME],
	["Failed to create XR instance", NO_INSTANCE],
]

## Test seams: the program and its arguments, `(answer_path: String, log_path: String, until: float) -> PackedStringArray`, the program first,
## and the limit.
var command := Callable()
var limit_s := LIMIT_S

var _pid := 0
var _ended := false  # the process is known to have ended: its number is not asked about again, since Linux forgets an ended child
var _started_ms := 0
var _last_ms := -1
var _heard := {}
var _answer_path := ""
var _log_path := ""


func _init() -> void:
	name = "XrHeadsetProbe"


## The engine turns `_process` on when a node is ready; it is wanted only while a test runs.
func _ready() -> void:
	set_process(is_running())


func is_running() -> bool:
	return _pid > 0


## The test process's number while it runs, else 0.
func pid() -> int:
	return _pid


func elapsed_s() -> float:
	return (Time.get_ticks_msec() - _started_ms) * 0.001 if is_running() else 0.0


## What the process has told so far, empty before the runtime has answered.
func heard() -> Dictionary:
	return _heard if bool(_heard.get("initialised", false)) else {}


func start() -> void:
	if is_running():
		return
	var folder := ProjectSettings.globalize_path(XrHeadsetFacts.DIR)
	DirAccess.make_dir_recursive_absolute(folder)
	_answer_path = folder.path_join("answer_%d.json" % OS.get_process_id())
	_log_path = folder.path_join("test_%d.log" % OS.get_process_id())
	_clean()
	_started_ms = Time.get_ticks_msec()
	_last_ms = -1
	_heard = {}
	var program: PackedStringArray = (command if command.is_valid() else default_command).call(_answer_path, _log_path,
			Time.get_unix_time_from_system() + limit_s)
	_ended = false
	_pid = maxi(OS.create_process(program[0], program.slice(1)), 0)
	if _pid == 0:
		_finish.call_deferred(FAILED)
		return
	set_process(true)


## Ends the test. Nothing is told.
func stop() -> void:
	set_process(false)
	if _pid > 0:
		if not _ended and OS.is_process_running(_pid):
			OS.kill(_pid)
		_pid = 0
		_clean()


## The app itself, in VR mode and in the app's language, with the test scene in place of its own, in a small window on the app's screen. OpenXR needs a window's
## graphics; `--headless` has none.
static func default_command(answer_path: String, log_path: String, until: float) -> PackedStringArray:
	var out := PackedStringArray([OS.get_executable_path()])
	var project := XrRestart.project_dir()
	if not project.is_empty():
		out.append_array(["--path", project])
	if DisplayServer.get_name() == "headless":
		out.append("--headless")
	else:
		out.append_array(["--screen", str(DisplayServer.window_get_current_screen())])
	out.append_array(["--windowed", "--resolution", "460x150", "--audio-driver", "Dummy", "--language", TranslationServer.get_locale(), "--xr-mode", "on", "--log-file", log_path, SCENE, "--",
		XrHeadsetTestScene.OUT_ARG, answer_path, XrHeadsetTestScene.UNTIL_ARG, "%.1f" % until])
	return out


func _process(_delta: float) -> void:
	var now := Time.get_ticks_msec()
	if _last_ms < 0:
		var read := _read_answer()
		if not read.is_empty():
			_heard = read
		if bool(_heard.get("last", false)):
			_last_ms = now
	_ended = not OS.is_process_running(_pid)
	if _ended or (_last_ms >= 0 and now - _last_ms > int(CLOSE_S * 1000.0)):
		_finish(FAILED)
	elif now - _started_ms > int(limit_s * 1000.0):
		_finish(TIMEOUT)


## Ends the process and tells the answer. `otherwise` is the outcome where neither the file nor the log says more.
func _finish(otherwise: String) -> void:
	var seconds := (Time.get_ticks_msec() - _started_ms) * 0.001
	var log_text := FileAccess.get_file_as_string(_log_path) if FileAccess.file_exists(_log_path) else ""
	var written := _read_answer()
	if not bool(written.get("last", false)):  # the last word may not have replaced the file
		var part := _read(_answer_path + ".part")
		if bool(part.get("last", false)):
			written = part
	var answer := classify(written, log_text, otherwise)
	answer["seconds"] = seconds
	if not log_text.is_empty():
		var kept := FileAccess.open(_log_path.get_base_dir().path_join(LAST_LOG), FileAccess.WRITE)
		if kept != null:
			kept.store_string(log_text)
	stop()
	finished.emit(answer)


func _read_answer() -> Dictionary:
	return _read(_answer_path)


static func _read(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var read: Variant = XrHeadsetFacts.parse_json(FileAccess.get_file_as_string(path))
	return read if read is Dictionary else {}


func _clean() -> void:
	if _answer_path.is_empty():
		return
	for path: String in [_answer_path, _answer_path + ".part", _log_path]:
		if FileAccess.file_exists(path):
			DirAccess.remove_absolute(path)


func _exit_tree() -> void:
	stop()


## The answer from what the process wrote, its log, and `otherwise`: the outcome when neither says more. Only a last word counts as an answer: a
## process that began and then died or hung has failed.
static func classify(written: Dictionary, log_text: String, otherwise: String) -> Dictionary:
	var answer := written.duplicate(true)
	answer["outcome"] = otherwise
	answer["detail"] = ""
	if bool(written.get("initialised", false)) and not bool(written.get("last", false)):
		answer["outcome"] = FAILED
		return answer
	if bool(written.get("initialised", false)):
		answer["outcome"] = ANSWERED if bool(written.get("worn", false)) else ASLEEP
		return answer
	for sign: Array in SIGNS:
		var at := log_text.find(sign[0])
		if at < 0:
			continue
		answer["outcome"] = sign[1]
		var bracket := log_text.find("[", at)
		var end := log_text.find("]", bracket)
		if bracket >= 0 and end > bracket and not log_text.substr(at, bracket - at).contains("\n"):
			answer["detail"] = log_text.substr(bracket + 1, end - bracket - 1).strip_edges()
		break
	return answer


func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE:
		stop()
