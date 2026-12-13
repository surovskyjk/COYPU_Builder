class_name ScatterTool
extends RefCounted
## The scatter tool (T-193, contract item 3). Clicks draw a polygon on the terrain: each click adds the pointer's hit (E, N) as a
## corner, kept in 64 bits, Backspace removes the last one, and Enter closes the polygon. The density (per hectare), the minimum
## distance and the seed are fields of the readout card. Once the polygon is closed, every change previews `generator.preview`
## (one in flight, the newest winning), which returns the points' transforms, heights from the terrain; the ghost draws them. Enter
## again commits `generator.create`; Esc cancels. The sampling and the heights are the backend's.
##
## [param on_ghost] is `(reply, envelope) -> void`, for each generator preview drawn.

signal created(generator_id: String, envelope: IpcEnvelope)
signal ended()
## The corners changed: one was added or removed.
signal corners_changed(count: int)

const MIN_CORNERS := 3
const DEFAULT_DENSITY := 40.0
const DEFAULT_MIN_DISTANCE_M := 3.0

var _request: Callable
var _on_ghost: Callable
var _loop: PlacementPreviewLoop
var _entry: Dictionary = {}
var _parameters: Dictionary = {}
var _active := false
var _closed := false
var _corners := PackedFloat64Array()  # E0, N0, E1, N1, … in 64 bits
var _density := DEFAULT_DENSITY
var _min_distance := DEFAULT_MIN_DISTANCE_M
var _seed := 0
var _reply: Dictionary = {}
var _message := ""
var _committing := false
var _ghost_updates := 0


func _init(request: Callable, on_ghost: Callable = Callable()) -> void:
	_request = request
	_on_ghost = on_ghost
	_loop = PlacementPreviewLoop.new(request, "generator.preview", Callable(self, "_on_reply"))


func set_request(request: Callable) -> void:
	_request = request
	_loop.set_request(request)


func loop() -> PlacementPreviewLoop:
	return _loop


func begin(entry: Dictionary, parameters: Dictionary = {}) -> void:
	_entry = entry
	_parameters = parameters.duplicate()
	_active = true
	_closed = false
	_corners = PackedFloat64Array()
	_reply = {}
	_message = ""
	_loop.begin()


func is_active() -> bool:
	return _active


func is_closed() -> bool:
	return _closed


func corner_count() -> int:
	return _corners.size() / 2


func ghost_updates() -> int:
	return _ghost_updates


func message() -> String:
	return _message


## A click at the hit (E, N): a new corner. Nothing once the polygon is closed.
func add_corner(e: float, n: float) -> bool:
	if not _active or _closed:
		return false
	_corners.append(e)
	_corners.append(n)
	corners_changed.emit(corner_count())
	return true


func remove_last() -> void:
	if not _active or _closed or _corners.is_empty():
		return
	_corners.resize(_corners.size() - 2)
	corners_changed.emit(corner_count())


## Enter on an open polygon: closes it when it has at least three corners, and previews. False otherwise.
func close() -> bool:
	if not _active or _closed or corner_count() < MIN_CORNERS:
		if corner_count() < MIN_CORNERS:
			_message = TranslationServer.translate("Click at least three corners of the area.")
		return false
	_closed = true
	_message = ""
	_preview()
	return true


func set_density(per_hectare: float) -> void:
	if per_hectare > 0.0 and is_finite(per_hectare):
		_density = per_hectare
		_preview()


func density() -> float:
	return _density


func set_min_distance(metres: float) -> void:
	if metres >= 0.0 and is_finite(metres):
		_min_distance = metres
		_preview()


func min_distance() -> float:
	return _min_distance


func set_seed(value: int) -> void:
	_seed = value
	_preview()


func seed_value() -> int:
	return _seed


## The spec of the closed polygon, or an empty dictionary while it is open.
func spec() -> Dictionary:
	if not _closed:
		return {}
	var polygon: Array = []
	for index in corner_count():
		polygon.append([_corners[2 * index], _corners[2 * index + 1]])
	return {"kind": "scatter", "polygon": polygon, "density_per_ha": _density, "min_distance_m": _min_distance, "seed": _seed}


## The corners (E, N) in 64 bits, in order.
func corners() -> PackedFloat64Array:
	return _corners.duplicate()


func reply() -> Dictionary:
	return _reply


## Enter: closes an open polygon, else commits. Returns the commit's reply, or null when it closed the polygon or did nothing.
func enter() -> IpcEnvelope:
	if not _closed:
		close()
		return null
	return await commit()


## Coroutine. One `generator.create` with the spec of the ghost.
func commit() -> IpcEnvelope:
	var shown := spec()
	if not _active or _committing or shown.is_empty():
		return null
	_committing = true
	var envelope: IpcEnvelope = await _request.call("generator.create", {
		"kind": "scatter", "ref": String(_entry.get("sha256", "")), "spec": shown, "parameters": _parameters.duplicate(),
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
	_loop.stop()
	ended.emit()


func readout() -> PackedStringArray:
	var lines := PackedStringArray()
	if not _closed:
		lines.append(TranslationServer.translate("Click the corners of the area; Enter closes it."))
		lines.append(TranslationServer.translate_plural("%s corner", "%s corners", corner_count()) % Fmt.count(corner_count()))
	else:
		lines.append(TranslationServer.translate("Set the density; Enter places the objects."))
		if not _reply.is_empty():
			var count := (_reply.get("slots", []) as Array).size()
			lines.append(TranslationServer.translate_plural("%s object", "%s objects", count) % Fmt.count(count))
	if not _message.is_empty():
		lines.append(_message)
	return lines


func _preview() -> void:
	var shown := spec()
	if shown.is_empty():
		return
	_loop.set_params({"kind": "scatter", "ref": String(_entry.get("sha256", "")), "spec": shown, "parameters": _parameters.duplicate()})
	_loop.pump()


func _on_reply(_seq: int, envelope: IpcEnvelope) -> void:
	if envelope.type != "res":
		_message = String(envelope.error.get("message", ""))
		return
	_message = ""
	_reply = envelope.result
	_ghost_updates += 1
	if _on_ghost.is_valid():
		_on_ghost.call(_reply, envelope)
