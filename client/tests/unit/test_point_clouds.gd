extends GdUnitTestSuite
## The scans in the 3D view (T-314): the choice of tiles keeps to the budget and takes the largest gaps on the screen first, a tile is
## requested once, the tiles of a hidden cloud are freed at once, each tile stands at its float64 origin after the render origin moved,
## and the controls, the class layers and the picked point pass on what they should.

const _CLOUD := "cloud-1"
const _TILE_POINTS := 1000
const _BASE := Vector3(-740000.0, -1040000.0, 200.0)

var _asked: Array[Array] = []
var _hold := false
var _refused := {}   # method -> error code
var _preparing := false   # the backend is still making the display tiles
var _cancelled: Array[String] = []
var _shown := true
var _classes: Array = [{"code": 2, "points": 6}, {"code": 10, "points": 4}]
var _key := "k1"
var _camera: Camera3D


func before_test() -> void:
	_asked = []
	_hold = false
	_refused = {}
	_shown = true
	_key = "k1"
	_preparing = false
	_cancelled = []


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	await get_tree().process_frame


## A cloud of one coarse tile over `n` by `n` tiles of 50 m, each with four finer ones below it.
static func _tiles_blobs(n: int = 3, at := Vector3.ZERO) -> Dictionary:
	var origins := PackedFloat64Array()
	var boxes := PackedFloat32Array()
	var nodes := PackedFloat32Array()
	var spacings := PackedFloat32Array()
	var counts := PackedInt32Array()
	var parents := PackedInt32Array()
	var add := func(centre: Vector3, half: float, spacing: float, parent: int) -> void:
		origins.append_array(PackedFloat64Array([at.x + centre.x, at.y + centre.y, at.z + centre.z]))
		for list: PackedFloat32Array in [boxes, nodes]:
			list.append_array(PackedFloat32Array([-half, -1.0, -half, half, 1.0, half]))
		spacings.append(spacing)
		counts.append(_TILE_POINTS)
		parents.append(parent)
	add.call(Vector3.ZERO, 25.0 * n, 2.0, -1)
	var first := 1
	for i in n * n:
		add.call(_middle(n, i), 25.0, 0.5, 0)
	for i in n * n:
		for q in 4:
			add.call(_middle(n, i) + Vector3(12.5 if q % 2 else -12.5, 0.0, 12.5 if q > 1 else -12.5), 12.5, 0.1, first + i)
	return {"origins": origins, "boxes": boxes, "node_boxes": nodes, "spacings": spacings, "counts": counts, "parents": parents}


static func _middle(n: int, i: int) -> Vector3:
	return Vector3((i % n - (n - 1) * 0.5) * 50.0, 0.0, (floori(float(i) / n) - (n - 1) * 0.5) * 50.0)


static func _tree(n: int = 3, at := Vector3.ZERO) -> PointCloudTree:
	var blobs := _tiles_blobs(n, at)
	return PointCloudTree.of({"cloud_id": _CLOUD, "key": "k1", "tiles": blobs["counts"].size(), "points": 0}, blobs)


static func _view(eye: Vector3, planes: Array[Plane] = []) -> Dictionary:
	return {"eye": eye, "planes": planes, "scale": 700.0, "parallel": false}


func _request(method: String, params: Dictionary, _timeout: float) -> IpcEnvelope:
	_asked.append([method, params])
	if method == "job.cancel":
		_cancelled.append(String(params["job_id"]))
	await get_tree().process_frame
	if method == "pointcloud.tiles":
		while _preparing and not _cancelled.has(String(params["job_id"])):
			await get_tree().process_frame
		if _cancelled.has(String(params["job_id"])):
			return ChecksFakes.envelope("err", {}, {"code": Backend.CANCELLED_CODE, "message": ""})
	while _hold and method == "pointcloud.tile":
		await get_tree().process_frame
	if _refused.has(method):
		return ChecksFakes.envelope("err", {}, {"code": _refused[method], "message": ""})
	var reply := ChecksFakes.envelope("res", {})
	match method:
		"pointcloud.list":
			reply.result = {"clouds": [{
				"id": _CLOUD, "source_id": "s", "name": "Platform", "key": _key, "points": 10, "classes": _classes, "colour": true,
				"intensity": [10.0, 200.0], "height": [199.0, 205.0], "bounds": [0, 0, 0, 1, 1, 1], "shown": _shown, "ready": true,
			}]}
		"pointcloud.tiles":
			reply.blobs = _tiles_blobs(3, Vector3(4000.0, 0.0, -4000.0))
			reply.result = {"cloud_id": _CLOUD, "key": _key, "tiles": reply.blobs["counts"].size(), "points": 46 * _TILE_POINTS}
		"pointcloud.tile":
			reply.result = {"cloud_id": _CLOUD, "tile": params["tile"], "count": _TILE_POINTS}
			var xyz := PackedVector3Array([Vector3.ZERO, Vector3(1.0, 0.0, 1.0)])
			reply.blobs = {"xyz": xyz, "colour": PackedByteArray([9, 8, 7, 2, 1, 2, 3, 10]), "intensity": PackedByteArray([1, 0, 0, 0, 2, 1, 0, 0])}
		"pointcloud.pick":
			reply.result = {"point": {"e": -735999.8765, "n": -1035999.4321, "h": 200.1234}}
	return reply


func _field(budget: int = 100_000) -> PointCloudField:
	Origin.set_base_point(_BASE.x, _BASE.y, _BASE.z)
	var style := PointCloudStyle.new()
	style.set_budget(budget)
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(1280, 720)
	add_child(viewport)
	var camera := Camera3D.new()
	viewport.add_child(camera)
	_camera = camera
	var field: PointCloudField = auto_free(PointCloudField.new(style))
	field.set_request(_request)
	field.set_camera(camera)
	add_child(field)
	camera.global_position = Origin.local_of(PackedFloat64Array([4000.0, 60.0, -3920.0]))
	camera.look_at(Origin.local_of(PackedFloat64Array([4000.0, 0.0, -4000.0])))
	camera.current = true
	return field


func _until_settled(field: PointCloudField) -> void:
	for frame in 600:
		await get_tree().process_frame
		if frame > 20 and field.settled():
			return
	fail("the field did not settle")


func _tiles_asked() -> Array:
	return _asked.filter(func(call: Array) -> bool: return call[0] == "pointcloud.tile").map(func(call: Array) -> int: return int(call[1]["tile"]))


# --- the choice --------------------------------------------------------------------------------------------------------------------


func test_the_chosen_tiles_stay_within_the_budget_and_come_with_the_tile_above_them() -> void:
	var tree := _tree()
	for budget: int in [500, 1000, 10_500, 25_000, 1_000_000]:
		var found := PointCloudTree.choose([tree], _view(Vector3(0.0, 40.0, 0.0)), budget)
		assert_int(found["points"]).is_less_equal(budget)
		var tiles: Array[Vector2i] = found["tiles"]
		assert_int(found["points"]).is_equal(tiles.size() * _TILE_POINTS)
		var seen := {}
		for at in tiles:
			assert_bool(seen.has(at.y)).is_false()
			seen[at.y] = true
			assert_bool(tree.parents[at.y] < 0 or seen.has(tree.parents[at.y])).append_failure_message("tile %d came before its parent" % at.y).is_true()
	assert_int(PointCloudTree.choose([tree], _view(Vector3(0.0, 40.0, 0.0)), 500)["tiles"].size()).is_equal(0)
	assert_int(PointCloudTree.choose([tree], _view(Vector3(0.0, 40.0, 0.0)), 1_000_000)["tiles"].size()).is_equal(46)


func test_a_small_budget_goes_to_the_tiles_nearest_the_eye() -> void:
	var tree := _tree()
	var corner := _middle(3, 8)
	var found := PointCloudTree.choose([tree], _view(corner + Vector3(0.0, 5.0, 0.0)), 14 * _TILE_POINTS)
	var chosen: Array = (found["tiles"] as Array).map(func(at: Vector2i) -> int: return at.y)
	# the last of the nine middle tiles is under the eye, so its four finer ones are chosen first
	for q in 4:
		assert_array(chosen).contains([10 + 8 * 4 + q])
	assert_array(chosen).not_contains([10])


func test_far_away_the_coarse_tiles_are_enough() -> void:
	var found := PointCloudTree.choose([_tree()], _view(Vector3(0.0, 2000.0, 0.0)), 1_000_000)
	assert_int(found["tiles"].size()).is_equal(1)


func test_a_tile_out_of_view_is_left_out_with_those_below_it() -> void:
	# a plane facing +x at x = 0: what lies wholly beyond is out of view
	var planes: Array[Plane] = [Plane(Vector3.RIGHT, -26.0)]
	var found := PointCloudTree.choose([_tree()], _view(Vector3(-50.0, 40.0, 0.0), planes), 1_000_000)
	for at: Vector2i in found["tiles"]:
		if at.y > 0:
			assert_float(_tree().origin_of(at.y)[0]).is_less(0.0)
	assert_int(found["tiles"].size()).is_equal(1 + 3 + 3 * 4)


func test_a_coarse_tiles_points_are_as_small_as_those_between_them() -> void:
	var tree := _tree()
	var whole := PointCloudTree.choose([tree], _view(Vector3(0.0, 40.0, 0.0)), 1_000_000)
	for spacing: float in whole["spacings"]:
		assert_float(spacing).is_equal_approx(0.1, 1e-6)
	var few := PointCloudTree.choose([tree], _view(Vector3(0.0, 40.0, 0.0)), 5 * _TILE_POINTS)
	assert_float(few["spacings"][0]).is_equal_approx(2.0, 1e-6)


func test_a_reply_whose_arrays_do_not_agree_gives_no_tree() -> void:
	var blobs := _tiles_blobs()
	blobs["counts"] = (blobs["counts"] as PackedInt32Array).slice(1)
	assert_object(PointCloudTree.of({"cloud_id": _CLOUD, "key": "k", "tiles": 46}, blobs)).is_null()
	assert_object(PointCloudTree.of({}, {})).is_null()


# --- the field ---------------------------------------------------------------------------------------------------------------------


func test_the_field_loads_each_chosen_tile_once_within_the_budget() -> void:
	var field := _field(20 * _TILE_POINTS)
	await _until_settled(field)
	assert_int(field.attached_count()).is_equal(20)
	assert_int(field.drawn_points()).is_equal(20 * _TILE_POINTS)
	# the camera walks over the scan and back: no tile that is held is asked for again
	var asked := _tiles_asked()
	assert_int(asked.size()).is_equal(20)
	assert_int(field.fetch_count()).is_equal(20)
	for tile: int in asked:
		assert_int(asked.count(tile)).append_failure_message("tile %d" % tile).is_equal(1)


func test_a_tile_on_its_way_is_not_asked_for_again() -> void:
	_hold = true
	var field := _field()
	for turn in 60:
		field._choose_wanted = true
		await get_tree().process_frame
	assert_int(_tiles_asked().size()).is_equal(PointCloudField.LANES)
	_hold = false
	await _until_settled(field)
	var asked := _tiles_asked()
	assert_int(asked.size()).is_equal(46)
	for tile: int in asked:
		assert_int(asked.count(tile)).is_equal(1)


func test_every_tile_is_freed_when_the_cloud_is_hidden_and_loaded_again_when_it_is_shown() -> void:
	var field := _field()
	await _until_settled(field)
	assert_int(field.attached_count()).is_equal(46)
	Session.layers().set_visible(PointCloudStyle.LAYER_ID, false)
	await get_tree().process_frame
	assert_int(field.attached_count()).is_equal(0)
	assert_int(field.drawn_points()).is_equal(0)
	assert_int(field.get_child_count()).is_equal(0)
	assert_bool(field.has_shown()).is_false()
	Session.layers().set_visible(PointCloudStyle.LAYER_ID, true)
	await _until_settled(field)
	assert_int(field.attached_count()).is_equal(46)
	# the source's own eye does the same
	_shown = false
	field.relist()
	await _until_settled(field)
	assert_int(field.get_child_count()).is_equal(0)


func test_a_smaller_budget_frees_the_tiles_beyond_it() -> void:
	var field := _field()
	await _until_settled(field)
	field.style().set_budget(10 * _TILE_POINTS)
	await _until_settled(field)
	assert_int(field.drawn_points()).is_equal(10 * _TILE_POINTS)
	assert_int(field.attached_count()).is_less_equal(int(10 * PointCloudField.KEEP_SHARE))


func test_a_tile_stands_at_its_origin_wherever_the_render_origin_is() -> void:
	for shift: Vector3 in [Vector3.ZERO, Vector3(3000.0, 0.0, -2000.0)]:
		Origin.shift_to(shift.x, shift.y, shift.z)
		var field := _field()
		await _until_settled(field)
		var node := field.tile_node(_CLOUD, 5)
		assert_object(node).is_not_null()
		var origin := field.tree_of(_CLOUD).origin_of(5)
		assert_vector(node.global_position).is_equal_approx(Origin.local_of(origin), Vector3.ONE * 1e-4)
		assert_float(node.get_instance_shader_parameter(&"tile_height")).is_equal_approx(origin[1], 1e-6)
		field.free()


func test_a_changed_cloud_is_read_again() -> void:
	var field := _field()
	await _until_settled(field)
	_key = "k2"
	field.relist()
	await _until_settled(field)
	assert_str(field.tree_of(_CLOUD).key).is_equal("k2")
	assert_int(_tiles_asked().size()).is_equal(92)
	assert_int(field.get_child_count()).is_equal(46)


func test_a_replaced_project_keeps_the_same_clouds_tiles_and_a_new_base_point_reads_them_again() -> void:
	var field := _field()
	await _until_settled(field)
	EventBus.project_changed.emit()
	await _until_settled(field)
	assert_int(_tiles_asked().size()).is_equal(46)
	Origin.set_base_point(_BASE.x + 100.0, _BASE.y, _BASE.z)
	assert_int(field.get_child_count()).is_equal(0)
	await _until_settled(field)
	assert_int(_tiles_asked().size()).is_equal(92)


func _lists_asked() -> int:
	return _asked.filter(func(call: Array) -> bool: return call[0] == "pointcloud.list").size()


## Waits until the field has asked for the tree of the cloud `times` times.
func _until_preparing(times: int) -> void:
	for frame in 600:
		if _asked.filter(func(call: Array) -> bool: return call[0] == "pointcloud.tiles").size() >= times:
			return
		await get_tree().process_frame
	fail("the tiles were not asked for")


func test_preparing_holds_no_listing_and_is_cancelled_when_the_cloud_changes_or_is_hidden() -> void:
	_preparing = true
	var said: Array[String] = []
	var note := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(note)
	var field := _field()
	await _until_preparing(1)
	var before := _lists_asked()
	field.relist()
	for frame in 30:
		await get_tree().process_frame
	assert_int(_lists_asked()).is_equal(before + 1)
	assert_array(_cancelled).is_empty()  # the cloud is the same: its tiles go on being made
	_key = "k2"
	EventBus.source_list_changed.emit()
	await _until_preparing(2)
	assert_int(_cancelled.size()).is_equal(1)
	_shown = false
	EventBus.source_list_changed.emit()
	for frame in 60:
		await get_tree().process_frame
	assert_int(_cancelled.size()).is_equal(2)
	_shown = true
	_preparing = false
	field.relist()
	await _until_settled(field)
	EventBus.status_message.disconnect(note)
	assert_object(field.tree_of(_CLOUD)).is_not_null()
	assert_array(said).is_empty()


func test_a_cloud_that_was_read_again_is_asked_for_again_with_the_same_key() -> void:
	var field := _field()
	await _until_settled(field)
	EventBus.sources_changed.emit("terrain")
	await _until_settled(field)
	await _until_preparing(1)
	EventBus.sources_changed.emit("pointcloud")
	await _until_preparing(2)
	await _until_settled(field)
	assert_object(field.tree_of(_CLOUD)).is_not_null()


func test_a_cloud_that_cannot_be_prepared_says_so_once() -> void:
	_refused["pointcloud.tiles"] = "E_NOT_FOUND"
	var said: Array[String] = []
	var note := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(note)
	var field := _field()
	await _until_settled(field)
	field.relist()
	await _until_settled(field)
	EventBus.status_message.disconnect(note)
	assert_int(said.size()).is_equal(1)
	assert_int(_asked.filter(func(call: Array) -> bool: return call[0] == "pointcloud.tiles").size()).is_equal(1)


func test_the_mesh_keeps_every_points_bytes() -> void:
	var colour := PackedByteArray([200, 100, 50, 10, 1, 2, 3, 255])
	var mesh := PointCloudField.mesh_of(PackedVector3Array([Vector3(1, 2, 3), Vector3(4, 5, 6)]), colour, PackedByteArray([7, 1, 0, 0, 9, 0, 0, 0]))
	assert_int(mesh.surface_get_primitive_type(0)).is_equal(Mesh.PRIMITIVE_POINTS)
	assert_int(mesh.surface_get_array_len(0)).is_equal(2)
	var arrays := mesh.surface_get_arrays(0)
	assert_array(Array(arrays[Mesh.ARRAY_CUSTOM0])).is_equal(Array(colour))
	assert_object(PointCloudField.mesh_of(PackedVector3Array(), PackedByteArray(), PackedByteArray())).is_null()
	assert_object(PointCloudField.mesh_of(PackedVector3Array([Vector3.ZERO]), PackedByteArray([1]), PackedByteArray())).is_null()


# --- the classes, the style and its controls -----------------------------------------------------------------------------------------


func test_each_class_is_a_layer_while_there_is_a_cloud() -> void:
	var field := _field()
	await _until_settled(field)
	var ids := Session.layers().layers().map(func(layer: Dictionary) -> String: return String(layer["layer_id"]))
	assert_array(ids).contains(["pointcloud", "pointcloud.2", "pointcloud.10"])
	Session.layers().set_visible("pointcloud.10", false)
	assert_array(Array(PointCloudStyle.hidden_classes())).is_equal([10])
	var mask := PointCloudStyle.class_mask(PointCloudStyle.hidden_classes())
	assert_int(mask[0]).is_equal(1 << 10)
	assert_int(PointCloudStyle.class_mask(PackedInt32Array([64, 255]))[2]).is_equal(1)
	# hiding a class draws the same tiles without its points, so nothing is freed
	assert_int(field.attached_count()).is_equal(46)
	Session.layers().set_visible("pointcloud.10", true)
	field.free()
	ids = Session.layers().layers().map(func(layer: Dictionary) -> String: return String(layer["layer_id"]))
	assert_array(ids).not_contains(["pointcloud", "pointcloud.2"])


func test_vr_draws_at_most_a_million_points() -> void:
	var style := PointCloudStyle.new()
	assert_int(style.budget()).is_equal(3_000_000)
	assert_int(style.budget_for(ViewState.VR)).is_equal(1_000_000)
	style.set_budget(500_000)
	assert_int(style.budget_for(ViewState.VR)).is_equal(500_000)


func test_the_controls_write_the_style_and_report_a_chosen_budget() -> void:
	var style := PointCloudStyle.new()
	var controls: PointCloudControls = auto_free(PointCloudControls.new(style))
	add_child(controls)
	var chosen: Array[int] = []
	controls.budget_chosen.connect(func(points: int) -> void: chosen.append(points))
	assert_str(controls.budget_choice().get_item_text(controls.budget_choice().selected)).is_equal("3 million")
	controls.mode_choice().item_selected.emit(PointCloudStyle.MODES.find(PointCloudStyle.CLASS))
	assert_str(String(style.mode())).is_equal("class")
	controls.budget_choice().item_selected.emit(0)
	assert_int(style.budget()).is_equal(500_000)
	assert_array(chosen).is_equal([500_000])
	controls.size_slider().value = 2.0
	assert_float(style.size()).is_equal(2.0)
	style.set_mode(PointCloudStyle.HEIGHT)
	assert_int(controls.mode_choice().selected).is_equal(1)


func test_the_chosen_budget_is_kept_in_the_settings() -> void:
	var path := "user://test_point_budget.cfg"
	var settings := UserSettings.new(path)
	settings.set_point_budget(6_000_000)
	settings.save()
	var again := UserSettings.new(path)
	assert_int(again.point_budget()).is_equal(6_000_000)
	DirAccess.remove_absolute(path)


# --- the picked point --------------------------------------------------------------------------------------------------------------


func test_a_picked_point_comes_with_its_own_coordinates_wherever_the_render_origin_is() -> void:
	Origin.shift_to(3000.0, 0.0, -2000.0)
	var field := _field()
	await _until_settled(field)
	Session.layers().set_visible("pointcloud.2", false)
	var middle := _camera.unproject_position(Origin.local_of(PackedFloat64Array([4000.0, 0.0, -4000.0])))
	var at: PackedFloat64Array = await field.pick(_camera, middle)
	Session.layers().set_visible("pointcloud.2", true)
	assert_array(Array(at)).is_equal([-735999.8765, -1035999.4321, 200.1234])
	var params: Dictionary = _asked.filter(func(call: Array) -> bool: return call[0] == "pointcloud.pick")[0][1]
	# the camera stands 60 m over and 80 m south of the point it looks at
	for axis in 3:
		assert_float(params["origin"][axis]).is_equal_approx([_BASE.x + 4000.0, _BASE.y + 3920.0, _BASE.z + 60.0][axis], 0.1)
	assert_float(params["direction"][0]).is_equal_approx(0.0, 1e-3)
	assert_float(params["direction"][1]).is_equal_approx(0.8, 1e-3)
	assert_float(params["direction"][2]).is_equal_approx(-0.6, 1e-3)
	assert_array(params["hidden_classes"]).is_equal([2])
