extends GdUnitTestSuite
## The Scatter tool (T-193, contract item 3). Clicks add the corners of a polygon in 64-bit (E, N), Enter closes it, the density,
## minimum distance and seed are fields, every change is previewed by `generator.preview` (one in flight, the newest winning), the
## ghost draws the points as sent, and Enter again commits one `generator.create`.

const REF := "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"
## Křovák-sized coordinates: a float32 would lose their centimetres.
const E0 := -742123.456
const N0 := -1043210.987

var _calls: Array = []
var _ghosts: Array = []


func before_test() -> void:
	_calls.clear()
	_ghosts.clear()


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(0.03).timeout
	if method == "generator.create":
		return _reply({"generator_id": "generator-2", "revision": 4, "created": 12})
	var spec: Dictionary = params["spec"]
	var count := int(float(spec["density_per_ha"]) / 10.0)
	var rows := PackedFloat32Array()
	var slots: Array = []
	for index in count:
		rows.append_array([1, 0, 0, float(index), 0, 1, 0, 0.25 * index, 0, 0, 1, float(spec["seed"])])
		slots.append("p%d" % index)
	return _reply({"seq": int(params["seq"]), "slots": slots, "groups": [{"mesh_key": "tree", "first": 0, "count": count}]},
		{"transforms": rows})


func _on_ghost(reply: Dictionary, envelope: IpcEnvelope) -> void:
	_ghosts.append({"reply": reply, "rows": envelope.blobs.get("transforms", PackedFloat32Array())})


func _tool() -> ScatterTool:
	var tool := ScatterTool.new(Callable(self, "_fake"), Callable(self, "_on_ghost"))
	tool.begin({"sha256": REF, "name": "tree_simple"})
	return tool


func _square(tool: ScatterTool) -> void:
	tool.add_corner(E0, N0)
	tool.add_corner(E0 + 100.0, N0)
	tool.add_corner(E0 + 100.0, N0 + 100.0)
	tool.add_corner(E0, N0 + 100.0)


func _wait(seconds: float = 0.15) -> void:
	await get_tree().create_timer(seconds).timeout


func _calls_of(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method)


func test_clicks_add_corners_and_enter_closes_the_polygon() -> void:
	var tool := _tool()
	_square(tool)
	assert_int(tool.corner_count()).is_equal(4)
	assert_object(await tool.enter()).is_null()
	assert_bool(tool.is_closed()).is_true()
	assert_bool(tool.add_corner(E0, N0)).is_false()
	var polygon: Array = tool.spec()["polygon"]
	assert_array(polygon[0]).is_equal([E0, N0])
	assert_array(polygon[2]).is_equal([E0 + 100.0, N0 + 100.0])


func test_a_polygon_of_two_corners_does_not_close() -> void:
	var tool := _tool()
	tool.add_corner(E0, N0)
	tool.add_corner(E0 + 10.0, N0)
	assert_bool(tool.close()).is_false()
	assert_str(tool.message()).is_equal("Click at least three corners of the area.")
	tool.remove_last()
	assert_int(tool.corner_count()).is_equal(1)
	assert_int(_calls.size()).is_equal(0)


func test_the_fields_are_previewed_and_the_newest_wins() -> void:
	var tool := _tool()
	_square(tool)
	tool.close()
	for step in 10:
		tool.set_density(40.0 + 10.0 * step)
		await _wait(0.005)
	tool.set_min_distance(4.5)
	tool.set_seed(17)
	await _wait(0.3)
	var last: Dictionary = _calls_of("generator.preview")[-1]["params"]
	assert_dict(last["spec"]).is_equal({"kind": "scatter", "polygon": tool.spec()["polygon"], "density_per_ha": 130.0,
		"min_distance_m": 4.5, "seed": 17})
	assert_int(tool.loop().max_in_flight()).is_equal(1)
	assert_int(_calls_of("generator.preview").size()).is_less(12)
	var shown: Dictionary = _ghosts[-1]
	var ghost: PlacementGhost = auto_free(PlacementGhost.new())
	add_child(ghost)
	ghost.show_groups(shown["reply"]["groups"], shown["rows"])
	assert_int(ghost.instance_count()).is_equal(13)
	assert_array(Array(ghost.buffer("tree"))).is_equal(Array(shown["rows"] as PackedFloat32Array))


func test_a_field_out_of_range_is_not_taken() -> void:
	var tool := _tool()
	tool.set_density(-1.0)
	tool.set_min_distance(-2.0)
	assert_float(tool.density()).is_equal(ScatterTool.DEFAULT_DENSITY)
	assert_float(tool.min_distance()).is_equal(ScatterTool.DEFAULT_MIN_DISTANCE_M)


func test_enter_again_commits_one_create_with_the_previewed_spec() -> void:
	var tool := _tool()
	_square(tool)
	await tool.enter()
	await _wait()
	var previewed: Dictionary = _calls_of("generator.preview")[-1]["params"]["spec"]
	var envelope := await tool.enter()
	assert_str(envelope.type).is_equal("res")
	var creates := _calls_of("generator.create")
	assert_int(creates.size()).is_equal(1)
	assert_dict(creates[0]["params"]["spec"]).is_equal(previewed)
	assert_str(String(creates[0]["params"]["ref"])).is_equal(REF)
	assert_bool(tool.is_active()).is_false()


func test_esc_cancels_without_a_command() -> void:
	var tool := _tool()
	_square(tool)
	tool.close()
	tool.cancel()
	await _wait()
	assert_int(_ghosts.size()).is_equal(0)
	assert_object(await tool.commit()).is_null()
	assert_int(_calls_of("generator.create").size()).is_equal(0)
