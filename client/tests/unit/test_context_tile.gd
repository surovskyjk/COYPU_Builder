extends GdUnitTestSuite
## ContextTile and ContextMaterials unit tests (T-155, Part A): the worker's checks on the surface arrays, the nodes made from them, the
## object summaries and the ray pick. Synthetic arrays only; no backend.


static func _square(z: float) -> PackedVector3Array:
	return PackedVector3Array([Vector3(0.0, 0.0, z), Vector3(10.0, 0.0, z), Vector3(10.0, 10.0, z), Vector3(0.0, 10.0, z)])


static func _spec(name: String, material: String, positions: PackedVector3Array, normals: PackedVector3Array,
		indices: PackedInt32Array, ranges: PackedInt32Array) -> Dictionary:
	return {"name": name, "material": material, "positions": positions, "normals": normals, "indices": indices, "object_ranges": ranges}


static func _quad_spec(name: String, material: String) -> Dictionary:
	var normals := PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP])
	return _spec(name, material, _square(-5.0), normals, PackedInt32Array([0, 1, 2, 0, 2, 3]), PackedInt32Array([0, 6]))


static func _built(specs: Array) -> Array:
	var job := {"surfaces": specs}
	ContextTile.build_job(job)
	return job["built"]


func test_a_valid_surface_passes_the_worker_checks_with_its_counts() -> void:
	var built := _built([_quad_spec("walls", "building_wall")])
	assert_int(built.size()).is_equal(1)
	var surface: Dictionary = built[0]
	assert_int((surface["positions"] as PackedVector3Array).size()).is_equal(4)
	assert_int((surface["indices"] as PackedInt32Array).size()).is_equal(6)
	assert_str(String(surface["material"])).is_equal("building_wall")


func test_an_index_past_the_vertices_drops_the_surface() -> void:
	var spec := _quad_spec("walls", "building_wall")
	spec["indices"] = PackedInt32Array([0, 1, 4])
	assert_array(_built([spec])).is_empty()


func test_a_negative_index_drops_the_surface() -> void:
	var spec := _quad_spec("walls", "building_wall")
	spec["indices"] = PackedInt32Array([0, 1, -1])
	assert_array(_built([spec])).is_empty()


func test_normals_of_another_length_or_a_partial_triangle_drop_the_surface() -> void:
	var short_normals := _quad_spec("roofs", "building_roof")
	short_normals["normals"] = PackedVector3Array([Vector3.UP])
	assert_array(_built([short_normals])).is_empty()
	var partial := _quad_spec("roofs", "building_roof")
	partial["indices"] = PackedInt32Array([0, 1])
	assert_array(_built([partial])).is_empty()


func test_an_empty_surface_is_dropped_so_a_roofless_tile_builds_no_roof() -> void:
	var empty := _spec("roofs", "building_roof", PackedVector3Array(), PackedVector3Array(), PackedInt32Array(), PackedInt32Array([0]))
	assert_array(_built([empty])).is_empty()


func test_the_tile_builds_one_mesh_per_surface_with_the_blob_counts_at_its_origin() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("buildings", -1458, -2004, 3, Vector3(100.0, 0.0, -50.0), [{"id": "a"}])
	tile.set_built(_built([_quad_spec("walls", "building_wall"), _quad_spec("roofs", "building_roof")]))
	assert_vector(tile.position).is_equal(Vector3(100.0, 0.0, -50.0))
	var walls := tile.mesh_instance("walls")
	assert_object(walls).is_not_null()
	assert_int(walls.mesh.surface_get_array_len(0)).is_equal(4)
	assert_int(walls.mesh.surface_get_array_index_len(0)).is_equal(6)
	assert_object(walls.material_override).is_same(ContextMaterials.for_key("building_wall"))
	assert_object(tile.mesh_instance("roofs").material_override).is_same(ContextMaterials.for_key("building_roof"))


func test_a_surface_with_no_material_key_is_kept_for_picking_and_not_drawn() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.set_built(_built([_quad_spec("canopy", "canopy")]))
	assert_object(tile.mesh_instance("canopy")).is_null()
	assert_int(tile.surface_count()).is_equal(1)
	assert_int((tile.surface_named("canopy")["indices"] as PackedInt32Array).size()).is_equal(6)


func test_the_walls_are_light_and_the_roofs_a_shade_darker() -> void:
	var wall := ContextMaterials.for_key("building_wall") as ShaderMaterial
	var roof := ContextMaterials.for_key("building_roof") as ShaderMaterial
	var wall_colour: Color = wall.get_shader_parameter("albedo_colour")
	var roof_colour: Color = roof.get_shader_parameter("albedo_colour")
	assert_float(roof_colour.get_luminance()).is_less(wall_colour.get_luminance())
	assert_object(ContextMaterials.for_key("no_such_key")).is_null()


func test_the_context_shader_reads_the_terrain_x_ray_zone_and_dims_its_surfaces_in_diagnostics() -> void:
	# The same zone the terrain reads (TerrainMaterial.XRAY_CODE), and the globals the main scene sets every frame. The three lines
	# below are the ones that fade a surface with the terrain, dim it in Diagnostics and write its alpha; no headless render reads
	# them back, so the text is pinned (the rendered result was checked in the windowed capture).
	var code := ContextMaterials.SHADER_CODE
	assert_bool(code.contains(TerrainMaterial.XRAY_CODE)).is_true()
	assert_bool(code.contains("global uniform bool diagnostics_on;")).is_true()
	assert_bool(code.contains("\n\tfloat alpha = xray_zone(world);\n")).is_true()
	assert_bool(code.contains("\n\tif (diagnostics_on) {\n")).is_true()
	assert_bool(code.contains("\n\tALPHA = alpha;\n")).is_true()
	assert_bool(code.contains("\n\t\talpha *= %s;\n" % ContextMaterials.DIAGNOSTICS_ALPHA)).is_true()
	assert_str(str(ContextMaterials.DIAGNOSTICS_ALPHA)).is_equal("0.4")


func after_test() -> void:
	ContextMaterials.use_coverage(false)


func test_the_context_shader_takes_the_alpha_to_coverage_flavour_under_msaa_like_the_terrain() -> void:
	var material := ContextMaterials.for_key("building_wall") as ShaderMaterial
	ContextMaterials.use_coverage(true)
	assert_bool(material.shader.code.contains("render_mode depth_draw_opaque, alpha_to_coverage;")).is_true()
	assert_bool(material.shader.code.contains("ALPHA_HASH_SCALE")).is_false()
	assert_bool(material.shader.code.contains("ALPHA = alpha;")).is_true()
	ContextMaterials.use_coverage(false)
	assert_bool(material.shader.code.contains("ALPHA_HASH_SCALE = 1.0;")).is_true()
	assert_bool(material.shader.code.contains("alpha_to_coverage")).is_false()


func test_the_shader_tints_only_the_vertices_of_the_selected_object() -> void:
	# The per-pixel tint: a vertex whose UV2.x is the selected object's index is mixed towards the select colour; -1 tints none.
	assert_bool(ContextMaterials.SHADER_CODE.contains("if (selected_object >= 0 && abs(UV2.x - float(selected_object)) < 0.5) {")).is_true()
	assert_bool(ContextMaterials.SHADER_CODE.contains("colour = mix(colour, select_colour.rgb, 0.5);")).is_true()


func test_a_vertex_carries_the_index_of_its_object_in_uv2() -> void:
	var tile := _two_object_tile()
	var walls := tile.mesh_instance("walls")
	var arrays: Array = walls.mesh.surface_get_arrays(0)
	var uv2: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV2]
	assert_array(Array(uv2)).is_equal([Vector2(0.0, 0.0), Vector2(0.0, 0.0), Vector2(0.0, 0.0),
		Vector2(1.0, 0.0), Vector2(1.0, 0.0), Vector2(1.0, 0.0)])  # fmt: skip


func test_a_vertex_no_object_owns_carries_minus_one() -> void:
	var positions := PackedVector3Array([Vector3(0, 0, 0), Vector3(1, 0, 0), Vector3(0, 1, 0), Vector3(5, 5, 5)])
	var normals := PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP])
	var spec := _spec("walls", "building_wall", positions, normals, PackedInt32Array([0, 1, 2]), PackedInt32Array([0, 3]))
	var built := _built([spec])
	assert_int(built.size()).is_equal(1)
	var owners: PackedFloat32Array = built[0]["object_of_vertex"]
	assert_array(Array(owners)).is_equal([0.0, 0.0, 0.0, -1.0])


func test_the_selected_object_is_an_instance_uniform_of_each_drawn_surface_and_clears_to_minus_one() -> void:
	var tile := _two_object_tile()
	assert_int(tile.selected_object()).is_equal(-1)
	tile.set_selected_object(1)
	assert_int(tile.selected_object()).is_equal(1)
	assert_int(tile.mesh_instance("walls").get_instance_shader_parameter("selected_object")).is_equal(1)
	tile.set_selected_object(-1)
	assert_int(tile.selected_object()).is_equal(-1)


func test_object_ranges_that_overrun_the_indices_or_go_backwards_drop_the_surface() -> void:
	var overrun := _quad_spec("walls", "building_wall")
	overrun["object_ranges"] = PackedInt32Array([0, 9])
	assert_array(_built([overrun])).is_empty()
	var backwards := _quad_spec("walls", "building_wall")
	backwards["object_ranges"] = PackedInt32Array([0, 6, 3])
	assert_array(_built([backwards])).is_empty()
	var not_from_zero := _quad_spec("walls", "building_wall")
	not_from_zero["object_ranges"] = PackedInt32Array([3, 6])
	assert_array(_built([not_from_zero])).is_empty()


func test_a_vector_blob_decodes_to_its_known_vectors() -> void:
	# Two float32 vectors, (1, 2, 3) and (4, 5, 6), as little-endian bytes.
	var raw := PackedByteArray([0, 0, 128, 63, 0, 0, 0, 64, 0, 0, 64, 64, 0, 0, 128, 64, 0, 0, 160, 64, 0, 0, 192, 64])
	var decoded: Variant = IpcEnvelope._decode_array(raw, "<f4", [2, 3])
	assert_array(Array(decoded)).is_equal([Vector3(1.0, 2.0, 3.0), Vector3(4.0, 5.0, 6.0)])


func test_the_object_summary_is_read_by_its_index() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("buildings", 0, 0, 1, Vector3.ZERO, [{"id": "a", "height_m": 9.0}, {"id": "b"}])
	assert_str(String(tile.object_summary(1)["id"])).is_equal("b")
	assert_dict(tile.object_summary(2)).is_empty()
	assert_dict(tile.object_summary(-1)).is_empty()


## Two objects: object 0 is the square at z = -5 over x 0..10, object 1 the same shape at z = -20 over x 20..30.
func _two_object_tile() -> ContextTile:
	var positions := PackedVector3Array([
		Vector3(0.0, 0.0, -5.0), Vector3(10.0, 0.0, -5.0), Vector3(0.0, 10.0, -5.0),
		Vector3(20.0, 0.0, -20.0), Vector3(30.0, 0.0, -20.0), Vector3(20.0, 10.0, -20.0),
	])
	var normals := PackedVector3Array()
	normals.resize(6)
	normals.fill(Vector3.UP)
	var spec := _spec("walls", "building_wall", positions, normals, PackedInt32Array([0, 1, 2, 3, 4, 5]), PackedInt32Array([0, 3, 6]))
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("buildings", 0, 0, 1, Vector3(100.0, 0.0, 0.0), [{"id": "a"}, {"id": "b"}])
	tile.set_built(_built([spec]))
	return tile


func test_a_ray_hits_the_object_under_it_at_its_distance() -> void:
	var tile := _two_object_tile()
	# World position (103, 1, 0) is local (3, 1, 0); the ray goes straight down -z and meets the first square at z = -5.
	var hit := tile.pick(Vector3(103.0, 1.0, 0.0), Vector3(0.0, 0.0, -1.0))
	assert_int(int(hit["object"])).is_equal(0)
	assert_str(String(hit["surface"])).is_equal("walls")
	assert_float(float(hit["t"])).is_equal_approx(5.0, 1e-4)


func test_a_ray_hits_the_second_object_where_only_it_is() -> void:
	var tile := _two_object_tile()
	var hit := tile.pick(Vector3(121.0, 1.0, 0.0), Vector3(0.0, 0.0, -1.0))
	assert_int(int(hit["object"])).is_equal(1)
	assert_float(float(hit["t"])).is_equal_approx(20.0, 1e-4)


func test_a_ray_that_misses_every_triangle_picks_nothing() -> void:
	var tile := _two_object_tile()
	# Local (-50, 1, 0): left of both squares.
	assert_dict(tile.pick(Vector3(50.0, 1.0, 0.0), Vector3(0.0, 0.0, -1.0))).is_empty()


func test_a_ray_pointing_away_from_the_tile_picks_nothing() -> void:
	var tile := _two_object_tile()
	assert_dict(tile.pick(Vector3(103.0, 1.0, 0.0), Vector3(0.0, 0.0, 1.0))).is_empty()


func test_a_u4_blob_decodes_to_its_int32_values() -> void:
	var raw := PackedByteArray([1, 0, 0, 0, 2, 0, 0, 0, 255, 255, 255, 127])
	var decoded: PackedInt32Array = IpcEnvelope._decode_array(raw, "<u4", [3])
	assert_array(Array(decoded)).is_equal([1, 2, 2147483647])
