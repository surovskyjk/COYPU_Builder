extends GdUnitTestSuite
## The alignment editor's call sites (T-174 round 2): the patch after a committed edit, Esc during a drag, and the warning redraw of a
## refused preview. The backend is a fake: a design with three PIs and a frame table of 101 rows from station 0 to 100, whose rows
## between 40 and 60 change when the design is at version 2. The table, and the track's chunks of 25 m, run to `_length`, which a test
## changes to shorten or lengthen the design.

const _DESIGN := "design-1"
const _LIBRARY_SHA := "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

var _version := 1
var _revision := 1
var _calls: Array[String] = []
var _sent: Array = []
var _e0 := 0.0
var _n0 := 0.0
var _length := 100.0
## The fake's chunks whose middle station is at or after `_shift_from` have their tile origin moved by `_shift`: the stations after an
## edited span moved, so those chunks' geometry is another after the edit.
var _shift := 0.0
var _shift_from := INF
## The `alignment.track_mesh` geometry requests, each with whether the commit had reached its `section` mark when it was sent.
var _track_requests: Array = []
var _editor: AlignmentEditor


class FakeCorridor extends RefCounted:
	var rebuilt: Array = []
	var chunk_counts: Array[int] = []
	var build_frames := 0

	func build(_alignment_id: String, _table: AlignmentTable, _chunk_length_m: float = 250.0) -> void:
		for _frame in build_frames:
			await (Engine.get_main_loop() as SceneTree).process_frame

	func rebuild_chunks(_table: AlignmentTable, envelopes: Array, chunk_count: int = -1) -> void:
		rebuilt.append(envelopes)
		chunk_counts.append(chunk_count)

	func rebuild_chunk(_table: AlignmentTable, envelope: IpcEnvelope, _chunk_index: int) -> void:
		rebuilt.append([envelope])


## A real corridor whose full build reads the test's fake backend: the chunk list, then every chunk in one `chunk_indices` request.
class LocalCorridor extends TrackCorridor:
	var backend: Callable
	var builds := 0
	## The fake revision each reply applied here was asked for at, in the order they were applied.
	var applied: Array[int] = []

	func rebuild_chunks(table: AlignmentTable, envelopes: Array, chunk_count: int = -1) -> void:
		for envelope: IpcEnvelope in envelopes:
			applied.append(int(envelope.result.get("revision", -1)))
		super(table, envelopes, chunk_count)

	func rebuild_chunk(table: AlignmentTable, envelope: IpcEnvelope, chunk_index: int) -> void:
		applied.append(int(envelope.result.get("revision", -1)))
		super(table, envelope, chunk_index)

	func build(alignment_id: String, table: AlignmentTable, _chunk_length_m: float = TrackCorridor.CHUNK_LENGTH_M) -> void:
		builds += 1
		_clear()
		_alignment_id = alignment_id
		var listed: IpcEnvelope = await backend.call("alignment.track_mesh", {"alignment_id": alignment_id, "metadata_only": true})
		var every: Array = range(DesignPatch.chunk_count(listed.result.get("chunks", [])))
		var reply: IpcEnvelope = await backend.call("alignment.track_mesh", {"alignment_id": alignment_id, "chunk_indices": every})
		rebuild_chunks(table, [reply])


class FakeCameras extends RefCounted:
	var camera: Camera3D
	var binds := 0
	var table_updates := 0

	func bind_corridor(_corridor: Object, _table: AlignmentTable) -> void:
		binds += 1

	func update_table(_table: AlignmentTable) -> void:
		table_updates += 1

	func active_camera() -> Camera3D:
		return camera


class FakeMain extends Node:
	var corridor_stub := FakeCorridor.new()
	var real_corridor: LocalCorridor = null
	var cameras := FakeCameras.new()

	func corridor() -> Object:
		return real_corridor if real_corridor != null else corridor_stub

	func camera_manager() -> Object:
		return cameras


## gdUnit4 runs every test of a file on one instance: the state of the test before is cleared here.
func before_test() -> void:
	_version = 1
	_revision = 1
	_calls.clear()
	_sent.clear()
	_e0 = 0.0
	_n0 = 0.0
	_length = 100.0
	_shift = 0.0
	_shift_from = INF
	_track_requests.clear()
	_editor = null


func _ok(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = result
	envelope.blobs = blobs
	return envelope


func _fail(message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": "E_BAD_PARAMS", "message": message}
	return envelope


func _design_get() -> IpcEnvelope:
	return _ok({
		"design_id": _DESIGN, "revision": _revision, "status": "existing", "keep_chainage_default": true,
		"pis": [
			{"e": _e0, "n": _n0, "radius": null, "entry": null, "exit": null, "locks": []},
			{"e": _e0 + 50.0, "n": _n0, "radius": 400.0, "entry": null, "exit": null, "locks": []},
			{"e": _e0 + 100.0, "n": _n0, "radius": null, "entry": null, "exit": null, "locks": []},
		],
		"vpis": [], "cant": [], "pi_info": [], "vpi_info": [], "issues": [],
	}, {"pi_position": PackedVector3Array([Vector3(0, 0, 0), Vector3(50, 0, 0), Vector3(100, 0, 0)])})


## The rows of the fake table at `version` whose station lies in [low, high], as the backend gives them.
func _table_reply(version: int, low: float, high: float) -> IpcEnvelope:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	var roll := PackedFloat32Array()
	var segment := PackedInt32Array()
	for index in int(_length) + 1:
		var station := float(index)
		if station < low or station > high:
			continue
		var lifted := version == 2 and station >= 40.0 and station <= 60.0
		stations.append(station)
		positions.append(Vector3(station, 0.1 * station + (5.0 if lifted else 0.0), 0.0))
		rotation.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		roll.append(0.25 if lifted else 0.0)
		segment.append(0)
	var blobs := {
		"station": stations, "position": positions, "rotation": rotation, "roll": roll,
		"pitch": PackedFloat32Array(stations), "cant_mm": PackedFloat32Array(stations),
		"curvature": PackedFloat32Array(stations), "gradient": PackedFloat32Array(stations),
		"elevation": PackedFloat32Array(stations), "segment_index": segment,
	}
	var count := stations.size()
	return _ok({
		"alignment_id": _DESIGN, "row_count": count,
		"station_start": stations[0] if count > 0 else 0.0,
		"station_end": stations[count - 1] if count > 0 else 0.0,
	}, blobs)


## The fake backend: a coroutine, as `Backend.request` is.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	var asked_at := _revision
	if method == "alignment.track_mesh" and not bool(params.get("metadata_only", false)):
		var committed := _editor != null and _editor.last_commit_stages().has("section")
		_track_requests.append({"chunk_indices": params.get("chunk_indices", []), "after_section": committed})
	await get_tree().process_frame
	_calls.append(method)
	match method:
		"design.preview":
			return _feasible_preview(int(params.get("seq", 0)))
		"design.get":
			return _design_get()
		"alignment.frame_table":
			return _table_reply(_version, float(params.get("station_from", 0.0)), float(params.get("station_to", INF)))
		"design.edit":
			return _ok({"design_id": _DESIGN, "revision": _revision, "status": "modified"})
		"alignment.track_mesh":
			return _track_reply(params, asked_at)
	return _fail("unknown method %s" % method)


## The fake track: chunks of 25 m over the table, four for its 100 m, the last ending at `_length`. The chunk list names them all; a
## request names its chunks by `chunk_indices` (T-185) or `chunk_index`, and gets each surface as triangles: 3 vertices in an even
## chunk, 6 in an odd one.
func _track_reply(params: Dictionary, asked_at: int = -1) -> IpcEnvelope:
	var listing := bool(params.get("metadata_only", false))
	var wanted: Array = params.get("chunk_indices", [params.get("chunk_index", -1)])
	var chunks: Array = []
	var blobs := {}
	for index in ceili(_length / 25.0):
		if not listing and not wanted.has(index):
			continue
		var count := 3 * (1 + index % 2)
		for surface in ["rail_left", "rail_right", "ballast"]:
			chunks.append({
				"chunk_index": index, "surface": surface, "station_start": 25.0 * index,
				"station_end": minf(25.0 * (index + 1), _length), "tile_origin": [25.0 * index, 0.0, _shift if 25.0 * index + 12.5 >= _shift_from else 0.0],
				"vertex_count": count, "index_count": count,
			})
			if listing:
				continue
			var vertices := PackedVector3Array()
			var normals := PackedVector3Array()
			var triangles := PackedInt32Array()
			for v in count:
				vertices.append(Vector3(float(v), 0.0, float(v % 2)))
				normals.append(Vector3.UP)
				triangles.append(v)
			var suffix := "%d_%s" % [index, surface]
			blobs["vertices_" + suffix] = vertices
			blobs["normals_" + suffix] = normals
			blobs["uvs_" + suffix] = PackedFloat32Array(range(2 * count))
			blobs["indices_" + suffix] = triangles
	return _ok({"alignment_id": _DESIGN, "chunks": chunks, "revision": asked_at}, blobs)


## The `alignment.track_mesh` requests sent since `from` that asked for geometry, not the chunk list.
func _track_page_requests(from: int = 0) -> Array:
	var found: Array = []
	for index in range(from, _sent.size()):
		var sent: Dictionary = _sent[index]
		if sent["method"] == "alignment.track_mesh" and not bool(sent["params"].get("metadata_only", false)):
			found.append(sent["params"])
	return found


func _edit_count() -> int:
	return _calls.count("design.edit")


var _main: FakeMain


func _entered_editor(camera: Camera3D = null, world: SubViewport = null, real_corridor: bool = false) -> AlignmentEditor:
	var editor := AlignmentEditor.new()
	_editor = editor
	add_child(editor)
	auto_free(editor)
	if world == null:
		world = SubViewport.new()
		add_child(world)
		auto_free(world)
	var main := FakeMain.new()
	main.cameras.camera = camera
	_main = main
	add_child(main)
	auto_free(main)
	if real_corridor:
		main.real_corridor = _local_corridor()
	editor.setup(main, world, null)
	editor.set_request_override(Callable(self, "_fake"))
	assert_bool(await editor.enter(_DESIGN)).is_true()
	return editor


func _feasible_preview(seq: int) -> IpcEnvelope:
	var envelope := _ok({"seq": seq, "feasible": true, "issues": [], "length_m": 100.0, "delta_m": 0.0},
		{"position": PackedVector3Array([Vector3(0, 0, 0), Vector3(10, 0, 0), Vector3(20, 0, 0)])})
	return envelope


func _refused_preview(seq: int, sentence: String) -> IpcEnvelope:
	return _ok({"seq": seq, "feasible": false,
		"issues": [{"element": "PI", "index": 1, "severity": "error", "sentence": sentence}]})


## Drawing the next line leaves a design that is still being opened. Its handles must not come after all.
func test_a_design_left_while_it_opens_stays_left() -> void:
	var editor := await _entered_editor()
	editor.leave()
	_main.corridor_stub.build_frames = 8
	var entered: Array[bool] = []
	(func() -> void: entered.append(await editor.enter(_DESIGN))).call()
	for _frame in 4:
		if not editor.is_active():
			await get_tree().process_frame
	assert_bool(editor.is_active()).is_true()
	editor.leave()
	for _frame in 12:
		await get_tree().process_frame
	assert_array(entered).is_equal([false])
	assert_bool(editor.is_active()).is_false()
	assert_bool(editor.handles().visible).is_false()


func test_an_entry_overtaken_by_another_leaves_the_selection_alone() -> void:
	var editor := await _entered_editor()
	_main.corridor_stub.build_frames = 8
	var entered: Array[bool] = []
	(func() -> void: entered.append(await editor.enter(_DESIGN))).call()
	for _frame in 4:
		if not editor.is_active():
			await get_tree().process_frame
	_main.corridor_stub.build_frames = 0
	assert_bool(await editor.enter(_DESIGN)).is_true()
	editor.select_pi(1)
	for _frame in 12:
		await get_tree().process_frame
	assert_array(entered).is_equal([false])
	assert_int(editor.selected()).is_equal(1)
	assert_bool(editor.handles().visible).is_true()


func test_a_committed_span_edit_is_patched_into_a_frame_table_equal_to_a_full_fetch() -> void:
	var editor := await _entered_editor()
	assert_int(editor.table().row_count()).is_equal(101)
	# The backend now holds the edited design: rows 40 to 60 moved, the length did not change.
	_version = 2
	_revision = 2
	var span := {"alignment_id": _DESIGN, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 60.0, "delta": 0.0}
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_DESIGN], "removed": [], "spans": [span], "full": false})
	var full := _table_reply(2, 0.0, INF)
	var patched: IpcEnvelope = editor._frames
	assert_int(int(patched.result.get("row_count", -1))).append_failure_message("the patched table has the wrong row count").is_equal(101)
	for key in full.blobs:
		assert_bool(patched.blobs.get(key) == full.blobs[key]).append_failure_message(
			"the patched %s differs from a full fetch" % key).is_true()
	assert_bool(_calls.has("alignment.frame_table")).is_true()


## T-185: the span patch fetches the chunks its span touches, and only those, in one `chunk_indices` request, and hands that one reply
## to the corridor.
func test_a_span_patch_fetches_only_the_chunks_its_span_touches_in_one_request() -> void:
	var editor := await _entered_editor()
	_version = 2
	_revision = 2
	var sent_before := _sent.size()
	var span := {"alignment_id": _DESIGN, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 60.0, "delta": 0.0}
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_DESIGN], "removed": [], "spans": [span], "full": false})
	var requests := _track_page_requests(sent_before)
	assert_int(requests.size()).append_failure_message("the span's chunks were not fetched in one request").is_equal(1)
	assert_array(requests[0].get("chunk_indices", [])).append_failure_message(
		"the request named other chunks than the span's").is_equal([1, 2])
	assert_bool(requests[0].has("chunk_index")).is_false()
	assert_int(_main.corridor_stub.rebuilt.size()).is_equal(1)
	var pages: Array = _main.corridor_stub.rebuilt[0]
	assert_int(pages.size()).is_equal(1)
	assert_int((pages[0] as IpcEnvelope).result.get("chunks", []).size()).is_equal(6)
	assert_bool(editor.last_commit_stages().is_empty()).append_failure_message("no drag was committed, so no stage is timed").is_true()


func _local_corridor() -> LocalCorridor:
	var corridor := LocalCorridor.new()
	corridor.backend = Callable(self, "_fake")
	add_child(corridor)
	auto_free(corridor)
	return corridor


## The chunk indices `corridor` shows, sorted.
func _shown(corridor: TrackCorridor) -> Array:
	var shown := Array(corridor.chunk_indices())
	shown.sort()
	return shown


## The largest station any surface of `corridor` reaches.
func _farthest_station(corridor: TrackCorridor) -> float:
	var farthest := -INF
	for wrapper in corridor.get_children():
		for child in wrapper.get_children():
			if child is TrackChunk:
				farthest = maxf(farthest, (child as TrackChunk).station_end())
	return farthest


## Asserts that the patched `corridor` shows what a full build of the same table shows: its chunks, their vertices and sleepers, and
## no node of a removed chunk.
func _assert_equals_a_full_build(corridor: TrackCorridor, table: AlignmentTable) -> void:
	var full := _local_corridor()
	await full.build(_DESIGN, table)
	assert_array(_shown(corridor)).is_equal(_shown(full))
	assert_int(corridor.total_vertex_count()).append_failure_message(
		"the patched vertex count differs from a full build's").is_equal(full.total_vertex_count())
	assert_int(corridor.sleeper_instance_count()).append_failure_message(
		"the patched sleepers differ from a full build's").is_equal(full.sleeper_instance_count())
	assert_int(corridor.get_child_count()).append_failure_message(
		"a removed chunk's node is still in the corridor").is_equal(full.get_child_count())
	var origins := _origins(corridor)
	var full_origins := _origins(full)
	for index: int in full_origins:
		assert_vector(origins.get(index, Vector3.INF)).append_failure_message(
			"chunk %d is not the full build's: it was not rebuilt after the edit" % index).is_equal(full_origins[index])
	var ranges := _ranges(corridor)
	for index in range(1, ranges.size()):
		assert_float(ranges[index].x).append_failure_message("a gap or an overlap between chunks %d and %d" % [index - 1, index]).is_equal(
			ranges[index - 1].y)
	assert_float(ranges[ranges.size() - 1].y).is_equal(_length)


## Each chunk's tile origin in `corridor`, by chunk index.
func _origins(corridor: TrackCorridor) -> Dictionary:
	var origins := {}
	var indices := corridor.chunk_indices()
	for i in indices.size():
		origins[indices[i]] = corridor.tile_origin_at(i)
	return origins


## Each chunk's station range in `corridor` (its surfaces' first start and last end), by chunk index from 0; Vector2.INF for a chunk it
## lacks.
func _ranges(corridor: TrackCorridor) -> Array[Vector2]:
	var ranges: Array[Vector2] = []
	ranges.resize(DesignPatch.chunk_count(_track_reply({"metadata_only": true}).result["chunks"]))
	ranges.fill(Vector2.INF)
	for wrapper in corridor.get_children():
		var index := int(String(wrapper.name).trim_prefix("Chunk"))
		for child in wrapper.get_children():
			if child is TrackChunk:
				var chunk := child as TrackChunk
				var known := ranges[index] != Vector2.INF
				ranges[index] = Vector2(
					minf(ranges[index].x, chunk.station_start()) if known else chunk.station_start(),
					maxf(ranges[index].y, chunk.station_end()) if known else chunk.station_end())
	return ranges


## Coroutine. Applies `span` to a design of `_length` m (8 chunks of 25 m at 200 m) as a committed drag would: the release's clock
## starts first. The stations after the span move, so the fake's chunks after it change.
func _commit_span(editor: AlignmentEditor, revision: int, span: Dictionary) -> void:
	_revision = revision
	_shift_from = float(span["after_end"])
	_shift += float(span["delta"])
	editor._commit_started_usec = Time.get_ticks_usec()
	editor._commit_stages = {}
	await editor._on_document_changed({"revision": revision, "added": [], "changed": [_DESIGN], "removed": [], "spans": [span], "full": false})


## Coroutine. Waits for the editor's tail refresh to end, at most 120 frames.
func _await_tail(editor: AlignmentEditor) -> void:
	for i in 120:
		if not editor.is_refreshing_tail():
			return
		await get_tree().process_frame


## T-185 round 3: with the chainage kept, a lengthening span patch near the start commits with only the span's chunks, the new last
## chunk and the gained one, and refreshes the chunks between them afterwards: those requests are sent after the commit's `section`
## mark, and once they are in the corridor equals a full build, with no gap or overlap at any junction.
func test_a_lengthening_with_the_chainage_kept_refreshes_the_tail_after_the_commit() -> void:
	_length = 200.0
	var editor := await _entered_editor(null, null, true)
	var corridor: LocalCorridor = _main.real_corridor
	_track_requests.clear()
	_length = 220.0
	await _commit_span(editor, 2, {
		"alignment_id": _DESIGN, "before_start": 20.0, "before_end": 30.0, "after_start": 20.0, "after_end": 50.0, "delta": 20.0})
	assert_float(editor.last_commit_ms()).is_greater_equal(0.0)
	assert_bool(editor.is_refreshing_tail()).append_failure_message("the commit waited for the tail, or started none").is_true()
	await _await_tail(editor)
	assert_bool(editor.is_refreshing_tail()).is_false()
	assert_int(editor.last_tail_chunks()).is_equal(4)
	assert_array(_track_requests.map(func(r: Dictionary) -> Array: return Array(r["chunk_indices"]))).is_equal([[0, 1, 2, 7, 8], [3, 4, 5, 6]])
	assert_array(_track_requests.map(func(r: Dictionary) -> bool: return r["after_section"])).append_failure_message(
		"the tail was asked for before the commit's section mark").is_equal([false, true])
	assert_int(corridor.builds).is_equal(1)
	await _assert_equals_a_full_build(corridor, editor.table())


## T-185 round 3: the same for a shortening from 200 m to 170 m: chunk 7 goes, chunk 6 ends at 170 m, and chunks 2 to 5 are refreshed.
func test_a_shortening_with_the_chainage_kept_refreshes_the_tail_after_the_commit() -> void:
	_length = 200.0
	var editor := await _entered_editor(null, null, true)
	var corridor: LocalCorridor = _main.real_corridor
	_track_requests.clear()
	_length = 170.0
	await _commit_span(editor, 2, {
		"alignment_id": _DESIGN, "before_start": 20.0, "before_end": 60.0, "after_start": 20.0, "after_end": 30.0, "delta": -30.0})
	assert_bool(editor.is_refreshing_tail()).is_true()
	await _await_tail(editor)
	assert_int(editor.last_tail_chunks()).is_equal(4)
	assert_array(_track_requests.map(func(r: Dictionary) -> Array: return Array(r["chunk_indices"]))).is_equal([[0, 1, 6], [2, 3, 4, 5]])
	assert_array(_track_requests.map(func(r: Dictionary) -> bool: return r["after_section"])).is_equal([false, true])
	assert_array(_shown(corridor)).is_equal([0, 1, 2, 3, 4, 5, 6])
	await _assert_equals_a_full_build(corridor, editor.table())


## T-185 round 3: a second edit while the first edit's tail refresh is running supersedes it. Nothing asked for by the first refresh is
## applied after the second change arrived, and once the second refresh ends the corridor equals a full build.
func test_a_second_edit_supersedes_the_running_tail_refresh() -> void:
	_length = 200.0
	var editor := await _entered_editor(null, null, true)
	var corridor: LocalCorridor = _main.real_corridor
	_length = 220.0
	await _commit_span(editor, 2, {
		"alignment_id": _DESIGN, "before_start": 20.0, "before_end": 30.0, "after_start": 20.0, "after_end": 50.0, "delta": 20.0})
	assert_bool(editor.is_refreshing_tail()).append_failure_message("the test needs the first tail refresh running").is_true()
	var applied_before := corridor.applied.size()
	_length = 230.0
	await _commit_span(editor, 3, {
		"alignment_id": _DESIGN, "before_start": 20.0, "before_end": 50.0, "after_start": 20.0, "after_end": 60.0, "delta": 10.0})
	await _await_tail(editor)
	var later := corridor.applied.slice(applied_before)
	assert_bool(later.is_empty()).is_false()
	assert_array(later.filter(func(revision: int) -> bool: return revision != 3)).append_failure_message(
		"a reply of the first edit's tail refresh landed after the second edit: %s" % str(later)).is_empty()
	assert_int(corridor.builds).is_equal(1)
	await _assert_equals_a_full_build(corridor, editor.table())


## T-185 follow-up: a span patch that shortens the design from 100 m (4 chunks) to 70 m (3 chunks) leaves exactly chunks 0 to 2, the
## last ending at the new end, and a corridor equal to a full build of the patched table. The chainage is kept (the design's default).
func test_a_shortening_patch_leaves_exactly_the_new_chunks_and_none_past_the_new_end() -> void:
	var editor := await _entered_editor(null, null, true)
	var corridor: LocalCorridor = _main.real_corridor
	assert_array(_shown(corridor)).is_equal([0, 1, 2, 3])
	assert_float(_farthest_station(corridor)).is_equal(100.0)
	_length = 70.0
	_revision = 2
	var span := {"alignment_id": _DESIGN, "before_start": 20.0, "before_end": 60.0, "after_start": 20.0, "after_end": 30.0, "delta": -30.0}
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_DESIGN], "removed": [], "spans": [span], "full": false})
	assert_int(corridor.builds).append_failure_message("the change was reloaded, not patched").is_equal(1)
	assert_int(editor.table().row_count()).is_equal(71)
	assert_array(_shown(corridor)).append_failure_message("the shortened corridor shows other chunks than 0 to 2").is_equal([0, 1, 2])
	assert_float(_farthest_station(corridor)).append_failure_message("a chunk reaches past the new end").is_equal(70.0)
	await _assert_equals_a_full_build(corridor, editor.table())


## T-185 follow-up: a span patch that lengthens the design from 100 m to 120 m adds chunk 4 and extends chunk 3 to its full 25 m.
func test_a_lengthening_patch_adds_the_new_tail_chunks() -> void:
	var editor := await _entered_editor(null, null, true)
	var corridor: LocalCorridor = _main.real_corridor
	_length = 120.0
	_revision = 2
	var span := {"alignment_id": _DESIGN, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 80.0, "delta": 20.0}
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_DESIGN], "removed": [], "spans": [span], "full": false})
	assert_int(corridor.builds).append_failure_message("the change was reloaded, not patched").is_equal(1)
	assert_array(_shown(corridor)).append_failure_message("the lengthened corridor lacks its new tail").is_equal([0, 1, 2, 3, 4])
	assert_float(_farthest_station(corridor)).is_equal(120.0)
	await _assert_equals_a_full_build(corridor, editor.table())


## T-185 follow-up: a patch that keeps the length rebuilds the span's chunks in place, and the vertex count stays a full build's.
func test_a_patch_in_place_keeps_the_vertex_count_of_a_full_build() -> void:
	var editor := await _entered_editor(null, null, true)
	var corridor: LocalCorridor = _main.real_corridor
	var before := corridor.total_vertex_count()
	_version = 2
	_revision = 2
	var span := {"alignment_id": _DESIGN, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 60.0, "delta": 0.0}
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_DESIGN], "removed": [], "spans": [span], "full": false})
	assert_int(corridor.builds).append_failure_message("the change was reloaded, not patched").is_equal(1)
	assert_int(corridor.total_vertex_count()).append_failure_message(
		"rebuilding chunks 1 and 2 in place changed the vertex count").is_equal(before)
	await _assert_equals_a_full_build(corridor, editor.table())


## T-174 round 3: a committed edit leaves the view where the user put it. The span patch, and the reload after an undo, give the cameras
## the new table without binding them again, which would refocus every rig on the start of the alignment and drop the orbit's hold.
func test_a_patch_and_a_reload_give_the_cameras_the_new_table_without_refocusing_them() -> void:
	var editor := await _entered_editor()
	var binds := _main.cameras.binds
	assert_int(binds).append_failure_message("entering edit mode did not bind the cameras").is_equal(1)
	_version = 2
	_revision = 2
	var span := {"alignment_id": _DESIGN, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 60.0, "delta": 0.0}
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_DESIGN], "removed": [], "spans": [span], "full": false})
	assert_int(_main.cameras.binds).append_failure_message("the span patch bound the cameras again").is_equal(binds)
	assert_int(_main.cameras.table_updates).is_equal(1)
	_revision = 3
	await editor._on_document_changed({"revision": 3, "added": [], "changed": [_DESIGN], "removed": [], "spans": [], "full": false})
	assert_int(_main.cameras.binds).append_failure_message("the reload bound the cameras again").is_equal(binds)
	assert_int(_main.cameras.table_updates).is_equal(2)
	assert_object(editor.table()).is_not_null()


func test_esc_during_a_drag_cancels_it_and_sends_no_design_edit() -> void:
	var editor := await _entered_editor()
	var edits_before := _edit_count()
	editor.tool().begin(_DESIGN, 1, 50.0, 0.0, true)
	editor.tool().set_pointer(Vector2(3.0, 0.0), Vector2.ZERO)
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.physical_keycode = KEY_ESCAPE
	escape.pressed = true
	editor._input(escape)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(editor.tool().is_active()).append_failure_message("Esc did not end the drag").is_false()
	assert_bool(editor.is_active()).append_failure_message("Esc during a drag left edit mode too").is_true()
	assert_int(_edit_count() - edits_before).append_failure_message("Esc sent a design.edit").is_equal(0)


## The model comes on VR's table while a handle is held (T-325): the drag ends as with Esc, and the release that follows writes nothing.
func test_vrs_table_ends_a_drag_in_progress_and_sends_no_design_edit() -> void:
	var editor := await _entered_editor()
	var edits_before := _edit_count()
	editor.tool().begin(_DESIGN, 1, 50.0, 0.0, true)
	editor.tool().set_pointer(Vector2(3.0, 0.0), Vector2.ZERO)
	EventBus.tool_started.emit(auto_free(XrTableGuard.new()))
	assert_bool(editor.tool().is_active()).is_false()
	await editor._on_released(Vector2.ZERO)
	await get_tree().process_frame
	assert_bool(editor.is_active()).is_true()
	assert_int(_edit_count() - edits_before).is_equal(0)


func test_a_refused_preview_redraws_the_ghost_in_the_warning_colour_and_the_card_shows_its_sentence() -> void:
	var editor := await _entered_editor()
	editor.tool().begin(_DESIGN, 1, 50.0, 0.0, true)
	editor._on_preview_reply(1, _feasible_preview(1))
	assert_bool(editor.ghost().visible).is_true()
	assert_bool(editor.ghost().is_warning()).is_false()
	assert_int(editor.ghost().vertex_count()).is_equal(3)
	var sentence := "the curves at PI 1 and PI 2 overlap by 23.4 m"
	editor._on_preview_reply(2, _refused_preview(2, sentence))
	assert_bool(editor.ghost().is_warning()).append_failure_message("the refused ghost is not in the warning colour").is_true()
	assert_int(editor.ghost().vertex_count()).is_equal(3)
	assert_str(editor.card().issue_text()).is_equal(sentence)


## An 800 x 600 3D view whose camera stands 400 m above PI 1 (world (50, 0, 0)) looking straight down, east to the right and north up.
## The design's coordinates are Křovák values: the project base point is (`_e0`, `_n0`), so PI 1 is at E = `_e0` + 50, N = `_n0`.
func _view_from_above() -> Array:
	_e0 = -733132.4882
	_n0 = -1024721.526
	var world := SubViewport.new()
	world.size = Vector2i(800, 600)
	world.disable_3d = false
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(50.0, 400.0, 0.0)
	camera.look_at(Vector3(50.0, 0.0, 0.0), Vector3(0.0, 0.0, -1.0))
	camera.current = true
	var editor := await _entered_editor(camera, world)
	await get_tree().process_frame
	return [editor, world, camera]


func _push_button(world: SubViewport, at: Vector2, pressed: bool) -> void:
	var button := InputEventMouseButton.new()
	button.button_index = MOUSE_BUTTON_LEFT
	button.pressed = pressed
	button.position = at
	button.global_position = at
	world.push_input(button, true)


func _push_motion(world: SubViewport, at: Vector2, from: Vector2) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	motion.relative = at - from
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT
	world.push_input(motion, true)


func _sent_edits(method: String) -> Array:
	return _sent.filter(func(call: Dictionary) -> bool: return call["method"] == method)


## T-174 round 3: the real pointer path, from a press and a motion pushed into the 3D view, through the handles' pick and the ray on the
## PI's plane, to the `design.preview` and the `design.edit` sent. The pointer moves 100 px right and 60 px up; at 400 m with a vertical
## field of view of 75 degrees over 600 px a pixel covers 2 x 400 x tan(37.5 degrees) / 600 m on the ground, so the PI must move that
## many metres east and north, within 1 %.
func test_a_pointer_drag_moves_the_previewed_pi_by_the_ground_distance_of_its_pixels() -> void:
	var parts: Array = await _view_from_above()
	var editor: AlignmentEditor = parts[0]
	var world: SubViewport = parts[1]
	var camera: Camera3D = parts[2]
	var press := editor.handles().screen_position(1)
	assert_vector(press).is_equal_approx(Vector2(400.0, 300.0), Vector2(0.5, 0.5))
	_push_button(world, press, true)
	assert_bool(editor.tool().is_active()).append_failure_message("the press on PI 1 started no drag").is_true()
	var to := press + Vector2(100.0, -60.0)
	_push_motion(world, to, press)
	for i in 4:
		await get_tree().process_frame
	var previews := _sent_edits("design.preview")
	assert_int(previews.size()).append_failure_message("the motion sent no preview").is_greater_equal(1)
	var metres_per_px := 2.0 * 400.0 * tan(deg_to_rad(camera.fov) * 0.5) / 600.0
	var expected_e := 100.0 * metres_per_px
	var expected_n := 60.0 * metres_per_px
	var edit: Dictionary = previews[previews.size() - 1]["params"]["edit"]
	assert_int(int(edit["index"])).is_equal(1)
	assert_float(float(edit["e"]) - (_e0 + 50.0)).append_failure_message("the preview's PI moved east by %f m, not %f m" % [
		float(edit["e"]) - (_e0 + 50.0), expected_e]).is_between(expected_e * 0.99, expected_e * 1.01)
	assert_float(float(edit["n"]) - _n0).append_failure_message("the preview's PI moved north by %f m, not %f m" % [
		float(edit["n"]) - _n0, expected_n]).is_between(expected_n * 0.99, expected_n * 1.01)
	_push_button(world, to, false)
	for i in 4:
		await get_tree().process_frame
	var commits := _sent_edits("design.edit")
	assert_int(commits.size()).append_failure_message("the release sent no design.edit").is_equal(1)
	var committed: Dictionary = commits[0]["params"]["edit"]
	assert_str(String(committed["kind"])).is_equal("move_pi")
	assert_float(float(committed["e"])).is_equal(float(edit["e"]))
	assert_float(float(committed["n"])).is_equal(float(edit["n"]))


## T-175, acceptance criterion 5: a drag in the plan view sends the same `design.edit` as the same drag in the 3D view. PI 1 is dragged
## to the same ground point, 25 m east and 10 m north of it, through the perspective camera above it and through the plan view's
## orthographic camera; the two commits name the same E and N.
func test_a_plan_view_drag_commits_the_same_edit_as_the_same_drag_in_3d() -> void:
	var commits: Array = []
	for plan: bool in [false, true]:
		_sent.clear()
		var parts: Array = await _view_from_above()
		var editor: AlignmentEditor = parts[0]
		var world: SubViewport = parts[1]
		var camera: Camera3D = parts[2]
		if plan:
			var rig := PlanViewMode.new()
			world.add_child(rig)
			rig.set_centre(PackedFloat64Array([60.0, 0.0, -20.0]))
			rig.set_view_size(240.0)
			rig.update(0.0)
			rig.camera().current = true
			_main.cameras.camera = rig.camera()
			camera = rig.camera()
			await get_tree().process_frame
		assert_int(camera.projection).is_equal(Camera3D.PROJECTION_ORTHOGONAL if plan else Camera3D.PROJECTION_PERSPECTIVE)
		var press := editor.handles().screen_position(1)
		var to := camera.unproject_position(Vector3(75.0, 0.0, -10.0))
		_push_button(world, press, true)
		assert_bool(editor.tool().is_active()).append_failure_message("the press on PI 1 started no drag (plan %s)" % plan).is_true()
		_push_motion(world, to, press)
		for i in 4:
			await get_tree().process_frame
		_push_button(world, to, false)
		for i in 4:
			await get_tree().process_frame
		var sent := _sent_edits("design.edit")
		assert_int(sent.size()).append_failure_message("the release sent no design.edit (plan %s)" % plan).is_equal(1)
		commits.append(sent[0]["params"]["edit"])
	var in_3d: Dictionary = commits[0]
	var in_plan: Dictionary = commits[1]
	assert_str(String(in_plan["kind"])).is_equal(String(in_3d["kind"]))
	assert_int(int(in_plan["index"])).is_equal(int(in_3d["index"]))
	assert_float(float(in_3d["e"]) - (_e0 + 50.0)).is_equal_approx(25.0, 0.05)
	assert_float(float(in_3d["n"]) - _n0).is_equal_approx(10.0, 0.05)
	assert_float(float(in_plan["e"])).is_equal_approx(float(in_3d["e"]), 0.05)
	assert_float(float(in_plan["n"])).is_equal_approx(float(in_3d["n"]), 0.05)


## T-174 round 3, the capture's failure: a PI behind the camera projects to a mirror image on the screen. A press there starts no drag
## and sends nothing, where before it started a drag whose ray met the PI's plane hundreds of kilometres away.
func test_a_press_on_the_mirror_image_of_a_pi_behind_the_camera_starts_no_drag() -> void:
	var parts: Array = await _view_from_above()
	var editor: AlignmentEditor = parts[0]
	var world: SubViewport = parts[1]
	var camera: Camera3D = parts[2]
	camera.position = Vector3(50.0, 2.0, 400.0)
	camera.look_at(Vector3(50.0, 2.0, 800.0))
	await get_tree().process_frame
	var mirror := editor.handles().screen_position(1)
	assert_bool(Rect2(Vector2.ZERO, Vector2(800, 600)).has_point(mirror)).append_failure_message(
		"the test needs the mirror image on the screen").is_true()
	_push_button(world, mirror, true)
	_push_motion(world, mirror + Vector2(40.0, 0.0), mirror)
	for i in 4:
		await get_tree().process_frame
	assert_bool(editor.tool().is_active()).append_failure_message("a press on a PI behind the camera started a drag").is_false()
	assert_int(_sent_edits("design.preview").size()).is_equal(0)
	_push_button(world, mirror + Vector2(40.0, 0.0), false)
	await get_tree().process_frame
	assert_int(_sent_edits("design.edit").size()).is_equal(0)


func test_a_pi_drag_started_beside_library_placement_leaves_exactly_one_active() -> void:
	var parts: Array = await _view_from_above()
	var editor: AlignmentEditor = parts[0]
	var world: SubViewport = parts[1]
	var library: LibraryEditor = auto_free(LibraryEditor.new())
	add_child(library)
	library.setup(null, world, null)
	var catalogue: LibraryCatalogue = library.get("_catalogue")
	catalogue.set_entries([{
		"name": "catenary_mast_assembly", "kind": "structure_part", "sha256": _LIBRARY_SHA, "licence": "CC0-1.0",
		"attribution": "", "modes": ["heavy_rail"], "description": "A mast.", "mesh_keys": ["k1"],
		"instance_transforms": [[1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]],
	}])
	library.choose(_LIBRARY_SHA)
	assert_bool(library.start_tool(LibraryEditor.PLACE)).is_true()
	var press := editor.handles().screen_position(1)
	editor._on_handle_pressed(1, press, false, false)
	assert_bool(editor.tool().is_active()).append_failure_message("the press on PI 1 started no drag").is_true()
	assert_bool(library.active_tool() == &"").append_failure_message("Library placement stayed active beside a PI drag").is_true()


## T-233, Part B: the same real pointer drag after a shift of the render origin. The origin moves 400 m east and the camera with it, so
## the view and the scene's screen layout are unchanged: the press must still find PI 1 at the same pixel, and the PI must move by the
## same ground distance as at O = 0.
func test_a_pointer_press_after_a_shift_of_the_render_origin_finds_the_same_pi_and_moves_it_the_same_distance() -> void:
	var parts: Array = await _view_from_above()
	var editor: AlignmentEditor = parts[0]
	var world: SubViewport = parts[1]
	var camera: Camera3D = parts[2]
	Origin.shift_to(400.0, 0.0, 0.0)
	camera.global_position = camera.global_position - Vector3(400.0, 0.0, 0.0)
	await get_tree().process_frame
	var press := editor.handles().screen_position(1)
	assert_vector(press).is_equal_approx(Vector2(400.0, 300.0), Vector2(0.5, 0.5))
	_push_button(world, press, true)
	assert_bool(editor.tool().is_active()).append_failure_message("after the shift, the press on PI 1 started no drag").is_true()
	var to := press + Vector2(100.0, -60.0)
	_push_motion(world, to, press)
	for i in 4:
		await get_tree().process_frame
	var previews := _sent_edits("design.preview")
	assert_int(previews.size()).append_failure_message("after the shift, the motion sent no preview").is_greater_equal(1)
	var metres_per_px := 2.0 * 400.0 * tan(deg_to_rad(camera.fov) * 0.5) / 600.0
	var edit: Dictionary = previews[previews.size() - 1]["params"]["edit"]
	assert_int(int(edit["index"])).is_equal(1)
	assert_float(float(edit["e"]) - (_e0 + 50.0)).append_failure_message("after the shift, the PI moved east by %f m" % (float(edit["e"]) - (_e0 + 50.0))).is_between(
		100.0 * metres_per_px * 0.99, 100.0 * metres_per_px * 1.01)
	assert_float(float(edit["n"]) - _n0).append_failure_message("after the shift, the PI moved north by %f m" % (float(edit["n"]) - _n0)).is_between(
		60.0 * metres_per_px * 0.99, 60.0 * metres_per_px * 1.01)
	_push_button(world, to, false)
	for i in 4:
		await get_tree().process_frame
	Origin.shift_to(0.0, 0.0, 0.0)
