extends GdUnitTestSuite
## [TrackCorridor] without a backend (T-196): the pipelined build, and the re-keying of the chunks after a span that moved their
## stations. The fake track is a straight line along x, its station equal to x, cut into chunks of 100 m whose tile origins lie at
## their start; a page request resolves a frame after it was made.

const _ID := "track"
const _OTHER := "other"
const _CHUNK_M := 100.0
const _CHUNKS := 10

var _requests: Array[Dictionary] = []
var _in_flight := 0
var _most_in_flight := 0


func before_test() -> void:
	_requests.clear()
	_in_flight = 0
	_most_in_flight = 0


func _ok(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = result
	envelope.blobs = blobs
	return envelope


## The fake frame table: a row every metre from 0 to the end of the last chunk.
func _table(length_m: float = _CHUNK_M * _CHUNKS) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	for index in int(length_m) + 1:
		stations.append(float(index))
		positions.append(Vector3(float(index), 0.0, 0.0))
		rotation.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
	var zeros := PackedFloat32Array()
	zeros.resize(stations.size())
	var segment := PackedInt32Array()
	segment.resize(stations.size())
	return AlignmentTable.from_envelope(_ok({
		"alignment_id": _ID, "row_count": stations.size(), "station_start": 0.0, "station_end": length_m,
	}, {
		"station": stations, "position": positions, "rotation": rotation, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": segment,
	}))


func _info(index: int, from_m: float = 0.0) -> Dictionary:
	var start := from_m + _CHUNK_M * index
	return {
		"chunk_index": index, "surface": "ballast", "station_start": start, "station_end": start + _CHUNK_M,
		"tile_origin": [start, 0.0, 0.0], "vertex_count": 3, "index_count": 3,
	}


## One chunk's page, its stations from `from_m` on.
func _page(index: int, from_m: float = 0.0) -> IpcEnvelope:
	var suffix := "%d_ballast" % index
	return _ok({"alignment_id": _ID, "chunks": [_info(index, from_m)]}, {
		"vertices_" + suffix: PackedVector3Array([Vector3.ZERO, Vector3(_CHUNK_M, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)]),
		"normals_" + suffix: PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
		"uvs_" + suffix: PackedFloat32Array([0.0, 0.0, 1.0, 0.0, 0.0, 1.0]),
		"indices_" + suffix: PackedInt32Array([0, 1, 2]),
	})


func _list(id: String, _chunk_length_m: float, _spacing_m: float) -> Array:
	await get_tree().process_frame
	var listed: Array = []
	for index in _CHUNKS:
		listed.append(_info(index))
	_requests.append({"id": id, "list": true})
	return listed


func _fetch(id: String, chunk_index: int, _chunk_length_m: float, _spacing_m: float) -> IpcEnvelope:
	_requests.append({"id": id, "chunk": chunk_index})
	_in_flight += 1
	_most_in_flight = maxi(_most_in_flight, _in_flight)
	await get_tree().process_frame
	_in_flight -= 1
	return _page(chunk_index)


func _corridor(focus: Vector3 = Vector3.ZERO) -> TrackCorridor:
	var corridor := TrackCorridor.new()
	add_child(corridor)
	auto_free(corridor)
	corridor.set_sources(Callable(self, "_list"), Callable(self, "_fetch"))
	corridor.set_focus_source(func() -> Vector3: return focus)
	return corridor


func _chunk_requests(id: String) -> Array:
	return _requests.filter(func(r: Dictionary) -> bool: return r["id"] == id and r.has("chunk")).map(
		func(r: Dictionary) -> int: return int(r["chunk"]))


## Contract 2: a build keeps 4 chunk requests in flight, never more, asks for the chunks nearest the camera first, and keeps its chunks
## in the order of their index whatever order they arrive in. Kills the mutant "pipelining depth 1".
func test_a_build_keeps_four_requests_in_flight_and_asks_for_the_nearest_chunks_first() -> void:
	var corridor := _corridor(Vector3(650.0, 0.0, 0.0))
	await corridor.build(_ID, _table())
	assert_int(_most_in_flight).append_failure_message("the build did not keep 4 requests in flight").is_equal(TrackCorridor.PIPELINE_DEPTH)
	assert_array(_chunk_requests(_ID)).is_equal([6, 7, 5, 8, 4, 9, 3, 2, 1, 0])
	assert_array(Array(corridor.chunk_indices())).is_equal(range(_CHUNKS))
	for i in corridor.chunk_count():
		assert_vector(corridor.tile_origin_at(i)).is_equal(Vector3(_CHUNK_M * i, 0.0, 0.0))


func test_the_nearest_first_order_breaks_ties_by_index() -> void:
	var listed: Array = []
	for index in 4:
		listed.append(_info(index))
		listed.append(_info(index))  # a chunk is listed once per surface
	assert_array(TrackCorridor.nearest_first(listed, Vector3(150.0, 0.0, 0.0))).is_equal([1, 2, 0, 3])


## Contract 2: a track change cancels the requests still queued. A second build sends none of the first build's queued requests and
## builds none of its replies still in flight; the corridor shows the second track's chunks alone.
func test_a_newer_build_sends_none_of_the_requests_the_older_one_still_queued() -> void:
	var corridor := _corridor()
	corridor.build(_ID, _table())
	while _chunk_requests(_ID).is_empty():
		await get_tree().process_frame
	await corridor.build(_OTHER, _table())
	assert_int(_chunk_requests(_ID).size()).append_failure_message(
		"the first build went on asking after the second began: %s" % str(_chunk_requests(_ID))).is_equal(TrackCorridor.PIPELINE_DEPTH)
	assert_int(_chunk_requests(_OTHER).size()).is_equal(_CHUNKS)
	for i in 4:
		await get_tree().process_frame
	assert_str(corridor.alignment_id()).is_equal(_OTHER)
	assert_array(Array(corridor.chunk_indices())).is_equal(range(_CHUNKS))


func test_clear_sends_none_of_the_requests_still_queued() -> void:
	var corridor := _corridor()
	corridor.build(_ID, _table())
	while _chunk_requests(_ID).is_empty():
		await get_tree().process_frame
	corridor.clear()
	for i in 6:
		await get_tree().process_frame
	assert_int(_chunk_requests(_ID).size()).is_equal(TrackCorridor.PIPELINE_DEPTH)
	assert_int(corridor.chunk_count()).is_equal(0)


## Criterion 6: one build budget a frame for every corridor and refresh, so two tracks loading together share it rather than each
## spending its own. While the frame's budget is spent elsewhere (the charge runs first in each frame: it was connected before the builds
## awaited anything), neither corridor builds a chunk though their replies are in; once the budget is free, both build all of theirs.
func test_two_corridors_share_one_build_budget_a_frame() -> void:
	var spend := func() -> void: TrackCorridor.charge_frame_budget(TrackCorridor.BUILD_FRAME_BUDGET_USEC)
	get_tree().process_frame.connect(spend)
	var first := _corridor()
	var second := _corridor()
	first.build(_ID, _table())
	second.build(_OTHER, _table())
	for i in 8:
		await get_tree().process_frame
	assert_int(_chunk_requests(_ID).size() + _chunk_requests(_OTHER).size()).is_equal(2 * TrackCorridor.PIPELINE_DEPTH)
	assert_int(first.chunk_count() + second.chunk_count()).append_failure_message(
		"a corridor built chunks in frames whose budget was spent").is_equal(0)
	get_tree().process_frame.disconnect(spend)
	for i in 30:
		await get_tree().process_frame
	assert_int(first.chunk_count()).is_equal(_CHUNKS)
	assert_int(second.chunk_count()).is_equal(_CHUNKS)


## Contract 1: after a span patch that moved the stations after it, the chunks wholly after the span's old end keep their meshes, the
## very nodes, and are re-keyed by Δ: a pick there reads the old station plus Δ to 1e-9, and their station ranges moved by Δ. The chunks
## that reach into the span go. Kills the mutant "downstream chunks not re-keyed by Δ".
func test_rekey_keeps_the_chunks_after_the_span_and_a_pick_there_reads_the_old_station_plus_delta() -> void:
	var corridor := _corridor()
	var table := _table()
	await corridor.build(_ID, table)
	var point := Vector3(750.25, 0.0, 0.0)
	var before := corridor.station_at(point)
	assert_float(before).is_equal_approx(750.25, 1e-4)
	var kept := corridor.wrapper_at(7)
	var delta := 12.345678912
	var removed_from := corridor.rekey(250.0, 300.0, delta)
	assert_float(removed_from).append_failure_message("the chunk the span starts in goes").is_equal(200.0)
	assert_array(Array(corridor.chunk_indices())).is_equal([0, 1, 3, 4, 5, 6, 7, 8, 9])
	assert_int(corridor.stale_count()).is_equal(7)
	assert_float(absf(corridor.station_at(point) - (before + delta))).is_less_equal(1e-9)
	var at := Array(corridor.chunk_indices()).find(7)
	assert_object(corridor.wrapper_at(at)).is_same(kept)
	assert_bool(corridor.is_stale_at(at)).is_true()
	var drawn := corridor.station_range_at(at)
	assert_float(drawn[0]).is_equal(700.0 + delta)
	assert_float(drawn[1]).is_equal(800.0 + delta)
	for child in kept.get_children():
		if child is TrackChunk:
			assert_float((child as TrackChunk).station_start()).is_equal(700.0 + delta)
	assert_bool(corridor.is_stale_at(0)).append_failure_message("a chunk before the span was re-keyed").is_false()
	assert_float(corridor.station_at(Vector3(50.0, 0.0, 0.0))).is_equal_approx(50.0, 1e-4)
	await _freed()


func test_rekey_plan_names_what_rekey_would_remove_and_keep() -> void:
	var corridor := _corridor()
	await corridor.build(_ID, _table())
	var plan := corridor.rekey_plan(250.0, 300.0)
	assert_float(plan[0]).is_equal(200.0)
	assert_float(plan[1]).is_equal(300.0)
	assert_int(corridor.chunk_count()).append_failure_message("the plan changed the corridor").is_equal(_CHUNKS)
	plan = corridor.rekey_plan(950.0, 1000.0)
	assert_float(plan[1]).append_failure_message("no chunk starts after the end").is_equal(INF)


## A re-keyed chunk stays until new chunks cover it from end to end: a new chunk that covers it only in part leaves it, and the next one
## takes it away. [method TrackCorridor.drop_stale] takes the rest.
func test_a_re_keyed_chunk_goes_once_new_chunks_cover_it() -> void:
	var corridor := _corridor()
	var table := _table(_CHUNK_M * _CHUNKS + 50.0)
	await corridor.build(_ID, table)
	corridor.rekey(250.0, 300.0, 50.0)
	# the new chunks start at the same stations: chunk 3 now covers 300..400, and the re-keyed old chunk 3 lies at 350..450
	corridor.rebuild_chunk(table, _page(3), 3)
	corridor.drop_covered_stale()
	assert_int(corridor.stale_count()).is_equal(7)
	corridor.rebuild_chunk(table, _page(4), 4)
	corridor.drop_covered_stale()
	assert_int(corridor.stale_count()).append_failure_message("chunks 3 and 4 cover the old chunk 3 from 350 to 450").is_equal(6)
	corridor.drop_stale()
	assert_int(corridor.stale_count()).is_equal(0)
	assert_array(Array(corridor.chunk_indices())).is_equal([0, 1, 3, 4])
	await _freed()


## A second re-key while the chunks of the first still wait moves them again, so a pick there reads both changes.
func test_a_second_rekey_moves_the_chunks_still_waiting_again() -> void:
	var corridor := _corridor()
	await corridor.build(_ID, _table())
	var point := Vector3(850.5, 0.0, 0.0)
	var before := corridor.station_at(point)
	corridor.rekey(250.0, 300.0, 1.5)
	corridor.rekey(400.0, 500.0, -0.25)
	assert_float(absf(corridor.station_at(point) - (before + 1.25))).is_less_equal(1e-9)
	assert_array(Array(corridor.chunk_indices())).append_failure_message("the second span's chunks go").is_equal([0, 1, 5, 6, 7, 8, 9])
	await _freed()


## Coroutine: the chunks a test removed are freed at the end of a frame.
func _freed() -> void:
	await get_tree().process_frame


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


## A corridor built after a shift places each chunk at its tile origin less the render origin: `_build_chunk_group` hands every chunk its
## tile anchor, not zero (T-233).
func test_chunks_built_after_a_shift_sit_at_their_tile_origin_less_the_render_origin() -> void:
	Origin.shift_to(300.0, 0.0, 0.0)
	var corridor := _corridor()
	await corridor.build(_ID, _table())
	assert_int(corridor.chunk_count()).is_equal(_CHUNKS)
	for i in corridor.chunk_count():
		var chunk := corridor.wrapper_at(i).get_child(0) as Node3D
		assert_vector(chunk.position).is_equal_approx(Vector3(_CHUNK_M * i - 300.0, 0.0, 0.0), Vector3(1e-4, 1e-4, 1e-4))
