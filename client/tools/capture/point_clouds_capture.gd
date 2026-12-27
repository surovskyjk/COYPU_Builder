class_name PointCloudsCapture
extends RefCounted
## The pictures of a scan (T-314, scenario `point_clouds_1280`), driven by [CaptureDriver]: the scan from orbit in each of its colours, close
## up, and over the cross-section of the design. It measures the frame time with the budget of points drawn, too.

const CHECK := "point_clouds"
const TIMED_FRAMES := 120

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _field: PointCloudField
var _design := ""
var _table: AlignmentTable


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_field = main.point_clouds()


## The whole budget at the size the app draws the 3D view in: the scan from above, with no lower limit on the distance between points.
func _time_budget(station: float) -> void:
	_shell.set_chrome_visible(false)
	_field.finest_px = 0.0
	await _look(station, 70.0, 0.7, 0.9)
	await _settle()
	await _time_frames()
	await _driver._shot_png("scan_budget", CHECK)
	_field.finest_px = PointCloudTree.FINEST_PX


## Coroutine. Runs the block `{station, section_station, view_distance_m, yaw, pitch}` on the first design.
func run(block: Dictionary) -> void:
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)) and _design.is_empty():
			_design = String(entry.get("alignment_id", ""))
	_table = await Session.fetch_alignment_table(_design, 1.0)
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	var style := _field.style()
	await _look(float(block["station"]), float(block["view_distance_m"]), float(block["yaw"]), float(block["pitch"]))
	for mode in PointCloudStyle.MODES:
		style.set_mode(mode)
		await _settle()
		await _driver._shot_png("scan_orbit_%s" % mode, CHECK)
	await _time_budget(float(block["station"]))
	style.set_mode(PointCloudStyle.OWN)
	await _look(float(block["station"]), 9.0, float(block["yaw"]), 0.5)
	await _settle()
	await _driver._shot_png("scan_close", CHECK)
	_shell.set_chrome_visible(true)
	await _section(float(block["section_station"]))


func _settle() -> void:
	await _driver._frames(20)
	var settled: bool = await _driver._wait_until(_field.settled, 120.0)
	await _driver._frames(10)
	_driver._record_check(CHECK, "settled", settled and _field.drawn_points() > 0, {"points": _field.drawn_points(), "tiles": _field.attached_count()})


func _look(station: float, distance: float, yaw: float, pitch: float) -> void:
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(_table.position64_at(station))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(yaw, pitch, distance)
	await _driver._await_still_camera(camera_manager.active_camera())


## The frame time with the points drawn: the time the graphics card and the renderer take, which the screen's refresh does not hide.
func _time_frames() -> void:
	var viewport: RID = (_field.get_viewport() as Viewport).get_viewport_rid()
	RenderingServer.viewport_set_measure_render_time(viewport, true)
	await _driver._frames(10)
	var gpu := []
	var cpu := []
	for frame in TIMED_FRAMES:
		await _driver.get_tree().process_frame
		gpu.append(RenderingServer.viewport_get_measured_render_time_gpu(viewport))
		cpu.append(RenderingServer.viewport_get_measured_render_time_cpu(viewport) + RenderingServer.get_frame_setup_time_cpu())
	RenderingServer.viewport_set_measure_render_time(viewport, false)
	gpu.sort()
	cpu.sort()
	_driver._record_check(CHECK, "frame_time", _field.drawn_points() > 0, {
		"points": _field.drawn_points(), "size": str((_field.get_viewport() as Viewport).get_visible_rect().size),
		"gpu_ms_median": gpu[TIMED_FRAMES / 2], "gpu_ms_p95": gpu[int(TIMED_FRAMES * 0.95)],
		"cpu_ms_median": cpu[TIMED_FRAMES / 2], "cpu_ms_p95": cpu[int(TIMED_FRAMES * 0.95)],
	})


func _section(station: float) -> void:
	var corridor: CorridorEditor = _main.corridor_editor()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _design)
	var built: IpcEnvelope = await corridor.build(_design)
	if built == null or built.type != "res":
		_driver._errors.append("point_clouds: the corridor could not be built")
		return
	await corridor.set_panel_shown(true)
	var view := corridor.view()
	await view.request_station(station)
	var overlay := view.canvas().get_node("PointCloudSection") as PointCloudSection
	for mode: StringName in [PointCloudStyle.HEIGHT, PointCloudStyle.CLASS]:
		_field.style().set_mode(mode)
		var there: bool = await _driver._wait_until(func() -> bool: return overlay.point_count() > 0, 30.0)
		view.fit()
		await _driver._frames(20)
		_driver._record_check(CHECK, "section_%s" % mode, there, {"points": overlay.point_count(), "station": view.station()})
		await _driver._shot_png("scan_section_%s" % mode, CHECK)
	view.zoom_at(view.to_canvas(0.7535, float(view.section()["height"][0])), 1500.0 / view.view_scale())
	await _driver._frames(20)
	_driver._record_check(CHECK, "section_rail", view.view_scale() > 1000.0, {"scale": view.view_scale()})
	await _driver._shot_png("scan_section_rail", CHECK)
	await corridor.set_panel_shown(false)
