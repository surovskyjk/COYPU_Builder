extends GdUnitTestSuite
## T-342 against a real backend: the project's file is replaced on disk, and the File group saves only as the user answers.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _POLL_STEP_SEC := 0.05
const _OTHER := "another revision of the project"

var _made: Array[String] = []


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC


func after() -> void:
	ProjectFiles.forget_notice()
	Session.set_project_info({})
	Backend.shutdown()
	for path in _made:
		if FileAccess.file_exists(path):
			DirAccess.remove_absolute(path)


func _path(stem: String) -> String:
	var path := ProjectSettings.globalize_path("user://t342_%s_%d.coypub" % [stem, Time.get_ticks_usec()])
	_made.append(path)
	return path


func _replace(path: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(_OTHER)
	file.close()


func test_a_replaced_file_is_overwritten_only_when_the_user_says_so() -> void:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	var host: Node = auto_free(Node.new())
	add_child(host)
	var files := ProjectFiles.new()
	files.setup(host)
	var asked: Array[bool] = []
	var answers: Array[StringName] = [
		ReplacedFileDialog.CHOICE_KEEP, ReplacedFileDialog.CHOICE_KEEP, ReplacedFileDialog.CHOICE_SAVE_AS, ReplacedFileDialog.CHOICE_OVERWRITE]
	files.set_replaced_override(func(saving: bool) -> StringName:
		asked.append(saving)
		return answers.pop_front())
	var mine := _path("mine")
	files.set_pick_override(func(_kind: StringName) -> String: return mine)

	var created := await Backend.request("project.new", {})
	assert_str(created.type).is_equal("res")
	Session.set_project_info(created.result)
	var path := _path("line")
	assert_bool(await files.save_to(path)).is_true()

	_replace(path)
	await files.look_at_file()  # Keep working
	await files.save_project()  # Cancel
	assert_str(FileAccess.get_file_as_string(path)).is_equal(_OTHER)
	await files.save_project()  # Save As
	assert_str(FileAccess.get_file_as_string(path)).is_equal(_OTHER)
	assert_str(String(Session.project_state()["path"]).replace("\\", "/")).is_equal(mine)  # the backend answers with the system's separators

	_replace(mine)
	await files.save_project()  # Overwrite
	assert_str(FileAccess.get_file_as_bytes(mine).slice(0, 6).get_string_from_ascii()).is_equal("SQLite")
	await files.save_project()
	await files.look_at_file()
	assert_array(asked).is_equal([false, true, true, true])


func test_the_new_file_opens_in_place_of_the_project() -> void:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	var host: Node = auto_free(Node.new())
	add_child(host)
	var files := ProjectFiles.new()
	files.setup(host)
	var reloads: Array[bool] = []
	files.set_reload_override(func() -> void: reloads.append(true))
	files.set_replaced_override(func(_saving: bool) -> StringName: return ReplacedFileDialog.CHOICE_OPEN)
	var other := _path("other")
	var newer := await Backend.request("project.new", {"crs": "EPSG:5514"})
	Session.set_project_info(newer.result)
	assert_bool(await files.save_to(other)).is_true()
	var created := await Backend.request("project.new", {})
	Session.set_project_info(created.result)
	var path := _path("line")
	assert_bool(await files.save_to(path)).is_true()
	assert_int(DirAccess.copy_absolute(other, path)).is_equal(OK)
	await files.look_at_file()
	assert_array(reloads).is_equal([true])
	var got := await Backend.request("project.get", {})
	assert_str(String(got.result["project_id"])).is_equal(String(newer.result["project_id"]))
	assert_str(String((await Backend.request("project.file_state", {})).result["state"])).is_equal("same")
