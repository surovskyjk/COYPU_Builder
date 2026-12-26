extends GdUnitTestSuite
## Live backend integration test of a linked file (T-312, acceptance 5): a saved project imports a file as a link, the file changes on
## disk, the References window says so, and Reload takes the new content; then the other commands of a reference. A backend that has no reference methods yet skips it.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 30.0
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _FOLDER := "user://t312_live"
const _BASE_E := -746250.0
const _BASE_N := -1025000.0

var _shell: UiShell
var _folder_index := 0


func before() -> void:
	Backend.start()
	await _wait_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC, "a ready backend")


func after() -> void:
	Session._drop_project_caches()
	Backend.shutdown()


func after_test() -> void:
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null


func test_import_link_change_reload() -> void:
	var source_id := await _linked_houses()
	if source_id.is_empty():
		return
	var store := _shell.references().store()
	assert_str(String(store.reference(source_id)["state"])).is_equal("ok")
	assert_dict(store.reference(source_id)["files"][0]).contains_key_value("path", "data/houses.geojson")
	assert_bool(_shell.references().notice().visible).is_false()

	_write(_folder().path_join("data/houses.geojson"), 3)
	await store.check()
	assert_str(String(store.reference(source_id)["state"])).is_equal("changed")
	assert_str(_shell.references().notice().text).is_equal("1 reference changed")
	var panel := _shell.references().panel()
	panel.open(source_id)
	assert_bool(panel.action_button(ReferencesPanel.EMBED).disabled).is_true()
	var done := await store.reload(source_id)
	_assert_done(done)
	assert_int(int(done["result"]["added"])).is_equal(1)
	assert_str(String(store.reference(source_id)["state"])).is_equal("ok")
	assert_bool(_shell.references().notice().visible).is_false()


## The other commands, in the order a team meets them: the file moved, it has details, it goes into the project and out of it again, it
## lies in a named folder, and the project is packed.
func test_locate_details_storage_named_folder_and_pack() -> void:
	var source_id := await _linked_houses()
	if source_id.is_empty():
		return
	var store := _shell.references().store()
	DirAccess.make_dir_recursive_absolute(_folder().path_join("moved"))
	assert_int(DirAccess.rename_absolute(_folder().path_join("data/houses.geojson"), _folder().path_join("moved/town.geojson"))).is_equal(OK)
	await store.check()
	assert_str(String(store.reference(source_id)["state"])).is_equal("missing")
	_assert_done(await store.locate(source_id, _folder().path_join("moved")))
	assert_str(String(store.reference(source_id)["state"])).is_equal("ok")
	assert_dict(store.reference(source_id)["files"][0]).contains_key_value("path", "moved/town.geojson")

	_assert_done(await store.set_info(source_id, {"revision": "P02", "status": "shared", "author": "Survey team"}))
	assert_dict(store.reference(source_id)["info"]).contains_key_value("revision", "P02")
	_assert_done(await store.set_storage(source_id, "embedded"))
	assert_str(String(store.reference(source_id)["storage"])).is_equal("embedded")

	var shared := ProjectSettings.globalize_path("%s/shared" % _FOLDER)  # beside the project's folder, not in it
	DirAccess.make_dir_recursive_absolute(shared)
	_assert_done(await store.set_root("projectdata", shared))
	assert_str(String(store.folders().get("projectdata", ""))).is_not_empty()
	_assert_done(await store.set_storage(source_id, "linked", shared))
	assert_str(String(store.reference(source_id)["files"][0]["root"])).is_equal("projectdata")
	var path := await store.first_file(source_id)
	assert_bool(FileAccess.file_exists(path)).append_failure_message(path).is_true()

	_assert_done(await store.set_root("projectdata", ""))
	assert_str(String(store.reference(source_id)["state"])).is_equal("root_unmapped")
	_assert_done(await store.set_root("projectdata", shared))
	assert_str(String(store.reference(source_id)["state"])).is_equal("ok")
	var pack := _folder().path_join("plan_pack.zip")
	var packed := await store.pack(pack, "zip")
	_assert_done(packed)
	assert_bool(FileAccess.file_exists(pack)).is_true()
	assert_str(PackDialog.summary_of(packed["result"])).starts_with("Packed: plan_pack.zip with 1 linked file, ")
	_assert_done(await store.set_root("projectdata", ""))  # this computer's setting, which a later suite of the run would find
	await get_tree().process_frame  # the rows of the folders' list, which that rebuilt, are freed at the end of the frame


## Coroutine: a saved project with one linked file of two houses in its own folder, in a new shell. Returns the source's id, or "" when the
## backend has no reference methods.
func _linked_houses() -> String:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	_folder_index += 1
	var created := await Backend.request("project.new", {
		"crs": "EPSG:5514", "base_point": {"easting": _BASE_E, "northing": _BASE_N, "height": 178.5},
	})
	assert_str(created.type).is_equal("res")
	Session.set_project_info(created.result)  # what the shell does with a new project
	if (await Backend.request("reference.list")).type != "res":
		print("test_references_live: this backend has no reference.list; nothing was tested")
		return ""
	var file := _folder().path_join("data/houses.geojson")
	DirAccess.make_dir_recursive_absolute(file.get_base_dir())
	_write(file, 2)
	var saved := await Backend.request("project.save", {"path": _folder().path_join("plan.coypub")})
	assert_str(saved.type).append_failure_message(str(saved.error)).is_equal("res")
	_shell = auto_free(load(_SHELL_SCENE).instantiate())
	add_child(_shell)
	Session.set_project_state(saved.result)  # what the shell does after a save

	var inspected := await Backend.request("import.inspect", {"paths": [file], "kind": "buildings"}, 60.0)
	assert_str(String(inspected.result.get("storage", ""))).append_failure_message(str(inspected.error)).is_equal("embedded")  # a small file
	var imported := await Backend.request("import.run", {"paths": [file], "kind": "buildings", "format_id": "geojson", "name": "Houses",
		"settings": inspected.result["suggested_settings"], "storage": "linked", "place": "in_place"}, 120.0)
	assert_str(imported.type).append_failure_message(str(imported.error)).is_equal("res")
	var source_id := String(imported.result["source_id"])
	EventBus.sources_changed.emit("buildings")
	var store := _shell.references().store()
	await _wait_until(func() -> bool: return store.is_linked(source_id), _WAIT_SEC, "the linked source in the list")
	await store.check()
	return source_id


func _folder() -> String:
	return ProjectSettings.globalize_path("%s/%d" % [_FOLDER, _folder_index])


func _assert_done(done: Dictionary) -> void:
	assert_bool(bool(done["ok"])).append_failure_message(String(done["note"])).is_true()


func _write(path: String, count: int) -> void:
	var features: Array = []
	for index in count:
		var east := _BASE_E + 100.0 + 40.0 * index
		var ring := [[east, _BASE_N], [east + 10.0, _BASE_N], [east + 10.0, _BASE_N + 10.0], [east, _BASE_N + 10.0], [east, _BASE_N]]
		features.append({"type": "Feature", "id": "house-%d" % index, "properties": {"height": 6.0}, "geometry": {"type": "Polygon", "coordinates": [ring]}})
	var written := FileAccess.open(path, FileAccess.WRITE)
	written.store_string(JSON.stringify({"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:5514"}}, "features": features}))
	written.close()


func _wait_until(condition: Callable, timeout_sec: float, what: String) -> void:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while not condition.call() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	assert_bool(condition.call()).append_failure_message("%s was not reached in %s s" % [what, timeout_sec]).is_true()
