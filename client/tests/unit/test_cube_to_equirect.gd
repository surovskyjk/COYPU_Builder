extends GdUnitTestSuite
## The 360° panorama (T-235 Part A, contract 3): the mapping of [CubeToEquirect] round-trips seeded directions within 1e-6 rad, its faces
## are where a Godot camera sees them, and the CPU reference turns a colour cube and a smooth sky into a panorama without a seam.
## [Panorama360] places its six cameras at the active camera's render position, level and facing its heading, and writes the file
## through its seams. The render tests draw a colour cube and a smooth sky through the GPU and the shader; the headless display server
## holds no picture, so they are skipped there and run in a windowed gdUnit run.

const NEEDS_RENDERER := "needs a real renderer (a windowed gdUnit run)"
const ROUND_TRIP_RAD := 1e-6
const SEEDED_DIRECTIONS := 1000
## The six colours of the colour cube, by face index.
const CUBE_COLOURS: Array[Color] = [Color(1, 0, 0), Color(0, 1, 1), Color(0, 1, 0), Color(1, 0, 1), Color(0, 0, 1), Color(1, 1, 0)]
const SEAM_MAX := 2.0 / 255.0

var _paths: Array[String] = []
var _window_mode := -1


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


func _seeded_directions() -> Array[Vector3]:
	var rng := RandomNumberGenerator.new()
	rng.seed = 235
	var out: Array[Vector3] = []
	while out.size() < SEEDED_DIRECTIONS:
		var d := Vector3(rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0), rng.randf_range(-1.0, 1.0))
		if d.length() > 0.05 and d.length() <= 1.0:
			out.append(d.normalized())
	return out


# --- the mapping ------------------------------------------------------------------------------------------------------------------

func test_1000_seeded_directions_round_trip_through_the_panorama_within_1e_6_rad() -> void:
	var worst := 0.0
	for d in _seeded_directions():
		var uv := CubeToEquirect.uv_of(d)
		assert_bool(uv.x >= 0.0 and uv.x <= 1.0 and uv.y >= 0.0 and uv.y <= 1.0).is_true()
		worst = maxf(worst, CubeToEquirect.angle_between(d, CubeToEquirect.direction_of(uv.x, uv.y)))
	assert_float(worst).is_less_equal(ROUND_TRIP_RAD)


func test_1000_seeded_directions_round_trip_through_their_face_within_1e_6_rad() -> void:
	var worst := 0.0
	for d in _seeded_directions():
		var hit := CubeToEquirect.face_of(d)
		var uv: Vector2 = hit["uv"]
		assert_bool(uv.x >= -1e-9 and uv.x <= 1.0 + 1e-9 and uv.y >= -1e-9 and uv.y <= 1.0 + 1e-9).is_true()
		worst = maxf(worst, CubeToEquirect.angle_between(d, CubeToEquirect.face_direction(int(hit["face"]), uv)))
	assert_float(worst).is_less_equal(ROUND_TRIP_RAD)


func test_the_centre_column_faces_the_heading_and_longitude_grows_to_the_right() -> void:
	var cases := {
		Vector2(0.5, 0.5): Vector3(0, 0, -1), Vector2(0.75, 0.5): Vector3(1, 0, 0), Vector2(0.25, 0.5): Vector3(-1, 0, 0),
		Vector2(0.0, 0.5): Vector3(0, 0, 1), Vector2(0.5, 0.0): Vector3(0, 1, 0), Vector2(0.5, 1.0): Vector3(0, -1, 0),
	}
	for uv: Vector2 in cases:
		var expected: Vector3 = cases[uv]
		assert_float(CubeToEquirect.angle_between(CubeToEquirect.direction_of(uv.x, uv.y), expected)).append_failure_message(str(uv)) \
				.is_less_equal(1e-9)


## The faces are where a camera looking along each axis sees them: +X to the right of the heading, its left half toward the heading. A
## swap of the ±X faces fails here.
func test_each_axis_and_a_point_beside_it_fall_on_the_right_face_and_side() -> void:
	var cases := [
		[Vector3(1, 0, 0), CubeToEquirect.FACE_PX, Vector2(0.5, 0.5)],
		[Vector3(-1, 0, 0), CubeToEquirect.FACE_NX, Vector2(0.5, 0.5)],
		[Vector3(0, 1, 0), CubeToEquirect.FACE_PY, Vector2(0.5, 0.5)],
		[Vector3(0, -1, 0), CubeToEquirect.FACE_NY, Vector2(0.5, 0.5)],
		[Vector3(0, 0, 1), CubeToEquirect.FACE_PZ, Vector2(0.5, 0.5)],
		[Vector3(0, 0, -1), CubeToEquirect.FACE_NZ, Vector2(0.5, 0.5)],
		[Vector3(1, 0, -0.5), CubeToEquirect.FACE_PX, Vector2(0.25, 0.5)],
		[Vector3(-1, 0, -0.5), CubeToEquirect.FACE_NX, Vector2(0.75, 0.5)],
		[Vector3(1, 0.5, 0), CubeToEquirect.FACE_PX, Vector2(0.5, 0.25)],
		[Vector3(0, 0, -1).lerp(Vector3(1, 0, 0), 0.25), CubeToEquirect.FACE_NZ, Vector2(2.0 / 3.0, 0.5)],
		[Vector3(0.3, 1, -0.6), CubeToEquirect.FACE_PY, Vector2(0.65, 0.8)],
	]
	for case: Array in cases:
		var hit := CubeToEquirect.face_of(case[0])
		assert_int(int(hit["face"])).append_failure_message(str(case[0])).is_equal(int(case[1]))
		assert_vector(hit["uv"]).append_failure_message(str(case[0])).is_equal_approx(case[2], Vector2(1e-9, 1e-9))


## A face's right, up and forward axes are a camera's: the camera of [method Panorama360.face_transform] looks along the face's forward
## axis with its up axis at the top of its picture and its right axis to the right.
func test_the_face_cameras_look_along_the_faces_axes() -> void:
	for face in CubeToEquirect.FACE_COUNT:
		var pose := Panorama360.face_transform(face, Vector3.ZERO, Basis())
		assert_vector(-pose.basis.z).is_equal_approx(CubeToEquirect.FACE_FORWARD[face], Vector3.ONE * 1e-6)
		assert_vector(pose.basis.y).is_equal_approx(CubeToEquirect.FACE_UP[face], Vector3.ONE * 1e-6)
		assert_vector(pose.basis.x).is_equal_approx(CubeToEquirect.face_right(face), Vector3.ONE * 1e-6)


func test_the_panorama_is_level_and_faces_the_cameras_heading() -> void:
	var camera_basis := Basis.from_euler(Vector3(deg_to_rad(-30.0), deg_to_rad(40.0), deg_to_rad(5.0)))
	var heading := Panorama360.heading_basis(camera_basis)
	assert_vector(heading.y).is_equal_approx(Vector3.UP, Vector3.ONE * 1e-6)
	var forward := -camera_basis.z
	forward.y = 0.0
	assert_vector(-heading.z).is_equal_approx(forward.normalized(), Vector3.ONE * 1e-6)
	assert_float(heading.determinant()).is_equal_approx(1.0, 1e-6)
	# Straight down: the heading is the camera's up axis, levelled.
	var down := Basis.looking_at(Vector3.DOWN, Vector3.FORWARD)
	assert_vector(-Panorama360.heading_basis(down).z).is_equal_approx(Vector3.FORWARD, Vector3.ONE * 1e-6)


func test_the_face_cameras_sit_at_the_given_render_position_in_the_heading_frame() -> void:
	var heading := Basis(Vector3.UP, deg_to_rad(30.0))
	var pose := Panorama360.face_transform(CubeToEquirect.FACE_NZ, Vector3(12.0, 3.0, -7.0), heading)
	assert_vector(pose.origin).is_equal(Vector3(12.0, 3.0, -7.0))
	assert_vector(-pose.basis.z).is_equal_approx(heading * Vector3(0, 0, -1), Vector3.ONE * 1e-6)


# --- the CPU reference ------------------------------------------------------------------------------------------------------------

func _solid(size: int, colour: Color) -> Image:
	var image := Image.create(size, size, false, Image.FORMAT_RGBA8)
	image.fill(colour)
	return image


## The faces of a sky whose colour is a smooth function of the view direction, each pixel at its own direction.
static func _gradient_faces(size: int) -> Array[Image]:
	var faces: Array[Image] = []
	for face in CubeToEquirect.FACE_COUNT:
		var image := Image.create(size, size, false, Image.FORMAT_RGBA8)
		for y in size:
			for x in size:
				image.set_pixel(x, y, _sky(CubeToEquirect.face_direction(face, Vector2((x + 0.5) / size, (y + 0.5) / size))))
		faces.append(image)
	return faces


static func _sky(d: Vector3) -> Color:
	return Color(0.5 + 0.4 * d.x, 0.5 + 0.4 * d.y, 0.5 + 0.4 * d.z)


## The largest channel difference between neighbouring pixels (right, wrapping, and below) on different faces, and on the same face. A
## smooth sky changes from pixel to pixel too; its seam is the step across a face border beyond the largest step inside a face.
static func seam_differences(image: Image) -> Vector2:
	var width := image.get_width()
	var height := image.get_height()
	var faces := PackedInt32Array()
	faces.resize(width * height)
	for y in height:
		for x in width:
			faces[y * width + x] = int(CubeToEquirect.face_of(CubeToEquirect.direction_of((x + 0.5) / width, (y + 0.5) / height))["face"])
	var across := 0.0
	var inside := 0.0
	for y in height:
		for x in width:
			var here := image.get_pixel(x, y)
			for step: Vector2i in [Vector2i(1, 0), Vector2i(0, 1)]:
				var nx := (x + step.x) % width
				var ny := y + step.y
				if ny >= height:
					continue
				var there := image.get_pixel(nx, ny)
				var diff := maxf(absf(here.r - there.r), maxf(absf(here.g - there.g), absf(here.b - there.b)))
				if faces[y * width + x] != faces[ny * width + nx]:
					across = maxf(across, diff)
				else:
					inside = maxf(inside, diff)
	return Vector2(across, inside)


## The 26 directions of the colour cube's check: the axes, edges and corners of the cube, weighted (1, 0.8, 0.6) so none is a tie.
static func cube_directions() -> Array[Vector3]:
	var out: Array[Vector3] = []
	for a in [-1, 0, 1]:
		for b in [-1, 0, 1]:
			for c in [-1, 0, 1]:
				if a != 0 or b != 0 or c != 0:
					out.append(Vector3(a * 1.0, b * 0.8, c * 0.6))
	return out


## The colour of `image` at the panorama point of `direction`.
static func pixel_at(image: Image, direction: Vector3) -> Color:
	var uv := CubeToEquirect.uv_of(direction)
	return image.get_pixel(clampi(int(uv.x * image.get_width()), 0, image.get_width() - 1),
			clampi(int(uv.y * image.get_height()), 0, image.get_height() - 1))


static func cube_misses(image: Image, tolerance: float) -> Array[String]:
	var misses: Array[String] = []
	for d in cube_directions():
		var expected := CUBE_COLOURS[int(CubeToEquirect.face_of(d)["face"])]
		var got := pixel_at(image, d)
		if absf(got.r - expected.r) > tolerance or absf(got.g - expected.g) > tolerance or absf(got.b - expected.b) > tolerance:
			misses.append("%s: %s, not %s" % [d, got.to_html(false), expected.to_html(false)])
	return misses


func test_the_reference_puts_each_colour_of_the_cube_at_its_26_directions() -> void:
	var faces: Array[Image] = []
	for colour in CUBE_COLOURS:
		faces.append(_solid(32, colour))
	var image := CubeToEquirect.equirect_of(faces, 256)
	assert_vector(Vector2(image.get_size())).is_equal(Vector2(256, 128))
	assert_array(cube_misses(image, 0.02)).is_empty()


func test_the_reference_panorama_of_a_smooth_sky_has_no_seam_of_more_than_2_of_255() -> void:
	var image := CubeToEquirect.equirect_of(_gradient_faces(64), 256)
	var measured := seam_differences(image)
	print("T-235 CPU seam: across faces %.5f, inside a face %.5f (limit %.5f over)" % [measured.x, measured.y, SEAM_MAX])
	assert_float(measured.x - measured.y).is_less_equal(SEAM_MAX)
	# A face drawn upside down is a seam.
	var faces := _gradient_faces(64)
	faces[CubeToEquirect.FACE_PX].flip_y()
	var broken := seam_differences(CubeToEquirect.equirect_of(faces, 256))
	assert_float(broken.x - broken.y).is_greater(SEAM_MAX)


# --- Panorama360 through its seams --------------------------------------------------------------------------------------------------

class SeamRecorder:
	extends RefCounted
	var poses: Array[Transform3D] = []

	## A face is a solid image of its face's colour: the faces come in the order of their index.
	func face(size: Vector2i, camera: Camera3D) -> Image:
		var index := poses.size()
		poses.append(camera.transform)
		var image := Image.create(size.x, size.y, false, Image.FORMAT_RGBA8)
		image.fill(CUBE_COLOURS[index])
		await Engine.get_main_loop().process_frame
		return image

	func to_image(faces: Array[Image], width: int) -> Image:
		await Engine.get_main_loop().process_frame
		return CubeToEquirect.equirect_of(faces, width)


func _panorama(recorder: SeamRecorder, camera: Camera3D) -> Panorama360:
	var panorama := Panorama360.new()
	add_child(panorama)
	auto_free(panorama)
	panorama.setup(null, func() -> Camera3D: return camera, null)
	panorama.use_seams(Callable(recorder, "face"), Callable(recorder, "to_image"))
	return panorama


func _temp_png(name: String) -> String:
	var path := OS.get_user_data_dir().path_join("t235_%s_%d.png" % [name, Time.get_ticks_usec()])
	_paths.append(path)
	return path


## With the render origin a few kilometres away, the six cameras sit at the active camera's render position (never a base-relative one),
## level, in the order of the faces, and the file is written with the panorama's size.
func test_a_panorama_places_its_cameras_at_the_render_position_and_writes_its_file() -> void:
	Origin.shift_to(3200.0, 40.0, -2700.0)
	var camera := Camera3D.new()
	add_child(camera)
	auto_free(camera)
	camera.global_transform = Transform3D(Basis.from_euler(Vector3(deg_to_rad(-20.0), deg_to_rad(70.0), 0.0)), Vector3(15.0, 8.0, -4.0))
	var recorder := SeamRecorder.new()
	var panorama := _panorama(recorder, camera)
	var path := _temp_png("panorama")
	var result: Dictionary = await panorama.capture({"width": 256, "path": path, "look": "engineering"})
	assert_bool(bool(result["ok"])).append_failure_message(str(result)).is_true()
	assert_int(int(result["width"])).is_equal(256)
	assert_int(int(result["height"])).is_equal(128)
	assert_int(recorder.poses.size()).is_equal(6)
	var heading := Panorama360.heading_basis(camera.global_transform.basis)
	for face in CubeToEquirect.FACE_COUNT:
		assert_vector(recorder.poses[face].origin).is_equal_approx(Vector3(15.0, 8.0, -4.0), Vector3.ONE * 1e-4)
		assert_vector(-recorder.poses[face].basis.z).is_equal_approx(heading * CubeToEquirect.FACE_FORWARD[face], Vector3.ONE * 1e-5)
	var image := Image.load_from_file(path)
	assert_vector(Vector2(image.get_size())).is_equal(Vector2(256, 128))
	# The heading (the centre column) is the -Z face's colour, whatever way the camera looked.
	var centre := image.get_pixel(128, 64)
	assert_bool(centre.is_equal_approx(CUBE_COLOURS[CubeToEquirect.FACE_NZ])).append_failure_message(centre.to_html(false)).is_true()
	assert_bool(FileAccess.file_exists(RealtimeStill.part_path(path))).is_false()


func test_a_panorama_spec_is_checked_and_one_past_the_budget_is_refused_before_rendering() -> void:
	var recorder := SeamRecorder.new()
	var panorama := _panorama(recorder, null)
	assert_str(String(Panorama360.check_spec({"path": "x.png"})["key"])).is_equal(RealtimeStill.BAD_SPEC_KEY)
	assert_str(String(Panorama360.check_spec({"width": 32, "path": "x.png"})["key"])).is_equal(RealtimeStill.BAD_SPEC_KEY)
	assert_str(String(Panorama360.check_spec({"width": 256, "path": "x.png", "look": "sketch"})["key"])).is_equal(RealtimeStill.BAD_SPEC_KEY)
	assert_str(String(Panorama360.check_spec({"width": 32768, "path": "x.png"})["key"])).is_equal(RealtimeStill.TOO_LARGE_KEY)
	assert_dict(Panorama360.check_spec({"width": 8192, "path": "x.png"})).is_empty()
	panorama.budget_bytes = 1024
	var path := _temp_png("refused")
	var result: Dictionary = await panorama.capture({"width": 256, "path": path})
	assert_str(String(result["key"])).is_equal(RealtimeStill.TOO_LARGE_KEY)
	assert_int(recorder.poses.size()).is_equal(0)
	assert_bool(FileAccess.file_exists(path)).is_false()


func test_a_cancelled_panorama_leaves_no_file() -> void:
	var recorder := SeamRecorder.new()
	var panorama := _panorama(recorder, null)
	var path := _temp_png("cancelled")
	var cancel_soon := func() -> void:
		await get_tree().process_frame
		panorama.cancel()
	cancel_soon.call()
	var result: Dictionary = await panorama.capture({"width": 256, "path": path})
	assert_str(String(result["key"])).is_equal(RealtimeStill.CANCELLED_KEY)
	assert_int(recorder.poses.size()).is_less(6)
	assert_bool(FileAccess.file_exists(path)).is_false()
	assert_bool(FileAccess.file_exists(RealtimeStill.part_path(path))).is_false()


# --- through the GPU (windowed) -----------------------------------------------------------------------------------------------------
## gdUnit's command-line runner minimizes its window, and a minimized window draws nothing: a render test shows it for its run.
func _show_window() -> void:
	_window_mode = get_window().mode
	get_window().mode = Window.MODE_WINDOWED
	await get_tree().process_frame



## A world of its own: black background, unlit, and the six quads of the colour cube round the origin.
func _cube_world() -> SubViewport:
	var world := SubViewport.new()
	world.world_3d = World3D.new()
	world.render_target_update_mode = SubViewport.UPDATE_DISABLED
	world.size = Vector2i(64, 64)
	var environment := WorldEnvironment.new()
	environment.name = "Environment"
	environment.environment = Environment.new()
	environment.environment.background_mode = Environment.BG_COLOR
	environment.environment.background_color = Color.BLACK
	environment.environment.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	world.add_child(environment)
	var quads := Node3D.new()
	quads.name = "Quads"
	world.add_child(quads)
	for face in CubeToEquirect.FACE_COUNT:
		var quad := MeshInstance3D.new()
		var mesh := QuadMesh.new()
		mesh.size = Vector2(4.0, 4.0)
		quad.mesh = mesh
		var material := StandardMaterial3D.new()
		material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		material.cull_mode = BaseMaterial3D.CULL_DISABLED
		material.albedo_color = CUBE_COLOURS[face]
		quad.material_override = material
		var forward := CubeToEquirect.FACE_FORWARD[face]
		quad.transform = Transform3D(Basis.looking_at(-forward, CubeToEquirect.FACE_UP[face]), forward)
		quads.add_child(quad)
	add_child(world)
	auto_free(world)
	return world


func test_the_gpu_panorama_of_a_colour_cube_shows_each_colour_at_its_26_directions(do_skip := DisplayServer.get_name() == "headless",
		skip_reason := NEEDS_RENDERER) -> void:
	await _show_window()
	var world := _cube_world()
	var panorama := Panorama360.new()
	add_child(panorama)
	auto_free(panorama)
	var faces: Array[Image] = await panorama.render_faces(world, null, Vector3.ZERO, Basis(), 128)
	assert_int(faces.size()).is_equal(6)
	var image: Image = await panorama.to_equirect(faces, 512)
	assert_vector(Vector2(image.get_size())).is_equal(Vector2(512, 256))
	assert_array(cube_misses(image, 0.1)).is_empty()


func test_the_gpu_panorama_of_a_smooth_sky_has_no_seam_of_more_than_2_of_255(do_skip := DisplayServer.get_name() == "headless",
		skip_reason := NEEDS_RENDERER) -> void:
	await _show_window()
	var world := _cube_world()
	(world.get_node("Quads") as Node3D).visible = false
	var shader := Shader.new()
	shader.code = "shader_type sky;\nvoid sky() {\n\tCOLOR = vec3(0.5) + 0.4 * EYEDIR;\n}\n"
	var material := ShaderMaterial.new()
	material.shader = shader
	var sky := Sky.new()
	sky.sky_material = material
	var environment := (world.get_node("Environment") as WorldEnvironment).environment
	environment.background_mode = Environment.BG_SKY
	environment.sky = sky
	var panorama := Panorama360.new()
	add_child(panorama)
	auto_free(panorama)
	var faces: Array[Image] = await panorama.render_faces(world, null, Vector3.ZERO, Basis(), 128)
	var image: Image = await panorama.to_equirect(faces, 512)
	var measured := seam_differences(image)
	print("T-235 GPU seam: across faces %.5f, inside a face %.5f (limit %.5f over)" % [measured.x, measured.y, SEAM_MAX])
	assert_float(measured.x - measured.y).is_less_equal(SEAM_MAX)


## The shader turns faces into the same picture as the CPU reference, within a step of rounding.
func test_the_shader_matches_the_reference_on_a_smooth_sky(do_skip := DisplayServer.get_name() == "headless", skip_reason := NEEDS_RENDERER) -> void:
	await _show_window()
	var faces := _gradient_faces(64)
	var panorama := Panorama360.new()
	add_child(panorama)
	auto_free(panorama)
	var gpu: Image = await panorama.to_equirect(faces, 256)
	var cpu := CubeToEquirect.equirect_of(faces, 256)
	var worst := 0.0
	for y in cpu.get_height():
		for x in cpu.get_width():
			var a := gpu.get_pixel(x, y)
			var b := cpu.get_pixel(x, y)
			worst = maxf(worst, maxf(absf(a.r - b.r), maxf(absf(a.g - b.g), absf(a.b - b.b))))
	print("T-235 shader against the reference: %.5f" % worst)
	assert_float(worst).is_less_equal(3.0 / 255.0)
