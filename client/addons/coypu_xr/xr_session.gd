class_name XrSession
extends Node
## VR mode (T-237, contracts 1 and 2; ADR 0026 §2). VR is a launch mode: the app started with Godot's `--xr-mode on` initialises
## OpenXR at startup, and "Enter VR" switches the 3D view to the headset. From a normal start [XrDesktop] offers to start again so (T-313).
##
## [method enter] stores the desktop rig and the look, stops the camera manager's own follow of the render origin, places the [XrRig]
## 1.6 m below the desktop camera at its yaw, switches the 3D view's [SubViewport] to the headset (`use_xr`) and the look to `vr`, and
## emits [signal entered]. [method leave] undoes each step. The runtime ending its session (stopping, or lost) leaves VR by itself.
## While in VR, the desktop 3D view shows the left eye ([XrMirror]).
##
## The session works through the primary XR interface: OpenXR after `--xr-mode on`, or [MockXRInterface] in the tests and under
## `--xr-mock`. It never starts a runtime itself.
##
## T-238 A: the session also holds the pointing collision ([XrPointingCollision]), beside the world node under the 3D view's viewport, and
## runs its upkeep around the head while in VR. The scene registers its sources and its pick dispatcher here, and binds the run the cab
## rides. While in VR the track's level of detail follows the head ([member CameraManager.lod_viewpoint]), as the terrain and the
## context do. Leaving VR leaves the review mode too.
##
## T-238 B: entering hands the rig the desktop view's centre, where the table-top's model is centred when it is entered from no mode, and
## leaving clears the measurement.
##
## T-240: entering asks the interface for [constant TARGET_REFRESH_HZ] when its runtime lists that rate ([method request_refresh_rate]),
## and logs the rate it got. A runtime that lists no rates cannot be asked: the rate is then the one set in the runtime's own settings.

signal entered()
signal left()
## Whether VR can be entered changed; the ribbon group follows it.
signal availability_changed()

## The reasons Enter VR is unavailable (contract 1). Each is a key; [method reason_text] gives its sentence.
const NOT_VR_MODE := "xr.not_vr_mode"
const NO_RUNTIME := "xr.no_runtime"
const NO_HEADSET := "xr.no_headset"
const NO_SESSION := "xr.no_session"
## On entering, the XR origin is placed this far below the desktop camera, so a standing head is about where the camera was.
const EYE_HEIGHT_M := 1.6
const OPENXR := "OpenXR"
## The refresh rate VR asks the runtime for (ADR 0026 §5).
const TARGET_REFRESH_HZ := 90.0

## Whether entering shows the welcome (T-313): the app sets it; a scripted route and the tests of the parts leave it off.
var welcome_on_enter := false

var _cameras: CameraManager
var _viewport: SubViewport
var _settings: UserSettings
var _rig: XrRig
var _monitor: FrameTimingMonitor
var _mirror: XrMirror
var _collision: XrPointingCollision
var _in_vr := false
var _stored := {}
var _reason := ""
var _watched: XRInterface
var _refresh := {}
## Test seam: the engine arguments [method vr_mode_requested] reads instead of the command line.
var _args_seam: Variant = null
var _args := PackedStringArray()
var _args_read := false
var _runtime: Variant = null  # whether a runtime is installed; null before it was looked for
var _runtime_kept := false


## Wires the session: the desktop rigs, the 3D view's viewport, the world node the rig is placed under, the user's settings (the comfort
## choices) and the 3D view's container, which the mirror covers while in VR. `settings` and `view` may be null in a test.
func setup(cameras: CameraManager, viewport: SubViewport, world: Node3D, settings: UserSettings, view: Control = null) -> void:
	_cameras = cameras
	_viewport = viewport
	_settings = settings
	_rig = XrRig.new()
	_rig.visible = false  # nothing of the rig is seen on the desktop: neither the pointer nor the hands
	world.add_child(_rig)
	_collision = XrPointingCollision.new()
	viewport.add_child(_collision)
	_collision.set_viewpoint_source(_rig.head_render)
	_rig.set_collision(_collision)
	_rig.leave_requested.connect(leave)
	_monitor = FrameTimingMonitor.new()
	_monitor.name = "FrameTimingMonitor"
	add_child(_monitor)
	_monitor.setup(viewport)
	_rig.set_monitor(_monitor)
	_rig.set_settings(settings)
	if view != null:
		_mirror = XrMirror.new()
		_mirror.setup(viewport, view)
	_reason = unavailable_reason()


func rig() -> XrRig:
	return _rig


func monitor() -> FrameTimingMonitor:
	return _monitor


## The pointing collision VR points and teleports with (T-238 A, contract 3).
func pointing() -> XrPointingCollision:
	return _collision


## The run the cab rides and the panel drives (T-238 A): see [method XrRig.bind_subject].
func bind_subject(trainset: TrainsetNode, playback: PlaybackController, table: AlignmentTable) -> void:
	_rig.bind_subject(trainset, playback, table)


## The scene's pick dispatcher, `(origin, direction) -> Dictionary` (T-238 A, contract 2), or with `takes_reach`
## `(origin, direction, reach_m) -> Dictionary` (T-240).
func set_pick_ray(pick_ray: Callable, takes_reach: bool = false) -> void:
	_rig.set_pick_ray(pick_ray, takes_reach)


func mirror() -> XrMirror:
	return _mirror


func is_in_vr() -> bool:
	return _in_vr


## Test seam: the engine's command-line arguments, as `OS.get_cmdline_args()` gives them. Null restores the real command line.
func set_args_seam(args: Variant) -> void:
	_args_seam = args


## Whether VR can be entered: the primary XR interface is initialised and its session is running.
func available() -> bool:
	return unavailable_reason().is_empty()


## Why VR cannot be entered, as a key ([constant NOT_VR_MODE], [constant NO_RUNTIME], [constant NO_HEADSET] or [constant NO_SESSION]), or
## "" when it can. OpenXR that was asked for and did not start has no runtime on this computer, or a runtime without its headset.
func unavailable_reason() -> String:
	var interface := xr_interface()
	var initialised := interface != null and interface.is_initialized()
	if not initialised:
		if not vr_mode_requested(_cmdline()) and not interface is MockXRInterface:
			return NOT_VR_MODE
		return NO_HEADSET if runtime_installed() else NO_RUNTIME
	if not session_running(interface):
		return NO_SESSION
	return ""


## The sentence of a reason key, in the user's language.
static func reason_text(key: String) -> String:
	match key:
		NOT_VR_MODE:
			return TranslationServer.translate("VR needs the app started in VR mode. Press Enter VR to start it again so.")
		NO_RUNTIME:
			return TranslationServer.translate("This computer has no OpenXR runtime. Install the headset's software for this computer, set it as the OpenXR runtime in its settings, then press Enter VR again.")
		NO_HEADSET:
			return TranslationServer.translate("The headset did not answer when the app started. Connect it to this computer, start its streaming if it is wireless, put it on, then restart in VR mode.")
		NO_SESSION:
			return TranslationServer.translate("The headset is not ready. Put it on and wake it, then try again.")
	return ""


## The interface VR goes through: the primary one, else the OpenXR interface the engine registers (initialised only in VR mode).
static func xr_interface() -> XRInterface:
	var primary := XRServer.primary_interface
	if primary != null:
		return primary
	return XRServer.find_interface(OPENXR)


## Whether the app was started in VR mode: `--vr` among its own arguments, which every start in VR mode passes, since the engine keeps
## `--xr-mode on` to itself and does not list it (T-313).
static func vr_mode_requested(args: PackedStringArray) -> bool:
	for index in args.size():
		var arg := args[index]
		if arg == "--xr-mode=on" or arg == "--vr":
			return true
		if arg == "--xr-mode" and index + 1 < args.size() and args[index + 1] == "on":
			return true
	return false


## Whether this computer has an OpenXR runtime, as the OpenXR loader finds it: the variable `XR_RUNTIME_JSON`, the registry on Windows,
## a file elsewhere. It is looked up once; [method look_for_runtime] looks again.
func runtime_installed() -> bool:
	if _runtime == null:
		_runtime = find_runtime()
	return bool(_runtime)


func look_for_runtime() -> void:
	if not _runtime_kept:
		_runtime = null


## Test seam: whether a runtime is installed. Null looks for it again.
func set_runtime_seam(installed: Variant) -> void:
	_runtime = installed
	_runtime_kept = installed != null


static func find_runtime() -> bool:
	var named := OS.get_environment("XR_RUNTIME_JSON")
	if not named.is_empty():
		return FileAccess.file_exists(named)
	if OS.get_name() == "Windows":
		var out := []
		return OS.execute("reg", PackedStringArray(["query", "HKLM\\SOFTWARE\\Khronos\\OpenXR\\1", "/v", "ActiveRuntime"]), out) == 0
	for folder: String in [OS.get_environment("XDG_CONFIG_HOME"), OS.get_environment("HOME") + "/.config", "/etc/xdg", "/etc"]:
		if not folder.is_empty() and FileAccess.file_exists(folder + "/openxr/1/active_runtime.json"):
			return true
	return false


## Whether the interface's session runs: OpenXR's state is synchronised, visible or focused; the mock says so itself.
static func session_running(interface: XRInterface) -> bool:
	if interface == null or not interface.is_initialized():
		return false
	if interface.has_method(&"is_session_running"):
		return bool(interface.call(&"is_session_running"))
	if interface is OpenXRInterface:
		var state := (interface as OpenXRInterface).get_session_state()
		return state in [
			OpenXRInterface.SESSION_STATE_SYNCHRONIZED, OpenXRInterface.SESSION_STATE_VISIBLE, OpenXRInterface.SESSION_STATE_FOCUSED,
		]
	return true


## Switches the 3D view to the headset (contract 2). Returns false, and changes nothing, when VR is not available or already entered.
func enter() -> bool:
	if _in_vr or not available():
		return false
	var desktop := _cameras.active_camera()
	_stored = {
		"look": Session.view().look(),
		"mode": _cameras.mode(),
		"camera": desktop,
		"camera_current": desktop.current,
		"follow": _cameras.follow_enabled,
		"use_xr": _viewport.use_xr,
		"origin_current": _rig.current,
	}
	_cameras.follow_enabled = false
	var anchor := Origin.offset64(Origin.render_to_base(desktop.global_position), Vector3.DOWN, EYE_HEIGHT_M)
	_rig.place_at(anchor, yaw_of(desktop.global_basis))
	_rig.set_desktop_focus(_cameras.focus_point64())
	_rig.apply_settings()
	_rig.current = true
	_rig.camera().current = true
	ViewLook.apply_camera_overlays(_rig.camera())
	_rig.active = true
	_rig.visible = true
	_rig.begin(xr_interface(), welcome_on_enter)
	_collision.active = true
	_cameras.lod_viewpoint = _rig.head_render
	_viewport.use_xr = true
	Session.view().set_look(ViewState.VR)
	_watch(xr_interface())
	_refresh = request_refresh_rate(xr_interface())
	print(refresh_rate_line(_refresh))
	if _mirror != null:
		_mirror.show_mirror(true)
	_in_vr = true
	entered.emit()
	return true


## What the last entry asked of the runtime's refresh rate: see [method request_refresh_rate]. Empty before the first entry.
func refresh_report() -> Dictionary:
	return _refresh.duplicate(true)


## Asks `interface` for `target_hz` when its runtime lists that rate (OpenXR's `get_available_display_refresh_rates` and
## `set_display_refresh_rate`, which the mock mirrors). Returns `{target_hz, available_hz, askable, asked, rate_hz}`: the rates listed,
## whether the interface can be asked at all, whether the target was asked for, and the rate the interface reports right after. An
## OpenXR runtime may take a frame or more to switch; the frame-timing log reads the rate again when a route ends.
static func request_refresh_rate(interface: XRInterface, target_hz: float = TARGET_REFRESH_HZ) -> Dictionary:
	var report := {"target_hz": target_hz, "available_hz": [], "askable": false, "asked": false, "rate_hz": 0.0}
	if interface == null:
		return report
	var available: Array = []
	if interface.has_method(&"get_available_display_refresh_rates"):
		for rate: Variant in interface.call(&"get_available_display_refresh_rates"):
			available.append(float(rate))
	report["available_hz"] = available
	report["askable"] = not available.is_empty() and interface.has_method(&"set_display_refresh_rate")
	if bool(report["askable"]):
		for rate: float in available:
			if absf(rate - target_hz) < 0.5:
				interface.call(&"set_display_refresh_rate", rate)
				report["asked"] = true
				break
	if interface.has_method(&"get_display_refresh_rate"):
		report["rate_hz"] = float(interface.call(&"get_display_refresh_rate"))
	return report


## The log line of a refresh report, for the app's output (English: a log, not the user's view).
static func refresh_rate_line(report: Dictionary) -> String:
	var listed: Array = report.get("available_hz", [])
	if not bool(report.get("askable", false)):
		return "XrSession: refresh rate %.1f Hz; the runtime lists no rates, so it is the runtime's own setting" % float(report.get("rate_hz", 0.0))
	return "XrSession: refresh rate %.1f Hz; asked for %.1f Hz: %s; listed %s" % [
		float(report.get("rate_hz", 0.0)), float(report.get("target_hz", 0.0)), "yes" if bool(report.get("asked", false)) else "not listed",
		str(listed),
	]


## Returns the 3D view to the desktop (contract 2): each step of [method enter] in reverse.
func leave() -> void:
	if not _in_vr:
		return
	_in_vr = false
	if _mirror != null:
		_mirror.show_mirror(false)
	_watch(null)
	Session.view().set_look(_stored["look"])
	_viewport.use_xr = bool(_stored["use_xr"])
	_rig.set_mode(XrRig.Mode.NONE)
	_rig.set_measuring(false)
	_rig.clear_measurement()
	_rig.end()
	_rig.active = false
	_rig.visible = false
	_collision.active = false
	_cameras.lod_viewpoint = Callable()
	_rig.vignette().visible = false
	_rig.set_fade(0.0)
	_rig.comfort().reset_motion()
	_rig.camera().current = false
	_rig.current = bool(_stored["origin_current"])
	# The active rig's camera takes the view back: the one entered from, or the one a mode switch on the desktop chose meanwhile.
	if bool(_stored["camera_current"]):
		_cameras.active_camera().current = true
	_cameras.follow_enabled = bool(_stored["follow"])
	_stored = {}
	left.emit()


## The yaw of a camera's view about the vertical, in radians: the angle a [Basis] turned about +Y would need to look the same way.
static func yaw_of(view: Basis) -> float:
	var forward := -view.z
	return atan2(-forward.x, -forward.z)


func _cmdline() -> PackedStringArray:
	if _args_seam != null:
		return PackedStringArray(_args_seam)
	if not _args_read:
		_args = OS.get_cmdline_args() + OS.get_cmdline_user_args()
		_args_read = true
	return _args


## Listens to the session signals of `interface` (OpenXR's, which the mock mirrors), and to nothing for null.
func _watch(interface: XRInterface) -> void:
	if _watched != null:
		for signal_name: StringName in [&"session_stopping", &"session_loss_pending", &"instance_exiting"]:
			if _watched.has_signal(signal_name) and _watched.is_connected(signal_name, _on_session_ending):
				_watched.disconnect(signal_name, _on_session_ending)
		if _watched.has_signal(&"pose_recentered") and _watched.is_connected(&"pose_recentered", _on_pose_recentred):
			_watched.disconnect(&"pose_recentered", _on_pose_recentred)
	_watched = interface
	if _watched != null:
		if _watched.has_signal(&"pose_recentered"):
			_watched.connect(&"pose_recentered", _on_pose_recentred)
		for signal_name: StringName in [&"session_stopping", &"session_loss_pending", &"instance_exiting"]:
			if _watched.has_signal(signal_name):
				_watched.connect(signal_name, _on_session_ending)


## The headset's own recentre moved the tracking space under the user: the app's Recentre puts them back in it (T-313).
func _on_pose_recentred() -> void:
	_rig.recentre.call_deferred()


func _on_session_ending() -> void:
	leave.call_deferred()


func _process(_delta: float) -> void:
	var reason := unavailable_reason()
	if reason != _reason:
		_reason = reason
		availability_changed.emit()
	if not _in_vr:
		return
	if not reason.is_empty():
		leave()
		return
	# A camera mode switch on the desktop makes its camera current: the headset's stays current while in VR.
	if not _rig.camera().current:
		_rig.camera().current = true


func _exit_tree() -> void:
	leave()
