extends GdUnitTestSuite
## Stations keep their 64 bits from the backend to the screen and back (T-309, F464). 32 bits hold a station near 300 km to 31 mm: a
## region that ends there would reach past the design, and the rows of a frame table would be drawn up to 16 mm off.

const FIRST := 299_000.0
const LAST := 300_123.4567
const DESIGN := "far-line"
const Region := preload("res://tests/unit/test_section_editing_ui.gd")

var _sent: Array = []


func _table(stations: Array) -> IpcEnvelope:
	var coarse := PackedFloat32Array()
	var rest := PackedFloat32Array()
	var positions := PackedVector3Array()
	for station: float in stations:
		coarse.append(station)
		rest.append(station - coarse[coarse.size() - 1])
		positions.append(Vector3(station - FIRST, 0.0, 0.0))
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = {"alignment_id": DESIGN, "row_count": stations.size(), "station_start": stations[0], "station_end": stations.back()}
	envelope.blobs = {"station": coarse, "station_rest": rest, "position": positions}
	return envelope


func test_a_frame_tables_stations_are_the_backends_to_a_micrometre() -> void:
	var stations := [FIRST, 299_000.77, 300_122.913, LAST]
	var envelope := _table(stations)
	assert_float(absf(float(envelope.blobs["station"][3]) - LAST)).is_greater(1e-3)  # what 32 bits alone would give
	var table := AlignmentTable.from_envelope(envelope)
	for i in stations.size():
		assert_float(table.stations()[i]).is_equal_approx(stations[i], 1e-6)
	assert_float(table.position_at(299_000.77).x).is_equal_approx(0.77, 1e-6)


func test_a_moved_tail_keeps_the_part_that_32_bits_leave_out() -> void:
	var delta := 0.0137
	var patched := DesignPatch.splice_shifted(
		_table([FIRST, 299_100.3, 299_200.6, LAST]), _table([299_100.3, 299_200.6 + delta]), 299_100.3, 299_200.6, delta
	)
	var table := AlignmentTable.from_envelope(patched)
	assert_int(table.row_count()).is_equal(4)
	assert_float(table.stations()[3]).is_equal_approx(LAST + delta, 1e-6)


func test_a_region_added_at_the_end_of_a_far_design_ends_with_the_design() -> void:
	var panel := SectionRegionsPanel.new()
	add_child(panel)
	auto_free(panel)
	panel.set_request(func(method: String, params: Dictionary, _timeout: float = 0.0) -> IpcEnvelope:
		_sent.append([method, params])
		return ChecksFakes.envelope("res", {"design_id": DESIGN, "revision": 1, "regions": params.get("regions", [])}))
	panel.set_ends(PackedFloat64Array([FIRST, LAST]))
	panel.show_regions(DESIGN, [], Region.sections(), [], Vector2(FIRST, LAST))
	await panel.add_region()
	var regions: Array = _sent.back()[1]["regions"]
	assert_float(Vector2(FIRST, LAST).y).is_greater(LAST)  # the pair of 32-bit numbers the panel used to send
	assert_float(float(regions[0]["station_to"])).is_equal(LAST)


func test_a_station_picked_at_the_tracks_end_is_its_end() -> void:
	var tool := StructureTool.new()
	add_child(tool)
	auto_free(tool)
	tool._table = AlignmentTable.from_envelope(_table([FIRST, LAST]))
	assert_float(tool._on_table(Vector2(LAST, 0.0).x)).is_equal(LAST)
	assert_float(tool._on_table(299_500.0)).is_equal(299_500.0)
	assert_bool(is_nan(tool._on_table(NAN))).is_true()
