extends GdUnitTestSuite
## The first hour, the whole way with real clicks against the real backend (T-299, acceptance criterion 1): Draw design in an empty window
## opens New project; a tram line is drawn at the given place; Build corridor offers the section it lacks; Compute runs takes a vehicle of
## the catalogue; the run plays. The pointer goes through the window, as the user's does.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 60.0
const _MAIN_SCENE_PATH := "res://scene/main.tscn"
const _TRAM := "Generic three-section low-floor tram · Tram"

var _main: Node
var _reloads := 0
var _previous_window := Vector2i.ZERO


func before() -> void:
	Session.set_project_info({"project_id": "", "alignments": []})
	Backend.start()
	await _until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	if is_instance_valid(_main):
		_main.alignment_editor().leave()
		await _frames(5)
		_main.queue_free()
		await _frames(5)
	if _previous_window != Vector2i.ZERO:
		get_window().size = _previous_window
	Session.selection().clear()
	Session._drop_project_caches()
	Session.set_import_coypu_result({})
	Origin.clear_base_point()
	Backend.shutdown()


func _until(condition: Callable, timeout_s := _WAIT_SEC) -> bool:
	var started := Time.get_ticks_msec()
	while not bool(condition.call()) and Time.get_ticks_msec() - started < timeout_s * 1000.0:
		await get_tree().process_frame
	return bool(condition.call())


func _frames(count: int) -> void:
	for _frame in count:
		await get_tree().process_frame


func _open_scene() -> void:
	_main = (load(_MAIN_SCENE_PATH) as PackedScene).instantiate()
	get_tree().root.add_child(_main)
	_main.shell().project_files().set_reload_override(func() -> void: _reloads += 1)


func _button(viewport: Viewport, at: Vector2, pressed: bool, double := false) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = pressed
	event.double_click = double
	event.position = at
	event.global_position = at
	viewport.push_input(event)


func _move(viewport: Viewport, at: Vector2) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	viewport.push_input(motion)
	await get_tree().process_frame


func _click(viewport: Viewport, at: Vector2, double := false) -> void:
	await _move(viewport, at)
	_button(viewport, at, true, double)
	_button(viewport, at, false)
	await get_tree().process_frame


func _press(control: Control) -> void:
	assert_bool(control.is_visible_in_tree()).append_failure_message("%s is not shown" % control.name).is_true()
	if control.get_window() == get_window():
		await _click(get_viewport(), control.get_global_rect().get_center())
	else:
		await _click_dialog(control.get_screen_position() + control.size * 0.5)


## A dialog is a window of its own, so its clicks go the way the system delivers them: at the screen point, where the pointer is warped.
func _click_dialog(at: Vector2) -> void:
	Input.warp_mouse(at)
	await _frames(3)
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await _frames(2)
	for pressed: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.pressed = pressed
		event.position = at
		event.global_position = at
		Input.parse_input_event(event)
		await _frames(2)


func _command(tab: StringName, id: StringName) -> void:
	var ribbon: Ribbon = _main.shell().ribbon()
	await _frames(10)
	await _press(ribbon.tab_button(tab))
	assert_bool(await _until(func() -> bool: return ribbon.active_tab() == tab, 5.0)).append_failure_message("the tab %s did not open" % tab).is_true()
	await _frames(3)
	await _press(ribbon.button(id))


func _status() -> String:
	return _main.shell().status_message_text()


func test_from_an_empty_window_to_a_running_tram(timeout := 900000) -> void:
	if Backend.state() != Backend.State.READY:
		fail("the backend did not start")
		return
	_previous_window = get_window().size
	get_window().size = Vector2i(1280, 800)
	_open_scene()
	await _until(func() -> bool: return _main.shell().ribbon().button(Ribbon.CMD_DRAW_DESIGN) != null)
	var ribbon: Ribbon = _main.shell().ribbon()
	assert_bool(ribbon.is_command_enabled(Ribbon.CMD_BUILD_CORRIDOR)).append_failure_message("nothing is open").is_false()
	assert_bool(ribbon.is_command_enabled(Ribbon.CMD_RUNS_COMPUTE)).is_false()
	if is_failure():
		return

	# Draw design opens New project
	await _command(Ribbon.TAB_CONSTRUCT, Ribbon.CMD_DRAW_DESIGN)
	var dialog: NewProjectDialog = _main.shell().project_files().new_project_dialog()
	assert_bool(await _until(func() -> bool: return dialog.visible)).append_failure_message("New project did not open").is_true()
	if is_failure():
		return
	await _frames(10)
	await _press(dialog.start_button(NewProjectDialog.START_TEMPLATE))
	assert_bool(dialog.start_button(NewProjectDialog.START_TEMPLATE).button_pressed).append_failure_message("the click missed").is_true()
	if is_failure():
		return
	assert_bool(await _until(func() -> bool: return dialog.template_choice().item_count > 0)).is_true()
	for index in dialog.template_choice().item_count:
		if dialog.template_choice().get_item_text(index).begins_with("tram"):
			dialog.template_choice().select(index)
	dialog.place_fields()[0].text = "740000"
	dialog.place_fields()[1].text = "1040000"
	await _frames(10)
	await _press(dialog.get_ok_button())
	assert_bool(await _until(func() -> bool: return _reloads == 1)).append_failure_message(
		"dialog open: %s, start %s, error '%s', status '%s'" % [dialog.visible, dialog.start_button(NewProjectDialog.START_TEMPLATE).button_pressed,
			dialog.error_text(), _status()]).is_true()
	if is_failure():
		return
	_main.queue_free()
	await get_tree().process_frame
	_open_scene()
	var editor: AlignmentEditor = _main.alignment_editor()
	assert_bool(await _until(func() -> bool: return editor.draw_tool().is_active())).append_failure_message("the drawing did not start").is_true()
	if is_failure():
		return
	assert_bool(Origin.is_at(-740000.0, -1040000.0, 0.0)).append_failure_message("the place is not the base point").is_true()
	assert_bool(_main.shell().ribbon().is_command_enabled(Ribbon.CMD_BUILD_CORRIDOR)).is_true()
	# the first view is from above and wide enough for the template's 100 m radius
	var orbit := (_main.camera_manager() as CameraManager).camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	assert_bool(await _until(func() -> bool: return orbit.pitch() > 1.4 and orbit.distance() > 150.0)).is_true()
	await get_tree().create_timer(3.0).timeout  # the camera eases to its place
	if is_failure():
		return

	# four clicks across the view
	var free: Rect2 = _main.shell().free_view_rect()
	var origin: Vector2 = _main.shell().view_rect().position + free.get_center()
	var root := get_viewport()
	var reach := Vector2(free.size.x * 0.42, free.size.y * 0.2)
	await _click(root, origin + Vector2(-reach.x, reach.y))
	await _click(root, origin + Vector2(-reach.x * 0.2, reach.y))
	await _move(root, origin + Vector2(reach.x * 0.2, -reach.y))
	var card := editor.draw_readout().card()
	assert_bool(await _until(func() -> bool: return card.readout_text().contains("PI 1: R 100 m"))) \
		.append_failure_message(card.readout_text()).is_true()
	await _click(root, origin + Vector2(reach.x * 0.2, -reach.y))
	await _click(root, origin + Vector2(reach.x, -reach.y))
	if is_failure():
		return
	assert_int(editor.draw_tool().point_count()).is_equal(4)
	await _click(root, origin + Vector2(reach.x, -reach.y), true)
	assert_bool(await _until(func() -> bool: return editor.is_active())).append_failure_message(_status()).is_true()
	assert_bool(await _until(func() -> bool: return _status().begins_with("Design 1 made, "))).append_failure_message(_status()).is_true()
	if is_failure():
		return
	var design_id := editor.design_id()
	if is_failure():
		return

	# Build corridor offers the section
	await _command(Ribbon.TAB_CONSTRUCT, Ribbon.CMD_BUILD_CORRIDOR)
	var corridor: CorridorEditor = _main.corridor_editor()
	assert_bool(await _until(func() -> bool: return corridor.region_offer().visible)).append_failure_message(_status()).is_true()
	if is_failure():
		return
	assert_str(corridor.region_offer().sentence_text()).starts_with("Design 1 has no section yet.")
	assert_bool(await _until(func() -> bool: return not corridor.region_offer().get_ok_button().disabled)).is_true()
	await _frames(10)
	await _press(corridor.region_offer().get_ok_button())
	assert_bool(await _until(func() -> bool: return not corridor.region_offer().visible)) \
		.append_failure_message("the offer stays: '%s'" % corridor.region_offer().error_text()).is_true()
	if is_failure():
		return
	assert_bool(await _until(func() -> bool: return not corridor.build_of(design_id).is_empty(), _WAIT_SEC * 2.0)) \
		.append_failure_message("%s %s" % [_status(), corridor.region_offer().error_text()]).is_true()
	if is_failure():
		return

	# a vehicle, a run, and the run plays
	await _command(Ribbon.TAB_ANIMATE, Ribbon.CMD_RUNS_COMPUTE)
	var compute: RunComputeDialog = _main.shell().run_compute().dialog()
	assert_bool(await _until(func() -> bool: return compute.visible and not compute.add_vehicle_button().disabled)).is_true()
	if is_failure():
		return
	var popup := compute.add_vehicle_button().get_popup()
	var chosen := -1
	for index in popup.item_count:
		if popup.get_item_text(index) == _TRAM:
			chosen = index
	assert_int(chosen).is_greater_equal(0)
	if is_failure():
		return
	popup.id_pressed.emit(popup.get_item_id(chosen))
	assert_bool(await _until(func() -> bool: return compute.vehicle_boxes().size() == 1 and not compute.get_ok_button().disabled)) \
		.append_failure_message(compute.error_text()).is_true()
	if is_failure():
		return
	await _frames(10)
	await _press(compute.get_ok_button())
	assert_bool(await _until(func() -> bool: return _main.playback() != null and _main.playback().is_bound(), _WAIT_SEC * 2.0)) \
		.append_failure_message("%s %s" % [_status(), compute.error_text()]).is_true()
	if is_failure():
		return
	var playback: PlaybackController = _main.playback()
	var started := playback.time()
	playback.play()
	assert_bool(await _until(func() -> bool: return playback.time() > started + 1.0)).append_failure_message("the run does not play").is_true()
	assert_float(playback.current_speed()).is_greater(0.0)
