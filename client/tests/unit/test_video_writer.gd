extends GdUnitTestSuite
## The video of a camera path (T-235 Part B, contract 8, criterion 10): a stub backend bakes a known 10 s table at 30 fps, a render seam
## stands in for the offscreen viewport, and a fake streaming source loads again after every camera move. The writer writes 301 frames,
## `frame_000000` to `frame_000300`, each once the view has settled; a bound run's lead is at `t_from + k / 30` in frame `k`; a stopped
## write resumes with the missing frames only; a table of another revision refuses to resume with its key.

const _PATH_ID := "path-video"
const _FPS := 30
const _DURATION_S := 10.0
const _FRAMES := 301
const _T_FROM := 5.0
const _SHIFT := [2000.0, 50.0, -1500.0]
const _FOLDER := "user://coypu_test_video_writer"

## A streaming source that loads for a few frames after each camera move.
class LoadingSource:
	extends RefCounted
	var frames_left := 0

	func settled() -> bool:
		return frames_left <= 0

	func settle_name() -> String:
		return "terrain"


var _writer: VideoWriter
var _settle: ViewSettle
var _source := LoadingSource.new()
var _revision := 11
var _kind := "follow_run"
var _rendered: Array[Dictionary] = []
var _playback: PlaybackController
var _auto_shift_before := false


func before_test() -> void:
	_rendered.clear()
	_revision = 11
	_kind = "follow_run"
	_source = LoadingSource.new()
	_auto_shift_before = Origin.auto_shift
	Origin.auto_shift = false
	Origin.shift_to(_SHIFT[0], _SHIFT[1], _SHIFT[2])
	_settle = auto_free(ViewSettle.new())
	add_child(_settle)
	_settle.use_seams(Callable(self, "_frame"))
	_settle.register(_source)
	_playback = _bound_playback()
	_writer = auto_free(VideoWriter.new())
	add_child(_writer)
	_writer.setup(null, Callable(), _settle, func() -> PlaybackController: return _playback, func(_run_id: String) -> bool: return true)
	_writer.set_request_override(Callable(self, "_stub"))
	_writer.use_render_seam(Callable(self, "_render"))
	_writer.frame_posed.connect(func(_k: int) -> void: _source.frames_left = 3)
	_clear_folder()


func after_test() -> void:
	_clear_folder()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_FOLDER))
	Origin.shift_to(0.0, 0.0, 0.0)
	Origin.auto_shift = _auto_shift_before


func _clear_folder() -> void:
	var folder := ProjectSettings.globalize_path(_FOLDER)
	var dir := DirAccess.open(folder)
	if dir == null:
		return
	for file_name in dir.get_files():
		dir.remove(file_name)


func _frame() -> void:
	await get_tree().process_frame
	_source.frames_left -= 1


## A run of 41 rows 1 s apart at 10 m/s, so the lead is at 10 t metres; an empty consist.
func _bound_playback() -> PlaybackController:
	var station := PackedFloat32Array()
	var speed := PackedFloat32Array()
	var accel := PackedFloat32Array()
	for i in 41:
		station.append(10.0 * i)
		speed.append(10.0)
		accel.append(0.0)
	var run_envelope := IpcEnvelope.new()
	run_envelope.result = {"run_id": "run-1", "dt": 1.0, "row_count": 41, "duration_s": 40.0, "direction": 1, "stops": []}
	run_envelope.blobs = {"station": station, "speed": speed, "accel": accel}
	var table_envelope := IpcEnvelope.new()
	table_envelope.result = {"alignment_id": "line", "row_count": 0, "station_start": 0.0, "station_end": 400.0}
	table_envelope.blobs = {}
	var controller: PlaybackController = auto_free(PlaybackController.new())
	var node: TrainsetNode = auto_free(TrainsetNode.build({"trainset_id": "set", "cars": []}))
	controller.bind(AlignmentTable.from_envelope(table_envelope), RunTable.from_envelope(run_envelope), node, TimelineState.new())
	return controller


static func _row(k: int) -> PackedFloat64Array:
	return PackedFloat64Array([2400.0 + 1.5 * k, 60.0, -1800.0 - 0.75 * k])


func _stub(method: String, _params: Dictionary, _timeout: float) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	if method == "camera_path.list":
		var spec := {"name": "Cab ride", "kind": _kind}
		if _kind == "follow_run":
			spec["follow_run"] = {"run_id": "run-1", "view": "cab", "t_from": _T_FROM, "t_to": _T_FROM + _DURATION_S}
		envelope.result = {"paths": [{"id": _PATH_ID, "name": "Cab ride", "kind": _kind, "duration_s": _DURATION_S, "spec": spec}]}
		return envelope
	var position := PackedFloat64Array()
	var rotation := PackedFloat32Array()
	var fov := PackedFloat32Array()
	for k in _FRAMES:
		position.append_array(_row(k))
		var q := Quaternion(Vector3.UP, 0.01 * k)
		rotation.append_array([q.x, q.y, q.z, q.w])
		fov.append(60.0)
	envelope.result = {"id": _PATH_ID, "revision": _revision, "fps": _FPS, "frame_count": _FRAMES, "duration_s": _DURATION_S}
	envelope.blobs = {"position": position, "rotation": rotation, "fov_deg": fov}
	return envelope


func _render(size: Vector2i, camera: Camera3D, k: int) -> Image:
	_rendered.append({
		"k": k, "settled": _source.settled(), "position": camera.global_position, "lead": _playback.lead_station(),
		"time": _playback.time(),
	})
	return Image.create(size.x, size.y, false, Image.FORMAT_RGB8)


func _spec(extra: Dictionary = {}) -> Dictionary:
	var spec := {
		"path_id": _PATH_ID, "fps": _FPS, "width": 1280, "height": 720, "look": "engineering",
		"folder": ProjectSettings.globalize_path(_FOLDER),
	}
	spec.merge(extra, true)
	return spec


func _frames_on_disk() -> PackedStringArray:
	var out := PackedStringArray()
	if not DirAccess.dir_exists_absolute(ProjectSettings.globalize_path(_FOLDER)):
		return out
	for file_name in DirAccess.get_files_at(ProjectSettings.globalize_path(_FOLDER)):
		if file_name.begins_with("frame_") and file_name.ends_with(".png"):
			out.append(file_name)
	out.sort()
	return out


func test_a_ten_second_path_at_30_fps_writes_301_frames_each_after_the_view_settled() -> void:
	var result := await _writer.write(_spec())
	assert_bool(bool(result.get("ok", false))).append_failure_message(str(result)).is_true()
	assert_int(int(result["frame_count"])).is_equal(_FRAMES)
	assert_int(int(result["written"])).is_equal(_FRAMES)
	var frames := _frames_on_disk()
	assert_int(frames.size()).is_equal(_FRAMES)
	assert_str(frames[0]).is_equal("frame_000000.png")
	assert_str(frames[frames.size() - 1]).is_equal("frame_000300.png")
	assert_bool(FileAccess.file_exists(ProjectSettings.globalize_path(_FOLDER).path_join("frame_000301.png"))).is_false()
	for entry in _rendered:
		assert_bool(bool(entry["settled"])).append_failure_message("frame %d was captured before the view settled" % entry["k"]).is_true()
	var manifest := VideoWriter.read_manifest(ProjectSettings.globalize_path(_FOLDER).path_join(VideoWriter.MANIFEST))
	assert_dict(manifest).is_equal({
		"path_id": _PATH_ID, "revision": 11, "fps": _FPS, "width": 1280, "height": 720, "look": "engineering", "frame_count": _FRAMES,
	})


func test_each_frame_poses_the_camera_on_its_row_through_origin_local_of() -> void:
	var result := await _writer.write(_spec())
	assert_bool(bool(result.get("ok", false))).is_true()
	for entry in _rendered:
		var k: int = entry["k"]
		var expected := Origin.local_of(_row(k))
		assert_float((entry["position"] as Vector3).distance_to(expected)).append_failure_message("frame %d" % k).is_less_equal(1e-4)


func test_the_bound_runs_lead_in_frame_k_is_the_runs_at_t_from_plus_k_over_30() -> void:
	var result := await _writer.write(_spec())
	assert_bool(bool(result.get("ok", false))).is_true()
	assert_int(_rendered.size()).is_equal(_FRAMES)
	var run := _playback.run_table()
	for entry in _rendered:
		var t := _T_FROM + float(entry["k"]) / _FPS
		assert_float(float(entry["lead"])).append_failure_message("frame %d" % entry["k"]).is_equal_approx(run.station_at(t), 1e-3)
	assert_bool(_playback.is_playing()).is_false()


func test_a_path_without_a_run_moves_the_bound_run_from_its_own_time() -> void:
	_kind = "keyframes"
	_playback.seek(12.0)
	var result := await _writer.write(_spec())
	assert_bool(bool(result.get("ok", false))).is_true()
	assert_float(float(_rendered[30]["time"])).is_equal_approx(13.0, 1e-6)


func test_a_write_stopped_after_100_frames_resumes_with_the_missing_frames_only() -> void:
	var stop := func(k: int, _count: int) -> void:
		if k == 99:
			_writer.cancel()
	_writer.frame_done.connect(stop)
	var stopped := await _writer.write(_spec())
	_writer.frame_done.disconnect(stop)
	assert_bool(bool(stopped.get("ok", true))).is_false()
	assert_str(String(stopped["key"])).is_equal(RealtimeStill.CANCELLED_KEY)
	assert_int(_frames_on_disk().size()).is_equal(100)
	_rendered.clear()
	var resumed := await _writer.write(_spec())
	assert_bool(bool(resumed.get("ok", false))).append_failure_message(str(resumed)).is_true()
	assert_int(int(resumed["skipped"])).is_equal(100)
	assert_int(int(resumed["written"])).is_equal(_FRAMES - 100)
	assert_int(int(_rendered[0]["k"])).is_equal(100)
	assert_int(_rendered.size()).is_equal(_FRAMES - 100)
	assert_int(_frames_on_disk().size()).is_equal(_FRAMES)


func test_a_table_of_another_revision_refuses_to_resume_unless_overwritten() -> void:
	_writer.frame_done.connect(func(k: int, _count: int) -> void:
		if k == 9:
			_writer.cancel())
	await _writer.write(_spec())
	assert_int(_frames_on_disk().size()).is_equal(10)
	_revision = 12
	_rendered.clear()
	var refused := await _writer.write(_spec())
	assert_bool(bool(refused.get("ok", true))).is_false()
	assert_str(String(refused["key"])).is_equal(VideoWriter.RESUME_MISMATCH_KEY)
	assert_str(String(refused["message"])).is_not_empty()
	assert_array(_rendered).is_empty()
	assert_int(_frames_on_disk().size()).is_equal(10)
	for connection: Dictionary in _writer.frame_done.get_connections():
		_writer.frame_done.disconnect(connection["callable"])
	var overwritten := await _writer.write(_spec({"overwrite": true}))
	assert_bool(bool(overwritten.get("ok", false))).is_true()
	assert_int(int(overwritten["written"])).is_equal(_FRAMES)
	var manifest := VideoWriter.read_manifest(ProjectSettings.globalize_path(_FOLDER).path_join(VideoWriter.MANIFEST))
	assert_int(int(manifest["revision"])).is_equal(12)


func test_a_view_that_does_not_settle_ends_the_write_with_the_settle_key() -> void:
	_writer.settle_timeout_s = 0.2
	_writer.frame_posed.connect(func(_k: int) -> void: _source.frames_left = 1_000_000)
	var result := await _writer.write(_spec())
	assert_bool(bool(result.get("ok", true))).is_false()
	assert_str(String(result["key"])).is_equal(ViewSettle.NOT_SETTLED_KEY)
	assert_array(_rendered).is_empty()


func test_a_spec_outside_the_choices_is_refused_before_anything_is_baked() -> void:
	for extra: Dictionary in [{"fps": 29}, {"width": 1000}, {"look": "sketch"}, {"folder": ""}, {"path_id": ""}]:
		var result := await _writer.write(_spec(extra))
		assert_str(String(result.get("key", ""))).append_failure_message(str(extra)).is_equal(RealtimeStill.BAD_SPEC_KEY)
	assert_array(_rendered).is_empty()
	assert_int(_frames_on_disk().size()).is_equal(0)
