class_name JunctionTool
extends RefCounted
## The state machine of placing one junction (T-188, contract item 2): idle, hover, second (crossovers and scissors only) and commit.
## It knows nothing of the view: the editor hands it what the pointer is over ([method hover]), as a pick on the baked frame tables of
## the tracks ([JunctionPicks]), and the tool turns it into a placement: the station snapped, the hand from the pointer's side, the
## direction, and the second track. Each change sends `junction.preview` with a sequence number that rises,
## `max(previous + 1, Time.get_ticks_usec())`, with at most one preview in flight: when its reply arrives, the newest placement is sent
## if it changed since, so the newest position wins. A click sends `junction.place`; a refusal keeps the tool where it was, with the
## sentence. Esc goes to idle. It computes no geometry: every leg, rail and bearer is the backend's.
##
## The placements:
## - a turnout: the track and station under the pointer; the hand is the side of the track the pointer is on, seen in the direction;
## - a symmetrical turnout: the end of the track nearer the pointer, its direction out of the track there (the backend accepts one only
##   at a track's end);
## - a crossover or a scissors: the first click fixes the main track and the station, the second track is the one under the pointer
##   next, and the hand is the side it lies on;
## - a diamond or a slip: the nearest crossing of two tracks within [constant INTERSECTION_RADIUS_M] of the pointer, its station on the
##   main track not snapped (the crossing is where it is).

## The tool's state changed.
signal state_changed(state: State)
## A preview's reply is to be drawn: feasible or refused. A superseded or late reply is never handed on.
signal preview_drawn(reply: Dictionary, envelope: IpcEnvelope)
## The pointer left every track: the ghost goes.
signal cleared
## The crossover's main track and station are fixed: the second track is picked next.
signal main_fixed(track: String, station: float)
## A click's `junction.place` succeeded.
signal placed(junction_id: String, envelope: IpcEnvelope)
## A click's `junction.place` was refused: `sentence` is its translated text.
signal refused(sentence: String)

enum State { IDLE, HOVER, SECOND, COMMIT }

const SNAP_M := 1.0
const FINE_SNAP_M := 0.1
const INTERSECTION_RADIUS_M := 20.0

const TOOL_TURNOUT := &"turnout"
const TOOL_CROSSOVER := &"crossover"
const TOOL_SCISSORS := &"scissors"
const TOOL_DIAMOND := &"diamond"
const TOOL_SLIP := &"slip"

## The sequence number of the last preview any tool sent: the backend coalesces a project's previews by the newest it has seen, so a
## tool started after another must not count from lower again.
static var _last_seq := 0

var _request: Callable
var _state := State.IDLE
var _family: Dictionary = {}
var _direction := 1
var _side := 1  # the pointer's side of the main track, seen towards increasing stations: +1 left, -1 right
var _main := ""
var _station := NAN
var _second := ""
var _placement: Dictionary = {}
var _dirty := false
var _flights := 0
var _max_flights := 0
var _drawn_seq := 0
var _sent := 0
var _sent_seqs := PackedInt64Array()
var _refusal := ""
var _last_reply: Dictionary = {}


func _init(request: Callable) -> void:
	_request = request


func set_request(request: Callable) -> void:
	_request = request


# --- the kinds --------------------------------------------------------------------------------------------------------

## The ribbon tool that places a family of `kind`.
static func tool_of(kind: String) -> StringName:
	match kind:
		"turnout", "symmetrical_turnout":
			return TOOL_TURNOUT
		"crossover":
			return TOOL_CROSSOVER
		"scissors":
			return TOOL_SCISSORS
		"diamond":
			return TOOL_DIAMOND
		"single_slip", "double_slip":
			return TOOL_SLIP
	return &""


## Whether a family of `kind` joins two parallel tracks: its main track and station are fixed first, then the second track.
static func is_two_track(kind: String) -> bool:
	return kind == "crossover" or kind == "scissors"


## Whether a family of `kind` sits where two tracks cross.
static func is_crossing(kind: String) -> bool:
	return kind == "diamond" or kind == "single_slip" or kind == "double_slip"


# --- the pure rules ---------------------------------------------------------------------------------------------------

## The station the pointer gives: on a 1 m grid, on a 0.1 m one with Shift, and as it is with Alt.
static func snap(station: float, shift: bool, alt: bool) -> float:
	if alt:
		return station
	var step := FINE_SNAP_M if shift else SNAP_M
	return snappedf(station, step)


## The hand of a junction whose leg leaves to `side` of its main track (+1 left, -1 right, seen towards increasing stations) when it
## faces `direction` (+1 towards increasing stations, -1 decreasing): the hand is seen in the direction.
static func hand_of(side: int, direction: int) -> String:
	return "left" if side * direction > 0 else "right"


## The sequence number after `previous`: it rises by one at least, and is never below the clock, so a session started later never
## sends a number the backend saw already.
static func next_seq(previous: int) -> int:
	return maxi(previous + 1, Time.get_ticks_usec())


# --- the state --------------------------------------------------------------------------------------------------------

func state() -> State:
	return _state


func is_active() -> bool:
	return _state != State.IDLE


func family() -> Dictionary:
	return _family


func kind() -> String:
	return String(_family.get("kind", ""))


func direction() -> int:
	return _direction


func main() -> String:
	return _main


func station() -> float:
	return _station


func second() -> String:
	return _second


func hand() -> String:
	return hand_of(_side, _direction)


## The placement the next preview or click sends: `{main, station, kind, hand, direction, second}`, or empty.
func placement() -> Dictionary:
	return _placement.duplicate(true)


## The params of `junction.place` for the placement now: the family by its SHA-256, and the placement.
func place_params() -> Dictionary:
	return {"family": String(_family.get("sha256", _family.get("name", ""))), "placement": placement()}


func refusal() -> String:
	return _refusal


func last_reply() -> Dictionary:
	return _last_reply


func in_flight() -> int:
	return _flights


## The most previews that were in flight at once. The tool keeps it at one.
func max_in_flight() -> int:
	return _max_flights


func previews_sent() -> int:
	return _sent


## The sequence numbers of the previews sent, in order.
func sent_seqs() -> PackedInt64Array:
	return _sent_seqs


## Starts placing a family: the tool hovers, facing increasing stations.
func start(family: Dictionary) -> void:
	_family = family.duplicate(true)
	_direction = 1
	_side = 1
	_main = ""
	_station = NAN
	_second = ""
	_placement = {}
	_refusal = ""
	_last_reply = {}
	_dirty = false
	_drawn_seq = _last_seq
	_set_state(State.HOVER)


## Esc: the tool goes to idle from any state, and replies still in flight are dropped.
func cancel() -> void:
	_placement = {}
	_dirty = false
	_main = ""
	_second = ""
	_set_state(State.IDLE)


## The pointer is over `pick`, or over nothing when it is empty. A pick is what [JunctionPicks] gives:
## - over a track: `track`, `station` (as the pointer gives it), `side` (+1 left, -1 right of the track towards increasing stations),
##   and `station_start`, `station_end` (the track's range);
## - in the second state: the same for the track under the pointer, with `side` that track's side of the fixed main track;
## - for a crossing: `track`, `station` (the crossing's on that track) and `second`.
## `shift` and `alt` choose the snapping.
func hover(pick: Dictionary, shift: bool = false, alt: bool = false) -> void:
	if _state != State.HOVER and _state != State.SECOND:
		return
	if pick.is_empty():
		if _state == State.HOVER:
			_main = ""
			_station = NAN
		_second = ""
		_placement = {}
		_dirty = false
		cleared.emit()
		return
	var family_kind := kind()
	if _state == State.SECOND:
		var track := String(pick.get("track", ""))
		if track.is_empty() or track == _main:
			_second = ""
			_placement = {}
			cleared.emit()
			return
		_second = track
		_side = 1 if int(pick.get("side", 1)) > 0 else -1
	elif is_crossing(family_kind):
		_main = String(pick.get("track", ""))
		_station = float(pick.get("station", NAN))
		_second = String(pick.get("second", ""))
	elif family_kind == "symmetrical_turnout":
		_main = String(pick.get("track", ""))
		var start_station := float(pick.get("station_start", 0.0))
		var end_station := float(pick.get("station_end", 0.0))
		var at := float(pick.get("station", 0.0))
		var at_end := absf(end_station - at) <= absf(at - start_station)
		_station = end_station if at_end else start_station
		_direction = 1 if at_end else -1
		_side = 1 if int(pick.get("side", 1)) > 0 else -1
	else:
		_main = String(pick.get("track", ""))
		_station = snap(float(pick.get("station", 0.0)), shift, alt)
		_side = 1 if int(pick.get("side", 1)) > 0 else -1
	if is_two_track(family_kind) and _state == State.HOVER:
		# The main track and the station only: there is no crossover to preview before the second track is known.
		_placement = {}
		return
	_set_placement()


## Tab: the junction faces the other way, and the preview follows.
func flip_direction() -> void:
	if _state != State.HOVER and _state != State.SECOND:
		return
	_direction = -_direction
	if not _placement.is_empty():
		_set_placement()


## A click. In the hover state of a crossover it fixes the main track and the station; otherwise it sends `junction.place` for the
## placement now. Coroutine: it returns once the reply is in. A success ends the tool; a refusal keeps it where it was.
func click() -> void:
	if _state == State.HOVER and is_two_track(kind()):
		if _main.is_empty() or is_nan(_station):
			return
		_set_state(State.SECOND)
		main_fixed.emit(_main, _station)
		return
	if (_state != State.HOVER and _state != State.SECOND) or _placement.is_empty():
		return
	var back := _state
	var params := place_params()
	_set_state(State.COMMIT)
	var envelope: IpcEnvelope = await _request.call("junction.place", params)
	if _state != State.COMMIT:
		return
	if envelope != null and envelope.type == "res":
		_refusal = ""
		_placement = {}
		_set_state(State.IDLE)
		placed.emit(String(envelope.result.get("junction_id", "")), envelope)
		return
	_refusal = JunctionMessages.text_of(envelope.error) if envelope != null else TranslationServer.translate("The junction could not be placed.")
	_set_state(back)
	refused.emit(_refusal)


# --- the preview loop -------------------------------------------------------------------------------------------------

## Sends the newest placement when no preview is in flight and it changed since the last one sent.
func pump() -> void:
	if (_state != State.HOVER and _state != State.SECOND) or _flights > 0 or not _dirty or _placement.is_empty():
		return
	_send()


## Receives the reply of the preview `seq` (the tool's own sends call it; a test may too). A reply after the tool left the hover
## states, a superseded one, and one older than the newest drawn are dropped.
func receive_reply(seq: int, envelope: IpcEnvelope) -> void:
	if (_state != State.HOVER and _state != State.SECOND) or envelope == null:
		return
	if envelope.type == "res" and bool(envelope.result.get("superseded", false)):
		return
	if seq <= _drawn_seq:
		return
	_drawn_seq = seq
	if envelope.type != "res":
		var failed := {"feasible": false, "message": String(envelope.error.get("message", "")), "key": String(envelope.error.get("key", "")),
			"args": envelope.error.get("args", {})}
		_last_reply = failed
		preview_drawn.emit(failed, envelope)
		return
	_last_reply = envelope.result
	preview_drawn.emit(envelope.result, envelope)


func _set_placement() -> void:
	if _main.is_empty() or is_nan(_station):
		return
	var next := {
		"main": _main,
		"station": _station,
		"kind": "",
		"hand": hand(),
		"direction": _direction,
		"second": _second if not _second.is_empty() else null,
	}
	if next == _placement:
		return
	_placement = next
	_dirty = true
	pump()


func _send() -> void:
	_flights += 1
	_max_flights = maxi(_max_flights, _flights)
	_dirty = false
	_last_seq = next_seq(_last_seq)
	var seq := _last_seq
	_sent += 1
	_sent_seqs.append(seq)
	var params := {"family": String(_family.get("sha256", _family.get("name", ""))), "placement": _placement.duplicate(true), "seq": seq}
	var envelope: IpcEnvelope = await _request.call("junction.preview", params)
	_flights -= 1
	receive_reply(seq, envelope)
	pump()


func _set_state(next: State) -> void:
	if next == _state:
		return
	_state = next
	state_changed.emit(next)
