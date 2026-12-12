extends GdUnitTestSuite
## The base map's lines and labels, rendered (T-183, rounds 3 to 5): a grid of ROADS lines and one label over ground drawn by the real
## terrain material (`TerrainMaterial`), seen from an orbit camera 300 m up and looking down at 35 degrees, read back from the viewport.
## Every test runs twice: with MSAA off (the alpha-hash flavour of the see-through shaders) and with MSAA 4x (alpha-to-coverage), set
## through `main.gd`'s `sync_coverage` exactly as the app and the capture driver set it. Under MSAA the terrain is a transparent surface
## drawn in render-priority and distance order, which is why the base map takes a later priority (round 5). The tests need a real renderer:
## the headless display server holds no picture, so they are skipped there and run in a windowed gdUnit run (`GdUnitCmdTool.gd` without
## `--headless`).

const _MAIN := preload("res://scene/main.gd")

const VIEW := Vector2i(640, 360)
## Frames to let the viewport draw before its picture is read (the probe showed one frame is enough; a margin is kept).
const RENDER_FRAMES := 5
const CAMERA_HEIGHT_M := 300.0
const PITCH_DEG := 35.0
## Half of the vertical field: the horizon is 35 degrees above the view's centre, so at 5 % from the top the half field is 38.9 degrees.
const HALF_FIELD_DEG := 38.9
const GRID_HALF_M := 20000.0
const GRID_SPACING_M := 80.0
const HORIZON_STRIP_FRACTION := 0.05
const ROW_RED_LIMIT := 0.3
## The lower half's red pixels must reach a floor per flavour. Measured on a correct render of this grid (north-south lines, 80 m apart,
## the shader and priorities as shipped, over the terrain material): 2612 with MSAA off, 1554 with MSAA 4x (its edge pixels blend away from
## pure red). Each floor is 80 % of its count. Without the render priority the MSAA 4x render has 0 red pixels in the lower half.
const LOWER_HALF_RED_MIN_HASH := 2090
const LOWER_HALF_RED_MIN_COVERAGE := 1240
## The bottom rows lie within 90 m of the camera, where 80 m lines cross every row: a missing row means a gap in a line.
const NEAR_ROWS_FRACTION := 0.1
const RED_TOLERANCE := 0.35
const ROADS_RED := Color(1.0, 0.0, 0.0, 1.0)
const GROUND_COLOUR := Color(0.35, 0.5, 0.3, 1.0)
const SKY_COLOUR := Color(0.1, 0.1, 0.12, 1.0)
const NEEDS_RENDERER := "reads the viewport picture: needs a renderer, so it runs in a windowed gdUnit run"
const OCCLUDER_COLOUR := Color(0.6, 0.6, 0.6, 1.0)
const GROUND_TILE_M := 2000.0
const GROUND_TILES_HALF := 2
## The two anti-aliasing modes each test runs under: the alpha-hash flavour, and alpha-to-coverage (MSAA 4x).
const MSAA_CASES := [Viewport.MSAA_DISABLED, Viewport.MSAA_4X]
## The label of the halo test: its height, the camera's place, and the box round its screen position it is counted in.
const LABEL_HEIGHT_M := 4.0
const LABEL_CAMERA := Vector3(0.0, 20.0, 30.0)
## The line and label tiles are centred this far from the camera, so the terrain tiles near it are sorted after them, as in the app.
const LABEL_TILE_DISTANCE_M := 20000.0
const HALO_BOX_PX := Vector2(90.0, 40.0)
## White pixels round the label's text. Measured on a correct render over the terrain: 693 with MSAA off and with MSAA 4x. The floor is 60 %
## of that. Without the render priority the MSAA 4x render has none.
const HALO_WHITE_MIN := 416
const WHITE_LIMIT := 0.8


## The grid's page: north-south lines only, every 80 m across the half-width, on layer 0 (ROADS), as one tile at the origin, each line
## running from the camera out to 2 * half. The tile's box is centred half that far away, as a long line tile is in the app, which is
## what sorts it before the terrain tiles near the camera (round 5). East-west
## lines are left out on purpose: a constant-depth line is one full-width row, which no render can keep under the row limit.
static func _grid_page(half: float, spacing: float) -> Array:
	var vertices := PackedVector3Array()
	var count := int(round(2.0 * half / spacing)) + 1
	for index in range(count):
		var t := -half + index * spacing
		vertices.append(Vector3(t, 0.0, 0.0))
		vertices.append(Vector3(t, 0.0, -2.0 * half))
	var rgba := PackedByteArray()
	var segments := PackedInt32Array()
	for index in range(vertices.size()):
		rgba.append_array(PackedByteArray([255, 0, 0, 255]))
		segments.append(index)
	var segment_count := vertices.size() / 2
	# One u16 layer per segment (two bytes each), all on layer 0.
	var layer_segments := PackedByteArray()
	layer_segments.resize(2 * segment_count)
	var tile := {
		"tx": 0, "ty": 0, "origin": [0.0, 0.0, 0.0],
		"vertex_start": 0, "vertex_count": vertices.size(),
		"segment_start": 0, "segment_count": segment_count,
		"point_start": 0, "point_count": 0, "text_start": 0, "text_count": 0, "texts": [],
	}
	var result := {
		"source_id": "render", "height_mode": "file",
		"layers": [{"name": "ROADS", "colour": [255, 0, 0], "count": segment_count, "hidden": false}],
		"tiles": [tile], "warnings": [], "total_tiles": 1, "next_offset": null,
	}
	var blobs := {
		"line_xyz": vertices, "line_rgba": rgba, "segments": segments, "segment_layer": layer_segments,
		"point_xyz": PackedVector3Array(), "point_rgba": PackedByteArray(), "point_layer": PackedByteArray(),
		"text_xyz": PackedVector3Array(), "text_rgba": PackedByteArray(), "text_layer": PackedByteArray(),
		"text_height": PackedFloat32Array(), "text_rotation": PackedFloat32Array(),
	}
	return [result, blobs]


## One blue label at the origin, on layer 0 (NAMES), as one tile.
static func _label_page() -> Array:
	var tile := {
		"tx": 0, "ty": 0, "origin": [0.0, 0.0, -LABEL_TILE_DISTANCE_M],
		"vertex_start": 0, "vertex_count": 0, "segment_start": 0, "segment_count": 0,
		"point_start": 0, "point_count": 0, "text_start": 0, "text_count": 1, "texts": ["B23-15"],
	}
	var result := {
		"source_id": "label", "height_mode": "file",
		"layers": [{"name": "NAMES", "colour": [0, 0, 255], "count": 1, "hidden": false}],
		"tiles": [tile], "warnings": [], "total_tiles": 1, "next_offset": null,
	}
	var blobs := {
		"line_xyz": PackedVector3Array(), "line_rgba": PackedByteArray(), "segments": PackedInt32Array(),
		"segment_layer": PackedByteArray(),
		"point_xyz": PackedVector3Array(), "point_rgba": PackedByteArray(), "point_layer": PackedByteArray(),
		"text_xyz": PackedVector3Array([Vector3(0.0, 0.0, LABEL_TILE_DISTANCE_M)]), "text_rgba": PackedByteArray([0, 0, 255, 255]),
		"text_layer": PackedByteArray([0, 0]), "text_height": PackedFloat32Array([LABEL_HEIGHT_M]),
		"text_rotation": PackedFloat32Array([0.0]),
	}
	return [result, blobs]


static func _unshaded(colour: Color) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = colour
	return material


## The ground as the app draws it: terrain tiles, 2 km each, in a 5 by 5 grid round the origin, all with the terrain material. The
## material is the one of the flat albedo and empty source map (no boundaries, no alpha).
static func _terrain_ground() -> TerrainMaterial:
	var albedo := Image.create_empty(4, 4, false, Image.FORMAT_RGB8)
	albedo.fill(GROUND_COLOUR)
	var source := Image.create_empty(TerrainMaterial.SOURCE_SIZE, TerrainMaterial.SOURCE_SIZE, false, Image.FORMAT_R8)
	source.fill(Color(0.0, 0.0, 0.0))
	return TerrainMaterial.for_images(albedo, null, source)


static func _is_red(pixel: Color) -> bool:
	return Vector3(pixel.r - ROADS_RED.r, pixel.g - ROADS_RED.g, pixel.b - ROADS_RED.b).length() < RED_TOLERANCE


static func _is_white(pixel: Color) -> bool:
	return pixel.r > WHITE_LIMIT and pixel.g > WHITE_LIMIT and pixel.b > WHITE_LIMIT


## A viewport in the app's arrangement for `msaa`: its own world, the anti-aliasing set and the see-through flavour synced to it.
func _viewport(msaa: Viewport.MSAA) -> SubViewport:
	var viewport := SubViewport.new()
	viewport.size = VIEW
	viewport.own_world_3d = true
	viewport.msaa_3d = msaa
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(viewport)
	auto_free(viewport)
	_MAIN.register_view_globals()
	_MAIN.sync_coverage(viewport)
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = SKY_COLOUR
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color.WHITE
	var world := WorldEnvironment.new()
	world.environment = environment
	viewport.add_child(world)
	var plane := PlaneMesh.new()
	plane.size = Vector2(GROUND_TILE_M, GROUND_TILE_M)
	plane.material = _terrain_ground()
	for ix in range(-GROUND_TILES_HALF, GROUND_TILES_HALF + 1):
		for iz in range(-GROUND_TILES_HALF, GROUND_TILES_HALF + 1):
			var ground := MeshInstance3D.new()
			ground.mesh = plane
			ground.position = Vector3(ix * GROUND_TILE_M, 0.0, iz * GROUND_TILE_M)
			viewport.add_child(ground)
	return viewport


## Puts the anti-aliasing back to the app's default flavour after a test (MSAA off here) and frees nothing else.
func _restore_flavour() -> void:
	var plain := SubViewport.new()
	add_child(plain)
	auto_free(plain)
	_MAIN.sync_coverage(plain)


## Renders the grid (and an optional occluder box) over the terrain at `msaa`, and returns the picture and the box's screen rectangle.
func _render(with_occluder: bool, msaa: Viewport.MSAA) -> Dictionary:
	var viewport := _viewport(msaa)
	var layer := BaseMapLayer.new()
	viewport.add_child(layer)
	var pair := _grid_page(GRID_HALF_M, GRID_SPACING_M)
	layer.set_page(pair[0], pair[1])
	var camera := Camera3D.new()
	camera.position = Vector3(0.0, CAMERA_HEIGHT_M, 0.0)
	camera.rotation_degrees = Vector3(-PITCH_DEG, 0.0, 0.0)
	camera.far = 2.0 * GRID_HALF_M * 2.0
	camera.fov = 2.0 * HALF_FIELD_DEG
	viewport.add_child(camera)
	var box_rect := Rect2()
	if with_occluder:
		var box := MeshInstance3D.new()
		var mesh := BoxMesh.new()
		mesh.size = Vector3(80.0, 50.0, 80.0)
		mesh.material = _unshaded(OCCLUDER_COLOUR)
		box.mesh = mesh
		box.position = Vector3(0.0, 25.0, -400.0)
		viewport.add_child(box)
		var corners: Array[Vector2] = []
		for x in [-40.0, 40.0]:
			for y in [-25.0, 25.0]:
				for z in [-40.0, 40.0]:
					corners.append(camera.unproject_position(box.position + Vector3(x, y, z)))
		var low := corners[0]
		var high := corners[0]
		for corner in corners:
			low = low.min(corner)
			high = high.max(corner)
		box_rect = Rect2(low, high - low)
	camera.current = true
	for index in range(RENDER_FRAMES):
		await get_tree().process_frame
	var picture := viewport.get_texture().get_image()
	return {"image": picture, "box": box_rect}


## Renders one label over the terrain at `msaa`, and returns the picture and the label's screen position.
func _render_label(msaa: Viewport.MSAA) -> Dictionary:
	var viewport := _viewport(msaa)
	var layer := BaseMapLayer.new()
	viewport.add_child(layer)
	var pair := _label_page()
	layer.set_page(pair[0], pair[1])
	var camera := Camera3D.new()
	camera.position = LABEL_CAMERA
	viewport.add_child(camera)
	camera.look_at(Vector3(0.0, LABEL_HEIGHT_M * BaseMapLayer.LABEL_LIFT_FRACTION, 0.0), Vector3.UP)
	camera.current = true
	layer.update_labels(camera.global_position, camera)
	for index in range(RENDER_FRAMES):
		await get_tree().process_frame
	var picture := viewport.get_texture().get_image()
	var centre := camera.unproject_position(Vector3(0.0, LABEL_HEIGHT_M * BaseMapLayer.LABEL_LIFT_FRACTION, 0.0))
	return {"image": picture, "centre": centre}


## The white pixels in a box round the label, which its outline draws round the text.
static func _halo_white(picture: Image, centre: Vector2) -> int:
	var white := 0
	for y in range(int(centre.y - HALO_BOX_PX.y), int(centre.y + HALO_BOX_PX.y)):
		for x in range(int(centre.x - HALO_BOX_PX.x), int(centre.x + HALO_BOX_PX.x)):
			if x < 0 or y < 0 or x >= VIEW.x or y >= VIEW.y:
				continue
			if _is_white(picture.get_pixel(x, y)):
				white += 1
	return white


## The red floor of a flavour: the alpha-hash one under MSAA off, the coverage one under MSAA 4x.
static func _lower_half_floor(msaa: Viewport.MSAA) -> int:
	return LOWER_HALF_RED_MIN_HASH if msaa == Viewport.MSAA_DISABLED else LOWER_HALF_RED_MIN_COVERAGE


func test_the_lower_half_shows_the_roads_lines_on_the_ground(do_skip := DisplayServer.get_name() == "headless", skip_reason := NEEDS_RENDERER) -> void:
	for msaa: Viewport.MSAA in MSAA_CASES:
		var rendered := await _render(false, msaa)
		var picture := rendered["image"] as Image
		assert_int(picture.get_width()).is_equal(VIEW.x)
		assert_int(picture.get_height()).is_equal(VIEW.y)
		var red := 0
		for y in range(VIEW.y / 2, VIEW.y):
			for x in range(VIEW.x):
				if _is_red(picture.get_pixel(x, y)):
					red += 1
		assert_int(red).append_failure_message(
			"msaa %d: the lower half has %d red pixels, the floor is %d" % [msaa, red, _lower_half_floor(msaa)]
		).is_greater_equal(_lower_half_floor(msaa))
	_restore_flavour()


func test_every_row_next_to_the_camera_shows_a_line(do_skip := DisplayServer.get_name() == "headless", skip_reason := NEEDS_RENDERER) -> void:
	for msaa: Viewport.MSAA in MSAA_CASES:
		var rendered := await _render(false, msaa)
		var picture := rendered["image"] as Image
		var first := int(round(VIEW.y * (1.0 - NEAR_ROWS_FRACTION)))
		for y in range(first, VIEW.y):
			var red := 0
			for x in range(VIEW.x):
				if _is_red(picture.get_pixel(x, y)):
					red += 1
			assert_int(red).append_failure_message("msaa %d: row %d near the camera has no line: a gap" % [msaa, y]).is_greater(0)
	_restore_flavour()


func test_the_strip_under_the_horizon_has_no_solid_red_band(do_skip := DisplayServer.get_name() == "headless", skip_reason := NEEDS_RENDERER) -> void:
	for msaa: Viewport.MSAA in MSAA_CASES:
		var rendered := await _render(false, msaa)
		var picture := rendered["image"] as Image
		var top := int(round(VIEW.y * HORIZON_STRIP_FRACTION))
		var bottom := top + int(round(VIEW.y * HORIZON_STRIP_FRACTION))
		for y in range(top, bottom):
			var red := 0
			for x in range(VIEW.x):
				if _is_red(picture.get_pixel(x, y)):
					red += 1
			var fraction := float(red) / float(VIEW.x)
			assert_float(fraction).append_failure_message(
				"msaa %d: row %d is %.2f red, the limit is %.2f: a solid band" % [msaa, y, fraction, ROW_RED_LIMIT]
			).is_less(ROW_RED_LIMIT)
	_restore_flavour()


func test_a_line_behind_a_box_is_hidden_and_the_lines_in_front_are_not(do_skip := DisplayServer.get_name() == "headless", skip_reason := NEEDS_RENDERER) -> void:
	for msaa: Viewport.MSAA in MSAA_CASES:
		var rendered := await _render(true, msaa)
		var picture := rendered["image"] as Image
		var box := rendered["box"] as Rect2
		var hidden_red := 0
		var box_pixels := 0
		# Whole pixels inside the box's screen rectangle only: a row at its edge is part of the view around it.
		for y in range(ceili(box.position.y), floori(box.end.y)):
			for x in range(ceili(box.position.x), floori(box.end.x)):
				if x < 0 or y < 0 or x >= VIEW.x or y >= VIEW.y:
					continue
				var pixel := picture.get_pixel(x, y)
				if _is_red(pixel):
					hidden_red += 1
				if pixel.is_equal_approx(OCCLUDER_COLOUR):
					box_pixels += 1
		assert_int(box_pixels).append_failure_message("msaa %d: the box is not drawn" % msaa).is_greater(0)
		assert_int(hidden_red).append_failure_message(
			"msaa %d: %d red pixels show through the box" % [msaa, hidden_red]
		).is_equal(0)
		# The lines in front of the box, below its screen rectangle, must still show: a render that draws nothing fails here.
		var in_front := 0
		for y in range(int(box.end.y) + 1, VIEW.y):
			for x in range(VIEW.x):
				if _is_red(picture.get_pixel(x, y)):
					in_front += 1
		assert_int(in_front).append_failure_message(
			"msaa %d: only %d red pixels lie in front of the box" % [msaa, in_front]
		).is_greater_equal(_lower_half_floor(msaa) / 4)
	_restore_flavour()


func test_a_label_over_the_terrain_has_its_outline_halo_in_view(do_skip := DisplayServer.get_name() == "headless", skip_reason := NEEDS_RENDERER) -> void:
	for msaa: Viewport.MSAA in MSAA_CASES:
		var rendered := await _render_label(msaa)
		var picture := rendered["image"] as Image
		var centre := rendered["centre"] as Vector2
		var white := _halo_white(picture, centre)
		assert_int(white).append_failure_message(
			"msaa %d: %d white pixels round the label, the floor is %d: no outline halo" % [msaa, white, HALO_WHITE_MIN]
		).is_greater_equal(HALO_WHITE_MIN)
	_restore_flavour()
