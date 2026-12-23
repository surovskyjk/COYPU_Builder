class_name StreamingClock
extends RefCounted
## The main-thread time the streaming layers spend per frame (T-240, ADR 0026 §5: building and attaching new tiles takes at most 2 ms
## of the main thread per frame). The layers that stream around the viewpoint charge what their frame's work took: the terrain and the
## context fields their `_process`, the track builds their chunks (the budget they share, [method TrackCorridor.charge_frame_budget])
## and VR's pointing collision its upkeep. [FrameTimingMonitor] reads the frame before's total at the start of each frame.
##
## Charges are kept per process frame ([method Engine.get_process_frames]): a frame in which nothing was charged reads 0.
##
## The layers also count what they attach ([method count], T-296), so the log of the longest frames can name what a frame did.

static var _frame := -1
static var _usec := 0
static var _last_usec := 0
static var _counts := {}


## Charges `usec` microseconds of streaming work to the current frame.
static func charge(usec: int) -> void:
	_roll()
	_usec += maxi(usec, 0)


## The streaming time charged in the frame before the current one, in microseconds.
static func last_frame_usec() -> int:
	_roll()
	return _last_usec


## The streaming time charged so far in the current frame, in microseconds.
static func frame_usec() -> int:
	_roll()
	return _usec


## Counts `amount` things of `kind` (a terrain tile, a track chunk) put into the scene on the main thread.
static func count(kind: StringName, amount: int = 1) -> void:
	_counts[kind] = int(_counts.get(kind, 0)) + amount


## Everything counted since the app started, by kind. A reader keeps its own copy and takes differences.
static func counts() -> Dictionary:
	return _counts


static func _roll() -> void:
	var frame := Engine.get_process_frames()
	if frame == _frame:
		return
	_last_usec = _usec if frame == _frame + 1 else 0
	_usec = 0
	_frame = frame
