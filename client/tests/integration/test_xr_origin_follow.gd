extends GdUnitTestSuite
## T-237, acceptance 5, live: the XR rig rides 3 km along the Kralupy line in steps, with `Origin.auto_shift` on and the head tracked by
## [MockXRInterface]. The rig calls `Origin.follow` from the head after its own update, as it does in VR. At every step the head stays
## within 1024 m of the render origin; the origin shifts at least twice; and at every shift every placed node of the scene (the track,
## its sleepers, the terrain and context tiles, and the rig itself) keeps its position relative to the head within 1 mm, which is
## T-233's check with the headset's camera as the viewer.

const _COYPU := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _TERRAIN_SUITE := preload("res://tests/integration/test_terrain_field.gd")
const _TERRAIN_BOX := [-747650.0, -1026200.0, -744850.0, -1023800.0]
const _FILE_TERRAIN := "user://coypu_xr_follow_terrain.xml"
const _FILE_BUILDINGS := "user://coypu_xr_follow_buildings.geojson"
const _READY_TIMEOUT_SEC := 60.0
const _LOAD_TIMEOUT_SEC := 120.0
const _POLL_STEP_SEC := 0.05
const _SEARCH_FROM_M := 12000.0
const _SEARCH_TO_M := 17800.0
const _SEARCH_STEP_M := 100.0
const _MARGIN_M := 400.0
const _BUILDING_HALF_M := 20.0
const _RIDE_M := 3000.0
const _STEP_M := 20.0
const _DT := 1.0 / 90.0
const _MIN_SHIFTS := 2
const _TOLERANCE_M := 0.001
## The head of a standing viewer, off the origin's axis, as the mock tracks it.
const _HEAD := Vector3(0.2, 1.65, -0.1)

var _world: Node3D
var _mock: MockXRInterface


func before() -> void:
	Backend.start()
	await _await_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.bind_world(null)
	if is_instance_valid(_world):
		_world.free()
	MockXRInterface.unregister()
	Origin.clear_base_point()
	# The suite's project, its sources and the data sources its fields credited would otherwise reach the suites after it.
	Session._drop_project_caches()
	Backend.shutdown()
	for path in [_FILE_TERRAIN, _FILE_BUILDINGS]:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func after_test() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)


func test_the_head_drives_the_follow_and_every_node_keeps_its_place_relative_to_it() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var scene := await _load_scene()
	if scene.is_empty():
		return
	var table: AlignmentTable = scene["table"]
	var rig: XrRig = scene["rig"]
	var head := rig.camera()
	var nodes := _placed_under(_world, [])
	assert_bool(nodes.has(rig)).is_true()
	assert_int(nodes.size()).append_failure_message("no placed node to follow").is_greater(1)

	var start := _station_inside_box(table)
	rig.place_at(table.position64_at(start), 0.0)
	var shifts := 0
	var largest_drift := 0.0
	var farthest := 0.0
	Origin.auto_shift = true
	for step in range(int(_RIDE_M / _STEP_M) + 1):
		var station := start + float(step) * _STEP_M
		var ahead := table.position64_at(station + 1.0)
		var anchor := table.position64_at(station)
		rig.move_to(anchor)
		rig.basis = Basis(Vector3.UP, atan2(-(ahead[0] - anchor[0]), -(ahead[2] - anchor[2])))
		var before := _relative_to(nodes, head)
		var origin_before := Origin.render_origin()
		rig.advance(_DT)
		farthest = maxf(farthest, head.global_position.length())
		assert_float(head.global_position.length()).append_failure_message(
			"the head is %.1f m from the render origin at %.0f m" % [head.global_position.length(), station]
		).is_less_equal(Origin.SHIFT_DISTANCE_M)
		if Origin.render_origin() == origin_before:
			continue
		shifts += 1
		var after := _relative_to(nodes, head)
		for index in nodes.size():
			var drift := (after[index] as Vector3).distance_to(before[index] as Vector3)
			largest_drift = maxf(largest_drift, drift)
			assert_float(drift).append_failure_message(
				"node %d moved %.6f m relative to the head at shift %d" % [index, drift, shifts]
			).is_less(_TOLERANCE_M)
	assert_int(shifts).append_failure_message("the ride shifted the origin %d times" % shifts).is_greater_equal(_MIN_SHIFTS)
	print("xr follow: %d shifts over %.0f m, %d nodes, largest drift %.6f m, farthest head %.1f m" % [
		shifts, _RIDE_M, nodes.size(), largest_drift, farthest])


## The scene: the synthetic terrain and a building, the Kralupy track, and the XR rig with the mock's head, with the terrain and context
## tiles attached near the rig. Empty when a step failed.
func _load_scene() -> Dictionary:
	Origin.shift_to(0.0, 0.0, 0.0)
	if is_instance_valid(_world):
		_world.free()
	_world = Node3D.new()
	get_tree().root.add_child(_world)
	Origin.bind_world(_world)
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	var imported := await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(_COYPU))
	assert_bool(imported).append_failure_message("Session.import_coypu failed").is_true()
	if not imported:
		return {}
	var alignment_id: String = Session.alignments()[0]["alignment_id"]
	var table := await Session.fetch_alignment_table(alignment_id)
	assert_that(table).is_not_null()
	if table == null:
		return {}
	var info := await Backend.request("project.get", {})
	var base: Dictionary = info.result.get("base_point", {}) if info.result.get("base_point") != null else {}
	assert_bool(base.is_empty()).append_failure_message("the imported project has no base point").is_false()
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))

	_write(_FILE_TERRAIN, _TERRAIN_SUITE._surface_landxml(_TERRAIN_BOX, 0.0))
	var terrain := await Backend.request("import.run", {
		"path": ProjectSettings.globalize_path(_FILE_TERRAIN), "kind": "terrain",
		"settings": {"horizontal_crs": "EPSG:5514"}, "name": "Synthetic",
	})
	assert_str(terrain.type).is_equal("res")
	var start := _station_inside_box(table)
	var en := _en_of(table.position64_at(start))
	_write(_FILE_BUILDINGS, _building_collection(en))
	var buildings := await Backend.request("import.run", {
		"path": ProjectSettings.globalize_path(_FILE_BUILDINGS), "kind": "buildings",
		"settings": {"horizontal_crs": "EPSG:5514"}, "name": "Buildings",
	})
	assert_str(buildings.type).is_equal("res")

	var corridor := TrackCorridor.new()
	_world.add_child(corridor)
	await corridor.build(alignment_id, table)
	assert_int(corridor.chunk_count()).is_greater(0)

	_mock = MockXRInterface.register(true)
	_mock.set_head(Transform3D(Basis(Vector3.UP, 0.2), _HEAD))
	var rig := XrRig.new()
	_world.add_child(rig)
	rig.place_at(table.position64_at(start), 0.0)
	_mock.set_head(Transform3D(Basis(Vector3.UP, 0.2), _HEAD))
	assert_vector(rig.camera().position).is_equal_approx(_HEAD, Vector3.ONE * 1e-5)
	var field := TerrainField.new()
	_world.add_child(field)
	field.set_camera(rig.camera())
	field.relist()
	var context := ContextField.new()
	_world.add_child(context)
	context.set_camera(rig.camera())
	context.relist()
	var attached := await _await_until(
		func() -> bool: return field.attached_count() > 0 and context.attached_count() > 0, _LOAD_TIMEOUT_SEC
	)
	assert_bool(attached).append_failure_message("no terrain or context tile attached near the head").is_true()
	return {"table": table, "rig": rig}


func _relative_to(nodes: Array, head: Node3D) -> Array:
	var out: Array = []
	for node: Node3D in nodes:
		out.append(node.global_position - head.global_position)
	return out


func _station_inside_box(table: AlignmentTable) -> float:
	var base := Origin.base_point()
	var station := _SEARCH_FROM_M
	while station <= _SEARCH_TO_M:
		var point := table.sample(station).position
		var east := base.x + point.x
		var north := base.y - point.z
		if east > _TERRAIN_BOX[0] + _MARGIN_M and east < _TERRAIN_BOX[2] - _MARGIN_M \
				and north > _TERRAIN_BOX[1] + _MARGIN_M and north < _TERRAIN_BOX[3] - _MARGIN_M:
			return station
		station += _SEARCH_STEP_M
	fail("no station of the search range lies in the synthetic terrain")
	return _SEARCH_FROM_M


func _en_of(anchor: PackedFloat64Array) -> Vector2:
	var base := Origin.base_point()
	return Vector2(base.x + anchor[0], base.y - anchor[2])


func _building_collection(en: Vector2) -> String:
	var half := _BUILDING_HALF_M
	var ring := [
		[en.x - half, en.y - half], [en.x + half, en.y - half], [en.x + half, en.y + half],
		[en.x - half, en.y + half], [en.x - half, en.y - half],
	]
	return JSON.stringify({"type": "FeatureCollection", "features": [{
		"type": "Feature", "id": "xr-follow-building", "geometry": {"type": "Polygon", "coordinates": [ring]},
		"properties": {"name": "xr-follow-building"},
	}]})


func _write(path: String, text: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(text)
	file.close()


func _placed_under(node: Node, found: Array) -> Array:
	for child: Node in node.get_children():
		if child is Node3D and Origin.is_placed(child as Node3D):
			found.append(child)
		_placed_under(child, found)
	return found


func _await_until(predicate: Callable, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while not predicate.call() and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return predicate.call()
