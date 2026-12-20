class_name OfflineSection
extends VBoxContainer
## The Offline tab of the Output mode (T-236 Part B; ADR 0025 §7): photoreal outputs through Blender, the user's own program, which the
## backend runs (`render.status`, `render.offline`, `render.encode`). The client builds no scene and runs no program: it sends the view's
## camera and the user's choices, shows the job's progress and its result.
##
## The tab shows whether Blender can be used (its version and path, or why not, each reason through [Messages]), the quality (Draft: 64
## samples; Final: 512 samples, denoised) and the device (Automatic, GPU or CPU). It renders a still from the current view, a panorama from
## the current position facing the view's heading, or the frames of the camera path chosen in the Video tab, all of it or a range. Every
## position sent is base-relative float64 in Godot axes, taken from the camera's pose relative to the world node ([method camera_pose]).
##
## One offline job runs at a time, beside the real-time queue: its progress row ([method progress_box]) sits under the queue's in the
## panel, so both show whichever tab is open, each with its own Cancel. An existing output is replaced only after the user's explicit yes.
##
## "Encode to MP4" offers the last finished frame sequence: a video of the Video tab ([VideoWriter]) or a camera path rendered here, at
## the sequence's own frame rate. It is disabled without an encoder (no supported Blender, no FFmpeg), with the reason in its tooltip.
##
## Outputs go to the results folder (T-235): `<project>_<variant>_offline-still_<time>.png`, `<project>_<variant>_offline-panorama_<time>.png`,
## and a path's frames into `<project>_<variant>_offline-video_<path>`; a video is written beside its frames' folder, as `<folder>.mp4`.

## An offline job ended: `{ok: true, kind, path, ...}`, or `{ok: false, key, args, message, cancelled}`.
signal finished(kind: String, result: Dictionary)
## A `render.status` answer arrived (or its refusal, as `{error}`).
signal status_received(status: Dictionary)

const KIND_STILL := "still"
const KIND_PANORAMA := "panorama"
const KIND_PATH := "path"
const KIND_ENCODE := "encode"
## The name parts of the outputs in the results folder, so an offline output never takes a real-time output's name.
const NAME_STILL := "offline-still"
const NAME_PANORAMA := "offline-panorama"
const NAME_VIDEO := "offline-video"
const QUALITY_DRAFT := 0
const QUALITY_FINAL := 1
const QUALITY_SAMPLES: Array[int] = [64, 512]
const QUALITY_DENOISE: Array[bool] = [false, true]
const DEVICES: Array[String] = ["AUTO", "GPU", "CPU"]
const OUTPUT_EXISTS_KEY := "render.output_exists"
const CANCELLED_CODE := "E_CANCELLED"
## `render.status` runs `--version` of Blender and of FFmpeg, each with a 20 s timeout.
const STATUS_TIMEOUT_S := 60.0
## A backstop only: a final render of a long path takes hours. Cancel, and Blender's own silence timer, end a stuck run.
const JOB_TIMEOUT_S := 7.0 * 24.0 * 3600.0
const MAX_FRAME := 999999
const TEXT_WIDTH_PX := 280.0

## `func(path: String) -> bool` (a coroutine allowed) that answers "replace?"; the tests set it, else a dialog asks.
var overwrite_decider: Callable
## `func() -> String`: a new job id. The tests replace it.
var job_ids: Callable = func() -> String: return Backend.new_job_id()

var _settings: UserSettings
var _camera_source := Callable()
var _paths: CameraPathEditor
## `() -> String`: the results folder, "" when none is chosen.
var _folder_source := Callable()
## `(kind: String) -> void`: asks for a results folder, then renders `kind` again.
var _ask_folder := Callable()
## `() -> void`: opens Settings… at the program paths; the Settings… button hides without it.
var _open_settings := Callable()
var _dialog_parent: Node
## `(method, params, timeout) -> IpcEnvelope`; [method Backend.request] unless a test sets it.
var _request := Callable()
## Test seam: what the file names take as the time (`Time.get_datetime_dict_from_system()` when invalid).
var _clock := Callable()
var _status := {}
var _asking := false
var _asked_with := PackedStringArray()
var _busy := false
var _job_id := ""
var _job_kind := ""
var _sequence := {}  # the last finished frame sequence: {folder, fps}
var _overwrite_dialog: ConfirmationDialog
var _overwrite_answer := 0

var _blender_text := Label.new()
var _blender_path := Label.new()
var _check := Button.new()
var _settings_button := Button.new()
var _quality := OptionButton.new()
var _device := OptionButton.new()
var _still_size := OptionButton.new()
var _still_render := Button.new()
var _panorama_width := OptionButton.new()
var _panorama_render := Button.new()
var _path_name := Label.new()
var _path_size := OptionButton.new()
var _path_fps := OptionButton.new()
var _all_frames := CheckBox.new()
var _first := SpinBox.new()
var _last := SpinBox.new()
var _path_render := Button.new()
var _sequence_label := Label.new()
var _use_ffmpeg := CheckBox.new()
var _encode := Button.new()
var _encode_buttons: Array[Button] = []
var _progress_box := VBoxContainer.new()
var _progress_label := Label.new()
var _progress := ProgressBar.new()
var _cancel := Button.new()


func _init() -> void:
	name = "Offline"
	visible = false
	add_theme_constant_override(&"separation", 4)
	_build()
	_build_progress()
	_refresh_enabled()


func _enter_tree() -> void:
	if not Backend.job_progress.is_connected(_on_job_progress):
		Backend.job_progress.connect(_on_job_progress)


func _exit_tree() -> void:
	if Backend.job_progress.is_connected(_on_job_progress):
		Backend.job_progress.disconnect(_on_job_progress)


## Wires the section: the user's settings (the program paths and the results folder's), the active camera (`() -> Camera3D`), the
## camera paths of the Video tab, the results folder (`() -> String`) and how one is asked for (`(kind) -> void`), how Settings… opens
## (`() -> void`, or an invalid Callable), and the node the overwrite question goes under.
func setup(settings: UserSettings, camera_source: Callable, paths: CameraPathEditor, folder_source: Callable, ask_folder: Callable,
		open_settings: Callable, dialog_parent: Node) -> void:
	if _settings != null and _settings.changed.is_connected(_on_settings_changed):
		_settings.changed.disconnect(_on_settings_changed)
	_settings = settings
	if _settings != null:
		_settings.changed.connect(_on_settings_changed)
	_camera_source = camera_source
	if _paths != null and _paths.path_selected.is_connected(_on_path_selected):
		_paths.path_selected.disconnect(_on_path_selected)
	_paths = paths
	if _paths != null:
		_paths.path_selected.connect(_on_path_selected)
	_folder_source = folder_source
	_ask_folder = ask_folder
	_open_settings = open_settings
	_dialog_parent = dialog_parent
	_settings_button.visible = _open_settings.is_valid()
	_refresh_path()
	_refresh_enabled()


## Test seams (see [member _request] and [member _clock]).
func set_request_override(request: Callable) -> void:
	_request = request


func set_clock(clock: Callable) -> void:
	_clock = clock


## The job's progress row: its text, its bar and its Cancel. The Output mode puts it under the real-time queue's row.
func progress_box() -> VBoxContainer:
	return _progress_box


## A further "Encode to MP4" button (the Video tab's), kept in step with the section's own.
func make_encode_button() -> Button:
	var button := Button.new()
	button.name = "EncodeVideo"
	button.text = tr("Encode to MP4")
	button.pressed.connect(func() -> void: encode())
	_encode_buttons.append(button)
	_refresh_enabled()
	return button


## The last `render.status` answer: `{blender, ffmpeg}`, `{error}` when it was refused, or `{}` before the first.
func status() -> Dictionary:
	return _status.duplicate(true)


func has_status() -> bool:
	return not _status.is_empty()


func is_busy() -> bool:
	return _busy


func job_id() -> String:
	return _job_id


## The sequence "Encode to MP4" offers: `{folder, fps}`, or `{}`.
func sequence() -> Dictionary:
	return _sequence.duplicate()


func blender_text() -> String:
	return _blender_text.text


func blender_path_text() -> String:
	return _blender_path.text


func progress_text() -> String:
	return _progress_label.text


## The section's controls, for the tests and the capture.
func render_button(kind: String) -> Button:
	match kind:
		KIND_STILL:
			return _still_render
		KIND_PANORAMA:
			return _panorama_render
		KIND_PATH:
			return _path_render
	return _encode


func cancel_button() -> Button:
	return _cancel


func progress_bar() -> ProgressBar:
	return _progress


func quality_choice() -> OptionButton:
	return _quality


func device_choice() -> OptionButton:
	return _device


func ffmpeg_box() -> CheckBox:
	return _use_ffmpeg


func path_size_choice() -> OptionButton:
	return _path_size


func path_fps_choice() -> OptionButton:
	return _path_fps


## Sets the frames of a camera path's render: `first` to `last`, or all of them when `all` is true.
func set_frames(all: bool, first: int = 0, last: int = 0) -> void:
	_all_frames.button_pressed = all
	_first.value = first
	_last.value = last
	_refresh_enabled()


## Coroutine. Asks the backend which Blender and FFmpeg it would use, with the paths in the user's settings, and shows the answer.
func refresh_status() -> Dictionary:
	if _asking:
		return _status
	_asking = true
	if _status.is_empty():
		_blender_text.text = tr("Looking for Blender…")
	var asked := _program_paths()
	_asked_with = PackedStringArray([String(asked["blender_path"]) if asked["blender_path"] != null else "",
			String(asked["ffmpeg_path"]) if asked["ffmpeg_path"] != null else ""])
	var reply := await _call("render.status", asked, STATUS_TIMEOUT_S)
	_asking = false
	_status = reply.result.duplicate(true) if reply.type == "res" and reply.result is Dictionary else {"error": reply.error}
	_show_status()
	status_received.emit(_status.duplicate(true))
	return _status


## Coroutine. Renders one output of `kind` ([constant KIND_STILL], [constant KIND_PANORAMA] or [constant KIND_PATH]) through Blender and
## returns its result: `{ok: true, kind, path, outputs, ...}`, a refusal, or `{}` when it waits for a results folder.
func render(kind: String) -> Dictionary:
	if _busy:
		return _refusal("output.offline_busy", {}, tr("An offline job is running. Wait for it, or cancel it."))
	if not blender_usable(_status):
		return _refusal("output.offline_blender_unusable", {}, blender_status_text(_status))
	var folder := String(_folder_source.call()) if _folder_source.is_valid() else ""
	if folder.is_empty():
		if _ask_folder.is_valid():
			_ask_folder.call(kind)
		return {}
	var output := output_of(kind, folder)
	if not bool(output.get("ok", false)):
		_finish(kind, output)
		return output
	output.erase("ok")
	var spec := {"outputs": [output], "quality": quality_spec()}
	if not Session.active_variant_id().is_empty():
		spec["variant_id"] = Session.active_variant_id()
	var params := {"spec": spec, "blender_path": _program_paths()["blender_path"], "overwrite": false, "keep_job_folder": false}
	var target := String(output.get("path", output.get("folder", "")))
	var result := await _run_job(kind, "render.offline", params, target)
	if bool(result.get("ok", false)):
		var written: Array = result.get("outputs", [])
		var first: Dictionary = written[0] if not written.is_empty() and written[0] is Dictionary else {}
		result["path"] = String(first.get("path", target))
		if kind == KIND_PATH:
			result["frames"] = first.get("frames")
			offer_sequence(String(result["path"]), int(output["fps"]))
	_finish(kind, result)
	return result


## Coroutine. Encodes the offered sequence to `<folder>.mp4` with `render.encode`, at the sequence's own frame rate.
func encode() -> Dictionary:
	if _busy:
		return _refusal("output.offline_busy", {}, tr("An offline job is running. Wait for it, or cancel it."))
	if _sequence.is_empty():
		return _refusal("output.offline_no_sequence", {}, tr("There is no finished frame sequence to encode."))
	var reason := encoder_reason(_status, _use_ffmpeg.button_pressed)
	if not reason.is_empty():
		var refused := _refusal("output.offline_no_encoder", {}, reason)
		_finish(KIND_ENCODE, refused)
		return refused
	var folder := String(_sequence["folder"])
	var target := video_path(folder)
	var paths := _program_paths()
	var params := {
		"frames_dir": folder, "fps": int(_sequence["fps"]), "path": target, "overwrite": false,
		"encoder": "ffmpeg" if _use_ffmpeg.button_pressed else null, "blender_path": paths["blender_path"],
		"ffmpeg_path": paths["ffmpeg_path"],
	}
	if FileAccess.file_exists(target):
		if not await _ask_overwrite(target):
			return _refusal("output.offline_not_replaced", {}, tr("Nothing was written: the file is kept."))
		params["overwrite"] = true
	var result := await _run_job(KIND_ENCODE, "render.encode", params, target)
	if bool(result.get("ok", false)):
		result["path"] = String(result.get("path", target))
	_finish(KIND_ENCODE, result)
	return result


## Offers the frame sequence in `folder`, made at `fps` frames a second, to "Encode to MP4".
func offer_sequence(folder: String, fps: int) -> void:
	_sequence = {"folder": folder, "fps": fps}
	_sequence_label.text = Messages.fill(tr("{folder}, {fps} fps"), {"folder": folder.get_file(), "fps": fps})
	_sequence_label.tooltip_text = folder
	if _status.is_empty() and not _asking:
		refresh_status()
	_refresh_enabled()


## Coroutine: sends `job.cancel` for the job running now. Nothing when none runs.
func cancel() -> void:
	if _job_id.is_empty():
		return
	await _call("job.cancel", {"job_id": _job_id}, Backend.JOB_CANCEL_TIMEOUT_SEC)


## The output of `kind` as `render.offline` takes it, its file or folder in `folder`: `{ok: true, ...}`, or a refusal.
func output_of(kind: String, folder: String) -> Dictionary:
	var project := String(Session.project_state().get("name", "")) if Session.project_state().get("name") is String else ""
	var variant := Session.active_variant_name()
	var time: Dictionary = _clock.call() if _clock.is_valid() else Time.get_datetime_dict_from_system()
	match kind:
		KIND_STILL, KIND_PANORAMA:
			var camera := _camera_source.call() as Camera3D if _camera_source.is_valid() else null
			if camera == null:
				return _refusal("output.offline_no_camera", {}, tr("There is no view to render from."))
			if kind == KIND_STILL:
				var size: Vector2i = OutputMode.STILL_SIZES[maxi(0, _still_size.selected)]
				return {
					"ok": true, "kind": KIND_STILL, "camera": still_camera(camera, _view_aspect(camera)), "width": size.x,
					"height": size.y, "path": OutputQueue.free_path(folder, project, variant, NAME_STILL, time),
				}
			var pose := camera_pose(camera)
			var at := Origin.render_to_base(pose.origin)
			return {
				"ok": true, "kind": KIND_PANORAMA, "position": [at[0], at[1], at[2]], "heading_deg": heading_deg(pose.basis),
				"width": OutputMode.PANORAMA_WIDTHS[maxi(0, _panorama_width.selected)],
				"path": OutputQueue.free_path(folder, project, variant, NAME_PANORAMA, time),
			}
		KIND_PATH:
			var path_id := _paths.selected_id() if _paths != null else ""
			if path_id.is_empty():
				return _refusal("output.offline_no_camera_path", {}, tr("Choose a camera path in the Video tab first."))
			var path_name := String(_paths.selected_entry().get("name", ""))
			var size: Vector2i = VideoWriter.SIZES[maxi(0, _path_size.selected)]
			var output := {
				"ok": true, "kind": KIND_PATH, "camera_path": path_id, "fps": VideoWriter.FPS_CHOICES[maxi(0, _path_fps.selected)],
				"width": size.x, "height": size.y, "first": null, "last": null,
				"folder": folder.path_join(path_folder_name(project, variant, path_name if not path_name.is_empty() else path_id)),
			}
			if not _all_frames.button_pressed:
				output["first"] = int(_first.value)
				output["last"] = int(_last.value)
			return output
	return _refusal("output.offline_bad_kind", {"kind": kind}, tr("'{kind}' is not an output kind."))


## `{samples, denoise, device}` as the quality and device choices give them.
func quality_spec() -> Dictionary:
	var quality := clampi(_quality.selected, 0, QUALITY_SAMPLES.size() - 1)
	return {"samples": QUALITY_SAMPLES[quality], "denoise": QUALITY_DENOISE[quality], "device": DEVICES[clampi(_device.selected, 0, DEVICES.size() - 1)]}


# --- pure helpers (unit-tested) ---------------------------------------------------------------------------------------

## The pose of `camera` relative to the world node (render space under the render origin), or its global pose when no world node is
## bound. The world node is the one node that may be transformed (ADR 0026 §3), so a global pose is not a world pose.
static func camera_pose(camera: Node3D) -> Transform3D:
	var pose := camera.global_transform if camera.is_inside_tree() else camera.transform
	var world := Origin.world_node()
	if world != null and world.is_inside_tree() and camera.is_inside_tree():
		pose = world.global_transform.affine_inverse() * pose
	return pose


## The still's camera of `render.offline`: `{position, rotation, fov_deg}`, the position base-relative float64 in Godot axes, the rotation
## a unit quaternion (x, y, z, w) of a camera looking down −Z, the field of view vertical. `aspect` is the view's width over its height.
static func still_camera(camera: Camera3D, aspect: float) -> Dictionary:
	var pose := camera_pose(camera)
	var at := Origin.render_to_base(pose.origin)
	var turn := pose.basis.orthonormalized().get_rotation_quaternion().normalized()
	return {"position": [at[0], at[1], at[2]], "rotation": [turn.x, turn.y, turn.z, turn.w], "fov_deg": vertical_fov_deg(camera, aspect)}


## The vertical field of view of `camera` in degrees: its `fov` when it keeps its height, else the vertical angle of its horizontal `fov`
## in a view `aspect` wide for each unit of height.
static func vertical_fov_deg(camera: Camera3D, aspect: float) -> float:
	if camera.keep_aspect == Camera3D.KEEP_HEIGHT or aspect <= 0.0:
		return camera.fov
	return rad_to_deg(2.0 * atan(tan(deg_to_rad(camera.fov) * 0.5) / aspect))


## The heading of a camera whose basis is `basis`, clockwise from grid north in degrees, 0 to 360: with x east and z south, a forward
## vector `f` has `atan2(f.x, -f.z)`. A camera looking straight up or down takes the heading of its up axis ([method Panorama360.heading_basis]).
static func heading_deg(basis: Basis) -> float:
	var forward := -Panorama360.heading_basis(basis.orthonormalized()).z
	return fposmod(rad_to_deg(atan2(forward.x, -forward.z)), 360.0)


## The folder of a camera path's offline frames in the results folder: `<project>_<variant>_offline-video_<path>`, the same for each
## render of the path, so a range rendered later joins the frames already there.
static func path_folder_name(project: String, variant: String, path_name: String) -> String:
	return "%s_%s_%s_%s" % [OutputQueue.safe_name(project, "project"), OutputQueue.safe_name(variant, "variant"), NAME_VIDEO,
			OutputQueue.safe_name(path_name, "path")]


## The video of the frames in `folder`: `<folder>.mp4`, beside the folder.
static func video_path(folder: String) -> String:
	return folder.trim_suffix("/").trim_suffix("\\") + ".mp4"


## Whether the status says Blender is found and supported.
static func blender_usable(status: Dictionary) -> bool:
	var blender: Dictionary = status.get("blender", {})
	return bool(blender.get("found", false)) and bool(blender.get("supported", false)) and String(blender.get("reason_key", "")).is_empty()


## Whether the status says FFmpeg is found.
static func ffmpeg_usable(status: Dictionary) -> bool:
	var ffmpeg: Dictionary = status.get("ffmpeg", {})
	return bool(ffmpeg.get("found", false)) and String(ffmpeg.get("reason_key", "")).is_empty()


## The line that says what Blender the backend would use: "Blender 5.0.1", or why it cannot be used, through [Messages].
static func blender_status_text(status: Dictionary) -> String:
	if status.is_empty():
		return TranslationServer.translate("Looking for Blender…")
	if status.has("error"):
		return Messages.of_error(status["error"])
	var blender: Dictionary = status.get("blender", {})
	if blender_usable(status):
		return Messages.fill(TranslationServer.translate("Blender {version}"), {"version": String(blender.get("version", ""))})
	return reason_text(String(blender.get("reason_key", "")), blender.get("reason_args", {}))


## The line that says what FFmpeg the backend would use: "FFmpeg 7.1", or why not, through [Messages].
static func ffmpeg_status_text(status: Dictionary) -> String:
	var ffmpeg: Dictionary = status.get("ffmpeg", {})
	if ffmpeg_usable(status):
		return Messages.fill(TranslationServer.translate("FFmpeg {version}"), {"version": String(ffmpeg.get("version", ""))})
	return reason_text(String(ffmpeg.get("reason_key", "")), ffmpeg.get("reason_args", {}))


## The text of a discovery reason: the client's translation of `key`, else its template here, filled with `args`.
static func reason_text(key: String, args: Dictionary) -> String:
	var templates := reason_templates()
	var template := String(templates.get(key, TranslationServer.translate("The program cannot be used ({key}).")))
	var filled := args.duplicate()
	if not templates.has(key):
		filled["key"] = key
	return Messages.text(key, args, Messages.fill(template, filled))


## The client's English of each discovery reason, so the status reads well where the backend sends a key and its arguments only.
static func reason_templates() -> Dictionary:
	return {
		"render.blender_missing": TranslationServer.translate("Blender was not found. Looked in: {places}"),
		"render.blender_too_old": TranslationServer.translate("Blender {version} is too old: offline rendering needs Blender 4.2 or newer."),
		"render.blender_not_found_at": TranslationServer.translate("There is no Blender at {path}. Check its path in Settings…"),
		"render.not_blender": TranslationServer.translate("{path} is not Blender: the program's file must be named blender."),
		"render.blender_no_version": TranslationServer.translate("{path} did not report a Blender version ({reason})."),
		"render.ffmpeg_missing": TranslationServer.translate("FFmpeg was not found. Looked in: {places}"),
		"render.ffmpeg_not_found_at": TranslationServer.translate("There is no FFmpeg at {path}. Check its path in Settings…"),
		"render.not_ffmpeg": TranslationServer.translate("{path} is not FFmpeg: the program's file must be named ffmpeg."),
		"render.ffmpeg_no_version": TranslationServer.translate("{path} did not report an FFmpeg version ({reason})."),
	}


## Why "Encode to MP4" cannot run with `status`, or "" when an encoder is there: Blender when it is supported, FFmpeg when it is found
## (only FFmpeg when `use_ffmpeg`).
static func encoder_reason(status: Dictionary, use_ffmpeg: bool) -> String:
	if status.is_empty():
		return TranslationServer.translate("Looking for Blender and FFmpeg…")
	if status.has("error"):
		return Messages.of_error(status["error"])
	if ffmpeg_usable(status) or (blender_usable(status) and not use_ffmpeg):
		return ""
	if use_ffmpeg:
		return ffmpeg_status_text(status)
	return "%s\n%s\n%s" % [TranslationServer.translate("No encoder: install Blender 4.2 or newer, or set FFmpeg's path in Settings…"),
			blender_status_text(status), ffmpeg_status_text(status)]


## The progress text of a job's phase: the scene export's (`collect`, `write`), then Blender's (`loading`, `rendering`, `writing`,
## `encoding`), with the counts when the total is known.
static func phase_text(phase: String, done: int, total: Variant) -> String:
	var counted := total != null and int(total) > 0
	var args := {"done": done, "total": int(total) if counted else 0}
	match phase:
		"collect":
			return TranslationServer.translate("Collecting the scene…")
		"write":
			return TranslationServer.translate("Writing the scene for Blender…")
		"loading":
			return TranslationServer.translate("Blender is loading the scene…")
		"rendering":
			if counted:
				return Messages.fill(TranslationServer.translate("Rendering {done} of {total}…"), args)
			return TranslationServer.translate("Rendering…")
		"writing":
			return TranslationServer.translate("Writing the pictures…")
		"encoding":
			if counted:
				return Messages.fill(TranslationServer.translate("Encoding frame {done} of {total}…"), args)
			return TranslationServer.translate("Encoding…")
	return TranslationServer.translate("Working…")


# --- the job -------------------------------------------------------------------------------------------------------------

## Runs the job `method` with `params`. A refusal because the target exists asks the user once, and runs again with `overwrite` on a yes.
func _run_job(kind: String, method: String, params: Dictionary, target: String) -> Dictionary:
	_set_busy(true, kind)
	var reply := await _job(method, params)
	if reply.type != "res" and String(reply.error.get("key", "")) == OUTPUT_EXISTS_KEY and not bool(params.get("overwrite", false)):
		var args: Dictionary = reply.error.get("args", {})
		var existing := String(args.get("path", target))
		_set_busy(false, "")
		if not await _ask_overwrite(existing):
			return _refusal("output.offline_not_replaced", {}, tr("Nothing was written: the file is kept."))
		params["overwrite"] = true
		_set_busy(true, kind)
		reply = await _job(method, params)
	_set_busy(false, "")
	if reply.type == "res":
		var result: Dictionary = reply.result.duplicate(true) if reply.result is Dictionary else {}
		result["ok"] = true
		result["kind"] = kind
		return result
	if String(reply.error.get("code", "")) == CANCELLED_CODE:
		var stopped := _refusal("output.offline_cancelled", {}, tr("Cancelled: nothing was written."))
		stopped["cancelled"] = true
		return stopped
	return {"ok": false, "kind": kind, "key": String(reply.error.get("key", "")), "args": reply.error.get("args", {}),
		"message": Messages.of_error(reply.error), "cancelled": false}


func _job(method: String, params: Dictionary) -> IpcEnvelope:
	var sent := params.duplicate(true)
	_job_id = String(job_ids.call())
	sent["job_id"] = _job_id
	var reply := await _call(method, sent, JOB_TIMEOUT_S)
	_job_id = ""
	return reply


func _call(method: String, params: Dictionary, timeout: float) -> IpcEnvelope:
	if _request.is_valid():
		return await _request.call(method, params, timeout)
	if method == "job.cancel":
		return await Backend.cancel_job(String(params.get("job_id", "")))
	return await Backend.request(method, params, timeout)


## The program paths of the user's settings, as every render call sends them: a path, or null to let the backend look.
func _program_paths() -> Dictionary:
	var blender := _settings.blender_path() if _settings != null else ""
	var ffmpeg := _settings.ffmpeg_path() if _settings != null else ""
	return {"blender_path": blender if not blender.is_empty() else null, "ffmpeg_path": ffmpeg if not ffmpeg.is_empty() else null}


func _refusal(key: String, args: Dictionary, template: String) -> Dictionary:
	var refused := RealtimeStill.failure(key, args, template)
	refused["cancelled"] = false
	return refused


func _finish(kind: String, result: Dictionary) -> void:
	if not result.has("kind"):
		result["kind"] = kind
	finished.emit(kind, result)


## Asks "replace?" for `path`; true only on an explicit yes.
func _ask_overwrite(path: String) -> bool:
	if overwrite_decider.is_valid():
		return bool(await overwrite_decider.call(path))
	if _overwrite_dialog == null:
		_overwrite_dialog = ConfirmationDialog.new()
		_overwrite_dialog.name = "OfflineOverwrite"
		_overwrite_dialog.title = tr("Replace?")
		_overwrite_dialog.ok_button_text = tr("Replace")
		_overwrite_dialog.confirmed.connect(func() -> void: _overwrite_answer = 1)
		_overwrite_dialog.canceled.connect(func() -> void: _overwrite_answer = -1)
		var parent := _dialog_parent if _dialog_parent != null else self
		parent.add_child(_overwrite_dialog)
	_overwrite_dialog.dialog_text = Messages.fill(tr("This already exists:\n\n{path}\n\nReplace it?"), {"path": path})
	_overwrite_answer = 0
	_overwrite_dialog.popup_centered()
	while _overwrite_answer == 0:
		await get_tree().process_frame
	return _overwrite_answer > 0


func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if job_id.is_empty() or job_id != _job_id:
		return
	var total: Variant = progress.get("total")
	var done := int(progress.get("done", 0))
	_progress_label.text = Messages.fill(tr("{job}: {step}"), {"job": _job_title(_job_kind),
			"step": phase_text(String(progress.get("phase", "")), done, total)})
	var counted := total != null and int(total) > 0
	_progress.indeterminate = not counted
	if counted:
		_progress.max_value = float(total)
		_progress.value = float(done)


func _job_title(kind: String) -> String:
	match kind:
		KIND_STILL:
			return tr("Offline still")
		KIND_PANORAMA:
			return tr("Offline panorama")
		KIND_PATH:
			return tr("Offline camera path")
	return tr("MP4 video")


func _set_busy(busy: bool, kind: String) -> void:
	_busy = busy
	_job_kind = kind
	_progress_box.visible = busy
	if busy:
		_progress_label.text = Messages.fill(tr("{job}: {step}"), {"job": _job_title(kind), "step": tr("Starting…")})
		_progress.indeterminate = true
		_progress.value = 0.0
	_refresh_enabled()


func _view_aspect(camera: Camera3D) -> float:
	if not camera.is_inside_tree():
		return 0.0
	var size := camera.get_viewport().get_visible_rect().size
	return size.x / size.y if size.y > 0.0 else 0.0


# --- the status and the controls --------------------------------------------------------------------------------------

func _show_status() -> void:
	_blender_text.text = blender_status_text(_status)
	var blender: Dictionary = _status.get("blender", {})
	var path: Variant = blender.get("path")
	var key := String(blender.get("reason_key", ""))
	# A path is shown below the line unless the line names it already (the path errors).
	var shows_path := path is String and not String(path).is_empty() and (key.is_empty() or key == "render.blender_too_old")
	_blender_path.text = String(path) if shows_path else ""
	_blender_path.tooltip_text = _blender_path.text
	_blender_path.visible = shows_path
	_refresh_enabled()


func _on_settings_changed() -> void:
	if _status.is_empty() and not _asking:
		return
	var paths := _program_paths()
	var now := PackedStringArray([String(paths["blender_path"]) if paths["blender_path"] != null else "",
			String(paths["ffmpeg_path"]) if paths["ffmpeg_path"] != null else ""])
	if now != _asked_with:
		refresh_status()


func _on_open_settings() -> void:
	if _open_settings.is_valid():
		_open_settings.call()


func _on_path_selected(_path_id: String) -> void:
	_refresh_path()
	_refresh_enabled()


func _refresh_path() -> void:
	var path_id := _paths.selected_id() if _paths != null else ""
	if path_id.is_empty():
		_path_name.text = tr("Camera path: none chosen")
		_path_name.tooltip_text = tr("Choose a camera path on the Video tab.")
	else:
		var path_name := String(_paths.selected_entry().get("name", ""))
		_path_name.text = Messages.fill(tr("Camera path: {name}"), {"name": path_name if not path_name.is_empty() else path_id})
		_path_name.tooltip_text = _path_name.text


func _refresh_enabled() -> void:
	var usable := blender_usable(_status)
	var why := blender_status_text(_status) if not usable else ""
	if _busy:
		why = tr("An offline job is running. Wait for it, or cancel it.")
	for pair: Array in [[_still_render, tr("Render a still from the current view through Blender.")],
			[_panorama_render, tr("Render a 360° panorama from the current position through Blender, its centre facing the view's heading.")],
			[_path_render, tr("Render the chosen camera path's frames through Blender, as frame_000000.png and on, at the frame rate chosen.")]]:
		var button: Button = pair[0]
		button.disabled = not usable or _busy
		button.tooltip_text = String(pair[1]) if why.is_empty() else why
	var has_path := _paths != null and not _paths.selected_id().is_empty()
	if not has_path and not _path_render.disabled:
		_path_render.disabled = true
		_path_render.tooltip_text = tr("Choose a camera path in the Video tab first.")
	_first.editable = not _all_frames.button_pressed
	_last.editable = not _all_frames.button_pressed
	var ffmpeg := ffmpeg_usable(_status)
	_use_ffmpeg.disabled = not ffmpeg
	if not ffmpeg:
		_use_ffmpeg.set_pressed_no_signal(false)
	_use_ffmpeg.tooltip_text = tr("Encode with FFmpeg even when Blender is there.") + "\n" + ffmpeg_status_text(_status) \
			if not _status.is_empty() and not _status.has("error") else tr("Encode with FFmpeg even when Blender is there.")
	var encode_why := ""
	if _sequence.is_empty():
		encode_why = tr("Write a camera path's frames first: a video of the Video tab, or a camera path rendered here. The last one finished is offered.")
	elif _busy:
		encode_why = tr("An offline job is running. Wait for it, or cancel it.")
	else:
		encode_why = encoder_reason(_status, _use_ffmpeg.button_pressed)
	var encode_tip := encode_why
	if encode_why.is_empty():
		encode_tip = Messages.fill(tr("Encode {folder} at {fps} fps to {file}."), {"folder": String(_sequence["folder"]).get_file(),
				"fps": int(_sequence["fps"]), "file": video_path(String(_sequence["folder"])).get_file()})
	for button: Button in [_encode] + _encode_buttons:
		button.disabled = not encode_why.is_empty()
		button.tooltip_text = encode_tip
	if _sequence.is_empty():
		_sequence_label.text = tr("No frame sequence yet.")


func _build() -> void:
	add_child(_heading(tr("Blender")))
	_blender_text.name = "BlenderStatus"
	_blender_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_blender_text.custom_minimum_size = Vector2(TEXT_WIDTH_PX, 0.0)
	_blender_text.text = tr("Looking for Blender…")
	add_child(_blender_text)
	_blender_path.name = "BlenderPath"
	_blender_path.clip_text = true
	_blender_path.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_blender_path.custom_minimum_size = Vector2(TEXT_WIDTH_PX, 0.0)
	_blender_path.add_theme_color_override(&"font_color", Color(1.0, 1.0, 1.0, 0.7))
	_blender_path.visible = false
	add_child(_blender_path)
	var status_row := HBoxContainer.new()
	status_row.name = "StatusRow"
	_check.name = "CheckBlender"
	_check.text = tr("Check again")
	_check.tooltip_text = tr("Look for Blender and FFmpeg again, with the paths in Settings….")
	_check.pressed.connect(func() -> void: refresh_status())
	status_row.add_child(_check)
	_settings_button.name = "OpenSettings"
	_settings_button.text = tr("Settings…")
	_settings_button.tooltip_text = tr("Set the paths of Blender and FFmpeg.")
	_settings_button.visible = false
	_settings_button.pressed.connect(_on_open_settings)
	status_row.add_child(_settings_button)
	add_child(status_row)

	var grid := GridContainer.new()
	grid.name = "Choices"
	grid.columns = 3
	grid.add_theme_constant_override(&"h_separation", 6)
	add_child(grid)
	_grid_row(grid, tr("Quality"), _quality, null)
	_quality.name = "Quality"
	_quality.add_item(tr("Draft: 64 samples"))
	_quality.add_item(tr("Final: 512 samples, denoised"))
	_quality.tooltip_text = tr("Draft for a quick look, Final for the picture you show. Final takes about eight times as long.")
	_grid_row(grid, tr("Device"), _device, null)
	_device.name = "Device"
	_device.add_item(tr("Automatic"))
	_device.add_item(tr("GPU"))
	_device.add_item(tr("CPU"))
	_device.tooltip_text = tr("Automatic uses a graphics card Blender can use, and the processor otherwise.")
	_still_size.name = "OfflineStillSize"
	for size in OutputMode.STILL_SIZES:
		_still_size.add_item(OutputMode.size_text(size.x, size.y))
	_still_size.tooltip_text = tr("The still's size in pixels.")
	_still_render.name = "RenderOfflineStill"
	_still_render.text = tr("Render")
	_still_render.pressed.connect(func() -> void: render(KIND_STILL))
	_grid_row(grid, tr("Still"), _still_size, _still_render)
	_panorama_width.name = "OfflinePanoramaWidth"
	for width in OutputMode.PANORAMA_WIDTHS:
		_panorama_width.add_item(OutputMode.size_text(width, width / 2))
	_panorama_width.tooltip_text = tr("The panorama's size in pixels: twice as wide as it is high.")
	_panorama_render.name = "RenderOfflinePanorama"
	_panorama_render.text = tr("Render")
	_panorama_render.pressed.connect(func() -> void: render(KIND_PANORAMA))
	_grid_row(grid, tr("Panorama"), _panorama_width, _panorama_render)

	add_child(_heading(tr("Camera path")))
	_path_name.name = "OfflinePathName"
	_path_name.clip_text = true
	_path_name.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_path_name.custom_minimum_size = Vector2(TEXT_WIDTH_PX, 0.0)
	add_child(_path_name)
	var path_row := HBoxContainer.new()
	path_row.name = "OfflinePathRow"
	_path_size.name = "OfflinePathSize"
	for size in VideoWriter.SIZES:
		_path_size.add_item(OutputMode.size_text(size.x, size.y))
	_path_size.select(1)
	_path_size.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path_size.tooltip_text = tr("The frames' size in pixels.")
	path_row.add_child(_path_size)
	_path_fps.name = "OfflinePathFps"
	for fps in VideoWriter.FPS_CHOICES:
		_path_fps.add_item(Messages.fill(tr("{fps} fps"), {"fps": fps}))
	_path_fps.select(VideoWriter.FPS_CHOICES.find(VideoWriter.DEFAULT_FPS))
	_path_fps.tooltip_text = tr("Frames per second.")
	path_row.add_child(_path_fps)
	add_child(path_row)
	var frames_row := HBoxContainer.new()
	frames_row.name = "OfflineFramesRow"
	_all_frames.name = "AllFrames"
	_all_frames.text = tr("All frames")
	_all_frames.button_pressed = true
	_all_frames.tooltip_text = tr("Render every frame of the path, or only the frames from and to the numbers given.")
	_all_frames.toggled.connect(func(_on: bool) -> void: _refresh_enabled())
	frames_row.add_child(_all_frames)
	add_child(frames_row)
	# The range has its own row, with Render at its end: beside "All frames" the two numbers would widen the panel.
	var range_row := HBoxContainer.new()
	range_row.name = "OfflineRangeRow"
	for spin: SpinBox in [_first, _last]:
		spin.min_value = 0
		spin.max_value = MAX_FRAME
		spin.step = 1
		spin.rounded = true
		spin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_first.name = "FirstFrame"
	_first.tooltip_text = tr("The first frame, counted from 0.")
	_last.name = "LastFrame"
	_last.tooltip_text = tr("The last frame.")
	range_row.add_child(_first)
	var to := Label.new()
	to.text = tr("to")
	range_row.add_child(to)
	range_row.add_child(_last)
	_path_render.name = "RenderOfflinePath"
	_path_render.text = tr("Render")
	_path_render.pressed.connect(func() -> void: render(KIND_PATH))
	range_row.add_child(_path_render)
	add_child(range_row)

	add_child(_heading(tr("Encode to MP4")))
	_sequence_label.name = "Sequence"
	_sequence_label.clip_text = true
	_sequence_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_sequence_label.custom_minimum_size = Vector2(TEXT_WIDTH_PX, 0.0)
	add_child(_sequence_label)
	var encode_row := HBoxContainer.new()
	encode_row.name = "EncodeRow"
	_use_ffmpeg.name = "UseFfmpeg"
	_use_ffmpeg.text = tr("Use FFmpeg")
	_use_ffmpeg.toggled.connect(func(_on: bool) -> void: _refresh_enabled())
	_use_ffmpeg.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	encode_row.add_child(_use_ffmpeg)
	_encode.name = "Encode"
	_encode.text = tr("Encode to MP4")
	_encode.pressed.connect(func() -> void: encode())
	encode_row.add_child(_encode)
	add_child(encode_row)


func _build_progress() -> void:
	_progress_box.name = "OfflineProgress"
	_progress_box.visible = false
	_progress_label.name = "OfflineProgressText"
	_progress_label.clip_text = true
	_progress_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_progress_label.custom_minimum_size = Vector2(TEXT_WIDTH_PX, 0.0)
	_progress_box.add_child(_progress_label)
	var row := HBoxContainer.new()
	row.name = "OfflineProgressRow"
	_progress.name = "OfflineProgressBar"
	_progress.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_progress.show_percentage = false
	_progress.min_value = 0.0
	row.add_child(_progress)
	_cancel.name = "OfflineCancel"
	_cancel.text = tr("Cancel")
	_cancel.tooltip_text = tr("Stop Blender at once. Nothing is written to the results folder.")
	_cancel.pressed.connect(func() -> void: cancel())
	row.add_child(_cancel)
	_progress_box.add_child(row)


func _grid_row(grid: GridContainer, text: String, choice: Control, button: Control) -> void:
	var label := Label.new()
	label.text = text
	grid.add_child(label)
	choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var option := choice as OptionButton
	if option != null:
		# The panel is narrow: a long choice is cut with an ellipsis rather than widening the panel; its tooltip says it all.
		option.fit_to_longest_item = false
		option.clip_text = true
		option.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	grid.add_child(choice)
	grid.add_child(button if button != null else Control.new())


func _heading(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_color_override(&"font_color", Color(1.0, 1.0, 1.0, 0.7))
	return label
