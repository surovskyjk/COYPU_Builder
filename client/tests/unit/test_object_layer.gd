extends GdUnitTestSuite
## The placed objects in the view (T-193, contract item 4; acceptance criteria 3, 7 and 9). `object.instances` fills one MultiMesh
## per kind, mesh key and 512 m tile, with the backend's rows as its buffer; `object.mesh` is fetched once per key; a refresh patches
## only the groups that hold a changed object; nothing is rebuilt per frame; a flagged object shows a marker; each kind has a layer.

const MAST := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"
const TREE := "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"
const TILE_M := 512.0

var _calls: Array = []
var _objects: Array = []
var _groups: Array = []
var _rows := PackedFloat32Array()
var _revision := 1


func before_test() -> void:
	_calls.clear()
	_objects.clear()
	_groups.clear()
	_rows = PackedFloat32Array()
	_revision = 1


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


## A turned row at (x, y, z): its basis is a turn about the vertical, so a client that rebuilt the transform would show it.
func _row(x: float, y: float, z: float, turn: float = 0.3) -> Array:
	var c := cos(turn)
	var s := sin(turn)
	return [c, 0.0, s, x, 0.0, 1.0, 0.0, y, -s, 0.0, c, z]


## The state the fake backend answers: objects, each with its rows by mesh key. As the backend does (T-233), a group holds one mesh key
## in one 512 m tile, its rows are relative to the tile's origin (`[tx * 512, 0, tz * 512]`, Godot axes), and the group says both.
func _set_state(objects: Dictionary) -> void:
	_objects.clear()
	_groups.clear()
	_rows = PackedFloat32Array()
	var by_group := {}
	for object_id: String in objects:
		var object: Dictionary = objects[object_id]
		_objects.append({"id": object_id, "ref": object["ref"], "placement": object.get("placement", {"kind": "world", "e": 0.0, "n": 0.0, "h": 0.0}),
			"flags": object.get("flags", []), "parameters": {}, "name": object_id})
		for pair: Array in object["rows"]:
			var row: Array = pair[1]
			var tile := Vector2i(floori(row[3] / TILE_M), floori(row[11] / TILE_M))
			var group_key := "%s|%d|%d" % [pair[0], tile.x, tile.y]
			if not by_group.has(group_key):
				by_group[group_key] = {"mesh_key": pair[0], "tile": tile, "pairs": []}
			(by_group[group_key]["pairs"] as Array).append([object_id, row])
	var keys := by_group.keys()
	keys.sort()
	for group_key: String in keys:
		var group: Dictionary = by_group[group_key]
		var tile: Vector2i = group["tile"]
		var origin := [tile.x * TILE_M, 0.0, tile.y * TILE_M]
		var first := _rows.size() / 12
		var ids: Array = []
		for pair: Array in group["pairs"]:
			ids.append(pair[0])
			var relative: Array = (pair[1] as Array).duplicate()
			relative[3] = float(relative[3]) - origin[0]
			relative[11] = float(relative[11]) - origin[2]
			_rows.append_array(PackedFloat32Array(relative))
		_groups.append({"mesh_key": group["mesh_key"], "tile": [tile.x, tile.y], "origin": origin, "first": first, "count": ids.size(), "object_ids": ids})


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"object.list":
			return _reply({"objects": _objects.duplicate(true), "generators": []})
		"object.instances":
			return _reply({"revision": _revision, "groups": _groups.duplicate(true)}, {"transforms": _rows})
		"object.mesh":
			var positions := PackedVector3Array([Vector3(-0.5, 0, 0), Vector3(0.5, 0, 0), Vector3(0, 0, 8.0)])
			return _reply({"key": params["key"], "item": "i", "vertex_count": 3, "index_count": 3, "materials": ["steel"]},
				{"positions": positions, "normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
				"indices": PackedInt32Array([0, 1, 2]), "material": PackedByteArray([0, 0])})
	return _reply({})


func _kind_of(ref: String) -> String:
	return "structure_part" if ref == MAST else "vegetation"


func _layer(layers: LayerState = null) -> ObjectLayer:
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_fake"), ObjectMeshes.new(Callable(self, "_fake")), Callable(self, "_kind_of"), layers)
	return layer


func _two_masts_and_trees() -> Dictionary:
	return {
		"mast-1": {"ref": MAST, "rows": [["steel_pole", _row(10.0, 1.0, -5.0)], ["arm", _row(10.0, 7.0, -5.0)]]},
		"mast-2": {"ref": MAST, "rows": [["steel_pole", _row(70.0, 1.5, -9.0)], ["arm", _row(70.0, 7.5, -9.0)]]},
		"tree-1": {"ref": TREE, "rows": [["crown", _row(600.0, 0.0, 20.0)]]},
		"tree-2": {"ref": TREE, "rows": [["crown", _row(30.0, 0.0, 20.0)]]},
	}


func _wait_frames(count: int) -> void:
	for frame in count:
		await get_tree().process_frame


func test_one_multimesh_per_kind_key_and_tile_holds_the_rows_as_sent() -> void:
	_set_state(_two_masts_and_trees())
	var layer := _layer()
	await layer.refresh()
	# structure_part: steel_pole and arm in tile (0, -1); vegetation: crown in tiles (1, 0) and (0, 0).
	assert_int(layer.group_count()).is_equal(4)
	assert_int(layer.draw_count()).is_equal(4)
	for group: Dictionary in layer.groups():
		var node: MultiMeshInstance3D = group["node"]
		assert_array(Array(node.multimesh.buffer)).is_equal(Array(group["buffer"] as PackedFloat32Array))
		assert_int(node.multimesh.instance_count).is_equal((group["ids"] as PackedStringArray).size())
	# In the order of the groups, by kind, mesh key and tile: the arm, then the pole.
	var expected := PackedFloat32Array(_row(10.0, 7.0, -5.0) + _row(10.0, 1.0, -5.0))
	var drawn := layer.rows_of("mast-1")
	assert_array(Array(drawn)).is_equal(Array(expected))
	assert_array(layer.kinds()).contains_exactly(["structure_part", "vegetation"])


func test_each_mesh_is_fetched_once_per_key() -> void:
	_set_state(_two_masts_and_trees())
	var layer := _layer()
	await layer.refresh()
	await _wait_frames(5)
	var fetched := _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "object.mesh")
	assert_int(fetched.size()).is_equal(3)
	await layer.refresh()
	await _wait_frames(5)
	assert_int(_calls.filter(func(call: Dictionary) -> bool: return call["method"] == "object.mesh").size()).is_equal(3)
	for group: Dictionary in layer.groups():
		assert_object((group["node"] as MultiMeshInstance3D).multimesh.mesh).is_not_null()


## T-325: the box a mark is drawn round is the tallest part's, also far from the base point: a ray on its middle picks the object.
func test_the_box_of_an_object_is_round_its_tallest_part() -> void:
	var far := 1000000.0
	var lying := _row(far, 1.0, -5.0)
	# The pole stands: its mesh, 8 m long along its own z, is turned upright.
	var standing := [1.0, 0.0, 0.0, far + 3.0, 0.0, 0.0, 1.0, 2.0, 0.0, -1.0, 0.0, -9.0]
	_set_state({"mast-1": {"ref": MAST, "rows": [["arm", lying], ["steel_pole", standing]]}})
	var layer := _layer()
	assert_dict(layer.box_of("mast-1")).is_empty()
	await layer.refresh()
	await _wait_frames(5)
	var box := layer.box_of("mast-1")
	assert_float(float(box["height"])).is_equal_approx(8.0, 1e-4)
	assert_vector(box["size"]).is_equal_approx(Vector3(1.0, 0.0, 8.0), Vector3.ONE * 1e-4)
	var at: PackedFloat64Array = box["at"]
	assert_float(at[0] - far).is_equal_approx(3.0, 0.07)
	assert_float(at[1]).is_equal_approx(6.0, 1e-3)
	assert_float(at[2]).is_equal_approx(-9.0, 1e-3)
	assert_dict(layer.box_of("nothing")).is_empty()


func test_a_refresh_patches_only_the_groups_of_a_changed_object() -> void:
	var state := _two_masts_and_trees()
	_set_state(state)
	var layer := _layer()
	await layer.refresh()
	var builds := layer.build_count()
	var nodes := {}
	for group: Dictionary in layer.groups():
		nodes[group["mesh_key"] + str(group["tile"])] = group["node"]
	state["tree-1"]["rows"] = [["crown", _row(601.0, 0.0, 20.0)]]
	_revision = 2
	_set_state(state)
	await layer.refresh()
	assert_int(layer.last_changed_groups()).is_equal(1)
	assert_int(layer.build_count()).is_equal(builds + 1)
	for group: Dictionary in layer.groups():
		assert_object(group["node"]).is_same(nodes[group["mesh_key"] + str(group["tile"])])
	_revision = 3
	await layer.refresh()
	assert_int(layer.last_changed_groups()).is_equal(0)
	assert_int(layer.build_count()).is_equal(builds + 1)
	assert_int(layer.patch_count()).is_equal(3)


## Mutant "the MultiMesh rebuilt every frame": a layer that refills its groups in _process builds on every frame, and this fails.
func test_nothing_is_rebuilt_while_frames_pass() -> void:
	_set_state(_two_masts_and_trees())
	var layer := _layer()
	await layer.refresh()
	var builds := layer.build_count()
	var buffer := (layer.groups()[0]["node"] as MultiMeshInstance3D).multimesh.buffer
	await _wait_frames(10)
	assert_int(layer.build_count()).is_equal(builds)
	assert_array(Array((layer.groups()[0]["node"] as MultiMeshInstance3D).multimesh.buffer)).is_equal(Array(buffer))


func test_a_removed_object_leaves_its_groups() -> void:
	var state := _two_masts_and_trees()
	_set_state(state)
	var layer := _layer()
	await layer.refresh()
	state.erase("tree-1")
	_set_state(state)
	await layer.refresh()
	assert_int(layer.group_count()).is_equal(3)
	assert_bool(layer.object_ids().has("tree-1")).is_false()


func test_a_flagged_object_shows_a_marker_over_its_first_instance() -> void:
	var state := _two_masts_and_trees()
	state["mast-2"]["flags"] = ["placement.station_outside"]
	_set_state(state)
	var layer := _layer()
	await layer.refresh()
	assert_int(layer.marker_count()).is_equal(1)
	assert_bool(layer.has_marker("mast-2")).is_true()
	state["mast-2"]["flags"] = []
	_set_state(state)
	await layer.refresh()
	assert_int(layer.marker_count()).is_equal(0)


func test_each_kind_has_its_layer_under_objects() -> void:
	var layers := LayerState.new()
	layers.define(ObjectLayer.LAYER_ID, "Objects")
	_set_state(_two_masts_and_trees())
	var layer := _layer(layers)
	await layer.refresh()
	var ids := layers.layers().map(func(entry: Dictionary) -> String: return entry["layer_id"])
	assert_array(ids).contains(["objects.structure_part", "objects.vegetation"])
	layers.set_visible("objects.vegetation", false)
	assert_bool(layer.kind_root("vegetation").visible).is_false()
	assert_bool(layer.kind_root("structure_part").visible).is_true()
	assert_int(layer.draw_count()).is_equal(2)
	layers.set_visible(ObjectLayer.LAYER_ID, false)
	assert_bool(layer.kind_root("structure_part").visible).is_false()


func test_the_transforms_drawn_are_the_rows_read_as_a_basis_by_columns() -> void:
	var rows := PackedFloat32Array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])
	var transform := ObjectMeshes.transform_of(rows, 0)
	assert_vector(transform.basis.x).is_equal(Vector3(1, 5, 9))
	assert_vector(transform.basis.y).is_equal(Vector3(2, 6, 10))
	assert_vector(transform.basis.z).is_equal(Vector3(3, 7, 11))
	assert_vector(transform.origin).is_equal(Vector3(4, 8, 12))
	# Godot keeps a TRANSFORM_3D instance as these 12 floats, so the buffer and the row read back the same.
	var multimesh := MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	multimesh.instance_count = 1
	multimesh.buffer = rows
	assert_array(Array(multimesh.buffer)).is_equal(Array(rows))


func test_a_mesh_has_one_surface_per_material() -> void:
	var meshes := ObjectMeshes.new()
	var envelope := _reply({"materials": ["steel", "concrete"]}, {
		"positions": PackedVector3Array([Vector3.ZERO, Vector3.RIGHT, Vector3.UP, Vector3.BACK]),
		"normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP]),
		"indices": PackedInt32Array([0, 1, 2, 0, 2, 3]),
		"material": PackedByteArray([1, 0, 0, 0]),
	})
	var mesh := meshes.build(envelope)
	assert_int(mesh.get_surface_count()).is_equal(2)
	assert_array(Array(mesh.surface_get_arrays(0)[Mesh.ARRAY_INDEX])).is_equal([0, 2, 3])
	assert_array(Array(mesh.surface_get_arrays(1)[Mesh.ARRAY_INDEX])).is_equal([0, 1, 2])
	assert_object((mesh.surface_get_material(1) as StandardMaterial3D).albedo_color).is_equal(ObjectMeshes.colour_of("concrete"))


## T-193 Part B: an imported model's materials take the RGBA the reply's `colors` gives them (T-192's `object.mesh`), a see-through one
## included; a material without one keeps the library's colour.
func test_a_model_material_takes_the_colour_the_backend_sends() -> void:
	var meshes := ObjectMeshes.new()
	var envelope := _reply({"materials": ["steel", "paint", "glass"], "colors": {"paint": [0.8, 0.2, 0.1, 1.0], "glass": [0.2, 0.4, 0.6, 0.5]}}, {
		"positions": PackedVector3Array([Vector3.ZERO, Vector3.RIGHT, Vector3.UP, Vector3.BACK]),
		"normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP]),
		"indices": PackedInt32Array([0, 1, 2, 0, 2, 3, 1, 2, 3]),
		"material": PackedByteArray([0, 0, 1, 0, 2, 0]),
	})
	var mesh := meshes.build(envelope)
	assert_int(mesh.get_surface_count()).is_equal(3)
	assert_object((mesh.surface_get_material(0) as StandardMaterial3D).albedo_color).is_equal(ObjectMeshes.colour_of("steel"))
	var paint := mesh.surface_get_material(1) as StandardMaterial3D
	assert_object(paint.albedo_color).is_equal(Color(0.8, 0.2, 0.1, 1.0))
	assert_int(paint.transparency).is_equal(BaseMaterial3D.TRANSPARENCY_DISABLED)
	var glass := mesh.surface_get_material(2) as StandardMaterial3D
	assert_object(glass.albedo_color).is_equal(Color(0.2, 0.4, 0.6, 0.5))
	assert_int(glass.transparency).is_equal(BaseMaterial3D.TRANSPARENCY_ALPHA)


## The Objects group leaves the Layers panel with the editor that defined it, even when the editor's world was freed first (batch 7
## CI: a later suite still found the group defined).
func test_the_objects_group_leaves_with_the_editor_even_after_its_world() -> void:
	var world := SubViewport.new()
	add_child(world)
	var editor := LibraryEditor.new()
	add_child(editor)
	editor.setup(null, world, null)
	assert_bool(_objects_layer_defined()).is_true()
	world.free()
	editor.free()
	assert_bool(_objects_layer_defined()).append_failure_message("the Objects group stayed in Session.layers()").is_false()


func _objects_layer_defined() -> bool:
	for layer: Dictionary in Session.layers().layers():
		var layer_id := String(layer["layer_id"])
		if layer_id == LibraryEditor.LAYER_ID or layer_id.begins_with(ObjectLayer.KIND_LAYER_PREFIX):
			return true
	return false


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)


## One `object.instances` reply of the mast's pole: its group is at `origin`, its row is relative to it.
func _instances(origin: Array) -> IpcEnvelope:
	return _reply({"revision": 1, "groups": [{"mesh_key": "steel_pole", "tile": [0, 0], "origin": origin, "first": 0, "count": 1,
		"object_ids": ["mast-1"]}]}, {"transforms": PackedFloat32Array(_row(10.0, 1.0, -5.0))})


## A group's node sits at its origin less the render origin, so a layer built after a shift places every group where its rows go (T-233).
func test_a_group_node_sits_at_its_origin_less_the_render_origin() -> void:
	Origin.shift_to(512.0, 0.0, -512.0)
	_set_state(_two_masts_and_trees())
	var layer := _layer()
	await layer.refresh()
	assert_int(layer.group_count()).is_greater(0)
	for group: Dictionary in layer.groups():
		var origin: PackedFloat64Array = group["origin"]
		var node: Node3D = group["node"]
		assert_vector(node.position).is_equal_approx(Origin.local_of(origin), Vector3(1e-4, 1e-4, 1e-4))


## A group built before a shift is moved by it: the node is registered with Origin, so a later shift re-places it (T-233).
func test_a_group_node_is_re_placed_by_a_shift_after_it_was_built() -> void:
	_set_state(_two_masts_and_trees())
	var layer := _layer()
	await layer.refresh()
	assert_int(layer.group_count()).is_greater(0)
	Origin.shift_to(512.0, 0.0, -512.0)
	for group: Dictionary in layer.groups():
		var origin: PackedFloat64Array = group["origin"]
		var node: Node3D = group["node"]
		assert_vector(node.position).is_equal_approx(Origin.local_of(origin), Vector3(1e-4, 1e-4, 1e-4))


## A group is moved when a reply gives it another origin, even with the same rows: the layer compares the origin as well as the rows.
func test_a_group_whose_origin_changes_is_moved_even_when_its_rows_do_not() -> void:
	var listed := {"objects": [{"id": "mast-1", "ref": MAST, "placement": {"kind": "world", "e": 0.0, "n": 0.0, "h": 0.0},
		"flags": [], "parameters": {}, "name": "mast-1"}], "generators": []}
	var layer := _layer()
	layer.apply(listed, _instances([0.0, 0.0, 0.0]))
	assert_int(layer.groups().size()).is_equal(1)
	var node: Node3D = layer.groups()[0]["node"]
	assert_vector(node.position).is_equal(Vector3.ZERO)
	layer.apply(listed, _instances([16.0, 0.0, -8.0]))
	assert_int(layer.groups().size()).is_equal(1)
	assert_object(layer.groups()[0]["node"]).is_same(node)
	assert_vector(node.position).is_equal_approx(Vector3(16.0, 0.0, -8.0), Vector3(1e-4, 1e-4, 1e-4))


## A post heading east at (10, 1, -5): its item frame (x forward, y left, z up) in Godot axes, row by row (T-264).
func _post_row() -> Array:
	return [1.0, 0.0, 0.0, 10.0, 0.0, 0.0, 1.0, 1.0, 0.0, -1.0, 0.0, -5.0]


## A post's mesh: a steel pole, a white board 0.06 m thick, 0.5 m wide and 0.4 m high at 1.5 m, and a black cap above it.
func _post_mesh(key: String) -> IpcEnvelope:
	var positions := PackedVector3Array([Vector3(0, 0, 0), Vector3(0.05, 0, 0), Vector3(0, 0, 1.5),
		Vector3(-0.03, -0.25, 1.5), Vector3(0.03, 0.25, 1.9), Vector3(0.03, -0.25, 1.9),
		Vector3(-0.035, -0.25, 1.9), Vector3(0.035, 0.25, 1.96), Vector3(0.035, -0.25, 1.96)])
	return _reply({"key": key, "item": "i", "vertex_count": 9, "index_count": 9, "materials": ["steel", "sign_white", "sign_black"]},
		{"positions": positions, "normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP,
		Vector3.UP, Vector3.UP, Vector3.UP]), "indices": PackedInt32Array([0, 1, 2, 3, 4, 5, 6, 7, 8]),
		"material": PackedByteArray([0, 0, 1, 0, 2, 0])})


func _post_fake(method: String, params: Dictionary) -> IpcEnvelope:
	if method == "object.mesh":
		await get_tree().process_frame
		return _post_mesh(String(params["key"]))
	return await _fake(method, params)


func _post_instances() -> IpcEnvelope:
	return _reply({"revision": 1, "groups": [{"mesh_key": "km_post", "tile": [0, 0], "origin": [0.0, 0.0, 0.0], "first": 0, "count": 1,
		"object_ids": ["post-1"]}]}, {"transforms": PackedFloat32Array(_post_row())})


## T-264 contract 2 (replacing T-261's floating label): a post's `text` is written on both broad faces of its board, turned with the
## post and fitted to the board, once its mesh is in; nothing floats above the post, and the text goes when the text does.
func test_a_posts_text_is_written_on_both_faces_of_its_board_and_drops_when_the_text_goes() -> void:
	var listed := {"objects": [{"id": "post-1", "ref": MAST, "placement": {"kind": "world", "e": 0.0, "n": 0.0, "h": 0.0},
		"flags": [], "parameters": {}, "name": "post-1", "text": "1.2"}], "generators": []}
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_post_fake"), ObjectMeshes.new(Callable(self, "_post_fake")), Callable(self, "_kind_of"))
	layer.apply(listed, _post_instances())
	assert_int(layer.text_count()).is_equal(0)
	await _wait_frames(4)
	var labels := layer.text_labels("post-1")
	assert_int(labels.size()).is_equal(2)
	var tolerance := Vector3(1e-4, 1e-4, 1e-4)
	var front: Label3D = labels[0]
	var back: Label3D = labels[1]
	for label: Label3D in [front, back]:
		assert_str(label.text).is_equal("1.2")
		assert_int(label.billboard).is_equal(BaseMaterial3D.BILLBOARD_DISABLED)
		assert_bool(label.double_sided).is_false()
		assert_vector(label.basis.y).is_equal_approx(Vector3.UP, tolerance)
		assert_float(label.pixel_size * ObjectLayer.TEXT_FONT_PX).is_less_equal(0.4)
		assert_float(label.pixel_size * ObjectLayer.TEXT_FONT_PX * ObjectLayer.GLYPH_WIDTH_SHARE * 3.0).is_less_equal(0.5)
	var half := 0.03 + ObjectLayer.TEXT_GAP_M
	assert_vector(front.position).is_equal_approx(Vector3(10.0 + half, 1.0 + 1.7, -5.0), tolerance)
	assert_vector(front.basis.z).is_equal_approx(Vector3(1.0, 0.0, 0.0), tolerance)
	assert_vector(back.position).is_equal_approx(Vector3(10.0 - half, 1.0 + 1.7, -5.0), tolerance)
	assert_vector(back.basis.z).is_equal_approx(Vector3(-1.0, 0.0, 0.0), tolerance)
	assert_object(layer.text_label("post-1")).is_same(front)
	assert_int(layer.text_count()).is_equal(1)
	(listed["objects"][0] as Dictionary).erase("text")
	layer.apply(listed, _post_instances())
	assert_object(layer.text_label("post-1")).is_null()
	assert_int(layer.text_count()).is_equal(0)


## The board is the largest sign material's box, a post's black cap left out (T-264).
func test_the_board_is_the_box_of_the_largest_sign_material_without_the_cap() -> void:
	var built := ObjectMeshes.new().build(_post_mesh("km_post"))
	assert_bool(built.has_meta(ObjectMeshes.BOARD_META)).is_true()
	var board: AABB = built.get_meta(ObjectMeshes.BOARD_META)
	assert_vector(board.position).is_equal_approx(Vector3(-0.03, -0.25, 1.5), Vector3(1e-5, 1e-5, 1e-5))
	assert_vector(board.size).is_equal_approx(Vector3(0.06, 0.5, 0.4), Vector3(1e-5, 1e-5, 1e-5))
	var plain := ObjectMeshes.new().build(await _fake("object.mesh", {"key": "steel_pole"}))
	assert_bool(plain.has_meta(ObjectMeshes.BOARD_META)).is_false()


## A post placed far from the base point after a shift writes its text where its row goes, less the render origin (T-233, T-264).
func test_a_boards_text_is_placed_through_the_origin_after_a_shift() -> void:
	Origin.shift_to(3000.0, 0.0, -2000.0)
	var listed := {"objects": [{"id": "post-1", "ref": MAST, "placement": {"kind": "world", "e": 0.0, "n": 0.0, "h": 0.0},
		"flags": [], "parameters": {}, "name": "post-1", "text": "12.3"}], "generators": []}
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_post_fake"), ObjectMeshes.new(Callable(self, "_post_fake")), Callable(self, "_kind_of"))
	layer.apply(listed, _post_instances())
	await _wait_frames(4)
	var front := layer.text_label("post-1")
	assert_object(front).is_not_null()
	var expected := Origin.local_of(PackedFloat64Array([10.0 + 0.03 + ObjectLayer.TEXT_GAP_M, 2.7, -5.0]))
	assert_vector(front.position).is_equal_approx(expected, Vector3(1e-3, 1e-3, 1e-3))
