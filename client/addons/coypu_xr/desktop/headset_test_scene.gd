class_name XrHeadsetTestScene
extends Node
## The test process's scene (T-324): the app started with `--xr-mode on` and this scene in place of its own, by [XrHeadsetProbe]. The engine has
## asked the runtime for the headset before the scene is there; this node draws a short greeting in the headset, so the runtime begins
## and focuses the session, watches for the controllers, writes what it knows to the file `--vr-test <path>` and quits.
##
## Its time counts from the moment the runtime has answered, however long that took: the user presses the button at the desk, and has
## [constant WEAR_S] to put the headset on ([method is_over]). It ends always [constant SPARE_S] before the time `--vr-until <unix seconds>`, so it does
## not outlive an app that crashed.

const OUT_ARG := "--vr-test"
const UNTIL_ARG := "--vr-until"
const SPARE_S := 4.0
## The greeting stays at least this long, so the wearer sees that something came.
const GREETING_S := 3.0
## Without both controllers it waits this long after the headset is worn.
const WORN_S := 8.0
## The time to put the headset on, from the runtime's answer. Some runtimes call a headset on the desk worn, so nothing but both
## controllers ends the test sooner.
const WEAR_S := 20.0
const WRITE_EVERY_S := 0.25
## The last word is written again this often, this many times: Windows refuses to replace the file while the app reads it.
const LAST_TRIES := 40
const LAST_GAP_MS := 25

var _out := ""
var _until := 0.0
var _interface: OpenXRInterface
var _worn_s := 0.0
var _heard_ms := 0
var _since_write_s := INF
var _done := false


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	_out = value_of(args, OUT_ARG)
	_until = value_of(args, UNTIL_ARG).to_float()
	get_window().title = tr("Testing the headset")
	var label := Label.new()
	label.text = tr("Builder is testing the headset. This window closes by itself.")
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	label.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(label)
	_interface = XRServer.find_interface(XrSession.OPENXR) as OpenXRInterface
	if _interface == null or not _interface.is_initialized():
		_finish()
		return
	_interface.instance_exiting.connect(_on_runtime_quits)
	_heard_ms = Time.get_ticks_msec()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	_build_greeting()
	_write(false)


## What the wearer sees: a dark room and one line of text, a fixed place in the room.
func _build_greeting() -> void:
	var eyes := SubViewport.new()
	eyes.own_world_3d = true
	eyes.use_xr = true
	eyes.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(eyes)
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	environment.environment.background_mode = Environment.BG_COLOR
	environment.environment.background_color = Color(0.09, 0.12, 0.16)
	eyes.add_child(environment)
	var origin := XROrigin3D.new()
	eyes.add_child(origin)
	origin.add_child(XRCamera3D.new())
	for height_m: float in [1.1, 1.6]:  # one for a sitting wearer, one for a standing one
		for turn in 4:
			var text := Label3D.new()
			text.text = tr("The headset works.\nBuilder has found it.")
			text.font_size = 64
			text.pixel_size = 0.002
			var facing := Basis(Vector3.UP, turn * PI * 0.5)
			text.transform = Transform3D(facing, facing * Vector3(0.0, 0.0, -2.0) + Vector3(0.0, height_m, 0.0))
			origin.add_child(text)


func _process(delta: float) -> void:
	if _done:
		return
	var facts := facts_of(_interface)
	if bool(facts["worn"]):
		_worn_s += delta
	var both := (facts["hands"] as Dictionary).values().all(func(hand: Dictionary) -> bool: return bool(hand["seen"]))
	if is_over(_heard_s(), _worn_s, bool(facts["worn"]), both) or Time.get_unix_time_from_system() > _until - SPARE_S:
		_finish()
		return
	_since_write_s += delta
	if _since_write_s >= WRITE_EVERY_S:
		_since_write_s = 0.0
		_write(false)


func _heard_s() -> float:
	return (Time.get_ticks_msec() - _heard_ms) * 0.001


## Whether the test has seen enough: `heard_s` since the runtime answered, `worn_s` with the headset worn, which it is now or not (`worn`), and
## with `both` controllers seen or not.
static func is_over(heard_s: float, worn_s: float, worn: bool, both: bool) -> bool:
	return (worn and both and worn_s >= GREETING_S) or (heard_s >= WEAR_S and (not worn or worn_s >= WORN_S))


## The runtime closes under the test: that is no answer, so there is no last word.
func _on_runtime_quits() -> void:
	if _done:
		return
	_done = true
	get_tree().quit()


func _finish() -> void:
	if _done:
		return
	_done = true
	for i in LAST_TRIES:
		if _write(true):
			break
		OS.delay_msec(LAST_GAP_MS)
	get_tree().quit()


## Whether the file holds it now.
func _write(last: bool) -> bool:
	if _out.is_empty():
		return true
	var facts := facts_of(_interface)
	facts["last"] = last
	facts["left_s"] = left_s(_heard_s(), _until - SPARE_S - Time.get_unix_time_from_system()) if bool(facts["initialised"]) else 0.0
	var file := FileAccess.open(_out + ".part", FileAccess.WRITE)
	if file == null:
		return false
	file.store_string(JSON.stringify(facts))
	file.close()
	return DirAccess.rename_absolute(_out + ".part", _out) == OK


## How long the wearer still has, `heard_s` after the runtime answered and `end_s` before the test ends in every case.
static func left_s(heard_s: float, end_s: float) -> float:
	return maxf(minf(WEAR_S - heard_s, end_s), 0.0)


## What an XR interface tells of its runtime, its headset and its controllers: `{initialised, runtime, version, system, eye, rates_hz, rate_hz,
## began, worn, hands: {left, right: {profile, seen}}}`. The app reads its own session with it too ([XrHeadsetHelper]).
static func facts_of(interface: XRInterface) -> Dictionary:
	var out := {"initialised": interface != null and interface.is_initialized(), "runtime": "", "version": "", "system": "", "eye": [0, 0],
		"rates_hz": [], "rate_hz": 0.0, "began": false, "worn": false, "hands": {}}
	for side in XrInput.SIDES:
		out["hands"][String(side)] = {"profile": "", "seen": false}
	if not bool(out["initialised"]):
		return out
	var info := interface.get_system_info()
	out["runtime"] = str(info.get("XRRuntimeName", ""))
	out["version"] = str(info.get("XRRuntimeVersion", ""))
	out["system"] = str(info.get("OpenXRSystemName", ""))
	var eye := interface.get_render_target_size()
	out["eye"] = [int(eye.x), int(eye.y)]
	if interface.has_method(&"get_available_display_refresh_rates"):
		for rate: Variant in interface.call(&"get_available_display_refresh_rates"):
			(out["rates_hz"] as Array).append(float(rate))
	if interface.has_method(&"get_display_refresh_rate"):
		out["rate_hz"] = float(interface.call(&"get_display_refresh_rate"))
	out["began"] = XrSession.session_running(interface)
	out["worn"] = out["began"] and XrSession.session_focused(interface)
	for side in XrInput.SIDES:
		var tracker := XrInput.tracker_of(side)
		if tracker != null:
			out["hands"][String(side)] = {"profile": tracker.profile, "seen": XrInput.tracked(side)}
	return out


static func value_of(args: PackedStringArray, name_: String) -> String:
	var at := args.find(name_)
	return args[at + 1] if at >= 0 and at + 1 < args.size() else ""
