extends GdUnitTestSuite
## The drainage in the app (T-330, contract 8): the request the Draw… tool makes of its points, a node put on a link, the scene of
## `drainage.scene` placed through a render origin kilometres from the base point, the pick of one element of a group, the layer and
## X-ray, the table with its copy, the Inspector's section with its live ghost, the section's drawing, and the ribbon with the group
## added. The backend is a mock.

const ORIGIN := Vector3(-2500.0, 0.0, 4000.0)
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const DESIGN := "design-a"
const PIPE := "part-pipe"
const WIDE := "part-wide"
const DITCH := "part-ditch"
const MANHOLE := "part-manhole"
const HEADWALL := "part-headwall"
## The least width of the timeline while a run is on it (test_drainage_live.gd holds the real one to it).
const TIMELINE_W := 650.0
const TABLE_MS := 100.0

var _calls: Array = []
var _snap := {}
var _refuse := false
var _no_ground := false
var _empty := false
var _straightened: Array = []
var _many := false


func before_test() -> void:
	_calls.clear()
	_snap = {}
	_refuse = false
	_no_ground = false
	_empty = false
	_straightened = []
	_many = false
	Fmt.set_decimal_separator("")
	Origin.clear_base_point()
	Origin.shift_to(ORIGIN.x, ORIGIN.y, ORIGIN.z)


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.selection().clear()
	Session.view().set_mode(ViewState.REALISTIC)
	Session.layers().undefine(DrainageMeshes.LAYER_ID)


static func _part(sha: String, form: String, part_name: String, parameters: Dictionary) -> Dictionary:
	return {"name": part_name, "title": part_name, "sha256": sha, "form": form, "description": "", "source": "builtin", "parameters": parameters}


static func _parts() -> Array:
	return [
		_part(PIPE, "pipe", "pipe_300", {"inner_diameter_m": 0.3, "wall_m": 0.015}), _part(WIDE, "pipe", "pipe_500", {"inner_diameter_m": 0.5, "wall_m": 0.02}),
		_part(DITCH, "ditch", "ditch_trapezoid", {"bottom_width_m": 0.4, "depth_m": 0.5}),
		_part(MANHOLE, "manhole", "manhole_1000", {"inner_diameter_m": 1.0}), _part(HEADWALL, "outfall", "outfall_headwall", {"headwall_width_m": 2.0}),
	]


static func _node(id: String, node_name: String, kind: String, s: float, invert: Variant) -> Dictionary:
	return {"id": id, "guid": "", "status": "new", "e": s, "n": 3.5, "datum": 200.0, "invert": invert, "top": 199.5 if invert != null else null,
		"surface": 199.5, "depth": null if invert == null else 199.5 - float(invert), "reason": "" if invert != null else "no_corridor",
		"node": {"kind": kind, "id": id, "name": node_name, "part": MANHOLE if kind == "manhole" else "", "parameters": {}, "alignment_id": DESIGN, "s": s,
			"y": 3.5, "e": 0.0, "n": 0.0, "invert": {"from": "track", "value": -2.0}, "top": {"from": "surface", "value": 0.0}, "receives": ""}}


static func _link(id: String, link_name: String, from: String, to: String, gradient: Variant) -> Dictionary:
	return {"id": id, "guid": "", "status": "new", "length_m": 50.0, "invert_from": 198.0, "invert_to": 197.75, "gradient": gradient, "depth_min": 1.5,
		"depth_max": 1.75, "reason": "",
		"link": {"kind": "pipe", "from_id": from, "to_id": to, "id": id, "name": link_name, "part": PIPE, "parameters": {"wall_m": 0.03}, "course": "straight",
			"points": [], "drop_from_m": 0.0, "drop_to_m": 0.0, "side": "", "structure_id": ""}}


func _list() -> Dictionary:
	var reply := {"revision": 1, "parts": _parts(), "nodes": [], "links": [], "systems": [], "ditch_ends": [], "issues": [], "not_checked": []}
	if _empty:
		return reply
	reply["nodes"] = [_node("n-1", "MH1", "manhole", 100.0, 198.0), _node("n-2", "MH2", "manhole", 150.0, 197.75), _node("n-3", "J1", "joint", 200.0, null)]
	reply["links"] = [_link("k-1", "P1", "n-1", "n-2", 5.0), _link("k-2", "P2", "n-2", "n-3", null)]
	if _many:
		for index in 12:
			reply["nodes"].append(_node("m-%d" % index, "MH%d" % (index + 10), "manhole", 300.0 + index, 1198.0))
			reply["links"].append(_link("l-%d" % index, "P%d" % (index + 10), "m-%d" % index, "m-%d" % ((index + 1) % 12), -112.5))
			reply["links"][-1]["length_m"] = 9999.9
	reply["ditch_ends"] = [{"alignment_id": DESIGN, "side": "L", "s": 400.0, "y": 6.0, "e": 400.0, "n": 6.0, "invert": 198.5}]
	reply["issues"] = [{"message": {"key": "", "args": {}, "message": "The water of P1 has no way out."}, "node_id": "", "link_id": "k-1", "alignment_id": DESIGN,
		"s_from": 100.0, "s_to": 150.0}]
	return reply


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	if _refuse and method in ["drainage.add_path", "drainage.set_node", "drainage.set_link", "drainage.insert_node", "drainage.delete", "drainage.from_sections"]:
		var error := ChecksFakes.envelope("err", {})
		error.error = {"code": "E_BAD_PARAMS", "message": "Refused.", "key": "", "args": {}}
		return error
	match method:
		"drainage.list":
			return ChecksFakes.envelope("res", _list())
		"drainage.scene":
			return _scene()
		"drainage.preview":
			return _preview(params)
		"structure.list":
			return ChecksFakes.envelope("res", {"structures": [{"id": "c-1", "name": "Culvert 1", "kind": "culvert"}, {"id": "b-1", "name": "Bridge", "kind": "bridge"}]})
		"object.preview":
			return ChecksFakes.envelope("res", _snap)
		"drainage.add_path":
			return ChecksFakes.envelope("res", {"node_ids": ["n-1", "n-2"], "link_ids": ["k-1"], "revision": 2})
		"drainage.insert_node":
			return ChecksFakes.envelope("res", {"node_id": "n-2", "link_id": "k-2", "revision": 2})
		"drainage.delete":
			return ChecksFakes.envelope("res", {"ids": params["ids"], "straightened": _straightened, "revision": 2})
		"drainage.from_sections":
			return ChecksFakes.envelope("res", {"ids": ["k-1"], "revision": 2})
	return ChecksFakes.envelope("res", {"id": "k-1", "ids": [], "revision": 2})


## The preview answers the ground at 205 m, the invert of a node given over it as a height, and one ghost.
func _preview(params: Dictionary) -> IpcEnvelope:
	var reply := _scene()
	var nodes: Array = []
	for node: Dictionary in params.get("nodes", []):
		var level: Dictionary = node["invert"]
		if level["from"] == "surface":
			if _no_ground:
				return ChecksFakes.envelope("res", {"seq": params.get("seq", 0), "superseded": false, "nodes": [], "links": [], "groups": [],
					"error": {"key": "drainage.no_ground", "args": {}, "message": "no ground is known"}})
			node = node.merged({"invert": {"from": "absolute", "value": 205.0 + float(level["value"])}}, true)
		nodes.append({"id": node["id"], "node": node, "e": node.get("e", 0.0), "n": node.get("n", 0.0), "surface": 205.0, "invert": 190.0, "top": 205.0, "depth": 15.0})
	var links: Array = []
	for link: Dictionary in params.get("links", []):
		links.append({"id": link["id"], "link": link, "length_m": 12.0, "invert_from": 190.5, "invert_to": 190.0, "gradient": 41.7})
	reply.result.merge({"seq": params.get("seq", 0), "superseded": false, "nodes": nodes, "links": links, "error": null})
	return reply


## A ditch of one element, and pipes of two: a triangle each, 100 m apart in the second group.
static func _scene() -> IpcEnvelope:
	var reply := ChecksFakes.envelope("res", {})
	var groups := [
		{"kind": "ditch", "origin": [ORIGIN.x, 1.0, ORIGIN.z], "vertex_count": 3, "index_count": 3, "elements": [{"id": "k-3", "first_index": 0, "index_count": 3}]},
		{"kind": "pipe", "origin": [ORIGIN.x + 200.0, 1.0, ORIGIN.z], "vertex_count": 6, "index_count": 6,
			"elements": [{"id": "k-1", "first_index": 0, "index_count": 3}, {"id": "k-2", "first_index": 3, "index_count": 3}]},
		{"kind": "arrow", "origin": [ORIGIN.x + 200.0, 1.0, ORIGIN.z], "vertex_count": 3, "index_count": 3,
			"elements": [{"id": "k-1", "first_index": 0, "index_count": 3}]},
	]
	var corner := PackedVector3Array([Vector3.ZERO, Vector3(1, 0, 0), Vector3(0, 0, 1)])
	for index in groups.size():
		var vertices := corner.duplicate()
		var indices := PackedInt32Array([0, 1, 2])
		if index == 1:
			for point in corner:
				vertices.append(point + Vector3(100, 0, 0))
			indices.append_array([3, 4, 5])
		var normals := PackedVector3Array()
		normals.resize(vertices.size())
		normals.fill(Vector3.UP)
		reply.blobs["vertices_%d" % index] = vertices
		reply.blobs["normals_%d" % index] = normals
		reply.blobs["indices_%d" % index] = indices
	reply.result = {"revision": 1, "groups": groups}
	return reply


func _editor() -> DrainageEditor:
	var view: SubViewport = auto_free(SubViewport.new())
	add_child(view)
	var editor: DrainageEditor = auto_free(DrainageEditor.new())
	add_child(editor)
	editor.setup(null, view, null)
	editor.set_request_override(_request)
	editor.set_designs_override([{"alignment_id": DESIGN, "name": "Main", "design": true}])
	return editor


func _sent(method: String) -> Array:
	return _calls.filter(func(entry: Dictionary) -> bool: return entry["method"] == method).map(func(entry: Dictionary) -> Dictionary: return entry["params"])


func _stop(e: float, n: float, track := "", s := 0.0, y := 0.0, id := "", ditch := false, depth := 1.5, kind := "manhole") -> Dictionary:
	return DrainageDrawTool.stop_at(e, n, 200.0, track, s, y, id, ditch).merged({"depth": depth, "node_kind": kind,
		"node_part": MANHOLE if kind == "manhole" else ""})


func test_a_pipe_has_a_manhole_at_each_point_and_an_outfall_at_its_end() -> void:
	var tool: DrainageDrawTool = auto_free(DrainageDrawTool.new())
	tool.link_part = PIPE
	tool.last_part = HEADWALL
	var stops: Array[Dictionary] = [_stop(0, 0, "", 0, 0, "n-1"), _stop(50, 0, DESIGN, 50.0, 3.5, "", false, 1.8), _stop(90, 0, DESIGN, 90.0, 5.0, "", true),
		_stop(120, -40, "", 0, 0, "", false, 2.4)]
	var made := tool.draft(stops)
	var nodes: Array = made["nodes"]
	var links: Array = made["links"]
	assert_int(nodes.size()).is_equal(3)
	assert_dict(nodes[0]).contains_key_value("kind", "manhole").contains_key_value("alignment_id", DESIGN).contains_key_value("s", 50.0) \
		.contains_key_value("invert", {"from": "track", "value": -1.8})
	assert_dict(nodes[1]).contains_key_value("invert", {"from": "ditch", "value": 0.0})
	assert_dict(nodes[2]).contains_key_value("kind", "outfall").contains_key_value("part", HEADWALL).contains_key_value("e", 120.0) \
		.contains_key_value("invert", {"from": "surface", "value": -2.4})
	assert_array(links.map(func(link: Dictionary) -> Array: return [String(link["from_id"]).get_slice("/", 0), String(link["to_id"]).get_slice("/", 0)])).is_equal(
		[["n-1", "new-1"], ["new-1", "new-2"], ["new-2", "new-3"]])
	assert_dict(links[0]).contains_key_value("kind", "pipe").contains_key_value("part", PIPE)


func test_the_corners_of_a_ditch_over_open_ground_are_points_of_one_link() -> void:
	var tool: DrainageDrawTool = auto_free(DrainageDrawTool.new())
	tool.link_kind = "ditch"
	tool.link_part = DITCH
	tool.last_kind = DrainageDrawTool.AS_THE_OTHERS
	var stops: Array[Dictionary] = []
	for at: Vector2 in [Vector2(0, 0), Vector2(50, 0), Vector2(90, 10), Vector2(120, -40)]:
		stops.append(_stop(at.x, at.y, "", 0.0, 0.0, "", false, 0.5, "joint"))
	var made := tool.draft(stops)
	assert_int((made["nodes"] as Array).size()).is_equal(2)
	assert_array(made["nodes"].map(func(node: Dictionary) -> String: return node["kind"])).is_equal(["joint", "joint"])
	assert_int((made["links"] as Array).size()).is_equal(1)
	assert_dict(made["links"][0]).contains_key_value("points", [[50.0, 0.0], [90.0, 10.0]]).contains_key_value("course", "straight")


func test_the_tool_previews_its_draft_sends_one_path_and_keeps_the_points_when_it_is_refused() -> void:
	var editor := _editor()
	await editor.start_drawing()
	assert_bool(editor.tool().is_active()).is_true()
	assert_str(editor.tool().link_part).is_equal(PIPE)
	assert_str(editor.tool().node_part).is_equal(MANHOLE)
	for at: float in [100.0, 150.0]:
		editor.tool().depth_m = at / 100.0
		_snap = {"seq": 1, "snap_kind": "track", "track_id": DESIGN, "s": at, "y": 3.5}
		editor.tool().set_pointer(at, 3.5, 200.0)
		assert_bool(editor.tool().click()).is_true()
	assert_bool(editor.tool().click()).override_failure_message("the same point twice").is_false()
	assert_bool(editor.meshes().ghost_shown()).is_true()
	assert_str(String(editor.tool().rows()["links"][0]["id"])).is_equal("path-0")
	_refuse = true
	await editor.finish_path()
	assert_int(editor.tool().stops().size()).is_equal(2)
	_refuse = false
	await editor.finish_path()
	assert_bool(editor.tool().is_active()).is_false()
	assert_bool(editor.meshes().ghost_shown()).is_false()
	var sent: Array = _sent("drainage.add_path")
	assert_int(sent.size()).is_equal(2)
	assert_array(sent[1]["nodes"].map(func(node: Dictionary) -> float: return node["invert"]["value"])).override_failure_message(
		"each point keeps the depth of its click").is_equal([-1.0, -1.5])
	assert_str(Session.selection().id()).is_equal("k-1")


func test_a_point_on_open_ground_takes_its_depth_from_the_ground_the_backend_answers() -> void:
	var editor := _editor()
	await editor.start_drawing()
	for at: Vector2 in [Vector2(500, 0), Vector2(520, 0)]:
		_snap = {"seq": 1, "snap_kind": "none", "track_id": null, "s": null, "y": null}
		editor.tool().set_pointer(at.x, at.y, 200.0)
		editor.tool().click()
	await get_tree().process_frame
	await editor.finish_path()
	var sent: Array = _sent("drainage.add_path")
	for node: Dictionary in sent[0]["nodes"]:
		assert_dict(node).contains_key_value("invert", {"from": "absolute", "value": 203.5})


func test_a_point_where_no_ground_is_known_is_refused_with_the_reason() -> void:
	_no_ground = true
	var editor := _editor()
	await editor.start_drawing()
	for at: Vector2 in [Vector2(500, 0), Vector2(520, 0)]:
		_snap = {"seq": 1, "snap_kind": "none", "track_id": null, "s": null, "y": null}
		editor.tool().set_pointer(at.x, at.y, 200.0)
		editor.tool().click()
	assert_bool(editor.meshes().ghost_shown()).is_false()
	assert_str(editor.tool().error_text()).contains("ground")
	await editor.finish_path()
	assert_array(_sent("drainage.add_path")).is_empty()
	assert_int(editor.tool().stops().size()).is_equal(2)


func test_a_culvert_is_drawn_through_a_structure_the_project_has() -> void:
	var editor := _editor()
	await editor.start_drawing()
	var kind := editor.card_fields()["kind"] as OptionButton
	kind.select(DrainageText.DRAWN_KINDS.find("culvert"))
	kind.item_selected.emit(kind.selected)
	assert_str(editor.tool().structure_id).is_equal("c-1")
	assert_str(editor.tool().node_kind).is_equal("joint")
	var made := editor.tool().draft([_stop(0, 0), _stop(12, 0)] as Array[Dictionary])
	assert_dict(made["links"][0]).contains_key_value("structure_id", "c-1").contains_key_value("part", "")


func test_a_click_on_a_link_puts_a_node_there_and_the_path_goes_on_from_it() -> void:
	var editor := _editor()
	await editor.start_drawing()
	editor._hovered_link = {"id": "k-1", "at": Origin.local_of(Origin.to_base64(120.0, 3.5, 198.0))}
	assert_bool(await editor.insert_on_link()).is_true()
	var sent: Dictionary = _sent("drainage.insert_node")[0]
	assert_str(String(sent["link_id"])).is_equal("k-1")
	assert_array([snappedf(float(sent["e"]), 0.001), snappedf(float(sent["n"]), 0.001)]).override_failure_message(
		"the point of the click, for the backend to place").is_equal([120.0, 3.5])
	assert_bool(sent.has("at_m")).is_false()
	assert_dict(sent["node"]).contains_key_value("kind", "manhole")
	assert_str(String(editor.tool().stops()[0]["id"])).is_equal("n-2")


## A press after a quick move can come before any motion: what lies under the press counts, not what the pointer met before.
func test_a_press_reads_the_link_under_it_and_not_the_one_the_pointer_left() -> void:
	var editor := _editor()
	var view := editor.meshes().get_parent() as SubViewport
	await editor.start_drawing()
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 20.0
	view.size = Vector2i(400, 400)
	view.add_child(camera)
	camera.look_at_from_position(Vector3(200.2, 50.0, 0.2), Vector3(200.2, 0.0, 0.2), Vector3.FORWARD)
	camera.make_current()
	var on_pipe := camera.unproject_position(Vector3(200.2, 1.0, 0.2))
	var motion := InputEventMouseMotion.new()
	motion.position = on_pipe
	editor.handle_world_event(motion)
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = on_pipe + Vector2(0.0, 150.0)
	editor.handle_world_event(press)
	assert_array(_sent("drainage.insert_node")).override_failure_message("the pointer had left the pipe").is_empty()
	press.position = on_pipe
	editor.handle_world_event(press)
	var sent: Array = _sent("drainage.insert_node")
	assert_int(sent.size()).is_equal(1)
	assert_str(String(sent[0]["link_id"])).is_equal("k-1")
	var placed := Origin.from_render(Vector3(200.2, 1.0, 0.2))
	assert_float(float(sent[0]["e"])).is_equal_approx(placed[0], 0.01)
	assert_float(float(sent[0]["n"])).is_equal_approx(placed[1], 0.01)


## The ends of the corridors' ditches cost a read of every corridor, so only the tool, which snaps to them, asks for them.
func test_only_the_drawing_tool_asks_for_the_ends_of_the_ditches() -> void:
	var editor := _editor()
	await editor.refresh()
	assert_array(_sent("drainage.list")).is_equal([{}])
	await editor.start_drawing()
	await editor.refresh()
	assert_array(_sent("drainage.list").slice(1)).is_equal([{"ditch_ends": true}, {"ditch_ends": true}])
	editor.tool().cancel()
	await editor.refresh()
	assert_dict(_sent("drainage.list")[-1]).is_empty()


func test_a_joined_link_that_lost_a_corner_is_named() -> void:
	var editor := _editor()
	await editor.refresh()
	var said: Array[String] = []
	var listen := func(text: String) -> void: said.append(text)
	EventBus.status_message.connect(listen)
	await editor.delete_element("n-2", true)
	_straightened = ["k-1"]
	await editor.delete_element("n-2", true)
	EventBus.status_message.disconnect(listen)
	assert_str(said[0]).is_equal("Deleted. Undo brings it back.")
	assert_str(said[1]).contains("P1").contains("no longer passes this point")


func test_the_scene_is_placed_and_what_lies_in_the_ground_shows_with_its_layer_or_in_xray() -> void:
	var editor := _editor()
	await editor.refresh()
	var meshes := editor.meshes()
	var below := meshes.get_node("Underground")
	assert_int(meshes.get_node("Above").get_child_count()).is_equal(1)
	assert_int(below.get_child_count()).is_equal(2)
	assert_vector((below.get_child(0) as Node3D).position).is_equal_approx(Vector3(200.0, 1.0, 0.0), Vector3.ONE * 0.001)
	assert_bool(meshes.underground_shown()).is_false()
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, true)
	assert_bool(meshes.underground_shown()).is_true()
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, false)
	Session.view().set_mode(ViewState.XRAY)
	assert_bool(meshes.underground_shown()).is_true()
	_empty = true
	await editor.refresh()
	assert_array(meshes.groups()).is_empty()
	assert_bool(Session.layers().layers().any(func(layer: Dictionary) -> bool: return layer["layer_id"] == DrainageMeshes.LAYER_ID)).is_false()


func test_a_ray_picks_one_element_of_a_group_and_the_selection_is_marked() -> void:
	var editor := _editor()
	await editor.refresh()
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, true)
	var down := Vector3.DOWN
	assert_str(String(editor.meshes().pick_ray(Vector3(200.2, 10.0, 0.2), down)["id"])).is_equal("k-1")
	var second := editor.meshes().pick_ray(Vector3(300.2, 10.0, 0.2), down)
	assert_str(String(second["id"])).is_equal("k-2")
	assert_bool(bool(second["on_top"])).is_true()
	assert_float(float(second["t"])).is_equal_approx(9.0, 0.001)
	assert_str(String(editor.meshes().pick_ray(Vector3(0.2, 10.0, 0.2), down)["id"])).is_equal("k-3")
	assert_dict(editor.meshes().pick_ray(Vector3(250.0, 10.0, 0.2), down)).is_empty()
	var picked := editor.pick(Vector3(300.2, 10.0, 0.2), down)
	(picked["select"] as Callable).call()
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_DRAINAGE))
	assert_bool(editor.meshes().highlighted()).is_true()
	Session.selection().clear()
	assert_bool(editor.meshes().highlighted()).is_false()
	# With the layer off nothing in the ground is met.
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, false)
	assert_dict(editor.meshes().pick_ray(Vector3(300.2, 10.0, 0.2), down)).is_empty()


## Inside the train nothing without a depth test is drawn, whatever asks for it, and it is as it was after it; the layer is left alone.
func test_inside_the_train_nothing_buried_is_drawn_and_the_layer_keeps_its_state() -> void:
	var editor := _editor()
	await editor.refresh()
	var meshes := editor.meshes()
	editor.select_element("k-1")
	var overlays := func() -> Array:
		return meshes.find_children("*", "MeshInstance3D", true, false).filter(func(node: MeshInstance3D) -> bool:
			return (node.material_override as StandardMaterial3D).no_depth_test and node.is_visible_in_tree())
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, true)
	var drawn: int = overlays.call().size()
	assert_int(drawn).is_greater(2)
	editor.set_inside_train(true)
	assert_array(overlays.call()).is_empty()
	assert_bool((meshes.get_node("Above") as Node3D).is_visible_in_tree()).is_true()
	Session.view().set_mode(ViewState.XRAY)
	await editor.refresh()
	assert_array(overlays.call()).override_failure_message("a refresh or X-ray brought it back").is_empty()
	Session.view().set_mode(ViewState.REALISTIC)
	assert_bool(_layer_on()).is_true()
	editor.set_inside_train(false)
	assert_int(overlays.call().size()).is_equal(drawn)
	editor.set_inside_train(true)
	Session.layers().set_visible(DrainageMeshes.LAYER_ID, false)
	editor.set_inside_train(false)
	assert_bool(meshes.underground_shown()).override_failure_message("switched off meanwhile").is_false()
	await editor.start_drawing()
	assert_bool(editor.tool().visible).is_true()
	editor.set_inside_train(true)
	assert_bool(editor.tool().visible).is_false()
	editor.set_inside_train(false)
	assert_bool(editor.tool().visible).is_true()
	editor.tool().cancel()
	editor.set_inside_train(false)
	assert_bool(editor.tool().visible).is_false()


static func _layer_on() -> bool:
	return Session.layers().layers().any(func(layer: Dictionary) -> bool: return layer["layer_id"] == DrainageMeshes.LAYER_ID and bool(layer["visible"]))


## An issue names a design, a link or a node: the element is the last of them the network has. A node without a place is looked for where
## its links go on.
func test_the_element_of_an_issue_and_its_place() -> void:
	var editor := _editor()
	var list := _list()
	list["nodes"].append(_node("n-4", "MH4", "manhole", 0.0, null).merged({"e": null, "n": null, "reason": "lost_track"}, true))
	list["nodes"].append(_node("n-5", "MH5", "manhole", 0.0, null).merged({"e": null, "n": null, "reason": "lost_track"}, true))
	list["links"].append(_link("k-4", "P4", "n-2", "n-4", null))
	editor.set_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		return ChecksFakes.envelope("res", list) if method == "drainage.list" else _request(method, params))
	await editor.refresh()
	assert_str(editor.element_in([DESIGN, "k-2"])).is_equal("k-2")
	assert_str(editor.element_in(["n-4"])).is_equal("n-4")
	assert_str(editor.element_in([DESIGN, "gone"])).is_empty()
	var link := editor.place_of("k-1")
	assert_float(float(link["size_m"])).is_equal_approx(50.0, 0.01)
	var middle := Origin.to_base64(125.0, 3.5, 199.5)
	assert_float(Origin.length64(Origin.diff64(link["at"], middle))).is_less(0.01)
	var second := Origin.to_base64(150.0, 3.5, 199.5)
	for id: String in ["n-2", "n-4", "k-4"]:
		assert_float(Origin.length64(Origin.diff64(editor.place_of(id)["at"], second))).override_failure_message(id).is_less(0.01)
	assert_dict(editor.place_of("n-5")).is_empty()


func test_the_network_is_drawn_as_far_as_the_drawing_distance_lets_it() -> void:
	DrawDistance.reset()
	var editor := _editor()
	await editor.refresh()
	var drawn: Array[Node] = editor.meshes().find_children("*", "MeshInstance3D", true, false)
	assert_array(drawn).is_not_empty()
	for limit_m: int in [DrawDistance.FULL_M, 1000]:
		DrawDistance.use(DrawDistance.VIEW, limit_m)
		get_tree().call_group(DrawDistance.FOLLOWERS, &"follow_draw_distance")
		for instance: MeshInstance3D in drawn:
			assert_float(instance.visibility_range_end).is_equal_approx(DrawDistance.limit(DrainageMeshes.FAR_M), 1e-3)
	assert_float(DrawDistance.limit(DrainageMeshes.FAR_M)).is_less(DrainageMeshes.FAR_M)
	DrawDistance.reset()


func test_the_table_lists_levels_and_falls_a_dash_for_what_is_not_known_and_copies_itself() -> void:
	var editor := _editor()
	await editor.refresh()
	var table := editor.table()
	var row := table.item_of("k-1")
	assert_array([row.get_text(0), row.get_text(1), row.get_text(2), row.get_text(3), row.get_text(4), row.get_parent().get_text(0)]).is_equal(
		["P1", "198.000", "197.750", "5.0", "50.0", "Pipe, Pipe 300"])
	assert_bool(row.get_parent().is_selectable(0)).override_failure_message("a heading is no element").is_false()
	assert_str(table.item_of("k-2").get_text(3)).is_equal(DrainageText.NONE)
	var joint := table.item_of("n-3")
	assert_array([joint.get_text(1), joint.get_text(2), joint.get_text(3), joint.get_parent().get_text(0)]).is_equal(
		[DrainageText.NONE, DrainageText.NONE, DrainageText.NONE, DrainageText.kind_name("joint")])
	assert_str(joint.get_tooltip_text(1)).contains("corridor")
	var copied: Array[String] = []
	table.set_copy_seam(func(text: String) -> void: copied.append(text))
	table.copy_table()
	var lines := copied[0].split("\n")
	assert_int(lines.size()).is_equal(8)
	assert_int(lines[1].split("\t").size()).is_equal(7)
	assert_str(lines[1]).contains("\tPipe\tPipe 300")
	assert_str(lines[1]).contains("198.000")
	assert_str(table.issue_texts()[0]).contains("no way out")
	joint.select(0)
	assert_str(Session.selection().id()).is_equal("n-3")


func test_the_section_edits_a_link_with_a_live_ghost() -> void:
	var editor := _editor()
	await editor.refresh()
	var host: VBoxContainer = auto_free(VBoxContainer.new())
	add_child(host)
	Session.selection().select(SelectionState.KIND_DRAINAGE, "k-1")
	var section := editor.show_section(host, "k-1")
	assert_str(section.value_text("gradient")).is_equal("5.0 ‰")
	assert_str(section.value_text("invert_to")).is_equal("197.750 m")
	var wall := section.fields()["parameter.wall_m"] as NumberField
	assert_float(wall.value()).is_equal(0.03)
	wall.text = "0.015"
	wall.text_changed.emit("0.015")
	assert_bool(editor.meshes().ghost_shown()).is_true()
	assert_str(section.value_text("gradient")).is_equal("41.7 ‰")
	var draft: Dictionary = _sent("drainage.preview")[0]
	assert_str(String(draft["links"][0]["id"])).is_equal("k-1")
	assert_dict(draft["links"][0]["parameters"]).override_failure_message("the part's own value is no override").is_empty()
	(section.fields()["drop_to_m"] as NumberField).set_value(0.1)
	var part := section.fields()["part"] as OptionButton
	part.select(1)
	part.item_selected.emit(1)
	assert_float((section.fields()["parameter.wall_m"] as NumberField).value()).is_equal(0.02)
	await section.apply_changes()
	var sent: Dictionary = _sent("drainage.set_link")[0]
	assert_dict(sent["link"]).contains_key_value("part", WIDE).contains_key_value("drop_to_m", 0.1).contains_key_value("from_id", "n-1")
	await editor.refresh()
	assert_bool(editor.meshes().ghost_shown()).is_false()


func test_the_section_edits_a_node_and_says_why_a_level_is_not_known() -> void:
	var editor := _editor()
	await editor.refresh()
	var host: VBoxContainer = auto_free(VBoxContainer.new())
	add_child(host)
	var section := editor.show_section(host, "n-3")
	assert_str(section.value_text("invert")).is_equal(DrainageText.NONE)
	section = editor.show_section(host, "n-2")
	(section.fields()["invert.value"] as NumberField).set_value(-2.4)
	var change := section.change()
	assert_str(String(change[0])).is_equal("drainage.set_node")
	assert_dict(change[1]["node"]["invert"]).is_equal({"from": "track", "value": -2.4})
	var asked: Array = []
	section.delete_requested.connect(func(id: String, join: bool) -> void: asked.append([id, join]))
	(section.find_child("Delete", true, false) as Button).pressed.emit()
	assert_array(asked).is_equal([["n-2", true]])
	assert_bool(bool(_sent("drainage.delete")[0]["join"])).is_true()
	var basis := section.fields()["invert.from"] as OptionButton
	basis.select(0)
	basis.item_selected.emit(0)
	assert_dict(section.change()[1]["node"]["invert"]).is_equal({"from": "absolute", "value": float(_list()["nodes"][1]["invert"])})
	_refuse = true
	await section.apply_changes()
	assert_str(section.error_text()).is_equal("Refused.")
	(section.fields()["s"] as NumberField).text = "x"
	(section.fields()["s"] as NumberField).text_changed.emit("x")
	await section.apply_changes()
	assert_str(section.error_text()).contains("number")


func test_the_ditches_of_the_only_design_are_taken_from_its_sections() -> void:
	var editor := _editor()
	await editor.on_command(DrainageGroup.SECTIONS)
	assert_str(String(_sent("drainage.from_sections")[0]["alignment_id"])).is_equal(DESIGN)
	assert_bool(editor.is_table_shown()).is_true()
	editor.set_designs_override([{"alignment_id": "a"}, {"alignment_id": "b"}])
	await editor.on_command(DrainageGroup.SECTIONS)
	assert_int(_sent("drainage.from_sections").size()).override_failure_message("two designs and none selected").is_equal(1)


func test_a_section_draws_the_parts_and_a_pipe_smaller_than_a_pixel_as_a_dot() -> void:
	var canvas: _Canvas = auto_free(_Canvas.new())
	canvas.parts = [
		{"id": "k-1", "name": "P1", "part": "trench", "material": "backfill", "polygon": [[3.0, 9.0], [4.0, 9.0], [4.0, 10.0], [3.0, 10.0]]},
		{"id": "k-1", "name": "P1", "part": "pipe", "material": "pipe", "polygon": [[3.4, 9.1], [3.42, 9.1], [3.41, 9.12]]},
	]
	add_child(canvas)
	canvas.queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(canvas.drawn.size()).is_equal(2)
	assert_int((canvas.drawn[0]["points"] as PackedVector2Array).size()).is_equal(4)
	assert_int((canvas.drawn[1]["points"] as PackedVector2Array).size()).is_equal(0)
	assert_object(DrainageCuts.tint("trench", "backfill")).is_equal(DrainageCuts.TINTS["backfill"])


func test_the_group_gives_the_ribbon_its_commands() -> void:
	var group: DrainageGroup = auto_free(DrainageGroup.new())
	assert_array(group.ribbon_controls().keys()).contains_exactly_in_any_order([&"drainage.draw", &"drainage.sections", &"drainage.table"])
	var chosen: Array[StringName] = []
	group.chosen.connect(func(command: StringName) -> void: chosen.append(command))
	RibbonMenu.press(group.button(DrainageGroup.DRAW))
	assert_array(chosen).is_equal([DrainageGroup.DRAW])


func test_every_word_has_its_name() -> void:
	for kind: String in DrainageText.NODE_KINDS + DrainageText.DRAWN_KINDS + ["section_ditch"]:
		assert_str(DrainageText.kind_name(kind)).is_not_equal(kind)
	for reason: String in ["lost_track", "no_corridor", "no_ditch", "no_culvert"]:
		assert_str(DrainageText.reason_text(reason)).is_not_empty()
	for check: String in DrainageChecks.IDS:
		assert_str(ChecksSession.check_title(check)).append_failure_message(check).is_not_equal(check)
		var item := {"check": check, "key": "check." + check, "args": {"name": "P1", "structure": "Bridge 1", "track": "Main"}, "value": null, "limit": null, "unit": "",
			"message": "english"}
		assert_str(ChecksSession.sentence(item)).append_failure_message(check).is_not_equal("english").not_contains("{")
	assert_str(ChecksSession.value_text({"check": "drainage.runs_back", "value": 0.25, "limit": null, "unit": "m"})).is_equal("0.250 m")
	assert_str(ChecksSession.value_text({"check": "drainage.loop", "value": null, "limit": null, "unit": ""})).is_empty()
	assert_str(ChecksSession.check_title("drainage.gradient")).is_not_equal("drainage.gradient")


class _Canvas:
	extends Control

	var parts: Array = []
	var drawn: Array[Dictionary] = []

	func _draw() -> void:
		drawn = DrainageCuts.draw(self, parts, func(y: float, h: float) -> Vector2: return Vector2(y, 10.0 - h) * 20.0)


func test_a_joint_becomes_an_outfall_and_a_part_with_other_dimensions_is_taken() -> void:
	var editor := _editor()
	await editor.refresh()
	var host: VBoxContainer = auto_free(VBoxContainer.new())
	add_child(host)
	var section := editor.show_section(host, "n-2")
	var kinds := section.fields()["kind"] as OptionButton
	kinds.select(DrainageInspectorSection.NODE_KINDS.find("outfall"))
	kinds.item_selected.emit(kinds.selected)
	await get_tree().process_frame
	assert_bool(section.fields().has("parameter.headwall_width_m")).is_true()
	assert_bool(section.fields().has("parameter.inner_diameter_m")).is_false()
	var node: Dictionary = section.change()[1]["node"]
	assert_dict(node).contains_key_value("kind", "outfall").contains_key_value("part", HEADWALL)
	assert_str(String(node["invert"]["from"])).is_equal("absolute")
	await section.apply_changes()
	assert_str(String(_sent("drainage.set_node")[0]["node"]["kind"])).is_equal("outfall")


func test_a_link_of_one_track_can_run_beside_it() -> void:
	var editor := _editor()
	await editor.refresh()
	var host: VBoxContainer = auto_free(VBoxContainer.new())
	add_child(host)
	var section := editor.show_section(host, "k-1")
	var course := section.fields()["course"] as OptionButton
	course.select(1)
	course.item_selected.emit(1)
	assert_str(String(section.change()[1]["link"]["course"])).is_equal("along")


## At 1280 × 800 every column of the drainage's table is whole, head and cells, in both styles and languages, and only the panel scrolls (T-330).
## With a run on it the timeline asks for [constant TIMELINE_W], which leaves a docked table 310 px, the panel's own scroll bar among them.
func test_every_column_of_the_table_is_whole_in_a_window_1280_wide() -> void:
	var before := TranslationServer.get_locale()
	_many = true
	for preset: StringName in [&"engineering", &"sandbox"]:
		for locale: String in ["en", "cs", "de"]:
			TranslationServer.set_locale(locale)
			var editor := await _docked_table(preset)
			var table := editor.table()
			assert_bool(editor._table_dock.scroll().get_v_scroll_bar().visible).override_failure_message("the panel scrolls").is_true()
			if preset == &"engineering":
				assert_float(editor._table_dock.size.x).is_equal_approx(310.0, 1.0)
			for tree_name: String in ["Links", "Nodes"]:
				var tree := table.find_child(tree_name, true, false) as Tree
				var what := "%s %s %s" % [preset, locale, tree_name]
				for bar: Node in tree.get_children(true).filter(func(child: Node) -> bool: return child is ScrollBar):
					assert_bool((bar as ScrollBar).visible).override_failure_message(what + " scrolls in itself").is_false()
				var end := 0.0
				for column in tree.columns:
					var width := float(tree.get_column_width(column))
					end += width
					assert_float(width).append_failure_message("%s: %s" % [what, tree.get_column_title(column)]).is_greater_equal(_needed(tree, column))
				assert_float(end).append_failure_message(what).is_less_equal(tree.size.x)
	TranslationServer.set_locale(before)


func _docked_table(preset: StringName) -> DrainageEditor:
	get_window().size = Vector2i(1280, 800)
	var host: Control = auto_free(Control.new())
	host.size = Vector2(1280.0, 800.0)
	add_child(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	shell.panel(UiShell.PANEL_TIMELINE).custom_minimum_size.x = TIMELINE_W
	shell.apply_preset(preset)
	var view: SubViewport = auto_free(SubViewport.new())
	add_child(view)
	var editor: DrainageEditor = auto_free(DrainageEditor.new())
	add_child(editor)
	editor.setup(null, view, shell)
	editor.set_request_override(_request)
	await editor.refresh()
	editor.show_table(true)
	for index in 4:
		await get_tree().process_frame
	return editor


## The width that the head of a column and its widest cell take, with the space beside them.
func _needed(tree: Tree, column: int) -> float:
	var title := tree.get_theme_stylebox(&"title_button_normal").get_minimum_size().x
	var needed := title + tree.get_theme_font(&"title_button_font").get_string_size(tree.get_column_title(column), HORIZONTAL_ALIGNMENT_LEFT, -1,
		tree.get_theme_font_size(&"title_button_font_size")).x
	var margins := tree.get_theme_constant(&"inner_item_margin_left") + tree.get_theme_constant(&"inner_item_margin_right") \
		+ tree.get_theme_constant(&"h_separation")
	for heading: TreeItem in tree.get_root().get_children():
		for item: TreeItem in heading.get_children():
			needed = maxf(needed, margins + tree.get_theme_font(&"font").get_string_size(item.get_text(column), HORIZONTAL_ALIGNMENT_LEFT, -1,
				tree.get_theme_font_size(&"font_size")).x)
	return needed


func test_the_numbers_of_the_card_and_the_section_follow_the_language() -> void:
	var before := TranslationServer.get_locale()
	var editor := _editor()  # made before the language is chosen
	await editor.refresh()
	TranslationServer.set_locale("cs")
	editor._depth.propagate_notification(NOTIFICATION_TRANSLATION_CHANGED)
	assert_str(editor._depth.text).is_equal("1,5")
	var host: VBoxContainer = auto_free(VBoxContainer.new())
	add_child(host)
	var section := editor.show_section(host, "k-1")
	var wall := section.fields()["parameter.wall_m"] as NumberField
	assert_str(wall.text).is_equal("0,03")
	for typed: String in ["0,015", "0.02"]:
		wall.text = typed
		wall.text_changed.emit(typed)
		assert_float(wall.value()).is_equal(typed.replace(",", ".").to_float())
	for field: String in section.fields():
		if section.fields()[field] is NumberField:
			assert_str((section.fields()[field] as NumberField).shown_text(0.5)).override_failure_message(field).starts_with("0,5")
	TranslationServer.set_locale(before)


## The lists show all their rows, so the wheel over a row and the choice of an element far down scroll the panel.
func test_the_panel_scrolls_to_the_row_that_is_chosen_and_under_the_wheel() -> void:
	_many = true
	var editor := await _docked_table(&"engineering")
	var scroll := editor._table_dock.scroll()
	assert_int(scroll.scroll_vertical).is_equal(0)
	Session.selection().select(SelectionState.KIND_DRAINAGE, "m-11")
	for index in 3:
		await get_tree().process_frame
	var tree := editor.table().find_child("Nodes", true, false) as Tree
	var row := tree.get_item_area_rect(editor.table().item_of("m-11"))
	var top := tree.global_position.y + row.position.y - scroll.global_position.y
	assert_float(top).is_between(0.0, scroll.size.y - row.size.y)
	var there := scroll.scroll_vertical
	assert_int(there).is_greater(0)
	await editor.refresh()
	assert_int(scroll.scroll_vertical).override_failure_message("a refresh leaves the panel where it is").is_equal(there)
	var wheel := InputEventMouseButton.new()
	wheel.button_index = MOUSE_BUTTON_WHEEL_UP
	wheel.pressed = true
	wheel.factor = 1.0
	wheel.position = scroll.global_position + scroll.size * 0.5
	wheel.global_position = wheel.position
	get_viewport().push_input(wheel)
	assert_int(scroll.scroll_vertical).is_less(there)


## An element chosen while the table is hidden is in sight once the table shows.
func test_a_row_chosen_while_the_table_is_hidden_is_shown_later() -> void:
	_many = true
	var editor := await _docked_table(&"engineering")
	editor.table().visible = false
	editor.table().select("m-11")
	for index in 2:
		await get_tree().process_frame
	assert_int(editor._table_dock.scroll().scroll_vertical).is_equal(0)
	editor.table().visible = true
	for index in 3:
		await get_tree().process_frame
	assert_int(editor._table_dock.scroll().scroll_vertical).is_greater(0)


func test_the_headings_of_the_table_follow_the_theme() -> void:
	var table := (await _docked_table(&"engineering")).table()
	var heading := (table.find_child("Links", true, false) as Tree).get_root().get_child(0)
	var other := Theme.new()
	other.set_color(&"font_color", &"Label", Color.CORAL)
	table.theme = other
	await get_tree().process_frame
	assert_that(heading.get_custom_color(0)).is_equal(Color.CORAL)


## A choice that goes to another row and back within one frame scrolls once, to the row chosen last.
func test_three_choices_in_one_frame_scroll_once_to_the_last() -> void:
	_many = true
	var editor := await _docked_table(&"engineering")
	var scroll := editor._table_dock.scroll()
	var table := editor.table()
	for id: String in ["m-11", "k-1", "m-11"]:
		table.select(id)
	assert_int(_waiting(table)).is_equal(1)
	for index in 3:
		await get_tree().process_frame
	assert_int(_waiting(table)).is_equal(0)
	var tree := table.find_child("Nodes", true, false) as Tree
	var row := tree.get_item_area_rect(table.item_of("m-11"))
	assert_float(tree.global_position.y + row.position.y - scroll.global_position.y).is_between(0.0, scroll.size.y - row.size.y)


## A table that leaves the tree, or is freed, before the frame ends neither scrolls nor fails, and scrolls again once it is back.
func test_a_table_that_leaves_the_tree_before_it_scrolls_is_safe() -> void:
	_many = true
	var scroll: ScrollContainer = auto_free(ScrollContainer.new())
	scroll.size = Vector2(900.0, 200.0)
	add_child(scroll)
	var table := DrainageTable.new()
	scroll.add_child(table)
	table.show_list(_list())
	for index in 3:
		await get_tree().process_frame
	table.select("m-11")
	remove_child(scroll)
	for index in 2:
		await get_tree().process_frame
	assert_int(_waiting(table)).is_equal(0)
	assert_int(scroll.scroll_vertical).is_equal(0)
	add_child(scroll)
	for index in 2:
		await get_tree().process_frame
	table.select("m-10")
	for index in 2:
		await get_tree().process_frame
	assert_int(scroll.scroll_vertical).is_greater(0)
	table.select("k-1")
	table.free()
	await get_tree().process_frame


## How many scrolls of `table` wait for the next frame.
func _waiting(table: DrainageTable) -> int:
	return get_tree().process_frame.get_connections().filter(func(link: Dictionary) -> bool: return (link["callable"] as Callable).get_object() == table).size()


## 200 links and their nodes are listed again after every change, here one that moves a level and adds a link and its manhole.
func test_the_table_of_200_links_is_filled_in_time() -> void:
	var listed := _list()
	for index in 200:
		listed["nodes"].append(_node("m-%d" % index, "MH%d" % (index + 10), "manhole", 300.0 + index, 198.0))
		listed["links"].append(_link("l-%d" % index, "P%d" % (index + 10), "m-%d" % index, "m-%d" % ((index + 1) % 200), 5.0))
	var table := (await _docked_table(&"engineering")).table()
	table.show_list(listed)
	await get_tree().process_frame
	var samples: Array[float] = []
	for index in 12:
		var changed := listed.duplicate(true)
		changed["links"][20]["invert_from"] = 150.0 + index
		changed["nodes"].append(_node("new-%d" % index, "MH%d-new" % (index + 50), "manhole", 300.0, 198.0))
		changed["links"].append(_link("new-link-%d" % index, "P%d-new" % (index + 50), "m-1", "new-%d" % index, 5.0))
		var started := Time.get_ticks_usec()
		table.show_list(changed)
		await get_tree().process_frame
		samples.append((Time.get_ticks_usec() - started) / 1000.0)
		assert_str(table.item_of(changed["links"][20]["id"]).get_text(1)).is_equal(Fmt.number(150.0 + index, 3))
		assert_object(table.item_of("new-link-%d" % index)).is_not_null()
		assert_object(table.item_of("new-link-%d" % (index - 1))).is_null()
	TimingBudget.assert_within_budget(self, samples, TABLE_MS, "a table of 200 links filled and laid out")
	assert_float((table.find_child("Links", true, false) as Tree).size.y).is_greater(200.0 * 20.0)


## A table that showed another list stands as one filled for the first time: order, headings, texts and tooltips.
func test_a_table_listed_again_stands_as_a_new_one() -> void:
	var first := _list()
	var second := _list()
	second["links"].reverse()
	for index in second["links"].size():
		second["links"][index]["link"]["name"] = "R%d" % index
	second["links"][0]["link"]["kind"] = "ditch"
	second["links"][0]["link"]["part"] = ""
	second["links"].append(_link("added", "A1", "a", "b", 5.0))
	second["nodes"].pop_front()
	var again: DrainageTable = auto_free(DrainageTable.new())
	add_child(again)
	for listed: Dictionary in [first, second, first, {}, second]:
		again.show_list(listed)
		var anew: DrainageTable = auto_free(DrainageTable.new())
		add_child(anew)
		anew.show_list(listed)
		for list: String in ["Links", "Nodes"]:
			assert_array(_rows_of(again, list)).is_equal(_rows_of(anew, list))
	assert_array(_rows_of(again, "Links")).is_not_empty()


func _rows_of(table: DrainageTable, list: String) -> Array:
	var tree := table.find_child(list, true, false) as Tree
	var rows := []
	for heading: TreeItem in tree.get_root().get_children():
		rows.append([heading.get_text(0), heading.is_selectable(0)])
		for item: TreeItem in heading.get_children():
			var row := [item.get_metadata(0), item.is_selectable(0)]
			for column in tree.columns:
				row.append_array([item.get_text(column), item.get_tooltip_text(column), item.get_text_alignment(column)])
			rows.append(row)
	return rows
