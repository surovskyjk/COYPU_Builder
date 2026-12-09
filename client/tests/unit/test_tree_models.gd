extends GdUnitTestSuite
## TreeModels unit tests (T-155, Part B): the three instance models are built in code, within the triangle budget, one metre tall and
## one metre across the crown, with their faces pointing outward. No backend.

const MODELS: Array[String] = [TreeModels.MODEL_BROADLEAF, TreeModels.MODEL_CONIFER, TreeModels.MODEL_SHRUB]


static func _vertices(model: String) -> PackedVector3Array:
	return TreeModels.mesh_of(model).surface_get_arrays(0)[Mesh.ARRAY_VERTEX]


static func _normals(model: String) -> PackedVector3Array:
	return TreeModels.mesh_of(model).surface_get_arrays(0)[Mesh.ARRAY_NORMAL]


func test_each_model_is_built_in_code_within_the_triangle_budget() -> void:
	for model: String in MODELS:
		assert_object(TreeModels.mesh_of(model)).is_not_null()
		var triangles := _vertices(model).size() / 3
		assert_int(triangles).is_greater(0)
		assert_int(triangles).is_less_equal(TreeModels.MAX_TRIANGLES)


func test_each_model_is_one_metre_tall_and_one_metre_across_its_crown() -> void:
	for model: String in MODELS:
		var low := INF
		var high := -INF
		var across := 0.0
		for vertex: Vector3 in _vertices(model):
			low = minf(low, vertex.y)
			high = maxf(high, vertex.y)
			across = maxf(across, Vector2(vertex.x, vertex.z).length())
		assert_float(low).is_equal_approx(0.0, 0.001)
		assert_float(high).is_equal_approx(1.0, 0.001)
		assert_float(across).is_equal_approx(1.0, 0.001)


func test_every_face_points_outward_away_from_the_model_interior() -> void:
	for model: String in MODELS:
		var vertices := _vertices(model)
		var normals := _normals(model)
		for first in range(0, vertices.size(), 3):
			var centroid := (vertices[first] + vertices[first + 1] + vertices[first + 2]) / 3.0
			assert_float(normals[first].dot(centroid - TreeModels.INTERIOR)).is_greater(0.0)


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
