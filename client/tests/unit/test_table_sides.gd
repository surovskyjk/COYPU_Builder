extends GdUnitTestSuite
## The closed sides of the model on VR's table (T-340): the ground's heights as drawn, the outline of the cut and the wall under it.


static func _flat(height: float) -> PackedFloat32Array:
	return PackedFloat32Array([height, height, height, height])


## A tile is drawn as two triangles a cell with the diagonal from its south-west to its north-east corner, and its height is read on them.
func test_a_tiles_height_lies_on_its_triangles() -> void:
	var heights := PackedFloat32Array([0.0, 0.0, 0.0, 8.0])  # only the north-east corner is raised
	assert_float(XrTableGround.tile_height(heights, 1.0, 1.0)).is_equal_approx(8.0, 1e-5)
	assert_float(XrTableGround.tile_height(heights, 0.5, 0.5)).is_equal_approx(4.0, 1e-5)
	assert_float(XrTableGround.tile_height(heights, 1.0, 0.5)).is_equal_approx(4.0, 1e-5)
	assert_float(XrTableGround.tile_height(heights, 0.5, 0.0)).is_equal_approx(0.0, 1e-5)
	var corner := PackedFloat32Array([0.0, 8.0, 0.0, 0.0])  # the south-east: the diagonal stays at 0
	assert_float(XrTableGround.tile_height(corner, 0.5, 0.5)).is_equal_approx(0.0, 1e-5)


## 14 km from the base point: the tile's anchor is its south-west corner, north is -Z, and the earthworks above the ground win.
func test_the_ground_is_read_where_it_lies() -> void:
	var ground := XrTableGround.new()
	ground.add_tile(PackedFloat64Array([14000.0, 200.0, -9000.0]), 100.0, _flat(3.0))
	assert_float(ground.heights_at(14050.0, -9050.0).x).is_equal_approx(203.0, 1e-4)
	assert_bool(is_nan(ground.heights_at(14050.0, -8990.0).x)).is_true()
	assert_bool(is_nan(ground.heights_at(13999.0, -9050.0).x)).is_true()
	var bank := PackedVector3Array([Vector3(0, 0, 0), Vector3(10, 0, 0), Vector3(0, 0, 10)])
	ground.add_mesh(PackedFloat64Array([14040.0, 206.0, -9060.0]), 1, [[bank, PackedInt32Array([0, 1, 2])]])
	ground.add_mesh(PackedFloat64Array([14040.0, 207.0, -9060.0]), 2, [[bank, PackedInt32Array()]], true)
	assert_float(ground.heights_at(14042.0, -9058.0).x).is_equal_approx(206.0, 1e-4)
	assert_float(ground.heights_at(14042.0, -9058.0).y).is_equal_approx(207.0, 1e-4)
	assert_float(ground.heights_at(14049.0, -9051.0).x).is_equal_approx(203.0, 1e-4)
	assert_bool(is_nan(ground.heights_at(14049.0, -9051.0).y)).is_true()


func test_the_outline_is_the_table_or_the_circle_or_what_both_leave() -> void:
	var half := Vector2(0.6, 0.4)
	for at in XrTableSides.outline(half, 5.0):
		assert_float(maxf(absf(at.x) / 0.6, absf(at.y) / 0.4)).is_equal_approx(1.0, 1e-5)
	for at in XrTableSides.outline(Vector2.ONE * XrTableCutShaders.NO_EDGE_M, 2.0):
		assert_float(at.length()).is_equal_approx(2.0, 1e-4)
	var longest := 0.0
	for at in XrTableSides.outline(half, 0.5):
		assert_bool(absf(at.x) <= 0.5 + 1e-5 and absf(at.y) <= 0.4 + 1e-5 and at.length() <= 0.5 + 1e-5).is_true()
		longest = maxf(longest, at.length())
	assert_float(longest).is_equal_approx(0.5, 1e-5)


## The wall of a flat tile at 1:100: it stands on the cut, faces outwards, and goes from the ground to under it.
func test_the_wall_stands_on_the_edge_and_faces_out() -> void:
	var ground := XrTableGround.new()
	ground.add_tile(PackedFloat64Array([-500.0, 100.0, 500.0]), 1000.0, _flat(2.0))
	var job := {
		"focus": PackedFloat64Array([0.0, 100.0, 0.0]), "top": PackedFloat64Array([1.0, 0.9, 2.0]), "yaw": 0.4, "denominator": 100.0,
		"basis": Basis(), "half": Vector2(0.6, 0.4), "radius": 9.0, "ground": ground,
	}
	XrTableSides.build(job)
	var arrays: Array = job["arrays"]
	var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var indices: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
	assert_int(vertices.size()).is_greater(500)
	for index in vertices.size():
		var off := vertices[index] - Vector3(1.0, 0.0, 2.0)
		assert_float(maxf(absf(off.x) / 0.6, absf(off.z) / 0.4)).is_equal_approx(1.0, 1e-4)
		assert_float(normals[index].dot(Vector3(off.x, 0.0, off.z))).is_greater(0.0)
		assert_bool(is_equal_approx(off.y, 0.92) or is_equal_approx(off.y, 0.9 - XrTableSides.UNDER_M)).is_true()
	for index in range(0, indices.size(), 3):
		var a := vertices[indices[index]]
		var front := (vertices[indices[index + 2]] - a).cross(vertices[indices[index + 1]] - a)  # clockwise from the front, as the engine draws
		assert_float(front.dot(normals[indices[index]])).is_greater(0.0)


## Where there is no ground there is no wall, and the bed's stone stands on the ground.
func test_gaps_stay_open_and_the_bed_is_of_stone() -> void:
	var ground := XrTableGround.new()
	ground.add_tile(PackedFloat64Array([0.0, 100.0, 500.0]), 1000.0, _flat(0.0))  # nothing west of the focus
	var bed := PackedVector3Array([Vector3(40, 1, -10), Vector3(80, 1, -10), Vector3(80, 1, 10), Vector3(40, 1, -10), Vector3(80, 1, 10), Vector3(40, 1, 10)])
	ground.add_mesh(PackedFloat64Array([0.0, 100.0, 0.0]), 7, [[bed, PackedInt32Array()]], true)
	var job := {
		"focus": PackedFloat64Array([0.0, 100.0, 0.0]), "top": PackedFloat64Array([0.0, 0.9, 0.0]), "yaw": 0.0, "denominator": 100.0,
		"basis": Basis(), "half": Vector2(0.6, 0.4), "radius": 9.0, "ground": ground,
	}
	XrTableSides.build(job)
	var arrays: Array = job["arrays"]
	var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var kinds: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV2]
	var stone := 0
	for index in vertices.size():
		assert_float(vertices[index].x).is_greater(-1.0e-4)
		if kinds[index].x == 1.0:
			stone += 1
			assert_float(vertices[index].x).is_equal_approx(0.6, 1e-4)
			assert_float(absf(vertices[index].z)).is_less(0.1001)
			assert_float(vertices[index].y).is_between(0.9 - 1e-4, 0.91 + 1e-4)
	assert_int(stone).is_greater(40)
