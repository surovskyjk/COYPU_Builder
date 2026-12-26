class_name SurroundingsCapture
extends RefCounted
## The pictures of the surroundings (T-318, scenario `surroundings_1280`), driven by [CaptureDriver]: the ground, the trees, the buildings and
## the water from fixed places beside the scenario's first alignment, in the looks and at the sun times the block names. Each view waits
## until the terrain and the context have settled, and its manifest entry has the GPU time, the draw calls and the triangles of the view.

const CHECK := "surroundings"
const TIMED_FRAMES := 90

var _driver: Node
var _main: Node
var _shell: UiShell
var _table: AlignmentTable


func _init(driver: Node, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell


## Coroutine. Runs the block `{views: [{name, eye, target, look, sun_utc, cab_time_s, shift_m}]}`. An eye and a target are
## `[station, metres to the left, metres above the ground]`; a view with `cab_time_s` is the cab's own at that time of the run.
func run(block: Dictionary) -> void:
	_shell.set_chrome_visible(false)
	var sun := ""
	for view: Dictionary in block["views"]:
		if String(view["sun_utc"]) != sun:
			sun = view["sun_utc"]
			await _driver._set_sun_time(sun)
		Session.view().set_look(StringName(view["look"]))
		Session.view().set_show_overlays(false)
		if view.has("cab_time_s"):
			await _ride(float(view["cab_time_s"]))
		else:
			await _stand(view)
		await _driver._frames(20)
		await _driver._wait_for_terrain(String(view["name"]))
		await _driver._wait_for_context(String(view["name"]))
		if view.has("shift_m"):
			var at := Origin.render_origin()
			Origin.shift_to(at[0] + float(view["shift_m"]), at[1], at[2] - float(view["shift_m"]))
		await _driver._frames(20)
		if String(view["look"]) == String(ViewState.VR):  # no headset is there to give the VR look its shading rate
			(_main.world_viewport() as SubViewport).vrs_mode = Viewport.VRS_DISABLED
		await _driver._frames(10)
		await _driver._shot_png(String(view["name"]), CHECK)
		_driver._record_check(CHECK, String(view["name"]), true, await _cost())


func _ride(time_s: float) -> void:
	var playback: PlaybackController = _main.playback()
	playback.pause()
	playback.seek(time_s)
	await _driver._frames(2)
	_driver._activate_afresh(_main.camera_manager(), CameraManager.Mode.CAB)


func _stand(view: Dictionary) -> void:
	var camera_manager: CameraManager = _main.camera_manager()
	if _table == null:
		_table = await Session.fetch_alignment_table(String(Session.alignments()[0]["alignment_id"]), 1.0)
	_driver._activate_afresh(camera_manager, CameraManager.Mode.ORBIT)
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	# The ground is known once the tiles round the place are there: the first pose brings them, the second stands on them.
	for attempt in 2:
		var eye := _point(view["eye"])
		var target := _point(view["target"])
		rig.set_view(0.0, 0.1, eye.distance_to(target))
		rig.look_from(PackedFloat64Array([eye.x, eye.y, eye.z]), (target - eye).normalized())
		await _driver._await_still_camera(camera_manager.active_camera())
		if attempt == 0:
			await _driver._wait_for_terrain(String(view["name"]))


## The point `place` names, base-relative in Godot axes, over the shown ground, or over the track's height where there is none.
func _point(place: Array) -> Vector3:
	var at := _table.position_at(float(place[0]))
	var along := (_table.position_at(float(place[0]) + 1.0) - _table.position_at(float(place[0]) - 1.0)).normalized()
	at += Vector3(along.z, 0.0, -along.x).normalized() * float(place[1])
	var from := Origin.local(at.x, at.y + 500.0, at.z)
	var drop := TerrainOcclusion.of_field(_driver._terrain_field()).hit_t(from, Vector3.DOWN)
	return Vector3(at.x, (at.y + 500.0 - drop if is_finite(drop) else at.y) + float(place[2]), at.z)


## The median GPU time of the 3D view over [constant TIMED_FRAMES] frames, with the frame's draw calls and triangles.
func _cost() -> Dictionary:
	var viewport: SubViewport = _main.world_viewport()
	var rid := viewport.get_viewport_rid()
	RenderingServer.viewport_set_measure_render_time(rid, true)
	await _driver._frames(10)
	var times := PackedFloat64Array()
	for frame in TIMED_FRAMES:
		await _driver._frames(1)
		times.append(RenderingServer.viewport_get_measured_render_time_gpu(rid))
	RenderingServer.viewport_set_measure_render_time(rid, false)
	times.sort()
	return {
		"gpu_ms": snappedf(times[times.size() / 2], 0.01), "gpu_p95_ms": snappedf(times[times.size() * 95 / 100], 0.01),
		"shadow_draws": RenderingServer.viewport_get_render_info(rid, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_SHADOW,
				RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME),
		"draw_calls": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
		"triangles": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME),
		"texture_mb": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED) / 1048576,
		"buffer_mb": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED) / 1048576,
	}


## The views of a scenario's `surroundings` block; each problem found is put to `report`, a Callable of one text.
static func read(raw: Dictionary, report: Callable) -> Dictionary:
	var views: Array[Dictionary] = []
	for entry: Variant in raw.get("views", []):
		var view: Dictionary = entry if entry is Dictionary else {}
		var name := String(view.get("name", ""))
		if name.is_empty() or not view.has("sun_utc") or not ViewState.LOOKS.has(StringName(view.get("look", ""))):
			report.call("surroundings: a view needs a name, a look and a sun_utc, got %s" % JSON.stringify(entry))
		elif not view.has("cab_time_s") and ((view.get("eye", []) as Array).size() != 3 or (view.get("target", []) as Array).size() != 3):
			report.call("surroundings: %s needs cab_time_s, or an eye and a target of three numbers" % name)
		else:
			views.append(view)
	return {"views": views}
