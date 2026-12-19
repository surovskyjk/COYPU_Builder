class_name SeededBackend
extends RefCounted
## Starts the app's own [code]Backend[/code] with seeded ids (T-231 B): the backend reads
## [code]COYPU_BUILDER_ID_SEED[/code] when it starts, so the variable is set for the spawn only and put back once the
## backend is ready or has failed. Every id it makes then follows from the seed, the history position and the command.

const SEED_VARIABLE := "COYPU_BUILDER_ID_SEED"
const _POLL_STEP_SEC := 0.05


## Coroutine: true once the backend is ready, within the supervisor's start-up deadline.
static func start(seed: String) -> bool:
	var tree := Engine.get_main_loop() as SceneTree
	var had := OS.has_environment(SEED_VARIABLE)
	var previous := OS.get_environment(SEED_VARIABLE)
	OS.set_environment(SEED_VARIABLE, seed)
	Backend.start()
	var deadline := IpcProcessSupervisor.startup_timeout_sec()
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and Backend.state() != Backend.State.FAILED and elapsed < deadline:
		await tree.create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if had:
		OS.set_environment(SEED_VARIABLE, previous)
	else:
		OS.unset_environment(SEED_VARIABLE)
	return Backend.state() == Backend.State.READY


## Coroutine: runs [param args] through [code]uv run --project <backend>[/code] and returns its exit code, or -1 when it
## did not end within [param deadline_sec] (its process tree is then killed). Its output goes nowhere.
static func run_backend_command(args: PackedStringArray, deadline_sec: float) -> int:
	var tree := Engine.get_main_loop() as SceneTree
	var uv := UvLocator.find_uv()
	if uv.is_empty():
		return -1
	var backend_dir := ProjectSettings.globalize_path("res://").path_join("../backend").simplify_path()
	var full := PackedStringArray(["run", "--project", backend_dir])
	full.append_array(args)
	var pid := OS.create_process(uv, full)
	if pid <= 0:
		return -1
	var elapsed := 0.0
	while OS.is_process_running(pid) and elapsed < deadline_sec:
		await tree.create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	if OS.is_process_running(pid):
		if OS.get_name() == "Windows":
			OS.execute("taskkill", ["/F", "/T", "/PID", str(pid)])
		else:
			OS.kill(pid)
		return -1
	return OS.get_process_exit_code(pid)
