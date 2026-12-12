class_name VpiDragTool
extends RefCounted
## The drag of one VPI in the profile (T-175): T-174's preview loop for `move_vpi` and, with Alt, for `set_vertical_radius`. It
## computes no geometry: the ghost, the readouts and the feasibility come from `design.preview`, and the commit is one `design.edit`.
##
## The loop keeps at most one `design.preview` in flight. When its reply arrives, [method pump] sends the newest pointer state, and
## only when the pointer has moved since. Each preview carries a sequence number that rises. A reply older than the newest one drawn
## is dropped, and a `superseded` reply is ignored, as is any reply after the drag ended.
##
## The VPI's station and height stay 64-bit floats from [method begin] to the edit sent: a station of 18 km in a 32-bit float is
## good to 2 mm only, so nothing here passes through a [Vector2].
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.
## [param on_reply] is a Callable `(seq, envelope) -> void`, called once for each reply that is drawn.

## What the drag changes: the VPI's station and height, or its vertical curve's radius (Alt).
enum Kind { MOVE, RADIUS }

## The pointer's motion a key locks out: Shift keeps the station, Ctrl keeps the height.
enum Lock { NONE, STATION, HEIGHT }

const PREVIEW_STEP_M := 1.0
const SAME_VALUE := 1e-9

var _request: Callable
var _on_reply: Callable
var _design_id := ""
var _index := -1
var _kind := Kind.MOVE
var _active := false
var _start_station := 0.0
var _start_height := 0.0
var _start_radius := 0.0
var _d_station := 0.0
var _d_height := 0.0
var _radius := 0.0
var _sent_edit: Dictionary = {}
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


## Starts moving the VPI `index` of `design_id`, which stands at (`start_station`, `start_height`). Replies of an earlier drag are dropped.
func begin(design_id: String, index: int, start_station: float, start_height: float) -> void:
	_start(design_id, index, Kind.MOVE)
	_start_station = start_station
	_start_height = start_height
	_d_station = 0.0
	_d_height = 0.0


## Starts changing the radius of the VPI `index`'s vertical curve, which is `start_radius` now. The first preview, at the same
## radius, is sent at once: its readout gives the grades the pointer's distance is mapped through ([method radius_for_length]).
func begin_radius(design_id: String, index: int, start_radius: float) -> void:
	_start(design_id, index, Kind.RADIUS)
	_start_radius = start_radius
	_radius = start_radius
	_dirty = true


func _start(design_id: String, index: int, kind: Kind) -> void:
	_design_id = design_id
	_index = index
	_kind = kind
	_active = true
	_dirty = false
	_drawn_seq = _sent_seq


func is_active() -> bool:
	return _active


func index() -> int:
	return _index


func kind() -> Kind:
	return _kind


## The pointer's motion since the drag began, in metres of station and of height. A lock keeps one of them at zero. Marks the loop
## dirty only when the target moved.
func set_pointer(d_station: float, d_height: float, lock: Lock) -> void:
	if not _active or _kind != Kind.MOVE:
		return
	var next_station := 0.0 if lock == Lock.STATION else d_station
	var next_height := 0.0 if lock == Lock.HEIGHT else d_height
	if absf(next_station - _d_station) > SAME_VALUE or absf(next_height - _d_height) > SAME_VALUE:
		_d_station = next_station
		_d_height = next_height
		_dirty = true


## The radius an Alt drag asks for. Marks the loop dirty only when it changed.
func set_radius(radius: float) -> void:
	if not _active or _kind != Kind.RADIUS:
		return
	if absf(radius - _radius) > SAME_VALUE:
		_radius = radius
		_dirty = true


## The newest target station the pointer asks for: the start plus the motion, in 64 bits.
func target_station() -> float:
	return _start_station + _d_station


## The newest target height the pointer asks for.
func target_height() -> float:
	return _start_height + _d_height


func target_radius() -> float:
	return _radius


func start_radius() -> float:
	return _start_radius


## The radius that gives a vertical curve `length_m` long between the grades `grade_in` and `grade_out` of a preview's readout:
## L = R |Δg| for a circle and for the parabola alike. Returns 0 when the grades do not change (there is no curve to size).
static func radius_for_length(length_m: float, grade_in: float, grade_out: float) -> float:
	var change := absf(grade_out - grade_in)
	if change <= SAME_VALUE or length_m <= 0.0:
		return 0.0
	return length_m / change


## Sends the newest pointer state when no preview is in flight and the pointer moved since the last one sent.
func pump() -> void:
	if not _active or _flights > 0 or not _dirty:
		return
	_send_preview()


## The most previews that were in flight at once. The loop keeps it at one.
func max_in_flight() -> int:
	return _max_flights


## Every preview reply the loop received, drawn or not.
func replies_received() -> int:
	return _replies


func previews_sent() -> int:
	return _previews_sent


func commits_sent() -> int:
	return _commits_sent


## Receives the reply of the preview `seq`. A reply is dropped when the drag has ended, when it is older than the newest one drawn,
## or when it is superseded. Otherwise it is drawn.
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


## The edit the drag stands for now: `move_vpi` at the target, or `set_vertical_radius` at the radius asked for.
func edit() -> Dictionary:
	if _kind == Kind.RADIUS:
		return {"kind": "set_vertical_radius", "index": _index, "radius": _radius if _radius > 0.0 else null}
	return {"kind": "move_vpi", "index": _index, "station": target_station(), "height": target_height()}


## The edit of the newest preview sent. With one preview in flight, the reply being drawn is this edit's.
func sent_edit() -> Dictionary:
	return _sent_edit


## The VPI's height when the drag began.
func start_height() -> float:
	return _start_height


## Whether the pointer moved the target at all since the drag began.
func moved() -> bool:
	if _kind == Kind.RADIUS:
		return absf(_radius - _start_radius) > SAME_VALUE
	return absf(_d_station) > SAME_VALUE or absf(_d_height) > SAME_VALUE


## Coroutine. Ends the drag with one `design.edit` at the newest target, and returns its reply. Nothing is sent, and null is returned,
## when the target never moved. Preview replies still in flight are dropped from here on.
func release() -> IpcEnvelope:
	if not _active:
		return null
	_active = false
	_dirty = false
	if not moved():
		return null
	_commits_sent += 1
	return await _request.call("design.edit", {"design_id": _design_id, "edit": edit()})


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
	var params := {"design_id": _design_id, "edit": edit(), "seq": seq, "step_m": PREVIEW_STEP_M}
	_sent_edit = params["edit"]
	var envelope: IpcEnvelope = await _request.call("design.preview", params)
	_flights -= 1
	receive_reply(seq, envelope)
	pump()
