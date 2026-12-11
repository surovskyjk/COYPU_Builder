extends GdUnitTestSuite
## Live backend test of the undo shortcuts (T-166 B1). The real backend, one synthetic terrain file copied into user:// (outside the
## repository), and a UiShell mounted as the shell unit tests mount it. Ctrl+Z undoes a source rename (a T-157 edit) in the Layers and
## the Inspector panels. Ctrl+Z in a focused text field is left to the field, so the rename stays. The window title shows unsaved
## changes after an edit, and no longer after the undo back to the saved position.
##
## Tests run in declaration order and share the backend. Each one opens its own project with `project.new`.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _REPLY_TIMEOUT_SEC := 90.0
const _POLL_STEP_SEC := 0.05
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _FIXTURE_FINE := "res://tests/fixtures/terrain/synthetic_tin.xml"
const _FILE_FINE := "user://coypu_history_live_fine.xml"
const _FILE_PROJECT := "user://coypu_history_live_project.coypub"
const _SETTINGS := {"horizontal_crs": "EPSG:5514"}
const _RENAMED := "Renamed for the history test"


func before() -> void:
	_copy_fixture(_FIXTURE_FINE, _FILE_FINE)
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Backend.shutdown()
	for path in [_FILE_FINE, _FILE_PROJECT]:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func after_test() -> void:
	Session.selection().clear()


func test_ctrl_z_undoes_a_source_rename_in_the_layers_and_the_inspector() -> void:
	if not _require_ready():
		return
	var shell := await _mount_shell()
	assert_bool(await _open_project_with_terrain()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var source_id := String(Session.sources()[0]["id"])
	var original := String(Session.sources()[0]["name"])
	Session.selection().select(SelectionState.KIND_SOURCE, source_id)
	await _settle()

	await _rename(source_id)
	assert_bool(await _wait_until(func() -> bool: return _layers_name(shell, source_id) == _RENAMED, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the Layers panel did not show the rename").is_true()
	assert_bool(await _wait_until(func() -> bool: return _inspector_name(shell) == _RENAMED, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the Inspector did not show the rename").is_true()

	Input.parse_input_event(_ctrl(KEY_Z))
	await _settle()
	assert_bool(await _wait_until(func() -> bool: return _source_name(source_id) == original, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the undo did not reach the session's mirror").is_true()
	assert_bool(await _wait_until(func() -> bool: return _layers_name(shell, source_id) == original, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the Layers panel kept the renamed source").is_true()
	assert_bool(await _wait_until(func() -> bool: return _inspector_name(shell) == original, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the Inspector kept the renamed source").is_true()


func test_ctrl_z_in_a_focused_text_field_does_not_undo() -> void:
	if not _require_ready():
		return
	var shell := await _mount_shell()
	assert_bool(await _open_project_with_terrain()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var source_id := String(Session.sources()[0]["id"])
	Session.selection().select(SelectionState.KIND_SOURCE, source_id)
	await _settle()
	await _rename(source_id)
	assert_bool(await _wait_until(func() -> bool: return _inspector_name(shell) == _RENAMED, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the Inspector did not show the rename").is_true()

	var field := shell.inspector_panel().field(&"name") as LineEdit
	field.grab_focus()
	await _settle()
	Input.parse_input_event(_ctrl(KEY_Z))
	await _settle()
	await get_tree().create_timer(0.5).timeout
	assert_str(_source_name(source_id)).append_failure_message("Ctrl+Z in a text field undid the rename").is_equal(_RENAMED)
	var listed := await Backend.request("history.list", {})
	assert_str(listed.type).is_equal("res")
	var entries: Array = listed.result["entries"]
	assert_bool(bool(entries[-1]["applied"])).append_failure_message("the undo moved the cursor past the rename").is_true()


func test_the_title_shows_unsaved_changes_after_an_edit_and_not_after_undo_to_the_saved_revision() -> void:
	if not _require_ready():
		return
	var shell := await _mount_shell()
	assert_bool(await _open_project_with_terrain()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var source_id := String(Session.sources()[0]["id"])
	var saved := await Backend.request("project.save", {"path": _global(_FILE_PROJECT)})
	assert_str(saved.type).is_equal("res")
	assert_bool(await _wait_until(func() -> bool: return not _titled_unsaved(shell), _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the saved project's title shows unsaved changes").is_true()

	await _rename(source_id)
	assert_bool(await _wait_until(func() -> bool: return _titled_unsaved(shell), _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the title did not show the unsaved rename").is_true()
	assert_bool(bool(Session.project_state()["dirty"])).is_true()

	Input.parse_input_event(_ctrl(KEY_Z))
	await _settle()
	assert_bool(await _wait_until(func() -> bool: return not _titled_unsaved(shell), _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the title still shows unsaved changes after the undo to the saved revision").is_true()
	assert_bool(bool(Session.project_state()["dirty"])).is_false()


## The shell as the shell unit tests mount it: a host the size of the app, with the shell in it.
func _mount_shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	get_tree().root.add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


## Coroutine: a fresh project in EPSG:5514 with the synthetic terrain file imported as the terrain tests import it.
func _open_project_with_terrain() -> bool:
	var project := await Backend.request("project.new", {"crs": "EPSG:5514"})
	if project.type != "res":
		fail("project.new failed: %s" % str(project.error))
		return false
	var imported := await Backend.request("import.run", {
		"path": _global(_FILE_FINE), "kind": "terrain", "settings": _SETTINGS, "name": "Synthetic cutting",
	})
	if imported.type != "res":
		fail("import.run failed: %s" % str(imported.error))
		return false
	# the terrain field defines its layer when a viewport mounts; this shell has none, so the group is defined here
	# as the terrain tests define it (without it the Layers panel has no terrain group to show the source under)
	Session.layers().define(TerrainField.LAYER_ID, "Terrain")
	# the session's mirror of the project is read as the app reads it after a change: the base point the import set is
	# then the one the mirror holds, so a later refresh (after the undo) is not taken for a switch to another project
	var state := await Backend.request("project.get", {})
	if state.type == "res":
		Session.set_project_info(state.result)
	return true


## Coroutine: renames a source through the session, which is the T-157 edit the undo reverts.
func _rename(source_id: String) -> void:
	var updated: Variant = await Session.update_source(source_id, {"name": _RENAMED})
	assert_bool(updated is Dictionary).append_failure_message("the rename was not sent").is_true()


func _layers_name(shell: UiShell, source_id: String) -> String:
	var item := shell.layers_panel().row(LayersPanel.ROW_SOURCE, source_id)
	# the row reads "name", or "name · surface model" for a surface model: only the name is compared
	return "" if item == null else item.get_text(0).split(" · ")[0]


func _inspector_name(shell: UiShell) -> String:
	var field := shell.inspector_panel().field(&"name") as LineEdit
	return "" if field == null else field.text


func _titled_unsaved(shell: UiShell) -> bool:
	return shell.current_window_title().begins_with(ProjectFiles.DIRTY_MARK)


## The name of a source in the session's mirror, or "" when it is not listed.
func _source_name(source_id: String) -> String:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return String(source.get("name", ""))
	return ""


func _ctrl(keycode: Key, pressed: bool = true) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.ctrl_pressed = true
	event.pressed = pressed
	return event


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _wait_until(predicate: Callable, timeout_sec: float) -> bool:
	var started := Time.get_ticks_msec()
	while not predicate.call():
		if Time.get_ticks_msec() - started > timeout_sec * 1000.0:
			return false
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
	return true


func _require_ready() -> bool:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return false
	return true


func _await_state(target: Backend.State, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while Backend.state() != target and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return Backend.state() == target


func _copy_fixture(from_path: String, to_path: String) -> void:
	var file := FileAccess.open(to_path, FileAccess.WRITE)
	file.store_buffer(FileAccess.get_file_as_bytes(from_path))
	file.close()


static func _global(path: String) -> String:
	return ProjectSettings.globalize_path(path)
