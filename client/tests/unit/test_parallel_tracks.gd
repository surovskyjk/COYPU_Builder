extends GdUnitTestSuite
## Derived parallel tracks in the client (T-178 Part B): the tracks drawn beside the design in edit mode and patched by their own spans,
## the locked handles of a derived track with their tooltip, the station cross-reference on the readout card, the Inspector's spacing
## rule with Detach, and the dialog of Add parallel track…. The backend is a fake: a reference design "ref" and a track "der" derived
## from it on the left, each with a frame table of 101 rows from station 0 to 100, whose rows between 40 and 60 change at version 2.

const _REF := "ref"
const _DER := "der"
const _REF_NAME := "Main line"
const _DER_NAME := "Main line (left)"
const _RULE := {"d": 4.0, "widening": [{"max_radius_m": 300.0, "e_m": 0.2}, {"max_radius_m": 600.0, "e_m": 0.1}], "overrides": [], "cant": []}

var _version := 1
var _revision := 1
var _derived := true
var _sent: Array = []
var _statuses: Array[String] = []
var _refuse: Dictionary = {}
var _e0 := 0.0
var _n0 := 0.0
## The derived track's length at each version past 1 (T-196): a version not named keeps the 100 m.
var _der_lengths := {}


class FakeCorridor extends RefCounted:
	var builds := 0
	var rebuilds: Array = []

	func build(_alignment_id: String, _table: AlignmentTable, _chunk_length_m: float = 250.0) -> void:
		builds += 1

	func rebuild_chunks(_table: AlignmentTable, envelopes: Array) -> void:
		rebuilds.append(envelopes.size())


class FakeCameras extends RefCounted:
	var camera: Camera3D

	func bind_corridor(_corridor: Object, _table: AlignmentTable) -> void:
		pass

	func update_table(_table: AlignmentTable) -> void:
		pass

	func active_camera() -> Camera3D:
		return camera


## A real corridor whose build pages from the fake backend, and which keeps the version each chunk it applies was asked for at (T-196).
class RecordingCorridor extends TrackCorridor:
	var applied: Array[int] = []

	func rebuild_chunks(table: AlignmentTable, envelopes: Array, chunk_count: int = -1) -> void:
		for envelope: IpcEnvelope in envelopes:
			applied.append(int(envelope.result.get("revision", -1)))
		super(table, envelopes, chunk_count)

	func rebuild_chunk(table: AlignmentTable, envelope: IpcEnvelope, chunk_index: int) -> void:
		applied.append(int(envelope.result.get("revision", -1)))
		super(table, envelope, chunk_index)


class FakeMain extends Node:
	var corridor_stub := FakeCorridor.new()
	var cameras := FakeCameras.new()

	func corridor() -> Object:
		return corridor_stub

	func camera_manager() -> Object:
		return cameras


func before_test() -> void:
	_version = 1
	_revision = 1
	_derived = true
	_sent.clear()
	_statuses.clear()
	_refuse = {}
	_e0 = 0.0
	_n0 = 0.0
	_der_lengths = {}
	EventBus.status_message.connect(_record_status)
	Session.set_import_coypu_result({"alignments": [
		{"alignment_id": _REF, "name": _REF_NAME, "mode": "heavy_rail", "station_start": 0.0, "station_end": 100.0, "length": 100.0, "design": true},
		{"alignment_id": _DER, "name": _DER_NAME, "mode": "heavy_rail", "station_start": 0.0, "station_end": 100.0, "length": 100.0, "design": true},
	], "runs": []})


func after_test() -> void:
	EventBus.status_message.disconnect(_record_status)
	Session.set_import_coypu_result({"alignments": [], "runs": []})
	Session.selection().clear()


func _record_status(text: String) -> void:
	_statuses.append(text)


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


## The `design.get` of `id`: three PIs, the derived track's 4 m north of the reference's, with a radius at PI 1 and the reference's cant
## of 80 mm there.
func _design_get(id: String) -> IpcEnvelope:
	var north := 4.0 if id == _DER else 0.0
	var result := {
		"design_id": id, "revision": _revision, "status": "new", "keep_chainage_default": false,
		"name": _DER_NAME if id == _DER else _REF_NAME,
		"pis": [
			{"e": _e0, "n": _n0 + north, "radius": null, "entry": null, "exit": null, "locks": []},
			{"e": _e0 + 50.0, "n": _n0 + north, "radius": 400.0, "entry": null, "exit": null, "locks": []},
			{"e": _e0 + 100.0, "n": _n0 + north, "radius": null, "entry": null, "exit": null, "locks": []},
		],
		"vpis": [], "cant": [{"pi_index": 1, "cant_mm": 80.0, "ramp_in": null, "ramp_out": null}],
		"pi_info": [{"index": 0, "station_m": 0.0}, {"index": 1, "station_m": 49.75}, {"index": 2, "station_m": 100.0}],
		"vpi_info": [], "issues": [],
		"derived": {"reference_id": _REF, "side": 1, "rule": _RULE.duplicate(true)} if id == _DER and _derived else null,
	}
	var positions := PackedVector3Array([Vector3(0, 0, -north), Vector3(50, 0, -north), Vector3(100, 0, -north)])
	return _ok(result, {"pi_position": positions})


## The rows of `id`'s table at `version` whose station lies in [low, high], as the backend gives them.
func _table_reply(id: String, version: int, low: float, high: float) -> IpcEnvelope:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	var roll := PackedFloat32Array()
	var segment := PackedInt32Array()
	var north := 4.0 if id == _DER else 0.0
	for index in int(_length_of(id, version)) + 1:
		var station := float(index)
		if station < low or station > high:
			continue
		var lifted := version == 2 and station >= 40.0 and station <= 60.0
		stations.append(station)
		positions.append(Vector3(station, 0.1 * station + (5.0 if lifted else 0.0), -north))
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
		"alignment_id": id, "row_count": count,
		"station_start": stations[0] if count > 0 else 0.0,
		"station_end": stations[count - 1] if count > 0 else 0.0,
	}, blobs)


func _length_of(id: String, version: int) -> float:
	return float(_der_lengths.get(version, 100.0)) if id == _DER else 100.0


## The derived track's chunks at `version` (T-196): 25 m each, the last ending at the track's end. All of them for the chunk list, else
## those `wanted` names, each a triangle of the ballast. A reply carries the version it was asked for at as its `revision`.
func _der_track_reply(version: int, wanted: Array, listing: bool) -> IpcEnvelope:
	var length := _length_of(_DER, version)
	var chunks: Array = []
	var blobs := {}
	for index in ceili(length / 25.0):
		if not listing and not wanted.has(index):
			continue
		chunks.append({
			"chunk_index": index, "surface": "ballast", "station_start": 25.0 * index, "station_end": minf(25.0 * (index + 1), length),
			"tile_origin": [25.0 * index, 0.0, -4.0], "vertex_count": 3, "index_count": 3,
		})
		if listing:
			continue
		var suffix := "%d_ballast" % index
		blobs["vertices_" + suffix] = PackedVector3Array([Vector3.ZERO, Vector3(25.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)])
		blobs["normals_" + suffix] = PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP])
		blobs["uvs_" + suffix] = PackedFloat32Array([0.0, 0.0, 1.0, 0.0, 0.0, 1.0])
		blobs["indices_" + suffix] = PackedInt32Array([0, 1, 2])
	return _ok({"alignment_id": _DER, "chunks": chunks, "revision": version}, blobs)


func _der_list(_id: String, _chunk_length_m: float, _spacing_m: float) -> Array:
	await get_tree().process_frame
	return _der_track_reply(_version, [], true).result["chunks"]


func _der_page(_id: String, chunk_index: int, _chunk_length_m: float, _spacing_m: float) -> IpcEnvelope:
	await get_tree().process_frame
	return _der_track_reply(_version, [chunk_index], false)


## The fake backend: a coroutine, as `Backend.request` is.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	var asked_at := _version  # a reply gives the document as it was when it was asked for
	await get_tree().process_frame
	if _refuse.has(method):
		return _fail(String(_refuse[method]))
	match method:
		"design.get":
			return _design_get(String(params.get("design_id", "")))
		"alignment.frame_table":
			return _table_reply(String(params.get("alignment_id", "")), asked_at, float(params.get("station_from", 0.0)), float(params.get("station_to", INF)))
		"design.reference_station":
			var mapped: Array = []
			for station: Variant in params.get("stations", []):
				mapped.append(float(station) + 1.25)
			return _ok({"design_id": params.get("design_id"), "reference_id": _REF, "stations": mapped, "offsets": [4.0]})
		"design.parallel_default":
			return _ok({"template": "heavy_rail_double", "rule": _RULE.duplicate(true), "missing": null})
		"design.add_parallel":
			return _ok({"design_id": "new-track", "revision": _revision, "status": "new"})
		"design.set_spacing_rule", "design.detach":
			return _ok({"design_id": params.get("design_id"), "revision": _revision, "status": "new"})
		"design.preview":
			return _ok({"seq": int(params.get("seq", 0)), "feasible": true, "issues": []})
		"design.edit":
			return _ok({"design_id": params.get("design_id"), "revision": _revision, "status": "modified"})
		"alignment.track_mesh":
			if String(params.get("alignment_id", "")) == _DER:
				return _der_track_reply(asked_at, params.get("chunk_indices", []), bool(params.get("metadata_only", false)))
	return _fail("unknown method %s" % method)


func _sent_of(method: String) -> Array:
	return _sent.filter(func(call: Dictionary) -> bool: return call["method"] == method)


func _editor_on(design_id: String, camera: Camera3D = null, world: SubViewport = null) -> AlignmentEditor:
	var editor := AlignmentEditor.new()
	add_child(editor)
	auto_free(editor)
	if world == null:
		world = SubViewport.new()
		add_child(world)
		auto_free(world)
	var main := FakeMain.new()
	main.cameras.camera = camera
	add_child(main)
	auto_free(main)
	editor.setup(main, world, null)
	editor.set_request_override(Callable(self, "_fake"))
	editor.parallel_tracks().set_corridor_factory(func() -> Object: return FakeCorridor.new())
	assert_bool(await editor.enter(design_id)).is_true()
	return editor


## An 800 x 600 3D view whose camera stands 400 m above (50, 0, -4), the derived track's PI 1, looking straight down.
func _view_from_above(design_id: String) -> Array:
	var world := SubViewport.new()
	world.size = Vector2i(800, 600)
	world.disable_3d = false
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(50.0, 400.0, -4.0)
	camera.look_at(Vector3(50.0, 0.0, -4.0), Vector3(0.0, 0.0, -1.0))
	camera.current = true
	var editor := await _editor_on(design_id, camera, world)
	await get_tree().process_frame
	return [editor, world]


func _push_button(world: SubViewport, at: Vector2, pressed: bool, ctrl := false) -> void:
	var button := InputEventMouseButton.new()
	button.button_index = MOUSE_BUTTON_LEFT
	button.pressed = pressed
	button.ctrl_pressed = ctrl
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


# --- which tracks are drawn beside the design ---------------------------------------------------------------

func test_the_tracks_beside_a_design_are_its_derived_tracks_then_its_own_reference() -> void:
	var references := {"a": "", "b": "a", "c": "b", "d": "a", "e": ""}
	assert_array(ParallelTracks.companions_of("a", references)).is_equal(["b", "d", "c"])
	assert_array(ParallelTracks.companions_of("b", references)).is_equal(["c", "a"])
	assert_array(ParallelTracks.companions_of("e", references)).is_empty()


func test_edit_mode_on_a_reference_draws_its_derived_track_beside_it_and_on_a_derived_track_its_reference() -> void:
	var editor := await _editor_on(_REF)
	assert_array(editor.parallel_tracks().ids()).is_equal([_DER])
	assert_int(editor.parallel_tracks().table(_DER).row_count()).is_equal(101)
	assert_bool(editor.handles().is_locked()).is_false()
	editor.leave()
	assert_array(editor.parallel_tracks().ids()).is_empty()
	assert_bool(await editor.enter(_DER)).is_true()
	assert_array(editor.parallel_tracks().ids()).is_equal([_REF])


# --- regeneration -------------------------------------------------------------------------------------------

## Contract item "Regeneration": a reference edit's reply names the reference's span and the derived track's; both are patched through
## T-174's span path, and the derived track's patched table equals a full fetch of it.
func test_a_reference_edit_patches_the_derived_track_through_its_own_span() -> void:
	var editor := await _editor_on(_REF)
	var tracks := editor.parallel_tracks()
	var corridor := tracks.corridor(_DER) as FakeCorridor
	assert_int(corridor.builds).is_equal(1)
	_version = 2
	_revision = 2
	var spans := [
		{"alignment_id": _REF, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 60.0, "delta": 0.0},
		{"alignment_id": _DER, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 60.0, "delta": 0.0},
	]
	var tables_before := _sent_of("alignment.frame_table").size()
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_REF, _DER], "removed": [], "spans": spans, "full": false})
	assert_int(tracks.patch_count()).append_failure_message("the derived track was not patched by its span").is_equal(1)
	assert_int(tracks.load_count()).append_failure_message("the derived track was read again whole").is_equal(1)
	assert_int(corridor.rebuilds.size()).is_equal(1)
	var span_reads := _sent_of("alignment.frame_table").slice(tables_before).filter(
		func(call: Dictionary) -> bool: return call["params"]["alignment_id"] == _DER)
	assert_int(span_reads.size()).is_equal(1)
	assert_float(float(span_reads[0]["params"]["station_from"])).is_equal(40.0)
	assert_float(float(span_reads[0]["params"]["station_to"])).is_equal(60.0)
	var full := _table_reply(_DER, 2, 0.0, INF)
	var patched := tracks.frames(_DER)
	for key in full.blobs:
		assert_bool(patched.blobs.get(key) == full.blobs[key]).append_failure_message(
			"the derived track's patched %s differs from a full fetch" % key).is_true()


func test_an_undo_without_spans_reads_the_derived_track_again_whole() -> void:
	var editor := await _editor_on(_REF)
	var tracks := editor.parallel_tracks()
	_version = 2
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_REF, _DER], "removed": [], "spans": [], "full": false})
	assert_int(tracks.patch_count()).is_equal(0)
	assert_int(tracks.load_count()).is_equal(2)
	assert_bool(tracks.frames(_DER).blobs["position"] == _table_reply(_DER, 2, 0.0, INF).blobs["position"]).is_true()


func test_a_track_added_while_its_reference_is_in_edit_mode_is_drawn_beside_it() -> void:
	Session.set_import_coypu_result({"alignments": [
		{"alignment_id": _REF, "name": _REF_NAME, "mode": "heavy_rail", "design": true},
	], "runs": []})
	var editor := await _editor_on(_REF)
	assert_array(editor.parallel_tracks().ids()).is_empty()
	await editor._on_document_changed({"revision": 2, "added": [_DER], "changed": [], "removed": [], "spans": [], "full": false})
	assert_array(editor.parallel_tracks().ids()).is_equal([_DER])
	await editor._on_document_changed({"revision": 3, "added": [], "changed": [], "removed": [_DER], "spans": [], "full": false})
	assert_array(editor.parallel_tracks().ids()).is_empty()


# --- the deferred refresh of a derived track (T-196) -----------------------------------------------------------

## Coroutine: the reference in edit mode, its derived track drawn by a [RecordingCorridor] that pages from the fake backend.
func _editor_with_real_derived_track() -> AlignmentEditor:
	var editor := AlignmentEditor.new()
	add_child(editor)
	auto_free(editor)
	var world := SubViewport.new()
	add_child(world)
	auto_free(world)
	var main := FakeMain.new()
	add_child(main)
	auto_free(main)
	editor.setup(main, world, null)
	editor.set_request_override(Callable(self, "_fake"))
	editor.parallel_tracks().set_corridor_factory(func() -> Object:
		var corridor := RecordingCorridor.new()
		corridor.set_sources(Callable(self, "_der_list"), Callable(self, "_der_page"))
		return corridor)
	assert_bool(await editor.enter(_REF)).is_true()
	return editor


## The reference edit of version `version`: the reference keeps its length, the derived track's span ends `delta` further on.
func _reference_edit(editor: AlignmentEditor, version: int, before_end: float, delta: float) -> void:
	_version = version
	_revision = version
	var spans := [
		{"alignment_id": _REF, "before_start": 40.0, "before_end": 60.0, "after_start": 40.0, "after_end": 60.0, "delta": 0.0},
		{"alignment_id": _DER, "before_start": 40.0, "before_end": before_end, "after_start": 40.0, "after_end": before_end + delta, "delta": delta},
	]
	await editor._on_document_changed({"revision": version, "added": [], "changed": [_REF, _DER], "removed": [], "spans": spans, "full": false})


## The derived track's chunk indices asked for by `chunk_indices` since the `from`-th request.
func _der_pages_asked(from: int) -> Array:
	var found: Array = []
	for call: Dictionary in _sent.slice(from):
		if call["method"] == "alignment.track_mesh" and call["params"].get("alignment_id") == _DER and call["params"].has("chunk_indices"):
			found.append(Array(call["params"]["chunk_indices"]))
	return found


## Contract 1: a reference edit that lengthens the derived track's span by 2 m commits with only the derived span's chunks rebuilt: the
## chunks that reach into the span and those up to the first one kept (1 to 3), asked for in one request. The chunk after them is asked
## for only after the commit, by the refresh, which then leaves the track as a full build draws it. Kills the mutant "the derived tail
## refreshed synchronously".
func test_a_derived_tracks_chunks_after_its_span_are_read_after_the_commit() -> void:
	var editor := await _editor_with_real_derived_track()
	var tracks := editor.parallel_tracks()
	var corridor := tracks.corridor(_DER) as RecordingCorridor
	assert_array(Array(corridor.chunk_indices())).is_equal([0, 1, 2, 3])
	_der_lengths = {2: 102.0}
	var sent_before := _sent.size()
	await _reference_edit(editor, 2, 60.0, 2.0)
	assert_int(tracks.deferred_count()).is_equal(1)
	assert_bool(tracks.is_refreshing(_DER)).append_failure_message("the refresh ended before the commit did").is_true()
	assert_array(_der_pages_asked(sent_before)).append_failure_message("the commit asked for more than the span's chunks").is_equal([[1, 2, 3]])
	assert_int(corridor.stale_count()).append_failure_message("the chunk after the span was not kept until its refresh").is_equal(1)
	var frames := tracks.frames(_DER)
	assert_float(float(frames.result["station_end"])).is_equal(102.0)
	await _await_refresh(tracks)
	assert_bool(tracks.is_refreshing(_DER)).is_false()
	assert_array(_der_pages_asked(sent_before)).is_equal([[1, 2, 3], [4]])
	assert_array(Array(corridor.chunk_indices())).is_equal([0, 1, 2, 3, 4])
	assert_int(corridor.stale_count()).is_equal(0)
	var full := _table_reply(_DER, 2, 0.0, INF)
	for key in full.blobs:
		assert_bool(tracks.frames(_DER).blobs.get(key) == full.blobs[key]).append_failure_message(
			"after the refresh the derived track's %s differs from a full fetch" % key).is_true()
	await get_tree().process_frame  # the chunks removed are freed


## Contract 1: a newer change supersedes a running refresh. Nothing the first refresh asked for is applied after the second change
## arrived, and once the second refresh ends the track is the second version's. Kills the mutant "a superseded refresh not cancelled".
func test_a_newer_change_supersedes_the_derived_tracks_running_refresh() -> void:
	var editor := await _editor_with_real_derived_track()
	var tracks := editor.parallel_tracks()
	var corridor := tracks.corridor(_DER) as RecordingCorridor
	_der_lengths = {2: 102.0, 3: 103.0}
	await _reference_edit(editor, 2, 60.0, 2.0)
	assert_bool(tracks.is_refreshing(_DER)).append_failure_message("the test needs the first refresh running").is_true()
	var applied_before := corridor.applied.size()
	var sent_before := _sent.size()
	await _reference_edit(editor, 3, 62.0, 1.0)
	await _await_refresh(tracks)
	assert_array(_der_pages_asked(sent_before)).append_failure_message(
		"the first refresh went on asking after the second change arrived").is_equal([[1, 2, 3], [4]])
	var later := corridor.applied.slice(applied_before)
	assert_bool(later.is_empty()).is_false()
	assert_array(later.filter(func(version: int) -> bool: return version != 3)).append_failure_message(
		"a reply of the first refresh was applied after the second change: %s" % str(later)).is_empty()
	assert_array(Array(corridor.chunk_indices())).is_equal([0, 1, 2, 3, 4])
	assert_int(corridor.stale_count()).is_equal(0)
	assert_float(float(tracks.frames(_DER).result["station_end"])).is_equal(103.0)
	await get_tree().process_frame  # the chunks removed are freed


## A move of the editor's generation counter (leaving edit mode, a reload) ends the derived track's refresh too.
func test_the_editors_generation_ends_the_derived_tracks_refresh() -> void:
	var editor := await _editor_with_real_derived_track()
	var tracks := editor.parallel_tracks()
	var corridor := tracks.corridor(_DER) as RecordingCorridor
	_der_lengths = {2: 102.0}
	await _reference_edit(editor, 2, 60.0, 2.0)
	assert_bool(tracks.is_refreshing(_DER)).is_true()
	var applied_before := corridor.applied.size()
	editor._supersede_tail()
	for i in 10:
		await get_tree().process_frame
	assert_int(corridor.applied.size()).append_failure_message("the refresh went on after the generation moved").is_equal(applied_before)
	assert_bool(tracks.is_refreshing(_DER)).append_failure_message("the ended refresh is still reported as running").is_false()


func _await_refresh(tracks: ParallelTracks) -> void:
	for i in 120:
		if not tracks.is_refreshing_any():
			return
		await get_tree().process_frame


# --- the locked handles and the readout card -----------------------------------------------------------------

func test_a_derived_tracks_handles_are_locked_and_a_press_on_one_starts_no_drag() -> void:
	var parts: Array = await _view_from_above(_DER)
	var editor: AlignmentEditor = parts[0]
	var world: SubViewport = parts[1]
	var handles := editor.handles()
	assert_bool(handles.is_locked()).is_true()
	var reason := handles.lock_reason()
	assert_str(reason).contains(_REF_NAME)
	var press := handles.screen_position(1)
	assert_vector(press).is_equal_approx(Vector2(400.0, 300.0), Vector2(0.5, 0.5))
	_push_button(world, press, true)
	assert_bool(editor.tool().is_active()).append_failure_message("a press on a locked handle started a drag").is_false()
	_push_motion(world, press + Vector2(60.0, 0.0), press)
	for i in 4:
		await get_tree().process_frame
	_push_button(world, press + Vector2(60.0, 0.0), false)
	for i in 4:
		await get_tree().process_frame
	assert_int(_sent_of("design.preview").size()).is_equal(0)
	assert_int(_sent_of("design.edit").size()).is_equal(0)
	assert_bool(_statuses.has(reason)).append_failure_message("the press did not say why: %s" % str(_statuses)).is_true()
	assert_bool(editor.card().visible).is_true()
	assert_str(editor.card().readout_text()).contains(reason)


func test_a_ctrl_press_on_a_locked_tangent_inserts_no_pi() -> void:
	var parts: Array = await _view_from_above(_DER)
	var editor: AlignmentEditor = parts[0]
	var world: SubViewport = parts[1]
	var on_tangent := (editor.handles().screen_position(0) + editor.handles().screen_position(1)) * 0.5
	_push_button(world, on_tangent, true, true)
	_push_button(world, on_tangent, false, true)
	for i in 4:
		await get_tree().process_frame
	assert_int(_sent_of("design.edit").size()).is_equal(0)


func test_the_reference_tracks_handles_stay_draggable() -> void:
	var editor := await _editor_on(_REF)
	assert_bool(editor.handles().is_locked()).is_false()
	editor.handles().set_locked("x")
	assert_bool(editor.handles().is_locked()).is_true()
	editor.handles().set_locked("")
	assert_bool(editor.handles().is_locked()).is_false()


## Contract item "The cross-reference": the card over a derived track's PI shows the station the backend maps onto the reference.
func test_the_card_over_a_derived_pi_shows_its_reference_station_from_the_backend() -> void:
	var editor := await _editor_on(_DER)
	await editor._on_hovered(1, Vector2(10.0, 10.0))
	var asked := _sent_of("design.reference_station")
	assert_int(asked.size()).is_equal(1)
	assert_str(String(asked[0]["params"]["design_id"])).is_equal(_DER)
	assert_array(asked[0]["params"]["stations"]).is_equal([49.75])
	var mapped := 49.75 + 1.25
	assert_float(float(editor.cross_reference().get("reference_station", -1.0))).is_equal(mapped)
	assert_str(editor.card().readout_text()).contains(Fmt.station(mapped))
	assert_str(editor.card().readout_text()).contains(Fmt.station(49.75))
	assert_str(editor.card().readout_text()).contains(editor.handles().lock_reason())
	assert_bool(editor.card().keep_chainage_shown()).append_failure_message("a locked handle starts no edit to keep the chainage of").is_false()


func test_a_new_hover_clears_the_cross_reference_of_the_last_one() -> void:
	var editor := await _editor_on(_DER)
	await editor._on_hovered(1, Vector2(10.0, 10.0))
	assert_int(int(editor.cross_reference().get("index", -1))).is_equal(1)
	editor.handles().hovered.emit(2, Vector2(10.0, 10.0))
	editor.handles().hovered.emit(-1, Vector2(10.0, 10.0))
	for i in 4:
		await get_tree().process_frame
	assert_bool(editor.cross_reference().is_empty()).append_failure_message("the cross reference still names PI 1").is_true()
	await editor._on_hovered(1, Vector2(10.0, 10.0))
	assert_int(int(editor.cross_reference().get("index", -1))).is_equal(1)
	editor.leave()
	assert_bool(editor.cross_reference().is_empty()).append_failure_message("leaving edit mode kept the cross reference").is_true()


func test_a_reference_station_reply_after_the_pointer_left_is_dropped() -> void:
	var editor := await _editor_on(_DER)
	editor.handles().hovered.emit(1, Vector2(10.0, 10.0))
	editor.handles().hovered.emit(-1, Vector2(10.0, 10.0))
	for i in 4:
		await get_tree().process_frame
	assert_int(_sent_of("design.reference_station").size()).is_equal(1)
	assert_bool(editor.cross_reference().is_empty()).is_true()
	assert_bool(editor.card().visible).is_false()


func test_a_detached_track_has_its_handles_unlocked() -> void:
	var editor := await _editor_on(_DER)
	assert_bool(editor.handles().is_locked()).is_true()
	_derived = false
	_revision = 2
	await editor._on_document_changed({"revision": 2, "added": [], "changed": [_DER], "removed": [], "spans": [], "full": false})
	assert_bool(editor.handles().is_locked()).append_failure_message("a detached track stayed locked").is_false()
	assert_array(editor.parallel_tracks().ids()).is_empty()


# --- the Inspector section ----------------------------------------------------------------------------------

func _derived_session() -> DesignSession:
	var session := DesignSession.new(_DER)
	session.apply(_design_get(_DER))
	return session


func _section() -> DerivedTrackSection:
	var section := DerivedTrackSection.new()
	add_child(section)
	auto_free(section)
	section.bind(Callable(self, "_fake"))
	section.show_track(_derived_session(), _REF_NAME)
	return section


func test_the_section_shows_the_reference_the_side_and_the_spacing_rule() -> void:
	var section := _section()
	assert_bool(section.visible).is_true()
	assert_str(section.source_text()).contains(_REF_NAME)
	assert_str(section.side_text()).is_equal(tr("Side: left"))
	assert_float(section.field("d").value()).is_equal(4.0)
	assert_float(section.field("widening/0/max_radius_m").value()).is_equal(300.0)
	assert_float(section.field("widening/1/e_m").value()).is_equal(0.1)
	var cant := section.field("cant/1")
	assert_str(cant.text).is_empty()
	assert_str(cant.placeholder_text).contains(Fmt.number(80.0, 1))
	assert_object(section.field("cant/0")).is_null()


func test_a_reference_design_shows_no_derived_section() -> void:
	var section := DerivedTrackSection.new()
	add_child(section)
	auto_free(section)
	var session := DesignSession.new(_REF)
	session.apply(_design_get(_REF))
	section.show_track(session, "")
	assert_bool(section.visible).is_false()


func _sent_rule() -> Dictionary:
	var sent := _sent_of("design.set_spacing_rule")
	assert_int(sent.size()).is_equal(1)
	assert_str(String(sent[0]["params"]["design_id"])).is_equal(_DER)
	return sent[0]["params"]["rule"]


func test_editing_the_spacing_sends_the_whole_rule_with_the_new_spacing() -> void:
	var section := _section()
	var field := section.field("d")
	field.text = "4.5"
	field.text_changed.emit("4.5")
	await section._commit("d")
	var expected := _RULE.duplicate(true)
	expected["d"] = 4.5
	assert_dict(_sent_rule()).is_equal(expected)


## A change of the track that arrives while its spacing is typed (F611): the typing goes on, in the same field.
func test_a_change_of_the_track_does_not_take_away_what_is_typed() -> void:
	var section := _section()
	section.field("d").grab_focus()
	section.field("d").edit()
	section.field("d").text = "4.2"
	section.field("d").text_changed.emit("4.2")
	section.field("d").caret_column = 3
	section.show_track(_derived_session(), _REF_NAME)
	var field := section.field("d")
	assert_bool(field.is_editing()).is_true()
	assert_str(field.text).is_equal("4.2")
	assert_int(field.caret_column).is_equal(3)
	assert_float(field.value()).is_equal(4.2)
	section.field("cant/1").grab_focus()
	section.field("cant/1").edit()
	var session := _derived_session()
	session.spacing_rule()["cant"] = [{"pi_index": 1, "cant_mm": 60.0}]
	section.show_track(session, _REF_NAME)
	assert_str(section.field("cant/1").text).is_equal(Fmt.number(60.0, 1))


func test_an_untouched_field_sends_nothing() -> void:
	var section := _section()
	await section._commit("d")
	await section._commit("widening/0/e_m")
	await section._commit("cant/1")
	assert_int(_sent_of("design.set_spacing_rule").size()).is_equal(0)


func test_editing_a_widening_row_sends_that_row_changed() -> void:
	var section := _section()
	var field := section.field("widening/0/e_m")
	field.text = "0.25"
	field.text_changed.emit("0.25")
	await section._commit("widening/0/e_m")
	var rule := _sent_rule()
	assert_float(float(rule["widening"][0]["e_m"])).is_equal(0.25)
	assert_float(float(rule["widening"][1]["e_m"])).is_equal(0.1)
	assert_float(float(rule["d"])).is_equal(4.0)


func test_a_widening_row_is_removed_and_added_by_its_buttons() -> void:
	var section := _section()
	section.widening_button(0).pressed.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(_sent_rule()["widening"]).is_equal([{"max_radius_m": 600.0, "e_m": 0.1}])
	_sent.clear()
	section.widening_button(-1).pressed.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	var rows: Array = _sent_rule()["widening"]
	assert_int(rows.size()).is_equal(3)
	assert_dict(rows[2]).is_equal({"max_radius_m": 600.0 * DerivedTrackSection.NEXT_ROW_FACTOR, "e_m": 0.0})


func test_a_curves_own_cant_is_set_and_cleared() -> void:
	var section := _section()
	var field := section.field("cant/1")
	field.text = "95"
	field.text_changed.emit("95")
	await section._commit("cant/1")
	assert_array(_sent_rule()["cant"]).is_equal([{"pi_index": 1, "cant_mm": 95.0}])
	var rule := DerivedTrackSection.rule_with_cant(_RULE, 1, 95.0)
	assert_array(DerivedTrackSection.rule_with_cant(rule, 1, null)["cant"]).is_empty()
	assert_float(float(DerivedTrackSection.cant_override(rule, 1))).is_equal(95.0)
	assert_object(DerivedTrackSection.cant_override(rule, 2)).is_null()


func test_a_refused_rule_shows_the_backends_sentence_and_puts_the_value_back() -> void:
	var section := _section()
	_refuse["design.set_spacing_rule"] = "the widening of 0.3 m at PI 1 needs a longer transition"
	var field := section.field("d")
	field.text = "9"
	field.text_changed.emit("9")
	await section._commit("d")
	assert_str(section.error_text()).is_equal("the widening of 0.3 m at PI 1 needs a longer transition")
	assert_float(section.field("d").value()).is_equal(4.0)
	assert_str(section.field("d").text).is_equal(Fmt.number(4.0, 3))


func test_a_track_of_an_earlier_version_says_how_far_off_it_is_and_sends_its_own_rule_to_be_derived_again() -> void:
	var section := _section()
	assert_bool(section.derive_again_button().visible).is_false()
	var session := _derived_session()
	session.derived["outdated_mm"] = 86.4
	section.show_track(session, "Main line")
	assert_bool(section.derive_again_button().visible).is_true()
	assert_str((section.find_child("Outdated", true, false) as Label).text).contains("86 mm")
	section.derive_again_button().pressed.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_float(float(_sent_rule()["d"])).is_equal(4.0)


func test_detach_sends_design_detach() -> void:
	var section := _section()
	section.detach_button().pressed.emit()
	await get_tree().process_frame
	await get_tree().process_frame
	var sent := _sent_of("design.detach")
	assert_int(sent.size()).is_equal(1)
	assert_dict(sent[0]["params"]).is_equal({"design_id": _DER})


# --- the dialog of Add parallel track… ---------------------------------------------------------------------

func test_an_unchanged_default_spacing_sends_no_rule_so_the_backend_takes_the_template() -> void:
	var built := ParallelTrackDialog.add_params(_REF, ParallelTrackDialog.SIDE_LEFT, 4.0, _RULE)
	assert_dict(built["params"]).is_equal({"reference_id": _REF, "side": 1})
	var changed := ParallelTrackDialog.add_params(_REF, ParallelTrackDialog.SIDE_RIGHT, 4.5, _RULE)
	assert_dict(changed["params"]).is_equal({"reference_id": _REF, "side": -1, "rule": {"d": 4.5, "widening": _RULE["widening"]}})
	var no_default := ParallelTrackDialog.add_params(_REF, ParallelTrackDialog.SIDE_LEFT, 3.0, {})
	assert_dict(no_default["params"]).is_equal({"reference_id": _REF, "side": 1, "rule": {"d": 3.0}})
	assert_bool(ParallelTrackDialog.add_params(_REF, 1, null, _RULE).has("error")).is_true()
	assert_bool(ParallelTrackDialog.add_params(_REF, 1, 0.0, _RULE).has("error")).is_true()


func test_the_hint_reads_the_missing_default_by_its_key() -> void:
	var no_template := ParallelTrackDialog.hint_of({"rule": null, "missing": {"key": ParallelTrackDialog.MISSING_TEMPLATE, "args": {}, "message": "x"}})
	var no_spacing := ParallelTrackDialog.hint_of({"rule": null, "missing": {"key": ParallelTrackDialog.MISSING_SPACING, "args": {"template": "single"}, "message": "x"}})
	assert_str(no_spacing).contains("single")
	assert_str(no_spacing).is_not_equal(no_template)
	assert_str(no_template).not_contains("x")
	assert_str(ParallelTrackDialog.hint_of({"template": "heavy_rail_double", "rule": _RULE})).contains("heavy_rail_double")


func _dialog() -> ParallelTrackDialog:
	var dialog := ParallelTrackDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.requester = Callable(self, "_fake")
	return dialog


func test_the_dialog_starts_at_the_backends_default_and_adds_the_track() -> void:
	var dialog := _dialog()
	var added: Array = []
	dialog.added.connect(func(design_id: String, reference_id: String) -> void: added.append([design_id, reference_id]))
	await dialog.open_for(_REF)
	assert_int(_sent_of("design.parallel_default").size()).is_equal(1)
	assert_float(dialog.spacing_field().value()).is_equal(float(_RULE["d"]))
	assert_str(dialog.hint_text()).contains("heavy_rail_double")
	dialog.side_choice().select(1)
	assert_bool(await dialog.submit()).is_true()
	var sent := _sent_of("design.add_parallel")
	assert_int(sent.size()).is_equal(1)
	assert_dict(sent[0]["params"]).is_equal({"reference_id": _REF, "side": -1})
	assert_array(added).is_equal([["new-track", _REF]])
	assert_bool(dialog.visible).is_false()
	dialog.hide()


func test_a_refused_track_keeps_the_dialog_open_with_the_backends_sentence() -> void:
	var dialog := _dialog()
	await dialog.open_for(_REF)
	_refuse["design.add_parallel"] = "a spacing of 520 m is larger than the radius at PI 1"
	assert_bool(await dialog.submit()).is_false()
	assert_str(dialog.error_text()).is_equal("a spacing of 520 m is larger than the radius at PI 1")
	assert_bool(dialog.visible).is_true()
	dialog.hide()


func test_the_ribbon_command_opens_the_dialog_for_the_design_in_edit_mode() -> void:
	var editor := await _editor_on(_REF)
	await editor.on_command(Ribbon.CMD_ADD_PARALLEL)
	assert_str(editor.parallel_dialog().reference_id()).is_equal(_REF)
	assert_bool(editor.parallel_dialog().visible).is_true()
	assert_float(editor.parallel_dialog().spacing_field().value()).is_equal(float(_RULE["d"]))
	editor.parallel_dialog().hide()


## A corridor built again at once (a design entered again, from cached pages) keeps the names its chunks are patched by: the old
## chunks leave the tree when it is cleared, so a new `Chunk0` is not renamed, and a span patch replaces it instead of drawing a second.
func test_a_cleared_corridor_frees_its_chunk_names_at_once() -> void:
	var corridor: TrackCorridor = auto_free(TrackCorridor.new())
	add_child(corridor)
	var old := Node3D.new()
	old.name = "Chunk0"
	corridor.add_child(old)
	corridor._wrappers.append(old)
	corridor._sleeper_fields.append(null)
	corridor._tile_origins.append(Vector3.ZERO)
	corridor.clear()
	assert_int(corridor.get_child_count()).is_equal(0)
	var fresh := Node3D.new()
	fresh.name = "Chunk0"
	corridor.add_child(fresh)
	assert_str(String(fresh.name)).is_equal("Chunk0")


## T-244: the extent of a partial track. Both stations filled send the extent, both empty send none, and one filled is refused with a
## sentence before anything is sent.
func test_both_extent_stations_are_sent_when_both_are_filled() -> void:
	var built := ParallelTrackDialog.add_params(_REF, ParallelTrackDialog.SIDE_LEFT, 4.0, _RULE, 1200.0, 3500.0)
	assert_bool(built["params"].has("extent")).is_true()
	assert_dict(built["params"]["extent"]).is_equal({"station_from": 1200.0, "station_to": 3500.0})


func test_empty_extent_stations_send_no_extent_and_keep_the_whole_track_request() -> void:
	var built := ParallelTrackDialog.add_params(_REF, ParallelTrackDialog.SIDE_LEFT, 4.0, _RULE, null, null)
	assert_bool(built["params"].has("extent")).is_false()
	assert_dict(built["params"]).is_equal({"reference_id": _REF, "side": ParallelTrackDialog.SIDE_LEFT})


func test_one_filled_extent_station_is_refused_with_a_sentence_and_nothing_is_sent() -> void:
	var one := ParallelTrackDialog.add_params(_REF, ParallelTrackDialog.SIDE_LEFT, 4.0, _RULE, 1200.0, null)
	assert_bool(one.has("error")).is_true()
	assert_str(String(one["error"])).contains("Fill both stations")
	assert_bool(one.has("params")).is_false()
	var other := ParallelTrackDialog.add_params(_REF, ParallelTrackDialog.SIDE_LEFT, 4.0, _RULE, null, 3500.0)
	assert_bool(other.has("error")).is_true()


func test_the_cursor_button_takes_the_shared_cursor_station_into_its_field() -> void:
	var dialog := _dialog()
	await dialog.open_for(_REF)
	assert_bool(dialog.from_cursor_button().disabled).is_true()
	EventBus.station_hovered.emit(_REF, 2000.5, &"view")
	assert_bool(dialog.from_cursor_button().disabled).is_false()
	dialog.from_cursor_button().pressed.emit()
	assert_float(dialog.from_field().value()).is_equal(2000.5)
	EventBus.station_hovered.emit(_DER, 9000.0, &"view")
	dialog.to_cursor_button().pressed.emit()
	assert_float(dialog.to_field().value()).is_equal(2000.5)
	dialog.to_field().set_value(3500.0)
	assert_bool(await dialog.submit()).is_true()
	var sent := _sent_of("design.add_parallel")
	assert_dict(sent[0]["params"]["extent"]).is_equal({"station_from": 2000.5, "station_to": 3500.0})
	dialog.hide()


func test_an_untouched_extent_sends_no_extent_on_submit() -> void:
	var dialog := _dialog()
	await dialog.open_for(_REF)
	assert_bool(await dialog.submit()).is_true()
	assert_bool(_sent_of("design.add_parallel")[0]["params"].has("extent")).is_false()
	dialog.hide()
