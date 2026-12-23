class_name RunPlansCapture
extends RefCounted
## The pictures of several trains at once (T-295, scenario `run_plans_1280`), driven by [CaptureDriver]: "Make a plan…" makes a
## plan of the runs the scenario's project has on its two tracks, with a stop at the platforms, and the reverse service is timed so that two
## trams stand at the stop together. Then the pictures: the dialog, the meeting, the time-distance diagram and the turned one. Last it
## measures a frame and the draw calls with one train and with twelve.

const CHECK := "run_plans"
const MANY := 12

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _editor: RunPlansEditor


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_editor = main.run_plans()


## Coroutine. Runs the block `{tracks, stop_from, stop_to, view_distance_m, pitch, yaw}`.
func run(block: Dictionary) -> void:
	# A project of designs counts as ready before its runs are read.
	await _driver._wait_until(func() -> bool: return _main.playback() != null and _main.playback().is_bound(), 60.0)
	var tracks: Array[String] = []
	for wanted: String in block["tracks"]:
		for entry: Dictionary in Session.alignments():
			if String(entry.get("name", "")) == wanted:
				tracks.append(String(entry["alignment_id"]))
	var forward := await _run_on(tracks[0], 1) if tracks.size() == 2 else null
	var reverse := await _run_on(tracks[1], -1) if tracks.size() == 2 else null
	if forward == null or reverse == null:
		_driver._errors.append("run_plans: the tracks %s do not have a run each way" % [block["tracks"]])
		return
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	_shell.ribbon().set_active_tab(Ribbon.TAB_ANIMATE)
	_shell.select_bottom_tab(RunPlansEditor.TAB)
	await _driver._wait_until(func() -> bool: return not _editor.panel().make_button().disabled, 20.0)
	_editor.open_make()
	var dialog := _editor.dialog()
	dialog._interval.set_value(90.0)
	await _driver._frames(20)
	await _driver._shot_png("run_plans_dialog", CHECK)
	var stored := await dialog.submit()
	await _playing_once("")
	# Both stand at the stop at once: the service that would come first departs later by the difference.
	var ahead := float(forward.stop_times()[0]["arrive_s"]) - float(reverse.stop_times()[0]["arrive_s"]) + 3.0
	var plan: Dictionary = _editor.entries()[0]["plan"].duplicate(true) if stored else {}
	if plan.is_empty():
		_driver._errors.append("run_plans: the plan was not made: %s" % dialog.error_text())
		return
	plan["services"][0]["departure_s"] = maxf(-ahead, 0.0)
	plan["services"][1]["departure_s"] = maxf(ahead, 0.0)
	var before := _editor._built
	for service: Dictionary in plan["services"]:
		service["trains"] = int(service["trains"])  # JSON gives a float
	if not is_zero_approx(ahead):  # else the plan is right as it was made
		await _set_plan(plan)
		await _playing_once(before)
	var trains := _editor.playback().trains()
	var meeting := maxf(maxf(-ahead, 0.0) + float(forward.stop_times()[0]["arrive_s"]), maxf(ahead, 0.0) + float(reverse.stop_times()[0]["arrive_s"])) + 4.0
	_main.playback().seek(meeting + 90.0)
	for i in trains.size():
		if trains[i].service == 0 and trains[i].repeat == 1:
			_editor.playback().follow(i)
	_shell.select_bottom_tab(UiShell.BOTTOM_TAB_TIMELINE)
	await _look(tracks[0], 0.5 * (float(block["stop_from"]) + float(block["stop_to"])), block)
	var standing := 0
	for i in _editor.playback().drawn():
		standing += int(trains[i].run.speed_at(_main.playback().time()) < 0.01)
	_driver._record_check(CHECK, "run_plans_meeting", standing >= 2, {"trains": trains.size(), "drawn": _editor.playback().drawn().size(), "standing": standing})
	await _driver._shot_png("run_plans_meeting", CHECK)
	_shell.select_bottom_tab(RunPlansEditor.TAB)
	await _driver._frames(30)
	_driver._record_check(CHECK, "run_plans_diagram", _editor.panel().view().line_count() == trains.size() and not _editor.panel().marks().is_empty(),
		{"lines": _editor.panel().view().line_count(), "marks": _editor.panel().marks().size()})
	await _driver._shot_png("run_plans_diagram", CHECK)
	_editor.panel().turn_button().button_pressed = true
	await _driver._frames(10)
	await _driver._shot_png("run_plans_turned", CHECK)
	_editor.panel().turn_button().button_pressed = false
	await _measure(tracks[0], forward, block)


func _run_on(track: String, direction: int) -> RunTable:
	for summary: Dictionary in Session.runs():
		if String(summary["alignment_id"]) == track and int(summary["direction"]) == direction:
			return await Session.fetch_run_table(String(summary["run_id"]))
	return null


func _set_plan(plan: Dictionary) -> void:
	var reply := await Backend.request("run_plan.set", {"id": _editor.playing(), "plan": plan})
	if reply == null or reply.type != "res":
		_driver._errors.append("run_plans: the plan was refused: %s" % ("" if reply == null else str(reply.error)))


## Coroutine. Waits until a plan plays that was built from something else than `before`.
func _playing_once(before: String) -> void:
	if not await _driver._wait_until(func() -> bool: return _editor.is_playing() and _editor._built != before, 30.0):
		_driver._errors.append("run_plans: the plan did not play")


func _look(track: String, station: float, block: Dictionary) -> void:
	var table := await Session.fetch_alignment_table(track, 1.0)
	var manager: CameraManager = _main.camera_manager()
	manager.fly_to(table.position64_at(station), _shell.framing_offset_px())
	(manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera) \
		.set_view(float(block["yaw"]), float(block["pitch"]), float(block["view_distance_m"]))
	if not await _driver._await_still_camera(manager.active_camera()):
		_driver._errors.append("run_plans: the camera did not come to rest")
	await _driver._wait_settled("run_plans")


## Coroutine. A frame's time and the draw calls with one train and with twelve, all in the view and running.
func _measure(track: String, run: RunTable, block: Dictionary) -> void:
	var world: SubViewport = _main.world_viewport()
	var viewport := world.get_viewport_rid()
	RenderingServer.viewport_set_measure_render_time(viewport, true)
	var found := {}
	for amount: int in [1, MANY]:
		var before := _editor._built
		var service := {"run_id": run.run_id(), "departure_s": 0.0, "trains": amount}
		if amount > 1:
			service["repeat_s"] = 2.0
		await _set_plan({"name": "Measured", "services": [service], "headway_s": 0.0})
		await _playing_once(before)
		_main.playback().seek(26.0)
		await _look(track, 0.5 * (float(block["stop_from"]) + float(block["stop_to"])), block.merged({"view_distance_m": 220.0}, true))
		_main.playback().play()
		var process: Array = []
		var cpu: Array = []
		var gpu: Array = []
		for frame in 120:
			await _driver.get_tree().process_frame
			process.append(Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0)
			cpu.append(RenderingServer.viewport_get_measured_render_time_cpu(viewport))
			gpu.append(RenderingServer.viewport_get_measured_render_time_gpu(viewport))
		_main.playback().pause()
		var calls := RenderingServer.viewport_get_render_info(viewport, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE,
			RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME)
		for times: Array in [process, cpu, gpu]:
			times.sort()
		found[amount] = {"drawn": _editor.playback().drawn().size(), "process_ms": process[60], "render_cpu_ms": cpu[60], "gpu_ms": gpu[60], "draw_calls": calls}
	RenderingServer.viewport_set_measure_render_time(viewport, false)
	_driver._record_check(CHECK, "run_plans_cost", int(found[MANY]["drawn"]) == MANY, {"one": found[1], "twelve": found[MANY]})
