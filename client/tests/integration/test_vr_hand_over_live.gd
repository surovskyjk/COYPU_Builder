extends TourLiveSuite
## The end of the VR software on a real backend (T-326): the unsaved work and the place survive it, also when the backend hangs, and the
## start that takes over opens them without a question. No VR runtime is started, and the seam stands for the new process.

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
func test_a_backend_that_hangs_costs_nothing(timeout := 300000, do_skip := OS.get_name() == "Windows",
		skip_reason := "no signal to stop a process with") -> void:
	var hung := Backend._supervisor.backend_pid()
	OS.execute("kill", ["-STOP", str(hung)])
	var started := Time.get_ticks_msec()
	await main.hand_over(PackedStringArray())
	assert_float(float(Time.get_ticks_msec() - started)).is_less(TimingBudget.scaled(self, 3500.0))
	await _next_process()
	assert_bool(await main.shell().project_files().open_left_work("", "")).is_true()
	assert_int(Session.alignments().size()).is_equal(1)


func _next_process() -> void:
	Backend.shutdown()
	Session.set_project_info({"project_id": "", "alignments": []})
	Backend.start()
	await until(func() -> bool: return Backend.state() == Backend.State.READY, IpcProcessSupervisor.startup_timeout_sec())
