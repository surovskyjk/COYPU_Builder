class_name PiDragTool
extends RefCounted
## The drag of one PI (T-174, ADR 0013 §6): the preview loop, the commit on release and the cancel. It computes no geometry:
## the ghost, the readouts and the feasibility come from `design.preview`, and the commit is one `design.edit`.
##
## The loop keeps at most one `design.preview` in flight. When its reply arrives, [method pump] sends the newest pointer
## state, and only when the pointer has moved since. Each preview carries a sequence number that rises. A reply older
## than the newest one drawn is dropped, and a `superseded` reply is ignored, as is any reply after the drag ended.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.
## [param on_reply] is a Callable `(seq, envelope) -> void`, called once for each reply that is drawn.

## The tangent the pointer's motion is constrained to: Shift takes the incoming one, Ctrl the outgoing one.
enum Constraint { NONE, INCOMING, OUTGOING }

const PREVIEW_STEP_M := 1.0
const SAME_POINT_M := 1e-9

var _request: Callable
var _on_reply: Callable
var _design_id := ""
var _index := -1
var _keep_chainage := true
var _active := false
var _start_e := 0.0
var _start_n := 0.0
var _offset := Vector2.ZERO
var _dirty := false
var _flights := 0
var _max_flights := 0
var _sent_seq := 0
var _drawn_seq := 0
var _previews_sent := 0
var _commits_sent := 0
var _replies := 0


func _init(request: Callable, on_reply: Callable) -> void:
	_request = request
	_on_reply = on_reply


## Starts a drag of the PI `index` of `design_id`, which stands at (`start_e`, `start_n`). The start is kept as two floats (64 bits):
## a design coordinate does not fit a [Vector2], whose 32 bits round a Křovák value to 6 cm. Replies of an earlier drag are dropped.
func begin(design_id: String, index: int, start_e: float, start_n: float, keep_chainage: bool) -> void:
	_design_id = design_id
	_index = index
	_start_e = start_e
	_start_n = start_n
	_offset = Vector2.ZERO
	_keep_chainage = keep_chainage
	_active = true
	_dirty = false
	_drawn_seq = _sent_seq


func is_active() -> bool:
	return _active


func index() -> int:
	return _index


## The pointer's motion since the drag began, as (E, N) metres, constrained to `direction` when a constraint applies.
## Marks the loop dirty only when the target moved.
func set_pointer(delta: Vector2, direction: Vector2) -> void:
	if not _active:
		return
	var next := constrain(delta, direction)
	if next.distance_to(_offset) > SAME_POINT_M:
		_offset = next
		_dirty = true


## The newest motion (E, N) in metres the pointer asks for, from where the PI stood when the drag began.
func offset() -> Vector2:
	return _offset


## The newest target's E the pointer asks for: the start plus the motion, in 64 bits.
func target_e() -> float:
	return _start_e + float(_offset.x)


## The newest target's N the pointer asks for.
func target_n() -> float:
	return _start_n + float(_offset.y)


## The projection of `delta` on the unit `direction`, or `delta` itself when there is no direction.
static func constrain(delta: Vector2, direction: Vector2) -> Vector2:
	if direction.length_squared() <= SAME_POINT_M:
		return delta
	var unit := direction.normalized()
	return unit * delta.dot(unit)


## Sends the newest pointer state when no preview is in flight and the pointer moved since the last one sent.
func pump() -> void:
	if not _active or _flights > 0 or not _dirty:
		return
	_send_preview()


## The most previews that were in flight at once. The loop keeps it at one.
func max_in_flight() -> int:
	return _max_flights


## Every preview reply the loop received, drawn or not: previews_sent() minus this is the number in flight.
func replies_received() -> int:
	return _replies


func previews_sent() -> int:
	return _previews_sent


func commits_sent() -> int:
	return _commits_sent


## Receives the reply of the preview `seq`. A reply is dropped when the drag has ended, when it is older than the newest one
## drawn, or when it is superseded. Otherwise it is drawn.
func receive_reply(seq: int, envelope: IpcEnvelope) -> void:
	_replies += 1
	if not _active or envelope == null or envelope.type != "res":
		return
	if bool(envelope.result.get("superseded", false)):
		return
	if seq < _drawn_seq:
		return
	_drawn_seq = seq
	_on_reply.call(seq, envelope)


## Coroutine. Ends the drag with one `design.edit` at the newest target, and returns its reply. Nothing is sent, and null is
## returned, when the pointer never moved. Preview replies still in flight are dropped from here on.
func release() -> IpcEnvelope:
	if not _active:
		return null
	_active = false
	_dirty = false
	if _offset.length() <= SAME_POINT_M:
		return null
	_commits_sent += 1
	var params := {
		"design_id": _design_id,
		"edit": {"kind": "move_pi", "index": _index, "e": target_e(), "n": target_n()},
		"keep_chainage": _keep_chainage,
	}
	return await _request.call("design.edit", params)


## Ends the drag without sending anything (Esc during a drag). Replies still in flight are dropped.
func cancel() -> void:
	_active = false
	_dirty = false


func _send_preview() -> void:
	_flights += 1
	_max_flights = maxi(_max_flights, _flights)
	_dirty = false
	# The backend keeps the newest sequence number per design, and the PI and VPI drags preview the same design: the number is
	# taken from the clock, so a preview of either drag outranks every earlier one of the other.
	_sent_seq = maxi(_sent_seq + 1, Time.get_ticks_usec())
	_previews_sent += 1
	var seq := _sent_seq
	var params := {
		"design_id": _design_id,
		"edit": {"kind": "move_pi", "index": _index, "e": target_e(), "n": target_n()},
		"seq": seq,
		"step_m": PREVIEW_STEP_M,
	}
	var envelope: IpcEnvelope = await _request.call("design.preview", params)
	_flights -= 1
	receive_reply(seq, envelope)
	pump()
