extends GdUnitTestSuite
## T-233, criterion 4, live (Part B): the Kralupy track with a synthetic terrain and buildings is loaded, the camera is swept 6 km along
## the line with `Origin.auto_shift` on, and `Origin.follow` runs once per step, as the camera manager does. At every shift, every placed
## node keeps its camera-relative position within 1 mm, at least five shifts happen, and a rogue node placed by setting its `position`
## directly, without `Origin`, drifts past that bound, so the check is sensitive.
##
## Scope: the terrain, context, track and sleeper nodes that this scene loads. The structure, junction, swept, trainset and overlay nodes
## are not part of this scene (see the report of T-233); their placement is covered by the unit tests of each feature.

const _COYPU := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _TERRAIN_SUITE := preload("res://tests/integration/test_terrain_field.gd")
const _TERRAIN_BOX := [-747650.0, -1026200.0, -744850.0, -1023800.0]
const _FILE_TERRAIN := "user://coypu_follow_kralupy_terrain.xml"
const _FILE_BUILDINGS := "user://coypu_follow_kralupy_buildings.geojson"
const _READY_TIMEOUT_SEC := 60.0
const _LOAD_TIMEOUT_SEC := 120.0
const _POLL_STEP_SEC := 0.05
const _SEARCH_FROM_M := 12000.0
const _SEARCH_TO_M := 17800.0
const _SEARCH_STEP_M := 100.0
const _MARGIN_M := 400.0
const _BUILDING_HALF_M := 20.0
const _CAMERA_HEIGHT_M := 150.0
const _SWEEP_M := 6000.0
const _SWEEP_STEP_M := 25.0
const _MIN_SHIFTS := 5
const _TOLERANCE_M := 0.001

var _world: Node3D


func before() -> void:
	Backend.start()
	await _await_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Origin.auto_shift = false
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.bind_world(null)
	if is_instance_valid(_world):
		_world.free()
	Origin.clear_base_point()
	Backend.shutdown()
	for path in [_FILE_TERRAIN, _FILE_BUILDINGS]:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func test_every_placed_node_keeps_its_camera_relative_position_across_a_swept_follow() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var scene := await _load_scene()
	if scene.is_empty():
		return
	var table: AlignmentTable = scene["table"]
	var camera: Camera3D = scene["camera"]
	var nodes: Array = scene["nodes"]
	assert_int(nodes.size()).append_failure_message("no placed node to follow").is_greater(0)

	var start_station := _station_inside_box(table)
	var start_anchor := table.position64_at(start_station)
	var up := Vector3.UP * _CAMERA_HEIGHT_M
	var shifts := 0
	var largest_drift := 0.0
	Origin.auto_shift = true
	var steps := int(_SWEEP_M / _SWEEP_STEP_M)
	for step in range(steps + 1):
		var station := start_station + float(step) * _SWEEP_STEP_M
		var anchor := table.position64_at(station)
		var eye := Origin.offset64(anchor, up)
		camera.position = Origin.local_of(eye)
		var before := _relative_to(nodes, camera)
		if not Origin.follow(camera.global_position):
			continue
		shifts += 1
		camera.position = Origin.local_of(eye)
		var after := _relative_to(nodes, camera)
		for index in nodes.size():
			var drift := (after[index] as Vector3).distance_to(before[index] as Vector3)
			largest_drift = maxf(largest_drift, drift)
			assert_float(drift).append_failure_message(
				"node %d moved %.6f m relative to the camera at shift %d" % [index, drift, shifts]
			).is_less(_TOLERANCE_M)
	assert_int(shifts).append_failure_message("the sweep shifted the origin %d times" % shifts).is_greater_equal(_MIN_SHIFTS)
	print("live follow: %d shifts over %.0f m, %d nodes, largest drift %.6f m" % [shifts, _SWEEP_M, nodes.size(), largest_drift])


func test_a_node_placed_by_setting_its_position_drifts_past_the_bound() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var scene := await _load_scene()
	if scene.is_empty():
		return
	var table: AlignmentTable = scene["table"]
	var camera: Camera3D = scene["camera"]
	var camera_point := table.position64_at(_station_inside_box(table))
	var rogue := MeshInstance3D.new()
	rogue.mesh = BoxMesh.new()
	_world.add_child(rogue)
	rogue.position = Origin.local_of(camera_point)
	var eye := Origin.offset64(camera_point, Vector3.UP * _CAMERA_HEIGHT_M)
	camera.position = Origin.local_of(eye)
	var before := rogue.global_position - camera.global_position
	Origin.shift_to(camera_point[0], camera_point[1], camera_point[2])
	camera.position = Origin.local_of(eye)
	var after := rogue.global_position - camera.global_position
	var drift := after.distance_to(before)
	assert_float(drift).append_failure_message(
		"a node set by `position` alone should drift with the origin, by %.6f m here" % drift).is_greater(_TOLERANCE_M)
	rogue.queue_free()


## The scene of the follow: the synthetic terrain and buildings and the Kralupy track, with the terrain and context tiles attached
## near the camera. Empty when a step failed.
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
	# The import does not move Origin's base point: it is set from the project here, as the other live tests set it.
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

	var camera_station := _station_inside_box(table)
	var camera_point := table.position64_at(camera_station)
	var en := _en_of(camera_point)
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

	var camera := Camera3D.new()
	_world.add_child(camera)
	camera.position = Origin.local_of(Origin.offset64(camera_point, Vector3.UP * _CAMERA_HEIGHT_M))
	var field := TerrainField.new()
	_world.add_child(field)
	field.set_camera(camera)
	field.relist()
	var context := ContextField.new()
	_world.add_child(context)
	context.set_camera(camera)
	context.relist()
	var attached := await _await_until(
		func() -> bool: return field.attached_count() > 0 and context.attached_count() > 0, _LOAD_TIMEOUT_SEC
	)
	assert_bool(attached).append_failure_message("no terrain or context tile attached near the camera").is_true()
	return {"table": table, "camera": camera, "nodes": _placed_under(_world, [])}


## The camera-relative position of every node, in render space, as a list in the same order as `nodes`.
func _relative_to(nodes: Array, camera: Camera3D) -> Array:
	var out: Array = []
	for node: Node3D in nodes:
		out.append(node.global_position - camera.global_position)
	return out


## The first station of the search range whose point, with a margin, lies in the synthetic terrain's box.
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


## The (E, N) of a Godot point relative to the base point.
func _en_of(anchor: PackedFloat64Array) -> Vector2:
	var base := Origin.base_point()
	return Vector2(base.x + anchor[0], base.y - anchor[2])


## A square building of 2 x `_BUILDING_HALF_M` around `en`, as a GeoJSON feature collection.
func _building_collection(en: Vector2) -> String:
	var half := _BUILDING_HALF_M
	var ring := [
		[en.x - half, en.y - half], [en.x + half, en.y - half], [en.x + half, en.y + half],
		[en.x - half, en.y + half], [en.x - half, en.y - half],
	]
	return JSON.stringify({"type": "FeatureCollection", "features": [{
		"type": "Feature", "id": "follow-building", "geometry": {"type": "Polygon", "coordinates": [ring]},
		"properties": {"name": "follow-building"},
	}]})


func _write(path: String, text: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(text)
	file.close()


## Every placed node below `node`, depth first.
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
