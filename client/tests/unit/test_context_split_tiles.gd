extends GdUnitTestSuite
## A models tile answered in parts (T-246): the field asks for every part, merges them into the one tile they make and draws it,
## and a product is picked the same as in the tile answered whole. The answers are synthetic: a test seam on the Session answers
## `context.mesh` part by part, so no backend runs. The render origin is moved a few kilometres for the pick, and put back after.

const _KIND := "models"
const _TX := 4
const _TY := -7
## The anchor of the tile, in Godot axes relative to the base point, and the render origin the pick test moves to.
const _ANCHOR := [2048.0, 3.5, 3584.0]
const _SHIFT := [2100.0, 0.0, 3500.0]
## A product is a flat square of this edge, one per grid cell of this pitch, at a height growing with its index.
const _EDGE_M := 1.0
const _PITCH_M := 2.0
const _ROW := 100

var _parts: Array = []           # Array of {result, blobs}: the answers the seam gives, part by part
var _asked: Array[int] = []      # the parts the field asked for, in order
var _first_answered_ms := -1
var _field: ContextField
var _camera: Camera3D
var _had_base := false
var _saved_base := Vector3.ZERO


func before_test() -> void:
	_parts = []
	_asked = []
	_first_answered_ms = -1
	_had_base = Origin.has_base_point()
	_saved_base = Origin.base_point()
	Origin.set_base_point(0.0, 0.0, 0.0)
	Session.set_context_request_override(Callable(self, "_seam"))


func after_test() -> void:
	Session.set_context_request_override(Callable())
	Origin.shift_to(0.0, 0.0, 0.0)
	if _had_base:
		Origin.set_base_point(_saved_base.x, _saved_base.y, _saved_base.z)
	else:
		Origin.clear_base_point()
	Session.selection().clear()
	await _drop_field()
	Session.set_context_data_sources([] as Array[Dictionary])


## Frees the field and its camera, and lets a frame pass so the field's lanes see it gone.
func _drop_field() -> void:
	if is_instance_valid(_field):
		_field.queue_free()
	if is_instance_valid(_camera):
		_camera.queue_free()
	_field = null
	_camera = null
	await get_tree().process_frame


func _seam(method: String, params: Dictionary) -> Variant:
	if method != "context.mesh":
		return null
	var part := int(params.get("part", 0))
	_asked.append(part)
	var envelope := IpcEnvelope.new()
	envelope.method = method
	if part >= _parts.size():
		envelope.type = "err"
		envelope.error = {"code": "E_BAD_PARAMS", "message": "set in test"}
		envelope.blobs = {}
		return envelope
	envelope.type = "res"
	envelope.result = (_parts[part]["result"] as Dictionary).duplicate(true)
	envelope.blobs = _parts[part]["blobs"]
	if part == 0:
		_first_answered_ms = Time.get_ticks_msec()
	return envelope


# --- synthetic products -----------------------------------------------------------------------------------------------------

## The summary of product `index`.
static func _object(index: int) -> Dictionary:
	return {"id": "p%05d" % index, "global_id": "G%05d" % index, "ifc_class": "IfcWall", "name": "Product %d" % index, "container": []}


## The tile-local centre of product `index`'s square.
static func _centre(index: int) -> Vector3:
	return Vector3(float(index % _ROW) * _PITCH_M + 0.5, 1.0 + float(index) * 0.001, float(index / _ROW) * _PITCH_M + 0.5)


## One answer holding products `indices`: the even ones on `walls`, the odd ones on `slabs` when `two_surfaces`, so a part can lack
## a surface the other part has. `part` and `parts` are the answer's.
static func _answer(indices: Array, part: int, parts: int, two_surfaces: bool = false) -> Dictionary:
	var names: Array[String] = ["walls"]
	if two_surfaces:
		names.append("slabs")
	var arrays := {}
	for surface_name in names:
		arrays[surface_name] = {"positions": PackedVector3Array(), "normals": PackedVector3Array(), "indices": PackedInt32Array(), "ranges": PackedInt32Array([0])}
	var objects: Array = []
	for at in indices.size():
		var index: int = indices[at]
		objects.append(_object(index))
		var own := "slabs" if two_surfaces and index % 2 == 1 else "walls"
		for surface_name in names:
			var entry: Dictionary = arrays[surface_name]
			if surface_name == own:
				var c := _centre(index)
				var base := (entry["positions"] as PackedVector3Array).size()
				var half := _EDGE_M * 0.5
				for corner: Vector3 in [Vector3(-half, 0, -half), Vector3(half, 0, -half), Vector3(half, 0, half), Vector3(-half, 0, half)]:
					entry["positions"].append(c + corner)
					entry["normals"].append(Vector3.UP)
				entry["indices"].append_array(PackedInt32Array([base, base + 2, base + 1, base, base + 3, base + 2]))
			entry["ranges"].append((entry["indices"] as PackedInt32Array).size())
	var surfaces: Array = []
	var blobs := {}
	for surface_name in names:
		var entry: Dictionary = arrays[surface_name]
		if (entry["indices"] as PackedInt32Array).is_empty():
			continue
		surfaces.append({"name": surface_name, "material": "ifc_wall" if surface_name == "walls" else "ifc_slab"})
		blobs["%s.positions" % surface_name] = entry["positions"]
		blobs["%s.normals" % surface_name] = entry["normals"]
		blobs["%s.indices" % surface_name] = entry["indices"]
		blobs["%s.object_ranges" % surface_name] = entry["ranges"]
	var result := {
		"kind": _KIND, "tx": _TX, "ty": _TY, "origin": _ANCHOR, "surfaces": surfaces, "instances": [], "objects": objects,
		"skipped": 0, "thinned": false, "part": part, "parts": parts,
	}
	return {"result": result, "blobs": blobs}


## `count` products split into `parts` answers of consecutive indices.
static func _split(count: int, parts: int, two_surfaces: bool = false) -> Array:
	var answers: Array = []
	var per := ceili(float(count) / float(parts))
	for part in parts:
		answers.append(_answer(range(part * per, mini(count, (part + 1) * per)), part, parts, two_surfaces))
	return answers


## A field in the tree, with its camera over the tile and the tile listed.
func _field_over_tile() -> Vector3i:
	_camera = Camera3D.new()
	add_child(_camera)
	_camera.position = Origin.local_of(Origin.anchor_of(_ANCHOR)) + Vector3(100.0, 50.0, 100.0)
	_field = ContextField.new()
	add_child(_field)
	_field.set_camera(_camera)
	Session.layers().set_visible(_KIND, true)
	var key := ContextField.key_of(_KIND, _TX, _TY)
	_field._listed = {key: {"origin": Vector3(_ANCHOR[0], _ANCHOR[1], _ANCHOR[2]), "edge_m": 512.0, "digest": "d", "extent": []}}
	return key


## Fetches the tile through the field's lane code and waits until it is attached (or `timeout_ms` passes).
func _fetch_and_attach(key: Vector3i, timeout_ms: int = 20000) -> ContextTile:
	await _field._fetch(key)
	var deadline := Time.get_ticks_msec() + timeout_ms
	while _field.tile_at(key) == null and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	await get_tree().process_frame
	return _field.tile_at(key)


# --- the cases ----------------------------------------------------------------------------------------------------------------

func test_merged_parts_keep_every_products_triangles_and_a_part_without_a_surface_gives_empty_ranges() -> void:
	var parts := [_answer([0, 1, 2], 0, 2, true), _answer([4, 6], 1, 2, true)]
	var merged := ContextField.merge_parts(parts.map(func(p: Dictionary) -> Dictionary: return p["result"]), parts.map(func(p: Dictionary) -> Dictionary: return p["blobs"]))
	var result: Dictionary = merged["result"]
	var blobs: Dictionary = merged["blobs"]
	assert_array((result["objects"] as Array).map(func(o: Dictionary) -> String: return o["id"])).is_equal(["p00000", "p00001", "p00002", "p00004", "p00006"])
	assert_array((result["surfaces"] as Array).map(func(s: Dictionary) -> String: return s["name"])).is_equal(["walls", "slabs"])
	assert_int(int(result["parts"])).is_equal(1)
	# walls: products 0, 2 in part 0 and 4, 6 in part 1; slabs: product 1 only, so part 1 adds two empty ranges.
	assert_array(Array(blobs["walls.object_ranges"])).is_equal([0, 6, 6, 12, 18, 24])
	assert_array(Array(blobs["slabs.object_ranges"])).is_equal([0, 0, 6, 6, 6, 6])
	var walls: PackedInt32Array = blobs["walls.indices"]
	assert_int((blobs["walls.positions"] as PackedVector3Array).size()).is_equal(16)
	assert_array(Array(walls.slice(12, 18))).is_equal([8, 10, 9, 8, 11, 10])
	# Every product's triangles sit at its own centre: no part's indices point into another part's vertices.
	var positions: PackedVector3Array = blobs["walls.positions"]
	var ranges: PackedInt32Array = blobs["walls.object_ranges"]
	var ids := [0, 1, 2, 4, 6]
	for object in ids.size():
		for corner in range(ranges[object], ranges[object + 1]):
			var p := positions[walls[corner]]
			assert_float(Vector2(p.x, p.z).distance_to(Vector2(_centre(ids[object]).x, _centre(ids[object]).z))).is_less(_EDGE_M)


## Architect, P4-6 merge: the instance sets' `set` bytes (T-245) are joined end to end with their owners, a part without them gives
## set 0 to its instances, and a tile none of whose parts has them gets none.
func test_merged_parts_join_the_instance_sets_set_bytes_and_a_part_without_them_gives_set_zero() -> void:
	var one := PackedFloat32Array()
	one.resize(12)
	one.fill(0.0)
	var two := one.duplicate()
	two.append_array(one)
	var results := [
		{"objects": [{"id": "a"}, {"id": "b"}], "surfaces": [], "instances": [{"name": "tree", "model": "m"}]},
		{"objects": [{"id": "c"}], "surfaces": [], "instances": [{"name": "tree", "model": "m"}]},
	]
	var with_sets := [
		{"tree.transforms": two, "tree.object_index": PackedInt32Array([0, 1]), "tree.set": PackedByteArray([0, 1])},
		{"tree.transforms": one, "tree.object_index": PackedInt32Array([0])},
	]
	var blobs: Dictionary = ContextField.merge_parts(results, with_sets)["blobs"]
	assert_array(Array(blobs["tree.object_index"])).is_equal([0, 1, 2])
	assert_array(Array(blobs["tree.set"])).is_equal([0, 1, 0])
	var without_sets := [
		{"tree.transforms": two, "tree.object_index": PackedInt32Array([0, 1])},
		{"tree.transforms": one, "tree.object_index": PackedInt32Array([0])},
	]
	assert_bool((ContextField.merge_parts(results, without_sets)["blobs"] as Dictionary).has("tree.set")).is_false()


func test_a_tile_answered_in_two_parts_is_drawn_whole_as_one_tile() -> void:
	_parts = _split(1500, 2)
	var key := _field_over_tile()
	var tile := await _fetch_and_attach(key)
	assert_object(tile).is_not_null()
	assert_array(_asked).is_equal([0, 1])
	assert_int(tile.objects.size()).is_equal(1500)
	assert_str(String(tile.objects[1499]["id"])).is_equal("p01499")
	var walls := tile.surface_named("walls")
	assert_int((walls["positions"] as PackedVector3Array).size()).is_equal(4 * 1500)
	assert_int((walls["indices"] as PackedInt32Array).size()).is_equal(6 * 1500)
	assert_int(tile.mesh_instance("walls").mesh.surface_get_array_index_len(0)).is_equal(6 * 1500)
	assert_int(_field.attached_count()).is_equal(1)
	assert_bool(_field._pending.has(key)).is_false()


func test_a_product_is_picked_the_same_in_the_tile_answered_whole_and_in_parts() -> void:
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	var count := 900
	var probes := [0, 449, 450, 451, 899]
	_parts = [_answer(range(count), 0, 1)]
	var key := _field_over_tile()
	var whole := await _fetch_and_attach(key)
	assert_object(whole).is_not_null()
	var before: Array[String] = []
	for index: int in probes:
		before.append(_picked_id(index))
	await _drop_field()
	_parts = _split(count, 2)
	_asked = []
	key = _field_over_tile()
	var split := await _fetch_and_attach(key)
	assert_array(_asked).is_equal([0, 1])
	var after: Array[String] = []
	for index: int in probes:
		after.append(_picked_id(index))
	assert_array(after).is_equal(before)
	assert_array(before).is_equal(probes.map(func(i: int) -> String: return "p%05d" % i))
	assert_int(split.objects.size()).is_equal(count)


## The id of the product a ray straight down through product `index`'s centre picks, in render space under the moved origin.
func _picked_id(index: int) -> String:
	var from := Origin.local_of(Origin.offset64(Origin.anchor_of(_ANCHOR), _centre(index) + Vector3(0.0, 40.0, 0.0)))
	var hit := _field.pick_ray(from, Vector3.DOWN)
	return String(hit["info"].get("id", "")) if not hit.is_empty() else ""


func test_every_part_after_the_first_answer_is_drawn_within_three_seconds() -> void:
	# The dense tile of the 20 000-box model: 16 876 products in two parts (test_context_mesh_split.py), each a box of 12 triangles.
	var times: Array[float] = []
	for sample in 3:
		_parts = _boxes(16876, 2)
		_asked = []
		var key := _field_over_tile()
		var tile := await _fetch_and_attach(key, 60000)
		assert_object(tile).is_not_null()
		assert_int(tile.objects.size()).is_equal(16876)
		times.append(float(Time.get_ticks_msec() - _first_answered_ms))
		await _drop_field()
	TimingBudget.assert_within_budget(self, times, 3000.0, "drawing a tile's parts after its first answer")


## `count` boxes of 24 vertices and 36 indices on one `walls` surface, in `parts` answers.
static func _boxes(count: int, parts: int) -> Array:
	var cube_corners: Array[Vector3] = []
	var cube_normals: Array[Vector3] = []
	for axis in 3:
		for side: float in [-0.5, 0.5]:
			var normal := Vector3.ZERO
			normal[axis] = signf(side)
			var u := Vector3.ZERO
			u[(axis + 1) % 3] = 0.5
			var v := Vector3.ZERO
			v[(axis + 2) % 3] = 0.5
			for corner: Vector3 in [-u - v, u - v, u + v, -u + v]:
				cube_corners.append(normal * 0.5 + corner)
				cube_normals.append(normal)
	var answers: Array = []
	var per := ceili(float(count) / float(parts))
	for part in parts:
		var first := part * per
		var last := mini(count, first + per)
		var positions := PackedVector3Array()
		var normals := PackedVector3Array()
		var indices := PackedInt32Array()
		var ranges := PackedInt32Array([0])
		var objects: Array = []
		positions.resize((last - first) * 24)
		normals.resize((last - first) * 24)
		indices.resize((last - first) * 36)
		for at in last - first:
			var index := first + at
			objects.append(_object(index))
			var c := _centre(index)
			for corner in 24:
				positions[at * 24 + corner] = c + cube_corners[corner]
				normals[at * 24 + corner] = cube_normals[corner]
			for face in 6:
				var base := at * 24 + face * 4
				var write := at * 36 + face * 6
				indices[write] = base
				indices[write + 1] = base + 1
				indices[write + 2] = base + 2
				indices[write + 3] = base
				indices[write + 4] = base + 2
				indices[write + 5] = base + 3
			ranges.append((at + 1) * 36)
		answers.append({
			"result": {
				"kind": _KIND, "tx": _TX, "ty": _TY, "origin": _ANCHOR, "surfaces": [{"name": "walls", "material": "ifc_wall"}],
				"instances": [], "objects": objects, "skipped": 0, "thinned": false, "part": part, "parts": parts,
			},
			"blobs": {"walls.positions": positions, "walls.normals": normals, "walls.indices": indices, "walls.object_ranges": ranges},
		})
	return answers
