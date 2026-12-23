extends GdUnitTestSuite
## The radial menu's pick of a track (T-274): the station and the side the ray points at, close by and from afar, in perspective and in
## plan, with the render origin moved kilometres away, and the station of a place beside a track.

const START := Vector3(7000.0, 10.0, -3000.0)

var _viewport: SubViewport
var _camera: Camera3D


func before_test() -> void:
	_viewport = auto_free(SubViewport.new())
	_viewport.size = Vector2i(800, 600)
	add_child(_viewport)
	_camera = Camera3D.new()
	_camera.far = 20000.0
	_viewport.add_child(_camera)


func after_test() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


## A straight track of 401 rows a metre apart to the east from [constant START], its stations from 1000 m.
static func _table() -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	for i in 401:
		stations.append(1000.0 + float(i))
		positions.append(START + Vector3(float(i), 0.0, 0.0))
	var envelope := ChecksFakes.envelope("res", {"alignment_id": "a", "row_count": 401, "station_start": 1000.0, "station_end": 1400.0})
	envelope.blobs = {"station": stations, "position": positions}
	return AlignmentTable.from_envelope(envelope)


static func _base(along: float, up: float, south: float) -> PackedFloat64Array:
	return PackedFloat64Array([START.x + along, START.y + up, START.z + south])


## What the ray from the eye to `target` (both base-relative) finds, through the camera, under the render origin in effect.
func _pick(eye: PackedFloat64Array, target: PackedFloat64Array) -> Dictionary:
	_camera.look_at_from_position(Origin.local_of(eye), Origin.local_of(target))
	var screen := Vector2(_viewport.size) * 0.5
	var per_px := func(t: float) -> float: return RadialMenuWiring.metres_per_pixel(_camera, t)
	return RadialPick.on_track(_table(), Origin.render_to_base(_camera.project_ray_origin(screen)), _camera.project_ray_normal(screen), per_px)


func test_a_ray_on_the_track_gives_its_station_and_its_side_with_the_origin_moved() -> void:
	for shift: Vector3 in [Vector3.ZERO, Vector3(6000.0, 0.0, -4000.0)]:
		Origin.shift_to(shift.x, shift.y, shift.z)
		var hit := _pick(_base(180.0, 30.0, 40.0), _base(200.0, 0.0, -1.5))
		assert_float(float(hit.get("station", NAN))).append_failure_message("shift %s" % shift).is_equal_approx(1200.0, 0.02)
		assert_float(hit["offset"]).is_equal_approx(1.5, 0.02)
		assert_float(hit["position"][0]).is_equal_approx(START.x + 200.0, 0.02)


func test_a_ray_beside_the_track_finds_nothing_close_by() -> void:
	assert_dict(_pick(_base(180.0, 30.0, 40.0), _base(200.0, 0.0, 5.0))).is_empty()


func test_a_far_track_is_hit_within_a_few_pixels() -> void:
	var hit := _pick(_base(200.0, 900.0, 1500.0), _base(200.0, 0.0, 6.0))
	assert_float(float(hit.get("station", NAN))).is_equal_approx(1200.0, 1.0)
	assert_dict(_pick(_base(200.0, 900.0, 1500.0), _base(200.0, 0.0, 120.0))).is_empty()


func test_the_plan_cameras_pixels_are_the_same_at_every_depth() -> void:
	_camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	_camera.size = 1200.0
	assert_float(RadialMenuWiring.metres_per_pixel(_camera, 10.0)).is_equal_approx(2.0, 1e-6)
	assert_float(RadialMenuWiring.metres_per_pixel(_camera, 5000.0)).is_equal_approx(2.0, 1e-6)


func test_a_place_beside_the_track_has_its_station_and_offset_and_one_past_the_end_has_none() -> void:
	var left := RadialPick.beside_track(_table(), _base(120.25, 3.0, -8.0))
	assert_float(left["station"]).is_equal_approx(1120.25, 1e-3)
	assert_float(left["offset"]).is_equal_approx(8.0, 1e-3)
	assert_float(RadialPick.beside_track(_table(), _base(120.25, 3.0, 8.0))["offset"]).is_equal_approx(-8.0, 1e-3)
	assert_dict(RadialPick.beside_track(_table(), _base(-30.0, 0.0, 2.0))).is_empty()
	assert_dict(RadialPick.beside_track(_table(), _base(450.0, 0.0, 2.0))).is_empty()


func test_a_mesh_is_hit_by_its_triangles_not_by_its_bounds_with_the_origin_moved() -> void:
	Origin.shift_to(6000.0, 0.0, -4000.0)
	var node := MeshInstance3D.new()
	var mesh := CylinderMesh.new()  # its corners in plan are empty
	mesh.top_radius = 5.0
	mesh.bottom_radius = 5.0
	mesh.height = 2.0
	node.mesh = mesh
	add_child(node)
	auto_free(node)
	Origin.place(node, _base(0.0, 0.0, 0.0))
	var over := func(x: float, z: float) -> Vector3: return Origin.local_of(_base(x, 50.0, z))
	assert_float(RadialPick.node_hit_t(node, over.call(0.0, 0.0), Vector3.DOWN)).is_equal_approx(49.0, 0.01)
	assert_bool(is_inf(RadialPick.node_hit_t(node, over.call(4.8, 4.8), Vector3.DOWN))).is_true()


func test_a_place_on_a_track_reads_as_its_chainage_and_side() -> void:
	assert_str(RadialMenuWiring.place_text(12345.0, 0.2)).is_equal("km 12.345")
	assert_str(RadialMenuWiring.place_text(12345.0, 2.14)).is_equal("km 12.345\n2.1 m left")
	assert_str(RadialMenuWiring.place_text(12345.0, -2.14)).is_equal("km 12.345\n2.1 m right")
