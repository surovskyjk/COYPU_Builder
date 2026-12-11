extends GdUnitTestSuite
## The span-local patch of the frame table (T-174, contract item 5, ADR 0013 §7): the head before the span, the backend's rows for
## the span, and the tail after it are joined so that each row keeps its own values, rotations included.


func _table(stations: PackedFloat32Array, lift: float) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	var rows := stations.size()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	var segments := PackedInt32Array()
	for i in rows:
		positions.append(Vector3(stations[i], lift, 0.0))
		rotation.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		segments.append(0)
	envelope.blobs = {
		"station": stations,
		"position": positions,
		"rotation": rotation,
		"roll": stations.duplicate(),
		"segment_index": segments,
	}
	envelope.result = {"alignment_id": "d1", "row_count": rows, "station_start": stations[0], "station_end": stations[rows - 1]}
	return envelope


func _stations(values: Array) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	for value in values:
		out.append(float(value))
	return out


func _whole() -> PackedFloat32Array:
	return _stations([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10])


func test_a_span_without_a_change_in_length_keeps_the_head_and_the_tail_and_replaces_the_span() -> void:
	var old := _table(_whole(), 0.0)
	var fresh := _table(_stations([4, 5, 6]), 1.0)
	var patched := DesignPatch.splice(old, fresh, 4.0, 6.0, true)
	var table := AlignmentTable.from_envelope(patched)
	assert_int(table.row_count()).is_equal(11)
	var stations: PackedFloat32Array = patched.blobs["station"]
	assert_array(Array(stations)).is_equal(Array(_whole()))
	var positions: PackedVector3Array = patched.blobs["position"]
	assert_float(positions[3].y).is_equal(0.0)
	assert_float(positions[4].y).is_equal(1.0)
	assert_float(positions[6].y).is_equal(1.0)
	assert_float(positions[7].y).is_equal(0.0)


## T-174 round 2: the backend's rows stop one station short of the span's end (its float64 grid row just past the end rounds onto the
## held float32 end). The tail must start at the first held row after the fresh rows, so no row is lost at the boundary.
func test_a_row_at_the_span_end_that_the_fresh_rows_leave_out_stays_in_the_tail() -> void:
	var old := _table(_whole(), 0.0)
	var fresh := _table(_stations([3, 4, 5]), 1.0)
	var patched := DesignPatch.splice(old, fresh, 3.0, 6.0, true)
	var stations: PackedFloat32Array = patched.blobs["station"]
	assert_array(Array(stations)).is_equal(Array(_whole()))
	assert_int(AlignmentTable.from_envelope(patched).row_count()).is_equal(11)


func test_a_span_with_a_change_in_length_takes_the_fresh_rows_to_the_end_and_drops_the_old_tail() -> void:
	var old := _table(_whole(), 0.0)
	var fresh := _table(_stations([4, 5, 6, 7, 8, 9, 10, 11, 12]), 2.0)
	fresh.result["station_end"] = 12.0
	var patched := DesignPatch.splice(old, fresh, 4.0, 6.0, false)
	var stations: PackedFloat32Array = patched.blobs["station"]
	assert_array(Array(stations)).is_equal(Array(_stations([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])))
	assert_float(float(patched.result["station_end"])).is_equal(12.0)
	assert_int(int(patched.result["row_count"])).is_equal(13)


func test_the_rotation_keeps_four_values_per_row_through_the_join() -> void:
	var old := _table(_whole(), 0.0)
	var fresh := _table(_stations([4, 5, 6]), 1.0)
	var patched := DesignPatch.splice(old, fresh, 4.0, 6.0, true)
	var rotation: PackedFloat32Array = patched.blobs["rotation"]
	assert_int(rotation.size()).is_equal(44)
	assert_float(rotation[43]).is_equal(1.0)


func test_a_span_at_the_start_takes_no_head() -> void:
	var old := _table(_whole(), 0.0)
	var fresh := _table(_stations([0, 1, 2]), 3.0)
	var patched := DesignPatch.splice(old, fresh, 0.0, 2.0, true)
	var positions: PackedVector3Array = patched.blobs["position"]
	assert_int(positions.size()).is_equal(11)
	assert_float(positions[0].y).is_equal(3.0)
	assert_float(positions[3].y).is_equal(0.0)


func test_the_chunks_that_overlap_a_span_are_named_and_the_ones_after_it_when_asked() -> void:
	var chunks: Array = [
		{"chunk_index": 0, "station_start": 0.0, "station_end": 250.0},
		{"chunk_index": 1, "station_start": 250.0, "station_end": 500.0},
		{"chunk_index": 2, "station_start": 500.0, "station_end": 750.0},
		{"chunk_index": 3, "station_start": 750.0, "station_end": 1000.0},
	]
	assert_array(Array(DesignPatch.chunks_overlapping(chunks, 300.0, 420.0))).is_equal([1])
	assert_array(Array(DesignPatch.chunks_overlapping(chunks, 300.0, 420.0, 420.0))).is_equal([1, 2, 3])


## Chunks of 250 m over an alignment of `length` m, the last ending at its end, as the chunk list gives them.
func _chunk_list(length: float) -> Array:
	var chunks: Array = []
	for index in ceili(length / 250.0):
		chunks.append({"chunk_index": index, "station_start": 250.0 * index, "station_end": minf(250.0 * (index + 1), length)})
	return chunks


func _span(before_start: float, before_end: float, after_end: float) -> Dictionary:
	return {
		"before_start": before_start, "before_end": before_end, "after_start": before_start, "after_end": after_end,
		"delta": after_end - before_end,
	}


## T-185 follow-up: a span patch fetches the chunks its span overlaps; when the length changed, also the last chunk and every chunk a
## longer alignment gained; and without kept chainage, every chunk from the span's new end on, also one that starts between the new
## and the old end of a shortened span.
func test_a_span_patch_fetches_the_new_last_chunk_and_the_gained_ones_when_the_length_changes() -> void:
	assert_array(Array(DesignPatch.span_chunks(_chunk_list(1000.0), _span(300.0, 420.0, 420.0), true))).is_equal([1])
	assert_array(Array(DesignPatch.span_chunks(_chunk_list(900.0), _span(300.0, 520.0, 420.0), true))).is_equal([1, 3])
	assert_array(Array(DesignPatch.span_chunks(_chunk_list(700.0), _span(300.0, 800.0, 500.0), true))).is_equal([1, 2])
	assert_array(Array(DesignPatch.span_chunks(_chunk_list(1100.0), _span(300.0, 420.0, 520.0), true))).is_equal([1, 2, 3, 4])
	assert_array(Array(DesignPatch.span_chunks(_chunk_list(980.0), _span(230.0, 260.0, 240.0), false))).is_equal([0, 1, 2, 3])
	assert_array(Array(DesignPatch.span_chunks(_chunk_list(1020.0), _span(230.0, 260.0, 280.0), false))).is_equal([0, 1, 2, 3, 4])


## T-185 round 3: the tail refresh takes the chunks after the span's last one that the patch did not rebuild, only when the length
## changed and the chainage is kept.
func test_the_tail_is_the_chunks_after_the_span_the_patch_left_out() -> void:
	var lengthened := _chunk_list(1100.0)
	var span := _span(300.0, 420.0, 520.0)
	var fetched := DesignPatch.span_chunks(lengthened, span, true)
	assert_array(Array(fetched)).is_equal([1, 2, 3, 4])
	assert_array(Array(DesignPatch.tail_chunks(lengthened, span, true, fetched))).is_empty()
	var longer := _chunk_list(2100.0)
	var near_start := _span(100.0, 120.0, 220.0)
	var first := DesignPatch.span_chunks(longer, near_start, true)
	assert_array(Array(first)).is_equal([0, 7, 8])
	assert_array(Array(DesignPatch.tail_chunks(longer, near_start, true, first))).is_equal([1, 2, 3, 4, 5, 6])
	assert_array(Array(DesignPatch.tail_chunks(longer, near_start, false, DesignPatch.span_chunks(longer, near_start, false)))).is_empty()
	assert_array(Array(DesignPatch.tail_chunks(longer, _span(100.0, 120.0, 120.0), true, Array([0], TYPE_INT, "", null)))).is_empty()


func test_the_chunk_count_is_one_past_the_largest_chunk_index() -> void:
	assert_int(DesignPatch.chunk_count(_chunk_list(700.0))).is_equal(3)
	assert_int(DesignPatch.chunk_count(_chunk_list(1000.0))).is_equal(4)
	assert_int(DesignPatch.chunk_count([])).is_equal(0)


## T-185: the changed chunks go in one `chunk_indices` request while their blobs fit; past the byte bound they are cut into runs, in
## order, and a chunk over the bound on its own is a run of its own.
func test_the_changed_chunks_are_one_request_until_their_blobs_outgrow_the_bound() -> void:
	var chunks: Array = []
	for index in 4:
		# 10 vertices (32 bytes each) and 30 indices (4 bytes each) per surface: 440 bytes, so 880 bytes per two-surface chunk.
		for surface in ["rail_left", "ballast"]:
			chunks.append({"chunk_index": index, "surface": surface, "vertex_count": 10, "index_count": 30})
	var wanted: Array[int] = [0, 1, 2, 3]
	assert_array(DesignPatch.track_batches(chunks, wanted, 4 * 880)).is_equal([[0, 1, 2, 3]])
	assert_array(DesignPatch.track_batches(chunks, wanted, 2 * 880)).is_equal([[0, 1], [2, 3]])
	assert_array(DesignPatch.track_batches(chunks, wanted, 3 * 880 - 1)).is_equal([[0, 1], [2, 3]])
	assert_array(DesignPatch.track_batches(chunks, wanted, 100)).is_equal([[0], [1], [2], [3]])
	var none: Array[int] = []
	assert_array(DesignPatch.track_batches(chunks, none, 100)).is_empty()


func test_a_change_of_length_is_judged_beyond_rounding() -> void:
	assert_bool(DesignPatch.changes_length(0.0)).is_false()
	assert_bool(DesignPatch.changes_length(1e-12)).is_false()
	assert_bool(DesignPatch.changes_length(0.5)).is_true()
