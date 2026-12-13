extends GdUnitTestSuite
## The swept meshes of the rule generators (T-198, contract item 5; mutant 5). A fake backend answers `object.list`, `object.instances`
## and `generator.mesh`. A platform generator's section is drawn from its `generator.mesh` chunk as received: the vertex buffer is the
## blob, the triangles are the blob's, the node stands at the chunk's tile origin; the straight instance of the section stays in the
## object layer for picking and the Inspector, but no MultiMesh draws it. Other generators are not fetched. A refresh rebuilds only a
## chunk that changed.

const SHA_PLATFORM := "d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1d1"
const SHA_CATENARY := "c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1"
const SECTION := "5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e"

var _calls: Array = []
var _generators: Array = []
var _objects: Array = []
var _vertices := PackedVector3Array()
var _origin := [512.0, 180.0, -1024.0]


func before_test() -> void:
	_calls.clear()
	_generators = [_generator("gen-p", SHA_PLATFORM)]
	_objects = [_object("obj-p", "gen-p", "platform@rail-1")]
	_vertices = _ring(0.0)
	_origin = [512.0, 180.0, -1024.0]


static func _generator(generator_id: String, rule: String) -> Dictionary:
	return {"id": generator_id, "guid": "g", "name": generator_id, "ref": rule, "definition": "layout", "parameters": {}, "flags": [],
		"spec": {"kind": "rule", "rule": rule, "inputs": {"tracks": [{"design": "rail-1", "s_from": 100.0, "s_to": 300.0}], "side": 1}}}


static func _object(object_id: String, generator_id: String, slot: String) -> Dictionary:
	return {"id": object_id, "guid": "o", "name": object_id, "ref": SECTION, "definition": "item", "generator": generator_id, "slot": slot,
		"placement": {"kind": "lrs", "alignment_id": "rail-1", "s": 100.0, "y": 1.7, "z": 0.55, "heading_offset": 0.0}, "parameters": {},
		"flags": []}


## Two rings of a swept section, curved: values a client could not reproduce from the straight instance.
static func _ring(shift: float) -> PackedVector3Array:
	return PackedVector3Array([
		Vector3(1.7 + shift, 0.55, 0.0), Vector3(5.7, 0.55, 0.013), Vector3(5.7, -0.3, 0.013), Vector3(1.7, -0.3, 0.0),
		Vector3(1.69, 0.551, -2.0), Vector3(5.66, 0.556, -2.011), Vector3(5.66, -0.294, -2.011), Vector3(1.69, -0.299, -2.0),
	])


static func _indices() -> PackedInt32Array:
	return PackedInt32Array([0, 4, 1, 1, 4, 5, 1, 5, 2, 2, 5, 6, 2, 6, 3, 3, 6, 7])


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"object.list":
			return _reply({"objects": _objects.duplicate(true), "generators": _generators.duplicate(true)})
		"object.instances":
			var ids: Array = _objects.map(func(object: Dictionary) -> String: return object["id"])
			var rows := PackedFloat32Array()
			for index in ids.size():
				rows.append_array(PackedFloat32Array([1, 0, 0, 1.7 + index, 0, 1, 0, 0.55, 0, 0, 1, -100.0]))
			return _reply({"revision": 2, "groups": [{"mesh_key": "section_key", "first": 0, "count": ids.size(), "object_ids": ids}]},
				{"transforms": rows})
		"generator.mesh":
			if String(params["id"]) != "gen-p":
				var refused := IpcEnvelope.new()
				refused.type = "err"
				refused.error = {"code": "bad_params", "key": "generator.no_swept_mesh", "message": "no", "args": {}}
				return refused
			var normals := PackedVector3Array()
			for vertex in _vertices:
				normals.append(Vector3.UP)
			return _reply({"generator_id": "gen-p", "revision": 2, "materials": ["concrete"], "chunks": [{"chunk_index": 0,
				"tile_origin": _origin, "vertex_count": _vertices.size(), "index_count": 18, "object_id": "obj-p", "slot": "platform@rail-1"}]},
				{"vertices_0": _vertices, "normals_0": normals, "uvs_0": PackedFloat32Array(), "indices_0": _indices(),
				"material_0": PackedByteArray([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])})
		"object.mesh":
			return _reply({"key": params["key"], "materials": ["concrete"]}, {"positions": PackedVector3Array([Vector3.ZERO, Vector3.UP, Vector3.LEFT]),
				"normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]), "indices": PackedInt32Array([0, 1, 2]),
				"material": PackedByteArray([0, 0])})
	return _reply({})


func _kind_of(rule: String) -> String:
	return "platform" if rule == SHA_PLATFORM else "catenary"


func _setup() -> Array:
	var meshes := ObjectMeshes.new(Callable(self, "_fake"))
	var layer: ObjectLayer = auto_free(ObjectLayer.new())
	add_child(layer)
	layer.setup(Callable(self, "_fake"), meshes)
	var swept: SweptMeshes = auto_free(SweptMeshes.new())
	add_child(swept)
	swept.setup(Callable(self, "_fake"), layer, meshes, Callable(self, "_kind_of"))
	return [layer, swept]


func _settle(swept: SweptMeshes) -> void:
	for frame in 20:
		await get_tree().process_frame
		if not swept.is_refreshing():
			break
	await get_tree().process_frame


func _mesh_calls() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "generator.mesh")


## Criterion 2 (the client half) and mutant 5: the section is drawn from `generator.mesh`, not from its straight instance.
func test_a_platform_is_drawn_from_its_swept_mesh_as_received() -> void:
	var pair := _setup()
	var layer: ObjectLayer = pair[0]
	var swept: SweptMeshes = pair[1]
	await layer.refresh()
	await _settle(swept)
	assert_int(_mesh_calls().size()).is_equal(1)
	var node := swept.node_of("obj-p")
	assert_object(node).is_not_null()
	# The vertex buffer is the blob, bit for bit, and the node stands at the tile origin.
	assert_array(Array(swept.vertex_buffer("obj-p"))).is_equal(Array(_vertices))
	assert_vector(node.position).is_equal(Vector3(512.0, 180.0, -1024.0))
	var arrays := node.mesh.surface_get_arrays(0)
	assert_array(Array(arrays[Mesh.ARRAY_INDEX] as PackedInt32Array)).is_equal(Array(_indices()))
	# The straight instance is kept for picking and the Inspector, and no MultiMesh draws it.
	assert_bool(layer.is_drawn_elsewhere("obj-p")).is_true()
	assert_int(layer.rows_of("obj-p").size()).is_equal(0)
	assert_int(layer.transforms_of("obj-p").size()).is_equal(1)
	assert_dict(layer.object("obj-p")).is_not_empty()
	assert_bool(node.is_visible_in_tree()).is_true()


func test_another_generator_is_not_fetched_and_its_objects_stay_in_the_layer() -> void:
	_generators = [_generator("gen-c", SHA_CATENARY)]
	_objects = [_object("obj-c", "gen-c", "mast@rail-1:0")]
	var pair := _setup()
	var layer: ObjectLayer = pair[0]
	var swept: SweptMeshes = pair[1]
	await layer.refresh()
	await _settle(swept)
	assert_array(_mesh_calls()).is_empty()
	assert_int(swept.chunk_count()).is_equal(0)
	assert_int(layer.rows_of("obj-c").size()).is_equal(12)


func test_an_unchanged_chunk_keeps_its_node_and_a_changed_one_is_rebuilt() -> void:
	var pair := _setup()
	var layer: ObjectLayer = pair[0]
	var swept: SweptMeshes = pair[1]
	await layer.refresh()
	await _settle(swept)
	var node := swept.node_of("obj-p")
	var builds := swept.build_count()
	await layer.refresh()
	await _settle(swept)
	assert_int(swept.build_count()).is_equal(builds)
	assert_object(swept.node_of("obj-p")).is_same(node)
	_vertices = _ring(0.25)
	await layer.refresh()
	await _settle(swept)
	assert_int(swept.build_count()).is_equal(builds + 1)
	assert_array(Array(swept.vertex_buffer("obj-p"))).is_equal(Array(_vertices))


func test_a_deleted_generator_frees_its_mesh() -> void:
	var pair := _setup()
	var layer: ObjectLayer = pair[0]
	var swept: SweptMeshes = pair[1]
	await layer.refresh()
	await _settle(swept)
	assert_int(swept.chunk_count()).is_equal(1)
	_generators = []
	_objects = []
	await layer.refresh()
	await _settle(swept)
	assert_int(swept.chunk_count()).is_equal(0)
	assert_bool(layer.is_drawn_elsewhere("obj-p")).is_false()
