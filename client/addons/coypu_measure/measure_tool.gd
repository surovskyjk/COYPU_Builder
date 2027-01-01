class_name MeasureTool
extends RefCounted
## The measure tool (T-202): distances, paths, areas and offsets, measured by the backend. Nothing here computes a station, an
## offset, a height, a length or an area: every value is `measure.points`'s, in float64, and the tool only keeps the points.
##
## **Modes.** Distance takes two points; Path a polyline that Enter or a double click ends; Area a polygon that Enter or a double
## click closes; Offset one point against a chosen design. A finished measurement is emitted with [signal measured], and the tool stays
## for the next one.
##
## **Points.** A click asks `measure.points` for the pointer's point with the snap settings, and keeps the snapped point the reply
## gives, in float64. A point taken with a typed length or angle is taken as typed. A committed point never moves again.
##
## **The ghost.** The points so far and the one under the pointer go to `measure.points` through a [PlacementPreviewLoop]: at most one
## request in flight, the newest params winning, each with a rising `seq` (`max(previous + 1, Time.get_ticks_usec())`), and a reply a
## newer one superseded dropped. The reply is the running value.
##
## **Typed input.** With a point placed, digits type a length (horizontal, metres) or, after Tab, an angle (degrees clockwise from
## north). The next point lies at that length along the pointer's direction or at that angle, level with the last point; with only an
## angle, at the pointer's distance along that direction. Enter takes it.
##
## **Esc** cancels the measurement in progress; with nothing in progress it ends the tool.

## A measurement is finished: `reply` is the backend's `measure.points` result for its points.
signal measured(mode: StringName, reply: Dictionary)
## The ghost's running value changed: a reply was drawn.
signal ghost_updated(reply: Dictionary)
## The points of the measurement in progress, or the typed input, changed.
signal progress_changed()
## The backend refused a point or a measurement, or there were too few points: `sentence` says why.
signal refused(sentence: String)
## The tool ended (Esc with nothing in progress, or the ribbon).
signal ended()

signal _request_done()

const LENGTH_FIELD := &"length"
const ANGLE_FIELD := &"angle"
## The height references the panel offers; "" keeps the pointer's height.
const HEIGHT_REFS: Array[String] = ["", "top_of_rail", "formation", "ground"]
const TYPED_CHARACTERS := "0123456789.,-"

var snap_track := true
var snap_axis := false
var snap_structure_ends := true
var snap_attach := false
## T-314: a click takes the scan's point under the pointer, with its own coordinates; the editor asks for it.
var snap_points := false
## The station step [m] a track snap rounds to; 0 keeps the projected station.
var station_step := 0.0
var height_ref := ""
## The design Offset measures against; "" relates each point to the nearest design within 20 m.
var design_id := ""

var _request: Callable
var _loop: PlacementPreviewLoop
var _mode: StringName = MeasureText.DISTANCE
var _active := false
var _points: Array[PackedFloat64Array] = []
var _pointer := PackedFloat64Array()
var _pointer_exact := false  # the pointer is a scan's point: it is taken as it is, and nothing snaps it further
var _reply: Dictionary = {}
var _typed := {LENGTH_FIELD: "", ANGLE_FIELD: ""}
var _field: StringName = LENGTH_FIELD
var _busy := false
## Rises with each cancel, mode change or finished measurement: a reply that comes back after one belongs to a measurement that is gone.
var _generation := 0
var _ghost_updates := 0
var _measurements := 0


func _init(request: Callable) -> void:
	_request = request
	_loop = PlacementPreviewLoop.new(request, "measure.points", Callable(self, "_on_ghost_reply"))


func set_request(request: Callable) -> void:
	_request = request
	_loop.set_request(request)


func loop() -> PlacementPreviewLoop:
	return _loop


## The points a mode needs before it can finish.
static func min_points(mode: StringName) -> int:
	match mode:
		MeasureText.OFFSET:
			return 1
		MeasureText.AREA:
			return 3
	return 2


## Starts the tool in `mode`.
func begin(mode: StringName) -> void:
	_active = true
	_mode = mode
	_clear_progress()


func is_active() -> bool:
	return _active


func mode() -> StringName:
	return _mode


## Changes the mode: the measurement in progress is dropped.
func set_mode(mode: StringName) -> void:
	_mode = mode
	_clear_progress()
	_send_ghost()


func end() -> void:
	if not _active:
		return
	_active = false
	_loop.stop()
	_points.clear()
	_typed = {LENGTH_FIELD: "", ANGLE_FIELD: ""}
	_reply = {}
	ended.emit()


## Esc: cancels the measurement in progress and returns true; with nothing in progress, ends the tool and returns false.
func escape() -> bool:
	if not _active:
		return false
	if has_progress():
		_clear_progress()
		_send_ghost()
		return true
	end()
	return false


## Whether a measurement is in progress: a point placed, a value typed, or a click on its way.
func has_progress() -> bool:
	return not _points.is_empty() or has_typed() or _busy


func has_typed() -> bool:
	return not String(_typed[LENGTH_FIELD]).is_empty() or not String(_typed[ANGLE_FIELD]).is_empty()


func is_busy() -> bool:
	return _busy


## The committed points, (E, N, H) in float64 each.
func points() -> Array[PackedFloat64Array]:
	return _points.duplicate()


func point_count() -> int:
	return _points.size()


## The pointer's hit (E, N, H) in the project CRS, in float64.
func pointer() -> PackedFloat64Array:
	return _pointer


## The newest ghost reply drawn, or an empty dictionary.
func reply() -> Dictionary:
	return _reply


func ghost_updates() -> int:
	return _ghost_updates


func measurements() -> int:
	return _measurements


## The pointer moved: the ghost asks for the running value. `exact`: it is on a scan's point (T-314).
func set_pointer(e: float, n: float, h: float, exact: bool = false) -> void:
	if not _active:
		return
	_pointer = PackedFloat64Array([e, n, h])
	_pointer_exact = exact
	_send_ghost()


## A snap setting changed: the ghost asks again at the same pointer.
func snap_changed() -> void:
	_send_ghost()


## The snap settings as `measure.points` takes them.
func snap_params() -> Dictionary:
	return {
		"track": snap_track, "station_step": station_step, "offset_step": 0.0, "axis": snap_axis,
		"height_ref": null if height_ref.is_empty() else height_ref, "attach": snap_attach, "structure_ends": snap_structure_ends,
	}


## The params of `measure.points` for `points` (the request's own; the preview loop adds the `seq`).
func request_params(points: Array, closed: bool) -> Dictionary:
	var params := {"points": points, "closed": closed, "snap": snap_params()}
	if _mode == MeasureText.OFFSET and not design_id.is_empty():
		params["design_id"] = design_id
	return params


static func _given(point: PackedFloat64Array) -> Dictionary:
	return {"e": point[0], "n": point[1], "h": point[2], "snap": false}


## The next point as it would be taken now: the typed point, or the pointer snapped.
func next_input() -> Dictionary:
	var typed := constrained_point()
	if typed.size() == 3:
		return _given(typed)
	if _pointer.size() != 3:
		return {}
	return {"e": _pointer[0], "n": _pointer[1], "h": _pointer[2], "snap": not _pointer_exact}


## The params of the ghost's request: the committed points as they are, and the next point.
func ghost_params() -> Dictionary:
	var points: Array = []
	for point in _points:
		points.append(_given(point))
	var next := next_input()
	if not next.is_empty():
		points.append(next)
	return request_params(points, _mode == MeasureText.AREA)


## The points the ghost draws: the committed points and the newest reply's next point (else the pointer).
func ghost_points() -> Array[PackedFloat64Array]:
	var drawn: Array[PackedFloat64Array] = _points.duplicate()
	var replied: Array = _reply.get("points", [])
	if replied.size() == _points.size() + 1:
		var last: Dictionary = replied[replied.size() - 1]
		drawn.append(PackedFloat64Array([float(last["e"]), float(last["n"]), float(last["h"])]))
	elif _pointer.size() == 3:
		drawn.append(_pointer)
	return drawn


func _send_ghost() -> void:
	if not _active or next_input().is_empty():
		return
	_loop.set_params(ghost_params())
	_loop.pump()


## Coroutine. A click: one `measure.points` for the next point, whose snapped point is kept. A mode that has its points then finishes.
## A click while a point or a measurement is on its way waits for it. Returns the reply, or null when nothing was sent (no pointer).
func click() -> IpcEnvelope:
	while _active and _busy:
		await _request_done
	if not _active:
		return null
	var next := next_input()
	if next.is_empty():
		return null
	_busy = true
	var generation := _generation
	var envelope: IpcEnvelope = await _request.call("measure.points", request_params([next], false))
	_busy = false
	_request_done.emit()
	if not _active or generation != _generation:
		return envelope
	if envelope == null or envelope.type != "res" or (envelope.result.get("points", []) as Array).is_empty():
		refused.emit(_sentence_of(envelope, tr("The point could not be measured.")))
		return envelope
	var at: Dictionary = (envelope.result["points"] as Array)[0]
	_points.append(PackedFloat64Array([float(at["e"]), float(at["n"]), float(at["h"])]))
	_typed = {LENGTH_FIELD: "", ANGLE_FIELD: ""}
	_field = LENGTH_FIELD
	progress_changed.emit()
	if _mode == MeasureText.DISTANCE and _points.size() >= 2 or _mode == MeasureText.OFFSET:
		await finish()
	else:
		_send_ghost()
	return envelope


## Coroutine. Ends the measurement in progress: one `measure.points` for all its points (closed in Area mode), emitted with
## [signal measured]. With too few points nothing is sent and [signal refused] says how many are needed.
func finish() -> IpcEnvelope:
	if not _active:
		return null
	if _busy:
		await _request_done
	if _points.size() < min_points(_mode):
		refused.emit(_too_few_sentence())
		return null
	var points: Array = []
	for point in _points:
		points.append(_given(point))
	var mode := _mode
	_busy = true
	var generation := _generation
	var envelope: IpcEnvelope = await _request.call("measure.points", request_params(points, mode == MeasureText.AREA))
	_busy = false
	_request_done.emit()
	if not _active:
		return envelope
	if envelope == null or envelope.type != "res":
		refused.emit(_sentence_of(envelope, tr("The measurement could not be made.")))
		return envelope
	_measurements += 1
	# A mode changed or a cancel while the reply was on its way keeps what the user started since.
	if generation == _generation:
		_clear_progress()
	measured.emit(mode, envelope.result)
	_send_ghost()
	return envelope


## Backspace: removes the last typed character, else the last point. False when there was nothing to remove.
func erase() -> bool:
	if not _active:
		return false
	var text := String(_typed[_field])
	if not text.is_empty():
		_typed[_field] = text.substr(0, text.length() - 1)
	elif not _points.is_empty():
		_points.remove_at(_points.size() - 1)
		if _points.is_empty():
			_typed = {LENGTH_FIELD: "", ANGLE_FIELD: ""}
	else:
		return false
	progress_changed.emit()
	_send_ghost()
	return true


## Whether a typed length or angle can constrain the next point: a point is placed, and the mode takes more than one.
func can_type() -> bool:
	return _active and not _points.is_empty() and _mode != MeasureText.OFFSET


## Types `character` into the field being typed. False when it is not part of a number, or nothing can be typed now.
func type_character(character: String) -> bool:
	if not can_type() or character.length() != 1 or not TYPED_CHARACTERS.contains(character):
		return false
	_typed[_field] = String(_typed[_field]) + character
	progress_changed.emit()
	_send_ghost()
	return true


## Tab: types the other field (the length or the angle).
func switch_field() -> void:
	_field = ANGLE_FIELD if _field == LENGTH_FIELD else LENGTH_FIELD
	progress_changed.emit()


func typed_field() -> StringName:
	return _field


func typed_text(field: StringName) -> String:
	return String(_typed.get(field, ""))


## The typed value of `field`, or NAN when it is empty or not a number. A comma reads as the decimal point.
func typed_value(field: StringName) -> float:
	var text := typed_text(field).replace(",", ".").replace(Fmt.MINUS, "-")
	if text.is_empty() or not text.is_valid_float():
		return NAN
	return text.to_float()


## The point the typed length and angle give from the last point, level with it; empty without a constraint or a direction.
func constrained_point() -> PackedFloat64Array:
	if _points.is_empty():
		return PackedFloat64Array()
	var distance := typed_value(LENGTH_FIELD)
	var angle := typed_value(ANGLE_FIELD)
	if is_nan(distance) and is_nan(angle):
		return PackedFloat64Array()
	var last := _points[_points.size() - 1]
	var de := 0.0
	var dn := 0.0
	if not is_nan(angle):
		de = sin(deg_to_rad(angle))
		dn = cos(deg_to_rad(angle))
	else:
		if _pointer.size() != 3:
			return PackedFloat64Array()
		de = _pointer[0] - last[0]
		dn = _pointer[1] - last[1]
		var run := sqrt(de * de + dn * dn)
		if run < 1e-9:
			return PackedFloat64Array()
		de /= run
		dn /= run
	if is_nan(distance):
		if _pointer.size() != 3:
			return PackedFloat64Array()
		distance = maxf((_pointer[0] - last[0]) * de + (_pointer[1] - last[1]) * dn, 0.0)
	return PackedFloat64Array([last[0] + distance * de, last[1] + distance * dn, last[2]])


## The sentence of the status bar for the current step.
func prompt() -> String:
	if not _active:
		return ""
	match _mode:
		MeasureText.DISTANCE:
			if _points.is_empty():
				return tr("Distance: click the first point. Esc leaves the tool.")
			return tr("Distance: click the second point, or type a length (Tab: an angle) and press Enter. Esc cancels.")
		MeasureText.PATH:
			if _points.is_empty():
				return tr("Path: click the first point. Esc leaves the tool.")
			return tr("Path: click the next point, or type a length (Tab: an angle). Enter or a double click ends it, Esc cancels.")
		MeasureText.AREA:
			if _points.is_empty():
				return tr("Area: click the first corner. Esc leaves the tool.")
			return tr("Area: click the next corner. Enter or a double click closes it, Esc cancels.")
		MeasureText.OFFSET:
			return tr("Offset: click a point to read its station, offset and height on the design. Esc leaves the tool.")
	return ""


func _too_few_sentence() -> String:
	match _mode:
		MeasureText.AREA:
			return tr("An area needs at least three corners.")
		MeasureText.OFFSET:
			return tr("Click the point to measure.")
	return tr("A measurement needs at least two points.")


func _sentence_of(envelope: IpcEnvelope, fallback: String) -> String:
	if envelope != null and envelope.type != "res":
		var key := String(envelope.error.get("key", ""))
		var english := Messages.of_error(envelope.error)
		var sentence := MeasureText.key_sentence(key, english)
		if not sentence.is_empty():
			return sentence
	return fallback


func _clear_progress() -> void:
	_generation += 1
	_points.clear()
	_typed = {LENGTH_FIELD: "", ANGLE_FIELD: ""}
	_field = LENGTH_FIELD
	_reply = {}
	if _active:
		_loop.begin()
	progress_changed.emit()


func _on_ghost_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		return
	var replied: Array = envelope.result.get("points", [])
	# A reply for the points before a click or a cancel is stale: the ghost waits for the next one.
	if replied.size() != _points.size() + 1:
		return
	_reply = envelope.result
	_ghost_updates += 1
	ghost_updated.emit(_reply)
