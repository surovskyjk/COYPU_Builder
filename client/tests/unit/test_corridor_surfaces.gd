extends GdUnitTestSuite
## The corridor's surfaces in the 3D view (T-180, contract 2): one chunk group per code `corridor.build` lists, built from
## `corridor.surface_mesh`'s blobs; `top` and `slope` shown and `formation` a layer that starts hidden; a build naming its changed chunks
## refetches only those; a stale corridor is drawn subdued; a fetch that fails leaves the corridor shown as it was.

const DESIGN := "design-s"
const CODES := ["formation", "slope", "top"]

var _calls: Array = []
var _fail_from := -1


func before_test() -> void:
	_calls = []
	_fail_from = -1


func after_test() -> void:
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
	var indices: Array = [params["chunk_index"]] if params.has("chunk_index") else [0, 1, 2, 3]
	var chunks: Array = []
	var reply := ChecksFakes.envelope("res", {})
	for index: Variant in indices:
		chunks.append({"chunk_index": int(index), "station_start": 250.0 * int(index), "station_end": 250.0 * (int(index) + 1),
			"tile_origin": [0.0, 0.0, 0.0], "vertex_count": 3, "index_count": 3})
		_blobs(int(index), reply.blobs)
	reply.result = {"design_id": params["design_id"], "code": params["code"], "revision": 3, "stale": false, "chunk_count": 4,
		"chunks": chunks}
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
