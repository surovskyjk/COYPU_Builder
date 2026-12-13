extends GdUnitTestSuite
## The Place tool (T-193, contract item 1; acceptance criteria 2, 6 and 9). A fake backend answers each request after 50 ms and
## records what it was sent. The pointer's hit goes out as `object.preview` with the snap settings, one in flight, the newest winning;
## the ghost draws the reply's rows as they are; R turns, H cycles the height reference; a click places what the ghost shows, Ctrl
## keeps the tool, Esc cancels.

const REF := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"

var _calls: Array = []
var _latency_sec := 0.05
var _superseded_for := -1
var _drawn: Array = []


func before_test() -> void:
	_calls.clear()
	_drawn.clear()
	_latency_sec = 0.05
	_superseded_for = -1


func _reply(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = blobs
	envelope.error = {}
	return envelope


## The fake backend: a coroutine, as `Backend.request` is. A preview answers a track placement at the pointer's east as the station,
## and one row whose translation is the pointer, so a test can tell the replies apart.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().create_timer(_latency_sec).timeout
	if method == "object.place":
		return _reply({"object_id": "object-1", "guid": "g", "revision": 7, "mesh_keys": ["k1"]})
	var seq := int(params.get("seq", 0))
	# The first preview at or above the mark is superseded: a sequence number follows the clock (T-198), so it is not known before.
	if _superseded_for >= 0 and seq >= _superseded_for:
		_superseded_for = -1
		return _reply({"seq": seq, "superseded": true})
	var pointer: Dictionary = params["pointer"]
	var placement := {"kind": "lrs", "alignment_id": "track-1", "s": float(pointer["e"]), "y": 2.5, "z": 0.0,
		"heading_offset": float(params.get("heading", 0.0))}
	var rows := PackedFloat32Array([1, 0, 0, float(pointer["e"]), 0, 1, 0, 1.25, 0, 0, 1, -float(pointer["n"])])
	return _reply({"seq": seq, "placement": placement, "snap_kind": "track", "height_ref": "top_of_rail", "track_id": "track-1",
		"s": float(pointer["e"]), "y": 2.5, "mesh_keys": ["k1"]}, {"transforms": rows})


func _record(reply: Dictionary, envelope: IpcEnvelope) -> void:
	_drawn.append({"reply": reply, "rows": envelope.blobs.get("transforms", PackedFloat32Array())})


func _tool() -> PlaceTool:
	var tool := PlaceTool.new(Callable(self, "_fake"), Callable(self, "_record"))
	tool.begin({"sha256": REF, "name": "signal_post"})
	return tool


func _previews() -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "object.preview")


func _wait(seconds: float) -> void:
	await get_tree().create_timer(seconds).timeout


func test_the_pointer_is_previewed_with_the_snap_settings() -> void:
	var tool := _tool()
	tool.snap_attach = true
	tool.station_step = 5.0
	tool.set_pointer(100.25, -200.5, 3.0)
	assert_int(_previews().size()).is_equal(1)
	var params: Dictionary = _previews()[0]["params"]
	assert_str(String(params["ref"])).is_equal(REF)
	assert_dict(params["pointer"]).is_equal({"e": 100.25, "n": -200.5, "h": 3.0})
	assert_dict(params["snap"]).is_equal({"track": true, "station_step": 5.0, "offset_step": 0.0, "attach": true, "height_ref": null})
	assert_int(int(params["seq"])).is_greater(0)
	assert_float(float(params["heading"])).is_equal(0.0)


## Mutant "two previews in flight": a loop that sends while one is in flight has two out at once, and this fails.
func test_at_most_one_preview_is_in_flight_and_the_newest_pointer_wins() -> void:
	var tool := _tool()
	for step in 40:
		tool.set_pointer(10.0 + step, 0.0, 0.0)
		await _wait(0.005)
	await _wait(0.2)
	assert_int(tool.loop().max_in_flight()).is_equal(1)
	assert_int(_previews().size()).is_less(40)
	var last: Dictionary = _previews()[-1]["params"]
	assert_float(float(last["pointer"]["e"])).is_equal(49.0)
	assert_float(float(tool.reply()["placement"]["s"])).is_equal(49.0)


func test_the_ghost_gets_each_reply_and_its_rows_as_sent() -> void:
	var tool := _tool()
	tool.set_pointer(12.5, 7.0, 0.0)
	await _wait(0.12)
	assert_int(_drawn.size()).is_equal(1)
	assert_int(tool.ghost_updates()).is_equal(1)
	var rows: PackedFloat32Array = _drawn[0]["rows"]
	assert_array(Array(rows)).is_equal([1.0, 0.0, 0.0, 12.5, 0.0, 1.0, 0.0, 1.25, 0.0, 0.0, 1.0, -7.0])
	var ghost: PlacementGhost = auto_free(PlacementGhost.new())
	add_child(ghost)
	ghost.show_keyed(["k1"], rows)
	assert_array(Array(ghost.buffer("k1"))).is_equal(Array(rows))
	assert_array(Array(ghost.node_of("k1").multimesh.buffer)).is_equal(Array(rows))
	assert_float(ghost.node_of("k1").material_override.albedo_color.a).is_less(1.0)


## The backend coalesces a connection's previews by the newest number it saw, so a tool started after another counts on from it.
func test_the_sequence_rises_across_tools() -> void:
	var first := _tool()
	first.set_pointer(1.0, 0.0, 0.0)
	await _wait(0.12)
	first.end()
	var second := _tool()
	second.set_pointer(2.0, 0.0, 0.0)
	await _wait(0.12)
	assert_int(int(_previews()[1]["params"]["seq"])).is_greater(int(_previews()[0]["params"]["seq"]))
	assert_int(second.ghost_updates()).is_equal(1)


func test_a_superseded_or_stale_reply_is_not_drawn() -> void:
	var tool := _tool()
	_superseded_for = PlacementPreviewLoop._last_seq + 1
	tool.set_pointer(1.0, 0.0, 0.0)
	await _wait(0.12)
	assert_int(_drawn.size()).is_equal(0)
	var next := PlacementPreviewLoop._last_seq + 10
	tool.loop().receive_reply(next + 1, _reply({"seq": next + 1, "placement": {"kind": "world", "e": 5.0, "n": 0.0, "h": 0.0}}))
	tool.loop().receive_reply(next, _reply({"seq": next, "placement": {"kind": "world", "e": 4.0, "n": 0.0, "h": 0.0}}))
	assert_int(_drawn.size()).is_equal(1)
	assert_float(float(tool.reply()["placement"]["e"])).is_equal(5.0)


func test_r_turns_by_15_degrees_and_by_5_with_shift() -> void:
	var tool := _tool()
	tool.set_pointer(1.0, 2.0, 0.0)
	tool.turn(false)
	assert_float(tool.heading()).is_equal_approx(deg_to_rad(15.0), 1e-12)
	tool.turn(true)
	assert_float(tool.heading()).is_equal_approx(deg_to_rad(20.0), 1e-12)
	await _wait(0.2)
	assert_float(float(_previews()[-1]["params"]["heading"])).is_equal_approx(deg_to_rad(20.0), 1e-12)


func test_h_cycles_the_height_reference_and_previews_again() -> void:
	var tool := _tool()
	var seen: Array[String] = []
	for step in PlaceTool.HEIGHT_REFS.size():
		tool.cycle_height()
		seen.append(tool.height_ref)
	assert_array(seen).contains_exactly(["top_of_rail", "formation", "ground", "absolute", ""])
	tool.set_pointer(1.0, 2.0, 0.0)
	tool.cycle_height()
	await _wait(0.2)
	assert_str(String(_previews()[-1]["params"]["snap"]["height_ref"])).is_equal("top_of_rail")


func test_a_click_places_what_the_ghost_shows_and_ends_the_tool() -> void:
	var tool := _tool()
	tool.set_pointer(30.0, 4.0, 0.0)
	await _wait(0.12)
	var envelope := await tool.click(false)
	assert_str(envelope.type).is_equal("res")
	var places := _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "object.place")
	assert_int(places.size()).is_equal(1)
	assert_dict(places[0]["params"]["placement"]).is_equal(tool.reply()["placement"])
	assert_str(String(places[0]["params"]["ref"])).is_equal(REF)
	assert_bool(tool.is_active()).is_false()


func test_ctrl_click_places_and_keeps_the_tool() -> void:
	var tool := _tool()
	tool.set_pointer(30.0, 4.0, 0.0)
	await _wait(0.12)
	await tool.click(true)
	assert_bool(tool.is_active()).is_true()
	tool.set_pointer(36.0, 4.0, 0.0)
	await _wait(0.12)
	await tool.click(true)
	var places := _calls.filter(func(call: Dictionary) -> bool: return call["method"] == "object.place")
	assert_int(places.size()).is_equal(2)
	assert_float(float(places[1]["params"]["placement"]["s"])).is_equal(36.0)


func test_esc_cancels_and_drops_the_replies_in_flight() -> void:
	var tool := _tool()
	tool.set_pointer(30.0, 4.0, 0.0)
	tool.cancel()
	await _wait(0.12)
	assert_int(_drawn.size()).is_equal(0)
	assert_object(await tool.click(false)).is_null()
	assert_int(_calls.filter(func(call: Dictionary) -> bool: return call["method"] == "object.place").size()).is_equal(0)


func test_a_click_before_any_reply_sends_nothing() -> void:
	var tool := _tool()
	assert_object(await tool.click(false)).is_null()
	assert_int(_calls.size()).is_equal(0)


func test_the_readout_shows_the_snap_then_the_track_values_then_the_turn() -> void:
	var lines := PlaceTool.readout_of({"snap_kind": "track", "height_ref": "top_of_rail",
		"placement": {"kind": "lrs", "alignment_id": "t", "s": 13450.0, "y": -3.2, "z": 0.5, "heading_offset": deg_to_rad(15.0)}})
	assert_str(lines[0]).is_equal("Snapped to a track")
	assert_str(lines[1]).is_equal("%s, offset %s, height %s" % [Fmt.station(13450.0), Fmt.length_m(-3.2), Fmt.length_m(0.5)])
	assert_str(lines[2]).is_equal("Turn %s°" % Fmt.number(15.0, 1))
	var world := PlaceTool.readout_of({"snap_kind": "free", "placement": {"kind": "world", "e": -742000.5, "n": -1043000.25, "h": 180.0, "yaw": 0.0}})
	assert_str(world[0]).is_equal("At the pointer")
	assert_str(world[1]).is_equal("E %s, N %s, H %s" % [Fmt.number(-742000.5, 2), Fmt.number(-1043000.25, 2), Fmt.number(180.0, 2)])


## Criterion 6: the pointer of the plan view (an orthographic camera looking down) hits the ground where the perspective view does, so
## the tool sends the same command from both.
func test_the_plan_view_sends_what_the_3d_view_sends() -> void:
	var viewport: SubViewport = auto_free(SubViewport.new())
	viewport.size = Vector2i(800, 600)
	add_child(viewport)
	var perspective := Camera3D.new()
	viewport.add_child(perspective)
	perspective.look_at_from_position(Vector3(40.0, 60.0, 80.0), Vector3(10.0, 0.0, -5.0))
	var plan := Camera3D.new()
	plan.projection = Camera3D.PROJECTION_ORTHOGONAL
	plan.size = 200.0
	viewport.add_child(plan)
	plan.look_at_from_position(Vector3(0.0, 300.0, 0.0), Vector3(0.0, 0.0, 0.0), Vector3.FORWARD)
	var ground := Vector3(12.5, 0.0, -7.25)
	var from_3d: Variant = LibraryEditor.ray_plane_hit(perspective, perspective.unproject_position(ground), 0.0)
	var from_plan: Variant = LibraryEditor.ray_plane_hit(plan, plan.unproject_position(ground), 0.0)
	assert_float(Vector3(from_3d).distance_to(Vector3(from_plan))).is_less(0.01)
	var sent: Array = []
	for hit: Vector3 in [Vector3(from_3d), Vector3(from_plan)]:
		_calls.clear()
		var tool := _tool()
		var plan_at := Origin.plan_of(snappedf(hit.x, 0.05), snappedf(hit.z, 0.05))
		tool.set_pointer(plan_at[0], plan_at[1], 0.0)
		await _wait(0.12)
		await tool.click(false)
		sent.append(_calls.map(func(call: Dictionary) -> String: return call["method"]))
		sent.append(_calls.filter(func(call: Dictionary) -> bool: return call["method"] == "object.place")[0]["params"])
	assert_array(sent[0]).is_equal(sent[2])
	assert_dict(sent[1]).is_equal(sent[3])
