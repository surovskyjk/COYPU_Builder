class_name ParallelTracks
extends Node3D
## The tracks drawn beside the design in edit mode (T-178, ADR 0015 §8): the derived parallel tracks that follow the design, and the
## reference a derived design follows. Each is a [TrackCorridor] of its own, built from its own frame table. When a command names one
## of them in its spans, the track is patched through T-174's span path: the frame table is spliced by [DesignPatch] and the track
## chunks the span touches are built again. A track the change names without a span is read again whole. It computes no geometry.
##
## When the span moved the stations after it (T-196), only the span is drawn again before the commit counts done: the track chunks after
## it keep their meshes and are re-keyed by the change in length, and they are read again afterwards, in T-185's pages and within its
## budget per frame ([method _refresh_tail]). A newer change of the track, or one the generation source counts, supersedes that refresh.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## Emitted when the deferred refresh of a track ends with the track drawn as a full fetch draws it (T-196); not when it was superseded.
signal tail_refreshed(id: String)
## Emitted when a span patch's own chunk requests are in ([method _fetch_span_pages]).
signal _span_pages_step

const SPACING_M := 1.0

var _request := Callable()
var _camera_source := Callable()
var _corridor_factory := Callable()
var _tracks := {}  # alignment id -> {"frames": IpcEnvelope, "table": AlignmentTable, "corridor": Object}
var _patches := 0
var _loads := 0
var _generation_source := Callable()
var _serials := {}  # alignment id -> the count of patches and reads of the track: a newer one supersedes a refresh (T-196)
var _deferred := 0
var _prefetched := {}  # alignment id -> the span and the requests a change's arrival started for it ([method prefetch])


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


## The generation counter of T-185's tail refresh (T-196): a Callable `() -> int`. A refresh of a track ends, applying nothing more,
## once the counter moves on, as the editor's own tail refresh does.
func set_generation_source(source: Callable) -> void:
	_generation_source = source


## Whether the deferred refresh of the track `id` is running ([method _refresh_tail]).
func is_refreshing(id: String) -> bool:
	return _tracks.has(id) and bool(_tracks[id].get("refreshing", false))


## Whether the deferred refresh of any track is running.
func is_refreshing_any() -> bool:
	for id: String in _tracks:
		if bool(_tracks[id].get("refreshing", false)):
			return true
	return false


## How many span patches deferred the chunks after their span (T-196).
func deferred_count() -> int:
	return _deferred


## The station of the track `id` at `point` (Godot axes), as the track is drawn: a re-keyed chunk reads its new station (T-196). NAN
## when the track is not shown, or its corridor cannot tell.
func station_at(id: String, point: Vector3) -> float:
	if not _tracks.has(id):
		return NAN
	var track: Object = _tracks[id]["corridor"]
	return float(track.call("station_at", point)) if track.has_method("station_at") else NAN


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


## Starts the requests of the deferred span patch ([method _patch_deferred]) of every shown track that `change` names by one span that
## moves the stations after it, as the change arrives (T-196): they run beside the design's own, and [method apply_change] takes their
## replies. The refresh of each such track is superseded at once, so its chunks stay as the requests were planned against.
func prefetch(change: Dictionary) -> void:
	_prefetched.clear()
	if bool(change.get("full", false)):
		return
	for id in ids():
		var spans := spans_of(change, id)
		if spans.size() != 1 or not DesignPatch.changes_length(float(spans[0].get("delta", 0.0))):
			continue
		if not (_tracks[id]["corridor"] as Object).has_method("rekey"):
			continue
		_supersede(id)
		_prefetched[id] = {"span": spans[0], "job": _start_span_fetch(id, spans[0])}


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
	_supersede(id)
	var low := float(span.get("after_start", span.get("before_start", 0.0)))
	var before_end := float(span.get("before_end", 0.0))
	var after_end := float(span.get("after_end", 0.0))
	var keep_tail := not DesignPatch.changes_length(float(span.get("delta", 0.0)))
	if not keep_tail and (entry["corridor"] as Object).has_method("rekey"):
		return await _patch_deferred(id, span)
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


## Coroutine. T-196's span path for a span that moved the stations after it: the frame table is fetched for the span alone and the
## chunks for the span and up to the first chunk kept (the chunk list's, by `chunk_indices`), both at once. Then the chunks after the
## span are re-keyed by the change in length and the span's chunks built; the chunks after them are read again by [method _refresh_tail],
## started without `await`. False when a request failed, so the caller reads the track whole.
func _patch_deferred(id: String, span: Dictionary) -> bool:
	var entry: Dictionary = _tracks[id]
	var track: Object = entry["corridor"]
	var token := _token(id)
	var low := float(span.get("after_start", span.get("before_start", 0.0)))
	var before_end := float(span.get("before_end", 0.0))
	var delta := float(span.get("delta", 0.0))
	var started: Dictionary = _prefetched.get(id, {})
	_prefetched.erase(id)
	var job: Dictionary = started["job"] if not started.is_empty() and started["span"] == span else _start_span_fetch(id, span)
	while not (bool(job["done"]) and bool(job["fresh_done"])):
		await _span_pages_step
	# A newer change does not stop the span patch, which the next change's span starts from; only the refresh after it is superseded.
	if not _tracks.has(id) or _tracks[id]["corridor"] != track:
		return false
	var fresh: IpcEnvelope = job["fresh"]
	if fresh == null or fresh.type != "res" or job["pages"] == null:
		return false
	var patched := DesignPatch.splice_shifted(entry["frames"], fresh, low, before_end, delta)
	var patched_table := AlignmentTable.from_envelope(patched)
	entry["frames"] = patched
	entry["table"] = patched_table
	track.call("rekey", low, before_end, delta)
	track.call("rebuild_chunks", patched_table, job["pages"])
	_patches += 1
	_deferred += 1
	var chunks: Array = job["chunks"]
	var fetched: Array[int] = job["fetched"]
	var tail := _tail_of(chunks, fetched, track.call("stale_ranges"))
	_refresh_tail(id, token, chunks, tail, low)
	return true


## Starts the requests of a deferred span patch of the track `id` for `span`, and returns the job they fill: the frame table over the
## span, and the chunks from the span's start, or the start of the first chunk it removes, up to the first chunk it keeps
## ([method TrackCorridor.rekey_plan]).
func _start_span_fetch(id: String, span: Dictionary) -> Dictionary:
	var track: Object = _tracks[id]["corridor"]
	var low := float(span.get("after_start", span.get("before_start", 0.0)))
	var after_end := float(span.get("after_end", 0.0))
	var delta := float(span.get("delta", 0.0))
	var plan: PackedFloat64Array = track.call("rekey_plan", low, float(span.get("before_end", 0.0)))
	# From the span's start, or from the start of the first chunk the patch removes: a chunk that ends there stays.
	var from := low if plan[0] >= low else plan[0] + TrackCorridor.STATION_EPS_M
	var to := INF if is_inf(plan[1]) else maxf(after_end, plan[1] + delta - TrackCorridor.STATION_EPS_M)
	var job := {"done": false, "chunks": [], "fetched": [], "pages": null, "fresh_done": false, "fresh": null}
	_fetch_span_pages(id, job, from, to)
	_fetch_span_rows(id, job, low, after_end)
	return job


## Coroutine, started without `await` by [method _start_span_fetch]: the frame table of the track `id` over `low`..`high`.
func _fetch_span_rows(id: String, job: Dictionary, low: float, high: float) -> void:
	var params := {"alignment_id": id, "spacing_m": SPACING_M, "station_from": low, "station_to": high}
	job["fresh"] = await _request.call("alignment.frame_table", params)
	job["fresh_done"] = true
	_span_pages_step.emit()


## Coroutine, started without `await` by [method _start_span_fetch]: the chunk list after the change, then the chunks that overlap
## `from`..`to` in requests of at most [constant AlignmentEditor.TRACK_PAGE_BYTES]. Fills `job` and marks it done.
func _fetch_span_pages(id: String, job: Dictionary, from: float, to: float) -> void:
	var params := {"alignment_id": id, "chunk_length_m": TrackCorridor.CHUNK_LENGTH_M, "spacing_m": TrackCorridor.FRAME_SPACING_M}
	var listing := params.duplicate()
	listing["metadata_only"] = true
	var listed: IpcEnvelope = await _request.call("alignment.track_mesh", listing)
	if listed != null and listed.type == "res":
		var chunks: Array = listed.result.get("chunks", [])
		var fetched := DesignPatch.chunks_overlapping(chunks, from, to)
		var pages: Array = []
		var failed := false
		for batch: Array in DesignPatch.track_batches(chunks, fetched, AlignmentEditor.TRACK_PAGE_BYTES):
			var request := params.duplicate()
			request["chunk_indices"] = batch
			var page: IpcEnvelope = await _request.call("alignment.track_mesh", request)
			if page == null or page.type != "res":
				failed = true
				break
			pages.append(page)
		if not failed:
			job["chunks"] = chunks
			job["fetched"] = fetched
			job["pages"] = pages
	job["done"] = true
	_span_pages_step.emit()


## The chunks of the chunk list `chunks` a deferred refresh reads again: every chunk after the last one `fetched`, and every chunk that
## overlaps one of the re-keyed chunks' ranges `stale`, but none of `fetched`. Sorted.
static func _tail_of(chunks: Array, fetched: Array[int], stale: Array) -> Array[int]:
	var last := -1
	for index in fetched:
		last = maxi(last, index)
	var tail: Array[int] = []
	for index in DesignPatch.chunk_count(chunks):
		if index > last and not fetched.has(index):
			tail.append(index)
	for part: PackedFloat64Array in stale:
		for index in DesignPatch.chunks_overlapping(chunks, part[0], part[1]):
			if not fetched.has(index) and not tail.has(index):
				tail.append(index)
	tail.sort()
	return tail


## Coroutine, started without `await` once a deferred span patch is drawn (T-196): reads the frame table again from the span's start
## `low` to the end, so the table equals a full fetch, then the chunks `tail` of the chunk list `chunks`, in requests of at most
## [constant AlignmentEditor.TAIL_PAGE_BYTES] sent one after another, and builds them from the frame after each reply arrived, within
## the frame budget all track builds share ([method TrackCorridor.frame_budget_left]). A re-keyed chunk goes once the new chunks cover
## it, and the last of them at the end. A newer change of the track, its removal, or a move of the generation source supersedes the refresh: it applies nothing
## more.
func _refresh_tail(id: String, token: Dictionary, chunks: Array, tail: Array[int], low: float) -> void:
	var entry: Dictionary = _tracks[id]
	var track: Object = entry["corridor"]
	entry["refreshing"] = true
	var fresh: IpcEnvelope = await _request.call("alignment.frame_table", {"alignment_id": id, "spacing_m": SPACING_M, "station_from": low})
	if _superseded(id, token):
		_stop(id, token)
		return
	if fresh == null or fresh.type != "res":
		entry["refreshing"] = false
		return
	var full := DesignPatch.splice(entry["frames"], fresh, low, INF, false)
	var table := AlignmentTable.from_envelope(full)
	entry["frames"] = full
	entry["table"] = table
	var batches := DesignPatch.track_batches(chunks, tail, AlignmentEditor.TAIL_PAGE_BYTES)
	var pages: Array = []
	_fetch_tail_pages(id, token, batches, pages)
	for b in batches.size():
		while pages.size() <= b:
			await get_tree().process_frame
			if _superseded(id, token):
				_stop(id, token)
				return
		var page: IpcEnvelope = pages[b]
		if page == null or page.type != "res":
			entry["refreshing"] = false
			return
		for chunk_index: int in batches[b]:
			while not TrackCorridor.frame_budget_left():
				await get_tree().process_frame
				if _superseded(id, token):
					_stop(id, token)
					return
			var started := Time.get_ticks_usec()
			track.call("rebuild_chunk", table, page, chunk_index)
			TrackCorridor.charge_frame_budget(Time.get_ticks_usec() - started)
			track.call("drop_covered_stale")
	track.call("drop_stale")
	track.call("rebuild_chunks", table, [], DesignPatch.chunk_count(chunks))
	entry["refreshing"] = false
	tail_refreshed.emit(id)


## Coroutine, started without `await` by [method _refresh_tail]: sends the requests of `batches` one after another and appends each reply
## to `pages`; it stops after a failed reply, and once the refresh is superseded.
func _fetch_tail_pages(id: String, token: Dictionary, batches: Array, pages: Array) -> void:
	var params := {"alignment_id": id, "chunk_length_m": TrackCorridor.CHUNK_LENGTH_M, "spacing_m": TrackCorridor.FRAME_SPACING_M}
	for batch: Array in batches:
		var request := params.duplicate()
		request["chunk_indices"] = batch
		var page: IpcEnvelope = await _request.call("alignment.track_mesh", request)
		if _superseded(id, token):
			return
		pages.append(page)
		if page == null or page.type != "res":
			return


## Supersedes the refresh of the track `id`, if one runs: a newer change of it, a read or its removal makes the refresh stale.
func _supersede(id: String) -> void:
	_serials[id] = int(_serials.get(id, 0)) + 1
	if _tracks.has(id):
		_tracks[id]["refreshing"] = false


## What a refresh of the track `id` started now is superseded by: the track's own count and the generation source's.
func _token(id: String) -> Dictionary:
	return {"serial": int(_serials.get(id, 0)), "generation": _generation(), "corridor": _tracks[id]["corridor"]}


## Marks the refresh of `token` ended when it was superseded by the generation source, not by a newer refresh of the track, which
## marks its own.
func _stop(id: String, token: Dictionary) -> void:
	if _tracks.has(id) and _tracks[id]["corridor"] == token["corridor"] and int(_serials.get(id, 0)) == int(token["serial"]):
		_tracks[id]["refreshing"] = false


func _superseded(id: String, token: Dictionary) -> bool:
	if not _tracks.has(id) or _tracks[id]["corridor"] != token["corridor"]:
		return true
	return int(_serials.get(id, 0)) != int(token["serial"]) or _generation() != int(token["generation"])


func _generation() -> int:
	return int(_generation_source.call()) if _generation_source.is_valid() else 0


## Coroutine. Reads the whole frame table of `id` and builds its track. A track whose table the backend refuses is removed.
func _load(id: String) -> bool:
	_supersede(id)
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
	if track is TrackCorridor:
		(track as TrackCorridor).follow_sections()
	return track


func _remove(id: String) -> void:
	if not _tracks.has(id):
		return
	_supersede(id)
	var track: Object = _tracks[id]["corridor"]
	_tracks.erase(id)
	if track is Node and is_instance_valid(track):
		(track as Node).queue_free()


static func _distinct_chunks(chunks: Array) -> int:
	var seen := {}
	for info: Dictionary in chunks:
		seen[int(info.get("chunk_index", -1))] = true
	return seen.size()
