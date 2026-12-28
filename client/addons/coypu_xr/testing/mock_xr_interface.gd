class_name MockXRInterface
extends XRInterfaceExtension
## A scripted XR interface for development without a headset (T-237, ADR 0026 §7). It reports two views, a per-eye size and an eye
## distance that a test may set, and a symmetric field of view of 104° × 96° per eye. The head and the two controllers are trackers
## registered with [XRServer] under the names OpenXR uses (`head`, `left_hand`, `right_hand`), so [XRCamera3D], [XRController3D]
## and [XrInput] read them exactly as they read a headset's.
##
## It is registered only by the tests and by `--xr-mock` ([method register]); the app never registers it otherwise. A GDScript
## interface left registered when the engine quits crashes it, so whoever registers it calls [method unregister] before the process
## ends (the tests in `after_test`, the app when its main scene leaves the tree).
##
## The session is scripted too: [method start_session] and [method end_session] stand for the runtime's session beginning and
## stopping, and emit the same signal names as the OpenXR interface, so [XrSession] listens to both alike.

## The session began (the headset is ready to show frames).
signal session_begun()
## The session is stopping: the runtime asks the app to leave VR.
signal session_stopping()
## The headset is worn and gives input, or its session goes on without it.
signal session_focussed()
signal session_visible()
## The runtime gives the session up for good.
signal session_loss_pending()
## The runtime itself ends: it wants the app gone, and ends it if it is not.
signal instance_exiting()
## The runtime moved its reference space.
signal pose_recentered()

const NAME := &"Mock"
const DEFAULT_EYE_SIZE := Vector2i(2064, 2208)
const DEFAULT_IPD_M := 0.063
## The field of view of each eye, symmetric about its axis (contract 7).
const FOV_H_DEG := 104.0
const FOV_V_DEG := 96.0
## The refresh rate the mock reports, as a headset would.
const REFRESH_HZ := 90.0
## The rates the mock lists, as OpenXR's `get_available_display_refresh_rates` does (T-240).
const AVAILABLE_RATES_HZ: Array[float] = [72.0, 80.0, 90.0, 120.0]
## Where the head starts: standing, at the tracking origin, looking along -Z.
const DEFAULT_HEAD := Transform3D(Basis(), Vector3(0.0, 1.6, 0.0))
const HEAD_TRACKER := &"head"
const LEFT := &"left"
const RIGHT := &"right"
const HAND_TRACKERS := {LEFT: &"left_hand", RIGHT: &"right_hand"}

## The per-eye render size, in pixels.
var eye_size := DEFAULT_EYE_SIZE
## The distance between the eyes, in metres.
var ipd_m := DEFAULT_IPD_M
## The refresh rate the mock runs at, and the rates it lists (T-240): a test sets them as a runtime would offer them. An empty list
## stands for a runtime that cannot be asked.
var refresh_hz := REFRESH_HZ
var available_rates_hz: Array[float] = AVAILABLE_RATES_HZ.duplicate()

var _initialised := false
var _pulses: Array[Dictionary] = []
var _session_running := false
var _focused := true
var _lost := false
var _head := DEFAULT_HEAD
var _head_tracker: XRPositionalTracker
var _hands := {}
var _vrs: XRVRS


## The interface registered with [XRServer], or null. At most one mock is registered at a time.
static func registered() -> MockXRInterface:
	return XRServer.find_interface(String(NAME)) as MockXRInterface


## Registers a mock, initialises it and makes it the primary interface. `session` starts its session too. A mock already registered is
## returned as it is.
static func register(session: bool = false) -> MockXRInterface:
	var mock := registered()
	if mock == null:
		mock = MockXRInterface.new()
		XRServer.add_interface(mock)
		mock.initialize()
	XRServer.primary_interface = mock
	if session:
		mock.start_session()
	return mock


## Ends the session, removes the trackers and the interface. Nothing is left in [XRServer].
static func unregister() -> void:
	var mock := registered()
	if mock == null:
		return
	if XRServer.primary_interface == mock:
		XRServer.primary_interface = null
	mock.end_session()
	mock.uninitialize()
	XRServer.remove_interface(mock)


func _get_name() -> StringName:
	return NAME


func _get_capabilities() -> int:
	return XRInterface.XR_STEREO | XRInterface.XR_VR


func _is_initialized() -> bool:
	return _initialised


func _initialize() -> bool:
	if _initialised:
		return true
	_head_tracker = XRPositionalTracker.new()
	_head_tracker.name = HEAD_TRACKER
	_head_tracker.type = XRServer.TRACKER_HEAD
	XRServer.add_tracker(_head_tracker)
	for side: StringName in HAND_TRACKERS:
		var tracker := XRControllerTracker.new()
		tracker.name = HAND_TRACKERS[side]
		tracker.type = XRServer.TRACKER_CONTROLLER
		tracker.hand = XRPositionalTracker.TRACKER_HAND_LEFT if side == LEFT else XRPositionalTracker.TRACKER_HAND_RIGHT
		XRServer.add_tracker(tracker)
		_hands[side] = tracker
	_initialised = true
	set_head(_head)
	return true


func _uninitialize() -> void:
	if not _initialised:
		return
	XRServer.remove_tracker(_head_tracker)
	for side: StringName in _hands:
		XRServer.remove_tracker(_hands[side])
	_hands.clear()
	_head_tracker = null
	if _vrs != null:
		_vrs.free()
		_vrs = null
	_initialised = false


func _get_tracking_status() -> XRInterface.TrackingStatus:
	return XRInterface.XR_NORMAL_TRACKING if _session_running else XRInterface.XR_NOT_TRACKING


func _get_render_target_size() -> Vector2:
	return Vector2(eye_size)


func _get_view_count() -> int:
	return 2


func _get_camera_transform() -> Transform3D:
	return XRServer.get_reference_frame() * _head


## The eye `view` (0 left, 1 right) in the world: the origin's transform, the head, then half the eye distance to the side.
func _get_transform_for_view(view: int, origin_transform: Transform3D) -> Transform3D:
	var eye := Transform3D(Basis(), Vector3(-ipd_m * 0.5 if view == 0 else ipd_m * 0.5, 0.0, 0.0))
	return origin_transform * XRServer.get_reference_frame() * _head * eye


## A symmetric frustum of [constant FOV_H_DEG] × [constant FOV_V_DEG], as 16 numbers, column by column.
func _get_projection_for_view(_view: int, _aspect: float, near: float, far: float) -> PackedFloat64Array:
	var half_w := near * tan(deg_to_rad(FOV_H_DEG * 0.5))
	var half_h := near * tan(deg_to_rad(FOV_V_DEG * 0.5))
	var projection := Projection.create_frustum(-half_w, half_w, -half_h, half_h, near, far)
	var values := PackedFloat64Array()
	for column in 4:
		for row in 4:
			values.append(projection[column][row])
	return values


## The shading-rate image of fixed foveation (T-237): the engine's helper makes it, centred in each eye. A viewport whose VRS mode is
## `VRS_XR` needs it, or it draws nothing.
func _get_vrs_texture() -> RID:
	if _vrs == null:
		_vrs = XRVRS.new()
	return _vrs.make_vrs_texture(Vector2(eye_size), PackedVector2Array([Vector2.ZERO, Vector2.ZERO]))


func _pre_draw_viewport(_render_target: RID) -> bool:
	return true


func _post_draw_viewport(_render_target: RID, _screen_rect: Rect2) -> void:
	pass


func _get_suggested_tracker_names() -> PackedStringArray:
	return PackedStringArray([String(HEAD_TRACKER), String(HAND_TRACKERS[LEFT]), String(HAND_TRACKERS[RIGHT])])


func _get_suggested_pose_names(_tracker_name: StringName) -> PackedStringArray:
	return PackedStringArray(["default", "aim", "grip"])


## The refresh rate a headset would report (the frame-timing log records it).
func get_display_refresh_rate() -> float:
	return refresh_hz


## The rates the runtime lists, as OpenXR's interface gives them (an [Array] of floats).
func get_available_display_refresh_rates() -> Array:
	return available_rates_hz.duplicate()


## Asks for a rate, as OpenXR's interface does: a listed rate is taken, any other is refused and the rate stays.
func set_display_refresh_rate(hz: float) -> void:
	for rate in available_rates_hz:
		if is_equal_approx(rate, hz):
			refresh_hz = rate
			return


## Whether the scripted session is running.
func is_session_running() -> bool:
	return _session_running


func start_session() -> void:
	if _session_running or _lost:
		return
	_session_running = true
	session_begun.emit()


func end_session() -> void:
	if not _session_running:
		return
	_session_running = false
	session_stopping.emit()


## Whether the headset is worn (OpenXR's focused state). A session starts focused unless [method set_focused] said otherwise.
func is_session_focused() -> bool:
	return _session_running and _focused


## Puts the headset on or off while its session goes on, as a headset laid on the desk does.
func set_focused(on: bool) -> void:
	if on == _focused:
		return
	_focused = on
	if on:
		session_focussed.emit()
	else:
		session_visible.emit()


## Whether the runtime has given the session up (OpenXR's loss-pending and exiting states).
func is_session_lost() -> bool:
	return _lost


## The cable came out, or the runtime quit: the session is over and does not come back.
func lose_session() -> void:
	_lost = true
	_session_running = false
	session_loss_pending.emit()


## The user closed the VR software: the session stops, then the runtime says that it is over, as OpenXR's does.
func quit_runtime() -> void:
	end_session()
	_lost = true
	instance_exiting.emit()


## The head's pose in the tracking space (relative to the XR origin).
func head() -> Transform3D:
	return _head


func set_head(t: Transform3D) -> void:
	_head = t
	if _head_tracker != null:
		_head_tracker.set_pose(&"default", t, Vector3.ZERO, Vector3.ZERO, XRPose.XR_TRACKING_CONFIDENCE_HIGH)


## Sets the `aim` and `grip` poses of the hand `side` (`left` or `right`), in the tracking space.
func set_hand(side: StringName, aim: Transform3D, grip: Transform3D) -> void:
	var tracker := _tracker(side)
	if tracker == null:
		return
	tracker.set_pose(&"default", grip, Vector3.ZERO, Vector3.ZERO, XRPose.XR_TRACKING_CONFIDENCE_HIGH)
	tracker.set_pose(&"aim", aim, Vector3.ZERO, Vector3.ZERO, XRPose.XR_TRACKING_CONFIDENCE_HIGH)
	tracker.set_pose(&"grip", grip, Vector3.ZERO, Vector3.ZERO, XRPose.XR_TRACKING_CONFIDENCE_HIGH)


## The hand `side` is no longer tracked, as when its controller sleeps: its poses stay the last ones, without tracking data.
func lose_hand(side: StringName) -> void:
	var tracker := _tracker(side)
	if tracker != null:
		for pose: StringName in [&"default", &"aim", &"grip"]:
			tracker.invalidate_pose(pose)


## The vibrations asked for since the last [method take_pulses], each `{action, tracker, amplitude, duration_s}`.
func take_pulses() -> Array[Dictionary]:
	var taken := _pulses
	_pulses = []
	return taken


func _trigger_haptic_pulse(action_name: String, tracker_name: StringName, _frequency: float, amplitude: float, duration_sec: float,
		_delay_sec: float) -> void:
	_pulses.append({"action": action_name, "tracker": tracker_name, "amplitude": amplitude, "duration_s": duration_sec})


## The user asked the runtime to recentre, as holding a headset's own button does (OpenXR's signal of the same name).
func recentre_pose() -> void:
	pose_recentered.emit()


## Presses or releases the button `name` of the hand `side`.
func set_button(side: StringName, name: StringName, pressed: bool) -> void:
	var tracker := _tracker(side)
	if tracker != null:
		tracker.set_input(name, pressed)


## Sets the two-axis input `name` (the thumbstick, `primary`) of the hand `side`.
func set_axis(side: StringName, name: StringName, value: Vector2) -> void:
	var tracker := _tracker(side)
	if tracker != null:
		tracker.set_input(name, value)


## Sets the analog input `name` (`trigger`, `grip`) of the hand `side`.
func set_float(side: StringName, name: StringName, value: float) -> void:
	var tracker := _tracker(side)
	if tracker != null:
		tracker.set_input(name, value)


func _tracker(side: StringName) -> XRControllerTracker:
	return _hands.get(side)
