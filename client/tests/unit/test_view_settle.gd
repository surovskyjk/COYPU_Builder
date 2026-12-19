extends GdUnitTestSuite
## The view's settling (T-235 Part A, contract 1): [ViewSettle] over fake sources whose state a test sets, with a frame seam that counts
## frames and a clock seam the test moves, so no test waits for real time. The streaming sources of the scene answer the two methods with
## their own state, and `main.gd` registers each of them.


## A streaming source: settled or not, under a name.
class FakeSource:
	extends RefCounted
	var is_settled := true
	var name := ""

	func _init(source_name: String, start_settled: bool = true) -> void:
		name = source_name
		is_settled = start_settled

	func settled() -> bool:
		return is_settled

	func settle_name() -> String:
		return name


var _settle: ViewSettle
var _frames := 0
var _now_s := 0.0
## Called after each frame with the frame's number: a test changes its sources there.
var _on_frame := Callable()


func before_test() -> void:
	_frames = 0
	_now_s = 0.0
	_on_frame = Callable()
	_settle = auto_free(ViewSettle.new())
	add_child(_settle)
	_settle.use_seams(Callable(self, "_frame"), func() -> float: return _now_s)


func _frame() -> void:
	await get_tree().process_frame
	_frames += 1
	_now_s += 0.1
	if _on_frame.is_valid():
		_on_frame.call(_frames)


func test_a_settled_view_returns_ok_after_two_settled_frames_and_not_one() -> void:
	_settle.register(FakeSource.new("terrain"))
	_settle.register(FakeSource.new("context"))
	var result := await _settle.wait_settled(10.0)
	assert_dict(result).is_equal({"ok": true})
	assert_int(_frames).is_equal(ViewSettle.SETTLED_FRAMES)
	assert_int(ViewSettle.SETTLED_FRAMES).is_equal(2)


## A source that loads again on the second frame (a camera move asks for tiles in the next `_process`) starts the count again.
func test_a_source_that_loads_again_after_one_settled_frame_restarts_the_count() -> void:
	var terrain := FakeSource.new("terrain")
	_settle.register(terrain)
	_on_frame = func(frame: int) -> void:
		if frame == 2:
			terrain.is_settled = false
		elif frame == 3:
			terrain.is_settled = true
	var result := await _settle.wait_settled(10.0)
	assert_bool(bool(result["ok"])).is_true()
	# Frame 1 settled, frame 2 loading, frames 3 and 4 settled: the state is read after each frame's callback.
	assert_int(_frames).is_equal(4)


func test_it_waits_while_a_source_loads_and_returns_once_it_has_settled_for_two_frames() -> void:
	var context := FakeSource.new("context", false)
	_settle.register(FakeSource.new("terrain"))
	_settle.register(context)
	_on_frame = func(frame: int) -> void:
		if frame == 5:
			context.is_settled = true
	var result := await _settle.wait_settled(10.0)
	assert_bool(bool(result["ok"])).is_true()
	assert_int(_frames).is_equal(6)


func test_a_timeout_names_the_sources_still_loading_in_registration_order() -> void:
	_settle.register(FakeSource.new("terrain", false))
	_settle.register(FakeSource.new("track"))
	_settle.register(FakeSource.new("basemap", false))
	var result := await _settle.wait_settled(1.0)
	assert_bool(bool(result["ok"])).is_false()
	assert_array(result["pending"]).is_equal(["terrain", "basemap"])
	assert_float(_now_s).is_greater_equal(1.0)
	assert_float(_now_s).is_less(1.25)


func test_pending_and_settled_follow_the_sources() -> void:
	var terrain := FakeSource.new("terrain", false)
	var objects := FakeSource.new("objects")
	_settle.register(terrain)
	_settle.register(objects)
	assert_bool(_settle.settled()).is_false()
	assert_array(Array(_settle.pending())).is_equal(["terrain"])
	terrain.is_settled = true
	assert_bool(_settle.settled()).is_true()
	assert_array(Array(_settle.pending())).is_empty()


func test_a_source_registered_twice_counts_once_and_one_without_the_methods_is_refused() -> void:
	var terrain := FakeSource.new("terrain")
	assert_bool(_settle.register(terrain)).is_true()
	assert_bool(_settle.register(terrain)).is_true()
	assert_bool(_settle.register(RefCounted.new())).is_false()
	assert_int(_settle.sources().size()).is_equal(1)
	_settle.unregister(terrain)
	assert_array(_settle.sources()).is_empty()


## A base map layer is freed with its source: it leaves the list by itself, also when it is only queued for deletion.
func test_a_freed_or_queued_source_leaves_the_list() -> void:
	var layer: BaseMapLayer = BaseMapLayer.new()
	add_child(layer)
	_settle.register(layer)
	var corridor := TrackCorridor.new()
	add_child(corridor)
	_settle.register(corridor)
	assert_int(_settle.sources().size()).is_equal(2)
	layer.queue_free()
	assert_array(_settle.sources()).is_equal([corridor])
	corridor.free()
	assert_array(_settle.sources()).is_empty()
	assert_bool(_settle.settled()).is_true()


func test_the_not_settled_failure_carries_its_key_and_the_sources_titles() -> void:
	var failure := ViewSettle.not_settled(["terrain", "basemap", "swept"])
	assert_bool(bool(failure["ok"])).is_false()
	assert_str(String(failure["key"])).is_equal("output.not_settled")
	assert_str(String((failure["args"] as Dictionary)["names"])).is_equal("terrain, base map, platform sections")
	assert_str(String(failure["message"])).is_equal("The view did not settle in time; still loading: terrain, base map, platform sections")
	assert_array(failure["pending"]).is_equal(["terrain", "basemap", "swept"])


## Every streaming source of the scene answers the two methods from its own state, freshly made (nothing loading) as settled.
func test_each_streaming_source_answers_the_two_methods_with_its_name() -> void:
	var expected := {
		"terrain": TerrainField.new(), "context": ContextField.new(), "basemap": BaseMapLayer.new(), "track": TrackCorridor.new(),
		"corridor": CorridorSurfaces.new(), "objects": ObjectLayer.new(), "structures": StructureMeshes.new(),
		"junctions": JunctionLayer.new(), "swept": SweptMeshes.new(),
	}
	for name: String in expected:
		var source: Node = expected[name]
		assert_str(String(source.call("settle_name"))).is_equal(name)
		# The terrain and context fields are not settled before their first listing; the test below covers the terrain.
		if name != "terrain" and name != "context":
			assert_bool(bool(source.call("settled"))).append_failure_message(name).is_true()
		source.free()


## The terrain field is not settled while it shows no tile; for the view's settling, a field with nothing in flight and no terrain to show
## is settled, and one with a listing of tiles is not until it has them.
func test_a_terrain_field_without_terrain_to_show_is_settled_for_the_view() -> void:
	var field := TerrainField.new()
	auto_free(field)
	assert_bool(field.settled()).is_false()
	assert_bool(ViewSettle.terrain_settled(field)).is_true()
	_settle.register(field)
	assert_bool(_settle.settled()).is_true()
	field.set("_revision", 3)
	field.set("_lists", {0: {}, 1: {}})
	assert_bool(ViewSettle.terrain_settled(field)).is_true()
	field.set("_lists", {0: {Vector2i(0, 0): {"edge_m": 500.0}}})
	assert_bool(ViewSettle.terrain_settled(field)).is_false()
	assert_array(Array(_settle.pending())).is_equal(["terrain"])
	field.set("_lists", {})
	field.set("_pending", {Vector3i(0, 0, 0): true})
	assert_bool(ViewSettle.terrain_settled(field)).is_false()


## T-235 B, contract 9: a selected tile that has nothing to load (listed, but it built no mesh or was refused) counts as done for the
## view, so the view settles with the camera over a place outside the terrain's extent; a selected tile still to fetch does not.
func test_a_selected_terrain_tile_with_nothing_to_load_counts_as_settled_for_the_view() -> void:
	var field := TerrainField.new()
	auto_free(field)
	var camera: Camera3D = auto_free(Camera3D.new())
	var shown := Vector3i(1, 0, 0)
	var empty := Vector3i(0, 3, 4)
	var tile: TerrainTile = auto_free(TerrainTile.new())
	field.set("_revision", 2)
	field.set("_camera", camera)
	field.set("_relist_wanted", false)
	field.set("_imagery_relist_wanted", false)
	field.set("_lists", {0: {Vector2i(3, 4): {"edge_m": 250.0}}, 1: {Vector2i(0, 0): {"edge_m": 500.0}}})
	field.set("_imagery_lists", {})
	var selected: Array[Vector3i] = [shown, empty]
	field.set("_selected", selected)
	field.set("_tiles", {shown: tile})
	assert_bool(ViewSettle.terrain_settled(field)).append_failure_message("a tile still to fetch").is_false()
	field.set("_failed", {empty: true})
	assert_bool(ViewSettle.terrain_settled(field)).is_true()
	assert_array(field.empty_selected()).is_equal([empty])
	# the field's own `settled()` still waits for every selected tile, as the capture driver's terrain wait expects
	assert_bool(field.settled()).is_false()
	field.set("_pending", {Vector3i(0, 2, 4): true})
	assert_bool(ViewSettle.terrain_settled(field)).append_failure_message("a fetch in flight").is_false()


## The track corridor counts its builds in flight: it is not settled while one waits for its frames.
func test_the_track_corridor_is_not_settled_while_a_build_runs() -> void:
	var corridor := TrackCorridor.new()
	add_child(corridor)
	auto_free(corridor)
	corridor.set("_building", 1)
	assert_bool(corridor.settled()).is_false()
	corridor.set("_building", 0)
	assert_bool(corridor.settled()).is_true()


func test_the_base_map_layer_is_not_settled_while_a_page_is_in_flight() -> void:
	var layer := BaseMapLayer.new()
	auto_free(layer)
	layer.set("_loading", 2)
	assert_bool(layer.settled()).is_false()
	layer.set("_loading", 0)
	assert_bool(layer.settled()).is_true()


## `main.gd` registers the source fields it builds and the layers of the editors by name, then every node of the scene with the two methods,
## and every one that enters later (the scene-wide check is the live test `test_output_live.gd`).
func test_main_registers_every_streaming_source_with_the_view_settle() -> void:
	var text := FileAccess.get_file_as_string("res://scene/main.gd")
	var start := text.find("func wire_output() -> void:")
	assert_int(start).is_greater(0)
	var body := text.substr(start, text.find("\nfunc ", start + 10) - start)
	for source: String in ["_terrain", "_context", "_corridor", "_corridor_editor.surfaces()", "_library_editor.layer()",
			"_structure_editor.meshes()", "_junction_editor.layer()", "_systems_editor.swept()", "_register_settle_sources(self)",
			"get_tree().node_added.connect(_on_node_added_for_settle)"]:
		assert_bool(body.contains(source)).append_failure_message("wire_output does not register %s" % source).is_true()
