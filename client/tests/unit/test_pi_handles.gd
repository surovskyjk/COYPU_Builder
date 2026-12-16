extends GdUnitTestSuite
## The PI handles in the 3D view (T-174, contract item 2): one marker per PI, ticks at TS, SC, CS and ST of each curve, and the pick
## within 10 px of the screen. The geometry helpers are pure and tested on their own.


func _session() -> DesignSession:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = {
		"revision": 1, "status": "new", "keep_chainage_default": false,
		"pis": [
			{"e": 0.0, "n": 0.0, "radius": null, "entry": null, "exit": null, "locks": []},
			{"e": 300.0, "n": 0.0, "radius": 400.0, "entry": {"kind": "clothoid", "length": 60.0}, "exit": {"kind": "clothoid", "length": 60.0}, "locks": []},
			{"e": 600.0, "n": 0.0, "radius": null, "entry": null, "exit": null, "locks": []},
		],
		"vpis": [], "cant": [],
		"pi_info": [
			{"index": 0, "station_m": 0.0, "deflection_rad": 0.0, "t1_m": 0.0, "t2_m": 0.0, "ts_m": 0.0, "sc_m": 0.0, "cs_m": 0.0, "st_m": 0.0},
			{"index": 1, "station_m": 300.0, "deflection_rad": 0.5, "t1_m": 150.0, "t2_m": 150.0, "ts_m": 150.0, "sc_m": 210.0, "cs_m": 390.0, "st_m": 450.0},
			{"index": 2, "station_m": 600.0, "deflection_rad": 0.0, "t1_m": 0.0, "t2_m": 0.0, "ts_m": 600.0, "sc_m": 600.0, "cs_m": 600.0, "st_m": 600.0},
		],
		"vpi_info": [], "issues": [],
	}
	envelope.blobs = {"pi_position": PackedVector3Array([Vector3(0, 0, 0), Vector3(300, 0, 0), Vector3(600, 0, 0)])}
	var session := DesignSession.new("d1")
	session.apply(envelope)
	return session


func _table() -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.error = {}
	envelope.result = {"alignment_id": "d1", "row_count": 2, "station_start": 0.0, "station_end": 600.0}
	envelope.blobs = {"station": PackedFloat32Array([0.0, 600.0]), "position": PackedVector3Array([Vector3(0, 0, 0), Vector3(600, 0, 0)])}
	return AlignmentTable.from_envelope(envelope)


func test_the_closest_fraction_of_a_ray_to_a_segment_is_read_from_the_geometry() -> void:
	var fraction := PiHandles.closest_fraction(Vector3(0, 0, 0), Vector3(10, 0, 0), Vector3(5, 5, 0), Vector3(0, -1, 0))
	assert_float(fraction).is_equal_approx(0.5, 1e-9)
	var clamped := PiHandles.closest_fraction(Vector3(0, 0, 0), Vector3(10, 0, 0), Vector3(-5, 5, 0), Vector3(0, -1, 0))
	assert_float(clamped).is_equal(0.0)


func test_the_distance_from_a_point_to_a_screen_segment_is_the_perpendicular_or_the_end() -> void:
	assert_float(PiHandles.distance_to_segment(Vector2(5, 3), Vector2(0, 0), Vector2(10, 0))).is_equal_approx(3.0, 1e-9)
	assert_float(PiHandles.distance_to_segment(Vector2(13, 4), Vector2(0, 0), Vector2(10, 0))).is_equal_approx(5.0, 1e-9)


func test_one_marker_per_pi_and_four_ticks_per_curve() -> void:
	var handles := PiHandles.new()
	add_child(handles)
	auto_free(handles)
	handles.rebuild(_session(), _table())
	assert_int(handles.marker_count()).is_equal(3)
	assert_int(handles.tick_count()).is_equal(4)


func test_the_tangent_polygon_is_drawn_as_dashes_between_the_pis() -> void:
	var handles := PiHandles.new()
	add_child(handles)
	auto_free(handles)
	handles.rebuild(_session(), _table())
	assert_int(handles.tangent_vertex_count()).is_equal(2 * PiHandles.DASHES_PER_SEGMENT * 2)


func test_a_pick_within_ten_pixels_finds_the_nearest_handle_and_a_miss_finds_none() -> void:
	var viewport := SubViewport.new()
	viewport.size = Vector2i(800, 600)
	viewport.disable_3d = false
	add_child(viewport)
	auto_free(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	camera.position = Vector3(300.0, 0.0, 400.0)
	camera.current = true
	var handles := PiHandles.new()
	viewport.add_child(handles)
	handles.set_camera_source(Callable(self, "_camera_of").bind(camera))
	handles.rebuild(_session(), _table())
	await get_tree().process_frame
	camera.look_at(Vector3(300.0, 0.0, 0.0))
	await get_tree().process_frame
	var on_second := handles.screen_position(1)
	assert_int(handles.pick(on_second + Vector2(4.0, 0.0))).is_equal(1)
	assert_int(handles.pick(on_second + Vector2(40.0, 0.0))).is_equal(-1)


func _camera_of(camera: Camera3D) -> Camera3D:
	return camera


## A viewport of `size` with a camera at `at` looking at `target`, and handles drawn for the test session, picked with that camera.
func _view(size: Vector2i, at: Vector3, target: Vector3) -> Array:
	var viewport := SubViewport.new()
	viewport.size = size
	viewport.disable_3d = false
	add_child(viewport)
	auto_free(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	camera.position = at
	camera.current = true
	camera.look_at(target)
	var handles := PiHandles.new()
	viewport.add_child(handles)
	handles.set_camera_source(Callable(self, "_camera_of").bind(camera))
	handles.rebuild(_session(), _table())
	return [viewport, camera, handles]


## T-174 round 3: a PI behind the camera has a mirror-image projection somewhere on the screen. It is never picked there and is not in
## view; before this, the capture's press landed on such a mirror image and the drag moved the PI by hundreds of kilometres.
func test_a_handle_behind_the_camera_is_not_picked_and_not_in_view() -> void:
	var parts := _view(Vector2i(800, 600), Vector3(300.0, 2.0, 400.0), Vector3(300.0, 2.0, 800.0))
	var camera: Camera3D = parts[1]
	var handles: PiHandles = parts[2]
	await get_tree().process_frame
	assert_bool(camera.is_position_behind(Vector3(300.0, 0.0, 0.0))).is_true()
	var mirror := handles.screen_position(1)
	assert_bool(Rect2(Vector2.ZERO, Vector2(800, 600)).has_point(mirror)).append_failure_message(
		"the test needs the mirror image on the screen").is_true()
	assert_int(handles.pick(mirror)).append_failure_message("a handle behind the camera was picked").is_equal(-1)
	assert_int(handles.pick_segment(mirror)).is_equal(-1)
	assert_bool(handles.in_view(1)).is_false()
	camera.look_at(Vector3(300.0, 0.0, 0.0))
	assert_bool(handles.in_view(1)).is_true()
	assert_int(handles.pick(handles.screen_position(1))).is_equal(1)


## T-174 round 3: the pointer's ray meets the PI's plane in front of the camera and within its far plane, or not at all. A ray above
## the horizon would otherwise meet the plane behind the camera, and a grazing ray tens or hundreds of kilometres away.
func test_the_plane_point_is_in_front_of_the_camera_and_within_its_far_plane() -> void:
	var parts := _view(Vector2i(800, 600), Vector3(300.0, 10.0, 400.0), Vector3(300.0, 10.0, 0.0))
	var camera: Camera3D = parts[1]
	var handles: PiHandles = parts[2]
	camera.far = 5000.0
	await get_tree().process_frame
	var below: Variant = handles.plane_point(Vector2(400.0, 500.0), 0.0)
	assert_bool(below != null).append_failure_message("a ray below the horizon found no point").is_true()
	assert_float((below as Vector3).y).is_equal_approx(0.0, 1e-3)
	assert_bool((below as Vector3).z < 400.0).append_failure_message("the point is not in front of the camera").is_true()
	assert_object(handles.plane_point(Vector2(400.0, 100.0), 0.0)).append_failure_message(
		"a ray above the horizon met the plane behind the camera").is_null()
	# 0.6 px below the horizon of a 600 px view of 75 degrees the ray falls 1.5 mrad, and meets the plane 6.5 km away: beyond 5 km.
	assert_object(handles.plane_point(Vector2(400.0, 300.6), 0.0)).append_failure_message(
		"a grazing ray met the plane beyond the far plane").is_null()


## T-174 round 3: after a preset change (another viewport size) and a camera change, the handles are projected, picked and sized with the
## camera and the size in force now: nothing is kept from before.
func test_the_handles_follow_the_active_camera_and_the_view_size_after_a_preset_change() -> void:
	var parts := _view(Vector2i(1000, 601), Vector3(300.0, 300.0, 300.0), Vector3(300.0, 0.0, 0.0))
	var viewport: SubViewport = parts[0]
	var first: Camera3D = parts[1]
	var handles: PiHandles = parts[2]
	await get_tree().process_frame
	var before := handles.screen_position(1)
	var second := Camera3D.new()
	viewport.add_child(second)
	auto_free(second)
	second.position = Vector3(500.0, 200.0, 200.0)
	second.look_at(Vector3(300.0, 0.0, 0.0))
	second.current = true
	handles.set_camera_source(Callable(self, "_camera_of").bind(second))
	viewport.size = Vector2i(1600, 900)
	await get_tree().process_frame
	var after := handles.screen_position(1)
	var expected := second.unproject_position(Vector3(300.0, 0.0, 0.0))
	assert_vector(after).is_equal_approx(expected, Vector2(1e-3, 1e-3))
	assert_bool(after.distance_to(before) > 50.0).append_failure_message("the test's cameras project the PI alike").is_true()
	assert_bool(handles.in_view(1)).is_true()
	assert_int(handles.pick(after + Vector2(3.0, -3.0))).is_equal(1)
	assert_int(handles.pick(before)).append_failure_message("the old projection is still picked").is_equal(-1)
	var marker := handles.get_node("PI1") as Node3D
	var expected_size := PiHandles.INNER_MARKER_PX * handles.metres_per_pixel(second, marker.global_position)
	assert_float(marker.scale.x).is_equal_approx(expected_size, expected_size * 1e-4)
	assert_bool(first.current).is_false()


func test_the_plane_point_after_a_shift_is_the_base_point_that_was_aimed_at() -> void:
	# The handles' plane is in render space at a render height: the hit converted with the origin is the base point aimed at (T-233).
	Origin.shift_to(400.0, 300.0, 0.0)
	var base_target := PackedFloat64Array([300.0, 10.0, 0.0])
	var target := Origin.local_of(base_target)
	var parts := _view(Vector2i(800, 600), target + Vector3(0.0, 50.0, 400.0), target)
	var camera: Camera3D = parts[1]
	var handles: PiHandles = parts[2]
	camera.far = 5000.0
	await get_tree().process_frame
	var hit: Variant = handles.plane_point_64(camera.unproject_position(target), target.y)
	assert_object(hit).is_not_null()
	if hit == null:
		Origin.shift_to(0.0, 0.0, 0.0)
		return
	var base := Origin.render_to_base64(hit as PackedFloat64Array)
	for axis in 3:
		assert_float(base[axis]).is_equal_approx(base_target[axis], 0.001)
	Origin.shift_to(0.0, 0.0, 0.0)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
