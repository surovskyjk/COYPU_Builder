class_name PlacementPreviewLoop
extends RefCounted
## The preview loop of the placement tools and the gizmo (T-193, contract items 1 to 3): the newest request a tool asks for is sent
## as `object.preview` or `generator.preview`, with at most one in flight. When a reply arrives, [method pump] sends the newest
## params, and only when they changed since. Each preview carries a sequence number that rises; a reply older than the newest one
## drawn is dropped, a `superseded` reply is ignored, and so is every reply after [method stop]. The backend coalesces too: a preview
## a newer one superseded is answered `superseded` without work.
##
## The sequence numbers rise across every loop of the client: the backend coalesces the previews of a connection by the newest number
## it has seen, so a tool started after another must not count from 1 again. Each is `max(previous + 1, Time.get_ticks_usec())`,
## T-175's rule (T-198), so a client started again after another still counts above it.
##
## [param request] is `(method, params) -> IpcEnvelope` (a coroutine); [param on_reply] is `(seq, envelope) -> void`, called once for
## each reply drawn, a refusal included, so the tool can show its sentence.

static var _last_seq := 0

var _request: Callable
var _method := ""
var _on_reply: Callable
var _params := {}
var _active := false
var _dirty := false
var _flights := 0
var _max_flights := 0
var _sent_seq := 0
var _drawn_seq := 0
var _previews_sent := 0
var _replies := 0


func _init(request: Callable, method: String, on_reply: Callable) -> void:
	_request = request
	_method = method
	_on_reply = on_reply


func set_request(request: Callable) -> void:
	_request = request


func method() -> String:
	return _method


## Starts drawing replies. Replies of an earlier run are dropped.
func begin() -> void:
	_active = true
	_dirty = false
	_params = {}
	_drawn_seq = _sent_seq


func is_active() -> bool:
	return _active


## The newest params a preview should carry (without `seq`). Marks the loop dirty only when they changed.
func set_params(params: Dictionary) -> void:
	if not _active or params == _params:
		return
	_params = params.duplicate(true)
	_dirty = true


func params() -> Dictionary:
	return _params


## Sends the newest params when no preview is in flight and they changed since the last one sent.
func pump() -> void:
	if not _active or _flights > 0 or not _dirty:
		return
	_send()


## Sends the newest params again even when they did not change (a field the reply depends on changed elsewhere).
func refresh() -> void:
	if _active and not _params.is_empty():
		_dirty = true
		pump()


## Stops drawing: replies still in flight are dropped.
func stop() -> void:
	_active = false
	_dirty = false


func in_flight() -> int:
	return _flights


## The most previews that were in flight at once. The loop keeps it at one.
func max_in_flight() -> int:
	return _max_flights


func previews_sent() -> int:
	return _previews_sent


func replies_received() -> int:
	return _replies


## Receives the reply of the preview `seq` (the loop's own sends call it; a test may too).
func receive_reply(seq: int, envelope: IpcEnvelope) -> void:
	_replies += 1
	if not _active or envelope == null:
		return
	if envelope.type == "res" and bool(envelope.result.get("superseded", false)):
		return
	if seq < _drawn_seq:
		return
	_drawn_seq = seq
	_on_reply.call(seq, envelope)


func _send() -> void:
	_flights += 1
	_max_flights = maxi(_max_flights, _flights)
	_dirty = false
	_last_seq = maxi(_last_seq + 1, Time.get_ticks_usec())
	_sent_seq = _last_seq
	_previews_sent += 1
	var seq := _sent_seq
	var params := _params.duplicate(true)
	params["seq"] = seq
	var envelope: IpcEnvelope = await _request.call(_method, params)
	_flights -= 1
	receive_reply(seq, envelope)
	pump()
