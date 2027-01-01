extends GdUnitTestSuite
## The drainage in the real scene at the user's window (T-330): the map card gives the whole view to a tool that takes the pointer there and
## comes back after it, the right click belongs to that tool, and the table's columns are whole beside a timeline with a run on it. In the
## cab nothing buried is drawn over the desk, and an issue of the list leads to its element.

const FIXTURE := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const MAIN := "res://scene/main.tscn"
const WAIT_S := 30.0
const TIMELINE_W := 650.0

var _ready_s := IpcProcessSupervisor.startup_timeout_sec()
var _main: Node
var _window := Vector2i.ZERO


func before() -> void:
	Backend.start()
	await _until(func() -> bool: return Backend.state() == Backend.State.READY, _ready_s)


func after() -> void:
	if is_instance_valid(_main):
		if _main.xr_session().is_in_vr():
			_main.xr_session().leave()
		_main.navigation().navigation().set_pin(NavigationCard.Pin.NO)
		_main.queue_free()
	MockXRInterface.unregister()
	if _window != Vector2i.ZERO:
		get_window().size = _window
	Session._drop_project_caches()
	Backend.shutdown()


func _until(condition: Callable, timeout_s := WAIT_S) -> bool:
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < timeout_s * 1000.0:
		await get_tree().process_frame
	return bool(condition.call())


func _scene() -> bool:
	if is_instance_valid(_main):
		return true
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	_window = get_window().size
	get_window().size = Vector2i(1280, 800)
	_main = (load(MAIN) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	_main.library_editor().thumbnails().set_renderer(func(_entry: Dictionary) -> Image: return null)  # headless draws none
	assert_bool(await Session.import_coypu(ProjectSettings.globalize_path("res://").path_join(FIXTURE))).is_true()
	assert_bool(await _until(func() -> bool: return _main.is_scene_ready(), _ready_s * 4.0)).is_true()
	assert_bool(await _until(func() -> bool: return _main.playback() != null and _main.playback().is_bound())).is_true()
	_main.playback().pause()
	_main.navigation().navigation().set_pin(NavigationCard.Pin.HERE)  # open without the pointer on it (T-348)
	assert_bool(await _until(func() -> bool: return _main.navigation().card().is_open())).append_failure_message("the map did not come").is_true()
	return true


func _right_click() -> void:
	var view: Rect2 = _main.shell().view_rect()
	for pressed: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_RIGHT
		event.pressed = pressed
		event.position = view.position + view.size * Vector2(0.3, 0.6)
		event.global_position = event.position
		get_viewport().push_input(event)


func test_the_map_folds_and_the_right_click_waits_while_a_tool_draws() -> void:
	if not await _scene():
		return
	var card: NavigationCard = _main.navigation().card()
	var menu: RadialMenu = _main.radial_menu().menu()
	var alignment: AlignmentEditor = _main.alignment_editor()
	var drainage: DrainageEditor = _main.drainage_editor()
	var cables: CableEditor = _main.cable_editor()
	var labels: LabelEditor = _main.label_editor()
	var tools := {
		"drainage": [drainage.start_drawing, drainage.tool().cancel],
		"cable route": [cables.start_route, cables.tool().cancel],
		"label": [labels.start, labels.end_tool],
		"line design": [alignment.line_design_tool().begin, alignment.line_design_tool().cancel],
		"drawing move": [alignment.drawing_move_tool().begin.bind("no-source"), alignment.drawing_move_tool().cancel],
	}
	for tool_name: String in tools:
		await (tools[tool_name][0] as Callable).call()
		assert_bool(await _until(func() -> bool: return not card.is_open(), 2.0)).override_failure_message(tool_name + ": the map covers the view").is_true()
		_right_click()
		assert_bool(menu.is_open()).override_failure_message(tool_name + ": the ring opened over the tool").is_false()
		(tools[tool_name][1] as Callable).call()
		assert_bool(await _until(func() -> bool: return card.is_open(), 2.0)).override_failure_message(tool_name + ": the map did not come back").is_true()
	_right_click()
	assert_bool(menu.is_open()).override_failure_message("without a tool the right click opens the ring").is_true()
	menu.close()


func test_the_tables_columns_are_whole_with_a_run_on_the_timeline() -> void:
	if not await _scene():
		return
	var timeline: Control = _main.shell().panel(UiShell.PANEL_TIMELINE)
	assert_float(timeline.get_combined_minimum_size().x).override_failure_message("test_drainage.gd measures the table beside this width").is_less_equal(TIMELINE_W)
	var editor: DrainageEditor = _main.drainage_editor()
	var level := {"from": "track", "value": -2.0}
	var track := String(Session.alignments()[0]["alignment_id"])
	Session.selection().select(SelectionState.KIND_ALIGNMENT, track)
	await _main.alignment_editor().derive_selected()
	track = Session.selection().id()
	var table_of: AlignmentTable = await Session.fetch_alignment_table(track)
	var nodes: Array = []
	var links: Array = []
	for index in 12:
		nodes.append({"id": "n%d" % index, "kind": "manhole", "part": "manhole_1000", "alignment_id": track, "s": table_of.station_start() + 200.0 + 50.0 * index,
			"y": 6.0, "invert": level})
		if index > 0:
			links.append({"kind": "pipe", "part": "pipe_300", "from_id": "n%d" % (index - 1), "to_id": "n%d" % index})
	var made := await Backend.request("drainage.add_path", {"nodes": nodes, "links": links})
	assert_str(made.type).is_equal("res")
	await editor.refresh()
	editor.show_table(true)
	for frame in 5:
		await get_tree().process_frame
	for tree_name: String in ["Links", "Nodes"]:
		var tree := editor.table().find_child(tree_name, true, false) as Tree
		var end := 0
		for column in tree.columns:
			end += tree.get_column_width(column)
		assert_float(float(end)).append_failure_message(tree_name).is_less_equal(tree.size.x)
	editor.show_table(false)


## A pipe and a cable route on open ground beside the line, on no track. Returns the ids `[link, route, cable]`, and `[E, N, H]` of the pipe's
## two ends.
func _off_track() -> Dictionary:
	var corridor: AlignmentTable = _main.corridor().table()
	var middle := Origin.from_render(Origin.local_of(corridor.position64_at(corridor.station_start() + 400.0)))
	var ends := [[middle[0] + 60.0, middle[1] + 60.0, middle[2] - 1.0], [middle[0] + 100.0, middle[1] + 60.0, middle[2] - 2.0]]
	var nodes: Array = []
	for index in 2:
		nodes.append({"id": "n%d" % index, "kind": "manhole", "part": "manhole_1000", "e": ends[index][0], "n": ends[index][1],
			"invert": {"from": "absolute", "value": ends[index][2]}})
	var pipe := await Backend.request("drainage.add_path", {"nodes": nodes,
		"links": [{"kind": "pipe", "part": "pipe_300", "from_id": "n0", "to_id": "n1", "name": "Far pipe"}]})
	assert_str(pipe.type).append_failure_message(str(pipe.error)).is_equal("res")
	var route := await Backend.request("cable.add_route", {"name": "Far route",
		"pieces": [{"kind": "points", "type": "trench_cable", "points": [[ends[0][0], ends[0][1] + 20.0], [ends[1][0], ends[1][1] + 20.0]], "level": "ground"}]})
	assert_str(route.type).append_failure_message(str(route.error)).is_equal("res")
	var cable := await Backend.request("cable.add", {"cable": {"route_id": route.result["id"], "system": "signalling", "name": "Far cable"}})
	assert_str(cable.type).append_failure_message(str(cable.error)).is_equal("res")
	await _main.drainage_editor().refresh()
	await _main.cable_editor().refresh()
	return {"link": String(pipe.result["link_ids"][0]), "route": String(route.result["id"]), "cable": String(cable.result["id"]), "ends": ends}


## What is drawn without a depth test by the drainage and the cables, and the view's camera sees.
func _drawn_over() -> int:
	var camera: Camera3D = _main.view_camera()
	var count := 0
	for root: Node in [_main.drainage_editor().meshes(), _main.cable_editor().meshes(), _main.drainage_editor().tool(), _main.cable_editor().tool()]:
		for node: MeshInstance3D in root.find_children("*", "MeshInstance3D", true, false):
			var material := node.material_override as StandardMaterial3D
			if material != null and material.no_depth_test and node.is_visible_in_tree() and camera.cull_mask & node.layers != 0:
				count += 1
	return count


func _frames(count := 4) -> void:
	for frame in count:
		await get_tree().process_frame


func test_nothing_buried_is_drawn_over_the_cab_on_the_desktop_and_in_vr() -> void:
	if not await _scene():
		return
	MockXRInterface.register(true).set_head(Transform3D(Basis(), Vector3(0.0, 1.2, 0.0)))
	await _off_track()
	var manager: CameraManager = _main.camera_manager()
	var layers := Session.layers()
	var lead: Car = _main._trainset_node.car(0)
	for shown: Array in [[true, ViewState.REALISTIC], [false, ViewState.XRAY]]:
		for layer: String in [DrainageMeshes.LAYER_ID, CableMeshes.LAYER_ID]:
			layers.set_visible(layer, shown[0])
		Session.view().set_mode(shown[1])
		manager.set_mode(CameraManager.Mode.ORBIT)
		await _frames()
		var before := _drawn_over()
		assert_int(before).is_greater(3)
		manager.set_mode(CameraManager.Mode.CAB)
		await _frames()
		assert_bool(lead.is_inside_shown()).is_true()
		assert_int(_drawn_over()).append_failure_message("drawn over the cab, %s" % str(shown)).is_equal(0)
		for layer: Dictionary in layers.layers():
			if layer["layer_id"] in [DrainageMeshes.LAYER_ID, CableMeshes.LAYER_ID]:
				assert_bool(layer["visible"]).append_failure_message("the layer's own eye").is_equal(shown[0])
		manager.set_mode(CameraManager.Mode.FRONT)
		await _frames()
		assert_int(_drawn_over()).append_failure_message("the view in front of the train").is_equal(before)
		assert_bool(_main.xr_session().enter()).is_true()
		await _frames(10)
		var rig: XrRig = _main.xr_session().rig()
		assert_bool(rig.set_mode(XrRig.Mode.CAB)).is_true()
		await _frames(10)
		assert_bool(lead.is_inside_shown()).is_true()
		assert_int(_drawn_over()).append_failure_message("drawn over the cab in VR, %s" % str(shown)).is_equal(0)
		rig.set_mode(XrRig.Mode.FRONT)
		await _frames(10)
		assert_int(_drawn_over()).append_failure_message("in front of the train in VR").is_equal(before)
		_main.xr_session().leave()
		await _frames()
	Session.view().set_mode(ViewState.REALISTIC)


func _distance_to(at: PackedFloat64Array) -> float:
	return Origin.length64(Origin.diff64(_main.camera_manager().focus_point64(), at))


func test_an_issue_off_every_track_leads_to_its_element() -> void:
	if not await _scene():
		return
	var made := await _off_track()
	var ends: Array = made["ends"]
	var middle := Origin.to_base64((ends[0][0] + ends[1][0]) * 0.5, ends[0][1], (ends[0][2] + ends[1][2]) * 0.5)
	var shell: UiShell = _main.shell()
	var checks := shell.checks()
	checks.set_auto_run_delay(-1.0)
	assert_str((await checks.run_checks()).type).is_equal("res")
	var issue: Dictionary = {}
	for item: Dictionary in checks.issues():
		if item["check"] == "drainage.no_outlet" and (item["objects"] as Array).has(made["link"]):
			issue = item
	assert_dict(issue).is_not_empty()
	if issue.is_empty():
		return
	assert_str(IssueList.row_line(issue, ChecksSession.object_names()).get_slice("\n", 1)).is_equal("Far pipe")
	var manager: CameraManager = _main.camera_manager()
	manager.set_mode(CameraManager.Mode.ORBIT)
	Session.selection().clear()
	checks.go_requested.emit(issue)
	assert_bool(Session.selection().is_selected(SelectionState.KIND_DRAINAGE, made["link"])).is_true()
	assert_bool(await _until(func() -> bool: return _distance_to(middle) < 8.0, 10.0)).append_failure_message("3D: %f m away" % _distance_to(middle)).is_true()
	manager.set_mode(CameraManager.Mode.PLAN)
	_main.plan_view().frame_point(Origin.to_base64(ends[0][0] + 5000.0, ends[0][1], ends[0][2]), 80.0)
	checks.go_requested.emit(issue)
	var plan_away := func() -> float:
		var away := Origin.diff64(manager.focus_point64(), middle)
		return Vector2(away[0], away[2]).length()
	assert_bool(await _until(func() -> bool: return float(plan_away.call()) < 8.0, 10.0)).append_failure_message("plan: %f m away" % float(plan_away.call())).is_true()
	assert_int(manager.mode()).is_equal(CameraManager.Mode.PLAN)
	# A cable without a station: its route, drawn 20 m beside the pipe, at the height nought since the project has no ground there.
	manager.set_mode(CameraManager.Mode.ORBIT)
	Session.selection().clear()
	checks.go_requested.emit({"check": "cable.missing_end", "objects": [made["route"], made["cable"]], "args": {"design": "", "cable": "Far cable"}})
	assert_bool(Session.selection().is_selected(SelectionState.KIND_CABLE, made["cable"])).is_true()
	var beside := Origin.to_base64((ends[0][0] + ends[1][0]) * 0.5, ends[0][1] + 20.0, 0.0)
	assert_bool(await _until(func() -> bool: return _distance_to(beside) < 8.0, 20.0)).append_failure_message("cable: %f m away" % _distance_to(beside)).is_true()
	# Of a cable the backend places on the nearest track the click still selects the cable.
	for item: Dictionary in checks.issues():
		if item["check"] == "cable.missing_end" and (item["objects"] as Array).has(made["cable"]):
			Session.selection().clear()
			checks.go_requested.emit(item)
			await _frames()
			assert_bool(Session.selection().is_selected(SelectionState.KIND_CABLE, made["cable"])).is_true()
			return
	fail("the cable without ends has no issue")
