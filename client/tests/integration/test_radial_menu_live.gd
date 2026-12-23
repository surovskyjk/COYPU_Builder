extends GdUnitTestSuite
## The radial menu against the real backend in the real scene (T-274, acceptance criterion 2): on the Kralupy project with its alignment
## derived into a design, a right click on the design's track opens the ring with the track's items, "Cross-section here" opens the section
## at that station, a signal added from the ring stands there, and Delete on it is one undo step. The pointer and the keys go through the
## window, as the user's do.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _WAIT_SEC := 30.0
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _ALONG_M := 500.0  # from the design's start
const _SIGNAL := "signal_post"
const _SECTION := "heavy_rail_ballasted_single"

var _main: Node
var _design_id := ""
var _table: AlignmentTable  # the design's, kept: an edit of its sections drops the session's
var _station := 0.0
var _previous_window := Vector2i.ZERO


func before() -> void:
	Backend.start()
	await _until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	if is_instance_valid(_main):
		_main.queue_free()
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
	# The corridor's layer is hidden by the first case, and a layer defined already keeps its state for the suites after this one.
	for entry: Dictionary in Session.layers().layers():
		var layer_id := String(entry["layer_id"])
		if layer_id == CorridorSurfaces.LAYER_ID or layer_id.begins_with(CorridorSurfaces.LAYER_PREFIX):
			Session.layers().undefine(layer_id)
	Session._drop_project_caches()
	Backend.shutdown()


func _until(condition: Callable, timeout_s := _WAIT_SEC) -> bool:
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < timeout_s * 1000.0:
		await get_tree().process_frame
	return bool(condition.call())


func _frames(count: int) -> void:
	for _frame in count:
		await get_tree().process_frame


## Coroutine. The main scene on Kralupy with the design derived and selected, the view standing over its track. Made once for the suite.
func _scene() -> bool:
	if is_instance_valid(_main):
		return true
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return false
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	_previous_window = get_window().size
	get_window().size = Vector2i(1600, 900)
	_main = (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	var fixture := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture)).is_true()
	assert_bool(await _until(func() -> bool: return _main.is_scene_ready(), _READY_TIMEOUT_SEC * 4.0)).is_true()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(Session.alignments()[0]["alignment_id"]))
	await _main.alignment_editor().derive_selected()
	_design_id = Session.selection().id()
	_table = await Session.fetch_alignment_table(_design_id)
	if _table == null:
		fail("no design could be derived")
		return false
	_station = _table.station_start() + _ALONG_M
	await _until(func() -> bool: return not _main.library_editor().catalogue().entries().is_empty())
	await _stand_over(_axis_at(_station))
	return true


## Coroutine. The 3D view on `at` from 60 m, held there.
func _stand_over(at: PackedFloat64Array) -> void:
	var manager: CameraManager = _main.camera_manager()
	manager.set_mode(CameraManager.Mode.ORBIT)
	(manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera).set_view(0.4, 0.9, 60.0)
	# A corridor that is rebuilt just now may take the focus back to the train, so the flight is asked for until it arrives.
	var arrived := func() -> bool: return Origin.length64(Origin.diff64(manager.focus_point64(), at)) < 0.2
	for _attempt in 5:
		manager.fly_to(at)
		if await _until(arrived, 12.0):
			break
	assert_bool(arrived.call()).is_true()
	await _frames(5)


func _to_window(at: PackedFloat64Array) -> Vector2:
	var shell: UiShell = _main.shell()
	return shell.view_rect().position + (_main.view_camera() as Camera3D).unproject_position(Origin.local_of(at))


func _button(at: Vector2, index: MouseButton, pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = index
	event.pressed = pressed
	event.position = at
	event.global_position = at
	get_viewport().push_input(event)


func _click(at: Vector2, index := MOUSE_BUTTON_LEFT) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	get_viewport().push_input(motion)
	_button(at, index, true)
	_button(at, index, false)
	await get_tree().process_frame


func _menu() -> RadialMenu:
	return _main.radial_menu().menu()


func _ids() -> Array:
	return _menu().items().map(func(item: Dictionary) -> String: return String(item["id"]))


## Clicks the item `id` of the ring shown.
func _choose(id: String) -> void:
	var index := _menu().index_of(id)
	assert_int(index).append_failure_message("%s is not among %s" % [id, _ids()]).is_greater_equal(0)
	await _click(RadialLayout.button_centre(index, _menu().items().size(), _menu().centre(), _menu().ring_scale()))


func _object_ids() -> Array:
	var listed := await Backend.request("object.list", {})
	return (listed.result.get("objects", []) as Array).map(func(object: Dictionary) -> String: return String(object["id"]))


func _axis_at(station: float) -> PackedFloat64Array:
	return _table.position64_at(station)


func test_a_right_click_on_the_track_lists_its_items_and_cross_section_here_opens_the_section_there() -> void:
	if not await _scene():
		return
	var editor: CorridorEditor = _main.corridor_editor()
	var section := ""
	for row: Dictionary in (await Backend.request("section.list", {})).result.get("sections", []):
		if String(row.get("name", "")) == _SECTION:
			section = String(row.get("section_ref", ""))
	var regions := [{"station_from": _table.station_start(), "station_to": _table.station_end(), "section_ref": section}]
	assert_str((await Backend.request("section.assign", {"design_id": _design_id, "regions": regions})).type).is_equal("res")
	var built := await editor.build(_design_id)
	assert_str(built.type).append_failure_message(str(built.error)).is_equal("res")
	assert_bool(await _until(func() -> bool: return not editor.is_building(), _READY_TIMEOUT_SEC * 4.0)).is_true()
	Session.selection().clear()
	await _click(_to_window(_axis_at(_station)), MOUSE_BUTTON_RIGHT)
	assert_bool(_menu().is_open()).is_true()
	var context := _menu().context()
	assert_str(context.kind).is_equal(RadialContext.TRACK)
	assert_str(context.track_id).is_equal(_design_id)
	assert_float(context.station).is_equal_approx(_station, 0.5)
	assert_str(Session.selection().id()).is_equal(_design_id)
	assert_array(_ids()).is_equal(["edit_alignment", "add", "cross_section_here", "profile_here", "line_speed", "view", "new_topic", "snapshot"])
	for item in _menu().items():
		assert_bool(RadialItems.is_enabled(item)).append_failure_message(String(item["id"])).is_true()
	await _choose("cross_section_here")
	assert_bool(_menu().is_open()).is_false()
	assert_bool(await _until(func() -> bool: return not editor.view().section().is_empty())).is_true()
	assert_str(editor.view().design_id()).is_equal(_design_id)
	assert_bool(await _until(func() -> bool: return absf(editor.view().station() - context.station) < 0.01)) \
		.append_failure_message("the section is at %s, the click was at %s" % [editor.view().station(), context.station]).is_true()
	editor.set_panel_shown(false)
	Session.layers().set_visible(CorridorSurfaces.LAYER_ID, false)


func test_a_signal_added_from_the_ring_stands_at_the_station_and_its_delete_is_one_undo_step() -> void:
	if not await _scene():
		return
	await _stand_over(_axis_at(_station))
	var before := await _object_ids()
	await _click(_to_window(_axis_at(_station)), MOUSE_BUTTON_RIGHT)
	await _choose("add")
	await _choose("add_signal")
	if _menu().is_open():
		var sha := String(_main.library_editor().catalogue().entry_named(_SIGNAL)["sha256"])
		await _choose("add:%s" % sha)
	assert_bool(await _until(func() -> bool: return Session.selection().kind() == SelectionState.KIND_OBJECT)).is_true()
	var id := Session.selection().id()
	assert_array(before).not_contains([id])
	var layer: ObjectLayer = _main.library_editor().layer()
	assert_bool(await _until(func() -> bool: return layer.centre_of(id) != null and layer.size_of(id) > 0.0)).is_true()
	var placement: Dictionary = layer.object(id)["placement"]
	assert_str(String(placement["alignment_id"])).is_equal(_design_id)
	assert_float(float(placement["s"])).is_equal_approx(_station, 0.5)
	assert_float(float(placement["y"])).is_equal_approx(-3.1, 0.01)

	await _frames(3)
	assert_bool(_main.radial_menu().open_for_selection()).is_true()
	assert_str(_menu().context().id).is_equal(id)
	assert_array(_ids()).is_equal(["edit_object", "move_object", "duplicate_object", "array_object", "delete_object", "view", "new_topic", "snapshot"])
	await _choose("delete_object")
	assert_bool(await _until(func() -> bool: return layer.object(id).is_empty())).is_true()
	assert_array(await _object_ids()).is_equal(before)
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	assert_array(await _object_ids()).contains([id])
	assert_str((await Backend.request("history.undo", {})).type).is_equal("res")
	assert_array(await _object_ids()).is_equal(before)


func test_a_right_click_on_the_ground_offers_to_add_and_to_measure_and_a_tool_in_progress_keeps_its_click() -> void:
	if not await _scene():
		return
	await _stand_over(_axis_at(_station))
	var ahead := Origin.vector_of(Origin.diff64(_axis_at(_station + 1.0), _axis_at(_station)))
	var beside := _to_window(Origin.offset64(_axis_at(_station), Vector3.UP.cross(ahead).normalized(), 14.0))
	await _click(beside, MOUSE_BUTTON_RIGHT)
	assert_bool(_menu().context().on_ground()).append_failure_message(String(_menu().context().kind)).is_true()
	assert_array(_ids()).is_equal(["add", "measure_from_here", "stand", "view", "new_topic", "snapshot"])
	assert_float(_menu().context().offset).is_equal_approx(14.0, 1.5)
	await _choose("measure_from_here")
	var measure: MeasureEditor = _main.measure_editor()
	assert_bool(await _until(func() -> bool: return measure.tool().point_count() == 1)).is_true()
	await _click(beside, MOUSE_BUTTON_RIGHT)
	assert_bool(_menu().is_open()).is_false()
	measure.end_tool()


func test_label_here_joins_the_add_ring_and_opens_the_card_at_the_place() -> void:
	if not await _scene():
		return
	await _stand_over(_axis_at(_station))
	var ahead := Origin.vector_of(Origin.diff64(_axis_at(_station + 1.0), _axis_at(_station)))
	var beside := _to_window(Origin.offset64(_axis_at(_station), Vector3.UP.cross(ahead).normalized(), 14.0))
	await _click(beside, MOUSE_BUTTON_RIGHT)
	await _choose("add")
	assert_array(_ids()).contains(["label_here"])
	await _choose("label_here")
	var labels: LabelEditor = _main.label_editor()
	assert_bool(await _until(func() -> bool: return labels.card().visible)).is_true()
	assert_bool(_menu().is_open()).is_false()
	labels.end_tool()
	assert_bool(labels.card().visible).is_false()


func test_the_keyboard_opens_it_on_the_selection_and_escape_leaves_edit_mode_alone() -> void:
	if not await _scene():
		return
	assert_bool(await _main.alignment_editor().enter(_design_id)).is_true()
	_main.shell().focus_regions().focus(UiShell.REGION_VIEW)
	var key := InputEventKey.new()
	key.keycode = KEY_F10
	key.shift_pressed = true
	key.pressed = true
	get_viewport().push_input(key)
	assert_bool(_menu().is_open()).is_true()
	assert_int(_menu().hovered()).is_equal(0)
	assert_str(_menu().context().track_id).is_equal(_design_id)
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.pressed = true
	get_viewport().push_input(escape)
	assert_bool(_menu().is_open()).is_false()
	assert_bool(_main.alignment_editor().is_active()).is_true()
	_main.alignment_editor().leave()
