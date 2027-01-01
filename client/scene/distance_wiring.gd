class_name DistanceWiring
extends Node
## The composition root's part of the drawing distance (T-340): which mode of looking is in use and how far it reaches, once a frame, and
## who follows a change. It runs after the cameras and the VR rig, so what is drawn, streamed and hazed next belongs to one view.

var _main: Node
var _world: SubViewport
var _settings: UserSettings
var _environment: WorldEnvironment


func setup(main: Node, world: SubViewport, settings: UserSettings, environment: WorldEnvironment) -> void:
	name = "DistanceWiring"
	process_priority = 1001
	_main = main
	_world = world
	_settings = settings
	_environment = environment
	_settings.changed.connect(refresh)
	refresh()


func _exit_tree() -> void:
	DrawDistance.reset()


func _process(_delta: float) -> void:
	refresh()


## Takes the mode in use, its distance and its viewpoint.
func refresh() -> void:
	var cameras: CameraManager = _main.camera_manager()
	var session: XrSession = _main.xr_session()
	var rig := session.rig() if session != null and session.is_in_vr() else null
	var plan := rig == null and _main.path_camera() == null and cameras.mode() == CameraManager.Mode.PLAN
	var mode := mode_of(cameras.mode(), rig, _main.path_camera() != null)
	var metres := float(DrawDistance.FULL_M) if plan else float(_settings.draw_distance_m(mode))
	var height := 0.0
	var away := 0.0
	if plan:
		DrawDistance.set_reach(INF)
	elif mode == DrawDistance.TABLE:
		var table := rig.table_mode()
		var reach := minf(metres, table.model_radius())
		DrawDistance.set_reach(reach, table.focus_render(), rig.head_render().distance_to(table.focus_render()) + reach,
				DrawDistance.table_keep(metres, reach, table.denominator()))
	else:
		var camera: Camera3D = _main.path_camera() if _main.path_camera() != null else _main.view_camera()
		if mode == DrawDistance.VIEW and _main.path_camera() == null and camera.is_inside_tree():
			var focus := cameras.focus_point()
			away = camera.global_position.distance_to(focus)
			height = camera.global_position.y - focus.y
		var reach := metres + away
		DrawDistance.set_reach(reach)
		if not is_equal_approx(camera.far, reach * DrawDistance.FAR_PLANE):
			camera.far = reach * DrawDistance.FAR_PLANE
	var changed := DrawDistance.use(mode, metres, away)
	if mode == DrawDistance.TABLE:
		rig.camera().far = CameraRig.FAR_M  # metres of the room: the model ends by the cut, not by the far plane
		DrawDistance.set_haze(_environment.environment, INF, false)
	else:
		ViewLook.follow_reach(_environment.environment, height)
	if changed:
		ViewLook.follow_draw_distance(_world)
		get_tree().call_group(DrawDistance.FOLLOWERS, &"follow_draw_distance")


## The mode whose distance counts: a camera path is seen like the 3D view, and VR before a mode is chosen like the walk.
static func mode_of(desktop: CameraManager.Mode, rig: XrRig, on_path: bool) -> StringName:
	if rig != null:
		match rig.mode:
			XrRig.Mode.CAB, XrRig.Mode.FRONT:
				return DrawDistance.CAB
			XrRig.Mode.TABLE:
				return DrawDistance.TABLE
		return DrawDistance.WALK
	if on_path:
		return DrawDistance.VIEW
	match desktop:
		CameraManager.Mode.CAB, CameraManager.Mode.FRONT:
			return DrawDistance.CAB
		CameraManager.Mode.WAYSIDE:
			return DrawDistance.WALK
	return DrawDistance.VIEW
