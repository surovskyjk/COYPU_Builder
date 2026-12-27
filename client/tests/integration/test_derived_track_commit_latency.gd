extends GdUnitTestSuite
## Track mesh latency against the real backend (T-196, acceptance criteria 1 to 3). The Kralupy LandXML is imported into a new project,
## its longest alignment derived into a design, and a 4 m parallel track added beside it. The design is opened in the alignment editor,
## with a real [TrackCorridor] for it and the derived track drawn beside it by [ParallelTracks].
##
## A PI move of the design moves the derived track's stations after its span. The commit counts done once the design's span and the
## derived track's span are drawn; the derived track's chunks after its span keep their meshes, re-keyed by the change in length, and are
## read again in the background. The first test times the cold and the warm load of the imported alignment's whole track, before
## anything else asks the backend for its chunks.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _SPACING_M := 1.0
## Criterion 1: the commit of a PI move, judged by the project's one timing rule ([TimingBudget], as the backend's
## `tests/timing_budget.py`): the median of ten within the limit, and nine in ten within 1.5 times it, since a commit may lose the
## processor to another process on a shared machine; `COYPU_TIMING_SCALE` scales both.
const _COMMIT_LIMIT_MS := 300.0
const _COMMITS := 10
## Criterion 1: the whole derived track equals a full fetch within this time of the commit.
const _REFRESH_LIMIT_MS := 10000.0
## Criterion 3: the cold and the warm load of the Kralupy track.
const _COLD_LOAD_LIMIT_MS := 6000.0
const _WARM_LOAD_LIMIT_MS := 2000.0
const _WARM_LOADS := 10
## Criterion 2: a pick downstream reads the old station plus the change in length to this.
const _PICK_TOLERANCE_M := 1e-6
## A PI move 4 m west (one the design takes, as in T-189's live check), then back, so each commit changes the derived track's length.
const _MOVE_EAST_M := -4.0

var _alignment_id := ""
var _design_id := ""
var _derived_id := ""
var _changes: Array[Dictionary] = []


class FakeCameras extends RefCounted:
	func bind_corridor(_corridor: Object, _table: AlignmentTable) -> void:
		pass

	func update_table(_table: AlignmentTable) -> void:
		pass

	func active_camera() -> Camera3D:
		return null


class FakeMain extends Node:
	var track := TrackCorridor.new()
	var cameras := FakeCameras.new()

	func _init() -> void:
		add_child(track)

	func corridor() -> Object:
		return track

	func camera_manager() -> Object:
		return cameras


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	if (await Backend.request("project.new", {})).type != "res":
		return
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": xml})
	if imported.type != "res":
		return
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		var length := float(entry.get("length", 0.0))
		if not bool(entry.get("design", false)) and length > longest:
			longest = length
			_alignment_id = String(entry.get("alignment_id", ""))
	var derived := await Backend.request("design.derive", {"alignment_id": _alignment_id})
	if derived.type != "res":
		return
	_design_id = String(derived.result.get("design_id", ""))
	var added := await Backend.request("design.add_parallel", {"reference_id": _design_id, "side": 1, "rule": {"d": 4.0}})
	if added.type != "res":
		return
	_derived_id = String(added.result.get("design_id", ""))
	# The editor finds the tracks beside the design among the session's designs.
	Session.set_import_coypu_result({"alignments": [
		{"alignment_id": _design_id, "name": "Design", "mode": "heavy_rail", "design": true},
		{"alignment_id": _derived_id, "name": "Design (left)", "mode": "heavy_rail", "design": true},
	], "runs": []})
	Backend.document_changed.connect(_on_document_changed)


func after() -> void:
	if Backend.document_changed.is_connected(_on_document_changed):
		Backend.document_changed.disconnect(_on_document_changed)
	Session.set_import_coypu_result({"alignments": [], "runs": []})
	Backend.shutdown()


func _on_document_changed(change: Dictionary) -> void:
	_changes.append(change)


func _require_ready() -> bool:
	if _derived_id.is_empty():
		fail("the Kralupy design and its parallel track could not be made")
		return false
	return true


## Criterion 3: the imported alignment's whole track, built by [TrackCorridor] as the application builds it, cold (nothing baked yet)
## and warm (the backend's chunks baked, the client's cache emptied). The cold load runs while the backend still warms up, as a user's
## first import does. It is one sample: the backend keeps a baked track by its content, so only the first load in a process is cold.
func test_the_kralupy_track_loads_cold_within_6_s_and_warm_within_2_s() -> void:
	if not _require_ready():
		return
	var cold := await _load_ms(_alignment_id)
	var warm: Array[float] = []
	for attempt in _WARM_LOADS:
		warm.append(await _load_ms(_alignment_id))
	print("T-196 load of the Kralupy track (%d chunks): cold %.0f ms, warm %s ms" % [
		DesignPatch.chunk_count(await Session.fetch_track_mesh_chunks(_alignment_id)), cold, str(warm)])
	assert_float(cold).append_failure_message("the cold load took %.0f ms" % cold).is_less_equal(TimingBudget.scaled(self, _COLD_LOAD_LIMIT_MS))
	TimingBudget.assert_within_budget(self, warm, _WARM_LOAD_LIMIT_MS, "a warm load of the Kralupy track")


## Coroutine: the time [TrackCorridor] takes to build the whole track of `alignment_id`, with nothing of it in the client's cache.
func _load_ms(alignment_id: String) -> float:
	var table := await Session.fetch_alignment_table(alignment_id)
	assert_object(table).is_not_null()
	Session._track_mesh_pages.erase(alignment_id)
	Session._track_mesh_chunk_lists.erase(alignment_id)
	var corridor := TrackCorridor.new()
	add_child(corridor)
	var started := Time.get_ticks_usec()
	await corridor.build(alignment_id, table)
	var elapsed_ms := float(Time.get_ticks_usec() - started) / 1000.0
	var listed := await Session.fetch_track_mesh_chunks(alignment_id)
	assert_int(corridor.chunk_count()).is_equal(DesignPatch.chunk_count(listed))
	corridor.queue_free()
	await get_tree().process_frame
	return elapsed_ms


## Criteria 1 and 2: ten PI moves of the design, each committed once the design's span and the derived track's span are drawn. At each
## commit the derived track's span equals a full fetch over it, its refresh is still running, and a pick downstream reads the old station
## plus the change in length from the very chunk drawn before the move. Within 10 s the whole derived track, its table and every chunk,
## equals a full fetch.
func test_a_pi_move_commits_once_the_derived_span_is_drawn_and_the_rest_follows_within_10_s() -> void:
	if not _require_ready():
		return
	var main := FakeMain.new()
	add_child(main)
	var world := SubViewport.new()
	add_child(world)
	var editor := AlignmentEditor.new()
	add_child(editor)
	editor.setup(main, world, null)
	assert_bool(await editor.enter(_design_id)).is_true()
	var tracks := editor.parallel_tracks()
	assert_array(tracks.ids()).contains([_derived_id])
	if not tracks.has_track(_derived_id):
		return
	var derived: TrackCorridor = tracks.corridor(_derived_id)
	var pi: Dictionary = (await Backend.request("design.get", {"design_id": _design_id})).result["pis"][1]
	var commits: Array[float] = []
	var refreshes: Array[float] = []
	for attempt in _COMMITS:
		var east := float(pi["e"]) + (_MOVE_EAST_M if attempt % 2 == 0 else 0.0)
		var probe := _downstream_probe(tracks, derived)
		var deferred_before := tracks.deferred_count()
		_changes.clear()
		editor._commit_stages = {}
		editor._commit_started_usec = Time.get_ticks_usec()
		var reply := await Backend.request("design.edit", {
			"design_id": _design_id, "edit": {"kind": "move_pi", "index": 1, "e": east, "n": float(pi["n"])}, "keep_chainage": true})
		assert_str(reply.type).append_failure_message("the move was refused: %s" % str(reply.error)).is_equal("res")
		if reply.type != "res":
			return
		var deadline := Time.get_ticks_msec() + int(_REFRESH_LIMIT_MS)
		while editor._commit_started_usec >= 0 and Time.get_ticks_msec() < deadline:
			await get_tree().process_frame
		var committed_usec := Time.get_ticks_usec()
		commits.append(editor.last_commit_ms())
		print("T-196 commit %d stages: %s" % [attempt, str(editor.last_commit_stages())])
		var span := _span_of(_derived_id)
		assert_bool(span.is_empty()).append_failure_message("the change named no span of the derived track").is_false()
		var delta := float(span.get("delta", 0.0))
		assert_bool(DesignPatch.changes_length(delta)).append_failure_message("the move kept the derived track's length").is_true()
		assert_int(tracks.deferred_count() - deferred_before).append_failure_message("the derived track was not patched by its span").is_equal(1)
		assert_bool(tracks.is_refreshing(_derived_id)).append_failure_message(
			"the derived track's chunks after its span were read before the commit counted done").is_true()
		await _assert_span_equals_a_full_fetch(tracks.frames(_derived_id), span)
		_assert_downstream_is_rekeyed(tracks, derived, probe, delta)
		while tracks.is_refreshing(_derived_id) and Time.get_ticks_msec() < deadline:
			await get_tree().process_frame
		refreshes.append(float(Time.get_ticks_usec() - committed_usec) / 1000.0)
		assert_bool(tracks.is_refreshing(_derived_id)).append_failure_message("the refresh did not end within 10 s").is_false()
		await _assert_track_equals_a_full_fetch(tracks.frames(_derived_id), derived)
		while editor.is_refreshing_tail() and Time.get_ticks_msec() < deadline + int(_REFRESH_LIMIT_MS):
			await get_tree().process_frame
	print("T-196 derived commit: %s ms; refresh ended %s ms after the commit" % [
		str(commits.map(func(ms: float) -> String: return "%.1f" % ms)), str(refreshes.map(func(ms: float) -> String: return "%.0f" % ms))])
	TimingBudget.assert_within_budget(self, commits, _COMMIT_LIMIT_MS, "derived track commit")
	editor.leave()
	editor.queue_free()
	main.queue_free()
	world.queue_free()


## What the probe of criterion 2 holds before a move: a point of the derived track halfway between the span's likely end and the track's
## end, its station as drawn, and the chunk drawn there with its vertices.
func _downstream_probe(tracks: ParallelTracks, derived: TrackCorridor) -> Dictionary:
	var table := tracks.table(_derived_id)
	var station := table.station_start() + 0.75 * (table.station_end() - table.station_start())
	var point := table.position_at(station)
	var picked := tracks.station_at(_derived_id, point)
	for i in derived.chunk_count():
		var drawn := derived.station_range_at(i)
		if drawn[0] <= picked and picked <= drawn[1]:
			return {"point": point, "station": picked, "wrapper": derived.wrapper_at(i), "vertices": _vertices_of(derived.wrapper_at(i))}
	return {"point": point, "station": picked, "wrapper": null, "vertices": []}


## Criterion 2, between the commit and the end of the refresh: the pick at the probe's point reads its old station plus `delta`, and
## the chunk drawn there is the one drawn before the move, re-keyed, with the same vertices.
func _assert_downstream_is_rekeyed(tracks: ParallelTracks, derived: TrackCorridor, probe: Dictionary, delta: float) -> void:
	var picked := tracks.station_at(_derived_id, probe["point"])
	var expected := float(probe["station"]) + delta
	assert_float(absf(picked - expected)).append_failure_message(
		"the pick downstream read %.9f, not the old station %.9f plus the change in length %.9f" % [picked, probe["station"], delta]
	).is_less_equal(_PICK_TOLERANCE_M)
	var wrapper: Node3D = probe["wrapper"]
	assert_object(wrapper).is_not_null()
	assert_bool(is_instance_valid(wrapper) and wrapper.get_parent() == derived).append_failure_message(
		"the chunk drawn downstream before the move is no longer drawn").is_true()
	if not is_instance_valid(wrapper):
		return
	var at := -1
	for i in derived.chunk_count():
		if derived.wrapper_at(i) == wrapper:
			at = i
	assert_bool(at >= 0 and derived.is_stale_at(at)).append_failure_message("the chunk downstream was not re-keyed").is_true()
	assert_array(_vertices_of(wrapper)).is_equal(probe["vertices"])


## Criterion 1 at the commit: the rows of the derived track's drawn table from the span's start to its new end equal a full fetch over
## that range, bit for bit.
func _assert_span_equals_a_full_fetch(drawn: IpcEnvelope, span: Dictionary) -> void:
	var low := float(span["after_start"])
	var high := float(span["after_end"])
	var fresh := await Backend.request("alignment.frame_table", {
		"alignment_id": _derived_id, "spacing_m": _SPACING_M, "station_from": low, "station_to": high})
	assert_str(fresh.type).is_equal("res")
	var fresh_stations: PackedFloat32Array = fresh.blobs["station"]
	var stations: PackedFloat32Array = drawn.blobs["station"]
	var first := stations.find(fresh_stations[0])
	assert_int(first).append_failure_message("the drawn table has no row at the span's first station").is_greater_equal(0)
	var rows := stations.size()
	for key: String in fresh.blobs:
		var blob: Variant = drawn.blobs.get(key)
		var width: int = blob.size() / rows
		var part: Variant = blob.slice(first * width, (first + fresh_stations.size()) * width)
		assert_bool(part == fresh.blobs[key]).append_failure_message(
			"the drawn %s over the derived span differs from a full fetch" % key).is_true()


## Criterion 1 after the refresh: the drawn table equals a full fetch bit for bit, and the corridor draws exactly the chunks of the chunk
## list, each with the vertices, indices, tile origin and stations of a full fetch, and no re-keyed chunk is left.
func _assert_track_equals_a_full_fetch(drawn: IpcEnvelope, derived: TrackCorridor) -> void:
	var full := await Backend.request("alignment.frame_table", {"alignment_id": _derived_id, "spacing_m": _SPACING_M})
	for key: String in full.blobs:
		assert_bool(drawn.blobs.get(key) == full.blobs[key]).append_failure_message(
			"the derived track's drawn %s differs from a full fetch" % key).is_true()
	var params := {"alignment_id": _derived_id, "chunk_length_m": TrackCorridor.CHUNK_LENGTH_M, "spacing_m": TrackCorridor.FRAME_SPACING_M}
	var listing := params.duplicate()
	listing["metadata_only"] = true
	var chunks: Array = (await Backend.request("alignment.track_mesh", listing)).result.get("chunks", [])
	var count := DesignPatch.chunk_count(chunks)
	assert_int(derived.stale_count()).is_equal(0)
	assert_array(Array(derived.chunk_indices())).is_equal(range(count))
	var every: Array[int] = []
	every.assign(range(count))
	for batch: Array in DesignPatch.track_batches(chunks, every, AlignmentEditor.TRACK_PAGE_BYTES):
		var request := params.duplicate()
		request["chunk_indices"] = batch
		var page := await Backend.request("alignment.track_mesh", request)
		for index: int in batch:
			var wrapper := derived.wrapper_at(index)
			for child in wrapper.get_children():
				if not (child is TrackChunk):
					continue
				var suffix := "%d_%s" % [index, (child as TrackChunk).surface()]
				var arrays := ((child.get_node("Mesh") as MeshInstance3D).mesh as ArrayMesh).surface_get_arrays(0)
				assert_bool(arrays[Mesh.ARRAY_VERTEX] == page.blobs["vertices_%s" % suffix]).append_failure_message(
					"chunk %d's %s vertices differ from a full fetch" % [index, (child as TrackChunk).surface()]).is_true()
				assert_bool(arrays[Mesh.ARRAY_INDEX] == page.blobs["indices_%s" % suffix]).is_true()
				var info: Dictionary = page.result["chunks"].filter(func(entry: Dictionary) -> bool:
					return int(entry["chunk_index"]) == index and entry["surface"] == (child as TrackChunk).surface())[0]
				var origin: Array = info["tile_origin"]
				# The tile origin is base-relative; the chunk is drawn under the render origin (T-233, F171).
				assert_vector((child as TrackChunk).position).is_equal(Origin.local_of(Origin.anchor_of(origin)))
				assert_float((child as TrackChunk).station_start()).is_equal(float(info["station_start"]))
				assert_float((child as TrackChunk).station_end()).is_equal(float(info["station_end"]))


func _vertices_of(wrapper: Node3D) -> Array:
	var found: Array = []
	for child in wrapper.get_children():
		if child is TrackChunk:
			found.append(((child.get_node("Mesh") as MeshInstance3D).mesh as ArrayMesh).surface_get_arrays(0)[Mesh.ARRAY_VERTEX])
	return found


func _span_of(id: String) -> Dictionary:
	for change in _changes:
		for span: Dictionary in change.get("spans", []):
			if String(span.get("alignment_id", "")) == id:
				return span
	return {}
