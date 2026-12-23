class_name RealtimeStill
extends Node
## A still of the live scene in real time (T-235 Part A, contract 2; ADR 0025 §5). It renders an offscreen [SubViewport] that shares the
## 3D view's [World3D], with a camera of its own that copies the active camera's pose and field of view, waits for the view to settle
## ([ViewSettle]) and then for two drawn frames, reads the picture, reduces it by the supersampling factor with Lanczos and writes a PNG.
##
## The camera stands where the active camera stands in render space (ADR 0026 §3): nothing base-relative is sent to it. The offscreen
## viewport takes the 3D view's anti-aliasing and shadow atlas, so a still is drawn as the view is.
##
## The look. A still asks for a look (`presentation` by default). The environment, the sun and the streaming ranges of a look belong to
## the scene the two viewports share, so a look that is not the view's own is put on the view for the capture, and the view's own is
## put back after it. The editing overlays are left out of the still's camera unless the view shows them ([method ViewState.overlays_shown]).
##
## A still is written to `<path>.part` and renamed to `path` once it is whole, so a cancelled or failed still leaves no file. A size the
## GPU cannot hold is refused with [constant TOO_LARGE_KEY] before anything is allocated (see [method fits]), and a picture that comes
## back empty is refused with the same key; the viewport is freed either way and the session goes on.

const MAX_WIDTH := 7680
const MAX_HEIGHT := 4320
## Godot's largest 2D texture side.
const MAX_TEXTURE_PX := 16384
const SUPERSAMPLES: Array[int] = [1, 2]
const LOOKS: Array[String] = ["presentation", "engineering"]
const DEFAULT_LOOK := "presentation"
const TOO_LARGE_KEY := "output.still_too_large"
const BAD_SPEC_KEY := "output.bad_spec"
const WRITE_FAILED_KEY := "output.write_failed"
const CANCELLED_KEY := "output.cancelled"
## Frames drawn after settling before the picture is read.
const DRAWN_FRAMES := 2
## The frames drawn when the view uses TAA: the offscreen viewport starts without history, and a still camera's history settles in a
## few frames.
const TAA_FRAMES := 12
## The render buffers' size per pixel, for the check before a render: per pixel, plus per MSAA sample (one when MSAA is off). The
## verify-first probe (T-235 A) measured an offscreen viewport of 7 680 × 4 320 with SSAO, SSIL, SSR and a 4 096 px shadow atlas on the
## target PC: 57.5 bytes per pixel without MSAA, 84.7 with 2× and 114.9 with 4×. These constants cover them with about 10 % to spare.
const BYTES_PER_PX := 56
const BYTES_PER_SAMPLE_PX := 17
## The video memory a still's buffers may take. Godot reports no adapter's capacity, so the budget is fixed: on the target PC's 8 GB it
## holds a 7 680 × 4 320 still with MSAA 4× (about 4.1 GB by the estimate) and leaves the 3D view and the scene theirs. A
## 15 360 × 8 640 render (7 680 × 4 320 supersampled) needs about 16 GB with MSAA 4× and 9.7 GB without, so it is refused.
const DEFAULT_BUDGET_BYTES := 5 * 1024 * 1024 * 1024

## The budget [method fits] checks a still against; a test lowers it.
var budget_bytes := DEFAULT_BUDGET_BYTES
var settle_timeout_s := ViewSettle.DEFAULT_TIMEOUT_S

var _world: SubViewport
var _camera_source := Callable()
var _settle: ViewSettle
var _cancelled := false
var _busy := false
## Test seam: `(size: Vector2i, camera: Camera3D) -> Image`, awaited in place of the offscreen render. Invalid in the application.
var _render_seam := Callable()


## The 3D view whose world and settings a still copies, the active camera (a Callable `() -> Camera3D`) and the view's settling.
func setup(world: SubViewport, camera_source: Callable, settle: ViewSettle) -> void:
	_world = world
	_camera_source = camera_source
	_settle = settle


## Test seam (see [member _render_seam]).
func use_render_seam(render: Callable) -> void:
	_render_seam = render


func is_busy() -> bool:
	return _busy


## Stops the still being made at its next step; it returns [constant CANCELLED_KEY] and leaves no file.
func cancel() -> void:
	if _busy:
		_cancelled = true


## Coroutine. Makes the still of `spec` (`{width, height, supersample: 1 | 2, look: "presentation" | "engineering", path}`) and returns
## `{ok: true, path, width, height, settle_s, render_s}`, or `{ok: false, key, args, message}`. `settle_s` is the wait for the view to
## settle; `render_s` the time from then until the file is written.
func capture(spec: Dictionary) -> Dictionary:
	var refused := check_spec(spec)
	if not refused.is_empty():
		return refused
	var size := render_size(spec)
	var samples := UserSettings.msaa_samples(_world.msaa_3d) if _world != null else 0
	if not fits(size, samples, budget_bytes):
		return too_large(spec)
	_busy = true
	_cancelled = false
	var result := await _capture(spec, size)
	_busy = false
	_cancelled = false
	return result


func _capture(spec: Dictionary, size: Vector2i) -> Dictionary:
	var path := String(spec["path"])
	var look_before := use_look(String(spec.get("look", DEFAULT_LOOK)))
	var started := Time.get_ticks_usec()
	var settled := await _wait_settled()
	var settle_s := (Time.get_ticks_usec() - started) / 1e6
	if not bool(settled.get("ok", false)):
		restore_look(look_before)
		return ViewSettle.not_settled(settled.get("pending", []))
	if _cancelled:
		restore_look(look_before)
		return cancelled()
	var render_started := Time.get_ticks_usec()
	var camera := make_camera(_active_camera())
	var image := await _render(size, camera)
	camera.free()
	restore_look(look_before)
	if _cancelled:
		return cancelled()
	if image == null or image.is_empty() or image.get_size() != size:
		return too_large(spec)
	var width := int(spec["width"])
	var height := int(spec["height"])
	var reduced := reduce(image, width, height)
	if _cancelled:
		return cancelled()
	var written := write_png(reduced, path)
	if written != OK:
		return write_failed(path, written)
	return {
		"ok": true, "path": path, "width": width, "height": height, "settle_s": settle_s,
		"render_s": (Time.get_ticks_usec() - render_started) / 1e6,
	}


func _wait_settled() -> Dictionary:
	if _settle == null:
		return {"ok": true}
	return await _settle.wait_settled(settle_timeout_s)


func _active_camera() -> Camera3D:
	if _camera_source.is_valid():
		return _camera_source.call() as Camera3D
	return _world.get_camera_3d() if _world != null else null


## The picture of `camera` at `size`, drawn by an offscreen viewport over the 3D view's world. `camera` is not in a tree; the viewport
## takes it for the render and gives it back.
func _render(size: Vector2i, camera: Camera3D) -> Image:
	if _render_seam.is_valid():
		return await _render_seam.call(size, camera)
	var viewport := make_viewport(_world, size)
	add_child(viewport)
	viewport.add_child(camera)
	camera.current = true
	await _drawn(TAA_FRAMES if viewport.use_taa else DRAWN_FRAMES)
	var image := viewport.get_texture().get_image() if not _cancelled else null
	viewport.remove_child(camera)
	remove_child(viewport)
	viewport.free()
	return image


## Waits until the engine has drawn `frames` more frames, or the still is cancelled. A minimized window draws nothing: the wait goes on
## until it is shown again, and Cancel still ends it.
func _drawn(frames: int) -> void:
	var target := Engine.get_frames_drawn() + frames
	while Engine.get_frames_drawn() < target and not _cancelled:
		await get_tree().process_frame


## Checks a still's spec: `{}` when it is good, else the refusal ([constant BAD_SPEC_KEY], or [constant TOO_LARGE_KEY] for a size past
## 7 680 × 4 320 or past Godot's 16 384-pixel texture limit once supersampled).
static func check_spec(spec: Dictionary) -> Dictionary:
	for key: String in ["width", "height", "path"]:
		if not spec.has(key):
			return bad_spec(key)
	if not (spec["width"] is int or spec["width"] is float) or not (spec["height"] is int or spec["height"] is float):
		return bad_spec("width")
	if int(spec["width"]) < 1 or int(spec["height"]) < 1:
		return bad_spec("width")
	if not SUPERSAMPLES.has(int(spec.get("supersample", 1))):
		return bad_spec("supersample")
	if not LOOKS.has(String(spec.get("look", DEFAULT_LOOK))):
		return bad_spec("look")
	if String(spec["path"]).is_empty():
		return bad_spec("path")
	var size := render_size(spec)
	if int(spec["width"]) > MAX_WIDTH or int(spec["height"]) > MAX_HEIGHT or size.x > MAX_TEXTURE_PX or size.y > MAX_TEXTURE_PX:
		return too_large(spec)
	return {}


## The size a still renders at: its size times its supersampling factor.
static func render_size(spec: Dictionary) -> Vector2i:
	var factor := int(spec.get("supersample", 1))
	return Vector2i(int(spec["width"]) * factor, int(spec["height"]) * factor)


## The video memory the render buffers of a viewport of `size` take, estimated, with `msaa_samples` (0 when off).
static func estimated_bytes(size: Vector2i, msaa_samples: int) -> int:
	return size.x * size.y * (BYTES_PER_PX + BYTES_PER_SAMPLE_PX * maxi(1, msaa_samples))


## Whether a viewport of `size` fits `budget` bytes of video memory and Godot's texture limit.
static func fits(size: Vector2i, msaa_samples: int, budget: int) -> bool:
	if size.x < 1 or size.y < 1 or size.x > MAX_TEXTURE_PX or size.y > MAX_TEXTURE_PX:
		return false
	return estimated_bytes(size, msaa_samples) <= budget


## `image` reduced to `width` × `height` with Lanczos, or as it is when it has that size; RGB, without mipmaps.
static func reduce(image: Image, width: int, height: int) -> Image:
	var out := image
	if image.get_width() != width or image.get_height() != height:
		out = image.duplicate() as Image
		out.resize(width, height, Image.INTERPOLATE_LANCZOS)
	if out.has_mipmaps():
		out.clear_mipmaps()
	if out.get_format() != Image.FORMAT_RGB8:
		if out == image:
			out = image.duplicate() as Image
		out.convert(Image.FORMAT_RGB8)
	return out


## Writes `image` as a PNG to `path` through `<path>.part`, so the file appears only once it is whole. Returns the error.
static func write_png(image: Image, path: String) -> Error:
	var part := part_path(path)
	var saved := image.save_png(part)
	if saved != OK:
		DirAccess.remove_absolute(part)
		return saved
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(path)
	var renamed := DirAccess.rename_absolute(part, path)
	if renamed != OK:
		DirAccess.remove_absolute(part)
	return renamed


## The temporary file a write goes through.
static func part_path(path: String) -> String:
	return path + ".part"


## Puts `look` on the 3D view for a capture and returns the view's own look, which [method restore_look] puts back. The overlays and
## the sun follow the view's look (ADR 0025 §3).
static func use_look(look: String) -> StringName:
	var before := Session.view().look()
	ViewLook.hold_still(true)
	Session.view().set_look(StringName(look))
	return before


static func restore_look(look: StringName) -> void:
	ViewLook.hold_still(false)
	Session.view().set_look(look)


## A camera for a still: the pose of `source` in render space, its projection and field of view, its near and far planes, and its cull
## mask without the editing overlays unless the view shows them. Not in a tree; the caller frees it.
static func make_camera(source: Camera3D) -> Camera3D:
	var camera := Camera3D.new()
	camera.name = "OutputCamera"
	if source != null:
		camera.transform = source.global_transform
		camera.projection = source.projection
		camera.keep_aspect = source.keep_aspect
		camera.fov = source.fov
		camera.size = source.size
		camera.near = source.near
		camera.far = source.far
		camera.h_offset = source.h_offset
		camera.v_offset = source.v_offset
		camera.cull_mask = source.cull_mask
		camera.environment = source.environment
		camera.attributes = source.attributes
	ViewLook.set_camera_overlays(camera, Session.view().overlays_shown())
	return camera


## An offscreen viewport of `size` over the world of `source` (the 3D view), with its anti-aliasing, shadow atlas and debug draw, drawing
## every frame. Not in a tree.
static func make_viewport(source: SubViewport, size: Vector2i) -> SubViewport:
	var viewport := SubViewport.new()
	viewport.name = "OutputViewport"
	viewport.size = size
	viewport.transparent_bg = false
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	viewport.scaling_3d_scale = 1.0
	if source != null:
		viewport.world_3d = source.find_world_3d()
		viewport.msaa_3d = source.msaa_3d
		viewport.use_taa = source.use_taa
		viewport.screen_space_aa = source.screen_space_aa
		viewport.use_debanding = source.use_debanding
		viewport.positional_shadow_atlas_size = source.positional_shadow_atlas_size
		viewport.mesh_lod_threshold = source.mesh_lod_threshold
		viewport.debug_draw = source.debug_draw
	return viewport


## A refusal: `{ok: false, key, args, message}`, the message the key's translation filled with `args`, else `template` filled.
static func failure(key: String, args: Dictionary, template: String) -> Dictionary:
	return {"ok": false, "key": key, "args": args, "message": Messages.text(key, args, Messages.fill(template, args))}


static func too_large(spec: Dictionary) -> Dictionary:
	var size := render_size(spec) if spec.has("width") and spec.has("height") else Vector2i.ZERO
	return failure(TOO_LARGE_KEY, {"width": size.x, "height": size.y},
			TranslationServer.translate("A picture of {width} × {height} pixels is too large for this graphics card. Choose a smaller size or no supersampling."))


static func bad_spec(field: String) -> Dictionary:
	return failure(BAD_SPEC_KEY, {"field": field}, TranslationServer.translate("The output settings are not valid: {field}"))


static func write_failed(path: String, error: Error) -> Dictionary:
	return failure(WRITE_FAILED_KEY, {"path": path, "reason": error_string(error)},
			TranslationServer.translate("The picture could not be written to {path}: {reason}"))


static func cancelled() -> Dictionary:
	return failure(CANCELLED_KEY, {}, TranslationServer.translate("Rendering was cancelled."))
