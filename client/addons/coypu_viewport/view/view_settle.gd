class_name ViewSettle
extends Node
## Whether the 3D view has settled (T-235 Part A, ADR 0025 §5): nothing streaming and nothing waiting to be built. Real-time output and the
## capture driver wait for it before a frame is captured.
##
## A source is any object with `settled() -> bool` and `settle_name() -> String`: the terrain, context and base map fields, the track
## corridor, the corridor surfaces, the object layer, the structure meshes, the junction layer and the swept meshes. `main.gd` registers
## each of them. A source that is freed leaves the list by itself, so a base map layer freed with its source needs no call.
##
## The terrain field's own `settled()` is false while it shows no tile, which the capture driver relies on once it has imported terrain.
## A view with no terrain to show has nothing of it to wait for, so [method terrain_settled] reads the field for this list.
##
## [method wait_settled] returns only after two consecutive settled frames: a camera move starts its requests in the next `_process`, so
## one settled frame right after a move proves nothing.

## The message key of a capture that failed because the view did not settle; `{names}` lists what was still loading.
const NOT_SETTLED_KEY := "output.not_settled"
const DEFAULT_TIMEOUT_S := 10.0
## The consecutive settled frames [method wait_settled] needs.
const SETTLED_FRAMES := 2

var _sources: Array = []  # untyped: a freed source stays readable until it is pruned
## Test seams: the frame wait (a coroutine, awaited once per frame) and the clock in seconds. Invalid Callables use the scene tree's
## process frame and the engine's clock.
var _frame_wait := Callable()
var _clock := Callable()


## Registers `source` and returns true. A source registered twice counts once; an object without the two methods is refused (false).
func register(source: Object) -> bool:
	if source == null or not source.has_method("settled") or not source.has_method("settle_name"):
		return false
	if not _sources.has(source):
		_sources.append(source)
	return true


## Forgets `source`; one that was never registered is ignored.
func unregister(source: Object) -> void:
	_sources.erase(source)


## The sources registered and still alive, in the order they were registered.
func sources() -> Array:
	_prune()
	return _sources.duplicate()


## Test seams (see [member _frame_wait] and [member _clock]).
func use_seams(frame_wait: Callable, clock: Callable = Callable()) -> void:
	_frame_wait = frame_wait
	_clock = clock


## True when every registered source is settled.
func settled() -> bool:
	return pending().is_empty()


## The names of the sources that are not settled, in the order they were registered.
func pending() -> PackedStringArray:
	_prune()
	var names := PackedStringArray()
	for source: Variant in _sources:
		var done := terrain_settled(source as TerrainField) if source is TerrainField else bool(source.call("settled"))
		if not done:
			names.append(String(source.call("settle_name")))
	return names


## Coroutine. Waits until the view has been settled for [constant SETTLED_FRAMES] consecutive frames: returns `{ok: true}`, or
## `{ok: false, pending: [...]}` with the names still loading once `timeout_s` has passed.
func wait_settled(timeout_s: float = DEFAULT_TIMEOUT_S) -> Dictionary:
	var deadline := _now_s() + maxf(0.0, timeout_s)
	var streak := 0
	while true:
		await _next_frame()
		var names := pending()
		streak = streak + 1 if names.is_empty() else 0
		if streak >= SETTLED_FRAMES:
			return {"ok": true}
		# A view settled on its last frame before the deadline gets the frame that may confirm it.
		if _now_s() >= deadline and not names.is_empty():
			return {"ok": false, "pending": Array(names)}
	return {"ok": false, "pending": []}


## Whether the terrain field `field` has settled for real-time output: [method TerrainField.settled_where_loadable] (every selected tile
## shown, or with nothing to load: the camera outside the terrain's extent, T-235 B), or nothing in flight and no terrain to show (a listing
## without tiles, or no listing in a project without terrain).
static func terrain_settled(field: TerrainField) -> bool:
	if field.settled_where_loadable():
		return true
	if field.pending_count() > 0:
		return false
	if field.revision() >= 0:
		for level: Variant in field.lists():
			if not (field.lists()[level] as Dictionary).is_empty():
				return false
		return true
	for source: Dictionary in Session.sources():
		if String(source.get("kind", "")) == "terrain":
			return false
	return true


## The failure of a capture whose view did not settle: `{ok: false, key, args: {names}, message, pending}`, the message filled from the
## key's template through [Messages].
static func not_settled(names: Array) -> Dictionary:
	var shown := PackedStringArray()
	for name: Variant in names:
		shown.append(source_title(String(name)))
	var args := {"names": ", ".join(shown)}
	var template := TranslationServer.translate("The view did not settle in time; still loading: {names}")
	return {
		"ok": false, "key": NOT_SETTLED_KEY, "args": args, "pending": names.duplicate(),
		"message": Messages.text(NOT_SETTLED_KEY, args, Messages.fill(template, args)),
	}


## The title a source's name shows under in a message; an unknown name is shown as it is.
static func source_title(name: String) -> String:
	match name:
		"terrain":
			return TranslationServer.translate("terrain")
		"context":
			return TranslationServer.translate("context")
		"basemap":
			return TranslationServer.translate("base map")
		"track":
			return TranslationServer.translate("track")
		"corridor":
			return TranslationServer.translate("corridor")
		"objects":
			return TranslationServer.translate("objects")
		"structures":
			return TranslationServer.translate("structures")
		"junctions":
			return TranslationServer.translate("junctions")
		"swept":
			return TranslationServer.translate("platform sections")
		"pointclouds":
			return TranslationServer.translate("point clouds")
		"realitymeshes":
			return TranslationServer.translate("photogrammetric meshes")
	return name


func _prune() -> void:
	for index in range(_sources.size() - 1, -1, -1):
		var source: Variant = _sources[index]
		if not is_instance_valid(source) or (source is Node and (source as Node).is_queued_for_deletion()):
			_sources.remove_at(index)


func _next_frame() -> void:
	if _frame_wait.is_valid():
		await _frame_wait.call()
	else:
		await get_tree().process_frame


func _now_s() -> float:
	if _clock.is_valid():
		return float(_clock.call())
	return Time.get_ticks_msec() / 1000.0
