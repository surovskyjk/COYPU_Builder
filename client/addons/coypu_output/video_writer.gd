class_name VideoWriter
extends Node
## A camera path's video as a PNG sequence, in real time (T-235 Part B, contract 8; ADR 0025 §4 and §5). It asks the backend to bake the
## path (`camera_path.bake`), then for each frame `k` poses its capture camera from row `k` through [method Origin.local_of], seeks a bound
## run to `t_from + k / fps`, waits for the view to settle ([ViewSettle]), lets the frames draw and writes `frame_<k:06d>.png`. The client
## never evaluates the spline: every pose is a row of the baked table.
##
## The folder holds a `manifest.json` with the path id, the revision the table was baked at, the fps, the size, the look and the frame
## count. A write into a folder whose manifest matches skips the frames already there (resume); a manifest that does not match is refused
## with [constant RESUME_MISMATCH_KEY] unless the spec says `overwrite`, which removes the old frames first. A stopped or failed write keeps
## the frames it wrote, so the next write resumes.
##
## Memory: a frame is drawn by one offscreen viewport for the whole sequence, of the video's size, checked against [RealtimeStill]'s
## budget before anything is allocated ([method RealtimeStill.fits]). Encoding is T-236's.
##
## The run. A path that follows a run (`follow_run`) binds that run ([member _bind_run]) and starts at the path's `t_from`. Another path
## starts at the bound run's time when the write begins. The run is paused for the write and its clock follows the frame index alone.
## While the sequence is written, the view's streaming follows the capture camera ([member _use_camera]).

## A frame was written (or found, on a resume): its index and the frame count.
signal frame_done(k: int, count: int)
## Test seam: the capture camera has been posed and the run sought for frame `k`, before the wait for settling.
signal frame_posed(k: int)

const SIZES: Array[Vector2i] = [Vector2i(1280, 720), Vector2i(1920, 1080), Vector2i(3840, 2160)]
const FPS_CHOICES: Array[int] = [24, 25, 30, 50, 60]
const DEFAULT_FPS := 30
const MANIFEST := "manifest.json"
const RESUME_MISMATCH_KEY := "output.video_resume_mismatch"
const NO_RUN_KEY := "output.video_no_run"
const BAKE_TIMEOUT_S := 60.0
const CAB_VIEW := "cab"
## A frame's settling: shorter than a still's, since a camera path moves by a frame's step.
const SETTLE_TIMEOUT_S := 10.0

var settle_timeout_s := SETTLE_TIMEOUT_S
var budget_bytes := RealtimeStill.DEFAULT_BUDGET_BYTES

var _world: SubViewport
var _camera_source := Callable()
var _settle: ViewSettle
## `() -> PlaybackController` (the scene makes its controller when the first run is wired).
var _playback_source := Callable()
## Coroutine `(run_id: String) -> bool`: binds the run to the playback and answers whether it is bound.
var _bind_run := Callable()
## `(camera: Camera3D) -> void`: the view's streaming follows `camera`, or the view's own camera again for null.
var _use_camera := Callable()
## `(method, params, timeout) -> IpcEnvelope`; [method Backend.request] unless a test sets it.
var _request := Callable()
## Test seam: `(size: Vector2i, camera: Camera3D, k: int) -> Image`, awaited in place of the offscreen viewport's frame.
var _render_seam := Callable()
var _cancelled := false
var _busy := false


## The 3D view whose world and settings the frames copy, the active camera (a Callable `() -> Camera3D`, for the camera's environment,
## planes and mask), the view's settling, the playback, how a run is bound, and how the view follows the capture camera.
func setup(world: SubViewport, camera_source: Callable, settle: ViewSettle, playback_source: Callable = Callable(),
		bind_run: Callable = Callable(), use_camera: Callable = Callable()) -> void:
	_world = world
	_camera_source = camera_source
	_settle = settle
	_playback_source = playback_source
	_bind_run = bind_run
	_use_camera = use_camera


## Test seams (see [member _request] and [member _render_seam]).
func set_request_override(request: Callable) -> void:
	_request = request


func use_render_seam(render: Callable) -> void:
	_render_seam = render


func is_busy() -> bool:
	return _busy


## Stops the sequence after the frame being made; the frames written stay for a resume.
func cancel() -> void:
	if _busy:
		_cancelled = true


## Coroutine. Writes the video of `spec` (`{path_id, fps, width, height, look, folder, overwrite?}`) and returns
## `{ok: true, path, folder, frame_count, written, skipped, revision, render_s, frames_per_s}` (`path` is the folder), or `{ok: false, key, args, message}`.
## `frames_per_s` is the rate of the frames written, the settling included.
func write(spec: Dictionary) -> Dictionary:
	var refused := check_spec(spec)
	if not refused.is_empty():
		return refused
	var size := Vector2i(int(spec["width"]), int(spec["height"]))
	var samples := UserSettings.msaa_samples(_world.msaa_3d) if _world != null else 0
	if not RealtimeStill.fits(size, samples, budget_bytes):
		return RealtimeStill.too_large(spec)
	_busy = true
	_cancelled = false
	var result := await _write(spec, size)
	_busy = false
	_cancelled = false
	return result


func _write(spec: Dictionary, size: Vector2i) -> Dictionary:
	var path_id := String(spec["path_id"])
	var fps := int(spec.get("fps", DEFAULT_FPS))
	var baked := await _call("camera_path.bake", {"id": path_id, "fps": fps})
	if baked.type != "res":
		return backend_failure(baked.error)
	var table := PathTable.from_envelope(baked)
	var source := await _path_source(path_id)
	if not bool(source.get("ok", true)):
		return source
	var folder := String(spec["folder"])
	var manifest := manifest_of(spec, table)
	var prepared := prepare_folder(folder, manifest, bool(spec.get("overwrite", false)))
	if not prepared.is_empty():
		return prepared
	var playback := _playback()
	var bound := playback != null and playback.is_bound()
	if String(source.get("run_id", "")) != "":
		bound = await _bind(String(source["run_id"]))
		if not bound:
			return failure(NO_RUN_KEY, {"path": path_id}, TranslationServer.translate("The run that camera path {path} follows cannot be played."))
		playback = _playback()
	var t_from := float(source["t_from"]) if source.has("t_from") else (playback.time() if bound else 0.0)
	if bound:
		playback.pause()
	var look_before := RealtimeStill.use_look(String(spec.get("look", RealtimeStill.DEFAULT_LOOK)))
	var camera := RealtimeStill.make_camera(_active_camera())
	camera.cull_mask = Car.mask_of(camera.cull_mask, String(source.get("view", "")) == CAB_VIEW)
	var viewport: SubViewport = null
	if _render_seam.is_valid():
		add_child(camera)
	else:
		viewport = RealtimeStill.make_viewport(_world, size)
		add_child(viewport)
		viewport.add_child(camera)
		camera.current = true
	if _use_camera.is_valid():
		_use_camera.call(camera)
	var started := Time.get_ticks_usec()
	var written := 0
	var skipped := 0
	var result := {}
	for k in table.frame_count:
		if _cancelled:
			result = RealtimeStill.cancelled()
			break
		var frame_path := folder.path_join(frame_name(k))
		if FileAccess.file_exists(frame_path):
			skipped += 1
			frame_done.emit(k, table.frame_count)
			continue
		table.pose_camera(camera, k)
		if bound:
			playback.seek(t_from + float(k) / float(fps))
		frame_posed.emit(k)
		var settled := await _wait_settled()
		if not bool(settled.get("ok", false)):
			result = ViewSettle.not_settled(settled.get("pending", []))
			break
		var image := await _frame(viewport, camera, size, k)
		if _cancelled:
			result = RealtimeStill.cancelled()
			break
		if image == null or image.is_empty() or image.get_size() != size:
			result = RealtimeStill.too_large(spec)
			break
		var saved := RealtimeStill.write_png(RealtimeStill.reduce(image, size.x, size.y), frame_path)
		if saved != OK:
			result = RealtimeStill.write_failed(frame_path, saved)
			break
		written += 1
		frame_done.emit(k, table.frame_count)
	var render_s := (Time.get_ticks_usec() - started) / 1e6
	if _use_camera.is_valid():
		_use_camera.call(null)
	if viewport != null:
		viewport.remove_child(camera)
		remove_child(viewport)
		viewport.free()
	else:
		remove_child(camera)
	camera.free()
	RealtimeStill.restore_look(look_before)
	if not result.is_empty():
		result["written"] = written
		return result
	return {
		"ok": true, "path": folder, "folder": folder, "frame_count": table.frame_count, "written": written, "skipped": skipped,
		"revision": table.revision, "render_s": render_s, "frames_per_s": float(written) / render_s if render_s > 0.0 else 0.0,
	}


## What the path follows: `{run_id, t_from, view}` for a path that follows a run, `{}` for another, or a refusal.
func _path_source(path_id: String) -> Dictionary:
	var listed := await _call("camera_path.list", {})
	if listed.type != "res":
		return backend_failure(listed.error)
	for entry: Dictionary in listed.result.get("paths", []):
		if String(entry.get("id", "")) != path_id:
			continue
		var path_spec: Dictionary = entry.get("spec", {})
		if String(path_spec.get("kind", "")) != "follow_run":
			return {}
		var follow: Dictionary = path_spec.get("follow_run", {})
		return {"run_id": String(follow.get("run_id", "")), "t_from": float(follow.get("t_from", 0.0)), "view": view_of(path_spec)}
	return {}


## Where the camera of the path `path_spec` rides on its run's train: [constant CAB_VIEW], "chase", or empty for a path that follows no run. The preview and
## the film take the train out of the picture by it alike ([method Car.mask_of]).
static func view_of(path_spec: Dictionary) -> String:
	if String(path_spec.get("kind", "")) != "follow_run":
		return ""
	return String((path_spec.get("follow_run", {}) as Dictionary).get("view", CAB_VIEW))


func _bind(run_id: String) -> bool:
	if not _bind_run.is_valid():
		return false
	return bool(await _bind_run.call(run_id))


func _playback() -> PlaybackController:
	return _playback_source.call() as PlaybackController if _playback_source.is_valid() else null


func _active_camera() -> Camera3D:
	if _camera_source.is_valid():
		return _camera_source.call() as Camera3D
	return _world.get_camera_3d() if _world != null else null


func _wait_settled() -> Dictionary:
	if _settle == null:
		return {"ok": true}
	return await _settle.wait_settled(settle_timeout_s)


## The frame of `camera`: the offscreen viewport's picture once it has drawn the frames a still waits for.
func _frame(viewport: SubViewport, camera: Camera3D, size: Vector2i, k: int) -> Image:
	if _render_seam.is_valid():
		return await _render_seam.call(size, camera, k)
	var target := Engine.get_frames_drawn() + (RealtimeStill.TAA_FRAMES if viewport.use_taa else RealtimeStill.DRAWN_FRAMES)
	while Engine.get_frames_drawn() < target and not _cancelled:
		await get_tree().process_frame
	return viewport.get_texture().get_image() if not _cancelled else null


func _call(method: String, params: Dictionary) -> IpcEnvelope:
	if _request.is_valid():
		return await _request.call(method, params, BAKE_TIMEOUT_S)
	return await Backend.request(method, params, BAKE_TIMEOUT_S)


## Checks a video's spec: `{}` when it is good, else the refusal ([constant RealtimeStill.BAD_SPEC_KEY]).
static func check_spec(spec: Dictionary) -> Dictionary:
	for key: String in ["path_id", "width", "height", "folder"]:
		if not spec.has(key) or String(str(spec[key])).is_empty():
			return RealtimeStill.bad_spec(key)
	if not FPS_CHOICES.has(int(spec.get("fps", DEFAULT_FPS))):
		return RealtimeStill.bad_spec("fps")
	if not SIZES.has(Vector2i(int(spec["width"]), int(spec["height"]))):
		return RealtimeStill.bad_spec("width")
	if not RealtimeStill.LOOKS.has(String(spec.get("look", RealtimeStill.DEFAULT_LOOK))):
		return RealtimeStill.bad_spec("look")
	return {}


## The manifest a write of `spec` with `table` makes.
static func manifest_of(spec: Dictionary, table: PathTable) -> Dictionary:
	return {
		"path_id": String(spec["path_id"]), "revision": table.revision, "fps": table.fps, "width": int(spec["width"]),
		"height": int(spec["height"]), "look": String(spec.get("look", RealtimeStill.DEFAULT_LOOK)), "frame_count": table.frame_count,
	}


## Makes `folder` ready for a write with `manifest`: `{}`, or the refusal. A folder without a manifest is started afresh (its frames
## removed); one whose manifest matches is resumed; one whose manifest differs is refused unless `overwrite`.
static func prepare_folder(folder: String, manifest: Dictionary, overwrite: bool) -> Dictionary:
	var made := DirAccess.make_dir_recursive_absolute(folder)
	if made != OK and not DirAccess.dir_exists_absolute(folder):
		return RealtimeStill.write_failed(folder, made)
	var manifest_path := folder.path_join(MANIFEST)
	var before := read_manifest(manifest_path)
	if before == manifest:
		return {}
	if not before.is_empty() and not overwrite:
		return failure(RESUME_MISMATCH_KEY, {"folder": folder},
				TranslationServer.translate("The frames in {folder} were made from another version of the camera path or with other settings. Choose another folder or overwrite them."))
	remove_frames(folder)
	var file := FileAccess.open(manifest_path, FileAccess.WRITE)
	if file == null:
		return RealtimeStill.write_failed(manifest_path, FileAccess.get_open_error())
	file.store_string(JSON.stringify(manifest, "  ", true) + "\n")
	file.close()
	return {}


## The manifest at `path`, its numbers as whole numbers where they are; `{}` when there is none or it cannot be read.
static func read_manifest(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not parsed is Dictionary:
		return {}
	var out: Dictionary = parsed
	for key: String in ["revision", "fps", "width", "height", "frame_count"]:
		if out.has(key) and (out[key] is float or out[key] is int):
			out[key] = int(out[key])
	return out


## Removes the frames and the manifest of a sequence in `folder`; other files stay.
static func remove_frames(folder: String) -> void:
	var dir := DirAccess.open(folder)
	if dir == null:
		return
	for file_name: String in dir.get_files():
		if (file_name.begins_with("frame_") and file_name.ends_with(".png")) or file_name == MANIFEST \
				or file_name.ends_with(".png.part"):
			dir.remove(file_name)


static func frame_name(k: int) -> String:
	return "frame_%06d.png" % k


## A refusal (see [method RealtimeStill.failure]).
static func failure(key: String, args: Dictionary, template: String) -> Dictionary:
	return RealtimeStill.failure(key, args, template)


## A backend error as a refusal, its text through [method Messages.of_error].
static func backend_failure(error: Dictionary) -> Dictionary:
	return {"ok": false, "key": String(error.get("key", "")), "args": error.get("args", {}), "message": Messages.of_error(error)}


## A baked camera path (`camera_path.bake`, contract 7): per frame the position (float64, Godot axes relative to the base point), the
## rotation (a quaternion) and the field of view. [method pose_camera] places a camera on a row; nothing is interpolated.
class PathTable:
	extends RefCounted

	var id := ""
	var revision := -1
	var fps := 30
	var frame_count := 0
	var duration_s := 0.0
	var position := PackedFloat64Array()  # n × 3
	var rotation := PackedFloat32Array()  # n × 4, (x, y, z, w)
	var fov_deg := PackedFloat32Array()

	static func from_envelope(envelope: IpcEnvelope) -> PathTable:
		var table := PathTable.new()
		var result: Dictionary = envelope.result
		table.id = String(result.get("id", ""))
		table.revision = int(result.get("revision", -1))
		table.fps = int(result.get("fps", 30))
		table.frame_count = int(result.get("frame_count", 0))
		table.duration_s = float(result.get("duration_s", 0.0))
		table.position = envelope.blobs.get("position", PackedFloat64Array())
		table.rotation = envelope.blobs.get("rotation", PackedFloat32Array())
		table.fov_deg = envelope.blobs.get("fov_deg", PackedFloat32Array())
		table.frame_count = mini(table.frame_count, mini(table.position.size() / 3, mini(table.rotation.size() / 4, table.fov_deg.size())))
		return table

	## The row shown at `t` seconds: the nearest frame, clamped to the table.
	func row_at(t: float) -> int:
		if frame_count <= 0:
			return -1
		return clampi(roundi(t * fps), 0, frame_count - 1)

	## The base-relative position of row `k`, float64.
	func position_of(k: int) -> PackedFloat64Array:
		return PackedFloat64Array([position[3 * k], position[3 * k + 1], position[3 * k + 2]])

	func quaternion_of(k: int) -> Quaternion:
		return Quaternion(rotation[4 * k], rotation[4 * k + 1], rotation[4 * k + 2], rotation[4 * k + 3]).normalized()

	## Places `camera` on row `k`: its position through [method Origin.local_of] (after letting the render origin follow it, so a long
	## path stays precise), its rotation and its field of view.
	func pose_camera(camera: Camera3D, k: int) -> void:
		var at := position_of(k)
		var _shifted := Origin.follow(Origin.local_of(at))  # a shift moves O; the position below is taken in the new frame
		var pose := Transform3D(Basis(quaternion_of(k)), Origin.local_of(at))
		if camera.is_inside_tree():
			camera.global_transform = pose
		else:
			camera.transform = pose
		camera.fov = fov_deg[k]
