extends GdUnitTestSuite
## T-236 Part B, criteria 10 and 11, with a stub backend: the Offline tab shows each `render.status` state with its text; it starts a
## still, a panorama and a camera path as `render.offline` with the spec of contract 6 (the camera base-relative, taken relative to the
## world node, with the render origin shifted by kilometres), shows the job's progress and cancels it; one job runs at a time, and an
## existing output is replaced only after a yes. "Encode to MP4" is offered on a finished video of the Video tab at the video's own frame
## rate, and on an offline path's frames, and is disabled without an encoder, with the reason in its tooltip. The program paths are kept
## in the user's settings and in the Settings dialog.

signal _released

const _SHIFT := [3000.0, 40.0, -4000.0]
const _BLENDER := "/opt/blender-5.0/blender"
const _PATH_ID := "6f1c2a9e-0000-4000-8000-000000000001"
## A basis is float32: its heading is good to about 1e-5 degrees.
const _HEADING_TOLERANCE_DEG := 1e-4

var _sent: Array[Dictionary] = []
var _status_reply := {}
var _replies: Array[IpcEnvelope] = []
var _hold := false
var _cancelled := false
var _asked_folder: Array[String] = []
var _decisions: Array[String] = []
var _answer := true
var _auto_shift_before := false
var _folder := ""
var _job_serial := 0


func before_test() -> void:
	_sent.clear()
	_replies.clear()
	_asked_folder.clear()
	_decisions.clear()
	_hold = false
	_cancelled = false
	_answer = true
	Session.replace_project({}, PackedStringArray())  # the variant of an earlier suite's project would be in the file names
	_status_reply = _found()
	_auto_shift_before = Origin.auto_shift
	Origin.auto_shift = false
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_folder = ProjectSettings.globalize_path("user://t236b_offline")
	DirAccess.make_dir_recursive_absolute(_folder)


func after_test() -> void:
	Origin.bind_world(null)
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.auto_shift = _auto_shift_before
	var dir := DirAccess.open(_folder)
	if dir != null:
		for file_name in dir.get_files():
			dir.remove(file_name)
	DirAccess.remove_absolute(_folder)


# --- the stub backend -------------------------------------------------------------------------------------------------

static func _found() -> Dictionary:
	return {
		"blender": {"found": true, "path": _BLENDER, "version": "5.0.1", "supported": true, "reason_key": "", "reason_args": {},
			"looked_in": ["PATH", "/opt/blender*/blender"]},
		"ffmpeg": _ffmpeg_missing(),
	}


static func _ffmpeg_missing() -> Dictionary:
	return {"found": false, "path": null, "version": null, "reason_key": "render.ffmpeg_missing", "reason_args": {"places": "PATH"},
		"looked_in": ["PATH"]}


static func _blender(reason_key: String, args: Dictionary, found: bool, version: Variant = null, path: Variant = null) -> Dictionary:
	return {
		"blender": {"found": found, "path": path, "version": version, "supported": false, "reason_key": reason_key, "reason_args": args,
			"looked_in": ["PATH", "/usr/bin/blender", "/opt/blender*/blender"]},
		"ffmpeg": _ffmpeg_missing(),
	}


func _stub(method: String, params: Dictionary, timeout: float) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true), "timeout": timeout})
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	if method == "render.status":
		envelope.result = _status_reply.duplicate(true)
		return envelope
	if method == "job.cancel":
		_cancelled = true
		_released.emit()
		envelope.result = {"cancelled": true}
		return envelope
	if _hold:
		await _released
	if _cancelled:
		return _error("E_CANCELLED", "", {}, "cancelled")
	if not _replies.is_empty():
		return _replies.pop_front()
	if method == "render.encode":
		envelope.result = {"path": params["path"], "frames": 12, "encoder": "blender", "elapsed_s": 1.5}
		return envelope
	var outputs: Array = []
	for output: Dictionary in params["spec"]["outputs"]:
		var kind := String(output["kind"])
		var height := int(output["width"]) / 2 if kind == "panorama" else int(output["height"])
		outputs.append({"kind": kind, "path": String(output.get("path", output.get("folder", ""))), "width": int(output["width"]),
			"height": height, "frames": 30 if kind == "path" else null})
	envelope.result = {"outputs": outputs, "blender_version": "5.0.1", "elapsed_s": 2.0, "job_folder": null}
	return envelope


static func _error(code: String, key: String, args: Dictionary, message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "key": key, "args": args, "message": message}
	return envelope


func _sent_of(method: String) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for entry in _sent:
		if entry["method"] == method:
			out.append(entry["params"])
	return out


func _decide(path: String) -> bool:
	_decisions.append(path)
	return _answer


func _new_job_id() -> String:
	_job_serial += 1
	return "job-t236b-%d" % _job_serial


# --- the section under test -------------------------------------------------------------------------------------------

func _section(camera: Camera3D = null, settings: UserSettings = null, paths: CameraPathEditor = null) -> OfflineSection:
	var section: OfflineSection = auto_free(OfflineSection.new())
	add_child(section)
	add_child(section.progress_box())
	var kept := settings if settings != null else UserSettings.new("")
	kept.set_output_folder(_folder)
	section.setup(kept, func() -> Camera3D: return camera, paths, func() -> String: return kept.output_folder(),
			func(kind: String) -> void: _asked_folder.append(kind), Callable(), self)
	section.set_request_override(Callable(self, "_stub"))
	section.job_ids = Callable(self, "_new_job_id")
	section.overwrite_decider = Callable(self, "_decide")
	section.set_clock(func() -> Dictionary: return {"year": 2026, "month": 12, "day": 20, "hour": 9, "minute": 30, "second": 5})
	return section


func _camera(at: Vector3, basis: Basis = Basis()) -> Camera3D:
	var camera: Camera3D = auto_free(Camera3D.new())
	add_child(camera)
	camera.global_transform = Transform3D(basis, at)
	camera.fov = 50.0
	return camera


func _paths_with_one() -> CameraPathEditor:
	var paths: CameraPathEditor = auto_free(CameraPathEditor.new())
	add_child(paths)
	paths.set_request_override(func(method: String, _params: Dictionary, _timeout: float) -> IpcEnvelope:
		var envelope := IpcEnvelope.new()
		envelope.type = "res"
		envelope.result = {"paths": [{"id": _PATH_ID, "name": "Along km 5", "kind": "keyframes", "duration_s": 10.0,
			"spec": {"name": "Along km 5", "kind": "keyframes"}}]} if method == "camera_path.list" else {}
		return envelope)
	return paths


func _render_into(section: OfflineSection, kind: String, outcome: Dictionary) -> void:
	var result := await section.render(kind)
	outcome.merge(result)


## A finished video of the Video tab, as [VideoWriter] reports it: written at 25 fps, rendered at 2.5 frames a second.
func _video_written(spec: Dictionary) -> Dictionary:
	return {"ok": true, "path": spec["folder"], "folder": spec["folder"], "frame_count": 12, "written": 12, "skipped": 0,
		"revision": 3, "render_s": 4.8, "frames_per_s": 2.5}


func _no_cancel() -> void:
	pass


## The project part of an output's name, as the Output mode makes it from the session's project.
static func _project() -> String:
	var project_name: Variant = Session.project_state().get("name")
	return OutputQueue.safe_name(String(project_name) if project_name is String else "", "project")


static func _east() -> Basis:
	return Basis(Vector3.UP, -PI / 2.0)


# --- criterion 10: the states -----------------------------------------------------------------------------------------

func test_a_found_blender_shows_its_version_and_path_and_enables_the_renders() -> void:
	var section := _section(_camera(Vector3.ZERO))
	assert_str(section.blender_text()).is_equal("Looking for Blender…")
	await section.refresh_status()
	assert_str(section.blender_text()).is_equal("Blender 5.0.1")
	assert_str(section.blender_path_text()).is_equal("blender")
	assert_str(section.blender_path_tooltip()).is_equal(_BLENDER)
	assert_bool(section.render_button(OfflineSection.KIND_STILL).disabled).is_false()
	assert_bool(section.render_button(OfflineSection.KIND_PANORAMA).disabled).is_false()


func test_a_blender_too_old_names_its_version_and_disables_the_renders() -> void:
	_status_reply = _blender("render.blender_too_old", {"version": "4.1.1"}, true, "4.1.1", _BLENDER)
	var section := _section(_camera(Vector3.ZERO))
	await section.refresh_status()
	assert_str(section.blender_text()).is_equal("Blender 4.1.1 is too old: offline rendering needs Blender 4.2 or newer.")
	assert_str(section.blender_path_text()).is_equal("blender")
	assert_str(section.blender_path_tooltip()).is_equal(_BLENDER)
	for kind: String in [OfflineSection.KIND_STILL, OfflineSection.KIND_PANORAMA, OfflineSection.KIND_PATH]:
		assert_bool(section.render_button(kind).disabled).is_true()
	assert_str(section.render_button(OfflineSection.KIND_STILL).tooltip_text).is_equal(section.blender_text())
	var refused := await section.render(OfflineSection.KIND_STILL)
	assert_bool(bool(refused["ok"])).is_false()
	assert_array(_sent_of("render.offline")).is_empty()


func test_a_missing_blender_names_the_places_looked_in() -> void:
	var places := "PATH; /usr/bin/blender; /opt/blender*/blender"
	_status_reply = _blender("render.blender_missing", {"places": places}, false)
	var section := _section(_camera(Vector3.ZERO))
	await section.refresh_status()
	assert_str(section.blender_text()).is_equal("Blender was not found. Looked in: " + places)
	assert_str(section.blender_path_text()).is_empty()
	assert_bool(section.render_button(OfflineSection.KIND_STILL).disabled).is_true()


func test_each_path_error_shows_its_own_text() -> void:
	var cases := [
		["render.blender_not_found_at", {"path": "/apps/blender"}, "There is no Blender at /apps/blender. Check its path in Settings…"],
		["render.not_blender", {"path": "/apps/notepad"}, "/apps/notepad is not Blender: the program's file must be named blender."],
		["render.blender_no_version", {"path": "/apps/blender", "reason": "TimeoutExpired"},
			"/apps/blender did not report a Blender version (TimeoutExpired)."],
	]
	for case: Array in cases:
		_status_reply = _blender(String(case[0]), case[1], false, null, String(case[1]["path"]))
		var section := _section(_camera(Vector3.ZERO))
		await section.refresh_status()
		assert_str(section.blender_text()).is_equal(String(case[2]))
		assert_str(section.blender_path_text()).is_empty()
		assert_bool(section.render_button(OfflineSection.KIND_STILL).disabled).is_true()


func test_a_refused_status_shows_the_backends_error() -> void:
	var section := _section(_camera(Vector3.ZERO))
	section.set_request_override(func(_method: String, _params: Dictionary, _timeout: float) -> IpcEnvelope:
		return _error("E_FORBIDDEN", "session.read_only_runs_program", {}, "a read-scope connection may not run a program"))
	await section.refresh_status()
	assert_str(section.blender_text()).is_equal("a read-scope connection may not run a program")
	assert_bool(section.render_button(OfflineSection.KIND_STILL).disabled).is_true()


func test_the_status_is_asked_with_the_settings_paths_and_again_when_they_change() -> void:
	var settings := UserSettings.new("")
	var section := _section(_camera(Vector3.ZERO), settings)
	await section.refresh_status()
	assert_dict(_sent_of("render.status")[0]).is_equal({"blender_path": null, "ffmpeg_path": null})
	settings.set_blender_path("/apps/blender-5/blender")
	await get_tree().process_frame
	var asked := _sent_of("render.status")
	assert_int(asked.size()).is_equal(2)
	assert_dict(asked[1]).is_equal({"blender_path": "/apps/blender-5/blender", "ffmpeg_path": null})
	settings.set_review_author("Someone")  # another setting: no new question
	await get_tree().process_frame
	assert_int(_sent_of("render.status").size()).is_equal(2)


# --- criterion 10: each kind of output, with the spec of contract 6 ----------------------------------------------------

func test_a_still_sends_the_view_cameras_base_relative_pose_and_the_chosen_quality() -> void:
	var settings := UserSettings.new("")
	settings.set_blender_path("/apps/blender-5/blender")
	var section := _section(_camera(Vector3(10.0, 2.0, -20.0)), settings)
	await section.refresh_status()
	section.quality_choice().select(OfflineSection.QUALITY_FINAL)
	section.device_choice().select(2)
	var result := await section.render(OfflineSection.KIND_STILL)
	assert_bool(bool(result["ok"])).is_true()
	var params: Dictionary = _sent_of("render.offline")[0]
	assert_str(String(params["job_id"])).is_equal("job-t236b-1")
	assert_str(String(params["blender_path"])).is_equal("/apps/blender-5/blender")
	assert_bool(bool(params["overwrite"])).is_false()
	assert_dict(params["spec"]["quality"]).is_equal({"samples": 512, "denoise": true, "device": "CPU"})
	var output: Dictionary = params["spec"]["outputs"][0]
	assert_str(String(output["kind"])).is_equal("still")
	assert_int(int(output["width"])).is_equal(1920)
	assert_int(int(output["height"])).is_equal(1080)
	var position: Array = output["camera"]["position"]
	assert_float(float(position[0])).is_equal_approx(3010.0, 1e-9)
	assert_float(float(position[1])).is_equal_approx(42.0, 1e-9)
	assert_float(float(position[2])).is_equal_approx(-4020.0, 1e-9)
	var rotation: Array = output["camera"]["rotation"]
	assert_float(absf(float(rotation[3]))).is_equal_approx(1.0, 1e-6)
	assert_float(float(output["camera"]["fov_deg"])).is_equal_approx(50.0, 1e-6)
	assert_str(String(output["path"]).get_file()).is_equal(_project() + "_variant_offline-still_20261220-093005.png")
	assert_str(String(output["path"]).get_base_dir()).is_equal(_folder)
	assert_str(String(result["path"])).is_equal(String(output["path"]))


func test_a_camera_looking_east_sends_its_rotation_and_a_panorama_heading_of_90() -> void:
	var section := _section(_camera(Vector3(-5.0, 3.0, 7.0), _east()))
	await section.refresh_status()
	await section.render(OfflineSection.KIND_STILL)
	await section.render(OfflineSection.KIND_PANORAMA)
	var sent := _sent_of("render.offline")
	var rotation: Array = sent[0]["spec"]["outputs"][0]["camera"]["rotation"]
	var forward := -Basis(Quaternion(rotation[0], rotation[1], rotation[2], rotation[3])).z
	assert_vector(forward).is_equal_approx(Vector3(1.0, 0.0, 0.0), Vector3(1e-6, 1e-6, 1e-6))
	var panorama: Dictionary = sent[1]["spec"]["outputs"][0]
	assert_str(String(panorama["kind"])).is_equal("panorama")
	assert_float(float(panorama["heading_deg"])).is_equal_approx(90.0, _HEADING_TOLERANCE_DEG)
	assert_float(float(panorama["position"][0])).is_equal_approx(2995.0, 1e-9)
	assert_float(float(panorama["position"][1])).is_equal_approx(43.0, 1e-9)
	assert_float(float(panorama["position"][2])).is_equal_approx(-3993.0, 1e-9)
	assert_int(int(panorama["width"])).is_equal(4096)
	assert_str(String(panorama["path"]).get_file()).is_equal(_project() + "_variant_offline-panorama_20261220-093005.png")


func test_the_heading_is_clockwise_from_grid_north() -> void:
	assert_float(OfflineSection.heading_deg(Basis())).is_equal_approx(0.0, _HEADING_TOLERANCE_DEG)
	assert_float(OfflineSection.heading_deg(_east())).is_equal_approx(90.0, _HEADING_TOLERANCE_DEG)
	assert_float(OfflineSection.heading_deg(Basis(Vector3.UP, PI))).is_equal_approx(180.0, _HEADING_TOLERANCE_DEG)
	assert_float(OfflineSection.heading_deg(Basis(Vector3.UP, PI / 2.0))).is_equal_approx(270.0, _HEADING_TOLERANCE_DEG)
	# Looking down at the ground with the picture's top towards the east: the heading is the up axis's.
	var down := Basis(Vector3(0.0, 0.0, 1.0), Vector3(1.0, 0.0, 0.0), Vector3(0.0, 1.0, 0.0))
	assert_float(OfflineSection.heading_deg(down)).is_equal_approx(90.0, _HEADING_TOLERANCE_DEG)


func test_the_pose_is_taken_relative_to_the_world_node_not_globally() -> void:
	var world: Node3D = auto_free(Node3D.new())
	add_child(world)
	world.position = Vector3(100.0, 0.0, 0.0)
	Origin.bind_world(world)
	var camera: Camera3D = auto_free(Camera3D.new())
	world.add_child(camera)
	camera.transform = Transform3D(_east(), Vector3(10.0, 2.0, -20.0))
	var sent := OfflineSection.still_camera(camera, 16.0 / 9.0)
	assert_float(float(sent["position"][0])).is_equal_approx(3010.0, 1e-9)
	assert_float(float(sent["position"][2])).is_equal_approx(-4020.0, 1e-9)
	assert_float(OfflineSection.heading_deg(OfflineSection.camera_pose(camera).basis)).is_equal_approx(90.0, _HEADING_TOLERANCE_DEG)


func test_a_camera_that_keeps_its_width_sends_its_vertical_angle() -> void:
	var camera := _camera(Vector3.ZERO)
	camera.fov = 90.0
	assert_float(OfflineSection.vertical_fov_deg(camera, 16.0 / 9.0)).is_equal_approx(90.0, 1e-9)
	camera.keep_aspect = Camera3D.KEEP_WIDTH
	var expected := rad_to_deg(2.0 * atan(1.0 / (16.0 / 9.0)))
	assert_float(OfflineSection.vertical_fov_deg(camera, 16.0 / 9.0)).is_equal_approx(expected, 1e-9)


func test_a_camera_path_sends_its_id_rate_range_and_folder() -> void:
	var paths := _paths_with_one()
	var section := _section(_camera(Vector3.ZERO), null, paths)
	await section.refresh_status()
	assert_bool(section.render_button(OfflineSection.KIND_PATH).disabled).is_true()
	await paths.refresh()
	await paths.select(_PATH_ID)
	assert_bool(section.render_button(OfflineSection.KIND_PATH).disabled).is_false()
	section.path_fps_choice().select(VideoWriter.FPS_CHOICES.find(25))
	section.path_size_choice().select(0)
	await section.render(OfflineSection.KIND_PATH)
	section.set_frames(false, 10, 39)
	await section.render(OfflineSection.KIND_PATH)
	var sent := _sent_of("render.offline")
	var whole: Dictionary = sent[0]["spec"]["outputs"][0]
	assert_str(String(whole["kind"])).is_equal("path")
	assert_str(String(whole["camera_path"])).is_equal(_PATH_ID)
	assert_int(int(whole["fps"])).is_equal(25)
	assert_int(int(whole["width"])).is_equal(1280)
	assert_int(int(whole["height"])).is_equal(720)
	assert_object(whole["first"]).is_null()
	assert_object(whole["last"]).is_null()
	assert_str(String(whole["folder"])).is_equal(_folder.path_join(_project() + "_variant_offline-video_Along_km_5"))
	var part: Dictionary = sent[1]["spec"]["outputs"][0]
	assert_int(int(part["first"])).is_equal(10)
	assert_int(int(part["last"])).is_equal(39)
	assert_dict(section.sequence()).is_equal({"folder": String(whole["folder"]), "fps": 25})


func test_without_a_results_folder_the_render_asks_for_one_first() -> void:
	var settings := UserSettings.new("")
	var section := _section(_camera(Vector3.ZERO), settings)
	section.setup(settings, func() -> Camera3D: return null, null, func() -> String: return "",
			func(kind: String) -> void: _asked_folder.append(kind), Callable(), self)
	await section.refresh_status()
	var result := await section.render(OfflineSection.KIND_PANORAMA)
	assert_dict(result).is_empty()
	assert_array(_asked_folder).contains_exactly(["panorama"])
	assert_array(_sent_of("render.offline")).is_empty()


# --- criterion 10: progress, cancel, one job at a time, overwrite -------------------------------------------------------

func test_the_progress_shows_each_phase_of_its_own_job_and_cancel_ends_it() -> void:
	var section := _section(_camera(Vector3.ZERO))
	await section.refresh_status()
	_hold = true
	var outcome := {}
	_render_into(section, OfflineSection.KIND_STILL, outcome)
	await get_tree().process_frame
	assert_bool(section.is_busy()).is_true()
	assert_bool(section.progress_box().visible).is_true()
	assert_bool(section.render_button(OfflineSection.KIND_PANORAMA).disabled).is_true()
	var job := section.job_id()
	Backend.job_progress.emit(job, {"job_id": job, "phase": "collect", "done": 0, "total": 1})
	assert_str(section.progress_text()).is_equal("Offline still: Collecting the scene…")
	Backend.job_progress.emit(job, {"job_id": job, "phase": "loading", "done": 0, "total": null})
	assert_str(section.progress_text()).is_equal("Offline still: Blender is loading the scene…")
	assert_bool(section.progress_bar().indeterminate).is_true()
	Backend.job_progress.emit(job, {"job_id": job, "phase": "rendering", "done": 3, "total": 8})
	assert_str(section.progress_text()).is_equal("Offline still: Rendering 3 of 8…")
	assert_bool(section.progress_bar().indeterminate).is_false()
	assert_float(section.progress_bar().value / section.progress_bar().max_value).is_equal_approx(0.375, 1e-9)
	Backend.job_progress.emit("job-of-someone-else", {"phase": "writing", "done": 1, "total": 1})
	assert_str(section.progress_text()).is_equal("Offline still: Rendering 3 of 8…")
	var second := await section.render(OfflineSection.KIND_PANORAMA)
	assert_str(String(second["key"])).is_equal("output.offline_busy")
	assert_int(_sent_of("render.offline").size()).is_equal(1)
	await section.cancel()
	await get_tree().process_frame
	assert_dict(_sent_of("job.cancel")[0]).is_equal({"job_id": job})
	assert_bool(bool(outcome["ok"])).is_false()
	assert_bool(bool(outcome["cancelled"])).is_true()
	assert_str(String(outcome["message"])).is_equal("Cancelled: nothing was written.")
	assert_bool(section.is_busy()).is_false()
	assert_bool(section.progress_box().visible).is_false()
	assert_bool(section.render_button(OfflineSection.KIND_STILL).disabled).is_false()


func test_an_existing_output_is_replaced_only_after_a_yes() -> void:
	var section := _section(_camera(Vector3.ZERO))
	await section.refresh_status()
	_answer = false
	_replies.append(_error("E_BAD_PARAMS", "render.output_exists", {"path": "/out/frames"}, "/out/frames exists"))
	var kept := await section.render(OfflineSection.KIND_STILL)
	assert_bool(bool(kept["ok"])).is_false()
	assert_array(_decisions).contains_exactly(["/out/frames"])
	assert_int(_sent_of("render.offline").size()).is_equal(1)
	_answer = true
	_replies.append(_error("E_BAD_PARAMS", "render.output_exists", {"path": "/out/frames"}, "/out/frames exists"))
	var replaced := await section.render(OfflineSection.KIND_STILL)
	assert_bool(bool(replaced["ok"])).is_true()
	var sent := _sent_of("render.offline")
	assert_int(sent.size()).is_equal(3)
	assert_bool(bool(sent[1]["overwrite"])).is_false()
	assert_bool(bool(sent[2]["overwrite"])).is_true()


func test_a_failed_render_shows_the_backends_sentence_as_it_comes() -> void:
	var section := _section(_camera(Vector3.ZERO))
	await section.refresh_status()
	var why := "the PNG is 320 × 180, not 1920 × 1080"
	_replies.append(_error("E_INTERNAL", "render.output_invalid", {"path": "/out/still.png", "why": why},
			"the output /out/still.png is not valid: " + why))
	var reported: Array[Dictionary] = []
	section.finished.connect(func(_kind: String, result: Dictionary) -> void: reported.append(result))
	var failed := await section.render(OfflineSection.KIND_STILL)
	assert_str(String(failed["key"])).is_equal("render.output_invalid")
	assert_str(String(failed["message"])).is_equal("the output /out/still.png is not valid: " + why)
	assert_int(reported.size()).is_equal(1)


# --- criterion 11: Encode to MP4 ---------------------------------------------------------------------------------------

func _mode(settings: UserSettings) -> OutputMode:
	var host := Control.new()
	host.size = Vector2(1280, 720)
	add_child(host)
	auto_free(host)
	var mode := OutputMode.new()
	host.add_child(mode)
	settings.set_output_folder(_folder)
	mode.setup(null, func() -> Camera3D: return null, null, settings, host)
	mode.offline().set_request_override(Callable(self, "_stub"))
	mode.offline().job_ids = Callable(self, "_new_job_id")
	mode.offline().overwrite_decider = Callable(self, "_decide")
	return mode


func _video_button(mode: OutputMode) -> Button:
	return mode.find_child("EncodeVideo", true, false) as Button


func test_encode_is_offered_on_a_finished_video_at_the_videos_own_frame_rate() -> void:
	var mode := _mode(UserSettings.new(""))
	await mode.offline().refresh_status()
	assert_bool(_video_button(mode).disabled).is_true()
	var frames := _folder.path_join("plan_base_video_ride")
	mode.queue().set_runner(OutputMode.KIND_VIDEO, Callable(self, "_video_written"), Callable(self, "_no_cancel"))
	mode.queue().add(OutputMode.KIND_VIDEO, {"path_id": _PATH_ID, "fps": 25, "width": 1280, "height": 720, "look": "presentation",
		"folder": frames}, "Video")
	await get_tree().process_frame
	assert_dict(mode.offline().sequence()).is_equal({"folder": frames, "fps": 25})
	assert_bool(_video_button(mode).disabled).is_false()
	assert_str(_video_button(mode).tooltip_text).is_equal("Encode plan_base_video_ride at 25 fps to plan_base_video_ride.mp4.")
	var result := await mode.offline().encode()
	assert_bool(bool(result["ok"])).is_true()
	var params: Dictionary = _sent_of("render.encode")[0]
	assert_str(String(params["frames_dir"])).is_equal(frames)
	assert_int(int(params["fps"])).is_equal(25)
	assert_str(String(params["path"])).is_equal(frames + ".mp4")
	assert_object(params["encoder"]).is_null()
	assert_bool(bool(params["overwrite"])).is_false()
	assert_bool(params.has("job_id")).is_true()


func test_encode_is_disabled_without_an_encoder_and_its_tooltip_says_why() -> void:
	var places := "PATH; /usr/bin/blender"
	_status_reply = _blender("render.blender_missing", {"places": places}, false)
	var section := _section(_camera(Vector3.ZERO))
	await section.refresh_status()
	var button := section.render_button(OfflineSection.KIND_ENCODE)
	assert_bool(button.disabled).is_true()
	assert_str(button.tooltip_text).contains("Write a camera path's frames first")
	section.offer_sequence(_folder.path_join("frames"), 30)
	assert_bool(button.disabled).is_true()
	assert_str(button.tooltip_text).contains("No encoder")
	assert_str(button.tooltip_text).contains("Blender was not found. Looked in: " + places)
	assert_str(button.tooltip_text).contains("FFmpeg was not found. Looked in: PATH")
	assert_bool(section.ffmpeg_box().disabled).is_true()
	var refused := await section.encode()
	assert_bool(bool(refused["ok"])).is_false()
	assert_array(_sent_of("render.encode")).is_empty()


func test_with_ffmpeg_alone_encode_is_offered_and_ffmpeg_may_be_chosen() -> void:
	_status_reply = _blender("render.blender_missing", {"places": "PATH"}, false)
	_status_reply["ffmpeg"] = {"found": true, "path": "/usr/bin/ffmpeg", "version": "7.1", "reason_key": "", "reason_args": {},
		"looked_in": ["PATH"]}
	var settings := UserSettings.new("")
	settings.set_ffmpeg_path("/usr/bin/ffmpeg")
	var section := _section(_camera(Vector3.ZERO), settings)
	await section.refresh_status()
	section.offer_sequence(_folder.path_join("frames"), 24)
	var button := section.render_button(OfflineSection.KIND_ENCODE)
	assert_bool(button.disabled).is_false()
	assert_bool(section.ffmpeg_box().disabled).is_false()
	section.ffmpeg_box().button_pressed = true
	await section.encode()
	var params: Dictionary = _sent_of("render.encode")[0]
	assert_str(String(params["encoder"])).is_equal("ffmpeg")
	assert_str(String(params["ffmpeg_path"])).is_equal("/usr/bin/ffmpeg")
	assert_int(int(params["fps"])).is_equal(24)


func test_an_existing_video_is_replaced_only_after_a_yes() -> void:
	var section := _section(_camera(Vector3.ZERO))
	await section.refresh_status()
	var frames := _folder.path_join("frames")
	section.offer_sequence(frames, 30)
	var video := FileAccess.open(frames + ".mp4", FileAccess.WRITE)
	video.store_string("old")
	video.close()
	_answer = false
	await section.encode()
	assert_array(_sent_of("render.encode")).is_empty()
	_answer = true
	await section.encode()
	assert_bool(bool(_sent_of("render.encode")[0]["overwrite"])).is_true()
	assert_array(_decisions).contains_exactly([frames + ".mp4", frames + ".mp4"])


# --- the panel, the settings and the dialog ----------------------------------------------------------------------------

func test_the_output_mode_has_an_offline_tab_and_its_progress_row_sits_under_the_queues() -> void:
	var mode := _mode(UserSettings.new(""))
	var tabs := mode.find_child("Tabs", true, false) as TabBar
	assert_int(tabs.tab_count).is_equal(3)
	assert_str(tabs.get_tab_title(OutputMode.TAB_OFFLINE)).is_equal("Offline")
	mode.show_tab(OutputMode.TAB_OFFLINE)
	await get_tree().process_frame
	assert_bool(mode.offline().visible).is_true()
	assert_int(_sent_of("render.status").size()).is_equal(1)
	var column := mode.offline().progress_box().get_parent()
	var queue_row := column.find_child("ProgressRow", false, false)
	assert_int(mode.offline().progress_box().get_index()).is_equal(queue_row.get_index() + 1)
	mode.show_tab(OutputMode.TAB_PICTURES)
	assert_bool(mode.offline().visible).is_false()


func test_the_offline_tab_keeps_the_panels_width() -> void:
	var mode := _mode(UserSettings.new(""))
	mode.set_open(true)
	await mode.offline().refresh_status()
	mode.offline().set_frames(false, 0, 120)
	mode.show_tab(OutputMode.TAB_VIDEO)
	await get_tree().process_frame
	var video := mode.get_combined_minimum_size()
	mode.show_tab(OutputMode.TAB_OFFLINE)
	await get_tree().process_frame
	var offline := mode.get_combined_minimum_size()
	assert_float(video.x).is_less_equal(OutputMode.WIDTH_PX + 0.5)
	assert_float(offline.x).is_less_equal(OutputMode.WIDTH_PX + 0.5)


func test_the_program_paths_are_kept_as_absolute_paths_or_nothing_and_survive_a_reload() -> void:
	var path := "user://t236b_settings_%d.cfg" % Time.get_ticks_usec()
	var settings := UserSettings.new(path)
	assert_str(settings.blender_path()).is_empty()
	settings.set_blender_path("blender")  # not absolute: ignored
	assert_str(settings.blender_path()).is_empty()
	settings.set_blender_path("/apps/blender-5/blender")
	settings.set_ffmpeg_path("/usr/bin/ffmpeg")
	assert_bool(settings.save()).is_true()
	var again := UserSettings.new(path)
	assert_str(again.blender_path()).is_equal("/apps/blender-5/blender")
	assert_str(again.ffmpeg_path()).is_equal("/usr/bin/ffmpeg")
	again.set_ffmpeg_path("")
	again.save()
	assert_str(UserSettings.new(path).ffmpeg_path()).is_empty()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


func test_the_settings_dialog_keeps_the_program_paths_it_is_given() -> void:
	var dialog: SettingsDialog = auto_free(SettingsDialog.new())
	add_child(dialog)
	var settings := UserSettings.new("")
	settings.set_blender_path("/apps/blender-5/blender")
	dialog.bind_programs(settings)
	var blender := dialog.program_field(SettingsDialog.PROGRAM_BLENDER)
	var ffmpeg := dialog.program_field(SettingsDialog.PROGRAM_FFMPEG)
	assert_str(blender.text).is_equal("/apps/blender-5/blender")
	assert_str(ffmpeg.text).is_empty()
	ffmpeg.text = "ffmpeg"
	ffmpeg.text_submitted.emit(ffmpeg.text)
	assert_bool(dialog.program_refusal_label().visible).is_true()
	assert_str(settings.ffmpeg_path()).is_empty()
	ffmpeg.text = "/usr/bin/ffmpeg"
	ffmpeg.text_submitted.emit(ffmpeg.text)
	assert_bool(dialog.program_refusal_label().visible).is_false()
	assert_str(settings.ffmpeg_path()).is_equal("/usr/bin/ffmpeg")
	blender.text = ""
	blender.text_submitted.emit(blender.text)
	assert_str(settings.blender_path()).is_empty()


func test_each_phase_has_its_text() -> void:
	assert_str(OfflineSection.phase_text("write", 0, 1)).is_equal("Writing the scene for Blender…")
	assert_str(OfflineSection.phase_text("writing", 1, 1)).is_equal("Writing the pictures…")
	assert_str(OfflineSection.phase_text("encoding", 5, 30)).is_equal("Encoding frame 5 of 30…")
	assert_str(OfflineSection.phase_text("encoding", 5, null)).is_equal("Encoding…")
	assert_str(OfflineSection.phase_text("rendering", 0, null)).is_equal("Rendering…")
