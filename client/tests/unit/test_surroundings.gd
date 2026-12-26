extends GdUnitTestSuite
## T-318: the surroundings of the presentation and VR looks. The rows of windows by height, the buildings' shell and its node, the forms and
## the budgets of the trees, patterns that stay in place when the render origin moves, the ground's image, and the haze and the skies.

const SURFACE_SHADERS: Array[String] = [
	"res://addons/coypu_viewport/scene/context/building_facade.gdshader",
	"res://addons/coypu_viewport/scene/context/water_surface.gdshader",
	"res://addons/coypu_viewport/view_looks/procedural_family.gdshader",
]


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


# --- the buildings ----------------------------------------------------------------------------------------------------------------------

func test_the_rows_of_windows_follow_the_height_of_the_wall() -> void:
	var expected := {1.5: 1, 2.9: 1, 4.9: 1, 5.0: 2, 6.0: 2, 9.1: 3, 12.0: 4, 30.0: 10}
	for eaves_m: float in expected:
		assert_int(BuildingFacade.rows_of(eaves_m)).override_failure_message("%s m" % eaves_m).is_equal(expected[eaves_m])
	# The shader counts them with the same storey and the same share.
	assert_float(BuildingFacade.STOREY_M).is_equal(3.0)
	assert_str(BuildingFacade.SHADER.code).contains("const float STOREY = 3.0;")
	assert_str(BuildingFacade.SHADER.code).contains("max(1.0, floor(eaves / STOREY + %.2f))" % BuildingFacade.ROW_SHARE)


func test_a_building_keeps_its_own_number_whatever_stands_beside_it() -> void:
	assert_float(BuildingFacade.seed_of("b1")).is_equal(BuildingFacade.seed_of("b1"))
	assert_float(BuildingFacade.seed_of("b1")).is_not_equal(BuildingFacade.seed_of("b2"))
	var alone := BuildingFacade.arrays_of(_checked_shell([0, 0, 0, 0]), [{"id": "b2"}])
	var beside := BuildingFacade.arrays_of(_checked_shell([1, 1, 1, 1]), [{"id": "b1"}, {"id": "b2"}])
	assert_float((alone[Mesh.ARRAY_TEX_UV2] as PackedVector2Array)[0].y).is_equal((beside[Mesh.ARRAY_TEX_UV2] as PackedVector2Array)[0].y)
	assert_float((beside[Mesh.ARRAY_TEX_UV2] as PackedVector2Array)[0].x).is_equal(1.0)


func test_a_shell_without_a_facade_number_for_every_vertex_is_not_drawn() -> void:
	var shell := _checked_shell([0, 0, 0, 0])
	shell["facade"] = PackedFloat32Array([1.0, 2.0])
	assert_array(BuildingFacade.arrays_of(shell, [{"id": "b"}])).is_empty()


func test_the_shell_stands_in_for_the_blocks_while_the_look_is_opaque_and_is_never_picked() -> void:
	var tile := _tile_with_shell()
	assert_bool(tile.mesh_instance("walls").visible).is_true()
	assert_bool(tile.mesh_instance("shell").visible).is_false()
	tile.apply_look(true, true)
	assert_bool(tile.mesh_instance("walls").visible).is_false()
	assert_bool(tile.mesh_instance("shell").visible).is_true()
	assert_object(tile.mesh_instance("shell").material_override).is_same(BuildingFacade.material())
	assert_int(tile.surface_count()).override_failure_message("the pick reads the blocks alone").is_equal(1)
	tile.apply_look(false, false)
	assert_bool(tile.mesh_instance("walls").visible).is_true()
	assert_bool(tile.mesh_instance("shell").visible).is_false()


func test_a_tile_without_a_shell_keeps_its_blocks_in_every_look() -> void:
	var job := {"surfaces": [_quad("walls", "building_wall")], "objects": [{"id": "b"}]}
	ContextTile.build_job(job)
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.set_built(job["built"])
	tile.set_shell(job.get("shell", {}))
	tile.apply_look(true, true)
	assert_bool(tile.mesh_instance("walls").visible).is_true()


# --- the trees --------------------------------------------------------------------------------------------------------------------------

func test_there_are_the_forms_the_look_asks_for_and_a_shrub_is_no_tree() -> void:
	assert_int((TreeSpecies.VARIANTS["tree_broadleaf"] as Array).size()).is_greater_equal(4)
	assert_int((TreeSpecies.VARIANTS["tree_conifer"] as Array).size()).is_greater_equal(2)
	assert_int((TreeSpecies.VARIANTS["shrub"] as Array).size()).is_greater_equal(3)


func test_every_variant_of_a_model_has_the_same_parts_within_the_budget() -> void:
	assert_int(FoliageShapes.near_triangles()).is_less_equal(320)
	for model: String in TreeSpecies.VARIANTS:
		var packed := FoliageShapes.packed_of(model)
		var indices: PackedInt32Array = packed["indices"]
		assert_int(indices.size() / 3).override_failure_message(model).is_equal(FoliageShapes.near_triangles() + 2)
		var image: Image = packed["image"]
		assert_int(image.get_height()).is_equal(2 * (TreeSpecies.VARIANTS[model] as Array).size())
		assert_int(image.get_width()).is_equal((packed["positions"] as PackedVector3Array).size() - 4)
		for index in (TreeSpecies.VARIANTS[model] as Array).size():
			var parts := FoliageShapes.parts_of(model, index)
			assert_int(parts.positions.size()).is_equal(image.get_width())
			for place in parts.positions:
				assert_bool(is_finite(place.x + place.y + place.z) and place.y > -0.2 and place.y < 1.1 and Vector2(place.x, place.z).length() < 1.15) \
					.override_failure_message("%s %d has a vertex at %s" % [model, index, place]).is_true()


func test_a_tree_has_bark_a_dark_core_and_cut_out_leaves() -> void:
	for model: String in TreeSpecies.VARIANTS:
		var kinds := FoliageShapes.parts_of(model, 0).kinds
		assert_int(kinds.count(0.0)).is_greater(0)
		assert_int(kinds.count(1.0)).is_greater(0)
		assert_int(kinds.size() - kinds.count(0.0) - kinds.count(1.0)).is_equal(4 * FoliageShapes.CLUMPS)


func test_the_leaves_have_holes_in_every_cell() -> void:
	var image := FoliagePictures.leaves_image()
	for cell in 4:
		var corner := Vector2i(cell % 2, cell / 2) * FoliagePictures.LEAF_CELL
		var covered := 0
		for y in range(0, FoliagePictures.LEAF_CELL, 4):
			for x in range(0, FoliagePictures.LEAF_CELL, 4):
				covered += 1 if image.get_pixelv(corner + Vector2i(x, y)).a > 0.5 else 0
		var share := float(covered) / pow(FoliagePictures.LEAF_CELL / 4.0, 2.0)
		assert_float(share).override_failure_message("cell %d is covered to %.2f" % [cell, share]).is_between(0.15, 0.8)


func test_every_variant_has_its_own_cells_in_the_far_pictures() -> void:
	var cells := 0
	for model: String in TreeSpecies.VARIANTS:
		assert_int(FoliagePictures.first_cell(model)).is_equal(cells)
		cells += FoliagePictures.VIEWS * (TreeSpecies.VARIANTS[model] as Array).size()
	assert_int(FoliagePictures.rows() * FoliagePictures.COLUMNS).is_greater_equal(cells)


func test_the_opaque_look_draws_the_leafy_trees_and_the_others_todays() -> void:
	assert_object(ContextMaterials.drawn_material("tree_broadleaf", true)).is_same(FoliageModels.material_of("tree_broadleaf"))
	assert_object(ContextMaterials.drawn_material("tree_broadleaf", false)).is_same(ContextMaterials.for_key("tree_broadleaf"))
	assert_int(FoliageModels.mesh_of("tree_broadleaf").get_surface_count()).override_failure_message("one draw a tree cell").is_equal(1)


func test_the_leaves_are_cut_and_never_blended() -> void:
	for coverage: bool in [false, true]:
		var code := FoliageModels.code_of(coverage)
		assert_str(code).contains("ALPHA_SCISSOR_THRESHOLD")
		assert_bool(code.contains("alpha_to_coverage")).is_equal(coverage)
		assert_bool(code.contains("blend_") or code.contains("depth_draw_always")).is_false()


func test_the_near_distance_is_shorter_in_the_headset() -> void:
	assert_float(FoliageModels.VR_NEAR_M).is_less(FoliageModels.NEAR_M)
	FoliageModels.set_near(FoliageModels.VR_NEAR_M)
	assert_float(FoliageModels.near_m()).is_equal(FoliageModels.VR_NEAR_M)
	FoliageModels.set_near(FoliageModels.NEAR_M)


# --- the render origin -----------------------------------------------------------------------------------------------------------------

func test_a_move_of_the_render_origin_leaves_every_pattern_on_its_place() -> void:
	SurfaceGlobals.register()
	var place := Vector3(5123.25, 12.5, -7311.75)
	var seen: Array[Vector3] = []
	for origin: Vector3 in [Vector3.ZERO, Vector3(5000.0, 0.0, -7000.0), Vector3(-1200.0, 100.0, 2500.0)]:
		Origin.shift_to(origin.x, origin.y, origin.z)
		var shift: Vector3 = SurfaceGlobals.value(SurfaceGlobals.SHIFT_PARAM)
		seen.append(Origin.local(place.x, place.y, place.z) + shift)
		# A layer of the ground's image: the drawn part and the shift's own fraction land on the same texel, tile for tile.
		var drawn := Origin.local(place.x, place.y, place.z)
		for size: float in [1.7, 4.7, 73.0, 3119.0]:
			var at := fposmod(drawn.x / size + fposmod(shift.x / size, 1.0), 1.0)
			var gap := absf(at - fposmod(place.x / size, 1.0))
			assert_float(minf(gap, 1.0 - gap)).override_failure_message("a layer of %s m moves" % size).is_less(2e-3)
	for other in seen:
		assert_vector(other).is_equal_approx(place, Vector3.ONE * 1e-2)


func test_every_patterned_surface_adds_the_shift() -> void:
	for path in SURFACE_SHADERS:
		var code := (load(path) as Shader).code
		assert_str(code).override_failure_message(path).contains("coypu_world_shift")
	assert_str(FileAccess.get_file_as_string("res://addons/coypu_viewport/view_looks/grassland.gdshaderinc")).contains("fract(turn * coypu_world_shift.xz / size)")
	assert_str(TerrainMaterial.GROUND_CODE).contains("world + coypu_world_shift")


func test_no_surface_of_the_look_reads_the_screen_or_blends() -> void:
	for path in SURFACE_SHADERS + ["res://addons/coypu_viewport/view_looks/day_sky.gdshader"]:
		var code := (load(path) as Shader).code
		for word: String in ["hint_screen_texture", "hint_depth_texture", "blend_", "ALPHA ="]:
			assert_bool(code.contains(word)).override_failure_message("%s has %s" % [path, word]).is_false()


# --- the ground, the light and the air ------------------------------------------------------------------------------------------------

func test_the_grounds_image_averages_to_a_half_and_its_edges_meet() -> void:
	var image := GroundImage.image()
	var sums := [0.0, 0.0, 0.0, 0.0]
	var seam := 0.0
	var inside := 0.0
	var side := GroundImage.SIDE
	for y in range(0, side, 4):
		for x in range(0, side, 4):
			var value := image.get_pixel(x, y)
			for channel in 4:
				sums[channel] += value[channel]
		seam += absf(image.get_pixel(0, y).b - image.get_pixel(side - 1, y).b)
		inside += absf(image.get_pixel(200, y).b - image.get_pixel(201, y).b)
	for channel in 4:
		assert_float(sums[channel] / pow(side / 4.0, 2.0)).override_failure_message("channel %d" % channel).is_equal_approx(0.5, 0.02)
	assert_float(seam).is_less(4.0 * inside + 1.0)


func test_the_windows_are_lit_as_the_sun_goes_down() -> void:
	assert_float(SurfaceGlobals.daylight_at(45.0)).is_equal(1.0)
	assert_float(SurfaceGlobals.daylight_at(6.0)).is_between(0.15, 0.8)
	assert_float(SurfaceGlobals.daylight_at(-1.0)).is_equal(0.0)
	assert_str(BuildingFacade.SHADER.code).contains("(1.0 - coypu_daylight)")


func test_the_low_sun_is_warm_and_the_high_sun_white() -> void:
	assert_bool(SunLight.colour_of(60.0).is_equal_approx(Color.WHITE)).is_true()
	var low := SunLight.colour_of(3.0)
	assert_bool(low.r > low.g and low.g > low.b).is_true()


func test_the_presentation_and_vr_looks_show_the_surroundings_and_engineering_does_not() -> void:
	assert_bool(ViewLook.shows_surroundings(ViewState.PRESENTATION)).is_true()
	assert_bool(ViewLook.shows_surroundings(ViewState.VR)).is_true()
	assert_bool(ViewLook.shows_surroundings(ViewState.ENGINEERING)).is_false()
	assert_bool(ViewLook.context_opaque(ViewState.VR, ViewState.XRAY)).is_false()


# --- helpers ----------------------------------------------------------------------------------------------------------------------------

static func _quad(name: String, material: String) -> Dictionary:
	return {
		"name": name, "material": material,
		"positions": PackedVector3Array([Vector3(0, 0, -5), Vector3(10, 0, -5), Vector3(10, 10, -5), Vector3(0, 10, -5)]),
		"normals": PackedVector3Array([Vector3.BACK, Vector3.BACK, Vector3.BACK, Vector3.BACK]),
		"indices": PackedInt32Array([0, 2, 1, 0, 3, 2]), "object_ranges": PackedInt32Array([0, 6]),
	}


static func _checked_shell(owners: Array) -> Dictionary:
	var shell := _quad("shell", "building_shell")
	shell["object_of_vertex"] = PackedFloat32Array(owners)
	shell["facade"] = PackedFloat32Array([-5, 0, 10, 10, 5, 0, 10, 10, 5, 10, 10, 10, -5, 10, 10, 10])
	return shell


func _tile_with_shell() -> ContextTile:
	var shell := _quad("shell", "building_shell")
	shell["facade"] = PackedFloat32Array([-5, 0, 10, 10, 5, 0, 10, 10, 5, 10, 10, 10, -5, 10, 10, 10])
	var job := {"surfaces": [_quad("walls", "building_wall"), shell], "objects": [{"id": "b"}]}
	ContextTile.build_job(job)
	var tile: ContextTile = auto_free(ContextTile.new())
	tile.set_built(job["built"])
	tile.set_shell(job["shell"])
	return tile
