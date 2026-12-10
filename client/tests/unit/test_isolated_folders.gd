extends GdUnitTestSuite
## Unit tests for the per-user folders under `COYPU_BUILDER_HOME` (T-160): the runtime and log folders follow the
## override; unset or empty, they are the platform's own folders as before; the port wait starts from
## `COYPU_BUILDER_PORT_WAIT_SEC` (1 to 3600 s, anything else ignored) and an assignment still overrides it; the
## startup timeout the tests wait with is the port wait plus a margin. Each test sets and restores its own variables.

var _had_home := false
var _saved_home := ""
var _had_wait := false
var _saved_wait := ""
var _had_path := false
var _saved_path := ""
var _had_local := false
var _saved_local := ""
var _staged_winget := ""


func before_test() -> void:
	_had_home = OS.has_environment(IpcDiscovery.HOME_ENV)
	_saved_home = OS.get_environment(IpcDiscovery.HOME_ENV)
	_had_wait = OS.has_environment(IpcProcessSupervisor.PORT_WAIT_ENV)
	_saved_wait = OS.get_environment(IpcProcessSupervisor.PORT_WAIT_ENV)
	_had_path = OS.has_environment("PATH")
	_saved_path = OS.get_environment("PATH")
	_had_local = OS.has_environment("LOCALAPPDATA")
	_saved_local = OS.get_environment("LOCALAPPDATA")
	OS.unset_environment(IpcDiscovery.HOME_ENV)
	OS.unset_environment(IpcProcessSupervisor.PORT_WAIT_ENV)


func after_test() -> void:
	_restore(IpcDiscovery.HOME_ENV, _had_home, _saved_home)
	_restore(IpcProcessSupervisor.PORT_WAIT_ENV, _had_wait, _saved_wait)
	_restore("PATH", _had_path, _saved_path)
	_restore("LOCALAPPDATA", _had_local, _saved_local)
	if not _staged_winget.is_empty():
		_remove_tree(_staged_winget)
		_staged_winget = ""


func _restore(variable: String, had: bool, value: String) -> void:
	if had:
		OS.set_environment(variable, value)
	else:
		OS.unset_environment(variable)


func _home() -> String:
	return ProjectSettings.globalize_path("user://t160_home")


func _winget_root() -> String:
	return ProjectSettings.globalize_path("user://t160_winget")


func _remove_tree(path: String) -> void:
	var dir := DirAccess.open(path)
	if dir == null:
		return
	for sub in dir.get_directories():
		_remove_tree(path.path_join(sub))
	for file_name in dir.get_files():
		dir.remove(file_name)
	DirAccess.remove_absolute(path)


## Writes an empty `uv.exe` where the WinGet package folder keeps it, and returns its path. An empty file is enough:
## [UvLocator] only checks that the file exists.
func _stage_winget_uv(root: String) -> String:
	var package := root.path_join("Microsoft/WinGet/Packages/astral-sh.uv_x")
	DirAccess.make_dir_recursive_absolute(package)
	var exe := package.path_join("uv.exe")
	var file := FileAccess.open(exe, FileAccess.WRITE)
	assert_object(file).is_not_null()
	if file != null:
		file.close()
	return exe


func test_an_unset_home_leaves_the_runtime_folder_as_it_was() -> void:
	assert_str(IpcDiscovery.coypu_home()).is_empty()
	var runtime := IpcDiscovery.runtime_dir()
	assert_str(runtime).is_not_empty()
	assert_str(runtime).is_not_equal(_home().path_join("runtime"))
	if OS.get_name() == "Windows":
		assert_str(runtime).ends_with("COYPU Builder/runtime")
	else:
		assert_str(runtime).contains("coypu-builder")


func test_an_unset_home_leaves_the_log_folder_as_it_was() -> void:
	var folder := IpcProcessSupervisor.default_log_dir()
	assert_str(folder).is_not_empty()
	assert_str(folder).is_not_equal(_home().path_join("logs"))
	if OS.get_name() == "Windows":
		assert_str(folder).ends_with("COYPU Builder/logs")
	else:
		assert_str(folder).ends_with("coypu-builder/logs")


func test_an_empty_home_is_the_same_as_unset() -> void:
	var unset_runtime := IpcDiscovery.runtime_dir()
	var unset_logs := IpcProcessSupervisor.default_log_dir()
	OS.set_environment(IpcDiscovery.HOME_ENV, "")
	assert_str(IpcDiscovery.coypu_home()).is_empty()
	assert_str(IpcDiscovery.runtime_dir()).is_equal(unset_runtime)
	assert_str(IpcProcessSupervisor.default_log_dir()).is_equal(unset_logs)


func test_the_home_moves_the_runtime_folder_under_it() -> void:
	OS.set_environment(IpcDiscovery.HOME_ENV, _home())
	assert_str(IpcDiscovery.coypu_home()).is_equal(_home())
	assert_str(IpcDiscovery.runtime_dir()).is_equal(_home().path_join("runtime"))


func test_the_home_moves_the_log_folder_under_it() -> void:
	OS.set_environment(IpcDiscovery.HOME_ENV, _home())
	assert_str(IpcProcessSupervisor.default_log_dir()).is_equal(_home().path_join("logs"))


func test_the_runtime_folder_is_never_the_log_folder_under_the_home() -> void:
	OS.set_environment(IpcDiscovery.HOME_ENV, _home())
	assert_str(IpcProcessSupervisor.default_log_dir()).is_not_equal(IpcDiscovery.runtime_dir())


func test_the_port_wait_is_ten_seconds_when_the_variable_is_unset() -> void:
	var supervisor := IpcProcessSupervisor.new()
	assert_float(supervisor.port_wait_timeout_sec).is_equal(10.0)
	supervisor.free()


func test_the_port_wait_reads_the_variable_when_the_supervisor_is_made() -> void:
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, "60")
	var supervisor := IpcProcessSupervisor.new()
	assert_float(supervisor.port_wait_timeout_sec).is_equal(60.0)
	supervisor.free()


func test_an_assignment_overrides_the_variable() -> void:
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, "60")
	var supervisor := IpcProcessSupervisor.new()
	supervisor.port_wait_timeout_sec = 1.0
	assert_float(supervisor.port_wait_timeout_sec).is_equal(1.0)
	supervisor.free()


func test_an_invalid_port_wait_keeps_the_default() -> void:
	for raw in ["", "abc", "0", "-5", "  "]:
		OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, raw)
		assert_float(IpcProcessSupervisor.port_wait_from_environment(10.0)).is_equal(10.0)


func test_a_port_wait_outside_one_to_3600_seconds_or_not_finite_keeps_the_default() -> void:
	for raw in ["1e16", "1e10", "1e300", "1e400", "1e-9", "0.5", "3601", "inf", "nan"]:
		OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, raw)
		assert_float(IpcProcessSupervisor.port_wait_from_environment(10.0)).is_equal(10.0)


func test_the_port_wait_bounds_are_inclusive() -> void:
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, "1")
	assert_float(IpcProcessSupervisor.port_wait_from_environment(10.0)).is_equal(1.0)
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, "3600")
	assert_float(IpcProcessSupervisor.port_wait_from_environment(10.0)).is_equal(3600.0)


func test_a_valid_port_wait_is_read_as_a_number() -> void:
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, " 60 ")
	assert_float(IpcProcessSupervisor.port_wait_from_environment(10.0)).is_equal(60.0)
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, "2.5")
	assert_float(IpcProcessSupervisor.port_wait_from_environment(10.0)).is_equal(2.5)


func test_the_startup_timeout_is_the_port_wait_plus_a_margin() -> void:
	assert_float(IpcProcessSupervisor.startup_timeout_sec()).is_equal(15.0)
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, "60")
	assert_float(IpcProcessSupervisor.startup_timeout_sec()).is_equal(65.0)


func test_the_startup_timeout_outlasts_the_port_wait_so_the_supervisor_message_wins() -> void:
	OS.set_environment(IpcProcessSupervisor.PORT_WAIT_ENV, "1")
	assert_float(IpcProcessSupervisor.startup_timeout_sec()).is_greater(
		IpcProcessSupervisor.port_wait_from_environment(10.0)
	)


func test_the_wait_in_the_timeout_message_has_no_trailing_zero_for_whole_seconds() -> void:
	assert_str(IpcProcessSupervisor.wait_text(1.0)).is_equal("1")
	assert_str(IpcProcessSupervisor.wait_text(60.0)).is_equal("60")
	assert_str(IpcProcessSupervisor.wait_text(2.5)).is_equal("2.5")
	assert_str("(waited %s s)" % IpcProcessSupervisor.wait_text(2.5)).is_equal("(waited 2.5 s)")


func test_uv_is_found_through_the_winget_fallback_when_path_has_none() -> void:
	if OS.get_name() != "Windows":
		return  # the WinGet fallback is a Windows location; elsewhere `which` finds uv on PATH
	# A staged WinGet tree is the only place this test's uv can come from. The machine's own uv (a WinGet copy, or
	# the tool cache on a CI runner) is out of reach once PATH is empty and LOCALAPPDATA points at the stage.
	_staged_winget = _winget_root()
	_remove_tree(_staged_winget)
	var staged := _stage_winget_uv(_staged_winget)
	OS.set_environment("LOCALAPPDATA", _staged_winget)
	OS.set_environment("PATH", "")
	assert_str(UvLocator.find_uv()).is_equal(staged)
