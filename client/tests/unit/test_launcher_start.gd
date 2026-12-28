extends GdUnitTestSuite
## T-343: what another program that starts Builder relies on: `--read-only` and the list of recent projects. No backend.

const _PROJECT := "/projects/Trať 1.coypub"
const _OTHER := "/projects/other.coypub"

var _folder := ""
var _host: Node


func before_test() -> void:
	_folder = ProjectSettings.globalize_path("user://t343_%d" % Time.get_ticks_usec())
	_host = Node.new()
	add_child(_host)


func after_test() -> void:
	_host.free()
	ProjectFiles._read_only_start = ""
	Session.replace_project({}, PackedStringArray())
	Session.take_pending_status()
	if DirAccess.dir_exists_absolute(_folder):
		for file in DirAccess.get_files_at(_folder):
			DirAccess.remove_absolute(_folder.path_join(file))
		DirAccess.remove_absolute(_folder)


func _result(path: String, read_only := false) -> Dictionary:
	return {"project_id": "id-of-%s" % path.get_file(), "name": path.get_file().get_basename(), "path": path, "dirty": false,
		"read_only": read_only, "alignments": []}


## The File group of a new scene, with a backend that opens and saves whatever it is asked; the params of each call go to `calls`. An open
## reloads the scene, so each one takes a File group of its own.
func _files(calls: Array = [], settings: UserSettings = null) -> ProjectFiles:
	var files := ProjectFiles.new()
	files.setup(_host)
	files.settings = settings if settings != null else UserSettings.new("")
	files.set_recent_folder(_folder)
	files.set_reload_override(func() -> void: pass)
	files.set_request_override(func(method: String, params: Dictionary, _timeout_sec: float = 0.0) -> IpcEnvelope:
		calls.append([method, params])
		var envelope := IpcEnvelope.new()
		envelope.type = "res"
		envelope.result = _result(String(params.get("path", _PROJECT)), bool(params.get("read_only", false)))
		envelope.error = {}
		envelope.blobs = {}
		return envelope)
	return files


func _listed() -> Array[Dictionary]:
	return RecentProjectsFile.read(_folder.path_join(RecentProjectsFile.FILE_NAME))


func _listed_paths() -> Array:
	return _listed().map(func(entry: Dictionary) -> String: return entry["path"])


func test_the_switch_is_read_beside_the_project() -> void:
	var parsed := CliArgs.parse(PackedStringArray(["--project", _PROJECT, "--read-only"]))
	assert_dict(parsed).is_equal({"project": _PROJECT, "read_only": true})
	assert_bool(CliArgs.parse(PackedStringArray(["--project", _PROJECT])).has("read_only")).is_false()


func test_a_read_only_start_asks_the_backend_for_reading() -> void:
	var calls := []
	var files := _files(calls)
	assert_bool(await files.open_at_startup(_PROJECT, true)).is_true()
	assert_bool(bool(calls[0][1]["read_only"])).is_true()
	assert_bool(ProjectFiles.is_read_only_start()).is_true()
	calls.clear()
	await files.open_at_startup(_PROJECT)
	assert_bool((calls[0][1] as Dictionary).has("read_only")).is_false()


## The restart for VR opens for reading what the switch opened, and nothing the user opened since.
func test_the_restart_keeps_the_switch_only_for_its_own_project() -> void:
	var files := _files()
	var args := PackedStringArray(["--project", _PROJECT, "--read-only", "--profile-idealised"])
	await files.open_at_startup(_PROJECT, true)
	var next := XrRestart.arguments("", _PROJECT, XrRestart.own_args(args))
	assert_dict(CliArgs.parse(next.slice(next.find("--") + 1))).is_equal(
		{"profile_idealised": true, "read_only": true, "vr": true, "vr_resume": true, "project": _PROJECT})
	await _files().open_file(_OTHER)
	assert_str(String(Session.project_state()["path"])).is_equal(_OTHER)
	assert_array(Array(XrRestart.own_args(args))).not_contains(["--read-only"])
	await _files().open_file(_PROJECT)
	assert_str(String(Session.project_state()["path"])).is_equal(_PROJECT)
	Session.set_project_state(_result(_PROJECT, true))  # read-only again, now because somebody else edits it
	assert_array(Array(XrRestart.own_args(args))).not_contains(["--read-only"])


func test_the_window_title_says_read_only() -> void:
	assert_str(ProjectFiles.window_title("Kralupy", false, true)).is_equal("Kralupy (read-only) — COYPU Builder")
	assert_str(ProjectFiles.window_title("Kralupy", false)).is_equal("Kralupy — COYPU Builder")


## A `project.state` event does not carry the flag, so it stays for the same file; a Save As to another one is editable.
func test_the_state_keeps_read_only_until_the_file_changes() -> void:
	Session.replace_project(_result(_PROJECT, true), PackedStringArray())
	var event := _result(_PROJECT)
	event.erase("read_only")
	Session.set_project_state(event)
	assert_bool(bool(Session.project_state()["read_only"])).is_true()
	event["path"] = _OTHER
	Session.set_project_state(event)
	assert_bool(bool(Session.project_state()["read_only"])).is_false()


func test_the_list_follows_the_recent_menu() -> void:
	var files := _files()
	files.settings.push_recent("/projects/from before.coypub")
	files.publish_recent()
	assert_array(_listed()).is_equal([{"path": "/projects/from before.coypub", "used_at": null, "project_id": null}])
	await _files([], files.settings).open_file(_PROJECT)
	await _files([], files.settings).open_file(_OTHER)
	assert_array(_listed_paths()).is_equal([_OTHER, _PROJECT, "/projects/from before.coypub"])
	assert_array(_listed_paths()).is_equal(Array(files.settings.recent_files()))
	var first := _listed()[1]
	assert_str(first["project_id"]).is_equal("id-of-Trať 1.coypub")
	assert_str(first["used_at"]).ends_with("Z")
	assert_float(absf(Time.get_unix_time_from_system() - Time.get_unix_time_from_datetime_string(first["used_at"]))).is_less(120.0)
	await files.save_to(_PROJECT)
	assert_array(_listed_paths()).is_equal([_PROJECT, _OTHER, "/projects/from before.coypub"])
	files.open_recent(_OTHER)  # it does not exist, so it leaves the menu
	assert_array(_listed_paths()).is_equal([_PROJECT, "/projects/from before.coypub"])
	assert_array(Array(DirAccess.get_files_at(_folder))).is_equal([RecentProjectsFile.FILE_NAME])


## What another program opens for reading leaves the list alone; a copy of it that the user saves is the user's.
func test_a_read_only_start_is_not_a_recent_project() -> void:
	var files := _files()
	files.settings.push_recent(_OTHER)
	files.publish_recent()
	await files.open_at_startup(_PROJECT, true)
	assert_array(Array(files.settings.recent_files())).is_equal([_OTHER])
	assert_array(_listed_paths()).is_equal([_OTHER])
	await files.save_to("/projects/copy.coypub")
	assert_array(_listed_paths()).is_equal(["/projects/copy.coypub", _OTHER])


func test_the_file_has_the_agreed_format() -> void:
	assert_bool(RecentProjectsFile.write(_folder, PackedStringArray([_PROJECT]), _PROJECT, "an-id")).is_true()
	var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(_folder.path_join("recent-projects.json")))
	assert_array(data.keys()).contains_exactly_in_any_order(["format", "version", "projects"])
	assert_str(data["format"]).is_equal("coypu-recent-projects")
	assert_int(int(data["version"])).is_equal(1)
	assert_array((data["projects"][0] as Dictionary).keys()).contains_exactly_in_any_order(["path", "used_at", "project_id"])


func test_a_damaged_file_is_replaced() -> void:
	DirAccess.make_dir_recursive_absolute(_folder)
	for damaged in ["", "{", "[]", '{"format": 3, "version": "1", "projects": []}', '{"format": "coypu-recent-projects", "version": 1, "projects": [7, {}]}']:
		var file := FileAccess.open(_folder.path_join(RecentProjectsFile.FILE_NAME), FileAccess.WRITE)
		file.store_string(damaged)
		file.close()
		assert_array(_listed()).is_empty()
		assert_bool(RecentProjectsFile.write(_folder, PackedStringArray([_PROJECT]))).is_true()
		assert_array(_listed_paths()).is_equal([_PROJECT])


## A start whose menu says the same leaves the file alone.
func test_an_unchanged_list_is_not_written_again() -> void:
	RecentProjectsFile.write(_folder, PackedStringArray([_PROJECT]), _PROJECT, "an-id")
	var target := _folder.path_join(RecentProjectsFile.FILE_NAME)
	var file := FileAccess.open(target, FileAccess.READ_WRITE)
	file.seek_end()
	file.store_string("\n\n")
	file.close()
	var before := FileAccess.get_file_as_string(target)
	RecentProjectsFile.write(_folder, PackedStringArray([_PROJECT]))
	assert_str(FileAccess.get_file_as_string(target)).is_equal(before)


## Only the user's own settings are published: a capture and a test have others.
func test_other_settings_are_not_published() -> void:
	var files := _files()
	files.set_recent_folder("")
	files.settings.push_recent("/projects/never published.coypub")
	files.publish_recent()
	assert_array(RecentProjectsFile.read(RecentProjectsFile.folder().path_join(RecentProjectsFile.FILE_NAME)).map(
		func(entry: Dictionary) -> String: return entry["path"])).not_contains(["/projects/never published.coypub"])
