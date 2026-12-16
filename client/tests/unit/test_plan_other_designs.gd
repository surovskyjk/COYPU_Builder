extends GdUnitTestSuite
## T-207 B: the plan overlay draws every other design's centreline muted, the selected design's annotations as before, and no hidden
## design. A mutant that draws only the selected design fails the first test.

const VIEW_PX := Vector2i(800, 600)
const _SELECTED := "plan-test"

var _viewport: SubViewport
var _rig: PlanViewMode
var _annotations: PlanAnnotations
var _table: AlignmentTable
var _entries: Array = []


func before_test() -> void:
	_entries = []


func _straight_table(length: float) -> AlignmentTable:
	var rows := int(length / 10.0) + 1
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotations := PackedFloat32Array()
	var zeros := PackedFloat32Array()
	for i in rows:
		stations.append(10.0 * i)
		positions.append(Vector3(0.0, 0.0, -10.0 * i))
		rotations.append_array(PackedFloat32Array([0.0, 0.0, 0.0, 1.0]))
		zeros.append(0.0)
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": "plan-test", "row_count": rows, "station_start": 0.0, "station_end": length}
	envelope.blobs = {"station": stations, "position": positions, "rotation": rotations, "roll": zeros, "pitch": zeros,
		"cant_mm": zeros, "curvature": zeros, "gradient": zeros, "elevation": zeros}
	return AlignmentTable.from_envelope(envelope)


func _scene() -> void:
	_viewport = SubViewport.new()
	_viewport.size = VIEW_PX
	_viewport.own_world_3d = true
	add_child(_viewport)
	auto_free(_viewport)
	_rig = PlanViewMode.new()
	_viewport.add_child(_rig)
	_rig.camera().current = true
	_table = _straight_table(2000.0)
	_rig.bind_corridor(null, _table)
	_rig.set_centre(_table.position64_at(1000.0))
	_rig.set_view_size(2500.0)
	_rig.update(0.0)
	_annotations = PlanAnnotations.new()
	_viewport.add_child(_annotations)
	_annotations.setup(Callable(_rig, "camera"), func() -> bool: return true, func() -> String: return _SELECTED,
		func() -> AlignmentTable: return _table, _rig)
	_annotations.set_other_designs(Callable(self, "_designs"))


func _designs() -> Array:
	return _entries


func _settle() -> void:
	for i in 4:
		await get_tree().process_frame


## Three other designs, one of them hidden: two muted centrelines are drawn, the hidden one is not, and the selected design keeps its
## annotations (its chainage and marks are labels).
func test_three_designs_one_hidden_gives_two_muted_centrelines_and_the_selected_annotations() -> void:
	_scene()
	_entries = [
		{"id": "other-a", "table": _straight_table(1500.0), "hidden": false},
		{"id": "other-hidden", "table": _straight_table(1500.0), "hidden": true},
		{"id": "other-b", "table": _straight_table(1500.0), "hidden": false},
		{"id": _SELECTED, "table": _table, "hidden": false},
	]
	await _settle()
	_annotations.queue_redraw()
	await _settle()
	assert_array(Array(_annotations.muted_centreline_ids())).is_equal(["other-a", "other-b"])
	assert_int(_annotations.drawn_label_texts().size()).is_greater(0)


## A design without a track mesh (a road) is seen as its centreline too: the overlay does not ask what the design is.
func test_a_design_without_a_track_mesh_is_drawn_muted_like_any_other() -> void:
	_scene()
	_entries = [{"id": "road-street", "table": _straight_table(800.0), "hidden": false}]
	await _settle()
	_annotations.queue_redraw()
	await _settle()
	assert_array(Array(_annotations.muted_centreline_ids())).is_equal(["road-street"])


## The track mesh is drawn for the rail modes only, the roads and trolleybus streets are not.
func test_only_the_rail_modes_have_a_track_mesh() -> void:
	assert_bool(TrackCorridor.has_track_mesh("heavy_rail")).is_true()
	assert_bool(TrackCorridor.has_track_mesh("light_rail_tram")).is_true()
	assert_bool(TrackCorridor.has_track_mesh("trolleybus")).is_false()
	assert_bool(TrackCorridor.has_track_mesh("road_service")).is_false()
