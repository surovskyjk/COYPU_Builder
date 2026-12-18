class_name Panorama360
extends Node
## A monoscopic 360° panorama of the live scene (T-235 Part A, contract 3; ADR 0025 §5): six square renders of 90° from the active
## camera's position (a cube), each `width / 4` pixels, turned into one `width` × `width / 2` equirectangular image by
## `cube_to_equirect.gdshader`. That resamples an image and computes no geometry; [CubeToEquirect] is the same mapping in GDScript.
##
## The cube is turned to the active camera's heading and kept level: the panorama's centre column faces the heading and its middle row
## is the horizon, whatever the camera's pitch and roll. The six cameras stand at the active camera's render position (ADR 0026 §3).
## The look, the settling and the file are handled as a still's are ([RealtimeStill]).

const MIN_WIDTH := 64
## The widest panorama: its faces stay within Godot's texture limit, and its picture is 16 384 × 8 192.
const MAX_WIDTH := RealtimeStill.MAX_TEXTURE_PX
const SHADER: Shader = preload("res://addons/coypu_output/cube_to_equirect.gdshader")
const FACE_UNIFORMS: Array[StringName] = [&"face_px", &"face_nx", &"face_py", &"face_ny", &"face_pz", &"face_nz"]

var budget_bytes := RealtimeStill.DEFAULT_BUDGET_BYTES
var settle_timeout_s := ViewSettle.DEFAULT_TIMEOUT_S

var _world: SubViewport
var _camera_source := Callable()
var _settle: ViewSettle
var _cancelled := false
var _busy := false
## Test seams: `(size: Vector2i, camera: Camera3D) -> Image` renders one face, and `(faces: Array[Image], width: int) -> Image` turns
## the faces into the panorama. Invalid in the application.
var _face_seam := Callable()
var _convert_seam := Callable()


## As [method RealtimeStill.setup]: the 3D view, the active camera and the view's settling.
func setup(world: SubViewport, camera_source: Callable, settle: ViewSettle) -> void:
	_world = world
	_camera_source = camera_source
	_settle = settle


## Test seams (see [member _face_seam]).
func use_seams(face: Callable, to_image: Callable) -> void:
	_face_seam = face
	_convert_seam = to_image


func is_busy() -> bool:
	return _busy


func cancel() -> void:
	if _busy:
		_cancelled = true


## Coroutine. Makes the panorama of `spec` (`{width, path, look}`) and returns `{ok: true, path, width, height, settle_s, render_s}`, or
## `{ok: false, key, args, message}`.
func capture(spec: Dictionary) -> Dictionary:
	var refused := check_spec(spec)
	if not refused.is_empty():
		return refused
	var width := int(spec["width"])
	var face := face_size(width)
	var samples := UserSettings.msaa_samples(_world.msaa_3d) if _world != null else 0
	if not RealtimeStill.fits(Vector2i(face, face), samples, budget_bytes) or not RealtimeStill.fits(Vector2i(width, width / 2), 0, budget_bytes):
		return RealtimeStill.too_large({"width": width, "height": width / 2})
	_busy = true
	_cancelled = false
	var result := await _capture(spec)
	_busy = false
	_cancelled = false
	return result


func _capture(spec: Dictionary) -> Dictionary:
	var width := int(spec["width"])
	var path := String(spec["path"])
	var look_before := RealtimeStill.use_look(String(spec.get("look", RealtimeStill.DEFAULT_LOOK)))
	var started := Time.get_ticks_usec()
	var settled: Dictionary = {"ok": true}
	if _settle != null:
		settled = await _settle.wait_settled(settle_timeout_s)
	var settle_s := (Time.get_ticks_usec() - started) / 1e6
	if not bool(settled.get("ok", false)):
		RealtimeStill.restore_look(look_before)
		return ViewSettle.not_settled(settled.get("pending", []))
	var render_started := Time.get_ticks_usec()
	var source := _active_camera()
	var position := source.global_position if source != null else Vector3.ZERO
	var heading := heading_basis(source.global_transform.basis if source != null else Basis())
	var faces := await render_faces(_world, source, position, heading, face_size(width))
	RealtimeStill.restore_look(look_before)
	if _cancelled:
		return RealtimeStill.cancelled()
	if faces.size() != CubeToEquirect.FACE_COUNT:
		return RealtimeStill.too_large({"width": width, "height": width / 2})
	var image := await to_equirect(faces, width)
	if _cancelled:
		return RealtimeStill.cancelled()
	if image == null or image.is_empty() or image.get_size() != Vector2i(width, width / 2):
		return RealtimeStill.too_large({"width": width, "height": width / 2})
	var written := RealtimeStill.write_png(RealtimeStill.reduce(image, width, width / 2), path)
	if written != OK:
		return RealtimeStill.write_failed(path, written)
	return {
		"ok": true, "path": path, "width": width, "height": width / 2, "settle_s": settle_s,
		"render_s": (Time.get_ticks_usec() - render_started) / 1e6,
	}


func _active_camera() -> Camera3D:
	if _camera_source.is_valid():
		return _camera_source.call() as Camera3D
	return _world.get_camera_3d() if _world != null else null


## Waits until the engine has drawn `frames` more frames, or the panorama is cancelled; a minimized window makes it wait, as a still does.
func _drawn(frames: int) -> void:
	var target := Engine.get_frames_drawn() + frames
	while Engine.get_frames_drawn() < target and not _cancelled:
		await get_tree().process_frame


## Checks a panorama's spec: `{}` when it is good, else the refusal.
static func check_spec(spec: Dictionary) -> Dictionary:
	for key: String in ["width", "path"]:
		if not spec.has(key):
			return RealtimeStill.bad_spec(key)
	if not (spec["width"] is int or spec["width"] is float) or int(spec["width"]) < MIN_WIDTH:
		return RealtimeStill.bad_spec("width")
	if not RealtimeStill.LOOKS.has(String(spec.get("look", RealtimeStill.DEFAULT_LOOK))):
		return RealtimeStill.bad_spec("look")
	if String(spec["path"]).is_empty():
		return RealtimeStill.bad_spec("path")
	if int(spec["width"]) > MAX_WIDTH:
		return RealtimeStill.too_large({"width": int(spec["width"]), "height": int(spec["width"]) / 2})
	return {}


## A face's side for a panorama `width` pixels wide.
static func face_size(width: int) -> int:
	return maxi(1, width / 4)


## The level frame of a camera whose basis is `camera_basis`: its -Z is the camera's heading in the horizontal plane, its +Y is up. A
## camera that looks straight up or down takes the heading of its own up axis.
static func heading_basis(camera_basis: Basis) -> Basis:
	var forward := -camera_basis.z
	forward.y = 0.0
	if forward.length_squared() < 1e-8:
		forward = camera_basis.y * (1.0 if camera_basis.z.y > 0.0 else -1.0)
		forward.y = 0.0
	if forward.length_squared() < 1e-8:
		forward = Vector3.FORWARD
	forward = forward.normalized()
	var back := -forward
	var right := Vector3.UP.cross(back)
	return Basis(right, Vector3.UP, back)


## The pose of face `face`'s camera at `position` in the level frame `heading`: it looks along the face's forward axis with the face's
## up axis at the top of its picture ([constant CubeToEquirect.FACE_FORWARD], [constant CubeToEquirect.FACE_UP]).
static func face_transform(face: int, position: Vector3, heading: Basis) -> Transform3D:
	var local := Basis.looking_at(CubeToEquirect.FACE_FORWARD[face], CubeToEquirect.FACE_UP[face])
	return Transform3D(heading * local, position)


## A face camera: 90° square, the near and far planes and the cull mask of `source`, the editing overlays left out unless shown.
static func make_face_camera(source: Camera3D) -> Camera3D:
	var camera := RealtimeStill.make_camera(source)
	camera.projection = Camera3D.PROJECTION_PERSPECTIVE
	camera.keep_aspect = Camera3D.KEEP_HEIGHT
	camera.fov = 90.0
	camera.h_offset = 0.0
	camera.v_offset = 0.0
	return camera


## Coroutine. The six faces, by face index, seen from `position` in the level frame `heading`, each `face` pixels square, over the world of
## `world`. Empty when a face could not be read.
func render_faces(world: SubViewport, source: Camera3D, position: Vector3, heading: Basis, face: int) -> Array[Image]:
	var faces: Array[Image] = []
	var camera := make_face_camera(source)
	var viewport: SubViewport = null
	if not _face_seam.is_valid():
		viewport = RealtimeStill.make_viewport(world, Vector2i(face, face))
		viewport.use_taa = false  # the camera turns between faces: TAA's history would ghost one face into the next
		add_child(viewport)
		viewport.add_child(camera)
		camera.current = true
	for index in CubeToEquirect.FACE_COUNT:
		if _cancelled:
			break
		camera.transform = face_transform(index, position, heading)
		var image: Image = null
		if _face_seam.is_valid():
			image = await _face_seam.call(Vector2i(face, face), camera)
		else:
			await _drawn(RealtimeStill.DRAWN_FRAMES)
			if _cancelled:
				break
			image = viewport.get_texture().get_image()
		if image == null or image.is_empty():
			break
		faces.append(image)
	if viewport != null:
		viewport.remove_child(camera)
		remove_child(viewport)
		viewport.free()
	camera.free()
	if faces.size() != CubeToEquirect.FACE_COUNT:
		faces.clear()
	return faces


## Coroutine. The equirectangular picture, `width` × `width / 2`, of the six `faces`: drawn by `cube_to_equirect.gdshader` on an
## offscreen canvas and read back.
func to_equirect(faces: Array[Image], width: int) -> Image:
	if _convert_seam.is_valid():
		return await _convert_seam.call(faces, width)
	var viewport := SubViewport.new()
	viewport.name = "EquirectViewport"
	viewport.size = Vector2i(width, width / 2)
	viewport.disable_3d = true
	viewport.transparent_bg = false
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	var rect := ColorRect.new()
	rect.size = Vector2(viewport.size)
	var material := ShaderMaterial.new()
	material.shader = SHADER
	for index in CubeToEquirect.FACE_COUNT:
		material.set_shader_parameter(FACE_UNIFORMS[index], ImageTexture.create_from_image(faces[index]))
	rect.material = material
	viewport.add_child(rect)
	add_child(viewport)
	await _drawn(RealtimeStill.DRAWN_FRAMES)
	var image := viewport.get_texture().get_image() if not _cancelled else null
	remove_child(viewport)
	viewport.free()
	return image
