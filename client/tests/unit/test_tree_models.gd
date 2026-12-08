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
