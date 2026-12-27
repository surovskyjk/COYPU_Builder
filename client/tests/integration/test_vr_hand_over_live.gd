extends TourLiveSuite
## The end of the VR software on a real backend (T-326): the unsaved work and the place survive it, also when the backend hangs, and the
## start that takes over opens them without a question. No VR runtime is started, and the seam stands for the new process.

## Ends with the system's own answer, 0 when the process is suspended.
const SUSPEND := """
$ErrorActionPreference = 'Stop'
$api = Add-Type -PassThru -Name Suspend -Namespace Coypu -MemberDefinition '
[DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
[DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr process);'
$process = $api::OpenProcess(0x0800, $false, %d)
if ($process -eq [IntPtr]::Zero) { exit 2 }
exit $api::NtSuspendProcess($process)
"""

var _next: Array[PackedStringArray] = []


func after() -> void:
	MockXRInterface.unregister()
	await super.after()


func open_scene() -> void:
	await super.open_scene()
	main.library_editor().thumbnails().set_renderer(func(_entry: Dictionary) -> Image: return null)
	main.set_hand_over_seam(func(args: PackedStringArray) -> void: _next.append(args))


func _open_changed_sample() -> void:
	await until(func() -> bool: return shell().start_page().visible)
	await press(shell().start_page().sample_button())
	assert_bool(await until(func() -> bool: return tour().registry().holds("in_sample") and main.is_scene_ready())).is_true()


func test_the_work_goes_from_the_app_in_vr_to_the_next_start(timeout := 300000) -> void:
	var mock := MockXRInterface.register(true)
	await open_scene()
	await _open_changed_sample()
	assert_bool(bool(Session.project_state()["dirty"])).is_true()
	assert_bool(main.xr_session().enter()).is_true()
	await frames(10)
	var started := Time.get_ticks_msec()
	mock.quit_runtime()
	assert_bool(await until(func() -> bool: return _next.size() == 1, 5.0)).append_failure_message("nothing was handed over in 5 s").is_true()
	assert_float(float(Time.get_ticks_msec() - started)).is_less(TimingBudget.scaled(self, 4000.0))
	assert_bool(main.xr_session().is_in_vr()).is_false()
	assert_bool("--vr-left" in _next[0]).is_true()
	var left := _next[0][_next[0].find("--vr-left-work") + 1]
	assert_int(left.length()).is_equal(32)
	assert_str((await Backend.request("project.get", {})).error["code"]).is_equal("E_NO_PROJECT")
	# The next process: a new backend, and nothing known of the project.
	MockXRInterface.unregister()
	await _next_process()
	assert_bool(await main.shell().project_files().open_left_work("", left)).is_true()
	assert_int(Session.alignments().size()).is_equal(1)
	assert_bool(bool(Session.project_state()["dirty"])).is_true()


## The backend does not answer (stopped, as one that hangs): the hand-over is not held up, and the next start finds the work in the store.
func test_a_backend_that_hangs_costs_nothing(timeout := 300000) -> void:
	assert_bool(bool(Session.project_state()["dirty"])).is_true()  # the work the first test left open
	_stop_running(Backend._supervisor.backend_pid())
	var started := Time.get_ticks_msec()
	await main.hand_over(PackedStringArray())
	assert_float(float(Time.get_ticks_msec() - started)).is_less(TimingBudget.scaled(self, 3500.0))
	assert_array(Array(_next[-1])).append_failure_message("the backend answered").not_contains(["--vr-left-work"])
	await _next_process()
	assert_bool(await main.shell().project_files().open_left_work("", "")).is_true()
	assert_int(Session.alignments().size()).is_equal(1)


## A close leaves no lock beside the project: with nothing unsaved, after Save, and after Don't save. The backend's process is then ended
## as the app ends it, on Windows by force.
func test_a_normal_close_leaves_no_lock(timeout := 300000) -> void:
	var path := ProjectSettings.globalize_path("user://t326_close.coypub")
	await _next_process()
	await reopen()
	await _open_changed_sample()
	var files: ProjectFiles = main.shell().project_files()
	var quits := [0]
	main.set_quit_seam(func() -> void: quits[0] += 1)
	assert_str((await Backend.request("project.save", {"path": path})).type).is_equal("res")
	var kept_before: Array = (await Backend.request("recovery.list", {})).result["copies"]
	for how: StringName in [&"clean", &"save", &"discard"]:
		await files.open_at_startup(path)
		assert_bool(FileAccess.file_exists(path + ".lock")).append_failure_message("%s: the open project has no lock" % how).is_true()
		if how != &"clean":
			assert_str((await Backend.request("project.set_setting", {"key": "heights.system", "value": "Bpv %s" % how})).type).is_equal("res")
			assert_bool(await until(func() -> bool: return bool(Session.project_state()["dirty"]))).is_true()
		files.set_prompt_override(func(_name: String) -> StringName: return how)
		await main._close_requested()
		assert_bool(FileAccess.file_exists(path + ".lock")).append_failure_message("%s: the lock stayed" % how).is_false()
		await _next_process()
	assert_int(quits[0]).is_equal(3)
	assert_array((await Backend.request("recovery.list", {})).result["copies"]).is_equal(kept_before)
	DirAccess.remove_absolute(path)


## Stops every thread of the process `pid`, as if it hung: it stays there, holds its files and answers nothing. Windows has no signal for
## it; the call its own task manager suspends a process with is reached through PowerShell. The test fails when it did not work, since a
## backend that answers would prove nothing.
func _stop_running(pid: int) -> void:
	var out: Array = []
	var code := OS.execute("kill", ["-STOP", str(pid)]) if OS.get_name() != "Windows" else OS.execute("powershell.exe",
			["-NoProfile", "-NonInteractive", "-EncodedCommand", Marshalls.raw_to_base64((SUSPEND % pid).to_utf16_buffer())], out, true)
	assert_int(code).append_failure_message("the backend could not be stopped: %s" % str(out)).is_equal(0)


func _next_process() -> void:
	Backend.shutdown()
	Session.set_project_info({"project_id": "", "alignments": []})
	Backend.start()
	await until(func() -> bool: return Backend.state() == Backend.State.READY, IpcProcessSupervisor.startup_timeout_sec())
