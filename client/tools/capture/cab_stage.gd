extends Node
## Pictures of the driver's cab, of a car's inside and of the view in front of the train (T-327), on a made-up line without a backend, so that they can be
## taken by software rendering too:
##
##     xvfb-run -a -s "-screen 0 1280x800x24" godot --path client res://tools/capture/cab_stage.tscn -- --out=<folder> --shots=emu_generic/cab/day
##
## A shot is `<catalogue file>/<view>/<day or evening>[/<key>=<value>...]` and several are split by commas. The views are cab, front, saloon and
## outside. The keys are the switches' names with their positions, `t` the run's time, `x`, `up` (over the floor) and `z` the camera's place in a car and `yaw` and `pitch`
## where it looks, `fov`, `car`, `look` and `locale`.

const _SUN := {"day": Vector2(38.0, 215.0), "evening": Vector2(1.0, 285.0)}

var _view: SubViewport
var _world := Node3D.new()
var _sun := DirectionalLight3D.new()
var _environment := WorldEnvironment.new()
var _cameras := CameraManager.new()
var _ride := CabRide.new()
var _playback := PlaybackController.new()
var _eye := Camera3D.new()
var _train: TrainsetNode
var _line: AlignmentTable
var _free := false


func _ready() -> void:
	var out := ""
	var shots := ""
	var wide := Vector2i(1280, 800)
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--out="):
			out = arg.trim_prefix("--out=")
		elif arg.begins_with("--shots="):
			shots = arg.trim_prefix("--shots=")
		elif arg.begins_with("--size="):
			var parts := arg.trim_prefix("--size=").split("x")
			wide = Vector2i(int(parts[0]), int(parts[1]))
	_view = SubViewport.new()
	_view.size = wide
	_view.msaa_3d = Viewport.MSAA_4X
	_view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(_view)
	_view.add_child(_world)
	_view.add_child(_environment)
	_view.add_child(_sun)
	_world.add_child(_playback)
	_world.add_child(_cameras)
	_world.add_child(_ride)
	_world.add_child(_eye)
	_line = CabLine.line()
	_draw_line()
	_ride.setup(func() -> Camera3D: return _eye if _free else _cameras.active_camera(), func() -> bool: return not _free and _cameras.mode() == CameraManager.Mode.CAB,
		func() -> bool: return true, _speeds)
	for shot in shots.split(",", false):
		await _take(shot, out)
	get_tree().quit()


func _take(shot: String, out: String) -> void:
	var parts := shot.split("/")
	var options := {}
	for part in parts.slice(3):
		options[part.get_slice("=", 0)] = part.get_slice("=", 1)
	TranslationServer.set_locale(options.get("locale", "en"))
	_board(parts[0], float(options.get("t", 118.0)))
	for id in CabSwitches.IDS:
		_ride.switches.set_position(id, int(options.get(String(id), 1 if id == CabSwitches.HEADLIGHTS else (2 if id == CabSwitches.BRIGHTNESS else 0))))
	var sun: Vector2 = _SUN[parts[2]]
	_sun.rotation_degrees = Vector3(-sun.x, sun.y, 0)
	_sun.light_energy = 1.3 if parts[2] == "day" else 0.25
	_sun.light_color = Color(1, 0.96, 0.9) if parts[2] == "day" else Color(1.0, 0.62, 0.38)
	_free = parts[1] in ["saloon", "outside"]
	_cameras.follow_enabled = not _free
	_cameras.set_mode({"cab": CameraManager.Mode.CAB, "front": CameraManager.Mode.FRONT}.get(parts[1], CameraManager.Mode.ORBIT))
	ViewLook.apply(StringName(options.get("look", String(ViewState.PRESENTATION))), _environment, _sun, _view)
	VehicleMaterials.set_evening(1.0 if parts[2] == "evening" else 0.0, get_tree())
	var camera := _cameras.active_camera()
	if _free:
		_eye.current = true
		var car := _train.car(int(options.get("car", 0)))
		var body := car.body().global_transform
		var place := Vector3(float(options.get("x", 0.0)), car._model.bands_in.y + float(options.get("up", 1.62)), float(options.get("z", 0.0)))
		_eye.global_transform = body * Transform3D(Basis(Vector3.UP, deg_to_rad(float(options.get("yaw", 0.0)))) * Basis(Vector3.RIGHT, deg_to_rad(float(options.get("pitch", -6.0)))), place)
		camera = _eye
	camera.near = 0.05
	camera.fov = float(options.get("fov", 75.0))
	if not _free:
		await get_tree().process_frame
		camera.rotation_degrees = Vector3(float(options.get("pitch", 0.0)), float(options.get("yaw", 0.0)), 0)
	for i in 5:
		await get_tree().process_frame
	if _ride.cab() != null:
		for i in 60:
			_ride.cab().advance(0.05)
		_ride.show_on_desk(_ride.readings())
	for i in 3:
		await RenderingServer.frame_post_draw
	var image := _view.get_texture().get_image()
	var file := "%s/%s.png" % [out, shot.replace("/", "_").replace("=", "")]
	image.save_png(file)
	print("shot %s: %d draw calls, %d triangles" % [file, _view.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_DRAW_CALLS_IN_FRAME),
		_view.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_PRIMITIVES_IN_FRAME)])


func _board(file: String, t: float) -> void:
	if _train != null:
		_playback.unbind()
		_train.free()
	var dto := CabLine.trainset(file)
	Session._trainsets[file] = dto
	Session._runs.assign([{"run_id": "made-up-run", "alignment_id": "made-up-line", "tier": "I130", "stale": false}])
	_train = TrainsetNode.build(dto)
	_world.add_child(_train)
	var run := CabLine.run()
	_playback.bind(_line, run, _train, TimelineState.new())
	_cameras.bind_subject(_train, _playback)
	_ride.bind(_train, _playback, _line)
	_playback.seek(t)


## The made-up line's `speeds.get`.
func _speeds(_method: String, _params: Dictionary) -> IpcEnvelope:
	return CabLine.speeds_reply()


## The ground, a ballast bed, sleepers, two rails and masts beside the line: only what a picture needs to be read.
func _draw_line() -> void:
	var ground := MeshInstance3D.new()
	var tool := VehicleShape.new()
	var step := 10.0
	var s := 0.0
	while s + step < 3000.0:
		var a := _pose(s)
		var b := _pose(s + step)
		for part: Array in [[-2.4, 2.4, -0.21, Color(0.34, 0.32, 0.30)], [-60.0, -2.4, -0.55, Color(0.22, 0.33, 0.14)], [2.4, 60.0, -0.55, Color(0.24, 0.34, 0.15)]]:
			tool.quad(VehicleShape.INNER, a * Vector3(part[0], part[2], 0), a * Vector3(part[1], part[2], 0), b * Vector3(part[1], part[2], 0), b * Vector3(part[0], part[2], 0), Vector3.UP, part[3])
		for x: float in [-0.7535, 0.7535]:
			for face: Array in [[x - 0.036, x + 0.036, 0.0, 0.0, Color(0.62, 0.62, 0.64)], [x - 0.036, x - 0.036, -0.17, 0.0, Color(0.25, 0.17, 0.12)], [x + 0.036, x + 0.036, -0.17, 0.0, Color(0.25, 0.17, 0.12)]]:
				tool.quad(VehicleShape.INNER, a * Vector3(face[0], face[2], 0), a * Vector3(face[1], face[3], 0), b * Vector3(face[1], face[3], 0), b * Vector3(face[0], face[2], 0),
					Vector3.UP if face[0] != face[1] else Vector3(face[0] - x, 0, 0), face[4])
		s += step
	ground.mesh = tool.build()
	_world.add_child(ground)
	var sleeper := BoxMesh.new()
	sleeper.size = Vector3(2.6, 0.16, 0.26)
	_scatter(sleeper, Color(0.55, 0.54, 0.51), 0.6, 1400.0, Transform3D(Basis.IDENTITY, Vector3(0, -0.24, 0)))
	var mast := BoxMesh.new()
	mast.size = Vector3(0.24, 7.6, 0.24)
	_scatter(mast, Color(0.45, 0.47, 0.47), 60.0, 3000.0, Transform3D(Basis.IDENTITY, Vector3(3.3, 3.4, 0)))


func _pose(s: float) -> Transform3D:
	var sample := _line.sample(s)
	return Transform3D(Basis(sample.rotation), sample.position)


func _scatter(mesh: Mesh, color: Color, spacing: float, to: float, offset: Transform3D) -> void:
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	mesh.surface_set_material(0, material)
	var many := MultiMesh.new()
	many.transform_format = MultiMesh.TRANSFORM_3D
	many.mesh = mesh
	many.instance_count = int(to / spacing)
	for i in many.instance_count:
		many.set_instance_transform(i, _pose(i * spacing) * offset)
	var node := MultiMeshInstance3D.new()
	node.multimesh = many
	_world.add_child(node)
