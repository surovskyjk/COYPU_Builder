extends GdUnitTestSuite
## The sleeper stations of a track (T-224 A): one rule for the IFC export and the client. The stations are
## `station_start + k * spacing_m` (a product), a station inside a closed excluded range has no sleeper, and a chunk
## `[lo, hi)` shows `lo <= s < hi` with the chunk that reaches the track's end also taking `s = hi`. The cases are read
## from `shared/golden/sleepers.json`, the same file the backend's `tests/test_track_sleepers.py` reads.

const _TOL := 1e-9


func _golden() -> Dictionary:
	return GoldenLoader.load_golden("sleepers")


func _case(name: String) -> Dictionary:
	for item: Dictionary in _golden()["cases"]:
		if item["name"] == name:
			return item
	return {}


func test_stations_match_every_golden_case() -> void:
	for item: Dictionary in _golden()["cases"]:
		var got := SleeperField.stations(
			float(item["station_start"]), float(item["station_end"]), float(item["spacing_m"]), item["excluded"]
		)
		var want: Array = item["stations"]
		assert_int(got.size()).append_failure_message("%s: station count" % item["name"]).is_equal(want.size())
		for i in mini(got.size(), want.size()):
			assert_float(got[i]).append_failure_message("%s: station %d" % [item["name"], i]).is_equal_approx(
				float(want[i]), _TOL
			)


func test_each_chunk_takes_exactly_the_golden_stations_of_its_rule() -> void:
	for item: Dictionary in _golden()["cases"]:
		var stations: Array = item["stations"]
		var start := float(item["station_start"])
		var end := float(item["station_end"])
		var spacing := float(item["spacing_m"])
		var excluded: Array = item["excluded"]
		for chunk: Dictionary in item["chunks"]:
			var span := SleeperField.chunk_range(start, end, spacing, float(chunk["lo"]), float(chunk["hi"]))
			var got := PackedFloat64Array()
			for k in range(span.x, span.y):
				var station := start + float(k) * spacing
				if not SleeperField.is_excluded(station, excluded):
					got.append(station)
			var want: Array = chunk["indices"]
			var label := "%s chunk [%s, %s)" % [item["name"], chunk["lo"], chunk["hi"]]
			assert_int(got.size()).append_failure_message("%s: count" % label).is_equal(want.size())
			for i in mini(got.size(), want.size()):
				assert_float(got[i]).append_failure_message("%s: station %d" % [label, i]).is_equal_approx(
					float(stations[int(want[i])]), _TOL
				)


func test_the_chunks_of_each_case_partition_its_stations() -> void:
	for item: Dictionary in _golden()["cases"]:
		var seen := {}
		for chunk: Dictionary in item["chunks"]:
			for index: Variant in chunk["indices"]:
				assert_bool(seen.has(index)).append_failure_message("%s: station %d in two chunks" % [item["name"], index]).is_false()
				seen[index] = true
		assert_int(seen.size()).append_failure_message("%s: stations in no chunk" % item["name"]).is_equal(item["stations"].size())


func test_a_station_on_a_chunk_boundary_belongs_to_the_chunk_it_starts() -> void:
	# station 417 * 0.6 is 250.2: the first chunk ends there, the next starts there. Accumulating the pitch gives
	# 250.19999999999834, which would drop the sleeper into the first chunk.
	var item := _case("chunk_boundary")
	var boundary := 417.0 * 0.6
	var first := SleeperField.chunk_range(0.0, 500.0, 0.6, 0.0, boundary)
	var second := SleeperField.chunk_range(0.0, 500.0, 0.6, boundary, 500.0)
	assert_int(first.y).is_equal(417)
	assert_int(second.x).is_equal(417)
	assert_float(boundary).is_equal_approx(float(item["chunks"][1]["lo"]), _TOL)


func test_a_closed_excluded_range_removes_both_of_its_end_stations() -> void:
	var item := _case("excluded")
	var excluded: Array = item["excluded"]
	# 61.2 is 102 * 0.6, the closed end of the second range: it has no sleeper, so the counts are 201 - 18 - 3.
	assert_bool(SleeperField.is_excluded(61.2, excluded)).is_true()
	assert_bool(SleeperField.is_excluded(10.2, excluded)).is_true()
	assert_bool(SleeperField.is_excluded(62.4, excluded)).is_false()
	assert_int(item["stations"].size()).is_equal(180)


func test_the_last_chunk_takes_the_track_end_and_others_do_not() -> void:
	var open := SleeperField.chunk_range(0.0, 100.0, 10.0, 0.0, 100.0 - 1e-3)
	var closed := SleeperField.chunk_range(0.0, 100.0, 10.0, 0.0, 100.0)
	assert_int(open.y - open.x).is_equal(10)
	assert_int(closed.y - closed.x).is_equal(11)


func test_chunk_range_is_empty_for_a_spacing_that_is_not_positive() -> void:
	assert_bool(SleeperField.chunk_range(0.0, 100.0, 0.0, 0.0, 100.0) == Vector2i.ZERO).is_true()
	assert_bool(SleeperField.chunk_range(0.0, 100.0, -1.0, 0.0, 100.0) == Vector2i.ZERO).is_true()


func test_populated_chunks_of_a_table_sum_to_the_track_stations() -> void:
	var stations := PackedFloat32Array([0.0, 50.0, 100.0])
	var positions := PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(0.0, 0.0, -50.0), Vector3(0.0, 0.0, -100.0)])
	var rotations := PackedFloat32Array()
	for _row in stations.size():
		rotations.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "stations", "row_count": 3, "station_start": 0.0, "station_end": 100.0}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations}
	var table := AlignmentTable.from_envelope(envelope)

	var total := 0
	for chunk: Vector2 in [Vector2(0.0, 30.0), Vector2(30.0, 60.0), Vector2(60.0, 100.0)]:
		var field: SleeperField = auto_free(SleeperField.new())
		field.populate(table, chunk.x, chunk.y, 10.0)
		total += field.multimesh.instance_count
	assert_int(total).is_equal(SleeperField.stations(0.0, 100.0, 10.0).size())
	assert_int(total).is_equal(11)
