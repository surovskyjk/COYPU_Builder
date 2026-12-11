extends GdUnitTestSuite
## Live backend test for the Inspector's edits (T-143): the real backend, one synthetic terrain file imported as the terrain field's
## test imports it, and the Kralupy project for the alignment's idealised flag. The edits go through an InspectorPanel mounted here:
## a field is clicked, typed into and left with Enter, through Input.parse_input_event. A rename changes `source.list` and the Data
## sources entry, and asks the backend for no terrain tile. The licence and the attribution reach `source.get`. Toggling
## `profile_idealised` reaches `project.get`. Each edit marks the project unsaved. The fixtures are copied into user:// (outside the
## repository).
##
## Tests run in declaration order and share the backend. Each one opens its own project with `project.new`.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _REPLY_TIMEOUT_SEC := 90.0
const _POLL_STEP_SEC := 0.05
const _FIXTURE_FINE := "res://tests/fixtures/terrain/synthetic_tin.xml"
const _FILE_FINE := "user://coypu_inspector_live_fine.xml"
const _COYPU_FIXTURE_RELATIVE_PATH := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _SETTINGS := {"horizontal_crs": "EPSG:5514"}
const _RENAMED := "Renamed in the Inspector"
const _ATTRIBUTION := "Synthetic survey, 2026"
const _LICENCE := "CC0"
const _PANEL_SIZE := Vector2(320.0, 900.0)

## The terrain requests the field made since the test cleared the list (through the terrain seam, which passes each one on).
var _terrain_calls := PackedStringArray()
## The window size before a test made its panel fit the clicks; restored after each test.
var _window_size := Vector2i.ZERO


func before() -> void:
	_copy_fixture(_FIXTURE_FINE, _FILE_FINE)
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Session.set_terrain_request_override(Callable())
	Backend.shutdown()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_FILE_FINE))


func before_test() -> void:
	_window_size = get_window().size


func after_test() -> void:
	Session.set_terrain_request_override(Callable())
	Session.selection().clear()
	get_window().size = _window_size


## The seam records each terrain request and lets it reach the backend.
func _record_terrain(method: String, _params: Dictionary) -> Variant:
	_terrain_calls.append(method)
	return null


func test_a_rename_in_the_inspector_reaches_source_list_and_the_data_sources_and_asks_for_no_tile() -> void:
	if not _require_ready():
		return
	assert_bool(await _open_project_with_terrain()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var source_id := String(Session.sources()[0]["id"])

	# The field settles only with a camera over the data, as the terrain field's own tests place one (its _CAMERA_A).
	var camera := Camera3D.new()
	camera.position = Vector3(-2600.0, 150.0, 0.0)
	get_tree().root.add_child(camera)
	auto_free(camera)
	var field := TerrainField.new()
	get_tree().root.add_child(field)
	auto_free(field)
	field.set_camera(camera)
	assert_bool(await _wait_until(func() -> bool: return field.revision() >= 0 and field.settled(), _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the terrain field never listed and settled").is_true()
	await get_tree().process_frame

	_terrain_calls.clear()
	Session.set_terrain_request_override(Callable(self, "_record_terrain"))
	var panel := await _mount_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, source_id)
	await _settle()
	await _edit_through(panel, &"name", _RENAMED)
	assert_bool(await _wait_until(func() -> bool: return _source_name(source_id) == _RENAMED, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the rename was not sent").is_true()
	assert_bool(_project_dirty()).append_failure_message("the rename left the project saved").is_true()
	assert_str(await _backend_source_name(source_id)).is_equal(_RENAMED)

	# The field lists again, at the same revision, and the Data sources entry carries the new name.
	var listed := await _wait_until(func() -> bool: return _data_source_name(source_id) == _RENAMED, _REPLY_TIMEOUT_SEC)
	assert_bool(listed).append_failure_message("the Data sources entry kept the old name").is_true()
	assert_array(Array(_terrain_calls)).append_failure_message("calls: %s" % ", ".join(_terrain_calls)).not_contains(["terrain.tile"])

	var listing := await _terrain_state()
	assert_array(Array(listing["source_ids"])).contains([source_id])


func test_the_licence_and_the_attribution_typed_in_the_inspector_reach_source_get() -> void:
	if not _require_ready():
		return
	assert_bool(await _open_project_with_terrain()).is_true()
	assert_bool(await Session.fetch_sources()).is_true()
	var source_id := String(Session.sources()[0]["id"])
	var panel := await _mount_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, source_id)
	await _settle()

	await _edit_through(panel, &"attribution", _ATTRIBUTION)
	assert_bool(await _wait_until(func() -> bool: return _source_field(source_id, "attribution") == _ATTRIBUTION, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the attribution was not sent").is_true()
	assert_bool(_project_dirty()).append_failure_message("the attribution left the project saved").is_true()

	await _edit_through(panel, &"licence", _LICENCE)
	assert_bool(await _wait_until(func() -> bool: return _source_field(source_id, "licence") == _LICENCE, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the licence was not sent").is_true()
	assert_bool(_project_dirty()).append_failure_message("the licence left the project saved").is_true()

	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	assert_str(String(detail.get("attribution", ""))).is_equal(_ATTRIBUTION)
	assert_str(String(detail.get("licence", ""))).is_equal(_LICENCE)


func test_toggling_profile_idealised_in_the_inspector_on_the_kralupy_alignment_reaches_project_get() -> void:
	if not _require_ready():
		return
	var project := await Backend.request("project.new", {})
	assert_str(project.type).is_equal("res")
	var fixture_path := ProjectSettings.globalize_path("res://").path_join(_COYPU_FIXTURE_RELATIVE_PATH)
	assert_bool(await Session.import_coypu(fixture_path)).append_failure_message("the Kralupy project did not import").is_true()
	var alignments := Session.alignments()
	assert_int(alignments.size()).is_greater(0)
	if alignments.is_empty():
		return
	var alignment_id := String(alignments[0]["alignment_id"])

	var panel := await _mount_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, alignment_id)
	await _settle()
	await _click(panel.field(&"profile_idealised"))
	assert_bool(await _wait_until(func() -> bool: return _alignment_flag(alignment_id), _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the flag was not sent").is_true()
	assert_bool(_project_dirty()).append_failure_message("the flag left the project saved").is_true()

	var info := await Backend.request("project.get", {})
	assert_str(info.type).is_equal("res")
	var reached := false
	for entry: Variant in info.result.get("alignments", []):
		if String(entry.get("alignment_id", "")) == alignment_id:
			reached = bool(entry.get("profile_idealised", false))
	assert_bool(reached).append_failure_message("project.get does not show the flag").is_true()


## Coroutine: a fresh project in EPSG:5514, then the synthetic terrain file imported as the terrain field's test imports it.
func _open_project_with_terrain() -> bool:
	var project := await Backend.request("project.new", {"crs": "EPSG:5514"})
	if project.type != "res":
		fail("project.new failed: %s" % str(project.error))
		return false
	var imported := await Backend.request("import.run", {
		"path": _global(_FILE_FINE), "kind": "terrain", "settings": _SETTINGS, "name": "Synthetic cutting",
	})
	if imported.type != "res":
		fail("import of the terrain failed: %s" % str(imported.error))
		return false
	return true


## An InspectorPanel in a host of the dock's size. The window is made that large so the clicks land on the panel's rows.
func _mount_panel() -> InspectorPanel:
	get_window().size = Vector2i(_PANEL_SIZE)
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = _PANEL_SIZE
	get_tree().root.add_child(host)
	auto_free(host)
	var panel := InspectorPanel.new()
	host.add_child(panel)
	panel.size = _PANEL_SIZE
	await _settle()
	return panel


## Clicks the row `key` of the panel, types `text` into it and presses Enter: the way a user edits a field.
func _edit_through(panel: InspectorPanel, key: StringName, text: String) -> void:
	var edit := panel.field(key) as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text(text)
	await _send_key(KEY_ENTER)


func _click(control: Control) -> void:
	await _click_at(control.get_global_rect().get_center())


## Presses and releases the left button at `at`: the pointer is warped there, two frames pass, then the motion, the press and the
## release go through Input.parse_input_event.
func _click_at(at: Vector2) -> void:
	Input.warp_mouse(at)
	await get_tree().process_frame
	await get_tree().process_frame
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await get_tree().process_frame
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.global_position = at
	Input.parse_input_event(press)
	await get_tree().process_frame
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	release.position = at
	release.global_position = at
	Input.parse_input_event(release)
	await _settle()


func _send_key(keycode: Key) -> void:
	Input.parse_input_event(_key(keycode))
	await get_tree().process_frame
	Input.parse_input_event(_key(keycode, false))
	await _settle()


func _key(keycode: Key, pressed: bool = true) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = pressed
	return event


## Types `text`, one character per key press, through Input.parse_input_event.
func _type_text(text: String) -> void:
	for index in text.length():
		var code := text.unicode_at(index)
		var press := InputEventKey.new()
		press.unicode = code
		press.pressed = true
		Input.parse_input_event(press)
		await get_tree().process_frame
		var release := InputEventKey.new()
		release.unicode = code
		release.pressed = false
		Input.parse_input_event(release)
		await get_tree().process_frame
	await _settle()


## Clears a text field by moving to its end and pressing Backspace for each character it holds.
func _clear_field(edit: LineEdit) -> void:
	await _send_key(KEY_END)
	for _index in edit.text.length():
		await _send_key(KEY_BACKSPACE)


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## The name of a source in the session's mirror, or "" when it is not listed.
func _source_name(source_id: String) -> String:
	return _source_field(source_id, "name")


func _source_field(source_id: String, key: String) -> String:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return String(source.get(key, ""))
	return ""


## The name the backend lists for a source, asked through `source.list` directly.
func _backend_source_name(source_id: String) -> String:
	var listing := await Backend.request("source.list", {})
	if listing.type != "res":
		return ""
	for entry: Variant in listing.result.get("sources", []):
		if entry is Dictionary and String((entry as Dictionary).get("id", "")) == source_id:
			return String((entry as Dictionary).get("name", ""))
	return ""


func _alignment_flag(alignment_id: String) -> bool:
	for alignment: Dictionary in Session.alignments():
		if String(alignment.get("alignment_id", "")) == alignment_id:
			return bool(alignment.get("profile_idealised", false))
	return false


## The name of a source in the Data sources entries the terrain field publishes, or "" when there is none.
func _data_source_name(source_id: String) -> String:
	for entry: Dictionary in Session.data_sources():
		if String(entry.get("source_id", "")) == source_id:
			return String(entry.get("name", ""))
	return ""


func _project_dirty() -> bool:
	return bool(Session.project_state().get("dirty", false))


## The terrain revision and its source ids, from the first level that lists.
func _terrain_state() -> Dictionary:
	for level: int in [4, 3, 2, 1, 0]:
		var envelope := await Session.fetch_terrain_tiles(level)
		if envelope.type == "res":
			return {"revision": int(envelope.result.get("revision", -1)), "source_ids": envelope.result.get("source_ids", [])}
	return {"revision": -1, "source_ids": []}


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
