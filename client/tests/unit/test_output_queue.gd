extends GdUnitTestSuite
## The Output mode (T-235 Part A, contracts 2 and 4): the queue makes its items in order, one at a time, and a Cancel leaves no partial
## file; a still is checked, sized against the video memory, waits for the view to settle, copies the active camera in render space and
## is written whole or not at all; the mode names its files and keeps its results folder. The render tests draw through the GPU; the
## headless display server holds no picture, so they are skipped there and run in a windowed gdUnit run.

const NEEDS_RENDERER := "needs a real renderer (a windowed gdUnit run)"
const GIB := 1024 * 1024 * 1024

var _paths: Array[String] = []
var _window_mode := -1
var _log: Array[String] = []


func before_test() -> void:
	_log.clear()


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	if _window_mode >= 0:
		get_window().mode = _window_mode as Window.Mode
		_window_mode = -1
	for path in _paths:
		for file in [path, RealtimeStill.part_path(path)]:
			if FileAccess.file_exists(file):
				DirAccess.remove_absolute(file)
	_paths.clear()


func _temp_png(name: String) -> String:
	var path := OS.get_user_data_dir().path_join("t235_%s_%d.png" % [name, Time.get_ticks_usec()])
	_paths.append(path)
	return path


## A runner that takes `frames` frames per item, writes the item's file through its `.part` file and logs when it starts and ends; a
## cancel makes it stop at its next frame with the `.part` file left behind, as a crash in the middle of a write would.
class SlowRunner:
	extends RefCounted
	var frames := 3
	var log: Array[String] = []
	var running := 0
	var most_at_once := 0
	var cancelled := false

	func run(spec: Dictionary) -> Dictionary:
		running += 1
		most_at_once = maxi(most_at_once, running)
		cancelled = false
		var path := String(spec["path"])
		log.append("start %s" % path.get_file())
		var part := FileAccess.open(RealtimeStill.part_path(path), FileAccess.WRITE)
		part.store_string("partial")
		part.close()
		for frame in frames:
			await Engine.get_main_loop().process_frame
			if cancelled:
				running -= 1
				log.append("cancelled %s" % path.get_file())
				return RealtimeStill.cancelled()
		var image := Image.create(4, 4, false, Image.FORMAT_RGB8)
		RealtimeStill.write_png(image, path)
		running -= 1
		log.append("end %s" % path.get_file())
		return {"ok": true, "path": path}

	func cancel() -> void:
		cancelled = true


func _queue(runner: SlowRunner) -> OutputQueue:
	var queue := OutputQueue.new()
	add_child(queue)
	auto_free(queue)
	queue.set_runner("still", Callable(runner, "run"), Callable(runner, "cancel"))
	queue.set_runner("panorama", Callable(runner, "run"), Callable(runner, "cancel"))
	return queue


func _until_idle(queue: OutputQueue) -> void:
	var deadline := Time.get_ticks_msec() + 10000
	while queue.is_running() and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame


func test_the_queue_makes_its_items_in_order_one_at_a_time() -> void:
	var runner := SlowRunner.new()
	var queue := _queue(runner)
	var progress: Array[Vector2i] = []
	queue.progress_changed.connect(func(done: int, total: int) -> void: progress.append(Vector2i(done, total)))
	var a := _temp_png("a")
	var b := _temp_png("b")
	var c := _temp_png("c")
	queue.add("still", {"path": a}, "Still")
	queue.add("panorama", {"path": b}, "360° panorama")
	queue.add("still", {"path": c}, "Still")
	assert_bool(queue.is_running()).is_true()
	assert_int(queue.waiting().size()).is_equal(2)
	await _until_idle(queue)
	assert_int(runner.most_at_once).is_equal(1)
	assert_array(runner.log).is_equal(["start %s" % a.get_file(), "end %s" % a.get_file(), "start %s" % b.get_file(),
		"end %s" % b.get_file(), "start %s" % c.get_file(), "end %s" % c.get_file()])
	assert_bool(progress.has(Vector2i(3, 3))).is_true()
	for path in [a, b, c]:
		assert_bool(FileAccess.file_exists(path)).is_true()
		assert_bool(FileAccess.file_exists(RealtimeStill.part_path(path))).is_false()


func test_an_item_added_while_the_queue_runs_waits_its_turn() -> void:
	var runner := SlowRunner.new()
	var queue := _queue(runner)
	var a := _temp_png("first")
	var b := _temp_png("second")
	queue.add("still", {"path": a})
	await get_tree().process_frame
	queue.add("still", {"path": b})
	await _until_idle(queue)
	assert_int(runner.most_at_once).is_equal(1)
	assert_str(runner.log[2]).is_equal("start %s" % b.get_file())


## Cancel stops the item being made and drops the ones waiting; neither the item's file nor its `.part` file is left.
func test_cancel_stops_the_current_item_drops_the_rest_and_leaves_no_partial_file() -> void:
	var runner := SlowRunner.new()
	runner.frames = 30
	var queue := _queue(runner)
	var finished: Array[Dictionary] = []
	queue.item_finished.connect(func(_index: int, _item: Dictionary, result: Dictionary) -> void: finished.append(result))
	var a := _temp_png("cancel_a")
	var b := _temp_png("cancel_b")
	queue.add("still", {"path": a})
	queue.add("still", {"path": b})
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(FileAccess.file_exists(RealtimeStill.part_path(a))).is_true()
	queue.cancel()
	await _until_idle(queue)
	assert_bool(queue.is_running()).is_false()
	assert_array(runner.log).is_equal(["start %s" % a.get_file(), "cancelled %s" % a.get_file()])
	assert_int(finished.size()).is_equal(1)
	assert_str(String(finished[0]["key"])).is_equal(RealtimeStill.CANCELLED_KEY)
	for path in [a, b]:
		assert_bool(FileAccess.file_exists(path)).is_false()
		assert_bool(FileAccess.file_exists(RealtimeStill.part_path(path))).is_false()


## An item that finishes as the cancel arrives counts as cancelled: its file goes too.
func test_an_item_that_finishes_as_the_cancel_arrives_leaves_no_file() -> void:
	var runner := SlowRunner.new()
	runner.frames = 1
	var queue := _queue(runner)
	var a := _temp_png("late")
	queue.add("still", {"path": a})
	queue.cancel()
	await _until_idle(queue)
	assert_bool(FileAccess.file_exists(a)).is_false()
	assert_bool(FileAccess.file_exists(RealtimeStill.part_path(a))).is_false()


func test_a_cancelled_item_keeps_a_file_that_was_there_before() -> void:
	var runner := SlowRunner.new()
	runner.frames = 30
	var queue := _queue(runner)
	var a := _temp_png("kept")
	RealtimeStill.write_png(Image.create(2, 2, false, Image.FORMAT_RGB8), a)
	queue.add("still", {"path": a})
	await get_tree().process_frame
	queue.cancel()
	await _until_idle(queue)
	assert_bool(FileAccess.file_exists(a)).is_true()
	assert_bool(FileAccess.file_exists(RealtimeStill.part_path(a))).is_false()


# --- file names and the results folder ---------------------------------------------------------------------------------------------

func test_an_output_is_named_project_variant_kind_and_time() -> void:
	var time := {"year": 2026, "month": 12, "day": 16, "hour": 9, "minute": 5, "second": 7}
	assert_str(OutputQueue.file_name("Kralupy line", "Variant B", "still", time)).is_equal("Kralupy_line_Variant_B_still_20261216-090507.png")
	assert_str(OutputQueue.file_name("", "", "panorama", time)).is_equal("project_variant_panorama_20261216-090507.png")
	assert_str(OutputQueue.file_name("a/b\\c:d", "Návrh 1", "still", time)).is_equal("a_b_c_d_Návrh_1_still_20261216-090507.png")


func test_a_second_output_in_the_same_second_takes_a_number() -> void:
	var folder := OS.get_user_data_dir()
	var time := {"year": 2026, "month": 12, "day": 16, "hour": 9, "minute": 5, "second": 7}
	var first := OutputQueue.free_path(folder, "t235", "base", "still", time)
	_paths.append(first)
	RealtimeStill.write_png(Image.create(2, 2, false, Image.FORMAT_RGB8), first)
	var second := OutputQueue.free_path(folder, "t235", "base", "still", time)
	_paths.append(second)
	assert_str(second.get_file()).is_equal("t235_base_still_20261216-090507-2.png")


func test_the_results_folder_is_kept_in_the_user_settings() -> void:
	var path := OS.get_user_data_dir().path_join("t235_settings_%d.cfg" % Time.get_ticks_usec())
	var settings := UserSettings.new(path)
	assert_str(settings.output_folder()).is_empty()
	settings.set_output_folder("relative/folder")
	assert_str(settings.output_folder()).is_empty()
	var folder := OS.get_user_data_dir().path_join("renders")
	settings.set_output_folder(folder)
	assert_bool(settings.save()).is_true()
	assert_str(UserSettings.new(path).output_folder()).is_equal(folder)
	DirAccess.remove_absolute(path)


# --- the still ----------------------------------------------------------------------------------------------------------------------

func test_a_still_spec_is_checked_and_past_7680_by_4320_or_16384_px_it_is_too_large() -> void:
	assert_str(String(RealtimeStill.check_spec({"height": 10, "path": "x.png"})["key"])).is_equal(RealtimeStill.BAD_SPEC_KEY)
	assert_str(String(RealtimeStill.check_spec({"width": 10, "height": 10, "path": "x.png", "supersample": 3})["key"])) \
			.is_equal(RealtimeStill.BAD_SPEC_KEY)
	assert_str(String(RealtimeStill.check_spec({"width": 10, "height": 10, "path": "x.png", "look": "sketch"})["key"])) \
			.is_equal(RealtimeStill.BAD_SPEC_KEY)
	assert_dict(RealtimeStill.check_spec({"width": 7680, "height": 4320, "path": "x.png"})).is_empty()
	assert_dict(RealtimeStill.check_spec({"width": 7680, "height": 4320, "path": "x.png", "supersample": 2})).is_empty()
	var refused := RealtimeStill.check_spec({"width": 7681, "height": 4320, "path": "x.png"})
	assert_str(String(refused["key"])).is_equal(RealtimeStill.TOO_LARGE_KEY)
	assert_str(String(refused["message"])).contains("too large")
	assert_vector(Vector2(RealtimeStill.render_size({"width": 1920, "height": 1080, "supersample": 2}))).is_equal(Vector2(3840, 2160))


## The video memory estimate follows the measured buffers: 7 680 × 4 320 with MSAA 4× fits the default budget, the same still
## supersampled (15 360 × 8 640) does not, and nothing past 16 384 px fits whatever the budget.
func test_a_still_is_sized_against_the_video_memory_budget() -> void:
	var budget := RealtimeStill.DEFAULT_BUDGET_BYTES
	assert_bool(RealtimeStill.fits(Vector2i(7680, 4320), 4, budget)).is_true()
	assert_bool(RealtimeStill.fits(Vector2i(15360, 8640), 0, budget)).is_false()
	assert_bool(RealtimeStill.fits(Vector2i(3840, 2160) * 2, 4, budget)).is_true()
	assert_bool(RealtimeStill.fits(Vector2i(16385, 16), 0, 100 * GIB)).is_false()
	assert_int(RealtimeStill.estimated_bytes(Vector2i(7680, 4320), 4)).is_between(3 * GIB, 4 * GIB)


func test_reduce_halves_a_supersampled_picture_to_rgb_without_mipmaps() -> void:
	var image := Image.create(8, 4, true, Image.FORMAT_RGBA8)
	image.fill(Color(0.2, 0.4, 0.6))
	var reduced := RealtimeStill.reduce(image, 4, 2)
	assert_vector(Vector2(reduced.get_size())).is_equal(Vector2(4, 2))
	assert_int(reduced.get_format()).is_equal(Image.FORMAT_RGB8)
	assert_bool(reduced.has_mipmaps()).is_false()
	assert_bool(reduced.get_pixel(1, 1).is_equal_approx(Color(0.2, 0.4, 0.6))).is_true()


## A settable source of the view's settling.
class Source:
	extends RefCounted
	var is_settled := true

	func settled() -> bool:
		return is_settled

	func settle_name() -> String:
		return "context"


## The offscreen render, replaced: it records the camera it got and paints a picture of the size asked.
class RenderSeam:
	extends RefCounted
	var cameras: Array[Transform3D] = []
	var overlays_bits: Array[bool] = []
	var overlays_shown: Array[bool] = []

	func render(size: Vector2i, camera: Camera3D) -> Image:
		cameras.append(camera.transform)
		overlays_bits.append((camera.cull_mask & ViewLook.OVERLAY_LAYER) != 0)
		overlays_shown.append(Session.view().overlays_shown())
		await Engine.get_main_loop().process_frame
		var image := Image.create(size.x, size.y, false, Image.FORMAT_RGBA8)
		image.fill(Color(0.1, 0.5, 0.9))
		return image


func _still(camera: Camera3D, settle: ViewSettle, seam: RenderSeam) -> RealtimeStill:
	var still := RealtimeStill.new()
	add_child(still)
	auto_free(still)
	still.setup(null, func() -> Camera3D: return camera, settle)
	still.use_render_seam(Callable(seam, "render"))
	return still


func _settle_over(source: Source) -> ViewSettle:
	var settle := ViewSettle.new()
	add_child(settle)
	auto_free(settle)
	settle.register(source)
	return settle


## With the render origin a few kilometres away, the still's camera is the active camera's pose in render space, without the editing
## overlays; a supersampled still renders at twice the size and is written at its own.
func test_a_still_copies_the_active_camera_in_render_space_and_writes_its_size() -> void:
	Origin.shift_to(-4100.0, 12.0, 2600.0)
	var camera := Camera3D.new()
	add_child(camera)
	auto_free(camera)
	camera.fov = 55.0
	camera.global_transform = Transform3D(Basis.from_euler(Vector3(-0.3, 1.1, 0.0)), Vector3(-25.0, 9.0, 31.0))
	var seam := RenderSeam.new()
	var still := _still(camera, _settle_over(Source.new()), seam)
	var path := _temp_png("still")
	var look_before := Session.view().look()
	var result: Dictionary = await still.capture({"width": 320, "height": 180, "supersample": 2, "path": path})
	assert_bool(bool(result["ok"])).append_failure_message(str(result)).is_true()
	assert_float(float(result["settle_s"])).is_greater_equal(0.0)
	assert_float(float(result["render_s"])).is_greater_equal(0.0)
	assert_int(seam.cameras.size()).is_equal(1)
	assert_bool(seam.cameras[0].is_equal_approx(camera.global_transform)).is_true()
	assert_bool(seam.overlays_bits[0]).is_equal(seam.overlays_shown[0])
	var image := Image.load_from_file(path)
	assert_vector(Vector2(image.get_size())).is_equal(Vector2(320, 180))
	assert_bool(FileAccess.file_exists(RealtimeStill.part_path(path))).is_false()
	assert_str(String(Session.view().look())).is_equal(String(look_before))


func test_a_still_of_a_view_that_does_not_settle_names_what_is_loading_and_writes_nothing() -> void:
	var source := Source.new()
	source.is_settled = false
	var seam := RenderSeam.new()
	var still := _still(null, _settle_over(source), seam)
	still.settle_timeout_s = 0.2
	var path := _temp_png("unsettled")
	var result: Dictionary = await still.capture({"width": 64, "height": 64, "path": path})
	assert_str(String(result["key"])).is_equal(ViewSettle.NOT_SETTLED_KEY)
	assert_str(String(result["message"])).contains("context")
	assert_int(seam.cameras.size()).is_equal(0)
	assert_bool(FileAccess.file_exists(path)).is_false()


func test_a_still_past_the_budget_is_refused_before_it_renders() -> void:
	var seam := RenderSeam.new()
	var still := _still(null, null, seam)
	still.budget_bytes = 1024
	var path := _temp_png("budget")
	var result: Dictionary = await still.capture({"width": 640, "height": 360, "path": path})
	assert_str(String(result["key"])).is_equal(RealtimeStill.TOO_LARGE_KEY)
	assert_int(seam.cameras.size()).is_equal(0)
	assert_bool(FileAccess.file_exists(path)).is_false()


# --- the Output mode ----------------------------------------------------------------------------------------------------------------

func _mode(settings: UserSettings) -> OutputMode:
	var host := Control.new()
	host.size = Vector2(1280, 720)
	add_child(host)
	auto_free(host)
	var mode := OutputMode.new()
	host.add_child(mode)
	mode.setup(null, func() -> Camera3D: return null, null, settings, host)
	mode.set_clock(func() -> Dictionary: return {"year": 2026, "month": 12, "day": 16, "hour": 10, "minute": 0, "second": 0})
	return mode


func test_the_mode_lists_the_still_and_the_panorama_with_their_settings_and_render_buttons() -> void:
	var mode := _mode(UserSettings.new(""))
	mode.set_open(true)
	await get_tree().process_frame
	for name: String in ["StillSize", "Supersample", "StillLook", "RenderStill", "PanoramaWidth", "PanoramaLook", "RenderPanorama",
			"ChooseFolder", "Cancel"]:
		assert_object(mode.find_child(name, true, false)).append_failure_message(name).is_not_null()
	assert_dict(mode.still_spec()).is_equal({"width": 3840, "height": 2160, "supersample": 1, "look": "presentation"})
	assert_dict(mode.panorama_spec()).is_equal({"width": 4096, "look": "presentation"})
	(mode.find_child("Supersample", true, false) as CheckBox).button_pressed = true
	assert_int(int(mode.still_spec()["supersample"])).is_equal(2)
	assert_bool(mode.get_global_rect().end.x <= 1280.0).is_true()


## Without a results folder a Render asks for one first and adds nothing; with one, it adds the item named for the project, the variant,
## the kind and the time, in that folder.
func test_render_asks_for_a_folder_first_then_queues_the_item_in_it() -> void:
	var settings := UserSettings.new("")
	var mode := _mode(settings)
	var runner := SlowRunner.new()
	mode.queue().set_runner("still", Callable(runner, "run"), Callable(runner, "cancel"))
	assert_str(mode.render(OutputMode.KIND_STILL)).is_empty()
	assert_bool(mode.queue().is_running()).is_false()
	var dialog := mode.get_parent().find_child("OutputFolderDialog", true, false) as FileDialog
	assert_object(dialog).is_not_null()
	dialog.hide()
	var folder := OS.get_user_data_dir()
	mode.set_folder(folder)
	var path := mode.render(OutputMode.KIND_STILL)
	_paths.append(path)
	assert_str(path.get_base_dir()).is_equal(folder)
	assert_str(path.get_file()).ends_with("_still_20261216-100000.png")
	assert_bool(mode.queue().is_running()).is_true()
	await _until_idle(mode.queue())
	assert_bool(FileAccess.file_exists(path)).is_true()


## T-235 B, contract 9: the panel goes to the top right when it is free, and beside or under a rectangle over the view otherwise (the
## Measure panel opened first), never over it and always inside the view.
func test_the_panel_keeps_clear_of_the_rectangles_over_the_view_and_stays_inside_it() -> void:
	var bounds := Vector2(1000.0, 760.0)
	var box := Vector2(300.0, 520.0)
	assert_vector(OutputMode.free_corner(bounds, box, [])).is_equal(Vector2(bounds.x - box.x - OutputMode.MARGIN_PX, OutputMode.MARGIN_PX))
	for rects: Array in [
		[Rect2(660.0, 12.0, 328.0, 400.0)],
		[Rect2(12.0, 12.0, 328.0, 400.0), Rect2(600.0, 0.0, 400.0, 60.0)],
		[Rect2(400.0, 100.0, 200.0, 200.0)],
	]:
		var blocked: Array[Rect2] = []
		for rect: Rect2 in rects:
			blocked.append(rect)
		var at := OutputMode.free_corner(bounds, box, blocked)
		var rect := Rect2(at, box)
		assert_bool(Rect2(Vector2.ZERO, bounds).encloses(rect)).append_failure_message("%s in %s" % [rect, blocked]).is_true()
		for other in blocked:
			assert_bool(rect.intersects(other)).append_failure_message("%s over %s" % [rect, other]).is_false()


## T-235 B: a video is queued into its path's own folder in the results folder (the same for each render, so a render resumes), with no
## file path the queue would remove; without a chosen path nothing is queued.
func test_a_video_render_queues_the_paths_folder() -> void:
	var settings := UserSettings.new("")
	var mode := _mode(settings)
	var folder := OS.get_user_data_dir()
	mode.set_folder(folder)
	var specs: Array[Dictionary] = []
	mode.queue().set_runner(OutputMode.KIND_VIDEO, func(spec: Dictionary) -> Dictionary:
		specs.append(spec)
		return {"ok": true, "path": spec["folder"]}, Callable())
	assert_str(mode.render(OutputMode.KIND_VIDEO)).is_empty()
	var spec := {"path_id": "p-1", "fps": 25, "width": 1280, "height": 720, "look": "engineering"}
	var queued := mode.render(OutputMode.KIND_VIDEO, spec)
	await _until_idle(mode.queue())
	assert_str(queued.get_base_dir()).is_equal(folder)
	assert_str(queued.get_file()).ends_with("_video_p-1")
	assert_int(specs.size()).is_equal(1)
	assert_bool(specs[0].has("path")).is_false()
	assert_str(String(specs[0]["folder"])).is_equal(queued)
	assert_str(OutputMode.video_folder_name("Line 9", "Base", "Over the bridge")).is_equal("Line_9_Base_video_Over_the_bridge")


# --- through the GPU (windowed) -----------------------------------------------------------------------------------------------------
## gdUnit's command-line runner minimizes its window, and a minimized window draws nothing: a render test shows it for its run.
func _show_window() -> void:
	_window_mode = get_window().mode
	get_window().mode = Window.MODE_WINDOWED
	await get_tree().process_frame



## A scene of a thin dark mast before a light background, seen by a camera, in a world of its own.
func _mast_world() -> Dictionary:
	var world := SubViewport.new()
	world.world_3d = World3D.new()
	world.size = Vector2i(320, 180)
	world.render_target_update_mode = SubViewport.UPDATE_DISABLED
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	environment.environment.background_mode = Environment.BG_COLOR
	environment.environment.background_color = Color(0.85, 0.85, 0.85)
	environment.environment.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	world.add_child(environment)
	var mast := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = Vector3(0.12, 12.0, 0.12)
	mast.mesh = mesh
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = Color(0.1, 0.1, 0.1)
	mast.material_override = material
	mast.rotation_degrees = Vector3(0.0, 0.0, 7.0)  # slightly leaning, so its edges cross the pixel grid
	world.add_child(mast)
	var camera := Camera3D.new()
	camera.position = Vector3(0.0, 0.0, 25.0)
	world.add_child(camera)
	add_child(world)
	auto_free(world)
	return {"world": world, "camera": camera}


## The edge energy across the mast: the sum of squared differences of neighbouring pixels in each row, over the middle rows.
static func _edge_energy(image: Image) -> float:
	var energy := 0.0
	for y in range(image.get_height() / 4, image.get_height() * 3 / 4):
		for x in image.get_width() - 1:
			var a := image.get_pixel(x, y)
			var b := image.get_pixel(x + 1, y)
			energy += (a.r - b.r) * (a.r - b.r) + (a.g - b.g) * (a.g - b.g) + (a.b - b.b) * (a.b - b.b)
	return energy


func test_a_rendered_still_has_its_size_and_a_supersampled_one_has_softer_edges(do_skip := DisplayServer.get_name() == "headless",
		skip_reason := NEEDS_RENDERER) -> void:
	await _show_window()
	var scene := _mast_world()
	var still := RealtimeStill.new()
	add_child(still)
	auto_free(still)
	still.setup(scene["world"], func() -> Camera3D: return scene["camera"], null)
	var energies := []
	for factor in [1, 2]:
		var path := _temp_png("mast_%d" % factor)
		var result: Dictionary = await still.capture({"width": 1920, "height": 1080, "supersample": factor, "path": path})
		assert_bool(bool(result["ok"])).append_failure_message(str(result)).is_true()
		var image := Image.load_from_file(path)
		assert_vector(Vector2(image.get_size())).is_equal(Vector2(1920, 1080))
		energies.append(_edge_energy(image))
	print("T-235 mast edge energy: plain %.4f, supersampled %.4f" % energies)
	assert_float(energies[1]).is_less(energies[0])
