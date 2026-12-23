extends GdUnitTestSuite
## A bridge on Kralupy against the real backend (T-195, acceptance criterion 4). The Kralupy LandXML is imported into a new project
## and its longest alignment is derived into a design. A [StructureEditor] runs the Structure tool over a camera looking down on the
## track, a Profile panel shows the design, and the editor's `structures_changed` refreshes the panel, as `main.gd` wires them.
##
## The pointer is scripted: each frame the camera moves along the track and a motion event at the view's centre picks the station
## under it, as the user's pointer would. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _BRIDGE := "bridge_beam_spans_max30"
const _SIZE := Vector2i(800, 600)
const _HEIGHT_M := 100.0
const _HOVER_SEC := 1.5
const _MIN_GHOSTS_PER_SEC := 30.0
const _RANGE_M := 300.0
const _WAIT_SEC := 20.0

var _alignment_id := ""


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if Backend.state() != Backend.State.READY:
		return
	var created := await Backend.request("project.new", {})
	if created.type != "res":
		return
	var xml := ProjectSettings.globalize_path("res://").path_join(_XML_RELATIVE_PATH).simplify_path()
	var imported := await Backend.request("import.landxml", {"path": xml})
	if imported.type != "res":
		return
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		var length := float(entry.get("length", 0.0))
		if length > longest:
			longest = length
			_alignment_id = String(entry.get("alignment_id", ""))


func after() -> void:
	Backend.shutdown()


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	return bool(condition.call())


func _derive() -> String:
	var derived := await Backend.request("design.derive", {"alignment_id": _alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return ""
	var design := String(derived.result.get("design_id", ""))
	var listed := await Backend.request("alignment.list", {})
	if listed.type == "res":
		Session.set_project_info({"project_id": "structures", "alignments": listed.result.get("alignments", [])})
	return design


func _move(camera: Camera3D, table: AlignmentTable, station: float) -> void:
	camera.position = table.position_at(station) + Vector3(0.0, _HEIGHT_M, 0.0)


func _motion() -> InputEventMouseMotion:
	var event := InputEventMouseMotion.new()
	event.position = Vector2(_SIZE) * 0.5
	return event


func _click() -> InputEventMouseButton:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = true
	event.position = Vector2(_SIZE) * 0.5
	return event


## Acceptance criterion 4: two clicks place the bridge, its ghost is the preview's at 30 a second or more over a scripted hover, the
## profile and the bands draw it, and one undo removes it from the list, the 3D view, the profile and the bands.
func test_two_clicks_place_a_bridge_with_its_ghost_drawn_in_profile_and_bands_and_one_undo_removes_it() -> void:
	if _alignment_id.is_empty():
		fail("the Kralupy alignment could not be imported")
		return
	var design := await _derive()
	assert_str(design).is_not_empty()

	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	camera.current = true
	var editor := StructureEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, world, null)
	editor.tool().setup(Callable(Backend, "request"), func() -> Camera3D: return camera)

	var panel := ProfilePanel.new()
	panel.custom_minimum_size = Vector2(1400.0, 430.0)
	add_child(panel)
	auto_free(panel)
	panel.size = Vector2(1400.0, 430.0)
	panel.set_settings_path("user://test_structures_live.cfg")
	editor.structures_changed.connect(func(alignment_id: String) -> void: panel.refresh_structures(alignment_id))
	await panel.enter_design(design)
	assert_bool(await _until(func() -> bool: return panel.state() == ProfilePanel.State.READY and not panel.design_bands().is_empty())).is_true()

	assert_bool(await editor.start(_BRIDGE, design)).is_true()
	var tool := editor.tool()
	var table: AlignmentTable = await Session.fetch_alignment_table(design, 1.0)
	var s_from := ceilf(table.station_start() / 10.0) * 10.0 + 1000.0
	var s_to := s_from + _RANGE_M

	# The first click: the start, picked under the pointer.
	_move(camera, table, s_from)
	await get_tree().process_frame
	assert_float(tool.station_at(Vector2(_SIZE) * 0.5)).is_equal(s_from)
	tool._input(_click())
	assert_int(tool.step()).is_equal(StructureTool.Step.END)

	# The scripted hover: the pointer runs from 100 m past the start to the end, a step a frame.
	var before := tool.ghost_update_count()
	var started := Time.get_ticks_usec()
	var elapsed := 0.0
	while elapsed < _HOVER_SEC:
		elapsed = float(Time.get_ticks_usec() - started) / 1e6
		_move(camera, table, lerpf(s_from + 100.0, s_to, clampf(elapsed / _HOVER_SEC, 0.0, 1.0)))
		tool._input(_motion())
		await get_tree().process_frame
	await get_tree().create_timer(0.2).timeout
	var rate := float(tool.ghost_update_count() - before) / elapsed
	print("T-195 structure hover: %.1f ghost updates/s over %.2f s" % [rate, elapsed])
	assert_float(rate).is_greater_equal(TimingBudget.min_rate(self, _MIN_GHOSTS_PER_SEC))
	assert_bool(tool.ghost().visible).is_true()
	var layout: Dictionary = tool.last_preview().get("layout", {})
	assert_float(float(layout.get("s_to", 0.0))).is_equal(s_to)

	# The second click: the end, which places the bridge.
	var placed: Array[String] = []
	tool.placed.connect(func(id: String) -> void: placed.append(id))
	tool._input(_click())
	assert_bool(await _until(func() -> bool: return not placed.is_empty())).is_true()
	assert_bool(tool.is_active()).is_false()
	assert_bool(await _until(func() -> bool: return editor.meshes().structure_ids().size() == 1)).is_true()
	var row: Dictionary = editor.rows()[0]
	assert_str(String(row["id"])).is_equal(placed[0])
	assert_float(float(row["s_from"])).is_equal(s_from)
	assert_float(float(row["s_to"])).is_equal(s_to)

	# The profile and the bands draw it.
	assert_bool(await _until(func() -> bool: return (panel.profile().get("structures", []) as Array).size() == 1)).is_true()
	assert_bool(await _until(func() -> bool: return (panel.design_bands().get("structures", []) as Array).size() == 1)).is_true()
	panel.set_window_index(0)
	panel.set_cursor(s_from + _RANGE_M * 0.5)
	panel.queue_redraw()
	panel.strip().queue_redraw()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_int(panel.drawn_structure_lines()).is_greater(0)
	assert_int(panel.strip().structure_bars().size()).is_equal(1)

	# One undo removes it everywhere.
	var undone := await Backend.request("history.undo", {})
	assert_str(undone.type).is_equal("res")
	assert_bool(await _until(func() -> bool: return editor.rows().is_empty() and editor.meshes().structure_ids().is_empty())).is_true()
	assert_bool(await _until(func() -> bool: return (panel.profile().get("structures", []) as Array).is_empty())).is_true()
	assert_bool(await _until(func() -> bool: return (panel.design_bands().get("structures", []) as Array).is_empty())).is_true()
	assert_int(panel.strip().structure_bars().size()).is_equal(0)
