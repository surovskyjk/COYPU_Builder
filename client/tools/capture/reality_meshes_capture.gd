class_name RealityMeshesCapture
extends RefCounted
## The pictures of a photogrammetric mesh beside a design (T-319, scenario `reality_meshes_1280`), driven by [CaptureDriver]: from 1 km, 100 m
## and 10 m, with the draw calls and the triangles in view, half opaque, and with the measure tool on its surface.

const CHECK := "reality_meshes"
const DISTANCES: Array[float] = [1000.0, 100.0, 10.0]

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell
var _field: RealityMeshField
var _table: AlignmentTable


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell
	_field = main.reality_meshes()


## Coroutine. Runs the block `{station, yaw, pitch}` on the first design.
func run(block: Dictionary) -> void:
	var design := ""
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)) and design.is_empty():
			design = String(entry.get("alignment_id", ""))
	_table = await Session.fetch_alignment_table(design, 1.0)
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	var station := float(block["station"])
	var yaw := float(block["yaw"])
	for distance in DISTANCES:
		await _look(station, distance, yaw, float(block["pitch"]))
		await _settle("%d m" % distance)
		await _driver._shot_png("mesh_%d" % distance, CHECK)
	var source := String(_field.meshes()[0]["source_id"])
	Session.selection().select(SelectionState.KIND_SOURCE, source)
	await _look(station, 40.0, yaw, 0.25)
	await Session.update_source(source, {"opacity": 0.5})
	await _settle("opacity")
	await _driver._shot_png("mesh_opacity", CHECK)
	await Session.update_source(source, {"opacity": 1.0})
	await _settle("opaque")
	var camera: Camera3D = _main.camera_manager().active_camera()
	var at: PackedFloat64Array = await _field.pick(camera, camera.get_viewport().get_visible_rect().size * 0.5)
	_driver._record_check(CHECK, "pick", at.size() == 3, {"point": Array(at)})


func _settle(what: String) -> void:
	await _driver._frames(20)
	var settled: bool = await _driver._wait_until(_field.settled, 120.0)
	await _driver._frames(10)
	var world := (_field.get_viewport() as Viewport).get_viewport_rid()
	_driver._record_check(CHECK, "settled at " + what, settled and _field.drawn_triangles() > 0, {
		"mesh_tiles": _field.drawn_tiles(), "mesh_triangles": _field.drawn_triangles(), "tiles_held": _field.attached_count(),
		"draw_calls_in_view": RenderingServer.viewport_get_render_info(world, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE,
			RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME),
		"triangles_in_view": RenderingServer.viewport_get_render_info(world, RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE,
			RenderingServer.VIEWPORT_RENDER_INFO_PRIMITIVES_IN_FRAME),
		"texture_mb": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED) / 1.0e6,
	})


func _look(station: float, distance: float, yaw: float, pitch: float) -> void:
	var camera_manager: CameraManager = _main.camera_manager()
	camera_manager.fly_to(_table.position64_at(station))
	var rig := camera_manager.camera_for(CameraManager.Mode.ORBIT).get_parent() as OrbitCamera
	rig.set_view(yaw, pitch, distance)
	await _driver._await_still_camera(camera_manager.active_camera())
