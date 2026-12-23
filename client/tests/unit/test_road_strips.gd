extends GdUnitTestSuite
## T-265, contract 1: every mode drawn as itself. A trolleybus or road alignment is a [RoadStrips] carriageway strip in the road
## material, with no rail and no sleeper, as wide as `alignment.paved_widths` says, either side of the frame table's rows; a rail
## alignment gets no strip; a [TrackCorridor] of a street draws no track mesh and asks for none; the main scene sends every street,
## the first alignment too, to the strips and every other rail alignment to the tracks. The fake street runs east along x, its station
## equal to x, a row every metre; right of it is +z (south).
##
## T-270, contract 1: a street a tram crosses comes with a gap in its spans; no chunk is built inside it, the chunks end and start at the
## spans' own stations, and the gap is a paved panel at the backend's rise of the rail head, under it by PANEL_BELOW_HEAD_M.

const _MAIN := preload("res://scene/main.gd")
const _BUS := "bus"
const _TRAM := "tram"
const _CROSSED := "crossed"
const _LEVEL_CROSSING := "level-crossing"
const _CROSSING := "crossing-1"
const _TRAM_TRACK := "tram-1"
## The gap's stations: not on a metre row, so the chunks' ends are the spans' stations, not the table's rows.
const _GAP_FROM_M := 290.25
const _GAP_TO_M := 310.75
const _GAP_RISE := [-0.1, -0.12, -0.2, -0.22]
const _LENGTH_M := 600.0
const _WIDE_M := 3.5
const _NARROW_M := 2.25
const _NARROW_FROM_M := 100.0
## A shift of the render origin by a few kilometres, to prove that the strip is placed from float64 anchors (T-233).
const _SHIFT_M := 3000.0

var _requests: Array[Dictionary] = []


func before_test() -> void:
	_requests.clear()


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


func _ok(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = result
	envelope.blobs = blobs
	return envelope


## The fake frame table: a row every metre, heading east (its forward, -basis.z, along +x).
func _table(id: String = _BUS) -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	var rotation := PackedFloat32Array()
	var turn := Quaternion(Vector3.UP, -PI / 2.0)
	for index in int(_LENGTH_M) + 1:
		stations.append(float(index))
		positions.append(Vector3(float(index), 2.0, 0.0))
		rotation.append_array(PackedFloat32Array([turn.x, turn.y, turn.z, turn.w]))
	var zeros := PackedFloat32Array()
	zeros.resize(stations.size())
	var segment := PackedInt32Array()
	segment.resize(stations.size())
	return AlignmentTable.from_envelope(_ok({
		"alignment_id": id, "row_count": stations.size(), "station_start": 0.0, "station_end": _LENGTH_M,
	}, {
		"station": stations, "position": positions, "rotation": rotation, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": segment,
	}))


func _fetch_table(id: String) -> AlignmentTable:
	await get_tree().process_frame
	return _table(id)


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_requests.append({"method": method, "params": params})
	await get_tree().process_frame
	var id := String(params.get("alignment_id", ""))
	if id == _TRAM:
		return _ok({"alignment_id": id, "mode": "light_rail_tram", "spans": []})
	if id == _CROSSED:
		return _ok({"alignment_id": id, "mode": "trolleybus", "spans": [
			{"station_from": 0.0, "station_to": _GAP_FROM_M, "left_m": _WIDE_M, "right_m": _WIDE_M, "source": "section"},
			{"station_from": _GAP_TO_M, "station_to": _LENGTH_M, "left_m": _WIDE_M, "right_m": _WIDE_M, "source": "section"},
		], "gaps": [{"station_from": _GAP_FROM_M, "station_to": _GAP_TO_M, "left_m": _WIDE_M, "right_m": _WIDE_M,
			"rise_m": _GAP_RISE, "junction_ids": [_CROSSING], "track_ids": [_TRAM_TRACK]}], "level_crossings": [_LEVEL_CROSSING]})
	return _ok({"alignment_id": id, "mode": "trolleybus", "spans": [
		{"station_from": 0.0, "station_to": _NARROW_FROM_M, "left_m": _WIDE_M, "right_m": _WIDE_M},
		{"station_from": _NARROW_FROM_M, "station_to": _LENGTH_M, "left_m": _NARROW_M, "right_m": _NARROW_M},
	]})


func _strips() -> RoadStrips:
	var strips := RoadStrips.new()
	add_child(strips)
	auto_free(strips)
	strips.set_request(Callable(self, "_request"))
	strips.set_table_source(Callable(self, "_fetch_table"))
	return strips


## The vertices of every chunk of `id`, each plus its anchor: base-relative, in Godot axes.
func _base_vertices(strips: RoadStrips, id: String) -> PackedVector3Array:
	var out := PackedVector3Array()
	for chunk in strips.chunks(id):
		var anchor: PackedFloat64Array = chunk.get_meta(&"anchor")
		for vertex: Vector3 in (chunk.mesh as ArrayMesh).surface_get_arrays(0)[Mesh.ARRAY_VERTEX]:
			out.append(vertex + Origin.vector_of(anchor))
	return out


## Criterion 1: a street is drawn as road strips: chunks of 250 m, each a mesh of the road kind in the road material, and nothing of a
## track (no [TrackChunk], no [SleeperField]) anywhere under the strips.
func test_a_street_is_a_road_strip_in_the_road_material_with_no_rail_and_no_sleeper() -> void:
	var strips := _strips()
	await strips.show_only([_BUS] as Array[String])
	assert_array(strips.ids()).is_equal([_BUS])
	var chunks := strips.chunks(_BUS)
	assert_int(chunks.size()).is_equal(ceili(_LENGTH_M / RoadStrips.CHUNK_LENGTH_M))
	for chunk in chunks:
		assert_str(String(chunk.get_meta(RoadStrips.KIND_META))).is_equal(RoadStrips.KIND)
		assert_object(chunk.mesh.surface_get_material(0)).is_same(TrackMaterials.road_material())
		# T-270, F364: the strip casts no shadow, whose band on falling ground read as the strip's vertical side.
		assert_int(chunk.cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
	assert_array(strips.find_children("*", "TrackChunk", true, false)).is_empty()
	assert_array(strips.find_children("*", "SleeperField", true, false)).is_empty()
	for node in strips.find_children("*", "MeshInstance3D", true, false):
		assert_str(String(node.get_meta(RoadStrips.KIND_META, ""))).is_equal(RoadStrips.KIND)
	assert_object(TrackMaterials.road_material()).is_not_same(TrackMaterials.rail_material())
	assert_bool(strips.settled()).is_true()


## Criterion 1: the strip's edges lie the backend's width either side of the rows, left at -z and right at +z for a street heading east,
## the wide span before 100 m and the narrow one after, lifted by LIFT_M.
func test_the_strip_is_the_backends_width_either_side_of_the_rows() -> void:
	var strips := _strips()
	await strips.show_only([_BUS] as Array[String])
	var vertices := _base_vertices(strips, _BUS)
	var wide := 0
	var narrow := 0
	for vertex: Vector3 in vertices:
		assert_float(vertex.y).is_equal_approx(2.0 + RoadStrips.LIFT_M, 1e-5)
		var half := absf(vertex.z)
		if vertex.x < _NARROW_FROM_M - 1e-3:
			assert_float(half).is_equal_approx(_WIDE_M, 1e-5)
			wide += 1
		elif vertex.x > _NARROW_FROM_M + 1e-3:
			assert_float(half).is_equal_approx(_NARROW_M, 1e-5)
			narrow += 1
	assert_int(wide).is_greater(0)
	assert_int(narrow).is_greater(0)
	var first := strips.chunks(_BUS)[0]
	var arrays := (first.mesh as ArrayMesh).surface_get_arrays(0)
	var first_pair: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	assert_float(first_pair[0].z).is_equal_approx(-_WIDE_M, 1e-5)
	assert_float(first_pair[1].z).is_equal_approx(_WIDE_M, 1e-5)
	assert_int((arrays[Mesh.ARRAY_INDEX] as PackedInt32Array).size()).is_equal(6 * (first_pair.size() / 2 - 1))


## T-278: a material that follows the road needs the offset and the station in metres on every vertex.
func test_the_strip_and_the_panel_carry_the_offset_and_the_station() -> void:
	var strips := _strips()
	await strips.show_only([_CROSSED] as Array[String])
	for node: MeshInstance3D in strips.chunks(_CROSSED) + strips.panels(_CROSSED):
		var arrays := (node.mesh as ArrayMesh).surface_get_arrays(0)
		var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var uvs: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV]
		assert_int(uvs.size()).is_equal(vertices.size())
		var anchor: PackedFloat64Array = node.get_meta(&"anchor")
		for i in vertices.size():
			var vertex := vertices[i] + Origin.vector_of(anchor)
			assert_float(uvs[i].x).is_equal_approx(vertex.z, 1e-4)
			assert_float(uvs[i].y).is_equal_approx(vertex.x, 1e-3)


## T-233: with the render origin a few kilometres away, each chunk sits at its anchor less the render origin, and its vertices are
## small, relative to that anchor.
func test_the_chunks_are_placed_from_their_anchors_with_the_origin_shifted() -> void:
	Origin.shift_to(_SHIFT_M, 0.0, 0.0)
	var strips := _strips()
	await strips.show_only([_BUS] as Array[String])
	var chunks := strips.chunks(_BUS)
	for i in chunks.size():
		var anchor: PackedFloat64Array = chunks[i].get_meta(&"anchor")
		assert_float(anchor[0]).is_equal_approx(RoadStrips.CHUNK_LENGTH_M * i, 1e-6)
		assert_vector(chunks[i].position).is_equal_approx(Vector3(RoadStrips.CHUNK_LENGTH_M * i - _SHIFT_M, 2.0, 0.0),
				Vector3(1e-4, 1e-4, 1e-4))
		for vertex: Vector3 in (chunks[i].mesh as ArrayMesh).surface_get_arrays(0)[Mesh.ARRAY_VERTEX]:
			assert_float(absf(vertex.x)).is_less_equal(RoadStrips.CHUNK_LENGTH_M + 1e-3)


## A rail alignment's widths have no span, so it gets no strip.
func test_a_rail_alignment_gets_no_strip() -> void:
	var strips := _strips()
	await strips.show_only([_TRAM] as Array[String])
	assert_array(strips.ids()).is_empty()


## A built corridor replaces its road's strip; a change that names the street builds it again, and a removal takes it away.
func test_a_built_corridor_hides_the_strip_and_a_change_rebuilds_or_removes_it() -> void:
	var strips := _strips()
	await strips.show_only([_BUS] as Array[String])
	strips.set_replaced(_BUS)
	assert_bool(strips.strip(_BUS).visible).is_false()
	strips.set_replaced("")
	assert_bool(strips.strip(_BUS).visible).is_true()
	var asked := _requests.size()
	await strips.apply_change({"changed": [_BUS]})
	assert_int(_requests.size()).is_equal(asked + 1)
	await strips.apply_change({"changed": ["someone-else"]})
	assert_int(_requests.size()).is_equal(asked + 1)
	await strips.apply_change({"removed": [_BUS]})
	assert_array(strips.ids()).is_empty()


## The Road layer hides every strip.
func test_the_road_layer_hides_the_strips() -> void:
	Session.layers().define(RoadStrips.LAYER_ID, "Road")
	var strips := _strips()
	Session.layers().set_visible(RoadStrips.LAYER_ID, false)
	assert_bool(strips.visible).is_false()
	Session.layers().set_visible(RoadStrips.LAYER_ID, true)
	assert_bool(strips.visible).is_true()
	Session.layers().undefine(RoadStrips.LAYER_ID)


## A corridor of a street keeps the table and draws no track mesh: it asks for no chunk list and builds no chunk, and an edit's chunks
## are not built either.
func test_a_track_corridor_of_a_street_draws_no_track_and_asks_for_none() -> void:
	var corridor := TrackCorridor.new()
	add_child(corridor)
	auto_free(corridor)
	var asked: Array[String] = []
	var list := func(id: String, _length: float, _spacing: float) -> Array:
		asked.append(id)
		return []
	var page := func(id: String, _index: int, _length: float, _spacing: float) -> IpcEnvelope:
		asked.append(id)
		return null
	corridor.set_sources(list, page)
	corridor.set_mode_source(func(_id: String) -> String: return "trolleybus")
	var table := _table()
	assert_bool(corridor.draws_track()).is_false()
	if corridor.draws_track():
		return  # a corridor that would draw a street's track waits on these stubs' empty pages: fail here, not hang
	await corridor.build(_BUS, table)
	assert_array(asked).is_empty()
	assert_int(corridor.chunk_count()).is_equal(0)
	assert_object(corridor.table()).is_same(table)
	assert_str(corridor.alignment_id()).is_equal(_BUS)
	corridor.rebuild_chunks(table, [_ok({"chunks": [{"chunk_index": 0, "surface": "ballast"}]})])
	assert_int(corridor.chunk_count()).is_equal(0)
	corridor.set_mode_source(func(_id: String) -> String: return "light_rail_tram")
	assert_bool(corridor.draws_track()).is_true()


## Criterion 1: no alignment is special. Every street, the first alignment and the edited one among them, is a road strip; every rail
## alignment but those skipped (the corridor's and the edited one, drawn by their own tracks) is a track beside the corridor.
func test_the_main_scene_draws_each_alignment_by_its_mode() -> void:
	var alignments := [
		{"alignment_id": "first-bus", "mode": "trolleybus"},
		{"alignment_id": "tram-1", "mode": "light_rail_tram"},
		{"alignment_id": "service", "mode": "road_service"},
		{"alignment_id": "heavy", "mode": "heavy_rail"},
		{"alignment_id": "tram-edited", "mode": "light_rail_tram"},
	]
	var drawn: Dictionary = _MAIN.drawn_by_mode(alignments, ["first-bus", "tram-edited"])
	assert_array(drawn["tracks"]).is_equal(["tram-1", "heavy"])
	assert_array(drawn["roads"]).is_equal(["first-bus", "service"])
	assert_bool(RoadStrips.is_road_mode("heavy_rail")).is_false()
	assert_bool(TrackCorridor.has_track_mesh("trolleybus")).is_false()


## T-270, criterion 1: no chunk is built inside the gap, the chunks either side end and start at the spans' stations as sent, and every
## vertex of a chunk lies outside the gap.
func test_the_strip_builds_no_chunk_inside_a_gap_and_keeps_the_spans_stations() -> void:
	var strips := _strips()
	await strips.show_only([_CROSSED] as Array[String])
	var chunks := strips.chunks(_CROSSED)
	assert_int(chunks.size()).is_greater(1)
	var ends := PackedFloat64Array()
	var starts := PackedFloat64Array()
	for chunk in chunks:
		var stations: PackedFloat64Array = chunk.get_meta(&"station_range")
		assert_bool(stations[1] <= _GAP_FROM_M or stations[0] >= _GAP_TO_M).override_failure_message(
				"a chunk from %f to %f crosses the gap" % [stations[0], stations[1]]).is_true()
		starts.append(stations[0])
		ends.append(stations[1])
	assert_bool(ends.has(_GAP_FROM_M)).is_true()
	assert_bool(starts.has(_GAP_TO_M)).is_true()
	for vertex: Vector3 in _base_vertices(strips, _CROSSED):
		assert_bool(vertex.x <= _GAP_FROM_M + 1e-3 or vertex.x >= _GAP_TO_M - 1e-3).override_failure_message(
				"a chunk's vertex at x = %f lies in the gap" % vertex.x).is_true()
	assert_array(strips.gaps(_CROSSED)).has_size(1)


## T-270: the gap is one paved panel over its stations, the gap's reach either side, at the rail head: the row's height plus the rise at
## its corners, taken linearly between its ends, less PANEL_BELOW_HEAD_M. It is in the road material, and no chunk.
func test_a_gap_is_a_paved_panel_at_the_rail_head() -> void:
	var strips := _strips()
	await strips.show_only([_CROSSED] as Array[String])
	var panels := strips.panels(_CROSSED)
	assert_int(panels.size()).is_equal(1)
	var panel := panels[0]
	assert_str(String(panel.get_meta(RoadStrips.KIND_META))).is_equal(RoadStrips.PANEL_KIND)
	assert_object(panel.mesh.surface_get_material(0)).is_same(TrackMaterials.road_material())
	assert_int(panel.cast_shadow).is_equal(GeometryInstance3D.SHADOW_CASTING_SETTING_OFF)
	var anchor: PackedFloat64Array = panel.get_meta(&"anchor")
	var vertices: PackedVector3Array = (panel.mesh as ArrayMesh).surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	var surface := 2 * (2 + int(_GAP_TO_M) - int(_GAP_FROM_M))
	assert_int(vertices.size()).is_equal(surface)
	for i in surface:
		var vertex := vertices[i] + Origin.vector_of(anchor)
		assert_float(vertex.x).is_between(_GAP_FROM_M - 1e-4, _GAP_TO_M + 1e-4)
		var left := i % 2 == 0
		assert_float(vertex.z).is_equal_approx(-_WIDE_M if left else _WIDE_M, 1e-5)
		var t := (vertex.x - _GAP_FROM_M) / (_GAP_TO_M - _GAP_FROM_M)
		var rise := lerpf(float(_GAP_RISE[0 if left else 1]), float(_GAP_RISE[2 if left else 3]), t)
		assert_float(vertex.y).is_equal_approx(2.0 + rise - RoadStrips.PANEL_BELOW_HEAD_M, 1e-5)
	assert_float(vertices[0].y + Origin.vector_of(anchor).y).is_equal_approx(2.0 + float(_GAP_RISE[0]) - RoadStrips.PANEL_BELOW_HEAD_M, 1e-5)
	for chunk in strips.chunks(_CROSSED):
		assert_str(String(chunk.get_meta(RoadStrips.KIND_META))).is_equal(RoadStrips.KIND)


## T-290: the strip runs from its own surface to the panel's edge over the last RAMP_M before the gap, each side to its own corner, so no
## step and no seam is left; a ramp starts at a station of its own, and beyond it the strip keeps its lift.
func test_the_strip_ramps_to_the_panels_edge_on_both_sides_of_a_gap() -> void:
	var strips := _strips()
	await strips.show_only([_CROSSED] as Array[String])
	var met := {}
	var starts := {}
	for vertex in _base_vertices(strips, _CROSSED):
		var side := 0 if vertex.z < 0.0 else 1
		var after := vertex.x > (_GAP_FROM_M + _GAP_TO_M) / 2.0
		var beside := vertex.x - _GAP_TO_M if after else _GAP_FROM_M - vertex.x
		var corner := float(_GAP_RISE[side + (2 if after else 0)]) - RoadStrips.PANEL_BELOW_HEAD_M
		var lift := lerpf(corner, RoadStrips.LIFT_M, clampf(beside / RoadStrips.RAMP_M, 0.0, 1.0))
		assert_float(vertex.y).is_equal_approx(2.0 + lift, 1e-4)
		if absf(beside) < 1e-4:
			met[[side, after]] = true
		if absf(beside - RoadStrips.RAMP_M) < 1e-4:
			starts[[side, after]] = true
	assert_int(met.size()).is_equal(4)
	assert_int(starts.size()).is_equal(4)


## T-233 for the panel: with the render origin a few kilometres away, the panel sits at its anchor (the row at the gap's start) less the
## render origin.
func test_the_panel_is_placed_from_its_anchor_with_the_origin_shifted() -> void:
	Origin.shift_to(_SHIFT_M, 0.0, 0.0)
	var strips := _strips()
	await strips.show_only([_CROSSED] as Array[String])
	var panel := strips.panels(_CROSSED)[0]
	var anchor: PackedFloat64Array = panel.get_meta(&"anchor")
	assert_float(anchor[0]).is_equal_approx(_GAP_FROM_M, 1e-9)
	assert_vector(panel.position).is_equal_approx(Vector3(_GAP_FROM_M - _SHIFT_M, 2.0, 0.0), Vector3(1e-4, 1e-4, 1e-4))


## T-270: a change that names a crossing or a tram track a gap holds, or adds anything that is not a strip (a new crossing, say), builds
## the strip again; a change of something else does not.
func test_a_change_of_a_crossing_or_its_tram_builds_the_street_again() -> void:
	var strips := _strips()
	await strips.show_only([_CROSSED] as Array[String])
	var asked := _requests.size()
	await strips.apply_change({"changed": ["someone-else"]})
	assert_int(_requests.size()).is_equal(asked)
	await strips.apply_change({"changed": [_CROSSING]})
	assert_int(_requests.size()).is_equal(asked + 1)
	await strips.apply_change({"changed": [_TRAM_TRACK]})
	assert_int(_requests.size()).is_equal(asked + 2)
	await strips.apply_change({"removed": [_CROSSING]})
	assert_int(_requests.size()).is_equal(asked + 3)
	await strips.apply_change({"added": ["a-new-crossing"]})
	assert_int(_requests.size()).is_equal(asked + 4)
	await strips.apply_change({"added": [_CROSSED]})
	assert_int(_requests.size()).is_equal(asked + 5)
	await strips.apply_change({"changed": [_LEVEL_CROSSING]})  # T-280: its deck and ramps pave the road there
	assert_int(_requests.size()).is_equal(asked + 6)


## A street with no gap is drawn as before: one stretch of chunks over the whole street and no panel.
func test_a_street_with_no_crossing_has_no_panel_and_one_stretch() -> void:
	var strips := _strips()
	await strips.show_only([_BUS] as Array[String])
	assert_array(strips.panels(_BUS)).is_empty()
	assert_array(strips.gaps(_BUS)).is_empty()
	var found := strips.spans(_BUS)
	assert_array(Array(RoadStrips.runs(found))).is_equal([0.0, _LENGTH_M])
