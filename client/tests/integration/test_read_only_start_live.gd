extends GdUnitTestSuite
## T-343 against the real backend: `--read-only` takes no lock and refuses changes; the same file opened from the menu afterwards is edited.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _LONG_TIMEOUT_SEC := 60.0

var _path := ""
var _host: Node


func before() -> void:
	Backend.start()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(0.05).timeout
		elapsed += 0.05
	_host = Node.new()
	add_child(_host)


func after() -> void:
	_host.free()
	ProjectFiles._read_only_start = ""
	Session.replace_project({}, PackedStringArray())
	Backend.shutdown()
	if FileAccess.file_exists(_path):
		DirAccess.remove_absolute(_path)


func test_a_read_only_start_takes_no_lock_and_refuses_changes() -> void:
	assert_int(Backend.state()).is_equal(Backend.State.READY)
	_path = ProjectSettings.globalize_path("user://t343_live_%d.coypub" % Time.get_ticks_usec())
	var lock := _path + ".lock"
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	assert_str((await Backend.request("project.save", {"path": _path}, _LONG_TIMEOUT_SEC)).type).is_equal("res")
	assert_str((await Backend.request("project.new", {})).type).is_equal("res")
	assert_bool(FileAccess.file_exists(lock)).is_false()

	var files := ProjectFiles.new()
	files.setup(_host)
	files.set_reload_override(func() -> void: pass)
	var locale := TranslationServer.get_locale()
	TranslationServer.set_locale("cs")
	var opened := await files.open_at_startup(_path, true)
	var warned := "\n".join(Session.project_warnings())
	TranslationServer.set_locale(locale)
	assert_bool(opened).is_true()
	assert_str(warned).contains("byl otevřen jen pro čtení").not_contains("opened")
	assert_bool(bool(Session.project_state()["read_only"])).is_true()
	assert_bool(ProjectFiles.is_read_only_start()).is_true()
	assert_bool(FileAccess.file_exists(lock)).is_false()
	var refused := await Backend.request("project.save", {})
	assert_str(refused.type).is_equal("err")
	assert_str(String(refused.error["code"])).is_equal("E_READ_ONLY")
	assert_str(Messages.of_error(refused.error)).contains("was opened for reading, so it cannot be changed or saved")
	TranslationServer.set_locale("cs")
	await Session.refresh_project_warnings()
	var answer := Messages.of_error(refused.error)
	TranslationServer.set_locale(locale)
	assert_str(answer).contains("byl otevřen jen pro čtení").not_contains("opened")
	assert_str("\n".join(Session.project_warnings())).contains("byl otevřen jen pro čtení").not_contains("opened")

	await files.open_file(_path)
	assert_bool(bool(Session.project_state()["read_only"])).is_false()
	assert_bool(ProjectFiles.is_read_only_start()).is_false()
	assert_bool(FileAccess.file_exists(lock)).is_true()
	assert_str((await Backend.request("project.save", {}, _LONG_TIMEOUT_SEC)).type).is_equal("res")
	await Backend.request("project.new", {})
