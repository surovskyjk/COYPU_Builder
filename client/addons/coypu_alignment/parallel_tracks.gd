class_name ParallelTracks
extends Node3D
## The tracks drawn beside the design in edit mode (T-178, ADR 0015 §8): the derived parallel tracks that follow the design, and the
## reference a derived design follows. Each is a [TrackCorridor] of its own, built from its own frame table. When a command names one
## of them in its spans, the track is patched through T-174's span path: the frame table is spliced by [DesignPatch] and the track
## chunks the span touches are built again. A track the change names without a span is read again whole. It computes no geometry.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

const SPACING_M := 1.0

var _request := Callable()
var _camera_source := Callable()
var _corridor_factory := Callable()
var _tracks := {}  # alignment id -> {"frames": IpcEnvelope, "table": AlignmentTable, "corridor": Object}
var _patches := 0
var _loads := 0


func _init() -> void:
	name = "ParallelTracks"


func set_request(request: Callable) -> void:
	_request = request


## The camera the tracks' detail levels follow: a Callable that returns the active [Camera3D].
func set_camera_source(source: Callable) -> void:
	_camera_source = source


## Test seam: a Callable `() -> Object` that makes the corridor of a track, an object with `build(id, table)` and
## `rebuild_chunks(table, pages)`. Empty makes a [TrackCorridor].
func set_corridor_factory(factory: Callable) -> void:
	_corridor_factory = factory


## The ids of the tracks shown, sorted.
func ids() -> Array[String]:
	var found: Array[String] = []
	for id: String in _tracks:
		found.append(id)
	found.sort()
	return found


func has_track(id: String) -> bool:
	return _tracks.has(id)


func table(id: String) -> AlignmentTable:
	return _tracks[id]["table"] if _tracks.has(id) else null


func frames(id: String) -> IpcEnvelope:
	return _tracks[id]["frames"] if _tracks.has(id) else null


func corridor(id: String) -> Object:
	return _tracks[id]["corridor"] if _tracks.has(id) else null


## How many span patches and whole reads the tracks have had: the tests read which path a change took.
func patch_count() -> int:
	return _patches


func load_count() -> int:
	return _loads


## The tracks drawn beside the design `design_id`: every design derived from it, directly or through another derived design, then the
## design it is derived from. `references` maps each design's id to the id of the design it follows ("" for one that follows none).
static func companions_of(design_id: String, references: Dictionary) -> Array[String]:
	var found: Array[String] = []
	var queue: Array[String] = [design_id]
	while not queue.is_empty():
		var current: String = queue.pop_front()
		var followers: Array[String] = []
		for id: String in references:
			if String(references[id]) == current and id != design_id and not found.has(id):
				followers.append(id)
		followers.sort()
		for id in followers:
			found.append(id)
			queue.append(id)
	var own := String(references.get(design_id, ""))
	if not own.is_empty() and own != design_id and not found.has(own):
		found.append(own)
	return found


## The spans of `change` (a `document.changed` result) that name the alignment `id`.
static func spans_of(change: Dictionary, id: String) -> Array:
	var found: Array = []
	for span: Dictionary in change.get("spans", []):
		if String(span.get("alignment_id", "")) == id:
			found.append(span)
	return found


## Coroutine. Shows the tracks `wanted` and no other: a track not shown yet is read and built, a track no longer wanted is removed.
## Returns the ids it built.
func show_only(wanted: Array[String]) -> Array[String]:
	for id in ids():
		if not wanted.has(id):
			_remove(id)
	var built: Array[String] = []
	for id in wanted:
		if not _tracks.has(id) and await _load(id):
			built.append(id)
	return built


## Coroutine. Brings the shown tracks to `change`: a track with exactly one span is patched, a track the change names otherwise is
## read again whole, and a removed track goes. The tracks in `skip` (built for this change already) are left as they are.
func apply_change(change: Dictionary, skip: Array[String] = []) -> void:
	var full := bool(change.get("full", false))
	for id in ids():
		if skip.has(id):
			continue
		if (change.get("removed", []) as Array).has(id):
			_remove(id)
			continue
		var spans := spans_of(change, id)
		var named := full or not spans.is_empty()
		for key in ["added", "changed"]:
			named = named or (change.get(key, []) as Array).has(id)
		if not named:
			continue
		var patched := false
		if spans.size() == 1 and not full:
			patched = await patch_span(id, spans[0])
		if not patched and _tracks.has(id):
			await _load(id)


## Removes every track.
func clear() -> void:
	for id in ids():
		_remove(id)


## Coroutine. T-174's span path for the track `id`: the frame table is fetched for the span (and the tail too when the length changed)
## and spliced into the held one, and the track chunks the span touches are built again; when the length changed, every chunk from the
## span's old end on is built again too, since the tail's stations moved. False when a request failed or the chunks no longer match, so
## the caller reads the track whole.
func patch_span(id: String, span: Dictionary) -> bool:
	if not _tracks.has(id):
		return false
	var entry: Dictionary = _tracks[id]
	var low := float(span.get("after_start", span.get("before_start", 0.0)))
	var before_end := float(span.get("before_end", 0.0))
	var after_end := float(span.get("after_end", 0.0))
	var keep_tail := not DesignPatch.changes_length(float(span.get("delta", 0.0)))
	var params := {"alignment_id": id, "spacing_m": SPACING_M, "station_from": low}
	if keep_tail:
		params["station_to"] = after_end
	var fresh: IpcEnvelope = await _request.call("alignment.frame_table", params)
	if fresh == null or fresh.type != "res" or not _tracks.has(id):
		return false
	var patched := DesignPatch.splice(entry["frames"], fresh, low, before_end, keep_tail)
	var patched_table := AlignmentTable.from_envelope(patched)
	var chunks: Array = await Session.fetch_track_mesh_chunks(id)
	var track: Object = entry["corridor"]
	if track.has_method("chunk_count") and _distinct_chunks(chunks) != int(track.call("chunk_count")):
		return false
	var pages: Array = []
	for index in DesignPatch.chunks_overlapping(chunks, low, after_end, INF if keep_tail else before_end):
		var page := await Session.fetch_track_mesh(id, index)
		if page == null:
			return false
		pages.append(page)
	if not _tracks.has(id):
		return false
	entry["frames"] = patched
	entry["table"] = patched_table
	track.call("rebuild_chunks", patched_table, pages)
	_patches += 1
	return true


func _process(_delta: float) -> void:
	if _tracks.is_empty() or not _camera_source.is_valid():
		return
	var found: Variant = _camera_source.call()
	if not (found is Camera3D) or not is_instance_valid(found):
		return
	var at := (found as Camera3D).global_position
	for id: String in _tracks:
		var track: Object = _tracks[id]["corridor"]
		if track.has_method("update_lod"):
			track.call("update_lod", at)


## Coroutine. Reads the whole frame table of `id` and builds its track. A track whose table the backend refuses is removed.
func _load(id: String) -> bool:
	var envelope: IpcEnvelope = await _request.call("alignment.frame_table", {"alignment_id": id, "spacing_m": SPACING_M})
	if envelope == null or envelope.type != "res":
		_remove(id)
		return false
	var loaded := AlignmentTable.from_envelope(envelope)
	var track: Object = _tracks[id]["corridor"] if _tracks.has(id) else _new_corridor(id)
	_tracks[id] = {"frames": envelope, "table": loaded, "corridor": track}
	await track.call("build", id, loaded)
	_loads += 1
	return true


func _new_corridor(id: String) -> Object:
	var track: Object = _corridor_factory.call() if _corridor_factory.is_valid() else TrackCorridor.new()
	if track is Node:
		(track as Node).name = "Track_%s" % id.validate_node_name()
		add_child(track as Node)
	return track


func _remove(id: String) -> void:
	if not _tracks.has(id):
		return
	var track: Object = _tracks[id]["corridor"]
	_tracks.erase(id)
	if track is Node and is_instance_valid(track):
		(track as Node).queue_free()


static func _distinct_chunks(chunks: Array) -> int:
	var seen := {}
	for info: Dictionary in chunks:
		seen[int(info.get("chunk_index", -1))] = true
	return seen.size()
