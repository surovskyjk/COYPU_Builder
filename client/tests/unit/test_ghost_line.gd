extends GdUnitTestSuite
## The ghost polyline (T-174, contract item 3): one mesh, reset in place for each preview; the warning colour for a refused edit.


func _ghost() -> GhostLine:
	var ghost := GhostLine.new()
	add_child(ghost)
	auto_free(ghost)
	return ghost


func _points(count: int) -> PackedVector3Array:
	var points := PackedVector3Array()
	for i in count:
		points.append(Vector3(float(i), 0.0, 0.0))
	return points


func test_a_polyline_is_drawn_with_one_vertex_per_point() -> void:
	var ghost := _ghost()
	ghost.show_polyline(_points(5), false)
	assert_int(ghost.vertex_count()).is_equal(5)
	assert_bool(ghost.visible).is_true()
	assert_bool(ghost.is_warning()).is_false()


func test_the_ghost_keeps_one_mesh_and_resets_it_for_each_preview() -> void:
	var ghost := _ghost()
	ghost.show_polyline(_points(40), false)
	var first_mesh := ghost.mesh
	ghost.show_polyline(_points(3), false)
	assert_object(ghost.mesh).is_same(first_mesh)
	assert_int(ghost.vertex_count()).is_equal(3)


func test_a_warning_ghost_takes_the_warning_colour_and_a_normal_one_the_ghost_colour() -> void:
	var ghost := _ghost()
	ghost.show_polyline(_points(4), true)
	assert_bool(ghost.is_warning()).is_true()
	assert_bool(ghost.colour().is_equal_approx(GhostLine.WARNING_COLOUR)).is_true()
	ghost.show_polyline(_points(4), false)
	assert_bool(ghost.colour().is_equal_approx(GhostLine.GHOST_COLOUR)).is_true()


func test_fewer_than_two_points_hide_the_ghost() -> void:
	var ghost := _ghost()
	ghost.show_polyline(_points(1), false)
	assert_bool(ghost.visible).is_false()
	assert_int(ghost.vertex_count()).is_equal(1)


func test_hide_removes_the_polyline() -> void:
	var ghost := _ghost()
	ghost.show_polyline(_points(6), false)
	ghost.hide_ghost()
	assert_bool(ghost.visible).is_false()
	assert_int(ghost.vertex_count()).is_equal(0)
