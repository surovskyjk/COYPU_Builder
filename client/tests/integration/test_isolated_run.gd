extends GdUnitTestSuite
## Proves the run is isolated (T-160): with `COYPU_BUILDER_HOME` set, the backend this suite spawns publishes its
## discovery record under that folder, and the client reads it from there. The platform's runtime folder gets no
## record for that backend. `tools/run_client_tests.py` sets the variable for a whole run; this suite sets it
## itself too, so the proof holds wherever it runs. The folders of the backend's config, caches and logs are proven
## by `backend/tests/test_paths.py`.

var _fixture: BackendFixture
var _had_home := false
var _saved_home := ""


func _home() -> String:
	return ProjectSettings.globalize_path("user://t160_run_home")


func before_test() -> void:
	_had_home = OS.has_environment(IpcDiscovery.HOME_ENV)
	_saved_home = OS.get_environment(IpcDiscovery.HOME_ENV)
	OS.set_environment(IpcDiscovery.HOME_ENV, _home())


func after_test() -> void:
	if _fixture != null:
		_fixture.stop()
		_fixture = null
	if _had_home:
		OS.set_environment(IpcDiscovery.HOME_ENV, _saved_home)
	else:
		OS.unset_environment(IpcDiscovery.HOME_ENV)
	_remove_tree(_home())


func _remove_tree(path: String) -> void:
	var dir := DirAccess.open(path)
	if dir == null:
		return
	for sub in dir.get_directories():
		_remove_tree(path.path_join(sub))
	for file_name in dir.get_files():
		dir.remove(file_name)
	DirAccess.remove_absolute(path)


func test_the_client_folders_lie_under_the_home() -> void:
	assert_str(IpcDiscovery.runtime_dir()).is_equal(_home().path_join("runtime"))
	assert_str(IpcProcessSupervisor.default_log_dir()).is_equal(_home().path_join("logs"))


func test_a_spawned_backend_publishes_its_record_under_the_home() -> void:
	_fixture = await BackendFixture.start()
	assert_that(_fixture).is_not_null()
	if _fixture == null:
		return
	var pid := _fixture.backend_pid()
	assert_int(pid).is_greater(0)
	var record_name := "backend-%d.json" % pid
	assert_bool(FileAccess.file_exists(_home().path_join("runtime").path_join(record_name))).is_true()
	var pids: Array[int] = []
	for record in IpcDiscovery.records_in(IpcDiscovery.runtime_dir()):
		pids.append(int(record["pid"]))
	assert_bool(pids.has(pid)).is_true()


func test_the_backend_record_is_not_in_the_platform_runtime_folder() -> void:
	_fixture = await BackendFixture.start()
	assert_that(_fixture).is_not_null()
	if _fixture == null:
		return
	var pid := _fixture.backend_pid()
	OS.unset_environment(IpcDiscovery.HOME_ENV)
	var platform_runtime := IpcDiscovery.runtime_dir()
	OS.set_environment(IpcDiscovery.HOME_ENV, _home())
	assert_str(platform_runtime).is_not_equal(_home().path_join("runtime"))
	assert_bool(FileAccess.file_exists(platform_runtime.path_join("backend-%d.json" % pid))).is_false()
