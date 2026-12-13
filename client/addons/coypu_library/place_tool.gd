class_name PlaceTool
extends RefCounted
## The single placement tool (T-193, contract item 1). The pointer's hit (on the terrain plane, a track or an object) is sent as
## `object.preview` with the snap settings, through a [PlacementPreviewLoop] (at most one in flight, the newest wins). The ghost draws
## the instances the reply returns. R turns the item by 15° (5° with Shift), H cycles the height reference. A click places the item
## where the ghost stands with `object.place`; Ctrl+click places it and keeps the tool; Esc cancels. Snapping is the backend's: the
## tool only adds the turn the user asked for and sends what the reply placed.
##
## [param request] is `(method, params) -> IpcEnvelope`; [param on_ghost] is `(reply, envelope) -> void`, called for each reply drawn.

## The tool placed an object (`object.place` answered).
signal placed(object_id: String, envelope: IpcEnvelope)
## The tool ended: placed without Ctrl, or cancelled.
signal ended()

const TURN_DEG := 15.0
const FINE_TURN_DEG := 5.0
## The height references H cycles through; "" is the item's own.
const HEIGHT_REFS: Array[String] = ["", "top_of_rail", "formation", "ground", "absolute"]

var snap_track := true
var snap_attach := false
var station_step := 0.0
var offset_step := 0.0
## The height reference the previews ask for; "" is the item's own.
var height_ref := ""

var _request: Callable
var _on_ghost: Callable
var _loop: PlacementPreviewLoop
var _entry: Dictionary = {}
var _parameters: Dictionary = {}
var _heading := 0.0
var _pointer := PackedFloat64Array()
var _reply: Dictionary = {}
var _active := false
var _placing := false
var _ghost_updates := 0
var _places := 0


func _init(request: Callable, on_ghost: Callable = Callable()) -> void:
	_request = request
	_on_ghost = on_ghost
	_loop = PlacementPreviewLoop.new(request, "object.preview", Callable(self, "_on_reply"))


func set_request(request: Callable) -> void:
	_request = request
	_loop.set_request(request)


func loop() -> PlacementPreviewLoop:
	return _loop


## Starts placing the catalogue entry `entry` with `parameters` (SI values by name; empty keeps the defaults).
func begin(entry: Dictionary, parameters: Dictionary = {}) -> void:
	_entry = entry
	_parameters = parameters.duplicate()
	_heading = 0.0
	_reply = {}
	_pointer = PackedFloat64Array()
	_active = true
	_loop.begin()


func is_active() -> bool:
	return _active


func entry() -> Dictionary:
	return _entry


## The turn the user added, in radians.
func heading() -> float:
	return _heading


## The newest reply drawn, or an empty dictionary.
func reply() -> Dictionary:
	return _reply


func ghost_updates() -> int:
	return _ghost_updates


func places() -> int:
	return _places


## The pointer's hit (E, N, H) in the project CRS, in 64 bits.
func set_pointer(e: float, n: float, h: float) -> void:
	if not _active:
		return
	_pointer = PackedFloat64Array([e, n, h])
	_loop.set_params(params())
	_loop.pump()


## The params of the next `object.preview`, without its `seq`.
func params() -> Dictionary:
	var snap := {"track": snap_track, "station_step": station_step, "offset_step": offset_step, "attach": snap_attach}
	snap["height_ref"] = null if height_ref.is_empty() else height_ref
	var at := _pointer if _pointer.size() == 3 else PackedFloat64Array([0.0, 0.0, 0.0])
	return {
		"ref": String(_entry.get("sha256", "")),
		"pointer": {"e": at[0], "n": at[1], "h": at[2]},
		"parameters": _parameters.duplicate(),
		"snap": snap,
		"heading": _heading,
	}


## R: turns by 15°, or 5° with Shift, and previews again.
func turn(fine: bool) -> void:
	if not _active:
		return
	_heading = wrapf(_heading + deg_to_rad(FINE_TURN_DEG if fine else TURN_DEG), -PI, PI)
	_resend()


## H: the next height reference, and a new preview.
func cycle_height() -> void:
	set_height_ref(next_height_ref(height_ref))


func set_height_ref(reference: String) -> void:
	height_ref = reference
	_resend()


static func next_height_ref(reference: String) -> String:
	var at := HEIGHT_REFS.find(reference)
	return HEIGHT_REFS[(at + 1) % HEIGHT_REFS.size()]


## The snap settings changed (the ribbon's toggles): a new preview at the same pointer.
func snap_changed() -> void:
	_resend()


## Coroutine. A click: one `object.place` at the placement the ghost shows. `keep` (Ctrl) keeps the tool; otherwise it ends. Nothing is
## sent, and null is returned, while no placement is drawn or a place is in flight.
func click(keep: bool) -> IpcEnvelope:
	if not _active or _placing or _reply.get("placement") == null:
		return null
	_placing = true
	var place := {
		"ref": String(_entry.get("sha256", "")),
		"placement": (_reply["placement"] as Dictionary).duplicate(),
		"parameters": _parameters.duplicate(),
	}
	var envelope: IpcEnvelope = await _request.call("object.place", place)
	_placing = false
	if envelope != null and envelope.type == "res":
		_places += 1
		placed.emit(String(envelope.result.get("object_id", "")), envelope)
		if not keep:
			end()
	return envelope


func is_placing() -> bool:
	return _placing


## Esc: ends without placing. Replies still in flight are dropped.
func cancel() -> void:
	end()


func end() -> void:
	if not _active:
		return
	_active = false
	_loop.stop()
	ended.emit()


## The readout of the newest reply: the snap kind, then (km, offset, height) on a track or (E, N, H) in the world, then the yaw.
func readout() -> PackedStringArray:
	return readout_of(_reply)


static func readout_of(reply: Dictionary) -> PackedStringArray:
	var lines := PackedStringArray()
	if reply.is_empty():
		return lines
	lines.append(snap_kind_text(String(reply.get("snap_kind", "none"))))
	var placement: Variant = reply.get("placement")
	if placement is Dictionary:
		var at := placement as Dictionary
		if String(at.get("kind", "")) == "lrs":
			lines.append(TranslationServer.translate("%s, offset %s, height %s") % [
				Fmt.station(float(at.get("s", 0.0))), Fmt.length_m(float(at.get("y", 0.0))), Fmt.length_m(float(at.get("z", 0.0)))])
			lines.append(TranslationServer.translate("Turn %s°") % Fmt.number(rad_to_deg(float(at.get("heading_offset", 0.0))), 1))
		else:
			lines.append(TranslationServer.translate("E %s, N %s, H %s") % [
				Fmt.number(float(at.get("e", 0.0)), 2), Fmt.number(float(at.get("n", 0.0)), 2), Fmt.number(float(at.get("h", 0.0)), 2)])
			lines.append(TranslationServer.translate("Yaw %s°") % Fmt.number(rad_to_deg(float(at.get("yaw", 0.0))), 1))
	var reference := String(reply.get("height_ref", ""))
	if not reference.is_empty():
		lines.append(TranslationServer.translate("Height: %s") % height_ref_text(reference))
	if not String(reply.get("message", "")).is_empty():
		lines.append(String(reply.get("message", "")))
	return lines


static func snap_kind_text(kind: String) -> String:
	match kind:
		"track":
			return TranslationServer.translate("Snapped to a track")
		"attach":
			return TranslationServer.translate("Snapped to an attach point")
		"free":
			return TranslationServer.translate("At the pointer")
	return TranslationServer.translate("Not placeable here")


static func height_ref_text(reference: String) -> String:
	match reference:
		"top_of_rail":
			return TranslationServer.translate("top of rail")
		"formation":
			return TranslationServer.translate("formation")
		"ground":
			return TranslationServer.translate("ground")
		"absolute":
			return TranslationServer.translate("pointer height")
	return TranslationServer.translate("the item's own")


func _resend() -> void:
	if _active and _pointer.size() == 3:
		_loop.set_params(params())
		_loop.pump()


func _on_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		_reply = {"snap_kind": "none", "message": String(envelope.error.get("message", ""))}
	else:
		_reply = envelope.result
	_ghost_updates += 1
	if _on_ghost.is_valid():
		_on_ghost.call(_reply, envelope)
