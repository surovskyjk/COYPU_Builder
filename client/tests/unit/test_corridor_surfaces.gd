extends GdUnitTestSuite
## The corridor's surfaces in the 3D view (T-180, contract 2): one chunk group per code `corridor.build` lists, built from
## `corridor.surface_mesh`'s blobs; `top` and `slope` shown and `formation` a layer that starts hidden; a build naming its changed chunks
## refetches only those; a stale corridor is drawn subdued; a fetch that fails leaves the corridor shown as it was.

const DESIGN := "design-s"
const CODES := ["formation", "slope", "top"]

var _calls: Array = []
var _fail_from := -1
var _keys: Array = [0, 1, 2, 3]


func before_test() -> void:
	_calls = []
	_fail_from = -1
	_keys = [0, 1, 2, 3]


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	for code: String in CODES:
		Session.layers().undefine(CorridorSurfaces.layer_of(code))
	Session.layers().undefine(CorridorSurfaces.LAYER_ID)


## One chunk's blobs: a single triangle `index` metres along, tile-local.
static func _blobs(index: int, into: Dictionary) -> void:
	var x := float(index)
	into["vertices_%d" % index] = PackedVector3Array([Vector3(x, 0, 0), Vector3(x + 1, 0, 0), Vector3(x, 0, -1)])
	into["normals_%d" % index] = PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP])
	into["uvs_%d" % index] = PackedFloat32Array([0, 0, 1, 0, 0, 1])
	into["indices_%d" % index] = PackedInt32Array([0, 1, 2])


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params.duplicate()])
	if _fail_from >= 0 and _calls.size() > _fail_from:
		return ChecksFakes.envelope("err", {}, {"code": "E_INTERNAL", "message": "failed"})
	var indices: Array = [params["chunk_index"]] if params.has("chunk_index") else _keys
	var chunks: Array = []
	var reply := ChecksFakes.envelope("res", {})
	for index: Variant in indices:
		chunks.append({"chunk_index": int(index), "station_start": 250.0 * int(index), "station_end": 250.0 * (int(index) + 1),
			"tile_origin": [0.0, 0.0, 0.0], "vertex_count": 3, "index_count": 3})
		_blobs(int(index), reply.blobs)
	reply.result = {"design_id": params["design_id"], "code": params["code"], "revision": 3, "stale": false,
		"chunk_count": _keys.size(), "chunks": chunks}
	return reply


func _surfaces() -> CorridorSurfaces:
	var surfaces := CorridorSurfaces.new()
	add_child(surfaces)
	auto_free(surfaces)
	surfaces.set_request(_request)
	return surfaces


static func _build(changed: Variant) -> Dictionary:
	return {"design_id": DESIGN, "revision": 3, "codes": CODES, "chunk_count": 4, "changed_chunks": changed, "spacing_m": 1.0}


## Contract 2: a first build fetches every chunk of the shown codes, one request per chunk; `top` and `slope` are shown, `formation` is a
## layer that starts hidden and is fetched only when it is shown, and each code has its own material.
func test_a_first_build_fetches_every_chunk_of_the_shown_codes() -> void:
	var surfaces := _surfaces()
	assert_bool(await surfaces.show_build(DESIGN, _build(null))).is_true()
	assert_int(_calls.size()).is_equal(2 * 4)
	for call: Array in _calls:
		assert_str(String(call[0])).is_equal("corridor.surface_mesh")
		assert_bool((call[1] as Dictionary).has("chunk_index")).is_true()
		assert_str(String(call[1]["code"])).is_not_equal("formation")
	for code: String in ["slope", "top"]:
		assert_array(surfaces.chunk_indices(code)).is_equal([0, 1, 2, 3])
	assert_array(surfaces.pending_codes()).is_equal(["formation"])
	assert_bool(surfaces.get_node("Code_top").visible).is_true()
	assert_bool(surfaces.get_node("Code_slope").visible).is_true()
	assert_bool(surfaces.get_node("Code_formation").visible).is_false()
	var top_material := (surfaces.chunk("top", 0).get_node("Mesh") as MeshInstance3D).mesh.surface_get_material(0)
	var slope_material := (surfaces.chunk("slope", 0).get_node("Mesh") as MeshInstance3D).mesh.surface_get_material(0)
	assert_object(top_material).is_same(CorridorSurfaces.material_for("top", false))
	assert_object(slope_material).is_not_same(top_material)
	_calls = []
	Session.layers().set_visible(CorridorSurfaces.layer_of("formation"), true)
	for i in 3:
		await get_tree().process_frame
	assert_int(_calls.size()).is_equal(4)
	assert_array(surfaces.chunk_indices("formation")).is_equal([0, 1, 2, 3])
	assert_array(surfaces.pending_codes()).is_empty()
	assert_bool(surfaces.get_node("Code_formation").visible).is_true()


## Contract 2 and acceptance criterion 3: a rebuild that names its changed chunks refetches exactly those, for every code, and keeps the
## other chunks' nodes as they were.
func test_a_span_local_rebuild_refetches_only_the_named_chunks() -> void:
	var surfaces := _surfaces()
	await surfaces.show_build(DESIGN, _build(null))
	var kept := surfaces.chunk("top", 0)
	var replaced := surfaces.chunk("top", 2)
	_calls = []
	assert_bool(await surfaces.show_build(DESIGN, _build([2, 3]))).is_true()
	assert_int(_calls.size()).is_equal(2 * 2)
	var asked: Array = []
	for call: Array in _calls:
		asked.append("%s/%d" % [(call[1] as Dictionary)["code"], int((call[1] as Dictionary)["chunk_index"])])
	asked.sort()
	assert_array(asked).is_equal(["slope/2", "slope/3", "top/2", "top/3"])
	assert_object(surfaces.chunk("top", 0)).is_same(kept)
	assert_bool(is_instance_valid(replaced)).is_false()
	assert_array(surfaces.chunk_indices("top")).is_equal([0, 1, 2, 3])
	assert_int(surfaces.last_fetched().size()).is_equal(4)
	assert_array(surfaces.pending_codes()).is_equal(["formation"])


## Acceptance criterion 3: a rebuild naming no chunk fetches nothing.
func test_a_rebuild_naming_no_chunk_fetches_nothing() -> void:
	var surfaces := _surfaces()
	await surfaces.show_build(DESIGN, _build(null))
	_calls = []
	assert_bool(await surfaces.show_build(DESIGN, _build([]))).is_true()
	assert_array(_calls).is_empty()


## Contract 2: a stale corridor is drawn with the subdued material until a build replaces it.
func test_a_stale_corridor_is_subdued_until_a_build_replaces_it() -> void:
	var surfaces := _surfaces()
	await surfaces.show_build(DESIGN, _build(null))
	surfaces.set_stale(true)
	var mesh := (surfaces.chunk("top", 1).get_node("Mesh") as MeshInstance3D).mesh
	var stale := mesh.surface_get_material(0) as StandardMaterial3D
	assert_object(stale).is_same(CorridorSurfaces.material_for("top", true))
	assert_float(stale.albedo_color.a).is_less(1.0)
	await surfaces.show_build(DESIGN, _build([1]))
	assert_bool(surfaces.is_stale()).is_false()
	var current := (surfaces.chunk("top", 0).get_node("Mesh") as MeshInstance3D).mesh.surface_get_material(0)
	assert_object(current).is_same(CorridorSurfaces.material_for("top", false))


## Acceptance criterion 4 (the client's part): a fetch that fails leaves the corridor shown exactly as it was, with no part of the new
## build in the tree.
func test_a_failed_fetch_leaves_the_corridor_shown_as_it_was() -> void:
	var surfaces := _surfaces()
	await surfaces.show_build(DESIGN, _build(null))
	surfaces.set_stale(true)
	var before := surfaces.chunk("slope", 3)
	var children := surfaces.get_node("Code_slope").get_child_count()
	_calls = []
	_fail_from = 1
	assert_bool(await surfaces.show_build(DESIGN, _build([3]))).is_false()
	assert_object(surfaces.chunk("slope", 3)).is_same(before)
	assert_int(surfaces.get_node("Code_slope").get_child_count()).is_equal(children)
	assert_bool(surfaces.is_stale()).is_true()
	assert_int(surfaces.revision()).is_equal(3)


## T-205 B: after an edit the chunks keep their keys, so they need not be 0 to count - 1. The build names its keys; a rebuild
## that names one changed key refetches that key of each code, and the chunks of the other keys stay as they were.
func test_chunk_keys_need_not_be_contiguous() -> void:
	_keys = [0, 5, 6, 9]
	var surfaces := _surfaces()
	var build := _build(null)
	build["chunk_keys"] = [0, 5, 6, 9]
	assert_bool(await surfaces.show_build(DESIGN, build)).is_true()
	for code: String in ["slope", "top"]:
		var found := surfaces.chunk_indices(code)
		found.sort()
		assert_array(found).is_equal([0, 5, 6, 9])
	var kept := surfaces.chunk("top", 0)
	_calls = []
	var rebuild := _build([6])
	rebuild["chunk_keys"] = [0, 5, 6, 9]
	assert_bool(await surfaces.show_build(DESIGN, rebuild)).is_true()
	assert_int(_calls.size()).is_equal(2)
	for call: Array in _calls:
		assert_int(int((call[1] as Dictionary)["chunk_index"])).is_equal(6)
	assert_object(surfaces.chunk("top", 0)).is_same(kept)


## T-205 B: an edit gives the chunks it touched new keys and keeps the others. The rebuild fetches only the named new keys, keeps the
## chunks whose keys survive, and drops the ones whose keys are gone; a key that is neither held nor named fetches the whole corridor.
func test_a_rebuild_with_new_keys_fetches_only_the_named_chunks_and_keeps_the_others() -> void:
	var surfaces := _surfaces()
	var first := _build(null)
	first["chunk_keys"] = [0, 1, 2, 3]
	assert_bool(await surfaces.show_build(DESIGN, first)).is_true()
	var kept := surfaces.chunk("top", 3)
	_calls = []
	_keys = [0, 7, 8, 3]
	var rebuild := _build([7, 8])
	rebuild["chunk_keys"] = [0, 7, 8, 3]
	assert_bool(await surfaces.show_build(DESIGN, rebuild)).is_true()
	var fetched: Array = []
	for call: Array in _calls:
		fetched.append(int((call[1] as Dictionary)["chunk_index"]))
	fetched.sort()
	assert_array(fetched).is_equal([7, 7, 8, 8])
	assert_object(surfaces.chunk("top", 3)).is_same(kept)
	var found := surfaces.chunk_indices("top")
	found.sort()
	assert_array(found).is_equal([0, 3, 7, 8])
	_calls = []
	_keys = [0, 7, 9, 3]
	var unknown := _build([7])
	unknown["chunk_keys"] = [0, 7, 9, 3]
	assert_bool(await surfaces.show_build(DESIGN, unknown)).is_true()
	assert_int(_calls.size()).append_failure_message("key 9 is neither held nor named").is_equal(2 * 4)


## The reply of a chunk with no triangle: its info and its tile origin, and no blobs.
func _empty_request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append([method, params.duplicate()])
	var index := int(params["chunk_index"])
	var reply := ChecksFakes.envelope("res", {})
	reply.result = {"design_id": params["design_id"], "code": params["code"], "revision": 3, "stale": false, "chunk_count": 4,
		"chunks": [{"chunk_index": index, "station_start": 250.0 * index, "station_end": 250.0 * (index + 1),
			"tile_origin": [10250.0, 0.0, -1024.0], "vertex_count": 0, "index_count": 0}]}
	return reply


## An empty chunk (T-188: a leg wholly inside its excluded range) keeps its index, and it is placed through `Origin` at its tile origin less
## the render origin, as a chunk with triangles is (T-233).
func test_an_empty_chunk_sits_at_its_tile_origin_less_the_render_origin() -> void:
	Origin.shift_to(10000.0, 0.0, -1000.0)
	var surfaces := _surfaces()
	surfaces.set_request(Callable(self, "_empty_request"))
	assert_bool(await surfaces.show_build(DESIGN, _build(null))).is_true()
	var chunk := surfaces.chunk("top", 0)
	assert_object(chunk).is_not_null()
	assert_vector(chunk.position).is_equal_approx(Vector3(250.0, 0.0, -24.0), Vector3(1e-4, 1e-4, 1e-4))
	assert_bool(Origin.is_placed(chunk)).is_true()


func test_the_finished_ground_lies_under_the_ballast_it_runs_over() -> void:
	for stale: bool in [false, true]:
		var top := CorridorSurfaces.material_for("top", stale)
		assert_bool(top.grow).is_true()
		assert_float(top.grow_amount).is_equal_approx(-CorridorSurfaces.TOP_SINK_M, 1e-6)
		assert_float(CorridorSurfaces.material_for("slope", stale).grow_amount).is_greater(0.0)
