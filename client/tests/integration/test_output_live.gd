extends GdUnitTestSuite
## T-235 Part A, live: the main scene registers every streaming source it holds with its [ViewSettle], and a source that enters it later;
## a new project's view settles; and the Animate tab's Output entry opens and closes the Output mode.

const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _READY_TIMEOUT_SEC := 60.0
const _POLL_STEP_SEC := 0.05

var _main: Node


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	# The scene bootstraps from the backend's project: a suite before this one may have left the client holding a project id, which a
	# backend without a project would answer as a restart.
	if Backend.state() == Backend.State.READY:
		await Backend.request("project.new", {})


func after() -> void:
	if is_instance_valid(_main):
		_main.queue_free()
		await get_tree().process_frame
	Origin.clear_base_point()
	# The suite's project would otherwise reach the suites after it (F189).
	Session._drop_project_caches()
	Backend.shutdown()


func _scene() -> Node:
	if not is_instance_valid(_main):
		_main = (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
		get_tree().root.add_child(_main)
		var elapsed := 0.0
		while not _main.call("is_scene_ready") and elapsed < _READY_TIMEOUT_SEC:
			await get_tree().create_timer(_POLL_STEP_SEC).timeout
			elapsed += _POLL_STEP_SEC
	return _main


func _streaming_nodes(root: Node) -> Array[Node]:
	var out: Array[Node] = []
	for node in root.find_children("*", "", true, false):
		if node.has_method("settled") and node.has_method("settle_name"):
			out.append(node)
	return out


func test_every_streaming_source_of_the_scene_is_registered_and_one_added_later_too() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var main := await _scene()
	var settle: ViewSettle = main.call("view_settle")
	var registered := settle.sources()
	var nodes := _streaming_nodes(main)
	var names := {}
	for node in nodes:
		names[String(node.call("settle_name"))] = true
		assert_bool(registered.has(node)).append_failure_message("%s (%s) is not registered" % [node.get_path(), node.call("settle_name")]) \
				.is_true()
	for name: String in ["terrain", "context", "track", "corridor", "objects", "structures", "junctions", "swept"]:
		assert_bool(names.has(name)).append_failure_message("the scene has no %s source" % name).is_true()
	var later := TrackCorridor.new()
	(main.call("world_node") as Node).add_child(later)
	assert_bool(settle.sources().has(later)).is_true()
	later.free()
	assert_bool(settle.sources().has(later)).is_false()


func test_a_new_projects_view_settles() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var main := await _scene()
	var settle: ViewSettle = main.call("view_settle")
	var result := await settle.wait_settled(ViewSettle.DEFAULT_TIMEOUT_S)
	assert_bool(bool(result["ok"])).append_failure_message(str(result)).is_true()


func test_the_animate_tabs_output_entry_opens_and_closes_the_output_mode() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var main := await _scene()
	var mode: OutputMode = main.call("output_mode")
	var ribbon: Ribbon = (main.get("_shell") as UiShell).ribbon()
	assert_bool(mode.is_open()).is_false()
	ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = true  # as a click toggles it
	await get_tree().process_frame
	assert_bool(mode.is_open()).is_true()
	assert_bool(ribbon.is_checked(Ribbon.CMD_OUTPUT)).is_true()
	assert_object(mode.get_viewport()).is_same(main.call("world_viewport"))
	ribbon.button(Ribbon.CMD_OUTPUT).button_pressed = false
	await get_tree().process_frame
	assert_bool(mode.is_open()).is_false()
	assert_bool(ribbon.is_checked(Ribbon.CMD_OUTPUT)).is_false()
