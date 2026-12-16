extends GdUnitTestSuite
## T-233, criterion 3, live: the Kralupy track with a synthetic terrain and buildings laid over its far part is loaded, and every placed
## terrain, context, track and sleeper node is then checked after `Origin.shift_to` a point 10 km along the line. Each node keeps its
## world position plus the delta, `node.global_position + delta` against the position before, within 1 mm.

const _COYPU := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
## The synthetic terrain's surface (the box and its LandXML writer are those of test_terrain_field.gd).
const _TERRAIN_SUITE := preload("res://tests/integration/test_terrain_field.gd")
const _TERRAIN_BOX := [-747650.0, -1026200.0, -744850.0, -1023800.0]
const _FILE_TERRAIN := "user://coypu_origin_kralupy_terrain.xml"
const _FILE_BUILDINGS := "user://coypu_origin_kralupy_buildings.geojson"
const _READY_TIMEOUT_SEC := 60.0
const _LOAD_TIMEOUT_SEC := 120.0
const _POLL_STEP_SEC := 0.05
const _SHIFT_STATION_M := 10000.0
const _SEARCH_FROM_M := 12000.0
const _SEARCH_TO_M := 17800.0
const _SEARCH_STEP_M := 100.0
const _MARGIN_M := 400.0
const _BUILDING_HALF_M := 20.0
const _CAMERA_HEIGHT_M := 150.0
const _TOLERANCE_M := 0.001

var _world: Node3D


func before() -> void:
	Backend.start()
	await _await_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.bind_world(null)
	if is_instance_valid(_world):
		_world.free()
	Origin.clear_base_point()
	Backend.shutdown()
	for path in [_FILE_TERRAIN, _FILE_BUILDINGS]:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func test_terrain_context_track_and_sleeper_nodes_keep_their_world_position_across_a_shift_along_the_line() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	Origin.shift_to(0.0, 0.0, 0.0)
	_world = Node3D.new()
	get_tree().root.add_child(_world)
	Origin.bind_world(_world)

	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	var imported := await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(_COYPU))
	assert_bool(imported).append_failure_message("Session.import_coypu failed").is_true()
	if not imported:
		return
	var alignment_id: String = Session.alignments()[0]["alignment_id"]
	var table := await Session.fetch_alignment_table(alignment_id)
	assert_that(table).is_not_null()
	if table == null:
		return
	# The import does not move Origin's base point (the project mirror does), so it is set from the project here, as the
	# other live tests set it. Without it the test read whatever base point an earlier test had left.
	var info := await Backend.request("project.get", {})
	var base: Dictionary = info.result.get("base_point", {}) if info.result.get("base_point") != null else {}
	assert_bool(base.is_empty()).append_failure_message("the imported project has no base point").is_false()
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))

	_write(_FILE_TERRAIN, _TERRAIN_SUITE._surface_landxml(_TERRAIN_BOX, 0.0))
	var terrain := await Backend.request("import.run", {
		"path": ProjectSettings.globalize_path(_FILE_TERRAIN), "kind": "terrain",
		"settings": {"horizontal_crs": "EPSG:5514"}, "name": "Synthetic",
	})
	assert_str(terrain.type).append_failure_message("terrain import error: %s" % str(terrain.error)).is_equal("res")

	var camera_station := _station_inside_box(table)
	var camera_point := table.sample(camera_station).position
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
	camera.position = camera_point + Vector3(0.0, _CAMERA_HEIGHT_M, 0.0)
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

	var nodes := _placed_under(_world, [])
	var counts := {"terrain": 0, "context": 0, "track": 0, "sleeper": 0}
	var before := PackedVector3Array()
	for node: Node3D in nodes:
		counts[_kind_of(node)] = int(counts.get(_kind_of(node), 0)) + 1
		before.append(node.global_position)
	assert_int(counts["terrain"]).append_failure_message("no terrain node is placed").is_greater(0)
	assert_int(counts["context"]).append_failure_message("no context node is placed").is_greater(0)
	assert_int(counts["track"]).append_failure_message("no track chunk is placed").is_greater(0)
	assert_int(counts["sleeper"]).append_failure_message("no sleeper field is placed").is_greater(0)

	var shift := table.sample(_SHIFT_STATION_M).position
	var deltas: Array[Vector3] = []
	var record := func(delta: Vector3) -> void: deltas.append(delta)
	Origin.origin_shifted.connect(record)
	Origin.shift_to(shift.x, shift.y, shift.z)
	Origin.origin_shifted.disconnect(record)
	assert_int(deltas.size()).is_equal(1)
	if deltas.size() != 1:
		return
	var delta := deltas[0]
	assert_bool(absf(shift.x - delta.x) < 1.0 and absf(shift.z - delta.z) < 1.0).is_true()

	var largest_error := 0.0
	for index in nodes.size():
		var node: Node3D = nodes[index]
		var moved := node.global_position + delta
		for axis in 3:
			var error := absf(float(moved[axis]) - float(before[index][axis]))
			largest_error = maxf(largest_error, error)
			assert_float(error).append_failure_message(
				"%s node %d, axis %d: %.6f m off its world position" % [_kind_of(node), index, axis, error]
			).is_less(_TOLERANCE_M)
	print("live static layers along the line: %d nodes, largest component error %.6f m" % [nodes.size(), largest_error])

	corridor.queue_free()
	field.queue_free()
	context.queue_free()
	camera.queue_free()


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
func _en_of(point: Vector3) -> Vector2:
	var base := Origin.base_point()
	return Vector2(base.x + point.x, base.y - point.z)


## A square building of 2 x `_BUILDING_HALF_M` around `en`, as a GeoJSON feature collection.
func _building_collection(en: Vector2) -> String:
	var half := _BUILDING_HALF_M
	var ring := [
		[en.x - half, en.y - half], [en.x + half, en.y - half], [en.x + half, en.y + half],
		[en.x - half, en.y + half], [en.x - half, en.y - half],
	]
	return JSON.stringify({"type": "FeatureCollection", "features": [{
		"type": "Feature", "id": "far-building", "geometry": {"type": "Polygon", "coordinates": [ring]},
		"properties": {"name": "far-building"},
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


static func _kind_of(node: Node) -> String:
	if node is TerrainTile:
		return "terrain"
	if node is ContextTile:
		return "context"
	if node is TrackChunk:
		return "track"
	return "sleeper" if node is SleeperField else "other"


func _await_until(predicate: Callable, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while not predicate.call() and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return predicate.call()
