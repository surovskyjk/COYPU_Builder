extends GdUnitTestSuite
## T-250 contract 10 (F222): the Output mode's `setup()` and `setup_video()` may be called in either order. The hooks given to
## `setup_video()` (the playback, the binding of a run and the view's camera) survive a later `setup()`, in the video and in the
## camera paths.

var _bound: Array[String] = []
var _used: Array = []


func before_test() -> void:
	_bound.clear()
	_used.clear()


func _mode() -> OutputMode:
	var host := Control.new()
	host.size = Vector2(1280, 720)
	add_child(host)
	auto_free(host)
	var mode := OutputMode.new()
	host.add_child(mode)
	return mode


func _bind_run(run_id: String) -> bool:
	_bound.append(run_id)
	return true


func _use_camera(camera: Camera3D) -> void:
	_used.append(camera)


func _setup_video(mode: OutputMode, playback: PlaybackController) -> void:
	var playback_source := func() -> PlaybackController: return playback
	mode.setup_video(null, func() -> Camera3D: return null, null, playback_source, _bind_run, _use_camera)


func _setup(mode: OutputMode) -> void:
	mode.setup(null, func() -> Camera3D: return null, null, UserSettings.new(""), mode.get_parent())


func _assert_hooks_answer(mode: OutputMode, playback: PlaybackController) -> void:
	assert_object(mode.video()._playback()).is_same(playback)
	assert_bool(await mode.video()._bind("run-7")).is_true()
	assert_array(_bound).contains_exactly(["run-7"])
	assert_bool(mode.video()._use_camera.is_valid()).is_true()
	mode.video()._use_camera.call(null)
	assert_int(_used.size()).is_equal(1)
	assert_object(mode.camera_paths()._playback()).is_same(playback)
	assert_bool(mode.camera_paths()._use_camera.is_valid()).is_true()


func test_setup_video_before_setup_keeps_the_videos_hooks() -> void:
	var playback: PlaybackController = auto_free(PlaybackController.new())
	var mode := _mode()
	_setup_video(mode, playback)
	_setup(mode)
	await _assert_hooks_answer(mode, playback)


func test_setup_before_setup_video_gives_the_same_hooks() -> void:
	var playback: PlaybackController = auto_free(PlaybackController.new())
	var mode := _mode()
	_setup(mode)
	_setup_video(mode, playback)
	await _assert_hooks_answer(mode, playback)
