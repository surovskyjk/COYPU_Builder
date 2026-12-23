extends GdUnitTestSuite
## TreeModels and TreeSpecies unit tests (T-155, Part B; T-277): the variants of the three instance models are built in code, in three
## levels within their triangle budgets, one metre tall and within a metre of the axis, with their faces pointing outward, and each tree's
## variant comes from its place. No backend.

const MODELS: Array[String] = [TreeModels.MODEL_BROADLEAF, TreeModels.MODEL_CONIFER, TreeModels.MODEL_SHRUB]


## The shapes of every variant of `model`, one list of three levels each.
static func _shapes(model: String) -> Array:
	var out: Array = []
	for index in TreeModels.variant_count(model):
		out.append(TreeSpecies.levels_of(model, index))
	return out


func test_every_level_of_every_variant_keeps_to_its_triangle_budget() -> void:
	var budgets := [TreeModels.MAX_TRIANGLES, TreeModels.MAX_MIDDLE_TRIANGLES, TreeModels.MAX_FAR_TRIANGLES]
	assert_array(budgets).is_equal([220, 60, 24])
	for model: String in MODELS:
		assert_object(TreeModels.mesh_of(model)).is_not_null()
		for shapes: Array in _shapes(model):
			for level in 3:
				var triangles := (shapes[level] as TreeSpecies.Shape).triangles()
				assert_int(triangles).override_failure_message("%s level %d: %d" % [model, level, triangles]).is_between(12, budgets[level])


## T-277: the unit frame stays. Every variant is 1 m tall and within 1 m of its axis; the first of each model fills it, and a slender
## species keeps to the width its table gives.
func test_each_variant_is_one_metre_tall_and_as_wide_as_its_table_says() -> void:
	for model: String in MODELS:
		assert_float(float(TreeSpecies.VARIANTS[model][0]["width"])).is_equal(1.0)
		for index in TreeModels.variant_count(model):
			var width := float(TreeSpecies.VARIANTS[model][index]["width"])
			assert_float(width).is_less_equal(1.0)
			for shape: TreeSpecies.Shape in TreeSpecies.levels_of(model, index):
				var low := INF
				var high := -INF
				var across := 0.0
				for vertex: Vector3 in shape.positions:
					low = minf(low, vertex.y)
					high = maxf(high, vertex.y)
					across = maxf(across, Vector2(vertex.x, vertex.z).length())
				assert_float(low).is_equal_approx(0.0, 0.03)
				assert_float(high).is_equal_approx(1.0, 0.001)
				assert_float(across).is_equal_approx(width, 0.001)


## Outward, in the engine's sense: a face's clockwise side is the side its vertices' normals point to. A crown in one surface has its
## own test below, since a hollow between two of its lumps turns a face away from the crown's round.
func test_every_face_of_every_variant_is_drawn_from_outside() -> void:
	for model: String in MODELS:
		for shapes: Array in _shapes(model):
			for shape: TreeSpecies.Shape in shapes:
				var inward := 0
				for t in range(0, shape.indices.size(), 3):
					if model != TreeModels.MODEL_CONIFER and shape.leaf[shape.indices[t]] > 0.5:
						continue
					var a := shape.positions[shape.indices[t]]
					var b := shape.positions[shape.indices[t + 1]]
					var c := shape.positions[shape.indices[t + 2]]
					var facing := (c - a).cross(b - a)
					var normals := shape.normals[shape.indices[t]] + shape.normals[shape.indices[t + 1]] + shape.normals[shape.indices[t + 2]]
					if facing.dot(normals) < -1e-9:
						inward += 1
				assert_int(inward).override_failure_message("%s: %d faces inward" % [model, inward]).is_equal(0)


## The crown of a star-shaped variant (a broadleaf or a bush) is closed round its centre: each of its faces is seen from outside.
func test_a_crowns_faces_look_away_from_its_centre() -> void:
	for model: String in [TreeModels.MODEL_BROADLEAF, TreeModels.MODEL_SHRUB]:
		for index in TreeModels.variant_count(model):
			for shape: TreeSpecies.Shape in TreeSpecies.levels_of(model, index):
				var centre := Vector3.ZERO
				var leaves := 0
				for vertex in shape.positions.size():
					if shape.leaf[vertex] > 0.5:
						centre += shape.positions[vertex]
						leaves += 1
				centre /= float(leaves)
				var inward := 0
				for t in range(0, shape.indices.size(), 3):
					var a := shape.positions[shape.indices[t]]
					var b := shape.positions[shape.indices[t + 1]]
					var c := shape.positions[shape.indices[t + 2]]
					var facing := (c - a).cross(b - a)
					if shape.leaf[shape.indices[t]] > 0.5 and facing.length() > 1e-6 and facing.normalized().dot((a + b + c) / 3.0 - centre) < -0.02:
						inward += 1
				assert_int(inward).override_failure_message("%s %d: %d faces inward" % [model, index, inward]).is_equal(0)


func test_a_shape_is_the_same_each_time_it_is_made_and_no_two_variants_share_one() -> void:
	for model: String in MODELS:
		var seen: Array = []
		for index in TreeModels.variant_count(model):
			var positions := (TreeSpecies.levels_of(model, index)[0] as TreeSpecies.Shape).positions
			assert_bool(positions == (TreeSpecies.levels_of(model, index)[0] as TreeSpecies.Shape).positions).is_true()
			assert_bool(seen.has(positions)).is_false()
			seen.append(positions)


## T-277: the choice is the tree's place alone, exact in float32, and reaches every variant about evenly.
func test_the_choice_of_a_variant_comes_from_the_trees_place_and_reaches_every_variant() -> void:
	for model: String in MODELS:
		var count := TreeModels.variant_count(model)
		var hits := PackedInt32Array()
		hits.resize(count)
		for x in 40:
			for z in 40:
				var choice := TreeModels.choice_of(7.3 * x - 100.0, 6.9 * z - 140.0)
				assert_float(choice).is_equal(TreeModels.choice_of(7.3 * x - 100.0, 6.9 * z - 140.0))
				assert_float(PackedFloat32Array([choice])[0]).is_equal(choice)
				hits[TreeModels.variant_of(choice, count)] += 1
		for index in count:
			assert_int(hits[index]).override_failure_message("%s %d: %d" % [model, index, hits[index]]).is_greater(800 / count)
	assert_float(TreeModels.tone_of(3.0, 5.0)).is_between(0.0, 1.0)
	assert_bool(TreeModels.tone_of(3.0, 5.0) != TreeModels.tone_of(3.5, 5.0)).is_true()


## The vertex texture gives each variant's own vertices: a level's triangles, read through it, are the shape's, and its other vertices
## draw nothing.
func test_the_vertex_texture_holds_every_variants_triangles() -> void:
	for model: String in MODELS:
		var packed := TreeModels._packed_of(model)
		var image: Image = packed["image"]
		var width := image.get_width()
		assert_int(image.get_height()).is_equal(2 * TreeModels.variant_count(model))
		assert_int((packed["positions"] as PackedVector3Array).size()).is_equal(width)
		var data := image.get_data().to_float32_array()
		for index in TreeModels.variant_count(model):
			for level in 3:
				var shape: TreeSpecies.Shape = TreeSpecies.levels_of(model, index)[level]
				var drawn := 0
				var area := 0.0
				var indices: PackedInt32Array = packed["indices"][level]
				for t in range(0, indices.size(), 3):
					var corners := PackedVector3Array()
					for corner in 3:
						var at := 4 * (2 * index * width + indices[t + corner])
						corners.append(Vector3(data[at], data[at + 1], data[at + 2]))
					var twice := (corners[1] - corners[0]).cross(corners[2] - corners[0]).length()
					area += twice
					drawn += 1 if twice > 1e-7 else 0
				var expected := 0.0
				for t in range(0, shape.indices.size(), 3):
					var a := shape.positions[shape.indices[t]]
					expected += (shape.positions[shape.indices[t + 1]] - a).cross(shape.positions[shape.indices[t + 2]] - a).length()
				assert_int(drawn).is_equal(shape.triangles())
				assert_float(area).is_equal_approx(expected, 0.001)


## Broadleaves share one block of vertices, so a tree costs its own vertices once, not once a variant.
func test_the_variants_of_a_model_share_their_vertices() -> void:
	var shape: TreeSpecies.Shape = TreeSpecies.levels_of(TreeModels.MODEL_BROADLEAF, 0)[0]
	var packed := TreeModels._packed_of(TreeModels.MODEL_BROADLEAF)
	assert_int((packed["indices"][0] as PackedInt32Array).size()).is_equal(shape.indices.size())
	assert_int((packed["positions"] as PackedVector3Array).size()).is_less(200)
	assert_int((TreeModels._packed_of(TreeModels.MODEL_CONIFER)["positions"] as PackedVector3Array).size()).is_less(460)


func test_the_levels_follow_the_distance_and_each_has_its_own_bias() -> void:
	assert_int(TreeModels.level_at(0.0)).is_equal(0)
	assert_int(TreeModels.level_at(119.9)).is_equal(0)
	assert_int(TreeModels.level_at(120.0)).is_equal(1)
	assert_int(TreeModels.level_at(499.9)).is_equal(1)
	assert_int(TreeModels.level_at(500.0)).is_equal(2)
	# The engine takes the coarsest level whose edge, times the bias, over the distance is at most its threshold (a pixel's share of the
	# view): at any distance and threshold a view may have, each bias picks its own level.
	for distance: float in [0.5, 60.0, 5000.0]:
		for threshold: float in [0.0001, 0.01]:
			for level in 3:
				var picked := 0
				for coarser in TreeModels._LEVEL_EDGES.size():
					if TreeModels._LEVEL_EDGES[coarser] * TreeModels.bias_of(level) / distance <= threshold:
						picked = coarser + 1
				assert_int(picked).override_failure_message("level %d at %f" % [level, distance]).is_equal(level)


## The pick's proxies follow the variants: every vertex of a crown lies in its proxy or close to it, and a poplar's is as slim as the tree.
func test_each_variants_proxy_holds_its_crown() -> void:
	for model: String in MODELS:
		for index in TreeModels.variant_count(model):
			var proxy := TreeModels.proxy_of(model, index)
			var shape: TreeSpecies.Shape = TreeSpecies.levels_of(model, index)[0]
			for vertex in shape.positions.size():
				if shape.leaf[vertex] < 0.5:
					continue
				var at := shape.positions[vertex]
				var near := false
				if proxy.has("radii"):
					near = ((at - (proxy["centre"] as Vector3)) / (proxy["radii"] as Vector3)).length() <= 1.45
				else:
					near = Vector2(at.x, at.z).length() <= 1.35 * float(proxy["radius"]) * (1.05 - at.y) / (1.0 - float(proxy["base_y"])) + 0.05
				assert_bool(near).override_failure_message("%s %d %s" % [model, index, at]).is_true()
	var poplar := 4
	assert_str(String(TreeSpecies.VARIANTS[TreeModels.MODEL_BROADLEAF][poplar]["species"])).is_equal("poplar")
	var from := Vector3(-5.0, 0.6, 0.6)
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, from, Vector3(1.0, 0.0, 0.0), 0)).is_less(5.0)
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, from, Vector3(1.0, 0.0, 0.0), poplar)).is_equal(INF)
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, from, Vector3(1.0, 0.0, 0.0), 99)).is_equal(INF)


func test_an_unknown_model_has_no_mesh() -> void:
	assert_object(TreeModels.mesh_of("oak")).is_null()


## The proxies (T-155 Part C fix 3): in unit model space, the ray along +x from x = -5 meets each model's drawn shape at an analytic t.
func test_a_broadleaf_ray_through_the_empty_lower_corner_of_its_cylinder_misses() -> void:
	# Radius 0.9 m, at 0.1 m of height: inside the crown's cylinder, below the crown's foot at 0.24 m and outside the trunk.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(-5.0, 0.1, 0.9), Vector3(1.0, 0.0, 0.0))).is_equal(INF)


func test_a_broadleaf_ray_through_the_crown_meets_its_ellipsoid_at_the_analytic_distance() -> void:
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(-5.0, 0.62, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal_approx(4.0, 0.0001)


func test_a_ray_at_the_height_of_the_crown_edge_meets_the_crown_at_its_own_section() -> void:
	# At y = 0.9 the crown's section has radius sqrt(1 - ((0.9 - 0.62) / 0.38)^2), about 0.676 m: its own y radius, not 1.0.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(-5.0, 0.9, 0.0), Vector3(1.0, 0.0, 0.0))) \
		.is_equal_approx(5.0 - sqrt(1.0 - pow(0.28 / 0.38, 2.0)), 0.0001)


func test_a_broadleaf_ray_at_the_trunk_meets_the_trunk_wall_below_the_crown() -> void:
	# At y = 0.2 the ray is below the crown's foot; the trunk's wall is at x = -0.08.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(-5.0, 0.2, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal_approx(4.92, 0.0001)


func test_a_conifer_ray_meets_its_cone_side_where_the_side_is_at_its_radius() -> void:
	# At y = 0.6 the cone's radius is (1 - 0.6) / 0.8 = 0.5 m.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(-5.0, 0.6, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal_approx(4.5, 0.0001)


func test_a_ray_near_the_conifer_apex_in_the_corner_of_its_cylinder_misses() -> void:
	# At y = 0.95 the cone's radius is 0.0625 m; the ray is 0.7 m off the axis, inside the cylinder's corner.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(-5.0, 0.95, 0.7), Vector3(1.0, 0.0, 0.0))).is_equal(INF)


func test_a_ray_from_below_a_conifer_meets_its_base_cap_before_its_side() -> void:
	# Upward at x = z = 0.5 from y = -2: the base cap at y = 0.2 at t = 2.2, before the side at about t = 2.43.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(0.5, -2.0, 0.5), Vector3(0.0, 1.0, 0.0))).is_equal_approx(2.2, 0.0001)


func test_a_shrub_ray_meets_its_ellipsoid_at_the_analytic_distance() -> void:
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_SHRUB, Vector3(-5.0, 0.5, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal_approx(4.0, 0.0001)


func test_a_ray_that_starts_inside_a_crown_meets_no_proxy_of_it() -> void:
	# F3: the camera inside the crown does not select that tree.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(0.0, 0.62, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal(INF)
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_SHRUB, Vector3(0.0, 0.5, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal(INF)


func test_a_ray_that_starts_inside_a_cone_meets_no_proxy_of_it() -> void:
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(0.0, 0.5, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal(INF)


func test_the_crown_radius_on_y_is_the_one_the_model_is_drawn_with() -> void:
	# Mutation anchor (T-155 C fix 3): the ellipsoid's y radius 0.38 is the drawn one, so the crown's top at the axis is at y = 1.0.
	assert_float(TreeModels.BROADLEAF_CENTRE.y + TreeModels.BROADLEAF_RADII.y).is_equal_approx(1.0, 0.0001)


func test_a_ray_from_outside_the_crown_through_the_trunk_wall_meets_the_trunk() -> void:
	# The camera at 0.5 unit off the axis, at height 0.17, outside the crown: the trunk's wall at x = 0.08 is met at t = 0.42.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(0.5, 0.17, 0.0), Vector3(-1.0, 0.0, 0.0))).is_equal_approx(0.42, 0.0001)


func test_a_ray_that_starts_inside_the_crown_and_aims_at_the_trunk_meets_no_proxy() -> void:
	# F3: (0.3, 0.3, 0) is inside the crown, and the trunk wall lies 0.22 ahead at that height: the start inside any proxy gives no hit.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(0.3, 0.3, 0.0), Vector3(-1.0, 0.0, 0.0))).is_equal(INF)
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(0.3, 0.3, 0.0), Vector3(-1.0, 0.0, 0.0))).is_equal(INF)


func test_a_ray_that_starts_inside_the_trunk_meets_no_proxy() -> void:
	# (0.02, 0.1, 0) is inside the trunk and outside the crown; the wall ahead at x = 0.08 would be met at t = 0.06.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(0.02, 0.1, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal(INF)
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(0.02, 0.1, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal(INF)


func test_a_broadleaf_ray_that_starts_inside_the_trunk_and_aims_up_meets_no_proxy() -> void:
	# T-155 C fix 5: (0.02, 0.1, 0) is inside the broadleaf trunk, so a ray aimed up from it gives INF (the start-inside rule).
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_BROADLEAF, Vector3(0.02, 0.1, 0.0), Vector3(0.0, 1.0, 0.0))).is_equal(INF)


func test_a_conifer_ray_that_starts_inside_the_trunk_and_aims_up_meets_no_proxy() -> void:
	# T-155 C fix 5: (0.02, 0.1, 0) is inside the conifer trunk too, so a ray aimed up from it gives INF (the start-inside rule).
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(0.02, 0.1, 0.0), Vector3(0.0, 1.0, 0.0))).is_equal(INF)


func test_a_conifer_ray_at_height_0_1_meets_the_trunk_wall() -> void:
	# TM6: below the cone's base at 0.2, a ray at y 0.1 meets only the trunk; its wall at x = -0.08 is met at t = 1.92.
	assert_float(TreeModels.proxy_hit(TreeModels.MODEL_CONIFER, Vector3(-2.0, 0.1, 0.0), Vector3(1.0, 0.0, 0.0))).is_equal_approx(1.92, 0.0001)
