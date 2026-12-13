extends GdUnitTestSuite
## The measure tool on Kralupy against the real backend (T-202, acceptance criteria 4 and 5). The Kralupy LandXML is imported into a
## new project, its longest alignment is derived into a design and a bridge is placed on it. A [MeasureEditor] runs over a camera
## looking straight down on the track; the pointer is scripted, a motion event at the view's centre each frame as the camera moves,
## and the pick plane is the track's height. `after()` shuts the backend down.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _XML_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _BRIDGE := "bridge_beam_spans_max30"
const _SIZE := Vector2i(800, 600)
const _HEIGHT_M := 100.0
const _HOVER_SEC := 1.5
## Contract item 2 and acceptance criterion 5: 30 ghost updates a second, so one every 33.3 ms.
const _GHOST_INTERVAL_MS := 1000.0 / 30.0
const _WAIT_SEC := 20.0
const _SIDE_M := 1.5

var _design_id := ""
var _bridge_from := 0.0
var _bridge_to := 0.0
var _table: AlignmentTable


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
	var alignment_id := ""
	var longest := 0.0
	for entry: Variant in imported.result.get("alignments", []):
		if float(entry.get("length", 0.0)) > longest and not bool(entry.get("design", false)):
			longest = float(entry.get("length", 0.0))
			alignment_id = String(entry.get("alignment_id", ""))
	var project := await Backend.request("project.get", {})
	var base: Dictionary = project.result.get("base_point", {}) if project.result.get("base_point") != null else {}
	Origin.set_base_point(float(base.get("easting", 0.0)), float(base.get("northing", 0.0)), float(base.get("height", 0.0)))
	var derived := await Backend.request("design.derive", {"alignment_id": alignment_id})
	if derived.type != "res" or not bool(derived.result.get("stored", false)):
		return
	var design := String(derived.result.get("design_id", ""))
	var listed := await Backend.request("alignment.list", {})
	if listed.type == "res":
		Session.set_project_info({"project_id": "measure", "alignments": listed.result.get("alignments", []),
			"base_point": project.result.get("base_point")})
	_table = await Session.fetch_alignment_table(design, 1.0)
	_bridge_from = ceilf(_table.station_start() / 10.0) * 10.0 + 1000.0
	_bridge_to = _bridge_from + 300.0
	var placed := await Backend.request("structure.place", {"alignment_id": design, "s_from": _bridge_from, "s_to": _bridge_to,
		"family": _BRIDGE})
	if placed.type != "res":
		return
	_design_id = design


func after() -> void:
	Backend.shutdown()
	Origin.clear_base_point()


func _until(condition: Callable) -> bool:
	var elapsed := 0.0
	while not bool(condition.call()) and elapsed < _WAIT_SEC:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	return bool(condition.call())


func _revision() -> int:
	var project := await Backend.request("project.get", {})
	return int(project.result.get("revision", -1))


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


func _key(code: Key) -> InputEventKey:
	var key := InputEventKey.new()
	key.keycode = code
	key.pressed = true
	return key


## The camera above the track at `station`, `side` metres to the left of its axis; the pick plane at the track's height there.
func _over(editor: MeasureEditor, camera: Camera3D, station: float, side: float) -> void:
	var at := _table.position_at(station)
	var ahead := _table.position_at(station + 1.0) - _table.position_at(station - 1.0)
	var left := Vector3.UP.cross(Vector3(ahead.x, 0.0, ahead.z).normalized())
	camera.position = at + left * side + Vector3(0.0, _HEIGHT_M, 0.0)
	editor.set_pick_height(at.y)


func _setup() -> Array:
	var world := SubViewport.new()
	world.size = _SIZE
	world.own_world_3d = true
	add_child(world)
	auto_free(world)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	camera.current = true
	var editor := MeasureEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, world, null)
	return [editor, camera]


## Acceptance criterion 4: a click beside the track snaps to its axis, a click beside the bridge's start snaps to the structure's end,
## the panel shows the backend's values, Esc cancels and a second Esc leaves, and the document's revision is what it was.
func test_measure_snaps_to_the_track_axis_and_a_structures_end_and_changes_nothing() -> void:
	if _design_id.is_empty():
		fail("the Kralupy design and its bridge could not be set up")
		return
	var parts := await _setup()
	var editor: MeasureEditor = parts[0]
	var camera: Camera3D = parts[1]
	var revision := await _revision()
	var history := await Backend.request("history.list", {})
	var measured: Array = []
	editor.measured.connect(func(mode: StringName, reply: Dictionary) -> void: measured.append({"mode": mode, "reply": reply}))
	editor.on_command(Ribbon.CMD_MEASURE)
	var tool := editor.tool()
	tool.snap_axis = true
	editor.panel().sync_from_tool()

	# The first point: 1.5 m beside the axis, 400 m before the bridge; the axis snap puts it on the axis.
	var station := _bridge_from - 400.0
	_over(editor, camera, station, _SIDE_M)
	await get_tree().process_frame
	editor.handle_world_event(_motion())
	assert_bool(await _until(func() -> bool: return not tool.reply().is_empty())).is_true()
	var ghost_point: Dictionary = (tool.reply()["points"] as Array)[0]
	assert_str(String(ghost_point["snap_kind"])).is_equal("axis")
	assert_float(absf(float(ghost_point["y"]))).is_less(1e-6)
	editor.handle_world_event(_click())
	assert_bool(await _until(func() -> bool: return tool.point_count() == 1)).is_true()

	# The second point: 1.5 m beside the bridge's start, which snaps to the structure's end and finishes the distance.
	_over(editor, camera, _bridge_from + 1.0, _SIDE_M)
	await get_tree().process_frame
	editor.handle_world_event(_motion())
	assert_bool(await _until(func() -> bool:
		var points: Array = tool.reply().get("points", [])
		return points.size() == 2 and String(points[1]["snap_kind"]) == "structure_end")).is_true()
	editor.handle_world_event(_click())
	assert_bool(await _until(func() -> bool: return measured.size() == 1)).is_true()
	var reply: Dictionary = measured[0]["reply"]
	var points: Array = reply["points"]
	assert_float(absf(float(points[0]["y"]))).is_less(1e-6)
	assert_float(absf(float(points[0]["s"]) - station)).is_less(0.5)
	assert_float(absf(float(points[1]["s"]) - _bridge_from)).is_less(1e-6)
	assert_float(absf(float(points[1]["y"]))).is_less(1e-6)
	assert_str(String(points[0]["design_id"])).is_equal(_design_id)
	# The chord of a 400 m stretch of a curved track.
	assert_float(float(reply["length"])).is_between(300.0, 400.0)

	# The panel reads the backend's values.
	var panel := editor.panel()
	assert_int(panel.result_count()).is_equal(1)
	var text := panel.result_text(0)
	assert_str(text).starts_with(MeasureText.title(MeasureText.DISTANCE, reply))
	assert_str(text).contains(MeasureText.length(float(reply["length"])))
	assert_str(text).contains(MeasureText.station(float(points[1]["s"])))
	print("T-202 measured on Kralupy: %s" % text.replace("\n", " | "))

	# Esc cancels a path in progress; a second Esc leaves the tool.
	editor.panel().mode_chosen.emit(MeasureText.PATH)
	_over(editor, camera, station, 0.0)
	await get_tree().process_frame
	editor.handle_world_event(_motion())
	editor.handle_world_event(_click())
	assert_bool(await _until(func() -> bool: return tool.point_count() == 1)).is_true()
	assert_bool(editor.handle_key(_key(KEY_ESCAPE))).is_true()
	assert_int(tool.point_count()).is_equal(0)
	assert_bool(editor.is_active()).is_true()
	editor.handle_key(_key(KEY_ESCAPE))
	assert_bool(editor.is_active()).is_false()
	assert_int(panel.result_count()).is_equal(1)

	assert_int(await _revision()).is_equal(revision)
	var history_after := await Backend.request("history.list", {})
	assert_dict(history_after.result).is_equal(history.result)


## Acceptance criterion 5: over a scripted hover along the track, the ghost is redrawn from a backend reply at least 30 times a second;
## the intervals between updates meet the 33.3 ms budget by the project's timing rule.
func test_the_ghost_follows_the_pointer_at_30_updates_a_second_on_kralupy() -> void:
	if _design_id.is_empty():
		fail("the Kralupy design and its bridge could not be set up")
		return
	var parts := await _setup()
	var editor: MeasureEditor = parts[0]
	var camera: Camera3D = parts[1]
	editor.start(MeasureText.PATH)
	var tool := editor.tool()
	tool.station_step = 1.0
	var start := _bridge_from - 600.0
	_over(editor, camera, start, 0.0)
	await get_tree().process_frame
	editor.handle_world_event(_motion())
	editor.handle_world_event(_click())
	assert_bool(await _until(func() -> bool: return tool.point_count() == 1)).is_true()

	var stamps: Array[int] = []
	tool.ghost_updated.connect(func(_reply: Dictionary) -> void: stamps.append(Time.get_ticks_usec()))
	var started := Time.get_ticks_usec()
	var elapsed := 0.0
	while elapsed < _HOVER_SEC:
		elapsed = float(Time.get_ticks_usec() - started) / 1e6
		_over(editor, camera, lerpf(start + 20.0, start + 500.0, clampf(elapsed / _HOVER_SEC, 0.0, 1.0)), 2.0)
		editor.handle_world_event(_motion())
		await get_tree().process_frame
	await get_tree().create_timer(0.2).timeout
	var intervals: Array = []
	for index in range(1, stamps.size()):
		intervals.append(float(stamps[index] - stamps[index - 1]) / 1000.0)
	var rate := float(stamps.size()) / elapsed
	print("T-202 measure hover: %d ghost updates in %.2f s, %.1f a second, %d requests sent, at most %d in flight" % [
		stamps.size(), elapsed, rate, tool.loop().previews_sent(), tool.loop().max_in_flight()])
	TimingBudget.assert_within_budget(self, intervals, _GHOST_INTERVAL_MS, "measure ghost update interval")
	assert_int(tool.loop().max_in_flight()).is_equal(1)
	assert_bool(editor.ghost().visible).is_true()
	assert_int(editor.ghost().drawn_points().size()).is_equal(2)
	editor.end_tool()
