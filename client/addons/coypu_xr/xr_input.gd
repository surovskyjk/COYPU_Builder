class_name XrInput
extends RefCounted
## The controller inputs the XR rig reads (T-237, contract 4), by the names of the engine's default OpenXR action map, so they are the
## same under OpenXR and under [MockXRInterface]: both publish the hands as [XRControllerTracker]s named `left_hand` and `right_hand`.
## The poses are `aim` and `grip`; the buttons `trigger_click`, `grip_click`, `ax_button`, `by_button` and `menu_button`; the thumbstick
## is the two-axis `primary`; the analog inputs are `trigger` and `grip`.
##
## Which hand does what (T-313): [member pointing] has the ray and [member holding] the panel. They are the right and the left hand, and
## swap for a left-handed user ([method set_left_handed]). Whoever reads an input asks for the role, never for a side.
##
## [method update] is called once per frame, before anything reads: it keeps each button's state of the frame before, so
## [method just_pressed] is true on the one frame a button goes down, however long it is held.

const LEFT := &"left"
const RIGHT := &"right"
const SIDES: Array[StringName] = [LEFT, RIGHT]
const TRACKERS := {LEFT: &"left_hand", RIGHT: &"right_hand"}
const POSES: Array[StringName] = [&"aim", &"grip"]
const BUTTONS: Array[StringName] = [&"trigger_click", &"grip_click", &"ax_button", &"by_button", &"menu_button"]
const STICK := &"primary"
const FLOATS: Array[StringName] = [&"trigger", &"grip"]

## The hand with the ray, and the hand with the panel.
var pointing := RIGHT
var holding := LEFT

## side -> {button name -> pressed}, as read by the last [method update], and as read by the one before it.
var _now := {}
var _before := {}


func _init() -> void:
	for side in SIDES:
		_now[side] = {}
		_before[side] = {}


## Reads every button of both hands, keeping the previous frame's state for the edges.
func update() -> void:
	for side in SIDES:
		_before[side] = _now[side]
		var state := {}
		for name in BUTTONS:
			state[name] = _read_bool(side, name)
		_now[side] = state


func set_left_handed(on: bool) -> void:
	pointing = LEFT if on else RIGHT
	holding = RIGHT if on else LEFT


## Whether the hand `side` is tracked now: the runtime gives its `grip` pose. A controller asleep, or out of sight for long, is not.
static func tracked(side: StringName) -> bool:
	var tracker := tracker_of(side)
	if tracker == null:
		return false
	var grip := tracker.get_pose(&"grip")
	return grip != null and grip.has_tracking_data


## Whether the hand `side` has had a pose since VR began: its last one still stands for it while it is not tracked.
static func has_pose(side: StringName) -> bool:
	var tracker := tracker_of(side)
	return tracker != null and tracker.has_pose(&"grip")


## Whether the button `name` of the hand `side` is held, as the last update read it.
func pressed(side: StringName, name: StringName) -> bool:
	return bool((_now.get(side, {}) as Dictionary).get(name, false))


## Whether the button went down between the last two updates: true once per press.
func just_pressed(side: StringName, name: StringName) -> bool:
	return pressed(side, name) and not bool((_before.get(side, {}) as Dictionary).get(name, false))


## The thumbstick of the hand `side`, x to the right and y forward, each in -1..1.
func axis(side: StringName) -> Vector2:
	var value: Variant = _input(side, STICK)
	return value if value is Vector2 else Vector2.ZERO


## The analog input `name` (`trigger` or `grip`) of the hand `side`, in 0..1.
func value(side: StringName, name: StringName) -> float:
	var read: Variant = _input(side, name)
	if read is float or read is int:
		return float(read)
	return 0.0


## The pose `name` (`aim` or `grip`) of the hand `side`, in the tracking space (relative to the XR origin). Identity when the hand
## is not tracked.
func pose(side: StringName, name: StringName) -> Transform3D:
	var tracker := tracker_of(side)
	if tracker == null or not tracker.has_pose(name):
		return Transform3D.IDENTITY
	return tracker.get_pose(name).transform


## The tracker of the hand `side`, or null while none is published.
static func tracker_of(side: StringName) -> XRPositionalTracker:
	return XRServer.get_tracker(TRACKERS.get(side, &"")) as XRPositionalTracker


func _input(side: StringName, name: StringName) -> Variant:
	var tracker := tracker_of(side)
	if tracker == null:
		return null
	return tracker.get_input(name)


func _read_bool(side: StringName, name: StringName) -> bool:
	var read: Variant = _input(side, name)
	if read is bool:
		return read
	if read is float or read is int:
		return float(read) > 0.5
	return false
