extends GdUnitTestSuite
## Live backend integration test for an unavailable online source (T-156 B2, F60, fix round 1). The test builds its own project before it
## runs: one online source saved before the provider cache (A2), with no body rows and no cache copy, so it opens unavailable. The file is
## written by the backend's writer, through the backend venv, into a temporary folder outside the repository. Its Layers row is greyed,
## with "unavailable" in its own column after its name; its eye is disabled; its tooltip and the Inspector give the backend's reason; and
## the project warnings name it. The test never skips.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 30.0
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
## The backend project and the helper that writes the project, both relative to the client folder (the repository layout). The helper
## runs through `uv run --no-sync` in the backend project, as the backend itself is started, so it uses the venv CI and the developer set up.
const _BACKEND := "../backend"
const _WRITER := "../tools/make_provider_snapshot_live_project.py"
const _PROVIDER_NAME := "Live test buildings"

var _folder := ""
var _path := ""


func before() -> void:
	# The writer runs before the backend starts. Run while the backend is connected, its blocking OS.execute would
	# hold the main thread past the heartbeat limit, and the backend would drop the connection (T-201).
	_path = _write_project()
	Backend.start()
	await _wait_until(func() -> bool: return Backend.state() == Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Backend.shutdown()


func after_test() -> void:
	Session.selection().clear()
	get_window().size = Vector2i(64, 64)
	_remove_folder()


## Writes the project through the backend's writer and returns its path. An empty string when the writer fails, which the test reports.
func _write_project() -> String:
	var root := ProjectSettings.globalize_path("res://")
	var uv := UvLocator.find_uv()
	if uv.is_empty():
		push_error("the live test could not locate 'uv' to run the project writer")
		return ""
	_folder = OS.get_temp_dir().path_join("coypu_b2_live_%d" % Time.get_ticks_msec())
	DirAccess.make_dir_recursive_absolute(_folder)
	var path := _folder.path_join("provider_before_cache.coypub")
	var output: Array = []
	var arguments := PackedStringArray(["run", "--no-sync", "--project", root.path_join(_BACKEND).simplify_path(), "python", "-X", "utf8",
		root.path_join(_WRITER).simplify_path(), path])
	var status := OS.execute(uv, arguments, output, true)
	if status != 0 or not FileAccess.file_exists(path):
		push_error("the project writer failed (exit %d): %s" % [status, "\n".join(PackedStringArray(output))])
		return ""
	return path


func _remove_folder() -> void:
	if _folder.is_empty() or not DirAccess.dir_exists_absolute(_folder):
		return
	for file_name: String in DirAccess.get_files_at(_folder):
		DirAccess.remove_absolute(_folder.path_join(file_name))
	DirAccess.remove_absolute(_folder)
	_folder = ""


func test_an_online_source_saved_without_its_cache_opens_greyed_with_its_reason() -> void:
	var path := _path
	assert_str(path).append_failure_message("the backend's writer did not write the project").is_not_empty()
	if path.is_empty():
		return
	var opened := await Backend.request("project.open", {"path": path})
	assert_str(opened.type).append_failure_message(str(opened.error)).is_equal("res")
	await Session.fetch_sources()
	await Session.refresh_project_warnings()

	var unavailable: Dictionary = {}
	for source: Dictionary in Session.sources():
		if not bool(source.get("available", true)):
			unavailable = source
			break
	assert_bool(unavailable.is_empty()).append_failure_message("no unavailable source is listed").is_false()
	var reason := String(unavailable.get("unavailable_reason", ""))
	assert_str(reason).append_failure_message("the backend gave no reason").is_not_empty()
	var source_id := String(unavailable["id"])

	var detail: Dictionary = await Session.fetch_source_detail(source_id)
	var origin: Variant = detail.get("origin")
	assert_bool(origin is Dictionary and String((origin as Dictionary).get("type", "")) == "provider") \
		.append_failure_message("the source is not an online source").is_true()

	var panel := LayersPanel.new()
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.size = Vector2(320.0, 600.0)
	get_window().size = Vector2i(320, 600)
	add_child(host)
	auto_free(host)
	host.add_child(panel)
	panel.size = Vector2(320.0, 600.0)
	await _wait_until(func() -> bool: return panel.row(LayersPanel.ROW_SOURCE, source_id) != null, _WAIT_SEC)
	var row := panel.row(LayersPanel.ROW_SOURCE, source_id)
	# The name is in column 0 and the word in column 1, so the name is what truncates (fix round 1, item 8).
	assert_str(row.get_text(0)).contains(_PROVIDER_NAME).append_failure_message("the row name is %s" % row.get_text(0))
	assert_str(row.get_text(1)).is_equal("unavailable")
	assert_str(row.get_tooltip_text(0)).contains(reason)
	assert_bool(_eye_disabled(row)).is_true()

	Session.selection().select(SelectionState.KIND_SOURCE, source_id)
	var inspector := InspectorPanel.new()
	add_child(inspector)
	auto_free(inspector)
	await _wait_until(func() -> bool: return inspector.field(&"reason") != null, _WAIT_SEC)
	assert_str((inspector.field(&"reason") as Label).text).is_equal(reason)

	var named := false
	for line: String in Session.project_warnings():
		named = named or line.contains(_PROVIDER_NAME)
	assert_bool(named).append_failure_message("no warning names the source: %s" % str(Session.project_warnings())).is_true()


func _eye_disabled(row: TreeItem) -> bool:
	for index in row.get_button_count(0):
		if row.get_button_id(0, index) == LayersPanel.EYE_BUTTON_ID:
			return row.is_button_disabled(0, index)
	return false


func _wait_until(condition: Callable, timeout_sec: float) -> bool:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while not condition.call() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return condition.call()
