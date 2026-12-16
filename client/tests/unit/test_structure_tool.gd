extends GdUnitTestSuite
## The structures on the client (T-195): the Structure tool picks the station under the pointer on the track and places a structure
## with two clicks, its ghost is the backend's preview, coalesced; the profile draws each pier at its own station; the bands draw the
## Structures row over each range; the Inspector section lists a design's structures; the ribbon has the command on Construct.
##
## The track is a straight synthetic one along Godot x, from station 1000 at x = 0, one row a metre. Replies are fakes.

const _SIZE := Vector2i(800, 600)
const _START := 1000.0
const _ROWS := 601

var _sent: Array[Dictionary] = []
var _replies: Dictionary = {}
var _hold := false


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_hold = false


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	while _hold:
		await get_tree().process_frame
	if _replies.has(method):
		var reply: Variant = _replies[method]
		return reply.call(params) if reply is Callable else reply
	return _envelope("res", {})


func _envelope(type: String, result: Dictionary, error: Dictionary = {}, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = type
	envelope.result = result
	envelope.error = error
	envelope.blobs = blobs
	return envelope


func _table() -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	for i in _ROWS:
		stations.append(_START + float(i))
		positions.append(Vector3(float(i), 0.0, 0.0))
	return AlignmentTable.from_envelope(_envelope("res", {
		"alignment_id": "d", "row_count": _ROWS, "station_start": _START, "station_end": _START + float(_ROWS - 1),
	}, {}, {"station": stations, "position": positions}))


## A tool on the synthetic track, under a camera 100 m above `x`, looking straight down.
func _tool(x: float = 300.0) -> StructureTool:
	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(x, 100.0, 0.0)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	camera.current = true
	var tool := StructureTool.new()
	world.add_child(tool)
	tool.setup(Callable(self, "_fake"), func() -> Camera3D: return camera)
	tool.begin("d", "bridge_beam_spans_max30", _table())
	return tool


## A preview reply with a one-triangle mesh and `spans` equal spans.
func _preview(params: Dictionary) -> IpcEnvelope:
	var blobs := {
		"vertices": PackedVector3Array([Vector3.ZERO, Vector3(1.0, 0.0, 0.0), Vector3(0.0, 0.0, 1.0)]),
		"normals": PackedVector3Array([Vector3.UP, Vector3.UP, Vector3.UP]),
		"indices": PackedInt32Array([0, 2, 1]),
	}
	var result := {
		"seq": params["seq"], "superseded": false,
		"layout": {"kind": "bridge", "s_from": params["s_from"], "s_to": params["s_to"], "spans": [28.0], "warnings": []},
		"mesh": {"origin": [512.0, 0.0, -512.0], "vertex_count": 3, "index_count": 3},
	}
	return _envelope("res", result, {}, blobs)


# --- picking --------------------------------------------------------------------------------------------------------


func test_the_station_nearest_the_pointer_ray_is_refined_between_rows() -> void:
	var stations := PackedFloat32Array([1000.0, 1010.0, 1020.0])
	var positions := PackedVector3Array([Vector3(0.0, 0.0, 0.0), Vector3(10.0, 0.0, 0.0), Vector3(20.0, 0.0, 0.0)])
	var found := StructureTool.nearest_on_track(stations, positions, Vector3(13.25, 50.0, 0.0), Vector3.DOWN)
	assert_float(found.x).is_equal_approx(1013.25, 1e-4)
	assert_float(found.y).is_less(1e-6)
	var behind := StructureTool.nearest_on_track(stations, positions, Vector3(5.0, 50.0, 0.0), Vector3.UP)
	assert_bool(is_nan(behind.x)).is_true()


func test_the_pointer_over_the_track_gives_a_whole_metre_station_and_off_it_none() -> void:
	var tool := _tool(300.0)
	await get_tree().process_frame
	var centre := Vector2(_SIZE) * 0.5
	assert_float(tool.station_at(centre)).is_equal(1300.0)
	assert_bool(is_nan(tool.station_at(centre + Vector2(0.0, 250.0)))).is_true()  # tens of metres beside the track


# --- two clicks, the ghost and Esc ---------------------------------------------------------------------------------------


func test_two_clicks_place_the_structure_over_the_range_and_end_the_tool() -> void:
	var tool := _tool()
	_replies["structure.place"] = _envelope("res", {"structure_id": "s1", "guid": "g", "revision": 3})
	var placed: Array[String] = []
	tool.placed.connect(func(id: String) -> void: placed.append(id))
	assert_object(await tool.click_station(1400.0)).is_null()
	assert_int(tool.step()).is_equal(StructureTool.Step.END)
	await tool.click_station(1100.0)
	var places := _sent.filter(func(item: Dictionary) -> bool: return item["method"] == "structure.place")
	assert_int(places.size()).is_equal(1)
	var params: Dictionary = places[0]["params"]
	assert_dict(params).is_equal({
		"alignment_id": "d", "family": "bridge_beam_spans_max30", "s_from": 1100.0, "s_to": 1400.0,
	})
	assert_array(placed).contains_exactly(["s1"])
	assert_bool(tool.is_active()).is_false()


func test_a_refused_placement_keeps_the_tool_and_its_start() -> void:
	var tool := _tool()
	_replies["structure.place"] = _envelope("err", {}, {"code": "E_BAD_PARAMS", "message": "the range must be longer than 20 m"})
	await tool.click_station(1100.0)
	await tool.click_station(1110.0)
	assert_int(tool.step()).is_equal(StructureTool.Step.END)
	assert_float(tool.start_station()).is_equal(1100.0)
	assert_str(tool.last_sentence()).contains("20 m")


func test_the_ghost_is_the_previews_mesh_and_hovers_while_one_runs_are_coalesced_to_the_newest() -> void:
	var tool := _tool()
	_replies["structure.preview"] = Callable(self, "_preview")
	await tool.click_station(1100.0)
	_hold = true
	tool.hover_station(1200.0)  # in flight
	for s: float in [1210.0, 1220.0, 1230.0, 1240.0]:
		tool.hover_station(s)  # queued: only the newest is kept
	await get_tree().process_frame
	_hold = false
	for i in 10:
		await get_tree().process_frame
	var previews := _sent.filter(func(item: Dictionary) -> bool: return item["method"] == "structure.preview")
	assert_int(previews.size()).is_equal(2)
	assert_float(float(previews[0]["params"]["s_to"])).is_equal(1200.0)
	assert_float(float(previews[1]["params"]["s_to"])).is_equal(1240.0)
	assert_int(int(previews[1]["params"]["seq"])).is_greater(int(previews[0]["params"]["seq"]))
	assert_int(tool.ghost_update_count()).is_equal(2)
	assert_bool(tool.ghost().visible).is_true()
	assert_int((tool.ghost().mesh as ArrayMesh).surface_get_array_len(0)).is_equal(3)
	assert_vector(tool.ghost().position).is_equal(Vector3(512.0, 0.0, -512.0))


func test_a_range_the_family_cannot_take_hides_the_ghost_and_keeps_the_reason() -> void:
	var tool := _tool()
	_replies["structure.preview"] = _envelope("res", {
		"seq": 1, "superseded": false, "layout": null, "mesh": null, "key": "structure.too_short",
		"message": "the range must be longer than 20 m",
	})
	await tool.click_station(1100.0)
	await tool.hover_station(1105.0)
	assert_bool(tool.ghost().visible).is_false()
	assert_str(tool.last_sentence()).contains("20 m")


func test_escape_cancels_the_tool() -> void:
	var tool := _tool()
	var cancelled := [false]
	tool.cancelled.connect(func() -> void: cancelled[0] = true)
	await tool.click_station(1100.0)
	var key := InputEventKey.new()
	key.keycode = KEY_ESCAPE
	key.pressed = true
	tool._input(key)
	assert_bool(tool.is_active()).is_false()
	assert_bool(cancelled[0]).is_true()


# --- meshes ---------------------------------------------------------------------------------------------------------


func test_a_structure_mesh_reply_becomes_an_array_mesh_at_its_origin() -> void:
	var reply := _preview({"seq": 1, "s_from": 1100.0, "s_to": 1400.0})
	var mesh := StructureMeshes.mesh_of(reply.result["mesh"], reply.blobs)
	assert_int(mesh.get_surface_count()).is_equal(1)
	assert_int(mesh.surface_get_array_index_len(0)).is_equal(3)
	assert_vector(StructureMeshes.origin_of(reply.result["mesh"])).is_equal(Vector3(512.0, 0.0, -512.0))
	assert_object(StructureMeshes.mesh_of(null, {})).is_null()


# --- profile, bands, Inspector and ribbon ------------------------------------------------------------------------------


func _bridge_profile_row() -> Dictionary:
	return {
		"id": "s1", "kind": "bridge", "name": "B", "s_from": 1100.0, "s_to": 1400.0, "cleared": [1110.0, 1390.0],
		"soffit": [[1100.0, 197.2], [1250.0, 197.2], [1400.0, 197.2]],
		"piers": [
			{"station": 1138.0, "top_h": 197.2, "bottom_h": 181.0, "ground_h": 185.0},
			{"station": 1166.0, "top_h": 197.2, "bottom_h": null, "ground_h": 184.0},
			{"station": 1194.0, "top_h": 197.2, "bottom_h": null, "ground_h": null},
		],
		"abutments": [[1100.0, 1110.0], [1390.0, 1400.0]], "portals": [], "crown": [], "low_cover": [], "wall_top": [],
	}


func test_the_profile_draws_each_pier_at_its_own_station_and_none_at_the_bridge_start() -> void:
	var marks := ProfilePanel.structure_marks([_bridge_profile_row()])
	var piers := marks.filter(func(mark: Dictionary) -> bool: return mark["item"] == "pier")
	assert_int(piers.size()).is_equal(2)  # the third pier has neither a foot nor ground: it is not drawn
	var first: PackedVector2Array = piers[0]["points"]
	assert_vector(first[0]).is_equal(Vector2(1138.0, 197.2))
	assert_vector(first[1]).is_equal(Vector2(1138.0, 181.0))
	var second: PackedVector2Array = piers[1]["points"]
	assert_vector(second[1]).is_equal(Vector2(1166.0, 184.0))  # down to the ground when it has no foot
	for pier: Dictionary in piers:
		assert_float((pier["points"] as PackedVector2Array)[0].x).is_not_equal(1100.0)
	var soffit := marks.filter(func(mark: Dictionary) -> bool: return mark["item"] == "soffit")
	assert_int((soffit[0]["points"] as PackedVector2Array).size()).is_equal(3)


func test_a_tunnel_draws_its_crown() -> void:
	var tunnel := {"id": "t", "kind": "tunnel", "crown": [[1000.0, 207.0], [1010.0, 207.0]], "piers": []}
	var marks := ProfilePanel.structure_marks([tunnel])
	assert_int(marks.size()).is_equal(1)
	assert_str(String(marks[0]["item"])).is_equal("crown")


func test_the_bands_draw_the_structures_row_over_each_range_with_its_kind() -> void:
	var strip := BandsStrip.new()
	add_child(strip)
	auto_free(strip)
	strip.set_bands({
		"station_from": 1000.0, "station_to": 2000.0, "horizontal": [], "vertical": [], "vpis": [], "cant": [], "ticks": [],
		"chainage_breaks": [], "structures": [{"id": "s1", "kind": "bridge", "name": "B", "s0": 1100.0, "s1": 1400.0, "flags": []}],
	})
	strip.size = Vector2(1056.0, strip.strip_height())
	strip.set_view(Vector2(1000.0, 2000.0), 56.0, 1000.0)
	var bars := strip.structure_bars()
	assert_int(bars.size()).is_equal(1)
	assert_float(bars[0].position.x).is_equal_approx(56.0 + 100.0, 1e-3)
	assert_float(bars[0].end.x).is_equal_approx(56.0 + 400.0, 1e-3)
	assert_bool(strip.band_rect(&"structures").encloses(bars[0])).is_true()
	strip.queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_array(Array(strip.drawn_label_texts())).contains([tr("Bridge")])


func test_the_inspector_section_lists_a_designs_structures_and_asks_to_delete_one() -> void:
	var section := StructureInspectorSection.new()
	add_child(section)
	auto_free(section)
	var asked: Array[String] = []
	section.delete_requested.connect(func(id: String) -> void: asked.append(id))
	section.show_rows([
		{"id": "s1", "kind": "bridge", "family_name": "bridge_beam_spans_max30", "s_from": 1100.0, "s_to": 1400.0, "flags": []},
		{"id": "s2", "kind": "tunnel", "family_name": "tunnel_single_track", "s_from": 1500.0, "s_to": 1700.0,
			"flags": ["structure.station_outside"]},
	])
	assert_int(section.rows().size()).is_equal(2)
	assert_str(StructureInspectorSection.row_text(section.rows()[0])).contains("bridge_beam_spans_max30")
	assert_str(StructureInspectorSection.flag_text(["structure.station_outside"])).is_not_empty()
	section.delete_button("s2").pressed.emit()
	assert_array(asked).contains_exactly(["s2"])


func test_the_ribbon_has_the_structure_command_on_construct_in_its_own_group() -> void:
	var found := {}
	for command: Dictionary in Ribbon.default_commands():
		if command["id"] == Ribbon.CMD_PLACE_STRUCTURE:
			found = command
	assert_str(String(found.get("tab", ""))).is_equal(String(Ribbon.TAB_CONSTRUCT))
	assert_str(String(found.get("group", ""))).is_equal(String(Ribbon.STRUCTURES_GROUP))
	assert_bool(bool(found.get("check", false))).is_true()
	assert_int(Ribbon.GROUP_ORDER.find(Ribbon.STRUCTURES_GROUP)).is_equal(Ribbon.GROUP_ORDER.find(Ribbon.VARIANT_GROUP) + 1)


func test_a_row_a_structure_clears_keeps_its_ground_line_and_reads_no_cut_or_fill() -> void:
	var flags := PackedByteArray([0, ProfilePanel.FLAG_STRUCTURE, ProfilePanel.FLAG_NO_GROUND])
	var ground := PackedFloat64Array([180.0, 181.0, NAN])
	var none := PackedFloat64Array([0.0, 0.0, 0.0])
	var states := ProfilePanel.row_states(flags, ground, PackedFloat64Array([2.0, 0.0, 0.0]), none)
	assert_int(states[1] & ProfilePanel.STATE_GROUND).is_equal(ProfilePanel.STATE_GROUND)
	assert_int(states[1] & ProfilePanel.STATE_CUT).is_equal(0)
	assert_bool(ProfilePanel.structure_flagged(flags, 1)).is_true()
	assert_bool(ProfilePanel.structure_flagged(flags, 0)).is_false()
	assert_bool(ProfilePanel.structure_flagged(flags, 2)).is_false()


func test_the_profile_shades_no_earthworks_where_a_structure_clears_them() -> void:
	var stations := PackedFloat64Array([0.0, 10.0, 20.0, 30.0, 40.0, 50.0])
	var ground := PackedFloat64Array([105.0, 105.0, 105.0, 105.0, 105.0, 105.0])
	var rail := PackedFloat64Array([100.0, 100.0, 100.0, 100.0, 100.0, 100.0])
	var rows := PackedInt32Array([0, 1, 2, 3, 4, 5])
	var plain := PackedByteArray([0, 0, 0, 0, 0, 0])
	assert_int(ProfilePanel.band_runs(stations, ground, plain, rail, 0.5, rows, true).size()).is_equal(1)
	var cleared := PackedByteArray([0, 0, ProfilePanel.FLAG_STRUCTURE, ProfilePanel.FLAG_STRUCTURE, 0, 0])
	var runs := ProfilePanel.band_runs(stations, ground, cleared, rail, 0.5, rows, true)
	assert_int(runs.size()).is_equal(2)
	for polygon: PackedVector2Array in runs:
		for point: Vector2 in polygon:
			assert_bool(point.x <= 10.0 or point.x >= 40.0).append_failure_message("shaded at %s" % point).is_true()


func test_the_station_under_the_pointer_is_the_same_after_a_shift_of_the_render_origin() -> void:
	Origin.shift_to(400.0, 0.0, 0.0)
	var tool := _tool(300.0 - 400.0)
	await get_tree().process_frame
	var centre := Vector2(_SIZE) * 0.5
	assert_float(tool.station_at(centre)).is_equal(1300.0)
	Origin.shift_to(0.0, 0.0, 0.0)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
