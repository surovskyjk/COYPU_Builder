extends GdUnitTestSuite
## The photogrammetric meshes in the 3D view (T-319): the tiles chosen cover the mesh once and keep to the budget, what is drawn never has a
## tile and one below it at once nor a hole that a coarser tile could fill, a tile is requested once, the tiles of a hidden mesh are freed at
## once, each tile stands at its float64 origin after the render origin moved, and the opacity, the settings and the picked point pass on what
## they should.

const _MESH := "mesh-1"
const _BASE := Vector3(-740000.0, -1040000.0, 200.0)
const _BUDGET := {"triangles": 1_000_000, "pixels": 1_000_000}

var _asked: Array[Array] = []
var _hold := {}      # tile -> true: its reply waits
var _refused := {}   # method -> error code
var _preparing := false   # the backend is still making the display tiles
var _cancelled: Array[String] = []
var _shown := true
var _opacity := 1.0
var _key := "k1"
var _camera: Camera3D


func before_test() -> void:
	_asked = []
	_hold = {}
	_refused = {}
	_shown = true
	_opacity = 1.0
	_key = "k1"
	_preparing = false
	_cancelled = []


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	await get_tree().process_frame


## One top tile (0) over four (1 to 4), each over four of the mesh itself (5 to 20): squares of 80, 40 and 20 m.
static func _tiles_blobs(at := Vector3.ZERO) -> Dictionary:
	var blobs := {"origins": PackedFloat64Array(), "boxes": PackedFloat32Array(), "steps": PackedFloat32Array(),
		"triangles": PackedInt32Array(), "pixels": PackedInt32Array(), "parents": PackedInt32Array()}
	var add := func(centre: Vector3, half: float, step: float, parent: int) -> void:
		blobs["origins"].append_array(PackedFloat64Array([at.x + centre.x, at.y + centre.y, at.z + centre.z]))
		blobs["boxes"].append_array(PackedFloat32Array([-half, -1.0, -half, half, 1.0, half]))
		blobs["steps"].append(step)
		blobs["triangles"].append(1000)
		blobs["pixels"].append(16)
		blobs["parents"].append(parent)
	add.call(Vector3.ZERO, 40.0, 2.0, -1)
	for q in 4:
		add.call(_corner(q, 20.0), 20.0, 1.0, 0)
	for i in 4:
		for q in 4:
			add.call(_corner(i, 20.0) + _corner(q, 10.0), 10.0, 0.0, 1 + i)
	return blobs


static func _corner(q: int, by: float) -> Vector3:
	return Vector3(by if q % 2 else -by, 0.0, by if q > 1 else -by)


static func _tree(at := Vector3.ZERO) -> RealityMeshTree:
	return RealityMeshTree.of({"mesh_id": _MESH, "key": "k1", "tiles": 21}, _tiles_blobs(at))


static func _view(eye: Vector3, planes: Array[Plane] = []) -> Dictionary:
	return {"eye": eye, "planes": planes, "scale": 700.0, "parallel": false}


static func _chosen(eye: Vector3, budget: Dictionary = _BUDGET, planes: Array[Plane] = []) -> Array:
	var found := RealityMeshTree.choose([_tree()], _view(eye, planes), budget)
	var tiles := (found["tiles"] as Array).map(func(entry: Vector2i) -> int: return entry.y)
	tiles.sort()
	return tiles


static func _among(tiles: Array) -> Dictionary:
	var found := {}
	for tile: int in tiles:
		found[tile] = true
	return found


static func _jpeg() -> PackedByteArray:
	var image := Image.create_empty(4, 4, false, Image.FORMAT_RGB8)
	image.fill(Color.SEA_GREEN)
	return image.save_jpg_to_buffer(0.9)


func _request(method: String, params: Dictionary, _timeout: float) -> IpcEnvelope:
	_asked.append([method, params])
	if method == "job.cancel":
		_cancelled.append(String(params["job_id"]))
	await get_tree().process_frame
	if method == "realitymesh.tiles":
		while _preparing and not _cancelled.has(String(params["job_id"])):
			await get_tree().process_frame
		if _cancelled.has(String(params["job_id"])):
			return ChecksFakes.envelope("err", {}, {"code": Backend.CANCELLED_CODE, "message": ""})
	while method == "realitymesh.tile" and _hold.has(int(params["tile"])):
		await get_tree().process_frame
	if _refused.has(method):
		return ChecksFakes.envelope("err", {}, {"code": _refused[method], "message": ""})
	var reply := ChecksFakes.envelope("res", {})
	match method:
		"realitymesh.list":
			reply.result = {"meshes": [{
				"id": _MESH, "source_id": "s", "name": "Yard", "key": _key, "triangles": 16000, "pictures": [[4, 4]],
				"bounds": [0, 0, 0, 1, 1, 1], "shown": _shown, "opacity": _opacity, "ready": true,
			}]}
		"realitymesh.tiles":
			reply.blobs = _tiles_blobs(Vector3(4000.0, 0.0, -4000.0))
			reply.result = {"mesh_id": _MESH, "key": _key, "tiles": 21, "triangles": 16000}
		"realitymesh.tile":
			reply.result = {"mesh_id": _MESH, "tile": params["tile"], "vertices": 3, "triangles": 1}
			reply.blobs = {
				"xyz": PackedVector3Array([Vector3.ZERO, Vector3(0.0, 0.0, 1.0), Vector3(1.0, 0.0, 0.0)]),
				"normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
				"uvs": PackedFloat32Array([0.0, 0.0, 1.0, 1.0, 1.0, 0.0]), "indices": PackedInt32Array([0, 1, 2]), "picture": _jpeg(),
			}
		"realitymesh.pick":
			reply.result = {"point": {"mesh_id": _MESH, "source_id": "s", "e": -735999.8765, "n": -1035999.4321, "h": 200.1234, "distance_m": 9.0}}
	return reply


func _field(eye := Vector3(4000.0, 60.0, -3920.0)) -> RealityMeshField:
	Origin.set_base_point(_BASE.x, _BASE.y, _BASE.z)
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(1280, 720)
	add_child(viewport)
	_camera = Camera3D.new()
	viewport.add_child(_camera)
	var field: RealityMeshField = auto_free(RealityMeshField.new())
	field.set_request(_request)
	field.set_camera(_camera)
	add_child(field)
	_camera.global_position = Origin.local_of(PackedFloat64Array([eye.x, eye.y, eye.z]))
	_camera.look_at(Origin.local_of(PackedFloat64Array([4000.0, 0.0, -4000.0])))
	_camera.current = true
	return field


func _until_settled(field: RealityMeshField) -> void:
	for frame in 900:
		await get_tree().process_frame
		if frame > 20 and field.settled():
			return
	fail("the field did not settle")


func _tiles_asked() -> Array:
	return _asked.filter(func(call: Array) -> bool: return call[0] == "realitymesh.tile").map(func(call: Array) -> int: return int(call[1]["tile"]))


static func _visible(field: RealityMeshField) -> Array:
	return range(21).filter(func(tile: int) -> bool: return field.tile_node(_MESH, tile) != null and field.tile_node(_MESH, tile).visible)


# --- the choice --------------------------------------------------------------------------------------------------------------------


func test_near_the_eye_the_mesh_itself_is_chosen_and_far_away_the_top_tile() -> void:
	assert_array(_chosen(Vector3(0.0, 50.0, 0.0))).is_equal(range(5, 21))
	assert_array(_chosen(Vector3(0.0, 20_000.0, 0.0))).is_equal([0])


func test_the_chosen_tiles_cover_the_mesh_once_within_the_budget() -> void:
	# seven thousand triangles are the four tiles of the middle level, one of them replaced by the four below it: the one nearest the eye
	assert_array(_chosen(Vector3(-30.0, 5.0, -30.0), {"triangles": 7000, "pixels": 1000})).is_equal([2, 3, 4, 5, 6, 7, 8])
	assert_array(_chosen(Vector3(-30.0, 5.0, -30.0), {"triangles": 1_000_000, "pixels": 7 * 16})).is_equal([2, 3, 4, 5, 6, 7, 8])
	assert_array(_chosen(Vector3(-30.0, 5.0, -30.0), {"triangles": 1, "pixels": 1})).append_failure_message("the top tile is always there").is_equal([0])


func test_a_tile_out_of_view_is_left_out_with_those_below_it() -> void:
	var west_only: Array[Plane] = [Plane(Vector3.RIGHT, -1.0)]
	assert_array(_chosen(Vector3(-10.0, 30.0, 0.0), _BUDGET, west_only)).is_equal([5, 6, 7, 8, 13, 14, 15, 16])


func test_the_size_of_a_pictures_pixels_counts_as_a_fault_too() -> void:
	var tree := _tree()
	assert_float(tree.fault(0)).is_equal_approx(20.0, 1e-4)  # 80 m over 4 pixels, more than its step of 2 m
	assert_float(tree.fault(5)).is_equal(0.0)


func test_what_is_drawn_while_tiles_load_covers_the_mesh_once() -> void:
	var tree := _tree()
	var fine := _among([2, 3, 4, 5, 6, 7, 8])
	var drawn := func(loaded: Array) -> Array:
		var found := Array(tree.cover(fine, _among(loaded)))
		found.sort()
		return found
	assert_array(drawn.call([])).is_empty()
	assert_array(drawn.call([0])).is_equal([0])
	assert_array(drawn.call([0, 1, 2, 3])).append_failure_message("tile 4 is missing, so the top tile stands for it").is_equal([0])
	assert_array(drawn.call([0, 1, 2, 3, 4])).is_equal([1, 2, 3, 4])
	assert_array(drawn.call([0, 1, 2, 3, 4, 5, 6, 7])).is_equal([1, 2, 3, 4])
	assert_array(drawn.call([0, 1, 2, 3, 4, 5, 6, 7, 8])).is_equal([2, 3, 4, 5, 6, 7, 8])
	# the view moved away: the finer tiles stand for the coarse one until it is there
	assert_array(Array(tree.cover(_among([0]), _among([2, 3, 4, 5, 6, 7, 8])))).contains_exactly_in_any_order([2, 3, 4, 5, 6, 7, 8])
	assert_array(Array(tree.cover(_among([0]), _among([0, 2, 3])))).is_equal([0])


func test_the_tiles_above_are_loaded_first() -> void:
	assert_array(Array(_tree().wanted_for(_among([2, 3, 4, 5, 6, 7, 8])))).is_equal([0, 1, 2, 3, 4, 5, 6, 7, 8])


func test_a_reply_whose_arrays_do_not_agree_gives_no_tree() -> void:
	for change: Callable in [
		func(blobs: Dictionary) -> void: blobs["steps"].resize(20),
		func(blobs: Dictionary) -> void: blobs["parents"][3] = 7,
		func(blobs: Dictionary) -> void: blobs["parents"][3] = -1,
		func(blobs: Dictionary) -> void: blobs["parents"][0] = 0,
		func(blobs: Dictionary) -> void: blobs.erase("boxes"),
	]:
		var blobs := _tiles_blobs()
		change.call(blobs)
		assert_object(RealityMeshTree.of({"mesh_id": _MESH, "key": "k1", "tiles": 21}, blobs)).is_null()


# --- the field ---------------------------------------------------------------------------------------------------------------------


func test_the_field_loads_each_tile_once_and_draws_the_finest() -> void:
	var field := _field()
	await _until_settled(field)
	var asked := _tiles_asked()
	assert_array(asked).contains_exactly_in_any_order(range(21))
	assert_int(int(asked[0])).is_equal(0)
	assert_array(_visible(field)).is_equal(range(5, 21))
	assert_int(field.drawn_triangles()).is_equal(16_000)
	assert_int(field.drawn_tiles()).is_equal(16)


func test_a_tile_on_its_way_leaves_no_hole() -> void:
	_hold = {5: true}
	var field := _field()
	for frame in 200:
		await get_tree().process_frame
	assert_int(_tiles_asked().count(5)).is_equal(1)
	assert_array(_visible(field)).is_equal([1] + range(9, 21))
	_hold = {}
	await _until_settled(field)
	assert_array(_visible(field)).is_equal(range(5, 21))


func test_every_tile_is_freed_when_the_mesh_is_hidden_and_loaded_again_when_it_is_shown() -> void:
	var field := _field()
	await _until_settled(field)
	Session.layers().set_visible(RealityMeshStyle.LAYER_ID, false)
	await _until_settled(field)
	assert_int(field.attached_count()).is_equal(0)
	assert_bool(field.has_shown()).is_false()
	Session.layers().set_visible(RealityMeshStyle.LAYER_ID, true)
	await _until_settled(field)
	assert_int(field.attached_count()).is_equal(21)
	_shown = false
	field.relist()
	await _until_settled(field)
	assert_int(field.attached_count()).is_equal(0)


func test_a_tile_stands_at_its_origin_wherever_the_render_origin_is() -> void:
	var field := _field()
	await _until_settled(field)
	Origin.shift_to(3000.0, 50.0, -3000.0)
	await get_tree().process_frame
	var node := field.tile_node(_MESH, 5)
	assert_vector(node.global_position).is_equal_approx(Vector3(970.0, -50.0, -1030.0), Vector3.ONE * 1e-3)


func test_the_opacity_reaches_the_tiles_and_a_changed_mesh_is_read_again() -> void:
	var field := _field()
	await _until_settled(field)
	_opacity = 0.4
	field.relist()
	await _until_settled(field)
	assert_int(_tiles_asked().size()).append_failure_message("the opacity needs no other tile").is_equal(21)
	assert_float(float(field.tile_node(_MESH, 5).get_instance_shader_parameter(&"opacity"))).is_equal_approx(0.4, 1e-6)
	_opacity = 0.0
	field.relist()
	await _until_settled(field)
	assert_int(field.attached_count()).is_equal(0)
	_opacity = 1.0
	_key = "k2"
	field.relist()
	await _until_settled(field)
	assert_int(_asked.filter(func(call: Array) -> bool: return call[0] == "realitymesh.tiles").size()).is_equal(2)
	assert_array(_visible(field)).is_equal(range(5, 21))


func _lists_asked() -> int:
	return _asked.filter(func(call: Array) -> bool: return call[0] == "realitymesh.list").size()


## Waits until the field has asked for the tree of the mesh `times` times.
func _until_preparing(times: int) -> void:
	for frame in 600:
		if _asked.filter(func(call: Array) -> bool: return call[0] == "realitymesh.tiles").size() >= times:
			return
		await get_tree().process_frame
	fail("the tiles were not asked for")


func test_preparing_holds_no_listing_and_is_cancelled_when_the_mesh_changes_or_is_hidden() -> void:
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
	assert_array(_cancelled).is_empty()  # the mesh is the same: its tiles go on being made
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
	assert_int(field.attached_count()).is_greater(0)
	assert_array(said).is_empty()


func test_a_mesh_that_was_read_again_is_asked_for_again_with_the_same_key() -> void:
	var field := _field()
	await _until_settled(field)
	EventBus.sources_changed.emit("terrain")
	await _until_settled(field)
	await _until_preparing(1)
	EventBus.sources_changed.emit("reality_mesh")
	await _until_preparing(2)
	await _until_settled(field)
	assert_int(field.attached_count()).is_greater(0)


func test_a_mesh_that_cannot_be_prepared_says_so_once() -> void:
	_refused = {"realitymesh.tiles": "E_NOT_FOUND"}
	var said: Array[String] = []
	var listen := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(listen)
	var field := _field()
	await _until_settled(field)
	field.relist()
	await _until_settled(field)
	EventBus.status_message.disconnect(listen)
	assert_int(said.size()).is_equal(1)


func test_a_picture_or_triangles_that_do_not_agree_are_not_drawn() -> void:
	assert_object(RealityMeshField.decoded(_jpeg(), 16)).is_not_null()
	assert_bool(RealityMeshField.decoded(_jpeg(), 16).has_mipmaps()).is_true()
	assert_object(RealityMeshField.decoded(_jpeg(), 17)).is_null()
	assert_object(RealityMeshField.decoded(PackedByteArray(), 16)).is_null()
	var blobs := {"xyz": PackedVector3Array([Vector3.ZERO]), "normals": PackedVector3Array(), "uvs": PackedFloat32Array([0.0, 0.0]), "indices": PackedInt32Array([0, 0, 0])}
	assert_object(RealityMeshField.mesh_of(blobs)).is_null()
	blobs["normals"] = PackedVector3Array([Vector3.UP])
	assert_object(RealityMeshField.mesh_of(blobs)).is_not_null()
	blobs["uvs"] = PackedFloat32Array([0.0])
	assert_object(RealityMeshField.mesh_of(blobs)).is_null()


func test_the_layer_is_there_while_there_is_a_mesh() -> void:
	var known := func() -> bool: return Session.layers().layers().any(func(layer: Dictionary) -> bool: return layer["layer_id"] == RealityMeshStyle.LAYER_ID)
	var field := _field()
	await _until_settled(field)
	assert_bool(known.call()).is_true()
	_refused = {"realitymesh.list": "E_NO_PROJECT"}
	field.relist()
	await _until_settled(field)
	assert_bool(known.call()).is_false()


# --- the controls and the point -----------------------------------------------------------------------------------------------------


func test_the_detail_is_a_choice_that_the_settings_keep_and_vr_takes_the_lowest() -> void:
	var style := RealityMeshStyle.new()
	var controls: RealityMeshControls = auto_free(RealityMeshControls.new(style))
	add_child(controls)
	var chosen: Array[int] = []
	controls.detail_chosen.connect(func(level: int) -> void: chosen.append(level))
	controls.detail_choice().select(2)
	controls.detail_choice().item_selected.emit(2)
	assert_array(chosen).is_equal([2])
	assert_int(int(style.budget_for(ViewState.REALISTIC)["triangles"])).is_equal(8_000_000)
	assert_int(int(style.budget_for(ViewState.VR)["triangles"])).is_equal(1_000_000)
	var path := "user://test_mesh_detail.cfg"
	var settings := UserSettings.new(path)
	assert_int(settings.mesh_detail()).is_equal(-1)
	settings.set_mesh_detail(0)
	settings.save()
	assert_int(UserSettings.new(path).mesh_detail()).is_equal(0)
	DirAccess.remove_absolute(path)


func test_a_picked_point_comes_with_its_own_coordinates_wherever_the_render_origin_is() -> void:
	var field := _field()
	await _until_settled(field)
	var rays: Array[Dictionary] = []
	for shift in [0.0, 3000.0]:
		Origin.shift_to(shift, 0.0, -shift)
		_camera.global_position = Origin.local_of(PackedFloat64Array([4000.0, 60.0, -3920.0]))
		var at: PackedFloat64Array = await field.pick(_camera, Vector2(640.0, 360.0))
		assert_array(Array(at)).is_equal([-735999.8765, -1035999.4321, 200.1234])
		rays.append(_asked.back()[1])
	for axis in 3:
		assert_float(float(rays[1]["origin"][axis])).is_equal_approx(float(rays[0]["origin"][axis]), 1e-3)
	assert_float(float(rays[0]["origin"][0])).is_equal_approx(_BASE.x + 4000.0, 1e-3)
	assert_float(float(rays[0]["origin"][1])).is_equal_approx(_BASE.y + 3920.0, 1e-3)
	assert_float(float(rays[0]["direction"][2])).append_failure_message("the ray goes down").is_less(0.0)
