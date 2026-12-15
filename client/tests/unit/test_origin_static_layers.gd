extends GdUnitTestSuite
## The static streamed layers are placed through Origin (T-233, acceptance criterion 3): a terrain tile, a context tile and a track chunk
## keep their float64 world position after `shift_to` moves the render origin 15 km along the line, within 1 mm. The
## layers are built by their own classes, from wire-shaped origins; the Kralupy scene itself is not loaded here.

const ALONG_LINE_M := 15000.0
const TOLERANCE_M := 1e-3

var _world: Node3D


func before_test() -> void:
	_world = auto_free(Node3D.new())
	add_child(_world)
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.bind_world(_world)


func after_test() -> void:
	Origin.bind_world(null)
	Origin.shift_to(0.0, 0.0, 0.0)


func _flat_heights() -> PackedFloat32Array:
	var heights := PackedFloat32Array()
	heights.resize(129 * 129)
	heights.fill(12.5)
	return heights


func _chunk(origin: Array) -> TrackChunk:
	var info := {"chunk_index": 0, "surface": "ballast", "tile_origin": origin}
	var vertices := PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)])
	var normals := PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP])
	var uvs := PackedVector2Array([Vector2(0.0, 0.0), Vector2(1.0, 0.0), Vector2(0.0, 1.0)])
	var indices := PackedInt32Array([0, 1, 2])
	var chunk := TrackChunk.build(info, vertices, normals, uvs, indices, StandardMaterial3D.new())
	_world.add_child(chunk)
	return chunk


func test_terrain_context_and_track_nodes_keep_their_world_position_across_a_shift() -> void:
	# Anchors about 9 to 11 km east of the base point, with fractions that float32 cannot hold exactly, so the check is a real
	# measurement of the narrowing at the new render origin and not of exact integers.
	var anchors := {
		"terrain": PackedFloat64Array([9216.3719, 0.0, -1536.2107]),
		"context": PackedFloat64Array([9728.8301, 0.0, -1536.4043]),
		"track": PackedFloat64Array([10240.5912, 0.5, -1024.0729]),
	}
	var terrain := TerrainTile.new()
	_world.add_child(terrain)
	terrain.setup(Vector3i(0, 17, -3), anchors["terrain"], 512.0, 1, _flat_heights())
	var context := ContextTile.new()
	_world.add_child(context)
	context.setup("buildings", 18, -3, 1, anchors["context"], [])
	var chunk := _chunk([anchors["track"][0], anchors["track"][1], anchors["track"][2]])
	var nodes: Array[Node3D] = [terrain, context, chunk]
	var keys: Array = ["terrain", "context", "track"]

	var deltas: Array = []
	var record := func(delta: Vector3) -> void: deltas.append(delta)
	Origin.origin_shifted.connect(record)
	Origin.shift_to(ALONG_LINE_M, 0.0, 0.0)
	Origin.origin_shifted.disconnect(record)

	assert_int(deltas.size()).is_equal(1)
	assert_vector(deltas[0]).is_equal(Vector3(ALONG_LINE_M, 0.0, 0.0))
	var largest_error := 0.0
	for index in nodes.size():
		var anchor: PackedFloat64Array = anchors[keys[index]]
		var expected := [anchor[0] - ALONG_LINE_M, anchor[1], anchor[2]]
		var position := nodes[index].global_position
		var actual := [float(position.x), float(position.y), float(position.z)]
		for axis in 3:
			var error := absf(float(actual[axis]) - float(expected[axis]))
			largest_error = maxf(largest_error, error)
			assert_float(error).append_failure_message("%s axis %d" % [keys[index], axis]).is_less(TOLERANCE_M)
	print("static layers at %.0f m: largest component error %.6f m" % [ALONG_LINE_M, largest_error])


func test_a_layer_placed_at_its_anchor_sits_at_the_anchor_less_the_origin() -> void:
	var chunk := _chunk([10240.25, 0.5, -1024.0])
	Origin.shift_to(10240.0, 0.0, -1024.0)
	assert_vector(chunk.position).is_equal_approx(Vector3(0.25, 0.5, 0.0), Vector3(1e-4, 1e-4, 1e-4))
	assert_bool(Origin.is_placed(chunk)).is_true()


func test_a_terrain_tile_reports_its_float64_anchor_as_its_origin() -> void:
	var terrain := TerrainTile.new()
	_world.add_child(terrain)
	terrain.setup(Vector3i(0, 0, 0), PackedFloat64Array([512.0, 0.0, -2048.0]), 512.0, 1, _flat_heights())
	assert_vector(terrain.tile_origin()).is_equal(Vector3(512.0, 0.0, -2048.0))
	Origin.shift_to(500.0, 0.0, -2000.0)
	assert_vector(terrain.position).is_equal_approx(Vector3(12.0, 0.0, -48.0), Vector3(1e-4, 1e-4, 1e-4))


## A synthetic frame table along x, a row every metre to `length_m`: the sleepers of a field stand on it.
func _table(length_m: float) -> AlignmentTable:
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
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = {"alignment_id": "origin", "row_count": stations.size(), "station_start": 0.0, "station_end": length_m}
	envelope.blobs = {
		"station": stations, "position": positions, "rotation": rotation, "roll": zeros, "pitch": zeros, "cant_mm": zeros,
		"curvature": zeros, "gradient": zeros, "elevation": zeros, "segment_index": segment,
	}
	return AlignmentTable.from_envelope(envelope)


## A sleeper field placed after a shift sits at its anchor less the render origin: a field built with the position set from the
## anchor alone, rather than through `Origin.place`, is off by the origin (T-233, contract 3.4).
func test_a_sleeper_field_placed_after_a_shift_sits_at_its_anchor_less_the_origin() -> void:
	Origin.shift_to(10000.0, 0.0, -1000.0)
	var field := SleeperField.new()
	_world.add_child(field)
	field.populate(_table(200.0), 0.0, 100.0, 10.0, PackedFloat64Array([10250.0, 0.0, -1024.0]))
	assert_vector(field.position).is_equal_approx(Vector3(250.0, 0.0, -24.0), Vector3(1e-4, 1e-4, 1e-4))
	assert_bool(Origin.is_placed(field)).is_true()


## The LOD choice does not change with the render origin: the camera is converted to the base-relative frame that the tile origins
## are kept in, so after a shift that moves the camera's render position and the world alike, the same tiles are selected (T-233).
func test_the_terrain_lod_choice_is_unchanged_after_a_shift() -> void:
	var lists := {}
	var side := 16
	for level in 5:
		var edge := 512.0 * float(1 << level)
		var span := side >> level
		var map := {}
		for iy in span:
			for ix in span:
				map[Vector2i(ix, iy)] = {"edge_m": edge, "tile_origin": Vector3(14336.0 + ix * edge, 0.0, -1024.0 - iy * edge)}
		lists[level] = map
	var camera_base := Vector3(15300.0, 0.0, -1300.0)
	var before := TerrainLod.select_tiles(Origin.render_to_base_vector(camera_base), lists)
	Origin.shift_to(10000.0, 0.0, -700.0)
	var camera_render := camera_base - Vector3(10000.0, 0.0, -700.0)
	var after := TerrainLod.select_tiles(Origin.render_to_base_vector(camera_render), lists)
	assert_array(after).is_equal(before)
	assert_bool(before.any(func(tile: Vector3i) -> bool: return tile.x == 0)).append_failure_message(
		"the camera refines no tile to level 0, so the check says nothing").is_true()
