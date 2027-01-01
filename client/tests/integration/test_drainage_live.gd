extends GdUnitTestSuite
## The drainage in the real scene at the user's window (T-330): the map card gives the whole view to a tool that takes the pointer there and
## comes back after it, the right click belongs to that tool, and the table's columns are whole beside a timeline with a run on it.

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
		_main.navigation().navigation().set_pin(NavigationCard.Pin.NO)
		_main.queue_free()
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
