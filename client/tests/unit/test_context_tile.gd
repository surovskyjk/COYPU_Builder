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
	tile.set_built(_built([_quad_spec("unmapped", "no_such_material_key")]))
	assert_object(tile.mesh_instance("unmapped")).is_null()
	assert_int(tile.surface_count()).is_equal(1)
	assert_int((tile.surface_named("unmapped")["indices"] as PackedInt32Array).size()).is_equal(6)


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


# --- Part B: canopy, water, trees --------------------------------------------------------------------------------------

## One tree of the wire: its crown radius on x and z, its height on y, then its origin (the 3x4 transform's columns and origin).
static func _tree_row(radius: float, height: float, origin: Vector3) -> Array:
	return [radius, 0.0, 0.0, 0.0, height, 0.0, 0.0, 0.0, radius, origin.x, origin.y, origin.z]


static func _tree_set(model: String, rows: Array, owners: Array) -> Dictionary:
	var flat := PackedFloat32Array()
	for row: Array in rows:
		for value: float in row:
			flat.append(value)
	return {"name": model, "model": model, "transforms": flat, "object_index": PackedInt32Array(owners)}


static func _built_with_trees(sets: Array, object_count: int) -> Dictionary:
	var job := {"surfaces": [], "instance_specs": sets, "object_count": object_count}
	ContextTile.build_job(job)
	return job


func test_the_tile_builds_one_multimesh_per_instance_set_with_the_blob_counts_and_transforms() -> void:
	var job := _built_with_trees([
		_tree_set("tree_broadleaf", [_tree_row(2.0, 4.0, Vector3(3.0, 0.0, -5.0)), _tree_row(1.0, 6.0, Vector3(8.0, 0.0, -9.0))], [0, 1]),
	], 2)
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.set_instance_sets(job["instances"])
	var node := tile.multimesh_instance("tree_broadleaf")
	assert_object(node).is_not_null()
	assert_int(node.multimesh.instance_count).is_equal(2)
	assert_int(tile.instance_count("tree_broadleaf")).is_equal(2)
	# The renderer's readback of a MultiMesh is not reliable in the headless run, so the blob's transforms are read from the tile.
	var second := tile.instance_transform("tree_broadleaf", 1)
	assert_vector(second.origin).is_equal(Vector3(8.0, 0.0, -9.0))
	assert_float(second.basis.y.length()).is_equal_approx(6.0, 0.0001)
	assert_float(second.basis.x.length()).is_equal_approx(1.0, 0.0001)
	assert_bool(node.multimesh.mesh == TreeModels.mesh_of("tree_broadleaf")).is_true()
	assert_bool(node.multimesh.use_custom_data).is_true()


func test_the_colour_variation_is_seeded_per_instance_and_lies_in_the_unit_interval() -> void:
	for index in 50:
		var variation := ContextTile.variation_of(index)
		assert_bool(variation >= 0.0 and variation < 1.0).is_true()
		assert_float(variation).is_equal(ContextTile.variation_of(index))
	assert_bool(ContextTile.variation_of(0) != ContextTile.variation_of(1)).is_true()


func test_a_tree_set_with_an_unknown_model_or_an_object_out_of_range_is_dropped() -> void:
	var unknown := _built_with_trees([_tree_set("oak", [_tree_row(1.0, 1.0, Vector3.ZERO)], [0])], 1)
	assert_array(unknown["instances"]).is_empty()
	var stray := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 1.0, Vector3.ZERO)], [3])], 2)
	assert_array(stray["instances"]).is_empty()


func test_a_transform_blob_that_is_not_whole_transforms_is_dropped() -> void:
	var spec := _tree_set("shrub", [], [0])
	spec["transforms"] = PackedFloat32Array([1.0, 0.0, 0.0])
	spec["object_index"] = PackedInt32Array([0])
	var job := _built_with_trees([spec], 1)
	assert_array(job["instances"]).is_empty()


func test_a_tree_is_picked_as_its_object_by_a_ray_through_its_crown() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3(100.0, 0.0, 0.0), [{"id": "wood"}, {"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -10.0))], [1])], 2)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(110.0, 1.0, 0.0), Vector3(0.0, 0.0, -1.0))
	assert_int(int(hit["object"])).is_equal(1)
	assert_str(String(hit["surface"])).is_equal("tree_broadleaf")
	assert_float(float(hit["t"])).is_equal_approx(9.0, 0.0001)


func test_a_ray_beside_the_crown_picks_no_tree() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3(100.0, 0.0, 0.0), [{"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -10.0))], [0])], 1)
	tile.set_instance_sets(job["instances"])
	# Two metres east of the trunk, beyond its one-metre crown.
	assert_dict(tile.pick(Vector3(112.0, 1.0, 0.0), Vector3(0.0, 0.0, -1.0))).is_empty()


func test_hiding_the_tile_hides_its_trees() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	add_child(tile)
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -10.0))], [0])], 1)
	tile.set_instance_sets(job["instances"])
	var node := tile.multimesh_instance("tree_broadleaf")
	assert_bool(node.is_visible_in_tree()).is_true()
	tile.visible = false
	assert_bool(node.is_visible_in_tree()).is_false()


func test_a_tile_is_not_thinned_until_the_reply_says_so() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	assert_bool(tile.thinned).is_false()


func test_the_canopy_and_its_edge_build_and_the_water_and_watercourse_build_with_the_water_material() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.set_built(_built([
		_quad_spec("canopy_top", "canopy"),
		_quad_spec("canopy_edge", "canopy_edge"),
		_quad_spec("water", "water"),
		_quad_spec("watercourse", "watercourse"),
	]))
	assert_object(tile.mesh_instance("canopy_top")).is_not_null()
	assert_object(tile.mesh_instance("canopy_edge")).is_not_null()
	assert_object(tile.mesh_instance("water")).is_not_null()
	assert_object(tile.mesh_instance("watercourse")).is_not_null()
	assert_bool(tile.mesh_instance("water").material_override == WaterMaterial.for_key("water")).is_true()
	assert_bool(tile.mesh_instance("watercourse").material_override == WaterMaterial.for_key("watercourse")).is_true()


func test_the_canopy_varies_a_little_per_object_and_the_walls_do_not() -> void:
	var canopy := ContextMaterials.for_key("canopy") as ShaderMaterial
	assert_float(canopy.get_shader_parameter("variation")).is_greater(0.0)
	var wall := ContextMaterials.for_key("building_wall") as ShaderMaterial
	assert_float(wall.get_shader_parameter("variation")).is_equal(0.0)
	var colour: Color = canopy.get_shader_parameter("albedo_colour")
	assert_bool(colour.g > colour.r and colour.g > colour.b).is_true()


func test_each_tree_model_has_a_material_that_reads_the_instance_variation() -> void:
	for key: String in ContextMaterials.TREE_KEYS:
		var material := ContextMaterials.for_key(key) as ShaderMaterial
		assert_object(material).is_not_null()
		assert_bool(material.shader.code.contains("INSTANCE_CUSTOM.r")).is_true()


# --- Part B fix round 1: the top cap, the owners, the selection, the buffer and the MSAA flavour --------------------------

func test_a_ray_straight_down_through_a_crown_picks_its_top_cap_and_one_beside_it_does_not() -> void:
	assert_float(ContextTile._cylinder_hit(Vector3(10.0, 50.0, -10.0), Vector3(0.0, -1.0, 0.0), Vector3(10.0, 0.0, -10.0), 1.0, 2.0)).is_equal_approx(48.0, 0.0001)
	assert_bool(is_inf(ContextTile._cylinder_hit(Vector3(12.0, 50.0, -10.0), Vector3(0.0, -1.0, 0.0), Vector3(10.0, 0.0, -10.0), 1.0, 2.0))).is_true()


func test_a_crown_hit_behind_the_ray_is_refused() -> void:
	# The wall is ten metres behind a ray that starts past it and points away (X05).
	assert_bool(is_inf(ContextTile._cylinder_hit(Vector3(25.0, 1.0, -10.0), Vector3(1.0, 0.0, 0.0), Vector3(10.0, 0.0, -10.0), 1.0, 2.0))).is_true()
	# A ray from below the crown never meets its top cap, which faces up.
	assert_bool(is_inf(ContextTile._cylinder_hit(Vector3(10.0, -5.0, -10.0), Vector3(0.0, 1.0, 0.0), Vector3(10.0, 0.0, -10.0), 1.0, 2.0))).is_true()


func test_a_crown_wall_below_the_ground_is_refused() -> void:
	# A horizontal ray one metre under the ground meets the trunk's wall below the ground (X06).
	assert_bool(is_inf(ContextTile._cylinder_hit(Vector3(-5.0, -1.0, -10.0), Vector3(1.0, 0.0, 0.0), Vector3(10.0, 0.0, -10.0), 1.0, 2.0))).is_true()
	assert_float(ContextTile._cylinder_hit(Vector3(-5.0, 1.0, -10.0), Vector3(1.0, 0.0, 0.0), Vector3(10.0, 0.0, -10.0), 1.0, 2.0)).is_equal_approx(14.0, 0.0001)


func test_the_nearer_of_two_trees_is_picked_with_its_own_owner_not_the_first_instances() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3(100.0, 0.0, 0.0), [{"id": "wood"}, {"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -10.0)),
		_tree_row(1.0, 2.0, Vector3(30.0, 0.0, -10.0)),
	], [0, 1])], 2)
	tile.set_instance_sets(job["instances"])
	assert_int(int(tile.pick(Vector3(110.0, 50.0, -10.0), Vector3(0.0, -1.0, 0.0))["object"])).is_equal(0)
	assert_int(int(tile.pick(Vector3(130.0, 50.0, -10.0), Vector3(0.0, -1.0, 0.0))["object"])).is_equal(1)


func test_an_owner_index_is_kept_when_it_names_the_last_object_and_refused_one_past_it() -> void:
	var kept := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 1.0, Vector3.ZERO)], [1])], 2)
	assert_int((kept["instances"] as Array).size()).is_equal(1)
	var refused := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 1.0, Vector3.ZERO)], [2])], 2)
	assert_array(refused["instances"]).is_empty()


func test_a_selected_object_tints_its_trees_and_its_water_by_an_instance_uniform_and_writes_no_data() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.set_built(_built([_quad_spec("water", "water")]))
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(3.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(8.0, 0.0, -9.0)),
	], [0, 1])], 2)
	tile.set_instance_sets(job["instances"])
	var node := tile.multimesh_instance("tree_broadleaf")
	var before := node.multimesh.buffer.duplicate()
	tile.set_selected_object(1)
	assert_int(node.get_instance_shader_parameter("selected_object")).is_equal(1)
	assert_int(tile.mesh_instance("water").get_instance_shader_parameter("selected_object")).is_equal(1)
	assert_array(Array(node.multimesh.buffer)).is_equal(Array(before))
	tile.set_selected_object(-1)
	assert_int(node.get_instance_shader_parameter("selected_object")).is_equal(-1)
	assert_int(tile.mesh_instance("water").get_instance_shader_parameter("selected_object")).is_equal(-1)


func test_the_tree_buffer_carries_each_owner_index_in_green_and_each_variation_in_red() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(3.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(8.0, 0.0, -9.0)),
	], [0, 1])], 2)
	tile.set_instance_sets(job["instances"])
	var buffer := tile.multimesh_instance("tree_broadleaf").multimesh.buffer
	assert_int(buffer.size()).is_equal(32)
	assert_float(buffer[13]).is_equal(0.0)
	assert_float(buffer[29]).is_equal(1.0)
	assert_float(buffer[12]).is_equal_approx(ContextTile.variation_of(0), 0.0000001)
	assert_float(buffer[28]).is_equal_approx(ContextTile.variation_of(1), 0.0000001)


func test_the_multimesh_buffer_holds_each_transform_in_godot_rows_and_its_custom_data() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	# A crown radius 2 and height 4 at (3, 0, -5): the x column (2, 0, 0), y (0, 4, 0), z (0, 0, 2), the origin (3, 0, -5).
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(2.0, 4.0, Vector3(3.0, 0.0, -5.0))], [0])], 1)
	tile.set_instance_sets(job["instances"])
	var buffer := tile.multimesh_instance("tree_broadleaf").multimesh.buffer
	# Godot keeps a transform as three rows: each basis row's components, then the origin's component.
	assert_array(Array(buffer.slice(0, 12))).is_equal([2.0, 0.0, 0.0, 3.0, 0.0, 4.0, 0.0, 0.0, 0.0, 0.0, 2.0, -5.0])
	assert_float(buffer[12]).is_equal_approx(ContextTile.variation_of(0), 0.0000001)
	assert_float(buffer[13]).is_equal(0.0)


func test_the_tree_shader_reads_the_owner_index_and_tints_the_selected_one() -> void:
	var code := (ContextMaterials.for_key("tree_broadleaf") as ShaderMaterial).shader.code
	assert_bool(code.contains("instance uniform int selected_object = -1;")).is_true()
	assert_bool(code.contains("owner = INSTANCE_CUSTOM.g;")).is_true()
	assert_bool(code.contains("abs(owner - float(selected_object)) < 0.5")).is_true()


# --- Review fix 2: the camera inside a crown, the cap and wall cases, the packing, the pick clusters -------------------------------

## F3: a camera inside one tree's crown, aimed at a second tree 100 m away, picks the second tree.
func test_a_camera_inside_one_crown_picks_the_second_tree_a_hundred_metres_on() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "tree"}, {"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -10.0)),
		_tree_row(1.0, 2.0, Vector3(110.0, 0.0, -10.0)),
	], [0, 1])], 2)
	tile.set_instance_sets(job["instances"])
	# 0.2 m from the first trunk, at 1 m of height: inside its crown, so that tree is not hit.
	var hit := tile.pick(Vector3(10.2, 1.0, -10.0), Vector3(1.0, 0.0, 0.0))
	assert_int(int(hit["object"])).is_equal(1)
	assert_float(float(hit["t"])).is_equal_approx(98.8, 0.0001)
	assert_bool(is_inf(ContextTile._cylinder_hit(Vector3(10.2, 1.0, -10.0), Vector3(1.0, 0.0, 0.0), Vector3(10.0, 0.0, -10.0), 1.0, 2.0))).is_true()


## N02: a rotated, non-uniformly scaled basis packs into the MultiMesh buffer row by row, every one of its twelve values in place.
func test_the_multimesh_buffer_packs_a_rotated_scaled_basis_row_by_row_value_by_value() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	var basis := Basis.from_euler(Vector3(0.3, 0.7, -0.2)).scaled(Vector3(2.0, 3.0, 0.5))
	var origin := Vector3(3.0, -1.5, -5.0)
	var row := [
		basis.x.x, basis.y.x, basis.z.x, origin.x,
		basis.x.y, basis.y.y, basis.z.y, origin.y,
		basis.x.z, basis.y.z, basis.z.z, origin.z,
	]
	var job := _built_with_trees([_tree_set("tree_broadleaf", [[
		basis.x.x, basis.x.y, basis.x.z, basis.y.x, basis.y.y, basis.y.z, basis.z.x, basis.z.y, basis.z.z, origin.x, origin.y, origin.z,
	]], [0])], 1)
	tile.set_instance_sets(job["instances"])
	var buffer := tile.multimesh_instance("tree_broadleaf").multimesh.buffer
	for value in 12:
		assert_float(buffer[value]).append_failure_message("buffer value %d is %s, not %s" % [value, buffer[value], row[value]]) \
			.is_equal_approx(row[value], 0.000001)
	assert_float(buffer[12]).is_equal_approx(ContextTile.variation_of(0), 0.0000001)
	assert_float(buffer[13]).is_equal(0.0)


## C05 and C06: a tree whose ground is 16 m below the base point is picked through its cap and through its wall.
func test_a_tree_standing_on_ground_at_minus_16_is_picked_through_its_cap_and_its_wall() -> void:
	var cap := ContextTile._cylinder_hit(Vector3(0.0, 10.0, 0.0), Vector3(0.0, -1.0, 0.0), Vector3(0.0, -16.0, 0.0), 2.0, 8.0)
	assert_float(cap).append_failure_message("the cap of a tree on ground at -16 m was %s, not its top at -8 m" % cap).is_equal_approx(18.0, 0.0001)
	var wall := ContextTile._cylinder_hit(Vector3(-10.0, -12.0, 0.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, -16.0, 0.0), 2.0, 8.0)
	assert_float(wall).append_failure_message("the wall of a tree on ground at -16 m was %s, not 8" % wall).is_equal_approx(8.0, 0.0001)


## C02: a camera outside the crown and below its top, whose ray meets the cap's plane only behind the camera, does not hit the tree.
func test_a_ray_that_meets_the_cap_plane_only_behind_the_camera_does_not_pick_the_tree() -> void:
	# Its extension meets y = 2 at x = 0.5, inside the 1 m radius, but at t = -1: behind the camera.
	assert_bool(is_inf(ContextTile._cylinder_hit(Vector3(1.5, 1.0, 0.0), Vector3(1.0, -1.0, 0.0), Vector3.ZERO, 1.0, 2.0))).is_true()


## C04: a steep ray that enters through the cap, where the wall's root is farther, takes the cap's distance.
func test_a_steep_ray_entering_through_the_cap_takes_the_caps_distance_not_the_farther_wall() -> void:
	# The cap at t = 6 (x = -1.5 on it); the wall's near root is behind the ray and its far root at t = 7.
	assert_float(ContextTile._cylinder_hit(Vector3(1.5, 10.0, 0.0), Vector3(-0.5, -1.0, 0.0), Vector3.ZERO, 2.0, 4.0)) \
		.append_failure_message("the steep ray did not take the cap's distance of 6").is_equal_approx(6.0, 0.0001)


## F5: the worker clusters an instance set by the 32 m cell of each tree's ground position, in the set's order within a cluster.
func test_the_worker_clusters_an_instance_set_by_its_32_metre_cell() -> void:
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(5.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(70.0, 0.0, 100.0)),
		_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(20.0, 0.0, -5.0)),
	], [0, 1, 0, 0])], 2)
	var clusters: Array = (job["instances"] as Array)[0]["clusters"]
	assert_int(clusters.size()).is_equal(2)
	assert_array(Array((clusters[0] as Dictionary)["members"])).is_equal([0, 2, 3])
	assert_array(Array((clusters[1] as Dictionary)["members"])).is_equal([1])


## F5: a ray that crosses only one cluster tests none of the other cluster's instances, and the count is the crossed cluster's members.
func test_a_ray_that_crosses_one_cluster_tests_none_of_the_other_clusters_instances() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "wood"}, {"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(5.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(20.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(70.0, 0.0, 100.0)),
		_tree_row(1.0, 2.0, Vector3(80.0, 0.0, 100.0)),
	], [1, 1, 1, 0, 0])], 2)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(-10.0, 1.0, -5.0), Vector3(1.0, 0.0, 0.0))
	assert_int(int(hit["object"])).is_equal(1)
	assert_float(float(hit["t"])).is_equal_approx(14.0, 0.0001)
	# Three members in the crossed cluster; the two trees of the other cluster, a hundred metres off the ray, are not tested.
	assert_int(tile.tested_instances()).append_failure_message("the pick tested %d instances, not the crossed cluster's 3" % tile.tested_instances()) \
		.is_equal(3)


## F5: a cluster the ray enters beyond the best hit so far is not tested: the nearest hit comes first, and the loop stops there.
func test_a_cluster_the_ray_enters_beyond_the_best_hit_is_not_tested() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "wood"}, {"id": "tree"}])
	# The same ray along z = -5 crosses the first cluster (trees at x 5 to 20) and then a second one at x 70, behind the first hit.
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(5.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(20.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(70.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(75.0, 0.0, -5.0)),
	], [1, 1, 1, 0, 0])], 2)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(-10.0, 1.0, -5.0), Vector3(1.0, 0.0, 0.0))
	assert_int(int(hit["object"])).is_equal(1)
	assert_int(tile.tested_instances()).append_failure_message("the pick tested %d instances, not the first cluster's 3" % tile.tested_instances()) \
		.is_equal(3)


# --- Review round 3: pick-level tests through build_job, set_instance_sets and pick ----------------------------------------------

## C06 (round 3): a tree of radius 2 and height 8 stands at y = -16. A level ray at y = -12 meets its wall at t = 8.
func test_a_tree_on_ground_at_minus_16_is_hit_on_its_wall_through_build_job_and_pick() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(2.0, 8.0, Vector3(0.0, -16.0, 0.0))], [0])], 1)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(-10.0, -12.0, 0.0), Vector3(1.0, 0.0, 0.0))
	assert_int(int(hit["object"])).is_equal(0)
	assert_float(float(hit["t"])).is_equal_approx(8.0, 0.0001)


## C06 (round 3): the same tree, straight down from (0, 10, 0): its top cap at y = -8 is met at t = 18.
func test_a_tree_on_ground_at_minus_16_is_hit_on_its_cap_through_build_job_and_pick() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(2.0, 8.0, Vector3(0.0, -16.0, 0.0))], [0])], 1)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(0.0, 10.0, 0.0), Vector3(0.0, -1.0, 0.0))
	assert_int(int(hit["object"])).is_equal(0)
	assert_float(float(hit["t"])).is_equal_approx(18.0, 0.0001)


## K06 (round 3): the crossed clusters come in the order far, farther, near; the pick is the near tree, at t = 14.
func test_the_near_tree_is_picked_when_the_crossed_clusters_are_listed_far_farther_near() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "wood"}, {"id": "tree"}, {"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [
		_tree_row(1.0, 2.0, Vector3(70.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(130.0, 0.0, -5.0)),
		_tree_row(1.0, 2.0, Vector3(5.0, 0.0, -5.0)),
	], [0, 1, 2])], 3)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(-10.0, 1.0, -5.0), Vector3(1.0, 0.0, 0.0))
	assert_int(int(hit["object"])).is_equal(2)
	assert_float(float(hit["t"])).is_equal_approx(14.0, 0.0001)


## I04 (round 3): a camera 0.5 m outside a crown of radius 1 (1.5 m from its axis) meets its wall at t = 0.5.
func test_a_camera_just_outside_a_crown_hits_its_wall_at_half_a_metre() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -10.0))], [0])], 1)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(11.5, 1.0, -10.0), Vector3(-1.0, 0.0, 0.0))
	assert_int(int(hit["object"])).is_equal(0)
	assert_float(float(hit["t"])).is_equal_approx(0.5, 0.0001)


## K10 (round 3): an off-axis ray along +x at z = -10.5 meets the crown of radius 1 at (10, 0, -10) at t = 10 - sqrt(0.75).
func test_an_off_axis_ray_meets_a_crown_at_ten_minus_root_three_quarters() -> void:
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.setup("vegetation", 0, 0, 1, Vector3.ZERO, [{"id": "tree"}])
	var job := _built_with_trees([_tree_set("tree_broadleaf", [_tree_row(1.0, 2.0, Vector3(10.0, 0.0, -10.0))], [0])], 1)
	tile.set_instance_sets(job["instances"])
	var hit := tile.pick(Vector3(0.0, 1.0, -10.5), Vector3(1.0, 0.0, 0.0))
	assert_int(int(hit["object"])).is_equal(0)
	assert_float(float(hit["t"])).is_equal_approx(10.0 - sqrt(0.75), 0.0001)


func test_the_context_tree_and_water_shaders_all_take_the_msaa_flavour_together() -> void:
	var tree := ContextMaterials.for_key("tree_broadleaf") as ShaderMaterial
	var wall := ContextMaterials.for_key("building_wall") as ShaderMaterial
	var water := WaterMaterial.for_key(WaterMaterial.WATER) as ShaderMaterial
	ContextMaterials.use_coverage(true)
	assert_bool(wall.shader.code.contains("alpha_to_coverage")).is_true()
	assert_bool(tree.shader.code.contains("alpha_to_coverage")).is_true()
	assert_bool(water.shader.code.contains("alpha_to_coverage")).is_true()
	ContextMaterials.use_coverage(false)
	assert_bool(wall.shader.code.contains("alpha_to_coverage")).is_false()
	assert_bool(tree.shader.code.contains("alpha_to_coverage")).is_false()
	assert_bool(water.shader.code.contains("alpha_to_coverage")).is_false()
