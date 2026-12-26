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
##
## T-313: a leave the runtime caused, with the headset taken off or asleep, is a pause ([method is_suspended]): the place, the mode and what
## was measured are kept, and the next [method enter] goes back there. A leave the user chose keeps nothing. While the headset is not worn
## but its session goes on, the train stands. In VR the 3D view renders whatever page the desktop shows, and with the window minimised.

signal entered()
signal left()
## What a suspended VR had kept is given up: the user stopped waiting for the headset.
signal forgotten()
## Whether VR can be entered changed; the ribbon group follows it.
signal availability_changed()
## The VR runtime has ended for good, in VR or on the desktop, once (T-326). VR is left already. The runtime ends this process within a few
## seconds, and the engine lets go of the runtime only with the process, so [XrDesktop] hands the project over to a new one.
signal runtime_quit()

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
## A desktop camera whose standing place would be higher above the ground than this starts VR on the ground instead ([method starting_place]).
const MID_AIR_M := 3.0
## The track this near the place looked at, in plan, is what the user looked at; nearer than the second, it is what one stands on.
const TRACK_NEAR_M := 50.0
const ON_TRACK_M := 3.0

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
var _suspended := false
var _kept := {}  # where a suspended VR goes on: [method XrRig.keep_place]
var _view: Control
var _worn := false
var _reason := ""
var _watched: XRInterface
var _heard: XRInterface  # the interface whose end is listened for, in VR and on the desktop
var _has_quit := false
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
	_view = view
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


## Whether the headset is worn: OpenXR's session is focused, which is also when it gives the controllers' buttons. The mock says so itself,
## and an interface that cannot say counts as worn.
static func session_focused(interface: XRInterface) -> bool:
	if interface == null:
		return false
	if interface.has_method(&"is_session_focused"):
		return bool(interface.call(&"is_session_focused"))
	if interface is OpenXRInterface:
		return (interface as OpenXRInterface).get_session_state() == OpenXRInterface.SESSION_STATE_FOCUSED
	return true


## Whether the runtime has given the session up for good: it is being lost, or the runtime has quit. Only a new start of the app gets VR
## back then.
static func session_lost(interface: XRInterface) -> bool:
	if interface == null:
		return false
	if interface.has_method(&"is_session_lost"):
		return bool(interface.call(&"is_session_lost"))
	if interface is OpenXRInterface:
		return (interface as OpenXRInterface).get_session_state() in [
			OpenXRInterface.SESSION_STATE_LOSS_PENDING, OpenXRInterface.SESSION_STATE_EXITING,
		]
	return false


## Whether the runtime ended VR, and the next [method enter] goes on where the user was.
func is_suspended() -> bool:
	return _suspended


## Gives up what a suspended VR kept: the next [method enter] begins at the desktop camera again.
func forget() -> void:
	if not _suspended:
		return
	_suspended = false
	_kept = {}
	_rig.drop_place()
	forgotten.emit()


## Where VR begins for a desktop camera at `eye`, which looks at `focus` (both float64 and base-relative): the floor under the user's feet.
## It is [constant EYE_HEIGHT_M] below the camera, so that a standing head is where the camera was. A camera high above the ground would
## leave the user in mid-air, so where the ground lies more than [constant MID_AIR_M] below that floor the user stands on it: at the place
## the camera looked at, beside the track there, or else under the camera. Where no ground is known, the nearest point of the track stands in.
func starting_place(eye: PackedFloat64Array, focus: PackedFloat64Array) -> PackedFloat64Array:
	var beneath := Origin.offset64(eye, Vector3.DOWN, EYE_HEIGHT_M)
	var line := _rig.table()
	var under := _footing(eye, eye[1], line)
	if not under.is_empty() and beneath[1] - under[1] <= MID_AIR_M:
		return beneath
	var track := nearest_on(line, focus) if line != null else PackedFloat64Array()
	var aside := _aside(track, focus)
	for spot: PackedFloat64Array in [_footing(focus, eye[1], line), track if aside <= TRACK_NEAR_M else PackedFloat64Array(), under, track]:
		if not spot.is_empty():
			return _beside_track(spot, eye, line) if not under.is_empty() or beneath[1] - spot[1] > MID_AIR_M else beneath
	return beneath


## `spot`, or for a spot on the track of `line` the ground beside it, on the side `eye` is on: a train may stand on the track, and its body
## would be around the user. Where the ground beside lies much lower or higher, as along a bank, the spot stays.
func _beside_track(spot: PackedFloat64Array, eye: PackedFloat64Array, line: AlignmentTable) -> PackedFloat64Array:
	var track := nearest_on(line, spot) if line != null else PackedFloat64Array()
	if _aside(track, spot) > ON_TRACK_M:
		return spot
	var right := _forward_on(line, spot).cross(Vector3.UP)
	var outward := 1.0 if (eye[0] - track[0]) * right.x + (eye[2] - track[2]) * right.z >= 0.0 else -1.0
	for side in XrWalkMode.SIDES_M:
		var beside := Origin.offset64(track, right, side * outward)
		var hit := XrWalkMode.hit_below(_rig, beside)
		if TeleportArc.is_valid(hit):
			beside[1] = Origin.render_to_base(hit["position"])[1]
			if absf(beside[1] - track[1]) <= XrWalkMode.SIDE_HEIGHT_M:
				return beside
	return spot


## What one stands on at the point `at`, looked for from the height `from_y` too, or empty where nothing is known: the ground, or on the
## track of `line` (which may be null) the track. On an embankment or a bridge the track is above the ground, and the ground is all the
## pointing knows before VR begins.
func _footing(at: PackedFloat64Array, from_y: float, line: AlignmentTable) -> PackedFloat64Array:
	var hit := XrWalkMode.hit_below(_rig, PackedFloat64Array([at[0], maxf(at[1], from_y), at[2]]))
	var y := Origin.render_to_base(hit["position"])[1] if not hit.is_empty() else -INF
	var track := nearest_on(line, at) if line != null else PackedFloat64Array()
	if _aside(track, at) <= ON_TRACK_M:
		y = maxf(y, track[1])
	return PackedFloat64Array([at[0], y, at[2]]) if y > -INF else PackedFloat64Array()


## How far `at` is from `point` in plan, or INF from an empty point.
static func _aside(point: PackedFloat64Array, at: PackedFloat64Array) -> float:
	return Vector2(point[0] - at[0], point[2] - at[2]).length() if not point.is_empty() else INF


## The point of the line `table` nearest to `at` in plan (float64, base-relative), or empty for a line without rows.
static func nearest_on(table: AlignmentTable, at: PackedFloat64Array) -> PackedFloat64Array:
	var found := _nearest_row(table, at)
	if found.x < 1.0:
		return PackedFloat64Array()
	var a := table.positions()[int(found.x) - 1]
	var b := table.positions()[int(found.x)]
	return PackedFloat64Array([lerpf(a.x, b.x, found.y), lerpf(a.y, b.y, found.y), lerpf(a.z, b.z, found.y)])


## The direction in plan of the line `table` at its point nearest to `at`, along increasing stations.
static func _forward_on(table: AlignmentTable, at: PackedFloat64Array) -> Vector3:
	var index := int(_nearest_row(table, at).x)
	if index < 1:
		return Vector3.FORWARD
	var along := table.positions()[index] - table.positions()[index - 1]
	return Vector3(along.x, 0.0, along.z).normalized()


## The row that ends the stretch of `table` nearest to `at` in plan, and how far along that stretch (0 to 1); (0, 0) without a stretch.
static func _nearest_row(table: AlignmentTable, at: PackedFloat64Array) -> Vector2:
	var points := table.positions()
	var best := Vector2.ZERO
	var best_sq := INF
	for index in range(1, mini(table.stations().size(), points.size())):
		var a := points[index - 1]
		var b := points[index]
		var along := Vector2(b.x - a.x, b.z - a.z)
		var to_at := Vector2(at[0] - a.x, at[2] - a.z)
		var t := clampf(to_at.dot(along) / along.length_squared(), 0.0, 1.0) if along.length_squared() > 0.0 else 0.0
		var off := (to_at - along * t).length_squared()
		if off < best_sq:
			best_sq = off
			best = Vector2(index, t)
	return best


## Switches the 3D view to the headset (contract 2). Returns false, and changes nothing, when VR is not available or already entered. After
## a leave the runtime caused, VR goes on where it was.
func enter() -> bool:
	if _in_vr or not available():
		return false
	if not _kept.is_empty() and int(_kept["epoch"]) != Session.project_epoch():
		forget()  # another project: the place means nothing there
	var desktop := _cameras.active_camera()
	_stored = {
		"look": Session.view().look(),
		"mode": _cameras.mode(),
		"camera": desktop,
		"camera_current": desktop.current,
		"follow": _cameras.follow_enabled,
		"use_xr": _viewport.use_xr,
		"update_mode": _viewport.render_target_update_mode,
		"size": _viewport.size,
		"view_count": _viewport.view_count,
		"canvas_cull_mask": _viewport.canvas_cull_mask,
		"vsync": DisplayServer.window_get_vsync_mode(),
		"origin_current": _rig.current,
	}
	_cameras.follow_enabled = false
	if _kept.is_empty():
		_rig.place_at(starting_place(Origin.render_to_base(desktop.global_position), _cameras.focus_point64()), yaw_of(desktop.global_basis))
		_rig.set_desktop_focus(_cameras.focus_point64())
	else:
		_rig.place_at(_kept["spot"], float(_kept["yaw"]))
		_rig.set_desktop_focus(_kept["spot"])
	_rig.apply_settings()
	_rig.current = true
	_rig.camera().current = true
	ViewLook.apply_camera_overlays(_rig.camera())
	_rig.active = true
	_rig.visible = true
	_worn = session_focused(xr_interface())
	_rig.worn = _worn
	_rig.begin(xr_interface(), welcome_on_enter, _kept)
	_suspended = false
	_kept = {}
	_collision.active = true
	_cameras.lod_viewpoint = _rig.head_render
	_viewport.use_xr = true
	# The desktop's names, readouts and marks are laid on its picture, not in the scene: in the headset they would hang before the eyes.
	_viewport.canvas_cull_mask = 0
	_keep_rendering(true)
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


## Returns the 3D view to the desktop (contract 2): each step of [method enter] in reverse. It is the user's leave: nothing is kept.
func leave() -> void:
	_leave(false)


## [method leave], and with `suspend` what the runtime's end of the session needs besides: the train stands, and the place, the mode and the
## measurement stay for the next [method enter].
func _leave(suspend: bool) -> void:
	if not _in_vr:
		return
	_in_vr = false
	_suspended = suspend
	_kept = _rig.keep_place() if suspend else {}
	if suspend:
		_rig.pause_train()
	if _mirror != null:
		_mirror.show_mirror(false)
	_watch(null)
	Session.view().set_look(_stored["look"])
	_viewport.use_xr = bool(_stored["use_xr"])
	_viewport.canvas_cull_mask = int(_stored["canvas_cull_mask"])
	_restore_size()
	_keep_rendering(false)
	_rig.set_mode(XrRig.Mode.NONE)
	if not suspend:
		_rig.drop_place()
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


## The 3D view has the size of its box on the desktop again, and one picture. The engine gives a viewport the headset's size and two views
## while it draws for it, and leaves both there. The container sets the size only when it changes itself: until then the picture was squeezed
## and a click met another place, and from then on it was drawn no more, as two views do not fit the desktop's one (T-325).
func _restore_size() -> void:
	var box := _viewport.get_parent() as SubViewportContainer
	var fits := box != null and box.stretch
	if fits:
		box.stretch = false  # it keeps both from being set
	_viewport.view_count = int(_stored["view_count"])
	if fits:
		box.stretch = true
	else:
		_viewport.size = _stored["size"]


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
		for signal_name: StringName in [&"session_stopping", &"session_loss_pending"]:
			if _watched.has_signal(signal_name) and _watched.is_connected(signal_name, _on_session_ending):
				_watched.disconnect(signal_name, _on_session_ending)
		if _watched.has_signal(&"pose_recentered") and _watched.is_connected(&"pose_recentered", _on_pose_recentred):
			_watched.disconnect(&"pose_recentered", _on_pose_recentred)
	_watched = interface
	if _watched != null:
		if _watched.has_signal(&"pose_recentered"):
			_watched.connect(&"pose_recentered", _on_pose_recentred)
		for signal_name: StringName in [&"session_stopping", &"session_loss_pending"]:
			if _watched.has_signal(signal_name):
				_watched.connect(signal_name, _on_session_ending)


## The headset's own recentre moved the tracking space under the user: the app's Recentre puts them back in it (T-313).
func _on_pose_recentred() -> void:
	_rig.recentre.call_deferred()


func _on_session_ending() -> void:
	_leave.call_deferred(true)


## In VR the 3D view renders even while the desktop shows another page in its place (T-221 A), which switches the rendering off, or while
## the window is minimised: the headset is one more output of the app. Out of VR the page shown decides again.
func _keep_rendering(on: bool) -> void:
	if on:
		_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
		DisplayServer.register_additional_output(self)
		_set_vsync(DisplayServer.VSYNC_DISABLED)
		return
	DisplayServer.unregister_additional_output(self)
	_set_vsync(_stored["vsync"])
	if _view != null and is_instance_valid(_view):
		_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if _view.visible else SubViewport.UPDATE_DISABLED
	else:
		_viewport.render_target_update_mode = _stored["update_mode"]


## The window's vsync. In the headset the runtime paces the frames, and a window that waits for its own monitor would hold them back.
static func _set_vsync(mode: int) -> void:
	if xr_interface() is OpenXRInterface and DisplayServer.get_name() != "headless":
		DisplayServer.window_set_vsync_mode(mode as DisplayServer.VSyncMode)


## Listens for the end of the runtime of `interface` for as long as the app runs in VR mode: the runtime ends the app some seconds later,
## whether or not the user is in VR then (T-326).
func _hear_end_of(interface: XRInterface) -> void:
	if interface == _heard:
		return
	if _heard != null and _heard.has_signal(&"instance_exiting") and _heard.is_connected(&"instance_exiting", _on_runtime_ending):
		_heard.disconnect(&"instance_exiting", _on_runtime_ending)
	_heard = interface
	if _heard != null and _heard.has_signal(&"instance_exiting"):
		_heard.connect(&"instance_exiting", _on_runtime_ending)


func _on_runtime_ending() -> void:
	if _has_quit:
		return
	_has_quit = true
	_end_with_runtime.call_deferred()


func _end_with_runtime() -> void:
	_leave(false)
	forget()
	runtime_quit.emit()


## Whether the runtime has ended for good. This process gets no VR any more, and should not stay ([signal runtime_quit]).
func has_quit() -> bool:
	return _has_quit


func _process(_delta: float) -> void:
	_hear_end_of(xr_interface())
	var reason := unavailable_reason()
	if reason != _reason:
		_reason = reason
		availability_changed.emit()
	if not _in_vr:
		return
	if not reason.is_empty():
		_leave(true)
		return
	var worn := session_focused(xr_interface())
	if _worn and not worn:
		_rig.pause_train()
	_worn = worn
	_rig.worn = worn
	if _mirror != null:
		_mirror.set_caption(_rig.tour().headline())
	if _viewport.render_target_update_mode != SubViewport.UPDATE_ALWAYS:
		_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	# A camera mode switch on the desktop makes its camera current: the headset's stays current while in VR.
	if not _rig.camera().current:
		_rig.camera().current = true


func _exit_tree() -> void:
	_hear_end_of(null)
	leave()
