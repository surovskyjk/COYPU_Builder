class_name ArrayTool
extends RefCounted
## The array tool (T-193, contract item 2): objects along a track by a spacing rule. The pointer is snapped by `object.preview`, which
## names the track and the pointer's station and offset there. The first click takes the track and the start station, the second
## click the end station. The side and the offset follow the pointer's offset; the spacing is a constant or a table by radius, typed
## in the readout card. Every change of the spec is previewed by `generator.preview`, which runs the generator without writing and
## returns every slot's transforms; the ghost draws them. Enter commits `generator.create`; Esc cancels. Both previews go through a
## [PlacementPreviewLoop] each: at most one of each kind in flight, the newest winning.
##
## [param on_ghost] is `(stage, reply, envelope) -> void`: stage &"snap" for the single ghost before the first click, &"array" for the
## generator preview.

signal created(generator_id: String, envelope: IpcEnvelope)
signal ended()

enum Stage { START, END, ADJUST }

const DEFAULT_SPACING_M := 60.0

var station_step := 0.0
var offset_step := 0.0

var _request: Callable
var _on_ghost: Callable
var _snap_loop: PlacementPreviewLoop
var _array_loop: PlacementPreviewLoop
var _entry: Dictionary = {}
var _parameters: Dictionary = {}
var _active := false
var _stage := Stage.START
var _snap: Dictionary = {}
var _track := ""
var _s_from := 0.0
var _s_to := 0.0
var _y := 0.0
var _spacing: Variant = DEFAULT_SPACING_M
var _spacing_text := ""
var _array_reply: Dictionary = {}
var _message := ""
var _committing := false
var _ghost_updates := 0


func _init(request: Callable, on_ghost: Callable = Callable()) -> void:
	_request = request
	_on_ghost = on_ghost
	_snap_loop = PlacementPreviewLoop.new(request, "object.preview", Callable(self, "_on_snap_reply"))
	_array_loop = PlacementPreviewLoop.new(request, "generator.preview", Callable(self, "_on_array_reply"))
	_spacing_text = Fmt.number(DEFAULT_SPACING_M, -1, true)


func set_request(request: Callable) -> void:
	_request = request
	_snap_loop.set_request(request)
	_array_loop.set_request(request)


func snap_loop() -> PlacementPreviewLoop:
	return _snap_loop


func array_loop() -> PlacementPreviewLoop:
	return _array_loop


func begin(entry: Dictionary, parameters: Dictionary = {}) -> void:
	_entry = entry
	_parameters = parameters.duplicate()
	_active = true
	_stage = Stage.START
	_snap = {}
	_track = ""
	_array_reply = {}
	_message = ""
	_snap_loop.begin()
	_array_loop.begin()


func is_active() -> bool:
	return _active


func stage() -> Stage:
	return _stage


func track_id() -> String:
	return _track


func ghost_updates() -> int:
	return _ghost_updates


func message() -> String:
	return _message


## The pointer's hit (E, N, H) in 64 bits: snapped by `object.preview`.
func set_pointer(e: float, n: float, h: float) -> void:
	if not _active:
		return
	_snap_loop.set_params({
		"ref": String(_entry.get("sha256", "")),
		"pointer": {"e": e, "n": n, "h": h},
		"parameters": _parameters.duplicate(),
		"snap": {"track": true, "station_step": station_step, "offset_step": offset_step, "attach": false, "height_ref": null},
		"heading": 0.0,
	})
	_snap_loop.pump()


## A click: the first takes the track and the start station, the second the end station. False when the pointer is on no track.
func click() -> bool:
	if not _active or _snap.get("track_id") == null or _snap.get("s") == null:
		return false
	match _stage:
		Stage.START:
			_track = String(_snap["track_id"])
			_s_from = float(_snap["s"])
			_s_to = _s_from
			_y = float(_snap.get("y", 0.0))
			_stage = Stage.END
		Stage.END:
			if String(_snap["track_id"]) != _track:
				return false
			_s_to = float(_snap["s"])
			_stage = Stage.ADJUST
		_:
			return false
	_preview_array()
	return true


## The spacing as the readout card shows it: "60" for a constant, or "0: 45, 2000: 60" for a table of the smallest radius and the
## spacing from it, in metres. False, and nothing changes, when the text is neither.
func set_spacing_text(text: String) -> bool:
	var parsed: Variant = parse_spacing(text)
	if parsed == null:
		return false
	_spacing = parsed
	_spacing_text = text
	_preview_array()
	return true


func spacing_text() -> String:
	return _spacing_text


func spacing() -> Variant:
	return _spacing


## A spacing text as `generator.create` takes it: a positive number, or an array of `{radius_min_m, spacing_m}` rows. Null when the
## text is neither. A decimal comma is read as a point.
static func parse_spacing(text: String) -> Variant:
	var cleaned := text.strip_edges()
	if cleaned.is_empty():
		return null
	if not cleaned.contains(":"):
		var value := cleaned.replace(",", ".")
		if not value.is_valid_float() or value.to_float() <= 0.0 or not is_finite(value.to_float()):
			return null
		return value.to_float()
	var rows: Array = []
	for part in cleaned.split(";" if cleaned.contains(";") else ",", false):
		var pair := part.split(":", false)
		if pair.size() != 2:
			return null
		var radius := pair[0].strip_edges()
		var step := pair[1].strip_edges()
		if not radius.is_valid_float() or not step.is_valid_float() or step.to_float() <= 0.0 or radius.to_float() < 0.0:
			return null
		rows.append({"radius_min_m": radius.to_float(), "spacing_m": step.to_float()})
	return rows if not rows.is_empty() else null


## The spec the array has now: its track, the station range from the lower to the higher station, the side and the offset of the
## pointer, and the spacing. Empty before the first click.
func spec() -> Dictionary:
	if _stage == Stage.START or _track.is_empty():
		return {}
	var spacing_value: Variant = _spacing
	if _spacing is Array:
		spacing_value = (_spacing as Array).duplicate(true)
	return {
		"kind": "array",
		"alignment": _track,
		"s_from": minf(_s_from, _s_to),
		"s_to": maxf(_s_from, _s_to),
		"spacing": spacing_value,
		"side": 1 if _y >= 0.0 else -1,
		"offset_y": absf(_y),
		"z": 0.0,
	}


## The newest generator preview drawn, or an empty dictionary.
func array_reply() -> Dictionary:
	return _array_reply


## Coroutine. Enter: one `generator.create` with the spec of the ghost. Null when there is no spec yet or a commit is in flight.
func commit() -> IpcEnvelope:
	var shown := spec()
	if not _active or _committing or shown.is_empty() or float(shown["s_to"]) <= float(shown["s_from"]):
		return null
	_committing = true
	var envelope: IpcEnvelope = await _request.call("generator.create", {
		"kind": "array", "ref": String(_entry.get("sha256", "")), "spec": shown, "parameters": _parameters.duplicate(),
	})
	_committing = false
	if envelope != null and envelope.type == "res":
		created.emit(String(envelope.result.get("generator_id", "")), envelope)
		end()
	elif envelope != null:
		_message = String(envelope.error.get("message", ""))
	return envelope


func cancel() -> void:
	end()


func end() -> void:
	if not _active:
		return
	_active = false
	_snap_loop.stop()
	_array_loop.stop()
	ended.emit()


## The readout: the stage's instruction, the range, the side and offset, and the number of objects of the newest preview.
func readout() -> PackedStringArray:
	var lines := PackedStringArray()
	match _stage:
		Stage.START:
			lines.append(TranslationServer.translate("Click the start of the array on a track."))
			if _snap.get("s") != null:
				lines.append(Fmt.station(float(_snap["s"])))
		Stage.END:
			lines.append(TranslationServer.translate("Click the end of the array."))
		Stage.ADJUST:
			lines.append(TranslationServer.translate("Move to set the side and the offset; Enter places the array."))
	var shown := spec()
	if not shown.is_empty():
		lines.append(TranslationServer.translate("%s to %s") % [Fmt.station(float(shown["s_from"])), Fmt.station(float(shown["s_to"]))])
		var side := TranslationServer.translate("left") if int(shown["side"]) > 0 else TranslationServer.translate("right")
		lines.append(TranslationServer.translate("Offset %s %s") % [Fmt.length_m(float(shown["offset_y"])), side])
	if not _array_reply.is_empty():
		var count := (_array_reply.get("slots", []) as Array).size()
		lines.append(TranslationServer.translate_plural("%s object", "%s objects", count) % Fmt.count(count))
	if not _message.is_empty():
		lines.append(_message)
	return lines


func _preview_array() -> void:
	var shown := spec()
	if shown.is_empty() or float(shown["s_to"]) <= float(shown["s_from"]):
		return
	_array_loop.set_params({
		"kind": "array", "ref": String(_entry.get("sha256", "")), "spec": shown, "parameters": _parameters.duplicate(),
	})
	_array_loop.pump()


func _on_snap_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		_message = String(envelope.error.get("message", ""))
		return
	_snap = envelope.result
	_message = String(_snap.get("message", ""))
	match _stage:
		Stage.START:
			_ghost_updates += 1
			if _on_ghost.is_valid():
				_on_ghost.call(&"snap", _snap, envelope)
		Stage.END:
			if String(_snap.get("track_id", "")) == _track and _snap.get("s") != null:
				_s_to = float(_snap["s"])
				_y = float(_snap.get("y", _y))
		Stage.ADJUST:
			if String(_snap.get("track_id", "")) == _track and _snap.get("y") != null:
				_y = float(_snap["y"])
	if _stage != Stage.START:
		_preview_array()


func _on_array_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		_message = String(envelope.error.get("message", ""))
		if _on_ghost.is_valid():
			_on_ghost.call(&"refused", {}, envelope)
		return
	_message = ""
	_array_reply = envelope.result
	_ghost_updates += 1
	if _on_ghost.is_valid():
		_on_ghost.call(&"array", _array_reply, envelope)
