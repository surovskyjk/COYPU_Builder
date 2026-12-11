extends GdUnitTestSuite
## Live backend integration test for the re-import lifecycle (T-156 B1). The backend runs from this worktree on synthetic buildings files
## written into user:// (outside the repository). A re-import reports the added, changed and removed objects with their anchors. The change
## report, shown by the real shell, flies the orbit camera to an added building on a double-click and selects it. The Inspector's own
## controls hide a building (the mesh loses it), set and reset a height (the card's sentence follows), and show it again.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 30.0
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _FILE_A := "user://coypu_reimport_a.geojson"
const _FILE_B := "user://coypu_reimport_b.geojson"
const _BASE_E := -746250.0
const _BASE_N := -1025000.0
const _BASE_H := 178.5
const _CAMERA_POS := Vector3(190.0, 60.0, -10.0)
const _CAMERA_TARGET := Vector3(200.0, 0.0, -30.0)

var _field: ContextField
var _camera: Camera3D
var _manager: CameraManager
var _inspector: InspectorPanel
var _shell: UiShell
var _source_id := ""
var _window_size := Vector2i.ZERO


func before() -> void:
	Backend.start()
	await _wait_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Backend.shutdown()
	for path in [_FILE_A, _FILE_B]:
		DirAccess.remove_absolute(_global(path))


func before_test() -> void:
	_window_size = get_window().size
	Session.selection().clear()


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	if is_instance_valid(_field):
		_field.queue_free()
	if is_instance_valid(_camera):
		_camera.queue_free()
	if is_instance_valid(_inspector):
		_inspector.queue_free()
	_field = null
	_camera = null
	_inspector = null
	Session.selection().clear()
	get_window().size = _window_size


func test_a_reimport_names_the_added_changed_and_removed_objects_with_their_anchors() -> void:
	await _open_project()
	_write_file(_FILE_B, _footprints_changed())
	var reply := await _reimport(_FILE_B)
	assert_str(reply.type).is_equal("res")
	var changes: Dictionary = reply.result["changes"]
	assert_int(int(changes["added_count"])).is_equal(1)
	assert_int(int(changes["changed_count"])).is_equal(1)
	assert_int(int(changes["removed_count"])).is_equal(1)
	assert_int(int(changes["unchanged_count"])).is_equal(13)
	assert_str(String(changes["added"][0]["key"])).is_equal("n0")
	assert_str(String(changes["changed"][0]["key"])).is_equal("a1_0")
	assert_str(String(changes["removed"][0]["key"])).is_equal("a0_0")
	# The removed one keeps the anchor it had at the previous import; the added one has its own.
	assert_int((changes["removed"][0]["anchor"] as Array).size()).is_equal(3)
	assert_int((changes["added"][0]["anchor"] as Array).size()).is_equal(3)
	assert_bool(bool(changes["truncated"])).is_false()


func test_a_double_click_on_an_added_building_flies_to_it_and_selects_it() -> void:
	await _open_project()
	_start_field()
	await _await_attached()
	_write_file(_FILE_B, _footprints_changed())
	var reply := await _reimport(_FILE_B)
	_manager = CameraManager.new()
	add_child(_manager)
	auto_free(_manager)
	var shell := await _make_shell()
	shell.bind_camera_manager(_manager)
	shell.bind_context_field(_field)
	await shell.call("_on_reimported", reply.result, [])
	var report := shell.find_child("ChangeReportDialog", true, false) as ChangeReportDialog
	assert_bool(report.visible).append_failure_message("the report window is not shown after the re-import").is_true()
	assert_str(report.summary_text()).is_equal("1 added, 1 changed, 1 removed, 13 unchanged")
	assert_int(report.item_count(0)).append_failure_message("added tab items").is_equal(1)
	var added_id := String(reply.result["changes"]["added"][0]["id"])
	assert_bool(await _wait_until(func() -> bool: return not _field.find_object(added_id).is_empty(), _WAIT_SEC)) \
		.append_failure_message("the added building %s is not drawn after the re-import" % added_id).is_true()
	report.activate_item(0, 0)
	assert_bool(_manager.is_held()).is_true()
	await _wait_until(func() -> bool: return Session.selection().id() == added_id, _WAIT_SEC)
	assert_str(Session.selection().id()).append_failure_message("the added building %s was not selected" % added_id).is_equal(added_id)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CONTEXT))


func test_the_inspector_hides_sets_and_resets_a_building_and_the_mesh_follows() -> void:
	await _open_project()
	_start_field()
	await _await_attached()
	var object_id := _first_object_id()
	assert_bool(_field.select_object(object_id)).is_true()
	_inspector = InspectorPanel.new()
	add_child(_inspector)
	await get_tree().process_frame
	# The height first: the object is still drawn, so the card learns its new summary from the relisted tile.
	var revision_before := _field.revision()
	var applied: Dictionary = await Session.set_context_override(object_id, "buildings", false, 15.0, "")
	assert_bool(applied.has("error")).append_failure_message("override refused: %s" % str(applied)).is_false()
	assert_bool(await _wait_until(func() -> bool: return _field.revision() > revision_before, _WAIT_SEC)) \
		.append_failure_message("the field did not relist after the override").is_true()
	assert_bool(await _wait_until(func() -> bool: return _height_text().contains("set by you"), _WAIT_SEC)) \
		.append_failure_message("the card still says: %s" % _height_text()).is_true()
	assert_str(_height_text()).contains("Height 15.0 m: set by you (computed ")
	# Hide it through the card's toggle: its mesh leaves the tile, and the card says so.
	(_inspector.field(&"hide") as CheckBox).button_pressed = true
	assert_bool(await _wait_until(func() -> bool: return _field.find_object(object_id).is_empty(), _WAIT_SEC)).is_true()
	assert_bool(bool(Session.override_of(object_id).get("hidden", false))).is_true()
	assert_bool(await _wait_until(func() -> bool: return _hidden_text() == "Hidden by you.", _WAIT_SEC)).is_true()
	# Reset clears the height and keeps the object hidden.
	(_inspector.field(&"reset_height") as Button).pressed.emit()
	assert_bool(await _wait_until(func() -> bool: return Session.override_of(object_id).get("height_m") == null, _WAIT_SEC)).is_true()
	assert_bool(bool(Session.override_of(object_id).get("hidden", false))).is_true()
	# Show it again: the toggle clears the hidden flag and the object is drawn again.
	(_inspector.field(&"hide") as CheckBox).button_pressed = false
	assert_bool(await _wait_until(func() -> bool: return not _field.find_object(object_id).is_empty(), _WAIT_SEC)).is_true()


func _height_text() -> String:
	var row: Variant = _inspector.field(&"height")
	return (row as Label).text if row is Label else ""


func _hidden_text() -> String:
	var row: Variant = _inspector.field(&"hidden")
	return (row as Label).text if row is Label else ""


func _first_object_id() -> String:
	for tile: ContextTile in _field.attached_tiles().values():
		if not tile.objects.is_empty():
			return String(tile.objects[0].get("id", ""))
	return ""


func _await_attached() -> void:
	await _wait_until(func() -> bool: return _field.attached_count() > 0, _WAIT_SEC)


## Coroutine: the project with one synthetic buildings file, its base point set, and its sources listed.
func _open_project() -> void:
	_write_file(_FILE_A, _footprints_a())
	var project := await Backend.request("project.new", {
		"crs": "EPSG:5514",
		"base_point": {"easting": _BASE_E, "northing": _BASE_N, "height": _BASE_H},
	})
	assert_str(project.type).is_equal("res")
	Origin.set_base_point(_BASE_E, _BASE_N, _BASE_H)
	var imported := await Backend.request("import.run", {
		"path": _global(_FILE_A), "kind": "buildings", "settings": {"horizontal_crs": "EPSG:5514"}, "name": "Synthetic",
	})
	assert_str(imported.type).is_equal("res")
	_source_id = String(imported.result.get("source_id", ""))
	await Session.fetch_sources()


## Coroutine: a re-import of `path` into the source of the test.
func _reimport(path: String) -> IpcEnvelope:
	var reply := await Backend.request("import.run", {
		"path": _global(path), "kind": "buildings", "settings": {"horizontal_crs": "EPSG:5514"},
		"name": "Synthetic", "reimport_of": _source_id,
	})
	assert_str(reply.type).is_equal("res")
	await Session.fetch_sources()
	EventBus.sources_changed.emit("buildings")  # what the import dialog does after an import
	return reply


func _start_field() -> void:
	_camera = Camera3D.new()
	_camera.position = _CAMERA_POS
	add_child(_camera)
	_camera.look_at(_CAMERA_TARGET)
	_camera.make_current()
	_field = ContextField.new()
	add_child(_field)
	_field.set_camera(_camera)


## The shell in a window of its own size, as the layers tests make it.
func _make_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return _shell


func _wait_until(condition: Callable, timeout_sec: float) -> bool:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while not condition.call() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return condition.call()


static func _footprints_a() -> String:
	var features := []
	for j in 3:
		for i in 5:
			features.append(_feature("a%d_%d" % [i, j], _BASE_E + 10.0 + 20.0 * i, _BASE_N + 10.0 + 20.0 * j, 6.0 + float((i + j) % 5)))
	return JSON.stringify({"type": "FeatureCollection", "features": features})


## The same features with a0_0 removed, a1_0 taller, and one new footprint n0 east of the rest.
static func _footprints_changed() -> String:
	var features := []
	for j in 3:
		for i in 5:
			if i == 0 and j == 0:
				continue
			var height := 9.0 if i == 1 and j == 0 else 6.0 + float((i + j) % 5)
			features.append(_feature("a%d_%d" % [i, j], _BASE_E + 10.0 + 20.0 * i, _BASE_N + 10.0 + 20.0 * j, height))
	features.append(_feature("n0", _BASE_E + 200.0, _BASE_N + 30.0, 12.0))
	return JSON.stringify({"type": "FeatureCollection", "features": features})


static func _feature(id: String, e: float, n: float, height: float) -> Dictionary:
	var ring := [[e, n], [e + 8.0, n], [e + 8.0, n + 8.0], [e, n + 8.0], [e, n]]
	return {
		"type": "Feature", "id": id,
		"geometry": {"type": "Polygon", "coordinates": [ring]},
		"properties": {"building": "yes", "height": str(height)},
	}


static func _write_file(path: String, text: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(text)
	file.close()


static func _global(path: String) -> String:
	return ProjectSettings.globalize_path(path)
