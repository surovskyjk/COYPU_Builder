class_name XrRestart
extends RefCounted
## Starting the app again in VR mode from a normal start (T-313, contract 7): the arguments, and the view that comes back. OpenXR can only
## be started with the engine, so Enter VR from a normal start needs this; ADR 0026 §2 keeps every normal start free of OpenXR.
##
## The view travels in [constant RESUME_PATH], a small file in the user's folder that is read once and is good for [constant MAX_AGE_S].

const RESUME_PATH := "user://vr_resume.json"
const MAX_AGE_S := 900
const READ_ONLY := "--read-only"
## The user arguments that are not carried over: the new start opens its own backend, and has its own project and purpose.
const DROPPED := {
	"--attach": 0, "--backend-url": 1, "--project": 1, "--capture": 1, "--capture-out": 1, "--xr-route": 1, "--xr-mock": 0, "--vr": 0,
	"--vr-resume": 0, "--vr-left": 0, "--vr-left-work": 1,
}


## `user_args`, the present arguments after `--`, with `--read-only` exactly when the open project is still the one it opened (T-343): the
## user may have opened another one since.
static func own_args(user_args: PackedStringArray) -> PackedStringArray:
	var out := PackedStringArray()
	for arg in user_args:
		if arg != "--read-only":
			out.append(arg)
	if ProjectFiles.is_read_only_start():
		out.append("--read-only")
	return out


## The command line of the app started again in VR mode with `project` (its path, or "" for none). `project_dir` is the folder of a run
## from the sources, and empty for an exported build; `user_args` are the present ones after `--`. `screen` is where the window opens
## again, since a new start would open on the main screen; -1 leaves it there.
static func arguments(project_dir: String, project: String, user_args: PackedStringArray, screen: int = -1) -> PackedStringArray:
	return _engine_part(project_dir, screen) + PackedStringArray(["--xr-mode", "on", "--"]) + _app_part(project, user_args, ["--vr", "--vr-resume"])


## The command line of the normal start that takes over when the VR software ended (T-326): no VR mode, the same project and window.
static func desktop_arguments(project_dir: String, project: String, user_args: PackedStringArray, screen: int = -1,
		maximised := false) -> PackedStringArray:
	return _engine_part(project_dir, screen) + PackedStringArray(["--maximized", "--"] if maximised else ["--"]) \
			+ _app_part(project, user_args, ["--vr-left"])


## `user_args` for a start that opens the project of now again: `--read-only`, which holds for the project the app was started with, stays only
## while the open project is `read_only`. The user may have opened another one since, to change it.
static func args_for_open_project(user_args: PackedStringArray, read_only: bool) -> PackedStringArray:
	var out := user_args.duplicate()
	while not read_only and out.has(READ_ONLY):
		out.remove_at(out.find(READ_ONLY))
	return out


## Whether the open project was opened read-only. One saved as another file since is not: its path is a new one.
static func is_project_read_only() -> bool:
	var info := Session.project_info()
	return bool(info.get("read_only", false)) and info.get("path") == Session.project_state().get("path")


static func _engine_part(project_dir: String, screen: int) -> PackedStringArray:
	var out := PackedStringArray()
	if not project_dir.is_empty():
		out.append_array(["--path", project_dir])
	if screen >= 0:
		out.append_array(["--screen", str(screen)])
	return out


static func _app_part(project: String, user_args: PackedStringArray, purpose: PackedStringArray) -> PackedStringArray:
	var out := PackedStringArray()
	var index := 0
	while index < user_args.size():
		var arg := user_args[index]
		if DROPPED.has(arg):
			index += 1 + int(DROPPED[arg])
			continue
		out.append(arg)
		index += 1
	out.append_array(purpose)
	if not project.is_empty():
		out.append_array(["--project", project])
	return out


## The folder of the sources this run was started from, or "" for an exported build.
static func project_dir() -> String:
	return "" if OS.has_feature("template") else ProjectSettings.globalize_path("res://").trim_suffix("/")


## Keeps `view` for the next start. Returns whether it was written.
static func keep(view: Dictionary, path: String = RESUME_PATH) -> bool:
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return false
	var kept := view.duplicate()
	kept["at"] = Time.get_unix_time_from_system()
	return file.store_string(JSON.stringify(kept, "", true, true))


## The view kept by the last start, once: the file goes. Empty when there is none, or an old or damaged one.
static func take(path: String = RESUME_PATH) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var read: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	if not read is Dictionary:
		return {}
	var age := Time.get_unix_time_from_system() - float((read as Dictionary).get("at", 0.0))
	return read if age >= -1.0 and age <= MAX_AGE_S else {}


## The desktop's view: where the camera stands and looks, how far its pivot is, and the playback's time (-1 without a run).
static func view_of(cameras: CameraManager, playback: PlaybackController) -> Dictionary:
	var camera := cameras.active_camera()
	var eye := Origin.render_to_base(camera.global_position)
	var forward := -camera.global_basis.z
	var orbit := cameras.get_node_or_null("OrbitCamera") as OrbitCamera
	var bound := playback != null and is_instance_valid(playback) and playback.is_bound()
	return {
		"eye": [eye[0], eye[1], eye[2]], "forward": [forward.x, forward.y, forward.z],
		"distance": orbit.distance() if orbit != null else OrbitCamera.DEFAULT_DISTANCE_M,
		"time": playback.time() if bound else -1.0,
	}


## Shows `view` ([method view_of]) with the orbit camera again. Returns whether it could be read.
static func show_view(view: Dictionary, cameras: CameraManager, playback: PlaybackController) -> bool:
	var eye: Variant = view.get("eye")
	var forward: Variant = view.get("forward")
	var orbit := cameras.get_node_or_null("OrbitCamera") as OrbitCamera
	if orbit == null or not eye is Array or (eye as Array).size() != 3 or not forward is Array or (forward as Array).size() != 3:
		return false
	var time := float(view.get("time", -1.0))
	if time >= 0.0 and playback != null and is_instance_valid(playback) and playback.is_bound():
		playback.seek(time)
	cameras.set_mode(CameraManager.Mode.ORBIT)
	orbit.set_view(orbit.yaw(), orbit.pitch(), float(view.get("distance", OrbitCamera.DEFAULT_DISTANCE_M)))
	orbit.look_from(PackedFloat64Array([float(eye[0]), float(eye[1]), float(eye[2])]),
			Vector3(float(forward[0]), float(forward[1]), float(forward[2])))
	return true
