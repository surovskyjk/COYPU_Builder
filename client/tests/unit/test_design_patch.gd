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


func test_a_change_of_length_is_judged_beyond_rounding() -> void:
	assert_bool(DesignPatch.changes_length(0.0)).is_false()
	assert_bool(DesignPatch.changes_length(1e-12)).is_false()
	assert_bool(DesignPatch.changes_length(0.5)).is_true()
