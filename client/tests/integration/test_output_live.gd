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


# --- T-235 B, contract 9: Part A's open ends ------------------------------------------------------------------------------------------

const _TIN := "res://tests/fixtures/terrain/synthetic_tin_coarse.xml"
const _TIN_FILE := "user://coypu_output_live_tin.xml"
const _SETTLE_BOUND_S := 2.0


## Criterion 12: with the Output mode and the Measure panel both open, in engineering at 1280 × 800, their rectangles are disjoint and
## inside the view, whichever opened first.
func test_the_output_mode_and_the_measure_panel_never_overlap_in_engineering_at_1280_by_800() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	var main := await _scene()
	var window := get_window()
	var window_mode := window.mode
	var window_size := window.size
	window.mode = Window.MODE_WINDOWED
	window.size = Vector2i(1280, 800)
	var shell := main.get("_shell") as UiShell
	shell.apply_preset(&"engineering")
	await _frames(4)
	var mode: OutputMode = main.call("output_mode")
	var measure: MeasureEditor = main.call("measure_editor")
	var view := Rect2(Vector2.ZERO, Vector2((main.call("world_viewport") as SubViewport).size))
	for output_first: bool in [false, true]:
		if output_first:
			_toggle_output(main)
			await _frames(2)
			measure.start()
		else:
			measure.start()
			await _frames(2)
			_toggle_output(main)
		await _frames(3)
		var output_rect := mode.get_global_rect()
		var measure_rect := measure.panel().get_global_rect()
		var order := "output first" if output_first else "measure first"
		print("T-235 B panels, %s, view %s: output %s, measure %s" % [order, view, output_rect, measure_rect])
		assert_bool(mode.is_open() and measure.panel().is_visible_in_tree()).append_failure_message(order).is_true()
		assert_bool(output_rect.intersects(measure_rect)).append_failure_message("%s: %s and %s" % [order, output_rect, measure_rect]) \
				.is_false()
		assert_bool(view.encloses(output_rect)).append_failure_message("%s: the Output mode %s is not inside %s" % [order, output_rect, view]) \
				.is_true()
		assert_bool(view.encloses(measure_rect)).append_failure_message("%s: the Measure panel %s is not inside %s" % [order, measure_rect, view]) \
				.is_true()
		measure.end_tool()
		_toggle_output(main)
		await _frames(2)
	window.size = window_size
	window.mode = window_mode


## T-340: a distance set in Settings reaches the camera, the haze and what streams within a frame or two.
func test_the_drawing_distance_of_the_settings_takes_effect_at_once() -> void:
	var main := await _scene()
	var settings: UserSettings = main.shell().settings()
	var before := settings.draw_distance_m(DrawDistance.VIEW)
	settings.set_draw_distance_m(DrawDistance.VIEW, 1500)
	await _frames(2)
	var reach := DrawDistance.reach()
	var camera: Camera3D = main.view_camera()
	var environment := camera.get_world_3d().environment if camera.environment == null else camera.environment
	assert_that(DrawDistance.mode()).is_equal(DrawDistance.VIEW)
	assert_float(DrawDistance.setting()).is_equal(1500.0)
	assert_float(reach).append_failure_message("the 3D view counts from the point the camera turns about").is_greater_equal(1500.0)
	assert_float(camera.far).is_equal_approx(reach * DrawDistance.FAR_PLANE, 1.0)
	assert_float(environment.fog_depth_end).is_equal_approx(reach, 1.0)
	settings.set_draw_distance_m(DrawDistance.VIEW, before)
	await _frames(2)
	assert_float(camera.far).is_greater(before)


## Criterion 12: with the camera over a place outside the terrain's extent, `wait_settled` returns within 2 s (it used to time out naming
## the terrain).
func test_the_view_settles_with_the_camera_outside_the_terrains_extent() -> void:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return
	if is_instance_valid(_main):
		_main.free()
	var file := FileAccess.open(_TIN_FILE, FileAccess.WRITE)
	file.store_buffer(FileAccess.get_file_as_bytes(_TIN))
	file.close()
	await Backend.request("project.new", {"crs": "EPSG:5514"})
	var imported := await Backend.request("import.run", {
		"path": ProjectSettings.globalize_path(_TIN_FILE), "kind": "terrain", "settings": {"horizontal_crs": "EPSG:5514"},
		"name": "Synthetic coarse surface",
	}, 120.0)
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	var main := await _scene()
	var terrain := main.get("_terrain") as TerrainField
	terrain.relist()
	var deadline := Time.get_ticks_msec() + 60000
	# The file lies over 1 000 km from a project without a base point, so nothing of it is in the drawing distance (T-340): the view is
	# settled all the same, and the terrain shows once the camera is there.
	while not (terrain.revision() >= 0 and ViewSettle.terrain_settled(terrain)) and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	assert_int(terrain.attached_count()).is_equal(0)
	assert_bool(ViewSettle.terrain_settled(terrain)).append_failure_message("terrain out of reach keeps the view waiting").is_true()
	var there := (terrain.lists()[TerrainLod.MAX_LEVEL] as Dictionary).values()[0]["tile_origin"] as Vector3
	var near := Camera3D.new()
	(main.call("world_node") as Node3D).add_child(near)
	near.global_position = Origin.local_of(PackedFloat64Array([there.x, there.y + 300.0, there.z]))
	terrain.set_camera(near)
	while not (terrain.revision() >= 0 and terrain.attached_count() > 0) and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	assert_int(terrain.attached_count()).append_failure_message("the terrain never showed").is_greater(0)
	# The camera 6 km east of the terrain's most eastern tile, 300 m above the base point.
	var east := -INF
	for level: Variant in terrain.lists():
		for key: Variant in (terrain.lists()[level] as Dictionary):
			var info: Dictionary = (terrain.lists()[level] as Dictionary)[key]
			east = maxf(east, (info["tile_origin"] as Vector3).x + float(info["edge_m"]))
	var away := Camera3D.new()
	away.name = "AwayCamera"
	(main.call("world_node") as Node3D).add_child(away)
	away.global_position = Origin.local_of(PackedFloat64Array([east + 6000.0, 300.0, 0.0]))
	terrain.set_camera(away)
	(main.get("_context") as ContextField).set_camera(away)
	await _frames(30)  # the far selection is fetched and built
	var settle: ViewSettle = main.call("view_settle")
	var started := Time.get_ticks_msec()
	var result := await settle.wait_settled(_SETTLE_BOUND_S)
	var elapsed_s := (Time.get_ticks_msec() - started) / 1000.0
	print("T-235 B settle outside the terrain: %s after %.2f s, %d selected tiles with nothing to load" % [str(result), elapsed_s,
			terrain.empty_selected().size()])
	main.call("_follow_view_camera")
	away.queue_free()
	near.queue_free()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_TIN_FILE))
	assert_bool(bool(result["ok"])).append_failure_message("%s after %.2f s" % [str(result), elapsed_s]).is_true()
	assert_float(elapsed_s).is_less_equal(_SETTLE_BOUND_S + 0.5)


func _toggle_output(main: Node) -> void:
	var ribbon: Ribbon = (main.get("_shell") as UiShell).ribbon()
	var button := ribbon.button(Ribbon.CMD_OUTPUT)
	button.button_pressed = not button.button_pressed


func _frames(count: int) -> void:
	for _i in count:
		await get_tree().process_frame
